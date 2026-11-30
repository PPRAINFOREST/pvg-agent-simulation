"""切片②：航班 cohort 引擎的时间结构与登机口聚集行为。"""
import random

import pytest

from app.sim.engine import SimEngine
from app.sim.flight_engine import FlightEngine
from app.sim.flights import (
    AHEAD_CLOSE_MIN, AHEAD_OPEN_MIN, AHEAD_MIN,
    sample_ahead_min, sample_clearance_type,
)

ARCHS = list(AHEAD_MIN.keys())


@pytest.fixture(scope="module")
def l3(venue):
    return venue["terminals"]["T2"]["floors"]["L3"]


@pytest.fixture(scope="module")
def sim_mod(venue):
    return venue["sim"]


@pytest.fixture(scope="module")
def run(l3, sim_mod):
    """跑 200 分钟（预热后），记录各关舱航班、单口最长队与是否有越界。"""
    eng = FlightEngine(l3, sim_mod, seed=123)
    recorded = set()
    closed = []          # (pax, boarded)
    max_gate_q = 0
    for _ in range(4000):
        eng.step()
        for f in eng.flights:
            if f.done and f.flight_id not in recorded:
                recorded.add(f.flight_id)
                closed.append((f.pax, f.boarded))
        for gid, sp in ((s["id"], s) for s in eng.gate_sps):
            q = [w for w in eng.walkers if w.phase == "queue" and w.queued_at == gid]
            if len(q) > max_gate_q:
                max_gate_q = len(q)
    return eng, closed, max_gate_q


def test_ahead_min_in_window():
    r = random.Random(7)
    for a in ARCHS:
        for _ in range(200):
            m = sample_ahead_min(a, r)
            assert AHEAD_CLOSE_MIN <= m <= AHEAD_OPEN_MIN


def test_clearance_manual_share():
    r = random.Random(11)
    n = 2000
    manual = sum(1 for _ in range(n) if sample_clearance_type(r) == "manual")
    assert 0.22 < manual / n < 0.38


def test_prewarm_populated(l3, sim_mod):
    eng = FlightEngine(l3, sim_mod, seed=5)
    assert eng.tick == 0
    assert len(eng.walkers) > 200          # 预热后候机厅已有人
    assert any(w.kind == "flight" for w in eng.walkers)


def test_rolling_never_exhausts(run):
    eng, closed, _ = run
    # 200 分钟内有多班机飞完，且时刻表仍在滚动（未来航班已预建）
    assert len(closed) >= 15
    assert len(eng.flights) >= 10


def test_every_flight_fully_boards(run):
    _, closed, _ = run
    assert closed
    assert all(pax == boarded for pax, boarded in closed)


def test_gate_gathering_happens(run):
    # 登机口窄窗聚集：出现过单口排队 >= 10 人
    _, _, max_gate_q = run
    assert max_gate_q >= 10


def test_gate_queue_faces_west(run):
    eng, _, _ = run
    for sp in eng.gate_sps:
        q = sorted((w for w in eng.walkers if w.phase == "queue"
                    and w.queued_at == sp["id"]), key=lambda w: w.enqueue_seq)
        if len(q) >= 3:
            for deeper, ahead in zip(q[1:], q[:-1]):
                assert deeper.x < ahead.x    # 越靠队尾越靠西
            return
    pytest.skip("采样时刻未出现 >=3 人的登机口队")


def test_landside_airside_never_cross(run):
    eng, _, _ = run
    # 切片③：旅客在陆侧出生，过出境边检后才进入空侧。
    # 未过边检（陆侧）不越过边检台；已过边检（空侧）不退回值机/安检区。
    for w in eng.walkers:
        if w.kind != "flight":
            continue
        if w.airside:
            assert w.x >= 15
        else:
            assert w.x <= 30


def test_l2_queue_direction_unchanged(l2, sim):
    """queueDir 改造后 L2 队列仍朝东（默认 +1），不被登机口方向影响。"""
    eng = SimEngine(l2, sim, population_scale=600, floor_share=1.0, arrival_index=3)
    for _ in range(180):
        eng.step()
    sp = next(s for s in eng.service_point_defs() if s["id"] == "imm_manual")
    q = [w for w in eng.walkers if w.queued_at == "imm_manual"]
    assert sp.get("queueDir", 1) == 1
    # 多 lane 模型：同一 depth 的各 lane 共享 x，按 depth 去重后队尾应在服务台东侧
    xs = sorted({round(w.x, 1) for w in q})
    assert len(xs) >= 2, "预热后人工通道排队深度不足"
    assert xs[-1] > sp["queueX"]
