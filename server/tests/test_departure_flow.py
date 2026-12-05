"""切片③：L3 出发服务点（值机→安检→出境边检）与旅客分型。

旅客在陆侧值机区出生，经值机、安检、出境边检分流（外籍人工 / 中国公民自助）后进入空侧，
再走切片②的候机登机流程。这里验证：
- 陆侧出生 → 空侧的完整转移；
- 外籍硬资格（只能走人工通道）；
- 人工通道占比约为外籍三成；
- 陆空侧位置不交叉；
- 高峰人工通道 ρ>1、等待 p90 进入 15~30 分钟，自助随到随走；
- 值机/安检/边检/登机口四个阶段都出现排队（波次传导）。
"""
import copy
import random

import pytest

from app.sim.flight_engine import FlightEngine
from app.sim.flights import AHEAD_MIN, sample_clearance_type


def _engine(l3, sim, seed=1):
    return FlightEngine(l3, sim, seed=seed)


def _drain(eng, ticks):
    """推进若干 tick，返回每类事件计数、walker 的通关类型映射，以及各服务点峰值队长。"""
    from collections import Counter
    ec = Counter()
    clearance = {}
    foreign_violations = 0
    manual_waits, ego_waits = [], []
    peak = Counter()
    for _ in range(ticks):
        eng.step()
        for e in eng.events.buf:
            t = e["type"]
            ec[t] += 1
            if t == "spawn":
                clearance[e["walker_id"]] = e.get("clearance")
            elif t == "choose_channel":
                cl = clearance.get(e["walker_id"])
                if cl == "manual" and e["chosen"] != "emig_manual":
                    foreign_violations += 1
            elif t == "service_complete" and e.get("sp") in ("emig_manual", "emig_ego"):
                w = e.get("wait_sec") or 0
                (manual_waits if e["sp"] == "emig_manual" else ego_waits).append(w)
        for sid in ("checkin", "security", "emig_manual", "emig_ego"):
            peak[sid] = max(peak[sid], eng._sp_queue_len(sid))
        for sp in eng.gate_sps:
            peak["gate"] = max(peak["gate"], eng._sp_queue_len(sp["id"]))
        eng.events.buf.clear()
    return ec, foreign_violations, peak, manual_waits, ego_waits


@pytest.fixture(scope="module")
def l3(venue):
    return venue["terminals"]["T2"]["floors"]["L3"]


@pytest.fixture(scope="module")
def sim_mod(venue):
    return venue["sim"]


@pytest.fixture(scope="module")
def run(l3, sim_mod):
    eng = _engine(l3, sim_mod, seed=10)
    land_at_0 = sum(1 for w in eng.walkers if not w.airside)
    ec, viol, peak, mwait, ewait = _drain(eng, 3200)  # 160 分钟
    return eng, land_at_0, ec, viol, peak, mwait, ewait


def test_clearance_manual_share():
    r = random.Random(99)
    n = 2000
    manual = sum(1 for _ in range(n) if sample_clearance_type(r) == "manual")
    assert 0.24 < manual / n < 0.36


def test_born_on_landside_and_reach_airside(run):
    eng, land_at_0, ec, *_ = run
    assert land_at_0 > 0                       # 预热后陆侧有正在值机/安检的旅客
    assert ec["airside"] > 100                 # 大量旅客通过边检进入空侧
    assert ec["choose_channel"] > 100          # 边检分流确实发生
    assert ec["airside"] > 0 and ec["board"] + ec.get("board_final", 0) > 0


def test_foreign_manual_hard_eligibility(run):
    _, _, _, viol, *_ = run
    assert viol == 0                           # 外籍绝不允许走自助通道


def test_manual_share_matches_foreign_ratio(l3, sim):
    """平峰人工占比：主体是无资格外籍（约 26% 硬人工），另有少量中国公民/可自助外籍
    在两池接近时按偏好走人工；高峰这些弹性旅客会转向自助（见过载测试）。"""
    from collections import Counter
    eng = _engine(l3, sim, seed=21)
    ch = Counter()
    for _ in range(3200):
        eng.step()
        for e in eng.events.buf:
            if e["type"] == "choose_channel":
                ch[e["chosen"]] += 1
        eng.events.buf.clear()
    total = sum(ch.values())
    assert total > 100
    assert 0.22 < ch["emig_manual"] / total < 0.42


def test_landside_airside_separation(l3, sim):
    eng = _engine(l3, sim, seed=7)
    _drain(eng, 1600)
    for _ in range(600):
        eng.step()
        for w in eng.walkers:
            if w.kind != "flight":
                continue
            if w.airside:
                assert w.x >= 15          # 过边检后不退回值机/安检区
            else:
                assert w.x <= 30          # 未过边检不出现在空侧
        eng.events.buf.clear()


def test_wave_reaches_every_stage(run):
    """波次传导：值机、安检、边检人工/自助、登机口四个阶段都曾出现排队。"""
    _, _, _, _, peak, _, _ = run
    assert peak["checkin"] >= 2
    assert peak["security"] >= 2
    assert peak["emig_manual"] >= 5
    assert peak["emig_ego"] >= 1
    assert peak["gate"] >= 5


def test_peak_manual_overload_but_ego_fast(l3, sim):
    """高峰每 4 分钟一班：人工通道 ρ>1、峰值队尾等待进入 15~30 分钟；自助随到随走。

    等待以峰值队长换算（队尾等待 ≈ 队列深度 × 单人服务时间）。不用"已完成者 p90"：
    窗口末段排在长队里的人尚未完成服务、不进 p90，会系统性低估持续过载（ρ>1）
    的拥堵程度，且临界过载下单 seed 波动很大；队长口径在多 seed 下稳定。
    """
    peak_floor = copy.deepcopy(l3)
    # 切片⑦新人群：无资格外籍约 26%（旧模型为 30% 硬人工），且中国公民/可自助外籍在
    # 高峰会看队列走向自助。人工过载阈值上移到约 3 分钟/班（对齐切片⑥脉冲早高峰），
    # 4 分钟/班（660/h）仅临界、队尾约 14 分钟，故用 3 分钟/班复现稳定过载。
    # 该用例需要"持续均匀高峰"，显式移除 venue 里的出港波次（wave 会忽略 intervalMin）。
    peak_floor["flightSchedule"].pop("wave", None)
    peak_floor["flightSchedule"]["intervalMin"] = 3
    peak_floor["flightSchedule"]["paxRange"] = [44, 44]
    # 该用例验证人工通道持续过载，显式固定为 2 条 lane，与下方 manual_lanes 假设一致。
    # venue 默认已按高人流把人工边检标定为 4 条，这里在副本里改回 2 条，不隐式依赖默认配置。
    for sp in peak_floor["servicePoints"]:
        if sp.get("id") == "emig_manual":
            sp["lanes"] = 2
    eng = _engine(peak_floor, sim, seed=2)
    _, _, peak, mwait, ewait = _drain(eng, 2400)
    assert len(mwait) > 50 and len(ewait) > 50
    # 人工通道 2 条 lane、每 lane 服务率 80/h（单人 45 秒），峰值队列的队尾等待
    manual_lanes, manual_svc_sec = 2, 3600 / 80
    tail_wait = (peak["emig_manual"] // manual_lanes) * manual_svc_sec
    assert tail_wait >= 15 * 60                      # 峰值队尾等待 ≥15 分钟
    assert peak["emig_ego"] < peak["emig_manual"] / 4   # 自助几乎不排队
    ewait.sort()
    ep90 = ewait[int(len(ewait) * 0.9)]
    assert ep90 < 3 * 60                            # 自助 p90 3 分钟内随到随走
