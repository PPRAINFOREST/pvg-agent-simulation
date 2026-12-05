"""后台权威仿真 + env 下发（individuals/heat/queue）+ 气泡。"""
import asyncio
import json
import logging
import math
import pathlib
import random
import time
import uuid

from app.queue.queue import level_for_wait
from app.realtime.hub import hub
from app.agent.focus_runtime import FocusRuntime
from app.core.config import settings
from app.sim.engine import SimEngine
from app.sim.flight_engine import FlightEngine
from app.venues.venue_store import load_venue

logger = logging.getLogger("env")

NPC_BUBBLE = {
    "zh-CN": ["退税柜台在哪呀？", "这里能办流量卡吗？", "请问 9 号门怎么走？", "排队的人好多啊", "终于落地啦"],
    "en-US": ["Where's the tax refund?", "Can I get a SIM card here?", "Which way to gate 9?",
              "This line is long!", "Finally landed."],
}
SHARDS = ("zh-CN", "en-US")


class EnvService:
    def __init__(self):
        venue = load_venue()
        t2 = venue["terminals"]["T2"]["floors"]
        self.sim = venue["sim"]
        # 按楼层持有独立权威引擎；L2 国际到达为现有恒定泊松引擎。
        self.engine = SimEngine(t2["L2"], self.sim, population_scale=1800,
                                floor_share=1.0, arrival_index=3)
        self.engines: dict[str, SimEngine] = {"L2": self.engine}
        self.floor_data: dict[str, dict] = {"L2": t2["L2"]}
        # L3 国际出发：航班 cohort 引擎（滚动时刻表，空侧→登机口聚集→登机消失）。
        # FlightEngine 在构造时已预热到 t=0，无需再走恒定泊松引擎的预热。
        if t2["L3"].get("flightSchedule", {}).get("enabled"):
            # 真机混合部署：live 显性排队 + 临近登机旅客由离线训练的分层 Dueling DDQN 编排。
            self.engines["L3"] = FlightEngine(t2["L3"], self.sim, seed=911,
                                              queue_hint="rl")
        else:
            self.engines["L3"] = SimEngine(t2["L3"], self.sim, population_scale=1800,
                                           floor_share=1.0, arrival_index=3)
        self.floor_data["L3"] = t2["L3"]
        self.bubbles: dict[str, dict] = {}
        # 预热到稳态高峰：App 一打开即看到分流排队，且实时意愿留档从有效分流状态开始
        for _ in range(180):
            self.engine.step()
        self._choice_log = self._open_choice_log()
        self._errand_log = self._open_errand_log()
        self._hook_choice_log()
        # 焦点旅客运行时：一个实例、一个全局信号量，两层合计在飞请求不超过并发上限。
        # 关闭时为 None，引擎在构造参数里也会同步走纯规则。
        self.focus_runtime = FocusRuntime() if settings.enable_focus_llm else None

    def _open_choice_log(self):
        """真机运行时把每位旅客的分流决策意愿（含可解释 trace）逐条落盘，供演示后留档。"""
        log_dir = pathlib.Path(__file__).resolve().parent.parent / "data" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        return open(log_dir / "realtime_choices.jsonl", "w", encoding="utf-8")

    def _open_errand_log(self):
        """边检后路径绕行（厕所/购物/餐饮/充电/离场）的每次决策意愿逐条落盘。"""
        log_dir = pathlib.Path(__file__).resolve().parent.parent / "data" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        return open(log_dir / "realtime_errands.jsonl", "w", encoding="utf-8")

    def _hook_choice_log(self) -> None:
        original = self.engine.events.log

        def hooked(event_type: str, **fields) -> None:
            original(event_type, **fields)
            if event_type == "choose_channel" and fields.get("trace"):
                self._choice_log.write(json.dumps(fields["trace"], ensure_ascii=False) + "\n")
                self._choice_log.flush()
            if event_type == "errand_decide" and fields.get("trace"):
                self._errand_log.write(json.dumps(fields["trace"], ensure_ascii=False) + "\n")
                self._errand_log.flush()

        self.engine.events.log = hooked

    async def run(self) -> None:
        last_emit = 0.0
        while True:
            for fid, eng in self.engines.items():
                try:
                    eng.step()
                    if self.focus_runtime is not None:
                        await self.focus_runtime.pump(eng)
                except Exception:
                    logger.exception("engine step failed: %s", fid)
            await asyncio.sleep(0.12)
            now = time.time()
            if now - last_emit >= 0.5:
                last_emit = now
                try:
                    await self.emit(now)
                except Exception:
                    logger.exception("env emit failed")

    async def emit(self, now: float) -> None:
        self._expire_bubbles(now)
        self._maybe_npc_bubble(now)
        for c in list(hub.conns.values()):
            eng = self.engines.get(c.floor)
            if eng is None:
                # 该楼层尚无权威引擎（如 L3 cohort 接入前）：推空，绝不把别层坐标错叠上来。
                npcs: list = []
                heat: list = []
                queues: list = []
                recommendation: dict = {}
            else:
                ql = eng.queue_lengths()
                heat = self._zone_density(eng, self.floor_data[c.floor])
                queues = self._queue_payload(eng, ql)
                recommendation = eng.recommendation()
                npcs = self._nearby_npcs(eng, c)
            await hub.send(c.uid, {"type": "env.individuals",
                                   "payload": {"floor": c.floor, "npcs": npcs}})
            await hub.send(c.uid, {"type": "env.heat",
                                   "payload": {"floor": c.floor, "cells": heat}})
            await hub.send(c.uid, {"type": "env.queue",
                                   "payload": {"floor": c.floor, "queues": queues,
                                               "recommendation": recommendation}})
            await hub.send(c.uid, {"type": "presence.human",
                                   "payload": {"users": hub.nearby_humans(c)}})
        await self._emit_bubbles()

    def _nearby_npcs(self, eng: SimEngine, c, radius: float = 220, cap: int = 150) -> list:
        out = []
        for w in eng.walkers:
            dx, dy = w.x - c.x, w.y - c.y
            if abs(dx) <= radius and abs(dy) <= radius and dx * dx + dy * dy <= radius * radius:
                out.append({
                    "id": "n%d" % w.id, "x": round(w.x, 1), "y": round(w.y, 1),
                    "heading": round(math.atan2(w.ty - w.y, w.tx - w.x), 2),
                    "kind": w.kind,
                    "q": 1 if w.phase == "queue" else 0,
                    "archetype": getattr(w, "archetype", None),
                    "focus": 1 if getattr(w, "is_focus", False) else 0,
                    "awaiting": 1 if w.phase in ("awaitChannel", "awaitErrand") else 0,
                })
                if len(out) >= cap:
                    break
        return out

    def focus_detail(self, floor: str, walker_id: int):
        """点击焦点旅客时返回其经历与当前状态，非焦点或不存在返回 None。"""
        eng = self.engines.get(floor)
        if eng is None:
            return None
        w = eng._walker_by_id(walker_id)
        if w is None or not getattr(w, "is_focus", False):
            return None
        return {
            "walker_id": w.id,
            "archetype": w.archetype,
            "name": w.persona.name_i18n,
            "phase": w.phase,
            "awaiting": w.phase in ("awaitChannel", "awaitErrand"),
            "departure": round(w.departure, 1),
            "needs": ({k: round(v, 2) for k, v in w.needs.items()}
                      if w.needs else None),
            "history": list(w.focus_history),
        }

    def _zone_density(self, eng: SimEngine, floor: dict) -> list:
        counts = {z["id"]: 0 for z in floor["zones"]}
        for w in eng.walkers:
            zid = self._zone_at(floor, w.x, w.y)
            if zid:
                counts[zid] += 1
        return [{"cell": zid, "density": n} for zid, n in counts.items()]

    def _zone_at(self, floor: dict, x: float, y: float):
        for z in floor["zones"]:
            if abs(x - z["x"]) <= z["w"] / 2 and abs(y - z["y"]) <= z["h"] / 2:
                return z["id"]
        return None

    def _queue_payload(self, eng: SimEngine, ql: dict) -> list:
        out = []
        for sp in eng.service_point_defs():
            n = ql.get(sp["id"], 0)
            rate = sp.get("serviceRatePerHour", 120)
            lanes = sp.get("lanes", 1)
            capacity = (rate / 3600) * lanes
            wait = n / capacity if capacity > 0 else 0
            out.append({
                "service_point_id": sp["id"], "length": n,
                "p50": round(wait), "p90": round(wait * 1.6),
                "level": level_for_wait(wait),
            })
        return out

    # ---------------- 气泡 ----------------

    def _expire_bubbles(self, now: float) -> None:
        self.bubbles = {k: v for k, v in self.bubbles.items() if v["expire"] > now}

    def _maybe_npc_bubble(self, now: float) -> None:
        if random.random() >= 0.08 or not self.engine.walkers:
            return
        w = random.choice(self.engine.walkers)
        for shard in SHARDS:
            bid = "b_" + uuid.uuid4().hex[:8]
            data = {
                "id": bid, "kind": "npc", "shard": shard,
                "name": "旅客" if shard == "zh-CN" else "Traveler",
                "body": random.choice(NPC_BUBBLE[shard]),
                "x": round(w.x, 1), "y": round(w.y, 1), "ttl": 30,
            }
            self.bubbles[bid] = {"data": data, "expire": now + 30}

    def add_human_bubble(self, c, body: str) -> None:
        bid = "b_" + uuid.uuid4().hex[:8]
        data = {
            "id": bid, "kind": "human", "shard": c.shard, "name": c.name, "avatar": c.avatar,
            "body": body[:120], "x": c.x, "y": c.y, "ttl": 30,
        }
        self.bubbles[bid] = {"data": data, "expire": time.time() + 30}

    async def _emit_bubbles(self) -> None:
        for c in list(hub.conns.values()):
            items = []
            for v in self.bubbles.values():
                d = v["data"]
                if d["shard"] != c.shard:
                    continue
                if abs(d["x"] - c.x) <= 100 and abs(d["y"] - c.y) <= 100:
                    items.append(d)
            if items:
                await hub.send(c.uid, {"type": "bubble.new", "payload": {"bubbles": items}})


env_service = EnvService()
