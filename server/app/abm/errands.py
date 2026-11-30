"""边检后需求状态机：四类差事 + 离场紧急度（规则驱动，参数可离线标定）。

设计共识（grill-me 定稿）
- 四个任务需求 toilet / shop / food / charge 取值 0~1，随时间累积，满足后清零重新涨；
  充电带落地随机初值（手机剩余电量参差不齐）。
- 离场紧急度 departure 取值 0~100，全程以相同速度上涨（物理倒计时，初始 0 约 60 分钟
  到 100%），人与人的差别只在初始均值/方差——这反映“提前规划的能力”。
- 只有过完边检、进入行李厅/到达大厅后才允许满足需求；边检前需求也在涨，但没有差事可做。
- 需求超过自身阈值后按概率触发：越急越可能去，紧急度越高越会忍住。
- 接每件差事前估算“走过去 + 停留 + 走回离场点”的耗时，若做完紧急度会越过安全线就放弃
  （或换成更省时的），这就是“上厕所前会想到还来不来得及”。
- departure 到 100% 是硬中断，立刻放下一切离场。
- 海关后按固定比例分流：普通出口（迎客区）与电梯/扶梯（去停车场/地铁/出租车，离场口）。

本模块全部为纯函数（rng 注入），不依赖引擎状态，便于单测、离线导出与以后接 RL/大模型标定。
所有数值（初始分布、需求倾向、停留时长、分流比例）第一版规则写死，后续统一进离线标定。
"""
from __future__ import annotations

import math
import random

# 四类任务需求（需求类别 -> 对应 POI 的 category 列表）
NEED_CATEGORIES = ("toilet", "shop", "food", "charge")
POI_CATEGORY_MAP = {
    "toilet": ["toilet"],
    "shop": ["shop"],
    "food": ["food", "drink"],
    "charge": ["charge"],
}
NEED_NAME_ZH = {
    "toilet": "上厕所",
    "shop": "买点东西",
    "food": "吃饭或喝杯咖啡",
    "charge": "给手机充电",
}

# 离场紧急度：物理倒计时（人人相同）
DEPARTURE_FULL_MIN = 60          # 初始 0 涨到 100% 所需分钟
DEPARTURE_RATE_PER_SEC = 100.0 / (DEPARTURE_FULL_MIN * 60.0)
DEPARTURE_SAFE = 94.0            # 接差事的安全线：做完（含回程）紧急度不得超过它
DEPARTURE_HARD = 100.0           # 硬中断线

# 六类人群“落地时”的初始紧急度（μ 均值 / σ 方差，0~100）。
# 该值按真实场地尺度标定：落地到过海关需横穿约 720m（约 9 分钟）加等行李/边检，
# 固定消耗约 10~12 分钟（紧急度 +17~21）。因此这里的 μ 已扣除该固定消耗，
# 使“过海关进入自由活动时”的紧急度落在预期差事窗口：中转最赶、老人/带娃最从容。
# 均值=行程固有紧张+规划能力，方差=不确定性（带娃/首访意外多，σ 大）。
DEPARTURE_INIT = {
    "transfer_rushed":     (63.0, 8.0),
    "young_student":       (45.0, 14.0),
    "business_frequent":   (30.0, 8.0),
    "first_time_foreign":  (22.0, 14.0),
    "elderly_group":       (17.0, 10.0),
    "family_with_kids":    (15.0, 18.0),
}

# 任务需求的基础满刻度时间（分钟）：mult=1 时，一个需求从 0 涨到 1 所需时间
NEED_BASE_FULL_MIN = 25.0

