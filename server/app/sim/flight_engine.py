"""航班 cohort 引擎（L3 国际出发）。

在 SimEngine 的移动 / 排队 / 人格内核之上，用「航班」作为时间锚点，把旅客组织成 cohort：
旅客在陆侧值机区按航班时刻表陆续出生 → 值机 → 安检 → 出境边检分流（外籍人工 / 自助）→
进入空侧候机 → 登机窗前到绑定登机口排队 → 登机消失。

- 旅客移动与排队、分流点选道、jockeying 全部复用 SimEngine；
- 出发流程（departure flow）配置在场地 L3 的 flows 中，航班旅客跑完该流程即进入空侧；
- 本引擎只新增 cohort 时间结构（时刻表、登机窗、登机口），不重写排队算法。

非齐次泊松 λ(t) 已在设计中被否决：航班是显式实体，用固定起飞时刻 + 人格提前到达分布。
"""
from __future__ import annotations

import logging
import math
import random

from app.sim import flights as F
from app.sim.engine import SimEngine, AWAIT_PHASES
from app.sim.flights import (
    TICK_PER_MIN, AHEAD_OPEN_MIN, BOARD_OPEN_MIN,
    Flight, PaxPlan, sample_ahead_min, sample_board_ahead_min,
    sample_nationality_clearance, split_urgency,
)
from app.sim.rng import RNG
from app.agent import focus_contract as fc
from app.core.config import settings
from app.abm import PersonaFactory, EventLogger, errands as er
try:  # RL 策略模块未随仓库分发时静默降级，queue_hint=rl 自动走规则，演示不因缺模块崩溃
    from app.rl.policy import load_policy, HYBRID_RULE_MIN
except ImportError:
    load_policy = None
    HYBRID_RULE_MIN = 0.0

logger = logging.getLogger("sim.flight")

# 已关舱航班在回收前保留的 tick 数（用于登机口释放后的收尾观察）。
RETAIN_TICKS = 60

# 一个登机口同时只服务一个航班，机位需在登机结束后释放；预建窗口须覆盖最长提前到达。
HORIZON_MIN = AHEAD_OPEN_MIN + 10

# 空侧差事排队的 x 下限：长队在该线以东蛇形折叠，不越过出境边检分界线。
QUEUE_X_FLOOR = 18.0


