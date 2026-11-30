"""切片⑧ 任务#60：候机行程 RL 策略的真机部署层单元测试。

覆盖：
- 随镜像部署的 live 模型可加载、维度正确；缺模型/坏权重安全降级为不可用；
- 17 维特征构造、gate 锚点步行、已做类别屏蔽、低层选点绕开长队；
- 来不及回登机口时安全兜底（绝不为满足需求误机）、errand trace 字段完整；
- 部署 _LiveEnv 与离线 ErrandEnv 在同源状态下特征/决策逐位一致（部署忠实性）；
- FlightEngine 混合策略：剩余<80 分钟走 RL、>=80 分钟走规则。
"""
import os
import pathlib
import sys
import random
from types import SimpleNamespace

import numpy as np
import pytest

SERVER = pathlib.Path(__file__).resolve().parent.parent
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

from app.abm import errands as er                                   # noqa: E402
from app.rl.policy import (                                        # noqa: E402
    ErrandPolicy, load_policy, HYBRID_RULE_MIN, N_DEC, STATE_DIM,
    D_WAIT, D_GATE, CATS, _LiveEnv, featurize, _valid_decisions,
    _best_option, _DEFAULT_MODEL)

# 12 个四类差事 POI（venue 原始格式，坐标与离线合成 trace 一致）
_POIS = [
    {"id": "cdf1", "category": "shop", "x": 130, "y": 145, "servers": 3},
    {"id": "cdf2", "category": "shop", "x": 250, "y": 145, "servers": 3},
    {"id": "cdf3", "category": "shop", "x": 350, "y": 145, "servers": 3},
    {"id": "starbucks", "category": "drink", "x": 140, "y": -130, "servers": 2},
    {"id": "noodle", "category": "food", "x": 260, "y": -130, "servers": 4},
    {"id": "bakery", "category": "food", "x": 370, "y": -130, "servers": 6},
    {"id": "wc1", "category": "toilet", "x": 100, "y": -40, "servers": 12},
    {"id": "wc2", "category": "toilet", "x": 240, "y": -40, "servers": 8},
    {"id": "wc3", "category": "toilet", "x": 370, "y": -40, "servers": 8},
    {"id": "charge1", "category": "charge", "x": 160, "y": 35, "servers": 10},
    {"id": "charge2", "category": "charge", "x": 330, "y": 35, "servers": 12},
    {"id": "charge-gate", "category": "charge", "x": 410, "y": 75, "servers": 10},
]
GATE = (436, 0)


def _persona(a="young_student"):
    return SimpleNamespace(archetype=a, name_i18n={"zh": a})


def _env(needs, plan_tick, now_tick=0, done=(), hints=None, speed=1.0, gate=GATE):
    return _LiveEnv(now_tick, plan_tick, needs, done, gate, speed, _POIS,
                    hints or {})


# --------------------------------------------------------------------------
# 模型加载 / 降级
# --------------------------------------------------------------------------
def test_deployed_model_loads():
    assert os.path.exists(_DEFAULT_MODEL), "随镜像部署的 live 模型缺失"
    pol = load_policy()
    assert pol.available is True
    assert pol.load_error is None
    env = _env({c: 0.5 for c in CATS}, 600)
    ev = pol.evaluate(env)
    assert len(ev["feature"]) == STATE_DIM == 17
    assert len(ev["q"]) == N_DEC == 6
    assert ev["decision"] in range(N_DEC)


def test_missing_model_is_unavailable():
    pol = ErrandPolicy("/tmp/__no_such_rl_model__.npz")
    assert pol.available is False
    assert pol.load_error


def test_bad_weight_shape_is_unavailable(tmp_path):
    # 维度不符（17 输入被改成 3）的权重应被拒绝，而非在真机前向时崩溃
    bad = tmp_path / "bad.npz"
    np.savez(bad,
             W1=np.zeros((3, 64)), b1=np.zeros(64), W2=np.zeros((64, 64)),
             b2=np.zeros(64), Wv1=np.zeros((64, 32)), bv1=np.zeros(32),
             Wv2=np.zeros((32, 1)), bv2=np.zeros(1),
             Wa1=np.zeros((64, 32)), ba1=np.zeros(32),
             Wa2=np.zeros((32, N_DEC)), ba2=np.zeros(N_DEC))
    pol = ErrandPolicy(str(bad))
    assert pol.available is False