# 六类 × 四需求的人格画像：(增长率乘子 mult, 触发阈值 threshold)
# mult 大=涨得快，threshold 低=更容易决定去；这是“人群差异”，可被离线标定。
NEED_PROFILES = {
    "transfer_rushed": {
        "toilet": (1.20, 0.40), "shop": (0.30, 0.70),
        "food":   (0.22, 0.75), "charge": (0.90, 0.50),
    },
    "young_student": {
        "toilet": (1.0, 0.45), "shop": (1.80, 0.35),
        "food":   (1.40, 0.40), "charge": (1.60, 0.32),
    },
    "business_frequent": {
        "toilet": (1.0, 0.45), "shop": (0.50, 0.60),
        "food":   (1.0, 0.45), "charge": (1.20, 0.40),
    },
    "first_time_foreign": {
        "toilet": (1.30, 0.40), "shop": (1.40, 0.40),
        "food":   (1.0, 0.45), "charge": (1.30, 0.40),
    },
    "elderly_group": {
        "toilet": (1.70, 0.32), "shop": (0.30, 0.70),
        "food":   (0.30, 0.70), "charge": (0.30, 0.70),
    },
    "family_with_kids": {
        "toilet": (1.70, 0.32), "shop": (1.30, 0.40),
        "food":   (1.0, 0.45), "charge": (0.80, 0.50),
    },
}

# 充电落地初值上限（手机用得多的人群更容易一落地就缺电），初值=uniform(0, 该值)
CHARGE_INIT_MAX = {
    "transfer_rushed": 0.50,
    "young_student": 0.65,
    "business_frequent": 0.60,
    "first_time_foreign": 0.55,
    "elderly_group": 0.25,
    "family_with_kids": 0.45,
}

# 厕所落地初值区间：长途飞行后普遍有一定尿意，属生理需求，人群差异小
TOILET_INIT = (0.15, 0.45)

# 四类差事到点后的客观停留时长（秒，随机区间，不随紧急度压缩）
DWELL_SEC = {
    "toilet": (40, 90),
    "charge": (120, 240),
    "shop": (180, 360),
    "food": (480, 900),
}

# ======================================================================
# 空侧差事三阶段模型（切片⑧，配合 POI 排队）：
#   pre  = 排队前的自由活动（不占瓶颈、不排队）：购物到店先逛
#   service = 瓶颈服务（占有限坑位/桩位/柜台，产生排队）
#   post = 瓶颈后的自由活动（不占瓶颈）：餐饮点完餐坐下用餐
# key 用 POI category（food 需求可落到 food/drink 两类 POI，时长不同）。
# 排队只发生在 service 前；但 pre/service/post 全程计入登机时间预算。
# ======================================================================
ERRAND_TIMING = {
    # 波峰排队的主要是洗手间（含洗手/整理，女性占用更久）；服务时间按混合性别
    # 出港波峰标定，坑位收紧到 8/6/6，使波峰单洗手间出现 8~12 人短队、波谷散去。
    "toilet": {"pre": (0, 0),       "service": (70, 130),  "post": (0, 0)},
    # 空侧充电多为"补电到够用"（扫码/联系/登机牌），不是充满；高峰热门点仍会排队
    "charge": {"pre": (0, 0),       "service": (120, 220), "post": (0, 0)},
    "shop":   {"pre": (120, 300),   "service": (30, 60),   "post": (0, 0)},
    "food":   {"pre": (0, 0),       "service": (40, 80),   "post": (400, 800)},
    "drink":  {"pre": (0, 0),       "service": (30, 60),   "post": (120, 300)},
}
# 每个 POI 的默认瓶颈并行容量（坑位/桩位/点餐或结账台数）；可被 venue POI 的 servers 覆盖。
# 脉冲校准后：入口主厕所在 venue 里更大（wc1=12），此处是无显式配置时的兜底。
ERRAND_SERVERS = {
    "toilet": 8,
    "charge": 10,
    "shop": 3,
    "food": 4,
    "drink": 2,
}


def poi_servers(poi: dict) -> int:
    """该 POI 的瓶颈并行容量（venue 配 servers 优先，否则按类别取默认）。"""
    if poi.get("servers"):
        return int(poi["servers"])
    return ERRAND_SERVERS.get(poi.get("category"), 2)


def _sample_span(span, rng: random.Random) -> float:
    lo, hi = span
    if hi <= lo:
        return float(lo)
    return round(rng.uniform(lo, hi), 1)