class FlightEngine(SimEngine):
    def __init__(self, floor, sim, seed=None, queue_hint="none"):
        # 不调用 SimEngine.__init__：不做泊松 spawn / 守恒 / 预热背景。
        # queue_hint：
        #   "none" 现状基线（无 App，盲选就近，时间预算里排队记 0）；
        #   "live" 带排队贪心基线（App 实时给各点预估排队，绕开长队、走向闲置点）；
        #   "oracle" 全知基线（额外计入在途/在逛隐形负载，仅离线评估用）；
        #   "rl" 混合部署（真机）：始终给 live 显性排队，剩余登机时间 < HYBRID_RULE_MIN
        #        分钟的旅客由离线训练好的分层 Dueling DDQN 编排行程，更充裕的走带信息规则；
        #        模型缺失或前向异常时静默回退规则，演示永不因 RL 崩溃。
        self.queue_hint = queue_hint
        self.errand_policy = (
            load_policy() if queue_hint == "rl" and load_policy is not None else None)
        self.floor = floor
        self.sim = sim
        self.zones = floor.get("zones", [])
        self.pois = floor.get("pois", [])
        # 空侧（出境边检以东）可达 POI：候机差事只允许去这些店
        self.airside_pois = er.airside_pois_of(self.pois)
        self.dp_by_id = {d["id"]: d for d in floor.get("decisionPoints", [])}
        self.verticals = floor.get("verticals", []) or []
        self.vertical_by_id = {v["id"]: v for v in self.verticals}
        self.flows = floor.get("flows", [])
        self.walkers: list = []
        self.next_id = 1
        self.seq = 0
        self._build_factory(seed)
        self.tick = 0
        self.schedule = floor.get("flightSchedule", {})
        self.gates = floor.get("gates", [])
        self.gate_range = (floor.get("gateRange") or {}).get("range", [101, 109])

        # 登机口作为"终点服务点"
        self.gate_sps = []
        for g in self.gates:
            self.gate_sps.append({
                "id": "gate_%d" % g["no"], "x": g["x"], "y": g["y"],
                "queueX": g["x"] - 8, "queueDir": -1, "lanes": 1,
                "queueModel": "pooled", "isGate": True,
                "serviceRatePerHour": 90,   # 仅用于等级估算，实际登机速率随航班动态
            })
        # 服务点表 = 陆侧固定服务点（值机/安检/边检）+ 动态登机口
        self.sp_by_id = {s["id"]: s for s in floor.get("servicePoints", [])}
        for s in self.gate_sps:
            self.sp_by_id[s["id"]] = s

        self.flights = []
        self.flight_by_id = {}
        self.next_seq = 0

        # 从足够远的过去开始空跑预热，使 t=0 已有处于各登机阶段的旅客，而非空场。
        self.tick = -int((AHEAD_OPEN_MIN + 10) * TICK_PER_MIN)
        self._ensure_flights()
        while self.tick < 0:
            self.step()
        self.events.buf.clear()
        self.tick = 0

    def _build_factory(self, seed):
        # 与基类相同的 ABM 工厂/量表/事件装配。
        self.rng = RNG(seed)
        self.abm_rng = random.Random(None if seed is None else seed + 7717)
        # 登机口放行为独立随机过程：隔离它可避免登机速率标定漂移到陆侧
        # 值机/安检/边检的放行节奏（它们共用 self.rng 且按固定顺序抽样）
        self.gate_rng = RNG(None if seed is None else seed + 31415)
        # 空侧差事（漫游/决策掷骰/排队服务时长）专用随机源：与陆侧人格/航班/边检
        # 分离，使"是否给排队信息"只改变空侧行为，不会污染陆侧边检分流，保证 CRN 配对干净。
        self.errand_rng = random.Random(None if seed is None else seed + 8821)
        self.factory = PersonaFactory(None, self.abm_rng)
        self.obj = self.factory.objective
        self.weight_kw = {
            "betaWait": self.obj.get("betaWait", 1.4),
            "betaRecommend": self.obj.get("betaRecommend", 1.8),
            "betaUrgency": self.obj.get("betaUrgency", 1.5),
        }
        self.jockey_gap = self.obj.get("jockeyGapMinSec", 30)
        self.jockey_cost = self.obj.get("jockeySwitchCostSec", 10)
        self.jockey_recheck = self.obj.get("jockeyRecheckSec", 12)
        self.events = EventLogger(None)
        # 焦点旅客运行时大模型：FlightEngine 不调用基类 __init__，这里同口径初始化。
        self.enable_focus_llm = settings.enable_focus_llm
        self.focus_target = settings.focus_count
        self.pending_focus: list = []

    # ------------------------------------------------------------------
    def step(self):
        self.tick += 1
        self.events.set_tick(self.tick)
        self._ensure_flights()
        self._spawn_flights()
        self._update_flight_needs()  # 四类需求全程累积 + 登机紧急度物理倒计时
        self._move_flights()
        self._update_queues()       # 陆侧值机/安检/边检（基类，遍历 floor.servicePoints）
        self._update_poi_queues()   # 空侧差事 POI 排队（坑位/柜台/桩位，多 server FCFS）
        self._update_gate_queues()  # 登机口排队与登机
        self._finalize_flights()
        self._cleanup()

    # ------------------------------------------------------------------
    # 滚动时刻表
    # ------------------------------------------------------------------
    def _ensure_flights(self):
        if not self.schedule.get("enabled"):
            return
        horizon = HORIZON_MIN * TICK_PER_MIN
        while True:
            depart_t = self._depart_tick_for_seq(self.next_seq)
            if depart_t > self.tick + horizon:
                break
            fl = self._make_flight(depart_t, self.next_seq)
            self.flights.append(fl)
            self.flight_by_id[fl.flight_id] = fl
            self.next_seq += 1

    def _depart_tick_for_seq(self, seq: int) -> int:
        """第 seq 个航班的起飞 tick。两种时刻表：

        - 均匀（默认，向后兼容）：固定 intervalMin 一班；
        - 出港波次 bank（schedule.wave）：每个 periodMin 一个出港波，波内 flights 个
          航班密集排在前 peakMin 分钟，其余时间为波谷。真实枢纽机场按波次出港，
          波前几百人同时进入空侧，商铺/餐饮/厕所才会在波峰出现明显排队，波谷散去。
        """
        wave = self.schedule.get("wave")
        if wave:
            period = float(wave.get("periodMin", 60))
            peak = float(wave.get("peakMin", 20))
            n = max(1, int(wave.get("flights", 12)))
            bank, k = divmod(seq, n)
            offset = peak * k / (n - 1) if n > 1 else 0.0
            jitter = float(wave.get("jitterMin", 0))
            if jitter:
                offset += self.abm_rng.uniform(-jitter, jitter)
                offset = max(0.0, min(peak, offset))
            return int(round((bank * period + offset) * TICK_PER_MIN))
        interval = float(self.schedule.get("intervalMin", 8))
        return int(round(seq * interval * TICK_PER_MIN))

    def _make_flight(self, depart_tick: int, seq: int):
        """构造第 seq 个、起飞时刻为 depart_tick 的航班（不入库）。

        实验脚本可绕过滚动时刻表，直接用本方法按"分段 interval"构造脉冲时刻表。
        """
        pax_range = self.schedule.get("paxRange", [34, 46])
        gate = self.gates[seq % len(self.gates)]
        pax = self.abm_rng.randint(pax_range[0], pax_range[1])
        nat_cfg = self.obj.get("nationality", {})
        plans = []
        for _ in range(pax):
            a = self.factory._pick_archetype()
            ahead = sample_ahead_min(a, self.abm_rng)
            board_ahead = sample_board_ahead_min(self.abm_rng)
            nationality, clearance = sample_nationality_clearance(
                a, nat_cfg, self.abm_rng)
            plans.append(PaxPlan(
                archetype=a,
                spawn_tick=depart_tick - ahead * TICK_PER_MIN,
                plan_board_tick=depart_tick - board_ahead * TICK_PER_MIN,
                clearance_type=clearance,
                nationality=nationality,
            ))
        plans.sort(key=lambda p: p.spawn_tick)
        return Flight(
            flight_id="MU%04d" % (5000 + seq),
            gate_no=gate["no"], gate_x=gate["x"], gate_y=gate["y"],
            queue_x=gate["x"] - 8, depart_tick=depart_tick, pax=pax, plans=plans,
        )

    def _spawn_flights(self):
        for fl in self.flights:
            for plan in fl.due_spawns(self.tick):
                self._materialize(fl, plan)

    def _materialize(self, fl, plan):
        """旅客在陆侧值机区出生，按 departure flow 跑值机→安检→边检，过边检后入空侧。"""
        persona = self.factory.sample(plan.archetype)
        # 资格由国籍/资格两级采样决定：无资格外籍（manual）边检分流时自助通道被屏蔽；
        # 可自助外籍与中国公民两池都能走。切片⑦起不再把中国人自助意愿强制抬到 0.92——
        # 中国公民按人群分布 + 两池等待动态选（平峰也会走人工），高峰紧急时自主涌向自助。
        persona.ego_eligible = (plan.clearance_type != "manual")
        persona.nationality = plan.nationality
        persona.language = "en" if plan.nationality == "foreign" else "zh"
        flow = next(f for f in self.flows if f["id"] == "departure")
        z = self._zone_by_kind(flow["spawnZoneKind"])
        x, y = self._rand_point(z)
        w = self._add(
            x=x, y=y, tx=x, ty=y, speed=self.rng.rand(1.0, 1.6),
            kind="flight", flow_id="departure", step_index=0,
            persona=persona, archetype=persona.archetype,
            flight_id=fl.flight_id, gate_id=fl.gate_id,
            gate_x=fl.gate_x, gate_y=fl.gate_y,
            gate_queue_x=fl.gate_x - 8,
            plan_board_tick=plan.plan_board_tick,
            clearance_type=plan.clearance_type, airside=False,
        )
        # 四类需求从出生（陆侧）就开始累积：值机/安检/边检排队期间也在涨，只是不能满足；
        # 登机紧急度由距本班机计划登机时刻的剩余时间物理决定（不按人群另抽初值）。
        w.needs = er.init_needs(persona.archetype, self.abm_rng)
        w.departure = er.departure_from_ticks(self.tick, w.plan_board_tick, TICK_PER_MIN)
        self.events.log("spawn", walker_id=w.id, archetype=persona.archetype,
                        flight=fl.flight_id, gate=fl.gate_id,
                        clearance=plan.clearance_type, nationality=plan.nationality,
                        app_use=persona.app_use, ego_eligible=persona.ego_eligible)
        self._maybe_assign_focus(w)
        self.aim_at_current_step(w, flow["steps"][0])

    # ------------------------------------------------------------------
    # 移动：陆侧走基类 departure flow；空侧走 cohort 候机/登机
    # ------------------------------------------------------------------
    def _move_flights(self):
        for w in list(self.walkers):
            if w.kind != "flight":
                continue
            if not w.airside:
                self._move_flow(w)
                continue
            self._move_airside(w)

    # 空侧差事各阶段（切片⑧）：走到点→（逛店 preFree）→排队→瓶颈服务→（用餐 postFree）
    ERRAND_BUSY_PHASES = ("toErrand", "errandPreFree", "errandQueue",
                          "errandService", "errandPostFree", "errandDwell")

    def _move_airside(self, w):
        rate = self.sim["simRate"]
        # 硬中断：计划登机时刻到，无论候机/去差事/排队/停留中，立刻放下一切去登机口
        if self.tick >= w.plan_board_tick and w.phase not in ("toGate", "queue"):
            if w.phase in self.ERRAND_BUSY_PHASES:
                self.events.log("airside_errand_forced", walker_id=w.id,
                                archetype=w.archetype, flight=w.flight_id,
                                gate=w.gate_id, category=w.errand_cat,
                                poi=w.errand_poi_id, phase=w.phase,
                                departure=round(w.departure, 1))
            self._enqueue_gate(w)
            return
        if w.phase in AWAIT_PHASES:
            # 等待模型期间原地停留；登机硬中断已在上面优先处理，不会被等待卡住。
            self._move_await(w)
            return
        if w.phase == "waiting":
            self._airside_wait(w, rate)
            return
        if w.phase == "toErrand":
            self._walk(w, w.speed * rate)
            if self._arrived(w):
                # 购物：到店先逛（preFree，不占结账台）；其余直接排队
                if w.errand_pre_sec > 0:
                    w.phase = "errandPreFree"
                    w.errand_phase = "errandPreFree"
                    w.dwell = max(1, int(round(w.errand_pre_sec / rate)))
                    self._poi_inside_target(w)
                    self.events.log("airside_errand_arrive", walker_id=w.id,
                                    archetype=w.archetype, flight=w.flight_id,
                                    category=w.errand_cat, poi=w.errand_poi_id,
                                    stage="preFree", sec=round(w.errand_pre_sec))
                else:
                    self._enqueue_poi(w)
            return
        if w.phase == "errandPreFree":
            # 排队前自由活动（逛店）：在店内缓步移动，倒计时结束去排队
            self._roam_at_poi(w, rate)
            if w.dwell > 0:
                w.dwell -= 1
                return
            self._enqueue_poi(w)
            return
        if w.phase == "errandQueue":
            # 位置由 _update_poi_queues 每 tick 按队列排布；旅客向自己队位走
            self._walk(w, w.speed * rate)
            return
        if w.phase == "errandService":
            # 占瓶颈（坑位/桩位/柜台）接受服务
            self._roam_at_poi(w, rate)
            if w.dwell > 0:
                w.dwell -= 1
                return
            self._finish_poi_service(w)
            return
        if w.phase == "errandPostFree":
            # 瓶颈后自由活动（用餐/小坐），已释放 server
            self._roam_at_poi(w, rate)
            if w.dwell > 0:
                w.dwell -= 1
                return
            self._finish_airside_errand(w)
            return
        if w.phase == "errandDwell":
            # 兼容旧的无排队停留（L2 到达层，不产生于 L3 新流程）
            if w.dwell > 0:
                w.dwell -= 1
                return
            self._finish_airside_errand(w)
            return
        if w.phase == "toGate":
            self._walk(w, w.speed * rate)
            if self._arrived(w):
                w.queued_at = w.gate_id
                w.enqueue_seq = self.seq
                self.seq += 1
                w.phase = "queue"
                w.wait_start_tick = self.tick
                w.lane = None
                self.events.log("enqueue", walker_id=w.id, archetype=w.archetype,
                                sp=w.gate_id, flight=w.flight_id)
            return

    # ------------------------------------------------------------------
    # 空侧 POI 差事排队（多 server FCFS，服务时长逐旅客采样）
    # ------------------------------------------------------------------
    def _poi_by_id(self, poi_id):
        return next(p for p in self.airside_pois if p.get("id") == poi_id)

    def _poi_inside_target(self, w):
        poi = self._poi_by_id(w.errand_poi_id)
        w.tx = poi["x"] + self.errand_rng.uniform(6, 16)
        w.ty = poi["y"] + self.errand_rng.uniform(-10, 10)

    def _roam_at_poi(self, w, rate):
        """在 POI 内/座位区缓步随机移动（逛店、用餐、占坑位时的视觉位移）。"""
        if abs(w.tx - w.x) < 3 and abs(w.ty - w.y) < 3:
            self._poi_inside_target(w)
        self._walk(w, w.speed * rate * 0.5)

    def _enqueue_poi(self, w):
        """到达 POI 后进入瓶颈队列（购物为逛完后）。"""
        poi = self._poi_by_id(w.errand_poi_id)
        w.phase = "errandQueue"
        w.errand_phase = "errandQueue"
        w.queued_at = poi["id"]
        w.enqueue_seq = self.seq
        self.seq += 1
        w.lane = None
        w.wait_start_tick = self.tick
        self.events.log("poi_enqueue", walker_id=w.id, archetype=w.archetype,
                        flight=w.flight_id, poi=poi["id"], category=w.errand_cat,
                        wx=round(w.x), wy=round(w.y),
                        queue_len=self._poi_queue_len(poi["id"]))

    def _poi_queue_len(self, poi_id):
        return sum(1 for w in self.walkers
                   if w.phase == "errandQueue" and w.queued_at == poi_id)

    def _poi_wait_hints(self):
        """各 POI 预估排队秒数（此刻走到店大约要等多久）。

        live（真实档）：只数显性队列（排队 + 在服务一半），等价 App 实时排队；
        oracle（全知上界）：再把"在逛店、正走过来"的隐形负载算进来——他们迟早占瓶颈，
            用来消除 live 只看当前结账队列、追着最短队列跑造成的聚集振荡。
        """
        hints = {}
        for poi in self.airside_pois:
            pid = poi.get("id")
            q = sum(1 for w in self.walkers
                    if w.phase == "errandQueue" and w.queued_at == pid)
            ins = sum(1 for w in self.walkers
                      if w.phase == "errandService" and w.queued_at == pid)
            load = q + ins / 2.0
            if self.queue_hint == "oracle":
                # 隐形负载：在途（toErrand）与在逛（preFree，购物/餐饮还没到瓶颈）
                hidden = sum(1 for w in self.walkers
                             if w.phase in ("toErrand", "errandPreFree")
                             and w.errand_poi_id == pid)
                load += hidden
            servers = max(1, er.poi_servers(poi))
            svc_mid = er.timing_mid(poi.get("category", ""))["service"]
            hints[pid] = round(load / servers * svc_mid, 1)
        return hints

    def _update_poi_queues(self):
        """每个 POI 多 server FCFS：排队者按容量放到瓶颈，服务时长逐旅客倒计时。"""
        for poi in self.airside_pois:
            pid = poi.get("id")
            qd = sorted((w for w in self.walkers
                         if w.phase == "errandQueue" and w.queued_at == pid),
                        key=lambda w: w.enqueue_seq)
            if not qd:
                continue
            servers = max(1, er.poi_servers(poi))
            in_service = [w for w in self.walkers
                          if w.phase == "errandService" and w.queued_at == pid]
            col_span = min(6.0, 150.0 / servers)
            # 排队位置：朝西纵深、横向按 server 列散开；纵深到边检线后蛇形折叠，
            # 沿 y 双向展开，长队始终留在空侧，不越过出境边检分界线。
            max_depth = max(1, int((poi["x"] - QUEUE_X_FLOOR) / 4.2))
            per_row = servers * max_depth
            row_w = servers * col_span + 6.0
            for i, w in enumerate(qd):
                row, rem = divmod(i, per_row)
                depth, col = divmod(rem, servers)
                w.tx = poi["x"] - 4.2 * (depth + 1)
                y_base = poi["y"] + (col - (servers - 1) / 2) * col_span
                direction = 1.0 if row % 2 == 0 else -1.0
                magnitude = row // 2 if row % 2 == 0 else (row + 1) // 2
                w.ty = y_base + direction * magnitude * row_w
            free = servers - len(in_service)
            for w in qd[:max(0, free)]:
                self._start_poi_service(w, poi)

    def _start_poi_service(self, w, poi):
        if w.phase != "errandQueue":
            return
        waited = round((self.tick - w.wait_start_tick) * self.sim["simRate"])
        rate = self.sim["simRate"]
        w.phase = "errandService"
        w.errand_phase = "errandService"
        w.lane = None
        w.dwell = max(1, int(round(w.errand_service_sec / rate)))
        self._poi_inside_target(w)
        self.events.log("poi_service_start", walker_id=w.id, archetype=w.archetype,
                        flight=w.flight_id, poi=poi["id"], category=w.errand_cat,
                        wait_sec=waited, service_sec=round(w.errand_service_sec))

    def _finish_poi_service(self, w):
        """瓶颈服务结束：有 postFree（用餐/小坐）则进入，否则整件差事完成。"""
        self.events.log("poi_service_complete", walker_id=w.id, archetype=w.archetype,
                        flight=w.flight_id, poi=w.errand_poi_id,
                        category=w.errand_cat)
        w.queued_at = None
        w.lane = None
        w.enqueue_seq = None
        if w.errand_post_sec > 0:
            rate = self.sim["simRate"]
            w.phase = "errandPostFree"
            w.errand_phase = "errandPostFree"
            w.dwell = max(1, int(round(w.errand_post_sec / rate)))
            self._poi_inside_target(w)
            return
        self._finish_airside_errand(w)

    def _airside_wait(self, w, rate):
        """候机厅：在登机口附近漫游，每隔一段时间做一次差事评估。"""
        if w.dwell > 0:
            w.dwell -= 1
            if abs(w.tx - w.x) < 3 and abs(w.ty - w.y) < 3:
                w.tx, w.ty = self._airside_point(w)
            self._walk(w, w.speed * rate)
            return
        # 四类都做过的旅客：安心在候机厅漫游到登机，不再做差事评估
        # （到计划登机时刻的硬中断不受影响，仍会按时叫去登机口）
        if len(w.errand_done) >= len(er.NEED_CATEGORIES):
            w.dwell = max(1, w.plan_board_tick - self.tick)
            w.tx, w.ty = self._airside_point(w)
            return
        # 焦点旅客：挂起等待模型决定空侧差事意图，不进入规则评估，结果回来前原地等待。
        if w.is_focus and self.enable_focus_llm:
            w.decision_seq += 1
            self.pending_focus.append(
                fc.build_errand_request(w, fc.KIND_AIRSIDE_ERRAND, self.tick))
            w.decision_state = "awaitErrand"
            w.phase = "awaitErrand"
            self._record_focus(w, "候机评估，等待大模型决定是否去办差事")
            self.events.log("focus_await", walker_id=w.id,
                            kind=fc.KIND_AIRSIDE_ERRAND, decision_seq=w.decision_seq)
            return
        # 评估间隔到期：决定要不要去做一件差事
        if self.queue_hint == "random":
            wait_hint, choose_mode = None, "random"
        elif self.queue_hint == "none":
            wait_hint, choose_mode = None, "greedy"
        else:
            # live / oracle / rl 都给显性排队 hint；oracle 另在 _poi_wait_hints 计入隐形负载
            wait_hint, choose_mode = self._poi_wait_hints(), "greedy"
        trace = self._decide_airside(w, wait_hint, choose_mode)
        trace["tick"] = self.tick
        trace["walker_id"] = w.id
        self.events.log("airside_errand_decide", walker_id=w.id,
                        archetype=w.archetype, flight=w.flight_id,
                        gate=w.gate_id, action=trace["action"], trace=trace)
        self._apply_airside_trace(w, trace)

    def _apply_airside_trace(self, w, trace):
        """规则空侧决策生效，普通评估与焦点回退共用。"""
        if trace["action"] == "errand":
            poi = next(p for p in self.airside_pois
                       if p.get("id") == trace["chosen_poi_id"])
            w.errand_cat = trace["chosen_category"]
            w.errand_poi_id = poi["id"]
            w.errand_pre_sec = trace.get("pre_sec", 0.0)
            w.errand_service_sec = trace.get("service_sec", trace["dwell_sec"])
            w.errand_post_sec = trace.get("post_sec", 0.0)
            w.errand_dwell_sec = trace["dwell_sec"]
            w.errand_phase = "toErrand"
            w.phase = "toErrand"
            w.tx = poi["x"] + self.errand_rng.uniform(-5, 5)
            w.ty = poi["y"] + self.errand_rng.uniform(-5, 5)
            return
        # wait：继续候机，过一会儿再评估（不是终态，更不是离场）
        self._reschedule_airside_decide(w, er.AIRSIDE_REEVAL_SEC)

    def _decide_airside(self, w, wait_hint, choose_mode):
        """一次空侧差事决策：混合 RL 模式下临近登机由 DQN 编排，其余走规则。

        与离线 evaluate_errand_tiers 的 hybrid 列同口径：剩余登机时间 < HYBRID_RULE_MIN
        分钟的旅客启用 live 策略，时间充裕的旅客（没有编排压力）走带排队贪心规则。
        任何 RL 异常都静默回退规则，trace 统一带 brain 字段（rl/rule）便于演示后区分。
        """
        if (self.queue_hint == "rl" and self.errand_policy is not None
                and self.errand_policy.available):
            remain_min = (w.plan_board_tick - self.tick) / TICK_PER_MIN
            if remain_min < HYBRID_RULE_MIN:
                try:
                    return self.errand_policy.decide_trace(
                        w.persona, w.needs, w.departure, w.x, w.y, w.speed,
                        self.airside_pois, (w.gate_x, w.gate_y), self.errand_rng,
                        now_tick=self.tick, plan_tick=w.plan_board_tick,
                        done_categories=w.errand_done, wait_hint=wait_hint)
                except Exception:
                    logger.exception("RL 差事决策异常，本旅客回退规则大脑")
        trace = er.decide_airside_errand(
            w.persona, w.needs, w.departure, w.x, w.y, w.speed,
            self.airside_pois, (w.gate_x, w.gate_y), self.errand_rng,
            done_categories=w.errand_done, wait_hint=wait_hint,
            choose_mode=choose_mode)
        trace["brain"] = "rule"
        trace.setdefault("remain_min",
                         round((w.plan_board_tick - self.tick) / TICK_PER_MIN, 2))
        return trace

    def _reschedule_airside_decide(self, w, span_sec):
        """回候机厅继续等，设定下一次差事评估的间隔（w.dwell 复用为评估倒计时）。"""
        rate = self.sim["simRate"]
        w.errand_phase = None
        w.dwell = max(1, int(round(self.errand_rng.uniform(*span_sec) / rate)))
        if abs(w.tx - w.x) < 3 and abs(w.ty - w.y) < 3:
            w.tx, w.ty = self._airside_point(w)

    def _fallback_errand(self, w):
        """空侧回退：清除挂起，直接走规则空侧决策并生效。"""
        w.decision_state = None
        self._record_focus(w, "大模型未及时返回有效决定，按规则决策")
        if self.queue_hint == "random":
            wait_hint, choose_mode = None, "random"
        elif self.queue_hint == "none":
            wait_hint, choose_mode = None, "greedy"
        else:
            wait_hint, choose_mode = self._poi_wait_hints(), "greedy"
        trace = self._decide_airside(w, wait_hint, choose_mode)
        self._apply_airside_trace(w, trace)

    def _apply_errand_decision(self, w, args):
        """空侧差事生效：errand 去办，wait 继续候机。"""
        action = args.get("action")
        if action != "errand":
            w.decision_state = None
            self._record_focus(w, "大模型决定继续候机（%s）" % args.get("reason", ""))
            self.events.log("focus_decide", walker_id=w.id,
                            kind=fc.KIND_AIRSIDE_ERRAND,
                            action="wait", reason=args.get("reason"))
            self._reschedule_airside_decide(w, er.AIRSIDE_REEVAL_SEC)
            return
        category = args.get("category")
        if category not in er.NEED_CATEGORIES:
            self._fallback_errand(w)
            return
        # 规则负责选点与时间校验，点位不可达或时间不够则整体回退。
        trace = self._rule_trace_for_category(w, category)
        if trace is None:
            self._fallback_errand(w)
            return
        w.decision_state = None
        self._record_focus(w, "大模型决定去%s（%s）"
                           % (er.NEED_NAME_ZH[category], args.get("reason", "")))
        self.events.log("focus_decide", walker_id=w.id,
                        kind=fc.KIND_AIRSIDE_ERRAND,
                        action="errand", chosen=category, reason=args.get("reason"))
        self._apply_airside_trace(w, trace)

    def _rule_trace_for_category(self, w, category):
        """按规则就近选空侧 POI 并做三阶段时间校验，返回可生效 trace，不可行返回 None。"""
        gate_xy = (w.gate_x, w.gate_y)
        poi = er.nearest_poi_on_route(
            category, w.x, w.y, gate_xy, self.airside_pois)
        if poi is None:
            return None
        pc = poi.get("category", category)
        mid = er.timing_mid(pc)
        walk_to = math.hypot(poi["x"] - w.x, poi["y"] - w.y) / max(0.1, w.speed)
        walk_gate = math.hypot(gate_xy[0] - poi["x"],
                               gate_xy[1] - poi["y"]) / max(0.1, w.speed)
        total = walk_to + mid["pre"] + mid["service"] + mid["post"] + walk_gate
        dep_after = w.departure + er.DEPARTURE_RATE_PER_SEC * total
        if dep_after > er.DEPARTURE_SAFE:
            return None
        timing = er.sample_errand_timing(pc, self.errand_rng)
        return {
            "action": "errand",
            "chosen_category": category,
            "chosen_poi_id": poi["id"],
            "pre_sec": timing["pre"],
            "service_sec": timing["service"],
            "post_sec": timing["post"],
            "dwell_sec": round(timing["pre"] + timing["service"] + timing["post"], 1),
        }

    def _finish_airside_errand(self, w):
        """一件差事做完：需求清零，回候机厅继续等/继续评估，时间够还能连做下一件。"""
        if w.errand_cat:
            w.needs[w.errand_cat] = 0.0
            if w.errand_cat not in w.errand_done:
                w.errand_done.append(w.errand_cat)
            self.events.log("airside_errand_done", walker_id=w.id,
                            archetype=w.archetype, flight=w.flight_id,
                            category=w.errand_cat, poi=w.errand_poi_id)
        w.errand_cat = None
        w.errand_poi_id = None
        w.errand_pre_sec = w.errand_service_sec = w.errand_post_sec = 0.0
        w.queued_at = None
        w.lane = None
        w.enqueue_seq = None
        w.phase = "waiting"
        self._reschedule_airside_decide(w, er.AIRSIDE_REEVAL_SEC)

    def _update_flight_needs(self):
        """每 tick：四类需求全程累积（陆侧排队/空侧候机都在涨）；登机紧急度按物理倒计时重算。"""
        dt = self.sim["simRate"]
        for w in self.walkers:
            if w.kind != "flight" or w.needs is None:
                continue
            er.grow_needs(w.needs, w.archetype, dt)
            if w.plan_board_tick is not None:
                w.departure = er.departure_from_ticks(
                    self.tick, w.plan_board_tick, TICK_PER_MIN)

    def _airside_point(self, w):
        """候机锚点：以本班机登机口为中心的登机口前候机区（其西侧候机厅一侧）。

        旅客过边检后先向该区域移动，途中/到达后做差事评估；不同登机口（沿 y 排开）
        的旅客自然分流到不同设施，而不是全部停在空侧入口、把西侧厕所/充电桩挤爆。
        刚进门的即时需求（飞行后尿意/手机缺电）在走向登机口的途中就近解决。
        """
        if w.gate_x:
            x = w.gate_x - self.errand_rng.uniform(30, 140)
            y = w.gate_y + self.errand_rng.uniform(-55, 40)
            return max(60.0, x), y
        z = self._zone_by_kind("concourse")
        if not z:
            return w.gate_x - 120, w.gate_y + self._lane_hint(w)
        return self._rand_point(z)

    def _enqueue_gate(self, w):
        w.tx = w.gate_queue_x
        w.ty = w.gate_y + self._lane_hint(w) * 0.4
        w.phase = "toGate"
        self.events.log("to_gate", walker_id=w.id, archetype=w.archetype,
                        flight=w.flight_id, gate=w.gate_id)

    # ------------------------------------------------------------------
    # 登机口排队（单列朝西，登机速率随该航班人数动态归一）
    # ------------------------------------------------------------------
    def _update_gate_queues(self):
        sim_time = self.sim["simRate"]
        for sp in self.gate_sps:
            qd = sorted((w for w in self.walkers
                         if w.phase == "queue" and w.queued_at == sp["id"] and w.airside),
                        key=lambda w: w.enqueue_seq)
            for i, w in enumerate(qd):
                w.x = w.gate_queue_x - i * 4.2
                w.y = w.gate_y + self._lane_hint(w) * 0.4
            if not qd:
                continue
            fl = self.flight_by_id.get(qd[0].flight_id)
            if fl is None or not fl.boarding_open(self.tick):
                continue
            released = min(len(qd), self.gate_rng.poisson(
                (fl.board_rate_per_hour() / 3600) * sim_time))
            for w in qd[:released]:
                self._board(w, fl)

    def _board(self, w, fl):
        fl.boarded += 1
        self.events.log("board", walker_id=w.id, archetype=w.archetype,
                        flight=fl.flight_id, gate=fl.gate_id,
                        boarded=fl.boarded, pax=fl.pax)
        self._remove(w)

    def _finalize_flights(self):
        for fl in self.flights:
            if fl.done:
                continue
            if self.tick < fl.board_close_tick:
                continue
            # 关舱：剩余旅客（含仍在陆侧拥堵未赶上者）全部退出，登机口释放。
            # 已在登机口排队（queue）的人正常登完——登机口不会甩下已在队里的人；
            # 只有关舱时还没到登机口（在道上/店里/陆侧）才算误机晚到。
            remaining = [w for w in self.walkers
                         if w.kind == "flight" and w.flight_id == fl.flight_id]
            if remaining:
                for w in remaining:
                    fl.boarded += 1
                    if w.phase == "queue" and w.queued_at == fl.gate_id:
                        self.events.log("board_gate_close", walker_id=w.id,
                                        archetype=w.archetype, flight=fl.flight_id,
                                        gate=fl.gate_id)
                    else:
                        self.events.log("board_final", walker_id=w.id,
                                        archetype=w.archetype, flight=fl.flight_id,
                                        phase=w.phase,
                                        where=("airside" if w.airside else "landside"))
                    self._remove(w)
            fl.done = True
            self.events.log("flight_close", flight=fl.flight_id, gate=fl.gate_id,
                            pax=fl.pax, boarded=fl.boarded)
        # 回收已关舱一段时间的航班，避免无限增长（同步释放索引引用）
        keep = []
        for fl in self.flights:
            if fl.done and self.tick - fl.board_close_tick > RETAIN_TICKS:
                self.flight_by_id.pop(fl.flight_id, None)
            else:
                keep.append(fl)
        self.flights = keep

    # ------------------------------------------------------------------
    # 出发流程收尾：边检服务完即进入空侧（不是离场）
    # ------------------------------------------------------------------
    def _errands_enabled(self, w):
        return False  # 航班旅客在 L3 不走 L2 到达层的差事/离场流程

    def _set_exit(self, w):
        # departure flow 最后一步（出境边检）服务完：进入空侧候机
        if w.kind == "flight":
            self._enter_airside(w)
        else:
            super()._set_exit(w)

    def _enter_airside(self, w):
        w.airside = True
        w.queued_at = None
        w.lane = None
        w.enqueue_seq = None
        w.phase = "waiting"
        w.errand_phase = None
        w.errand_cat = None
        w.errand_poi_id = None
        w.tx, w.ty = self._airside_point(w)
        # 先安顿（走向候机厅）再做第一次差事评估；dwell 复用为评估倒计时
        rate = self.sim["simRate"]
        w.dwell = max(1, int(round(
            self.errand_rng.uniform(*er.AIRSIDE_FIRST_REEVAL_SEC) / rate)))
        waited = None
        if w.wait_start_tick is not None:
            waited = round((self.tick - w.wait_start_tick) * self.sim["simRate"])
        self.events.log("airside", walker_id=w.id, archetype=w.archetype,
                        flight=w.flight_id, clearance=w.clearance_type,
                        emig_wait_sec=waited, departure=round(w.departure, 1),
                        needs={c: round(w.needs[c], 2) for c in er.NEED_CATEGORIES})

    # ------------------------------------------------------------------
    # 推流需要的视图：包含陆侧服务点 + 登机口
    # ------------------------------------------------------------------
    def service_point_defs(self):
        return list(self.floor.get("servicePoints", [])) + list(self.gate_sps)

    def _cleanup(self):
        # 安全网：cohort 旅客由航班关舱兜底清理（不会泄漏）。
        # 阈值放宽到覆盖 L3 实际 zone（主区 y 至 -335、商业带至 145），避免误删正常排队者。
        for w in list(self.walkers):
            if w.x < -520 or w.x > 520 or w.y < -360 or w.y > 200:
                self._remove(w)