# --------------------------------------------------------------------------
# 特征 / 选点（不依赖模型数值）
# --------------------------------------------------------------------------
def test_feature_layout():
    needs = {"toilet": 0.1, "shop": 0.2, "food": 0.3, "charge": 0.4}
    env = _env(needs, 1200)                  # 60 分钟
    f = featurize(env)
    assert len(f) == 17
    assert abs(f[0] - 1.0) < 1e-9            # 剩余 60 分钟 / 60
    assert list(f[1:5]) == [0.1, 0.2, 0.3, 0.4]
    assert list(f[5:9]) == [0.0, 0.0, 0.0, 0.0]   # 都未做
    assert f[13:17].max() > 0                # 四类均有点，步行特征非零


def test_walk_is_gate_anchored():
    env = _env({c: 0.0 for c in CATS}, 1200)
    # charge-gate(410,75) 离 gate(436,0) 最近，步行特征应取该点（最小）
    idx = _best_option(env, "charge")[2]
    assert env.pois[idx]["id"] == "charge-gate"


def test_done_categories_are_masked():
    env = _env({c: 0.9 for c in CATS}, 1200,
               done=("toilet", "shop", "food", "charge"))
    valid = _valid_decisions(env)
    assert valid[:4].sum() == 0              # 四类差事全屏蔽
    assert valid[D_WAIT] == valid[D_GATE] == 1.0


def test_low_level_avoids_long_queue():
    # charge1 排到极长（900 秒），其余充电点空闲：低层选点必须绕开 charge1
    hints = {p["id"]: 0.0 for p in _POIS}
    hints["charge1"] = 900.0
    env = _env({c: 0.9 for c in CATS}, 1200, hints=hints)
    chosen = env.pois[_best_option(env, "charge")[2]]["id"]
    assert chosen != "charge1"


def test_all_zero_hints_compare_with_manual():
    # 无排队时，选点等价 gate 距离最近；手工核对 toilet 类应是 wc3(370,-40)
    env = _env({c: 0.9 for c in CATS}, 1200)
    assert env.pois[_best_option(env, "toilet")[2]]["id"] == "wc3"


# --------------------------------------------------------------------------
# 安全兜底 / trace 字段
# --------------------------------------------------------------------------
def test_safety_when_too_late_returns_wait():
    pol = load_policy()
    if not pol.available:
        pytest.skip("部署模型不可用")
    # 仅剩 1.5 分钟（30 tick），任何差事往返都赶不上：必须 wait，绝不 errand
    needs = {"toilet": 0.95, "shop": 0.9, "food": 0.9, "charge": 0.9}
    tr = pol.decide_trace(_persona(), needs, 98, 400, 0, 1.0, _POIS, GATE,
                          random.Random(1), now_tick=0, plan_tick=30,
                          done_categories=(), wait_hint={p["id"]: 0 for p in _POIS})
    assert tr["action"] == "wait"
    assert tr["brain"] == "rl"


def test_errand_trace_fields_complete():
    pol = load_policy()
    if not pol.available:
        pytest.skip("部署模型不可用")
    # 紧档 25 分钟、高需求，在若干人群/seed 中至少找到一个 RL 决定去做差事的状态
    found = None
    for a in er.NEED_PROFILES:
        for sd in range(8):
            needs = {"toilet": 0.85, "shop": 0.7, "food": 0.75, "charge": 0.7}
            tr = pol.decide_trace(_persona(a), needs, 60, 400, 0, 1.2, _POIS,
                                  GATE, random.Random(sd), now_tick=0,
                                  plan_tick=500, done_categories=(),
                                  wait_hint={p["id"]: 0 for p in _POIS})
            if tr["action"] == "errand":
                found = tr
                break
        if found:
            break
    assert found is not None, "紧档高需求下 RL 应至少安排一次差事"
    for k in ("chosen_poi_id", "chosen_category", "chosen_poi_category",
              "pre_sec", "service_sec", "post_sec", "dwell_sec", "servers",
              "brain", "rl_q", "remain_min"):
        assert k in found
    assert found["brain"] == "rl"
    assert found["remain_min"] < HYBRID_RULE_MIN
    assert found["dwell_sec"] == pytest.approx(
        found["pre_sec"] + found["service_sec"] + found["post_sec"])


