"""切片④：空侧候机需求状态机（登机紧急度物理倒计时 + 候机差事绕行 + 硬中断）。

验证：
- 登机紧急度由"距计划登机时刻剩余时间"物理决定（剩 60 分钟=0、剩 30=50、到点=100）；
- 空侧差事回程锚点是本班机登机口，时间够才去、紧急度高就忍住；
- 一次候机每类差事最多做一次；
- 需求从陆侧就开始涨，但陆侧不做差事（过边检后才能绕行）；
- 空侧绕行只去边检以东的店，做完需求清零，早到人群比晚到人群从容；
- 计划登机时刻到，无论在候机还是差事中都被硬中断去登机口；
- 平峰下已到登机口的旅客正常登机，真正误机（没到登机口）占比极低。
"""
from collections import Counter, deque

import pytest

from app.abm import errands as er
from app.abm.personas import PersonaFactory
from app.sim.flight_engine import FlightEngine
from app.sim.flights import TICK_PER_MIN


class FakeRng:
    def __init__(self, rolls=None, gauss_mu=True):
        self.rolls = list(rolls or [])
        self.i = 0
        self.gauss_mu = gauss_mu

    def random(self):
        if self.i < len(self.rolls):
            v = self.rolls[self.i]
            self.i += 1
            return v
        return 0.5

    def uniform(self, lo, hi):
        return (lo + hi) / 2.0

    def gauss(self, mu, sd):
        return mu

    def rand(self, lo, hi):
        return (lo + hi) / 2.0


def persona(archetype):
    return PersonaFactory(rng=FakeRng()).sample(archetype)


def _airside_pois():
    """登机口附近的一组空侧店铺（x>=50）。"""
    return [
        {"id": "cdf", "category": "shop", "x": 400, "y": 12,
         "name": {"zh": "免税店"}},
        {"id": "wc", "category": "toilet", "x": 400, "y": -8,
         "name": {"zh": "洗手间"}},
        {"id": "food", "category": "food", "x": 398, "y": 6,
         "name": {"zh": "餐厅"}},
        {"id": "chg", "category": "charge", "x": 402, "y": -2,
         "name": {"zh": "充电桩"}},
    ]


GATE = (436.0, 0.0)


# ---------------------------------------------------------------- 纯函数
def test_departure_from_ticks_physical_curve():
    pb = 60 * TICK_PER_MIN  # 计划登机时刻（60 分钟后）
    assert er.departure_from_ticks(0, pb, TICK_PER_MIN) == 0.0           # 剩 60 分
    assert er.departure_from_ticks(30 * TICK_PER_MIN, pb, TICK_PER_MIN) == 50.0
    assert abs(er.departure_from_ticks(50 * TICK_PER_MIN, pb, TICK_PER_MIN)
               - 83.3) < 0.2
    assert er.departure_from_ticks(pb, pb, TICK_PER_MIN) == 100.0        # 到点必走
    # 剩余超过 60 分钟（早到人群）紧急度压到 0
    assert er.departure_from_ticks(-40 * TICK_PER_MIN, pb, TICK_PER_MIN) == 0.0


def test_grow_needs_only_touches_needs():
    needs = {c: 0.0 for c in er.NEED_CATEGORIES}
    er.grow_needs(needs, "young_student", 600.0)
    assert all(v > 0 for v in needs.values())          # 四类需求都在涨
    assert all(v <= 1.0 for v in needs.values())


def test_airside_decide_waits_when_too_late():
    # 紧急度 98，需求全满：走回登机口已经来不及，必须忍住不去
    p = persona("family_with_kids")
    needs = {c: 1.0 for c in er.NEED_CATEGORIES}
    tr = er.decide_airside_errand(p, needs, 98.0, 100.0, -40.0, 1.3,
                                  _airside_pois(), GATE, FakeRng(rolls=[0.01]))
    assert tr["action"] == "wait"
    assert all(not c["time_ok"] for c in tr["candidates"])


def test_airside_decide_accepts_when_ample():
    # 登机口附近、紧急度低、需求满、掷骰命中：接一件差事
    p = persona("family_with_kids")
    needs = {c: 1.0 for c in er.NEED_CATEGORIES}
    tr = er.decide_airside_errand(p, needs, 10.0, 400.0, 0.0, 1.3,
                                  _airside_pois(), GATE, FakeRng(rolls=[0.05]))
    assert tr["action"] == "errand"
    assert tr["chosen_category"] in er.NEED_CATEGORIES
    assert tr["candidates"][0]["time_ok"]


