"""切片⑧：单旅客候机行程事件环境与分层 DQN 决策的单元测试（合成 trace，不依赖录制文件）。

覆盖：
- 环境维度/可复现 reset/合法动作屏蔽；
- 三档信息（none 恒 0、live 只显性 q+ins、oracle 含在途 en）；
- 差事完成、误机硬罚、登机口终端遗憾、硬中断；
- 分层 DQN：17 维状态、6 决策、类别->最优点映射、网络前向/存取、整段 rollout 可跑。
"""
import pathlib
import sys

SERVER = pathlib.Path(__file__).resolve().parent.parent
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

from scripts.rl.errand_env import (       # noqa: E402
    ErrandEnv, A_WAIT, A_GATE, N_ACT, STATE_DIM, MISS_PENALTY)
from scripts.rl.dqn_errand import (       # noqa: E402
    DuelingNet, featurize, valid_decisions, decide_to_action, class_poi_index,
    greedy_decision, CATS, N_DEC, STATE_DIM as H_STATE_DIM, D_WAIT, D_GATE)

# (id, category, x, y, servers, pre, service, post)
_POIS = [
    ("cdf1", "shop", 130, 145, 3, 210, 45, 0),
    ("cdf2", "shop", 250, 145, 3, 210, 45, 0),
    ("cdf3", "shop", 350, 145, 3, 210, 45, 0),
    ("starbucks", "drink", 140, -130, 2, 0, 45, 210),
    ("noodle", "food", 260, -130, 4, 0, 60, 600),
    ("bakery", "food", 370, -130, 6, 0, 60, 600),
    ("wc1", "toilet", 100, -40, 12, 0, 65, 0),
    ("wc2", "toilet", 240, -40, 8, 0, 65, 0),
    ("wc3", "toilet", 370, -40, 8, 0, 65, 0),
    ("charge1", "charge", 160, 35, 10, 0, 170, 0),
    ("charge2", "charge", 330, 35, 12, 0, 170, 0),
    ("charge-gate", "charge", 410, 75, 10, 0, 170, 0),
]
# charge1 全程高峰（显性 20、在途 20），其余点空闲；用于验证 live/oracle 与选点避峰
_BUSY = {"charge1"}


def make_trace():
    pois = {}
    series = {}
    for pid, cat, x, y, srv, pre, svc, post in _POIS:
        pois[pid] = {"id": pid, "category": cat, "x": x, "y": y,
                     "servers": srv, "pre_sec": pre,
                     "service_sec": svc, "post_sec": post}
        if pid in _BUSY:
            series[pid] = [{"t": 0, "q": 20, "ins": 0, "en": 20, "pf": 0},
                           {"t": 3000, "q": 20, "ins": 0, "en": 20, "pf": 0}]
        else:
            series[pid] = [{"t": 0, "q": 0, "ins": 0, "en": 0, "pf": 0},
                           {"t": 3000, "q": 0, "ins": 0, "en": 0, "pf": 0}]
    needs = {c: 0.9 for c in CATS}
    entries = [
        {"enter_tick": 1000, "plan_board_tick": 2800, "gate_x": 436, "gate_y": 0,
         "speed": 1.0, "archetype": "young_student", "needs": dict(needs)},   # 90 分钟松档
        {"enter_tick": 1000, "plan_board_tick": 1500, "gate_x": 436, "gate_y": 0,
         "speed": 1.0, "archetype": "young_student", "needs": dict(needs)},   # 25 分钟紧档
        {"enter_tick": 1000, "plan_board_tick": 1030, "gate_x": 436, "gate_y": 0,
         "speed": 1.0, "archetype": "young_student", "needs": dict(needs)},   # 1.5 分钟极短
    ]
    return {"meta": {"tick_sec": 3.0}, "pois": pois, "series": series,
            "entries": entries}


def _poi_index(env, pid):
    return next(i for i, p in enumerate(env.pois) if p["id"] == pid)


# --------------------------------------------------------------------------
# 环境
# --------------------------------------------------------------------------
def test_env_dimensions():
    env = ErrandEnv(make_trace(), "live", seed=1)
    assert len(env.pois) == 12
    assert len(env.reset(entry_idx=0)) == STATE_DIM == 33
    assert len(env.valid_actions()) == N_ACT


def test_reset_reproducible():
    tr = make_trace()
    e1 = ErrandEnv(tr, "live", seed=7)
    e2 = ErrandEnv(tr, "live", seed=7)
    s1 = e1.reset(entry_idx=1)
    s2 = e2.reset(entry_idx=1)
    assert s1 == s2


def test_info_none_hint_zero():
    env = ErrandEnv(make_trace(), "none", seed=1)
    env.reset(entry_idx=0)
    ci = _poi_index(env, "charge1")
    assert env._wait_hint_sec(ci, env.now) == 0.0
    assert env._actual_wait_sec(ci, env.now) > 0.0     # 世界真实仍排队