def sample_errand_timing(poi_category: str, rng: random.Random) -> dict:
    """采样某类 POI 一次差事的三阶段秒数 {pre, service, post}。"""
    tm = ERRAND_TIMING.get(poi_category, {"pre": (0, 0), "service": (60, 60),
                                         "post": (0, 0)})
    return {
        "pre": _sample_span(tm["pre"], rng),
        "service": _sample_span(tm["service"], rng),
        "post": _sample_span(tm["post"], rng),
    }


def timing_mid(poi_category: str) -> dict:
    """某类 POI 三阶段的区间中值（用于规则版时间预算估算，不含随机）。"""
    tm = ERRAND_TIMING.get(poi_category, {"pre": (0, 0), "service": (60, 60),
                                          "post": (0, 0)})
    return {k: (v[0] + v[1]) / 2.0 for k, v in tm.items()}

# 海关后离场分流：走电梯/扶梯（垂直交通）的比例，其余走普通出口
VERTICAL_EXIT_SHARE = 0.5
# 电梯/扶梯口等待聚集时长（秒）
VERTICAL_WAIT_SEC = (15, 40)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def need_rate_per_sec(archetype: str, category: str) -> float:
    """某人群某类需求的每秒增长率（0~1）。"""
    mult, _ = NEED_PROFILES[archetype][category]
    return mult / (NEED_BASE_FULL_MIN * 60.0)


def init_departure(archetype: str, rng: random.Random) -> float:
    """落地时的离场紧急度：按规划能力的人群分布抽样（封顶 90，留出决策空间）。"""
    mu, sd = DEPARTURE_INIT[archetype]
    return round(_clamp(rng.gauss(mu, sd), 0.0, 90.0), 2)


def init_needs(archetype: str, rng: random.Random) -> dict:
    """落地时四类需求初值：厕所（飞行憋尿）与充电随机，购物/餐饮从 0 开始（在商业带激发）。"""
    out = {}
    for cat in NEED_CATEGORIES:
        if cat == "charge":
            out[cat] = round(rng.random() * CHARGE_INIT_MAX[archetype], 3)
        elif cat == "toilet":
            out[cat] = round(rng.uniform(*TOILET_INIT), 3)
        else:
            out[cat] = 0.0
    return out


def grow(needs: dict, departure: float, archetype: str, dt_sec: float) -> float:
    """推进一个步长（秒）：四类需求与紧急度同涨；返回新的紧急度。"""
    for cat in NEED_CATEGORIES:
        needs[cat] = min(1.0, needs[cat] + need_rate_per_sec(archetype, cat) * dt_sec)
    return min(DEPARTURE_HARD, departure + DEPARTURE_RATE_PER_SEC * dt_sec)


def nearest_poi(category: str, x: float, y: float, pois: list) -> dict | None:
    """该需求下距离当前位置最近的点位。"""
    cats = POI_CATEGORY_MAP[category]
    cands = [p for p in pois if p.get("category") in cats]
    if not cands:
        return None
    return min(cands, key=lambda p: (p["x"] - x) ** 2 + (p["y"] - y) ** 2)


def nearest_poi_on_route(category: str, x: float, y: float, gate_xy: tuple,
                         pois: list) -> dict | None:
    """空侧选点：沿「当前位置 → 登机口」路径选总绕行最小的点（顺路、不折返）。

    绕行 detour = 人→店 + 店→登机口 − 人→登机口（≥0，=0 表示店在顺路直线上）。
    这是没有 App 排队信息的旅客也会做的朴素选择：知道最终要回登机口，不专挑
    入口旁的点折返。绕行相同取离人更近的（先经过的）。仍然不看排队——那是 App
    信息优势（带排队贪心基线 / RL）的部分。
    """
    cats = POI_CATEGORY_MAP[category]
    cands = [p for p in pois if p.get("category") in cats]
    if not cands:
        return None
    direct = math.hypot(gate_xy[0] - x, gate_xy[1] - y)

    def key(p):
        walk_to = math.hypot(p["x"] - x, p["y"] - y)
        walk_gate = math.hypot(gate_xy[0] - p["x"], gate_xy[1] - p["y"])
        detour = walk_to + walk_gate - direct
        return (round(detour, 1), round(walk_to, 1))

    return min(cands, key=key)


