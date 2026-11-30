"""边检后需求状态机（路径绕行）测试：纯函数决策 + 引擎集成。"""
import random

from app.abm import errands as er
from app.abm.personas import PersonaFactory
from app.sim.engine import SimEngine


class FakeRng:
    """受控随机源：随机数、均匀抽样、高斯抽样都可指定。"""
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
        return mu if self.gauss_mu else mu

    def rand(self, lo, hi):
        return (lo + hi) / 2.0


def persona(archetype):
    return PersonaFactory(rng=FakeRng()).sample(archetype)


# ---------------------------------------------------------------- 纯函数
def test_departure_ramps_to_full_in_60min():
    # 初始 0，连续推进 60 分钟（3600 秒）应恰好到 100
    needs = er.init_needs("family_with_kids", FakeRng())
    dep = er.grow(needs, 0.0, "family_with_kids", 60 * 60)
    assert abs(dep - 100.0) < 0.5
    assert all(0.0 <= v <= 1.0 for v in needs.values())


def test_grow_same_rate_all_personas():
    # 紧急度涨速人人相同（同一段物理时间，不同人群涨量一致）
    d1 = er.grow({c: 0.0 for c in er.NEED_CATEGORIES}, 20.0, "transfer_rushed", 100.0)
    d2 = er.grow({c: 0.0 for c in er.NEED_CATEGORIES}, 20.0, "family_with_kids", 100.0)
    assert abs(d1 - d2) < 1e-9


def test_init_departure_ordering():
    # 规划能力：中转最赶、带娃/老人最从容
    rng = random.Random(1)
    means = {}
    for a in er.DEPARTURE_INIT:
        vals = [er.init_departure(a, rng) for _ in range(400)]
        means[a] = sum(vals) / len(vals)
    assert means["transfer_rushed"] > means["young_student"] > means["business_frequent"]
    assert means["business_frequent"] > means["first_time_foreign"]
    assert max(means.values()) < 90.0


def test_init_needs_charge_and_toilet_random():
    needs = er.init_needs("young_student", FakeRng())
    assert 0.0 <= needs["charge"] <= er.CHARGE_INIT_MAX["young_student"] + 1e-9
    assert er.TOILET_INIT[0] <= needs["toilet"] <= er.TOILET_INIT[1]
    assert needs["shop"] == 0.0 and needs["food"] == 0.0


def test_nearest_poi():
    pois = [
        {"id": "wc1", "category": "toilet", "x": 40, "y": 70},
        {"id": "wc2", "category": "toilet", "x": -160, "y": 70},
        {"id": "shop", "category": "shop", "x": 20, "y": 145},
    ]
    p = er.nearest_poi("toilet", -150, 60, pois)
    assert p["id"] == "wc2"
    # food 需求同时匹配 food 与 drink
    pois2 = pois + [{"id": "lk", "category": "drink", "x": -150, "y": 80}]
    p2 = er.nearest_poi("food", -150, 60, pois2)
    assert p2["id"] == "lk"


def test_decide_rejects_when_too_late():
    # 紧急度 95（接近硬线）：即使需求全满，任何差事都来不及，必须直接走
    p = persona("family_with_kids")
    needs = {c: 1.0 for c in er.NEED_CATEGORIES}
    tr = er.decide_errand(p, needs, 95.0, 0.0, 100.0, 1.3,
                          _pois(), (0.0, 100.0), "vertical", FakeRng(rolls=[0.01]))
    assert tr["action"] == "leave"
    assert all(not c["time_ok"] for c in tr["candidates"])


def test_decide_accepts_toilet_when_ample_and_lucky():
    # 紧急度低、需求满、掷骰命中：接一件厕所
    p = persona("family_with_kids")
    needs = {c: 1.0 for c in er.NEED_CATEGORIES}
    tr = er.decide_errand(p, needs, 10.0, 0.0, 100.0, 1.3,
                          _pois(), (0.0, 100.0), "vertical", FakeRng(rolls=[0.05]))
    assert tr["action"] == "errand"
    assert tr["chosen_category"] == "toilet"
    assert tr["candidates"][0]["time_ok"]
    assert tr["dwell_sec"] >= er.DWELL_SEC["toilet"][0]


