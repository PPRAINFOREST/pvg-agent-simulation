"""出发航班 cohort（L3 国际出发）：同一航班的旅客集中投放、共享登机倒计时。

设计共识（grill-me 定稿）：
- 航班是显式实体（航班号 / 起飞时刻 T / 绑定登机口 / 人数）。
- 旅客在 [T−180, T−45] 分钟按各自人格的提前到达均值陆续到达，非同秒集中。
- 登机窗 [T−45, T−15] 在登机口排队登机、逐个消失，关舱后登机口释放。
- 这里只做"空侧→登机"的时间结构；值机/安检/边检等陆侧服务点在切片③接入。
- 全部为纯函数 / 纯数据（rng 注入），不依赖引擎状态，便于单测与离线沙盘复用。
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

# 仿真：1 tick = simRate 秒（simRate=3，即 1 分钟 = 20 tick）
SEC_PER_TICK = 3
TICK_PER_MIN = 60 // SEC_PER_TICK

# 提前到达投放窗（相对起飞时刻，分钟）
AHEAD_OPEN_MIN = 180     # 最早提前 3 小时开始有人到
AHEAD_CLOSE_MIN = 45     # 最晚起飞前 45 分钟到齐（进入登机窗）
# 登机窗（相对起飞时刻，分钟）
BOARD_OPEN_MIN = 45      # 起飞前 45 分钟开始登机
BOARD_CLOSE_MIN = 15     # 起飞前 15 分钟关舱
# 旅客计划起身前往登机口的时刻（相对起飞，分钟）：多数在登机窗刚开放后不久前往
BOARD_AHEAD_MU = 42.0
BOARD_AHEAD_SIGMA = 4.0
# 登机口把一个航班的人自然登完的有效服务时长（分钟）：留 7 分钟余量消化
# poisson 尾差，使排尾旅客（约 T-30 才到队）也能在关舱前自然登完，
# 而不是依赖关舱兜底；登机过程仍持续约 20 分钟、呈现窄窗聚集
BOARD_SERVICE_MIN = 20.0

# 六类人群提前到达均值（μ 分钟 / σ 分钟）：家庭/首访/老人早到，商务/学生/中转晚到
AHEAD_MIN = {
    "family_with_kids":   (165.0, 15.0),
    "elderly_group":      (160.0, 15.0),
    "first_time_foreign": (155.0, 18.0),
    "business_frequent":  (85.0, 15.0),
    "young_student":      (80.0, 18.0),
    "transfer_rushed":    (70.0, 20.0),
}

# 出发场景通关类型比例（legacy，切片③~⑥标定）：外籍约三成走人工。
# 切片⑦起改用 sample_nationality_clearance 的国籍/资格两级采样（可配置）。
FOREIGN_MANUAL_SHARE = 0.30

# 外籍中持电子护照 / 符合自助通关条件、可走自助的比例（缺省，可被 personas.json 覆盖）
DEFAULT_FOREIGN_EGO_SHARE = 0.35
# 边检后步行到登机口并完成登机的标称时间（分钟）：分流点紧急度与误机判定共用
SPLIT_GATE_WALK_MIN = 12.0


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def sample_ahead_min(archetype: str, rng: random.Random) -> int:
    """该旅客提前多少分钟到达（相对起飞时刻），截断到投放窗内。"""
    mu, sd = AHEAD_MIN[archetype]
    return int(round(_clamp(rng.gauss(mu, sd), AHEAD_CLOSE_MIN, AHEAD_OPEN_MIN)))


def sample_board_ahead_min(rng: random.Random) -> int:
    """旅客计划在起飞前多少分钟起身前往登机口（必在登机窗内）。"""
    return int(round(_clamp(rng.gauss(BOARD_AHEAD_MU, BOARD_AHEAD_SIGMA),
                            BOARD_CLOSE_MIN + 2, BOARD_OPEN_MIN)))


def sample_clearance_type(rng: random.Random) -> str:
    """通关类型：manual（外籍人工）/ ego（自助）。切片③~⑥的 legacy 采样。"""
    return "manual" if rng.random() < FOREIGN_MANUAL_SHARE else "ego"


def sample_nationality_clearance(archetype: str, nat_cfg: dict | None,
                                 rng: random.Random) -> tuple[str, str]:
    """国籍 + 外籍自助资格两级采样（切片⑦ RL 分流前置）。

    先按 archetype 抽国籍，再决定外籍的通关方式：
      - ("foreign", "manual") 无自助资格外籍（刚需人工，自助通道被屏蔽）
      - ("foreign", "ego")    持电子护照/符合条件的可自助外籍（两池都能走，多偏人工）
      - ("cn", "ego")         中国公民（均可自助，最终选哪池看等待/偏好/推荐）

    中国公民不再被强制偏好自助：ego_preference 交给人群分布，平峰也会走人工。
    """
    nat_cfg = nat_cfg or {}
    shares = nat_cfg.get("foreignShareByArchetype", {})
    foreign_share = float(shares.get(archetype, 0.0))
    foreign_ego_share = float(nat_cfg.get("foreignEgoShare", DEFAULT_FOREIGN_EGO_SHARE))
    if rng.random() < foreign_share:
        clearance = "ego" if rng.random() < foreign_ego_share else "manual"
        return "foreign", clearance
    return "cn", "ego"


def split_urgency(now_tick: int, plan_board_tick: int,
                  tick_per_min: float = TICK_PER_MIN,
                  gate_walk_min: float = SPLIT_GATE_WALK_MIN) -> float:
    """分流点（出境边检）物理紧急度 0-1：距"必须完成边检再赶往登机口"的余量。

    deadline = 计划起身前往登机口时刻 − 边检后步行标称时间。
    余量 60 分钟→0，30 分钟→0.5，0→1（与 departure_from_ticks 同一 60 分钟斜率）。
    越赶飞机的人对排队越敏感，会在分流点自主涌向更快的自助通道。
    """
    deadline_tick = plan_board_tick - gate_walk_min * tick_per_min
    remaining_min = (deadline_tick - now_tick) / tick_per_min
    return round(_clamp(1.0 - remaining_min / 60.0, 0.0, 1.0), 3)


@dataclass
class PaxPlan:
    """一位航班旅客的出生时刻与计划（出生前的计划，出生后由 Walker 承载）。"""
    archetype: str
    spawn_tick: int
    plan_board_tick: int
    clearance_type: str
    nationality: str = "cn"


@dataclass
class Flight:
    """一架航班及其登机口、人员计划与进度。"""
    flight_id: str
    gate_no: int
    gate_x: float
    gate_y: float
    queue_x: float
    depart_tick: int
    pax: int
    plans: list[PaxPlan] = field(default_factory=list)
    spawn_cursor: int = 0
    boarded: int = 0
    done: bool = False

    @property
    def gate_id(self) -> str:
        return "gate_%d" % self.gate_no

    @property
    def spawn_open_tick(self) -> int:
        return self.depart_tick - AHEAD_OPEN_MIN * TICK_PER_MIN

    @property
    def board_open_tick(self) -> int:
        return self.depart_tick - BOARD_OPEN_MIN * TICK_PER_MIN

    @property
    def board_close_tick(self) -> int:
        return self.depart_tick - BOARD_CLOSE_MIN * TICK_PER_MIN

    def board_rate_per_hour(self) -> float:
        """让本航班在登机窗内大致均匀登完（逻辑缩放速率，与缩放人数同口径）。

        缩放后的 30~50 人代表真实 ~300 人，服务速率同口径缩放，
        使一个登机口的登机过程持续约 20 分钟（呈现真实窄窗聚集）。
        速率按 BOARD_SERVICE_MIN（20 分钟）归一，留出关舱前的余量消化
        随机波动，避免"期望恰好等于人数"导致排尾必然登不完。
        """
        window_hours = BOARD_SERVICE_MIN / 60.0
        return self.pax / max(0.1, window_hours)

    def due_spawns(self, now_tick: int) -> list[PaxPlan]:
        """返回到当前时刻应当出生的旅客计划（plans 已按 spawn_tick 升序）。"""
        out = []
        while self.spawn_cursor < len(self.plans):
            p = self.plans[self.spawn_cursor]
            if p.spawn_tick > now_tick:
                break
            out.append(p)
            self.spawn_cursor += 1
        return out

    def boarding_open(self, now_tick: int) -> bool:
        return self.board_open_tick <= now_tick < self.board_close_tick