def choose_exit(archetype: str, rng: random.Random) -> str:
    """海关后离场方式：'vertical'（电梯/扶梯去交通中心）或 'exit'（普通出口/迎客区）。

    第一版固定比例，保留 archetype 参数以便以后按人群（地铁/打车/被接）标定。
    """
    return "vertical" if rng.random() < VERTICAL_EXIT_SHARE else "exit"


def sample_dwell_sec(category: str, rng: random.Random) -> float:
    lo, hi = DWELL_SEC[category]
    return round(rng.uniform(lo, hi), 1)


def _poi_name(poi: dict) -> str:
    n = poi.get("name")
    return n.get("zh", poi.get("id")) if isinstance(n, dict) else str(poi.get("id"))


def decide_errand(persona, needs: dict, departure: float, x: float, y: float,
                  speed: float, pois: list, exit_target: tuple, exit_via: str,
                  rng: random.Random) -> dict:
    """边检后自由活动窗口的一次差事决策（纯函数，不改动 needs/departure）。

    返回 {"action": "errand",...} 或 {"action": "leave",...}，均带完整可解释 trace：
    各需求值、候选点位、往返与停留耗时、预测做完的紧急度、时间是否够、概率掷骰、中文思考。
    """
    archetype = persona.archetype
    name = persona.name_i18n.get("zh", "旅客")
    # 超过自身阈值的需求，按强烈程度从高到低考虑
    over = [c for c in NEED_CATEGORIES
            if needs[c] >= NEED_PROFILES[archetype][c][1]]
    over.sort(key=lambda c: needs[c], reverse=True)

    rows = []
    chosen = None
    for cat in over:
        _, thr = NEED_PROFILES[archetype][cat]
        poi = nearest_poi(cat, x, y, pois)
        if poi is None:
            continue
        walk_to = math.hypot(poi["x"] - x, poi["y"] - y) / max(0.1, speed)
        dwell = sample_dwell_sec(cat, rng)
        walk_back = math.hypot(exit_target[0] - poi["x"],
                               exit_target[1] - poi["y"]) / max(0.1, speed)
        total = walk_to + dwell + walk_back
        dep_after = departure + DEPARTURE_RATE_PER_SEC * total
        time_ok = dep_after <= DEPARTURE_SAFE
        # 概率：需求越满越想去，紧急度越高越压意愿
        want = _clamp(0.50 + (needs[cat] - thr) * 1.0, 0.10, 0.95)
        if cat == "toilet":
            # 生理刚需：赶飞机也得去，紧急度对意愿的压制弱于购物/餐饮
            urgency_damp = _clamp(1.10 - 0.5 * departure / 100.0, 0.45, 1.0)
        else:
            urgency_damp = _clamp(1.15 - departure / 100.0, 0.15, 1.0)
        accept_prob = round(want * urgency_damp, 3)
        roll = round(rng.random(), 3)
        accepted = time_ok and roll < accept_prob
        row = {
            "category": cat, "category_zh": NEED_NAME_ZH[cat],
            "need": round(needs[cat], 2), "threshold": thr,
            "poi_id": poi.get("id"), "poi_name": _poi_name(poi),
            "walk_to_sec": round(walk_to), "dwell_sec": round(dwell),
            "walk_back_sec": round(walk_back), "total_sec": round(total),
            "dep_after": round(dep_after, 1), "time_ok": time_ok,
            "accept_prob": accept_prob, "roll": roll, "accepted": accepted,
            "skip_reason": ("来不及" if not time_ok else None),
        }
        rows.append(row)
        if accepted and chosen is None:
            chosen = (cat, poi, dwell, row)

    trace = {
        "archetype": archetype,
        "persona_name": persona.name_i18n,
        "departure": round(departure, 1),
        "needs": {c: round(needs[c], 2) for c in NEED_CATEGORIES},
        "exit_via": exit_via,
        "candidates": rows,
    }

    if chosen is not None:
        cat, poi, dwell, row = chosen
        trace["action"] = "errand"
        trace["chosen_category"] = cat
        trace["chosen_poi_id"] = poi.get("id")
        trace["chosen_poi_name"] = _poi_name(poi)
        trace["dwell_sec"] = dwell
        trace["reason_zh"] = _reason_errand(name, cat, _poi_name(poi), row, departure)
        return trace

    trace["action"] = "leave"
    trace["reason_zh"] = _reason_leave(name, departure, rows)
    return trace