# --------------------------------------------------------------------------
# 部署忠实性：_LiveEnv 与离线 ErrandEnv 同源状态逐位一致
# --------------------------------------------------------------------------
def _make_offline_trace():
    pois, series = {}, {}
    timing = {
        "shop": (210, 45, 0), "drink": (0, 45, 210), "food": (0, 60, 600),
        "toilet": (0, 65, 0), "charge": (0, 170, 0)}
    for p in _POIS:
        pre, svc, post = timing[p["category"]]
        pois[p["id"]] = {"id": p["id"], "category": p["category"],
                         "x": p["x"], "y": p["y"], "servers": p["servers"],
                         "pre_sec": pre, "service_sec": svc, "post_sec": post}
        busy = p["id"] == "charge1"
        series[p["id"]] = (
            [{"t": 0, "q": 20, "ins": 0, "en": 20, "pf": 0},
             {"t": 3000, "q": 20, "ins": 0, "en": 20, "pf": 0}] if busy
            else [{"t": 0, "q": 0, "ins": 0, "en": 0, "pf": 0},
                  {"t": 3000, "q": 0, "ins": 0, "en": 0, "pf": 0}])
    entries = [
        {"enter_tick": 1000, "plan_board_tick": 2800, "gate_x": 436, "gate_y": 0,
         "speed": 1.0, "archetype": "young_student",
         "needs": {c: 0.9 for c in CATS}},
        {"enter_tick": 1000, "plan_board_tick": 1500, "gate_x": 436, "gate_y": 0,
         "speed": 1.0, "archetype": "young_student",
         "needs": {c: 0.9 for c in CATS}},
    ]
    return {"meta": {"tick_sec": 3.0}, "pois": pois, "series": series,
            "entries": entries}


def test_deploy_matches_offline_environment():
    from scripts.rl.errand_env import ErrandEnv
    from scripts.rl.dqn_errand import (
        DuelingNet, featurize as off_feat, valid_decisions as off_valid,
        greedy_decision, decide_to_action)

    pol = load_policy()
    if not pol.available:
        pytest.skip("部署模型不可用")
    net = DuelingNet()
    net.load(_DEFAULT_MODEL)
    tr = _make_offline_trace()

    max_diff = 0.0
    dec_mismatch = 0
    for entry_idx in range(len(tr["entries"])):
        env = ErrandEnv(tr, "live", seed=999)
        env.reset(entry_idx=entry_idx)
        for _ in range(6):
            d = greedy_decision(net, env)
            _, _, done, _ = env.step(decide_to_action(env, d))
            if done:
                break
        # 真机此刻可见的 live 排队（按走到店时刻），与离线 live 同口径
        hints = {}
        for i, p in enumerate(env.pois):
            walk = env._walk_sec(i)
            hints[p["id"]] = env._wait_hint_sec(i, env.now + walk / env.tick_sec)
        raw = [{"id": p["id"], "category": p["category"], "x": p["x"],
                "y": p["y"], "servers": p["servers"]} for p in env.pois]
        live = _LiveEnv(env.now, env.plan, env.needs,
                        [c for c in CATS if env.done[c]],
                        (env.gx, env.gy), env.speed, raw, hints)
        max_diff = max(max_diff, float(np.abs(off_feat(env) - featurize(live)).max()))
        q = net.forward(off_feat(env))[0]
        q = np.where(off_valid(env) > 0, q, -1e9)
        if int(np.argmax(q)) != pol.evaluate(live)["decision"]:
            dec_mismatch += 1
    assert max_diff < 1e-9          # 同源浮点 tick 状态特征逐位一致
    assert dec_mismatch == 0        # 高层决策完全一致


# --------------------------------------------------------------------------
# FlightEngine 混合阈值
# --------------------------------------------------------------------------
def test_engine_hybrid_threshold(venue):
    from app.sim.flight_engine import FlightEngine
    l3 = venue["terminals"]["T2"]["floors"]["L3"]
    eng = FlightEngine(l3, venue["sim"], seed=911, queue_hint="rl")
    assert eng.errand_policy is not None and eng.errand_policy.available
    rl_rem, rule_rem = [], []
    for _ in range(1000):
        eng.step()
        for e in eng.events.buf:
            if e.get("type") == "airside_errand_decide" and e.get("trace"):
                t = e["trace"]
                rem = t.get("remain_min")
                if t.get("brain") == "rl":
                    rl_rem.append(rem)
                elif t.get("brain") == "rule":
                    rule_rem.append(rem)
        eng.events.buf.clear()
    assert rl_rem, "30 分钟内应出现临近登机的 RL 决策"
    assert rule_rem, "也应存在时间充裕的规则决策"
    assert all(r < HYBRID_RULE_MIN for r in rl_rem)
    assert all(r >= HYBRID_RULE_MIN for r in rule_rem)
