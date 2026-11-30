"""仿真引擎（配置驱动，Python 移植自前端 core/sim/engine.ts）。

在场人数严格守恒为 quota()：
- 客流 flow：按泊松过程到达，沿 steps 走，在「分流点」凭人格自主选择人工/自助通道，
  边检两组通道为 lane 独立队列、组内可换队（jockeying），服务完离场；
- 背景漫游者：填满剩余名额，flow 多了就少、flow 离场就补，保证总数恒定。
- 排队：lane 独立（queueModel=lanes，边检）或池化 FCFS（pooled，海关/柜台）。
"""
import random

from app.sim.rng import RNG
from app.sim.types import Walker, QUEUE_SPACING
from app.sim.flights import split_urgency
from app.abm import (
    PersonaFactory, EventLogger, jsq_recommend, choose_channel,
    choose_channel_explained, choose_initial_lane, maybe_jockey,
)
from app.abm import errands as er

# 边检后自由活动（路径绕行）的旅客状态
ERRAND_PHASES = ("errandDecide", "toErrand", "errandDwell", "toVertical", "verticalWait")


class SimEngine:
    def __init__(self, floor, sim, population_scale=120, floor_share=0.55,
                 arrival_index=2, seed=None, events_path=None, persona_profile=None):
        self.floor = floor
        self.sim = sim
        self.population_scale = population_scale
        self.floor_share = floor_share
        self.arrival_index = arrival_index
        self.zones = floor.get("zones", [])
        self.pois = floor.get("pois", [])
        self.sp_by_id = {s["id"]: s for s in floor.get("servicePoints", [])}
        self.dp_by_id = {d["id"]: d for d in floor.get("decisionPoints", [])}
        self.verticals = floor.get("verticals", []) or []
        self.vertical_by_id = {v["id"]: v for v in self.verticals}
        self.flows = floor.get("flows", [])
        self.walkers: list[Walker] = []
        self.next_id = 1
        self.seq = 0
        self.rng = RNG(seed)
        self.abm_rng = random.Random(None if seed is None else seed + 7717)
        self.tick = 0

        # ABM：人格工厂 + 客观量表 + 事件日志
        self.factory = PersonaFactory(persona_profile, self.abm_rng)
        self.obj = self.factory.objective
        self.weight_kw = {
            "betaWait": self.obj.get("betaWait", 1.4),
            "betaRecommend": self.obj.get("betaRecommend", 1.8),
            "betaUrgency": self.obj.get("betaUrgency", 1.5),
        }
        self.jockey_gap = self.obj.get("jockeyGapMinSec", 30)
        self.jockey_cost = self.obj.get("jockeySwitchCostSec", 10)
        self.jockey_recheck = self.obj.get("jockeyRecheckSec", 12)
        self.events = EventLogger(events_path)

        self.arrivals = {f["id"]: 0 for f in self.flows}  # 待入场计数
        self._seed_background()

    def _service_sec(self, sp):
        fixed = self.obj.get("serviceSeconds", {}).get(sp["id"])
        return fixed if fixed else 3600.0 / max(1, sp.get("serviceRatePerHour", 120))

    def close(self):
        self.events.close()

    # ------------------------------------------------------------------
    def quota(self):
        return int(self.population_scale * self.floor_share)

    def _rand_point(self, z):
        return self.rng.rand(z["x"] - z["w"] / 2, z["x"] + z["w"] / 2), self.rng.rand(z["y"] - z["h"] / 2, z["y"] + z["h"] / 2)

    def _zone_by_kind(self, k):
        return next((z for z in self.zones if z["kind"] == k), None)

    def _lane_hint(self, w):
        """每个旅客稳定的横向偏移（米），避免每 tick 重设随机目标导致走不到。"""
        return ((w.id * 53) % 41) - 20

    def _add(self, **kw):
        w = Walker(id=self.next_id, **kw)
        self.next_id += 1
        self.walkers.append(w)
        return w

    def _seed_background(self):
        """初始全部为背景漫游者，flow 旅客从 0 开始按泊松到达。"""
        for _ in range(self.quota()):
            self._add_background()

    def _add_background(self):
        z = self.rng.pick(self.zones)
        x, y = self._rand_point(z)
        self._add(x=x, y=y, tx=x, ty=y, speed=self.rng.rand(0.8, 1.4), kind="wander")

    # ------------------------------------------------------------------
    def step(self):
        self.tick += 1
        self.events.set_tick(self.tick)
        self._spawn_flow()
        self._admit_flow()
        self._update_needs()
        self._move_all()
        self._update_queues()
        self._rebalance_background()
        self._cleanup()

    def _flow_rate(self, f):
        lvl = self.sim["arrivalLevels"][self.arrival_index]
        return (lvl / 3600) * self.sim["simRate"] * self.floor_share

    def _spawn_flow(self):
        for f in self.flows:
            self.arrivals[f["id"]] += self.rng.poisson(self._flow_rate(f))

    def _admit_flow(self):
        """flow 旅客优先占用背景名额（活化），总数由 _rebalance_background 守恒。

        flow 在场数不超过 quota；名额饱和时多余到达请求留下一 tick（饱和即排队）。
        """
        for f in self.flows:
            n_flow = sum(1 for w in self.walkers if w.kind == "flow")
            admit = min(self.arrivals[f["id"]], max(0, self.quota() - n_flow))
            for _ in range(admit):
                self._make_flow(f)
                self.arrivals[f["id"]] -= 1

    def _rebalance_background(self):
        n_flow = sum(1 for w in self.walkers if w.kind == "flow")
        target_bg = self.quota() - n_flow
        bg = [w for w in self.walkers if w.kind == "wander"]
        if len(bg) < target_bg:
            for _ in range(target_bg - len(bg)):
                self._add_background()
        elif len(bg) > target_bg:
            for w in bg[target_bg:]:
                if w in self.walkers:
                    self.walkers.remove(w)

    def _make_flow(self, f):
        z = self._zone_by_kind(f["spawnZoneKind"])
        if not z:
            return
        x, y = self._rand_point(z)
        persona = self.factory.sample()
        w = self._add(
            x=x, y=y, tx=x, ty=y, speed=self.rng.rand(1.0, 1.6),
            kind="flow", flow_id=f["id"], step_index=0,
            persona=persona, archetype=persona.archetype,
        )
        w.needs = er.init_needs(persona.archetype, self.abm_rng)
        w.departure = er.init_departure(persona.archetype, self.abm_rng)
        self.events.log("spawn", walker_id=w.id, archetype=persona.archetype,
                        app_use=persona.app_use, ego_eligible=persona.ego_eligible,
                        departure=w.departure, flow=f["id"])
        self.aim_at_current_step(w, f["steps"][0])

    # ------------------------------------------------------------------
    def _move_all(self):
        for w in list(self.walkers):
            if w.kind == "wander":
                self._move_wander(w)
            else:
                self._move_flow(w)

    def _move_wander(self, w):
        if w.dwell > 0:
            w.dwell -= 1
            return
        if abs(w.tx - w.x) < 2 and abs(w.ty - w.y) < 2:
            z = self.rng.pick(self.zones)
            w.tx, w.ty = self._rand_point(z)
            w.dwell = int(self.rng.rand(20, 120))
        self._walk(w, w.speed * self.sim["simRate"])

    def _current_step(self, w):
        f = next(ff for ff in self.flows if ff["id"] == w.flow_id)
        steps = f["steps"]
        return steps[w.step_index] if w.step_index < len(steps) else None

    def _current_sp_id(self, w, step):
        if step is None:
            return None
        if step.get("decisionPointId"):
            return w.chosen_sp
        return step.get("servicePointId")

    def aim_at_current_step(self, w, step):
        if step.get("decisionPointId") and w.chosen_sp is None:
            dp = self.dp_by_id[step["decisionPointId"]]
            w.tx = dp["x"]
            w.ty = dp["y"] + self._lane_hint(w)
            w.phase = "toDecision"
            return
        sid = self._current_sp_id(w, step)
        sp = self.sp_by_id.get(sid)
        if sp:
            w.tx = sp.get("queueX", sp["x"])
            w.ty = sp["y"] + self._lane_hint(w)
            w.phase = "toQueue"

    def _move_flow(self, w):
        if w.phase in ERRAND_PHASES:
            self._move_errand(w)
            return
        steps = next(f for f in self.flows if f["id"] == w.flow_id)["steps"]
        step = self._current_step(w)
        if step is None:
            self._walk_to_exit(w)
            return

        # 仅在尚未入队时锁定当前步目标；queue 阶段绝不能重瞄（否则会反复入队），
        # 下一步的瞄准由 _advance_after_service 推进时显式设置。
        if w.phase in ("toQueue", "toDecision", None):
            self.aim_at_current_step(w, step)

        if w.phase == "toDwell":
            self._walk_dwell(w, step)
            return
        if w.phase == "dwell":
            if w.dwell > 0:
                w.dwell -= 1
            else:
                # 行李转盘/区域停留结束：推进到下一步（如海关），无下一步才离场。
                w.step_index += 1
                w.chosen_sp = None
                nxt = self._current_step(w)
                if nxt:
                    self.aim_at_current_step(w, nxt)
                else:
                    self._set_exit(w)
            return
        if w.phase in ("toExit", "queue"):
            if w.phase == "toExit":
                self._walk_to_exit(w)
            return

        self._walk(w, w.speed * self.sim["simRate"])
        if self._arrived(w):
            self._on_arrive(w, step)

    def _step_phase(self, step):
        return "queue" if step.get("servicePointId") or step.get("decisionPointId") else "dwell"

    def _arrived(self, w):
        return abs(w.tx - w.x) < 3 and abs(w.ty - w.y) < 3

    def _walk(self, w, dist):
        dx = w.tx - w.x
        dy = w.ty - w.y
        d = (dx * dx + dy * dy) ** 0.5
        if d < 1e-6:
            return
        step = min(d, dist)
        w.x += dx / d * step
        w.y += dy / d * step

    def _on_arrive(self, w, step):
        # 分流点：人格自主选道（资格过滤 + 多重 logit + JSQ 推荐）
        if w.phase == "toDecision" and step.get("decisionPointId"):
            dp = self.dp_by_id[step["decisionPointId"]]
            # 航班旅客：用物理登机倒计时覆盖分流点紧急度，赶机者自主涌向更快的自助通道。
            plan_board = getattr(w, "plan_board_tick", None)
            if plan_board is not None:
                w.persona.urgency = split_urgency(self.tick, plan_board)
            channels = []
            for sid in dp["options"]:
                sp = self.sp_by_id[sid]
                channels.append({
                    "id": sid, "mode": sp.get("mode"),
                    "queue_len": self._sp_queue_len(sid),
                    "lanes": sp.get("lanes", 1),
                    "service_sec": self._service_sec(sp),
                })
            rec = jsq_recommend(channels)
            chosen, trace = choose_channel_explained(
                w.persona, channels, rec, self.weight_kw, self.abm_rng)
            w.chosen_sp = chosen
            trace["tick"] = self.tick
            trace["walker_id"] = w.id
            self.events.log(
                "choose_channel", walker_id=w.id, archetype=w.archetype,
                decision_point=dp["id"], recommendation=rec, chosen=chosen,
                app_use=w.persona.app_use, compliance=round(w.persona.compliance, 2),
                waits={c["id"]: round(c["queue_len"] * c["service_sec"] / max(1, c["lanes"]))
                       for c in channels},
                trace=trace,
            )
            sp = self.sp_by_id[chosen]
            w.tx = sp.get("queueX", sp["x"])
            w.ty = sp["y"] + self._lane_hint(w)
            w.phase = "toQueue"
            return

        if w.phase == "toQueue":
            sid = self._current_sp_id(w, step)
            sp = self.sp_by_id.get(sid)
            if not sp:
                w.phase = "toExit"
                return
            w.queued_at = sid
            w.enqueue_seq = self.seq
            self.seq += 1
            w.phase = "queue"
            w.wait_start_tick = self.tick
            if sp.get("queueModel") == "lanes":
                lens = [self._lane_len(sid, i) for i in range(sp.get("lanes", 1))]
                w.lane = choose_initial_lane(lens, self.abm_rng)
            else:
                w.lane = None
            self.events.log("enqueue", walker_id=w.id, archetype=w.archetype,
                            sp=sid, lane=w.lane, queue_len=self._sp_queue_len(sid))
            return

        if w.phase == "toDwell":
            z = self._zone_by_kind(step.get("zoneKind"))
            if z:
                w.tx, w.ty = self._rand_point(z)
            w.phase = "dwell"
            w.dwell = step.get("dwellTicks", 200)
            return
        if w.phase == "toExit":
            self._set_exit(w)

    def _sp_queue_len(self, sp_id):
        return sum(1 for w in self.walkers if w.phase == "queue" and w.queued_at == sp_id)

    def _lane_len(self, sp_id, lane):
        return sum(1 for w in self.walkers
                   if w.phase == "queue" and w.queued_at == sp_id and w.lane == lane)

    # ------------------------------------------------------------------
    def _update_queues(self):
        sim_time = self.sim["simRate"]
        for sp in self.floor.get("servicePoints", []):
            qd = sorted((w for w in self.walkers if w.phase == "queue" and w.queued_at == sp["id"]),
                        key=lambda w: w.enqueue_seq)
            if not qd:
                continue
            lanes = sp.get("lanes", 1)
            rate = sp.get("serviceRatePerHour", 120)
            lane_span = 180 / lanes
            qdir = sp.get("queueDir", 1)   # 队列延伸方向：+1 朝东（L2），-1 朝西（L3 登机口）

            if sp.get("queueModel") == "lanes":
                self._jockey(sp, qd, sim_time)
                groups = self._group_by_lane(sp, qd)
                for lane in range(lanes):
                    g = sorted(groups.get(lane, []), key=lambda w: w.enqueue_seq)
                    for depth, w in enumerate(g):
                        w.x = sp.get("queueX", sp["x"]) + qdir * depth * QUEUE_SPACING
                        w.y = sp["y"] + (lane - (lanes - 1) / 2) * lane_span
                    if g and self.rng.poisson((rate / 3600) * sim_time) > 0:
                        self._advance_after_service(g[0], sp)
            else:
                released = min(len(qd), self.rng.poisson((rate / 3600) * lanes * sim_time))
                for i, w in enumerate(qd):
                    w.lane = i % lanes
                    w.x = sp.get("queueX", sp["x"]) + qdir * (i // lanes) * QUEUE_SPACING
                    w.y = sp["y"] + (i % lanes - (lanes - 1) / 2) * lane_span
                for w in qd[:released]:
                    self._advance_after_service(w, sp)

    def _group_by_lane(self, sp, qd):
        lanes = sp.get("lanes", 1)
        groups = {i: [] for i in range(lanes)}
        for w in qd:
            groups[w.lane if w.lane is not None else 0].append(w)
        return groups

    def _jockey(self, sp, qd, sim_time):
        """组内换队：等过耐心、邻道明显更快，按人格概率换 lane（基于本 tick 快照）。"""
        if sp.get("queueModel") != "lanes":
            return
        lanes = sp.get("lanes", 1)
        svc = self._service_sec(sp)
        lens = [self._lane_len(sp["id"], i) for i in range(lanes)]
        lane_waits = [n * svc for n in lens]
        interval = max(1, int(self.jockey_recheck / sim_time))
        for w in qd:
            if w.persona is None or w.lane is None:
                continue
            if self.tick - w.last_jockey_tick < interval:
                continue
            w.last_jockey_tick = self.tick
            waited = (self.tick - (w.wait_start_tick or self.tick)) * sim_time
            new_lane = maybe_jockey(w.persona, w.lane, lane_waits, waited,
                                    self.jockey_gap, self.abm_rng)
            if new_lane is not None and new_lane != w.lane:
                old = w.lane
                w.lane = new_lane
                w.enqueue_seq = self.seq
                self.seq += 1
                w.wait_start_tick = (w.wait_start_tick or self.tick) - int(self.jockey_cost / sim_time)
                self.events.log("jockey", walker_id=w.id, archetype=w.archetype, sp=sp["id"],
                                from_lane=old, to_lane=new_lane, waited_sec=round(waited),
                                lane_waits=[round(x) for x in lane_waits])

    def _advance_after_service(self, w, sp):
        if w.phase != "queue":
            return
        waited = None
        if w.wait_start_tick is not None:
            waited = round((self.tick - w.wait_start_tick) * self.sim["simRate"])
        self.events.log("service_complete", walker_id=w.id, archetype=w.archetype,
                        sp=sp["id"], lane=w.lane, wait_sec=waited)
        w.queued_at = None
        w.lane = None
        w.enqueue_seq = None
        step = self._current_step(w)
        if step and step.get("afterCarousel"):
            bag = self._zone_by_kind("baggage")
            if bag:
                w.tx, w.ty = self._rand_point(bag)
                w.phase = "toDwell"
                w.dwell = step.get("dwellTicks", 40)
                return
        if step and step.get("afterZone"):
            w.phase = "toDwell"
            w.dwell = step.get("dwellTicks", 60)
            return
        w.step_index += 1
        w.chosen_sp = None
        nxt = self._current_step(w)
        if nxt:
            self.aim_at_current_step(w, nxt)
        elif self._errands_enabled(w):
            self._enter_errand(w)
        else:
            self._set_exit(w)

    def _walk_dwell(self, w, step):
        if not step.get("afterCarousel"):
            w.phase = "dwell"
            return
        bag = self._zone_by_kind("baggage")
        if bag:
            self._walk(w, w.speed * self.sim["simRate"])
            if self._arrived(w):
                w.phase = "dwell"
                w.dwell = step.get("dwellTicks", 40)

    def _set_exit(self, w):
        f = next(ff for ff in self.flows if ff["id"] == w.flow_id)
        w.tx = f["exitX"]
        w.ty = self._lane_hint(w) * 6
        w.phase = "toExit"

    def _walk_to_exit(self, w):
        self._walk(w, w.speed * self.sim["simRate"])
        if self._arrived(w):
            self._remove(w)

    # ------------------------------------------------------------------
    # 边检后需求状态机（路径绕行：厕所/购物/餐饮/充电 + 离场紧急度）
    # ------------------------------------------------------------------
    def _update_needs(self):
        """每 tick 推进四类需求与离场紧急度（全程同速涨）；自由活动期间紧急度到 100% 硬中断。"""
        dt = self.sim["simRate"]
        for w in self.walkers:
            if w.kind != "flow" or w.persona is None or w.needs is None:
                continue
            w.departure = er.grow(w.needs, w.departure, w.archetype, dt)
            if w.departure >= er.DEPARTURE_HARD and w.phase in (
                    "errandDecide", "toErrand", "errandDwell"):
                self._force_leave_errand(w)

    def _errands_enabled(self, w):
        f = next((ff for ff in self.flows if ff["id"] == w.flow_id), None)
        return bool(f and f.get("errands", {}).get("enabled"))

    def _nearest_vertical(self, x, y):
        return min(self.verticals, key=lambda v: (v["x"] - x) ** 2 + (v["y"] - y) ** 2)

    def _enter_errand(self, w):
        """海关放行后进入自由活动：先定离场方式（普通出口/电梯扶梯）与离场点（差事回程锚点）。"""
        w.exit_via = er.choose_exit(w.archetype, self.abm_rng)
        if w.exit_via == "vertical" and self.verticals:
            v = self._nearest_vertical(w.x, w.y)
            w.exit_x = v["x"] + self.abm_rng.uniform(-4, 4)
            w.exit_y = v["y"] + self.abm_rng.uniform(-4, 4)
        else:
            w.exit_via = "exit"
            f = next(ff for ff in self.flows if ff["id"] == w.flow_id)
            w.exit_x = f["exitX"]
            w.exit_y = self._lane_hint(w) * 6
        w.errand_phase = "decide"
        w.phase = "errandDecide"
        self.events.log("errand_start", walker_id=w.id, archetype=w.archetype,
                        departure=round(w.departure, 1), exit_via=w.exit_via)

    def _aim_vertical(self, w):
        w.tx, w.ty = w.exit_x, w.exit_y
        w.errand_phase = "toVertical"
        w.phase = "toVertical"

    def _force_leave_errand(self, w):
        """离场紧急度到 100%：立刻放下手头差事，走向已选离场点。"""
        self.events.log("errand_forced", walker_id=w.id, archetype=w.archetype,
                        departure=round(w.departure, 1), category=w.errand_cat)
        w.errand_cat = None
        w.errand_poi_id = None
        if w.exit_via == "vertical" and self.verticals:
            self._aim_vertical(w)
        else:
            w.errand_phase = None
            self._set_exit(w)

    def _move_errand(self, w):
        rate = self.sim["simRate"]
        if w.phase == "errandDecide":
            self._errand_decide(w)
            return
        if w.phase == "toErrand":
            self._walk(w, w.speed * rate)
            if self._arrived(w):
                w.errand_phase = "errandDwell"
                w.phase = "errandDwell"
                w.dwell = max(1, int(round(w.errand_dwell_sec / rate)))
                self.events.log("errand_arrive", walker_id=w.id, archetype=w.archetype,
                                category=w.errand_cat, poi=w.errand_poi_id,
                                dwell_sec=round(w.errand_dwell_sec))
            return
        if w.phase == "errandDwell":
            if w.dwell > 0:
                w.dwell -= 1
                return
            if w.errand_cat:
                w.needs[w.errand_cat] = 0.0
                if w.errand_cat not in w.errand_done:
                    w.errand_done.append(w.errand_cat)
                self.events.log("errand_done", walker_id=w.id, archetype=w.archetype,
                                category=w.errand_cat, poi=w.errand_poi_id)
            w.errand_cat = None
            w.errand_poi_id = None
            w.errand_phase = "decide"
            w.phase = "errandDecide"
            return
        if w.phase == "toVertical":
            self._walk(w, w.speed * rate)
            if self._arrived(w):
                w.errand_phase = "verticalWait"
                w.phase = "verticalWait"
                lo, hi = er.VERTICAL_WAIT_SEC
                w.dwell = max(1, int(round(self.abm_rng.uniform(lo, hi) / rate)))
                self.events.log("vertical_arrive", walker_id=w.id, archetype=w.archetype)
            return
        if w.phase == "verticalWait":
            if w.dwell > 0:
                w.dwell -= 1
                return
            self.events.log("vertical_exit", walker_id=w.id, archetype=w.archetype)
            self._remove(w)

    def _errand_decide(self, w):
        trace = er.decide_errand(
            w.persona, w.needs, w.departure, w.x, w.y, w.speed,
            self.pois, (w.exit_x, w.exit_y), w.exit_via, self.abm_rng)
        trace["tick"] = self.tick
        trace["walker_id"] = w.id
        self.events.log("errand_decide", walker_id=w.id, archetype=w.archetype,
                        action=trace["action"], trace=trace)
        if trace["action"] == "errand":
            poi = next(p for p in self.pois if p.get("id") == trace["chosen_poi_id"])
            w.errand_cat = trace["chosen_category"]
            w.errand_poi_id = poi["id"]
            w.errand_dwell_sec = trace["dwell_sec"]
            w.tx = poi["x"] + self.abm_rng.uniform(-5, 5)
            w.ty = poi["y"] + self.abm_rng.uniform(-5, 5)
            w.errand_phase = "toErrand"
            w.phase = "toErrand"
        elif w.exit_via == "vertical" and self.verticals:
            self._aim_vertical(w)
        else:
            w.errand_phase = None
            self._set_exit(w)

    def _cleanup(self):
        for w in list(self.walkers):
            if w.kind == "flow" and (w.x < -520 or w.x > 520 or w.y < -360 or w.y > 360):
                self._remove(w)

    def _remove(self, w):
        if w in self.walkers:
            self.events.log("exit", walker_id=w.id, archetype=w.archetype)
            self.walkers.remove(w)

    # ------------------------------------------------------------------
    def service_point_defs(self):
        """当前参与排队的服务点定义。基类取场地静态服务点；
        航班引擎覆写为动态登机口服务点。"""
        return self.floor.get("servicePoints", [])

    def queue_lengths(self):
        return {s["id"]: self._sp_queue_len(s["id"]) for s in self.service_point_defs()}

    def recommendation(self):
        """分流点全局 JSQ 推荐（供 App 端展示 / 策略对照）。"""
        out = {}
        for dp in self.floor.get("decisionPoints", []):
            chans = []
            for sid in dp.get("options", []):
                sp = self.sp_by_id.get(sid)
                if sp is None:
                    continue  # 分流点引用了尚未配置的服务点（如场地先于服务点上线），容错跳过
                chans.append({"id": sid, "queue_len": self._sp_queue_len(sid),
                              "lanes": sp.get("lanes", 1), "service_sec": self._service_sec(sp)})
            if chans:
                out[dp["id"]] = jsq_recommend(chans)
        return out