def _reason_errand(name: str, cat: str, poi_name: str, row: dict, departure: float) -> str:
    s = [f"我是{name}，入境手续办完了。"]
    s.append(f"我现在有点想{NEED_NAME_ZH[cat]}（需求{round(row['need'], 2)}）。")
    s.append(f"最近的是{poi_name}，走过去约{row['walk_to_sec']}秒、"
             f"待约{row['dwell_sec']}秒、再走回离开的地方约{row['walk_back_sec']}秒。")
    s.append(f"我估了下，这样办完离场紧急度才到{row['dep_after']}%，还没到必须走的火候"
             f"（现在{round(departure)}%），来得及，先去办。")
    return "".join(s)


def _reason_leave(name: str, departure: float, rows: list) -> str:
    s = [f"我是{name}。"]
    if departure >= DEPARTURE_HARD:
        s.append("离场时间到了，什么都顾不上，赶紧出关。")
        return "".join(s)
    too_late = [r for r in rows if not r["time_ok"]]
    if not rows:
        s.append("眼下没什么非办不可的需求，直接出关离开。")
    elif too_late and len(too_late) == len(rows):
        r = too_late[0]
        s.append(f"我本来想{r['category_zh']}，可办完整件事离场紧急度会到{r['dep_after']}%，"
                 f"怕是来不及，只好先出关。")
    else:
        # 时间够但都没下决定去（忍住了）
        r = rows[0]
        s.append(f"虽然想{r['category_zh']}，但也没那么急，我还是先往外走，不绕这一趟了。")
    return "".join(s)


# ======================================================================
# 出发场景（L3 国际出发空侧候机）：同一套四类需求，回程锚点换成"本班机登机口"
# ======================================================================
# 空侧候选 POI 只取出境边检以东（x 不小于该值）；边检以西的陆侧店不可达。
AIRSIDE_X_MIN = 50.0
# 候机时两次差事评估之间的间隔（秒）：不是每 tick 都决定，先逛一会儿再想要不要去
AIRSIDE_REEVAL_SEC = (45, 120)
# 刚进空侧先安顿（走向候机厅）再做第一次评估的间隔
AIRSIDE_FIRST_REEVAL_SEC = (30, 60)


def airside_pois_of(pois: list, x_min: float = AIRSIDE_X_MIN) -> list:
    """空侧可达 POI：出境边检以东（退税点 category 不在四类需求内，选点时会自动忽略）。"""
    return [p for p in pois if p.get("x", -1e9) >= x_min]


def grow_needs(needs: dict, archetype: str, dt_sec: float) -> None:
    """只推进四类需求（登机紧急度另由物理倒计时重算，不在这里累加）。"""
    for cat in NEED_CATEGORIES:
        needs[cat] = min(1.0, needs[cat] + need_rate_per_sec(archetype, cat) * dt_sec)


def departure_from_ticks(now_tick: int, plan_board_tick: int,
                         tick_per_min: float = 20.0) -> float:
    """登机紧急度的物理倒计时：由"距计划起身前往登机口的剩余时间"直接决定。

    剩 60 分钟→0，剩 30 分钟→50，剩 10 分钟→83，到计划登机时刻→100。
    人群差异不在这里抽样：早到人群（家庭/老人/首访）进空侧时剩余多、紧急度天然低；
    晚到人群（商务/学生/中转）进空侧就没剩多少时间、紧急度天然高。
    """
    remaining_min = (plan_board_tick - now_tick) / tick_per_min
    return round(_clamp(100.0 - remaining_min * (100.0 / DEPARTURE_FULL_MIN),
                        0.0, DEPARTURE_HARD), 1)