def test_decide_holds_off_when_dice_unlucky():
    # 时间够、需求满，但所有候选掷骰都没中（忍住）：直接走
    p = persona("family_with_kids")
    needs = {c: 1.0 for c in er.NEED_CATEGORIES}
    tr = er.decide_errand(p, needs, 10.0, 0.0, 100.0, 1.3,
                          _pois(), (0.0, 100.0), "vertical", FakeRng(rolls=[0.99] * 4))
    assert tr["action"] == "leave"
    assert any(c["time_ok"] for c in tr["candidates"])


def test_toilet_less_suppressed_by_urgency_than_shop():
    # 高紧急度下，生理刚需（厕所）的接受概率应高于意愿型（购物）
    p = persona("family_with_kids")
    needs = {c: 1.0 for c in er.NEED_CATEGORIES}
    tr = er.decide_errand(p, needs, 80.0, 0.0, 100.0, 1.3,
                          _pois(), (0.0, 100.0), "vertical", FakeRng(rolls=[0.99] * 4))
    prob = {c["category"]: c["accept_prob"] for c in tr["candidates"]}
    assert prob["toilet"] > prob["shop"]


# ---------------------------------------------------------------- 引擎集成
class CountLog:
    def __init__(self):
        self.rows = []

    def log(self, t, **k):
        self.rows.append({"type": t, **k})

    def set_tick(self, t):
        pass

    def close(self):
        pass


def _run_drained(l2, sim, warm=700, cap=5000):
    """预热后停止新旅客入场，跑到所有 flow 旅客离场，返回 (引擎, 事件)。"""
    e = SimEngine(l2, sim, population_scale=600, floor_share=1.0,
                  arrival_index=3, seed=20261014)
    log = CountLog()
    e.events = log
    for _ in range(warm):
        e.step()
    e._flow_rate = lambda f: 0.0
    for _ in range(cap):
        e.step()
        if not [w for w in e.walkers if w.kind == "flow"]:
            break
    return e, log.rows


def test_errand_events_occur(l2, sim):
    e, rows = _run_drained(l2, sim)
    types = {r["type"] for r in rows}
    assert "errand_start" in types
    assert "errand_decide" in types
    assert "errand_arrive" in types and "errand_done" in types


def test_errand_population_conservation(l2, sim):
    e, rows = _run_drained(l2, sim)
    n_spawn = sum(1 for r in rows if r["type"] == "spawn")
    n_exit = sum(1 for r in rows if r["type"] == "exit")
    assert not [w for w in e.walkers if w.kind == "flow"]  # 全部离场
    assert n_spawn == n_exit  # 人口守恒，无泄漏/卡死


def test_exit_split_near_half(l2, sim):
    _, rows = _run_drained(l2, sim)
    vias = [r["exit_via"] for r in rows if r["type"] == "errand_start"]
    v = sum(1 for x in vias if x == "vertical")
    assert len(vias) > 100
    assert 0.30 < v / len(vias) < 0.70


def test_vertical_wait_then_removed(l2, sim):
    _, rows = _run_drained(l2, sim)
    # 走电梯/扶梯的人先到达聚集，再在等待后从地图消失
    arrives = sum(1 for r in rows if r["type"] == "vertical_arrive")
    exits = sum(1 for r in rows if r["type"] == "vertical_exit")
    assert arrives > 20
    assert arrives == exits


def test_departure_hard_forces_leave(l2, sim):
    _, rows = _run_drained(l2, sim, warm=1200)
    forced = [r for r in rows if r["type"] == "errand_forced"]
    assert forced  # 高紧迫人群确实存在被硬中断兜底的情况
    # 被硬中断的人也都正常离场（守恒测试已覆盖），且中断时已在自由活动阶段
    assert all(r["archetype"] in er.DEPARTURE_INIT for r in forced)


def _pois():
    """贴近决策点的一组点位，保证低紧急度时各类候选都在安全时间内。"""
    return [
        {"id": "wc1", "category": "toilet", "x": 10, "y": 100,
         "name": {"zh": "洗手间"}},
        {"id": "shop", "category": "shop", "x": 5, "y": 105,
         "name": {"zh": "免税店"}},
        {"id": "food", "category": "food", "x": 8, "y": 102,
         "name": {"zh": "餐厅"}},
        {"id": "chg", "category": "charge", "x": 6, "y": 98,
         "name": {"zh": "充电桩"}},
    ]