def test_live_vs_oracle_hint():
    tr = make_trace()
    el = ErrandEnv(tr, "live", seed=1)
    eo = ErrandEnv(tr, "oracle", seed=1)
    el.reset(entry_idx=0)
    eo.reset(entry_idx=0)
    ci = _poi_index(el, "charge1")
    # charge1: q=20, en=20, servers=10, svc=170
    live = (20 + 0) / 10 * 170          # 只算显性 q
    oracle = (20 + 20) / 10 * 170       # 再算在途 en
    assert abs(el._wait_hint_sec(ci, el.now) - live) < 1e-6
    assert abs(eo._wait_hint_sec(ci, eo.now) - oracle) < 1e-6
    assert oracle > live


def test_complete_errand_masks_category():
    env = ErrandEnv(make_trace(), "live", seed=1)
    env.reset(entry_idx=0)
    # 空闲时间充裕，去最近的空闲厕所 wc3
    wi = _poi_index(env, "wc3")
    _, r, done, info = env.step(wi)
    assert info["type"] == "errand"
    assert env.done["toilet"] is True
    poi_acts = [a for a in env.valid_actions() if a < 12]
    assert all(env.pois[a]["need"] != "toilet" for a in poi_acts)


def test_gate_terminal_with_regret():
    env = ErrandEnv(make_trace(), "live", seed=1)
    env.reset(entry_idx=0)
    _, r, done, info = env.step(A_GATE)
    assert done is True
    assert info["reason"] == "gate"
    assert len(info["unmet"]) == 4      # 四类需求都 0.9 过阈值却没做
    assert r < 0                        # 终端遗憾为负


def test_miss_penalty_for_unreachable():
    env = ErrandEnv(make_trace(), "live", seed=1)
    env.reset(entry_idx=2)              # 只剩 1.5 分钟
    # 挑一个步行 > 剩余时间的远点
    far = max(range(12), key=lambda i: env._walk_sec(i))
    assert env._walk_sec(far) > (env.plan - env.now) * env.tick_sec
    _, r, done, info = env.step(far)
    assert done is True
    assert info["reason"] == "miss"
    assert r <= -MISS_PENALTY + 1


def test_wait_grows_needs_and_advances():
    env = ErrandEnv(make_trace(), "live", seed=1)
    env.reset(entry_idx=0)
    # 先把需求清零（构造一个低需求起点），等待后需求应回升
    for c in CATS:
        env.needs[c] = 0.1
    t0 = env.now
    _, _, done, _ = env.step(A_WAIT)
    assert done is False
    assert env.now > t0
    assert env.needs["toilet"] > 0.1


# --------------------------------------------------------------------------
# 分层 DQN
# --------------------------------------------------------------------------
def test_hierarchical_state_and_decisions():
    env = ErrandEnv(make_trace(), "live", seed=1)
    env.reset(entry_idx=0)
    assert len(featurize(env)) == H_STATE_DIM == 17
    m = valid_decisions(env)
    assert m.shape == (N_DEC,)
    assert m.sum() == N_DEC             # 四类 + wait + gate 全合法


def test_decide_mapping():
    env = ErrandEnv(make_trace(), "live", seed=1)
    env.reset(entry_idx=0)
    assert decide_to_action(env, D_WAIT) == A_WAIT
    assert decide_to_action(env, D_GATE) == A_GATE
    # 类别决策映射到该类某个合法 POI
    for k, c in enumerate(CATS):
        a = decide_to_action(env, k)
        assert 0 <= a < 12 and env.pois[a]["need"] == c


def test_low_level_picks_idle_not_busy():
    env = ErrandEnv(make_trace(), "live", seed=1)
    env.reset(entry_idx=0)
    ci = class_poi_index(env, "charge")
    # charge1 高峰排队，低层应避开它选空闲点
    assert env.pois[ci]["id"] != "charge1"


def test_low_level_done_category_none():
    env = ErrandEnv(make_trace(), "live", seed=1)
    env.reset(entry_idx=0)
    env.done["toilet"] = True
    assert class_poi_index(env, "toilet") is None


def test_net_forward_shape_and_persistence(tmp_path):
    net = DuelingNet(seed=3)
    env = ErrandEnv(make_trace(), "live", seed=1)
    s = env.reset(entry_idx=0)
    q = net.forward(featurize(env))
    assert q.shape == (1, N_DEC)
    path = str(tmp_path / "net.npz")
    net.save(path)
    net2 = DuelingNet(seed=99)
    net2.load(path)
    assert abs(net2.forward(featurize(env)).sum() - q.sum()) < 1e-9


def test_hierarchical_rollout_runs():
    net = DuelingNet(seed=0)
    for idx in (0, 1, 2):
        env = ErrandEnv(make_trace(), "live", seed=5)
        env.reset(entry_idx=idx)
        done, st = False, 0
        while not done and st < 200:
            st += 1
            d = greedy_decision(net, env)
            _, _, done, _ = env.step(decide_to_action(env, d))
        assert done is True
        assert isinstance(env.total_reward, float)