def decide_airside_errand(persona, needs: dict, departure: float, x: float, y: float,
                          speed: float, pois: list, gate_xy: tuple,
                          rng: random.Random, done_categories=(),
                          wait_hint=None, choose_mode="greedy") -> dict:
    """空侧候机期间的一次差事决策（纯函数，不改动 needs/departure）。

    与到达层 decide_errand 的区别：
    - 回程锚点不是"离开机场的出口"，而是本班机登机口（gate_xy）；
    - 保守按"做完差事直接从店里走到登机口"估时，保证任何时候做完都赶得上；
    - 差事时间分三阶段：pre 自由活动 + queue 排队 + service 瓶颈 + post 自由活动，
      按 POI category（food/drink）分别取时；
    - wait_hint 为 {poi_id: 预估排队秒数}（App 实时排队），不传则规则版"盲选"，
      时间预算里排队记 0（即只看最近、看不到排队，这是现状基线）；
    - 决策"不去"是继续候机（wait，非终态），过一会儿还会再评估，不是离开机场；
    - 一次候机里每类差事原则上只做一次，已做过的类别（done_categories）不再候选。
    返回 action="errand" 或 action="wait"，均带完整中文 trace。
    """
    archetype = persona.archetype
    name = persona.name_i18n.get("zh", "旅客")
    done = set(done_categories or ())
    over = [c for c in NEED_CATEGORIES
            if needs[c] >= NEED_PROFILES[archetype][c][1] and c not in done]
    over.sort(key=lambda c: needs[c], reverse=True)

    rows = []
    chosen = None
    hints = wait_hint or {}
    for cat in over:
        _, thr = NEED_PROFILES[archetype][cat]
        cat_pois = [p for p in pois if p.get("category") in POI_CATEGORY_MAP[cat]]
        # random 基线：候选点随机打乱后取第一个（下界，不看距离/排队）；
        # greedy（现状/带排队/oracle）：对每个候选点按"步行到店 + 排队预估"综合成本
        # 选最快的点，赶得上（做完不超安全线）的点始终排在来不及的点前面。
        #   无 wait_hint（现状）：queue_wait 恒为 0，cost 只看步行 → 等价就近；
        #   有 wait_hint：绕开长队、走向闲置点，最近点来不及则改去更远但赶得上的点。
        if choose_mode == "random":
            rng.shuffle(cat_pois)
        best = None
        for poi in cat_pois:
            pc = poi.get("category", cat)
            mid = timing_mid(pc)
            walk_to = math.hypot(poi["x"] - x, poi["y"] - y) / max(0.1, speed)
            walk_gate = math.hypot(gate_xy[0] - poi["x"],
                                   gate_xy[1] - poi["y"]) / max(0.1, speed)
            queue_wait = float(hints.get(poi.get("id"), 0.0))
            total = walk_to + mid["pre"] + queue_wait + mid["service"] + mid["post"] + walk_gate
            dep_after = departure + DEPARTURE_RATE_PER_SEC * total
            time_ok = dep_after <= DEPARTURE_SAFE
            cost_key = (0 if time_ok else 1, round(walk_to + queue_wait, 1))
            take = best is None or (choose_mode != "random" and cost_key < best[0])
            if take:
                best = (cost_key, poi, pc, mid, walk_to, walk_gate,
                        queue_wait, total, dep_after, time_ok)
        if best is None:
            continue
        _, poi, pc, mid, walk_to, walk_gate, queue_wait, total, dep_after, time_ok = best
        # 概率：需求越满越想去，紧急度越高越压意愿（厕所为刚需，压制更弱）
        want = _clamp(0.50 + (needs[cat] - thr) * 1.0, 0.10, 0.95)
        if cat == "toilet":
            urgency_damp = _clamp(1.10 - 0.5 * departure / 100.0, 0.45, 1.0)
        else:
            urgency_damp = _clamp(1.15 - departure / 100.0, 0.15, 1.0)
        accept_prob = round(want * urgency_damp, 3)
        roll = round(rng.random(), 3)
        accepted = time_ok and roll < accept_prob
        row = {
            "category": cat, "category_zh": NEED_NAME_ZH[cat],
            "poi_category": pc,
            "need": round(needs[cat], 2), "threshold": thr,
            "poi_id": poi.get("id"), "poi_name": _poi_name(poi),
            "walk_to_sec": round(walk_to),
            "pre_sec": round(mid["pre"]), "queue_wait_sec": round(queue_wait),
            "service_sec": round(mid["service"]), "post_sec": round(mid["post"]),
            "walk_gate_sec": round(walk_gate), "total_sec": round(total),
            "dep_after": round(dep_after, 1), "time_ok": time_ok,
            "accept_prob": accept_prob, "roll": roll, "accepted": accepted,
            "skip_reason": ("来不及回登机口" if not time_ok else None),
        }
        rows.append(row)
        if accepted and chosen is None:
            chosen = (cat, poi, row)

    trace = {
        "archetype": archetype,
        "persona_name": persona.name_i18n,
        "departure": round(departure, 1),
        "needs": {c: round(needs[c], 2) for c in NEED_CATEGORIES},
        "gate": {"x": round(gate_xy[0], 1), "y": round(gate_xy[1], 1)},
        "done": sorted(done),
        "candidates": rows,
    }

    if chosen is not None:
        cat, poi, row = chosen
        pc = poi.get("category", cat)
        timing = sample_errand_timing(pc, rng)
        trace["action"] = "errand"
        trace["chosen_category"] = cat
        trace["chosen_poi_id"] = poi.get("id")
        trace["chosen_poi_name"] = _poi_name(poi)
        trace["chosen_poi_category"] = pc
        trace["pre_sec"] = timing["pre"]
        trace["service_sec"] = timing["service"]
        trace["post_sec"] = timing["post"]
        trace["dwell_sec"] = round(timing["pre"] + timing["service"] + timing["post"], 1)
        trace["servers"] = poi_servers(poi)
        trace["reason_zh"] = _reason_airside_errand(
            name, cat, _poi_name(poi), row, departure)
        return trace

    trace["action"] = "wait"
    trace["reason_zh"] = _reason_airside_wait(name, departure, rows)
    return trace