def test_airside_done_category_excluded():
    # 四类都做过的旅客：即便需求全满，也不再候选，继续候机
    p = persona("family_with_kids")
    needs = {c: 1.0 for c in er.NEED_CATEGORIES}
    tr = er.decide_airside_errand(
        p, needs, 10.0, 400.0, 0.0, 1.3, _airside_pois(), GATE,
        FakeRng(), done_categories=list(er.NEED_CATEGORIES))
    assert tr["action"] == "wait"
    assert tr["candidates"] == []


def test_airside_pois_only_east_of_emigration():
    pois = [
        {"id": "wc-land", "category": "toilet", "x": -400, "y": -60},
        {"id": "food-land", "category": "food", "x": -170, "y": 145},
        {"id": "wc1", "category": "toilet", "x": 100, "y": -40},
        {"id": "cdf", "category": "shop", "x": 130, "y": 145},
    ]
    ids = {p["id"] for p in er.airside_pois_of(pois)}
    assert ids == {"wc1", "cdf"}


# ---------------------------------------------------------------- 引擎集成
@pytest.fixture(scope="module")
def run(venue):
    l3 = venue["terminals"]["T2"]["floors"]["L3"]
    eng = FlightEngine(l3, venue["sim"], seed=10)
    eng.events.buf = deque(maxlen=2_000_000)
    airside_ids = {p["id"] for p in eng.airside_pois}
    landside_violations = 0
    for _ in range(2400):  # 120 分钟
        eng.step()
        for w in eng.walkers:
            if (w.kind == "flight" and not w.airside
                    and w.phase in ("toErrand", "errandDwell")):
                landside_violations += 1
    return eng, eng.events.records(), landside_violations, airside_ids


def test_needs_grow_on_landside_but_no_errand(run):
    # 陆侧旅客全程不进入差事状态（值机/安检/边检期间没有差事可做）
    _, _, violations, _ = run
    assert violations == 0


def test_airside_errands_happen_and_only_airside(run):
    _, recs, _, airside_ids = run
    arrives = [r for r in recs if r.get("type") == "airside_errand_arrive"]
    assert len(arrives) > 100                 # 空侧绕行确实发生
    assert all(r.get("poi") in airside_ids for r in arrives)   # 只去边检以东的店


def test_each_category_done_at_most_once(run):
    _, recs, _, _ = run
    seen = set()
    for r in recs:
        if r.get("type") == "airside_errand_done":
            key = (r.get("walker_id"), r.get("category"))
            assert key not in seen            # 同一人同一类差事不重复完成
            seen.add(key)


def test_early_archetypes_calmer_than_late(run):
    _, recs, _, _ = run
    by_arch = {}
    for r in recs:
        if r.get("type") == "airside":
            by_arch.setdefault(r.get("archetype"), []).append(r.get("departure"))
    early = ("family_with_kids", "elderly_group", "first_time_foreign")
    late = ("transfer_rushed", "young_student", "business_frequent")
    early_mean = sum(sum(v) for a in early for v in [by_arch.get(a, [0])]) / \
        max(1, sum(len(by_arch.get(a, [])) for a in early))
    late_mean = sum(sum(v) for a in late for v in [by_arch.get(a, [0])]) / \
        max(1, sum(len(by_arch.get(a, [])) for a in late))
    assert early_mean < late_mean             # 早到人群进空侧更从容


def test_boarding_normal_very_low_true_miss(run):
    _, recs, _, _ = run
    n_board = sum(1 for r in recs if r.get("type") == "board")
    n_gclose = sum(1 for r in recs if r.get("type") == "board_gate_close")
    n_miss = sum(1 for r in recs if r.get("type") == "board_final")
    total = n_board + n_gclose + n_miss
    assert total > 300
    assert n_miss / total < 0.03              # 平峰真正误机（没到登机口）极少
    # 关舱补登的都是已到登机口的正常旅客，数量不多（poisson 放行的排尾）
    assert n_gclose < total * 0.05


def test_plan_board_tick_hard_interrupts_errand(venue):
    l3 = venue["terminals"]["T2"]["floors"]["L3"]
    eng = FlightEngine(l3, venue["sim"], seed=3)
    # 跑到空侧出现正在候机/做差事的旅客
    for _ in range(500):
        eng.step()
    target = next((w for w in eng.walkers
                   if w.kind == "flight" and w.airside
                   and w.phase in ("waiting", "toErrand", "errandDwell")), None)
    assert target is not None
    # 人为把他置于"正在店里吃饭"，且计划登机时刻就是现在
    target.phase = "errandDwell"
    target.errand_cat = "food"
    target.errand_poi_id = "noodle"
    target.plan_board_tick = eng.tick
    eng.events.buf.clear()
    eng.step()
    types = [e["type"] for e in eng.events.records()]
    assert "airside_errand_forced" in types   # 差事被打断
    assert target.phase == "toGate"           # 立刻转向登机口