def _reason_airside_errand(name: str, cat: str, poi_name: str, row: dict,
                           departure: float) -> str:
    s = [f"我是{name}，已经过了边检在候机厅。"]
    s.append(f"我现在有点想{NEED_NAME_ZH[cat]}（需求{round(row['need'], 2)}）。")
    s.append(f"最近的是{poi_name}，走过去约{row['walk_to_sec']}秒、"
             f"办事（含排队）约{row['total_sec'] - row['walk_to_sec'] - row['walk_gate_sec']}秒"
             f"（其中排队约{row['queue_wait_sec']}秒）、"
             f"再走到登机口约{row['walk_gate_sec']}秒。")
    s.append(f"我估了下，这样办完登机紧急度才到{row['dep_after']}%，"
             f"还没到必须去登机口的火候（现在{round(departure)}%），来得及，先去办。")
    return "".join(s)


def _reason_airside_wait(name: str, departure: float, rows: list) -> str:
    s = [f"我是{name}，在候机厅等登机。"]
    if departure >= DEPARTURE_HARD:
        s.append("到登机时间了，什么都顾不上，赶紧去登机口。")
        return "".join(s)
    too_late = [r for r in rows if not r["time_ok"]]
    if not rows:
        s.append("眼下没什么非办不可的需求，先在登机口附近逛逛等着。")
    elif too_late and len(too_late) == len(rows):
        r = too_late[0]
        s.append(f"我本来想{r['category_zh']}，可办完整件事再赶回登机口，紧急度会到"
                 f"{r['dep_after']}%，怕赶不上，先不去了，安心等登机。")
    else:
        r = rows[0]
        s.append(f"虽然有点想{r['category_zh']}，但也没那么急，"
                 f"我在候机厅再待会儿，盯着登机口那边。")
    return "".join(s)
