"""旅客行为决策核心单测：资格裁剪、logit 选道、推荐作用、换队、人格抽样。"""
import random

from app.abm import (
    Persona, PersonaFactory, expected_wait_sec, jsq_recommend,
    choose_channel, choose_initial_lane, maybe_jockey,
)

# 切片⑦重标定后的真实权重：等待主导选道（见 personas.json betaWaitNote）。
W = {"betaWait": 12.0, "betaRecommend": 1.8, "betaUrgency": 1.5}


def ch(cid, mode, qlen, lanes, svc):
    return {"id": cid, "mode": mode, "queue_len": qlen, "lanes": lanes, "service_sec": svc}


def make_persona(**kw):
    base = dict(
        archetype="x", ego_eligible=True, app_use=True, ego_preference=0.5,
        compliance=0.8, urgency=0.5, patience_sec=180, jockey_prob=1.0,
    )
    base.update(kw)
    return Persona(**base)


def test_expected_wait():
    # 10 人、2 台、每台 30 秒 => 总服务率 2/30，等待 150 秒
    assert expected_wait_sec(10, 2, 30) == 150.0


def test_jsq_picks_shortest():
    chans = [ch("imm_manual", "manual", 20, 6, 30), ch("imm_ego", "ego", 4, 8, 12)]
    assert jsq_recommend(chans) == "imm_ego"


def test_ineligible_never_ego():
    chans = [ch("imm_manual", "manual", 20, 6, 30), ch("imm_ego", "ego", 0, 8, 12)]
    p = make_persona(ego_eligible=False)
    rng = random.Random(1)
    for _ in range(200):
        assert choose_channel(p, chans, "imm_ego", W, rng) == "imm_manual"


def test_recommend_only_affects_app_users():
    """同样场景下，关闭 App 后推荐不应改变选择；开启 App 且高遵从，推荐 manual 能显著拉高 manual 率。"""
    chans = [ch("imm_manual", "manual", 2, 6, 30), ch("imm_ego", "ego", 2, 8, 12)]

    def freq(persona, rec, n=400):
        rng = random.Random(7)
        m = 0
        for _ in range(n):
            if choose_channel(persona, chans, rec, W, rng) == "imm_manual":
                m += 1
        return m / n

    no_app = make_persona(app_use=False, compliance=0.9, ego_preference=0.95)
    f_norec = freq(no_app, None)
    f_rec = freq(no_app, "imm_manual")
    assert abs(f_rec - f_norec) < 0.05  # 不用 App，推荐几乎无影响

    app_user = make_persona(app_use=True, compliance=0.95, ego_preference=0.3)
    base = freq(app_user, None)
    pushed = freq(app_user, "imm_manual")
    assert pushed > base + 0.15  # 推荐显著提升被推荐通道份额


def test_zero_compliance_ignores_recommendation():
    chans = [ch("imm_manual", "manual", 2, 6, 30), ch("imm_ego", "ego", 2, 8, 12)]
    p = make_persona(compliance=0.0, ego_preference=0.5)
    rng = random.Random(11)

    def f(rec):
        r = random.Random(11)
        m = 0
        for _ in range(400):
            if choose_channel(p, chans, rec, W, r) == "imm_manual":
                m += 1
        return m / 400

    assert abs(f("imm_manual") - f(None)) < 0.05


def test_initial_lane_prefers_short():
    rng = random.Random(3)
    counts = [0] * 4
    for _ in range(400):
        counts[choose_initial_lane([8, 8, 0, 8], rng)] += 1
    assert counts[2] > counts[0]  # 空道被选最多


def test_jockey_rules():
    rng = random.Random(4)
    waits = [200, 80]
    # 没等够耐心：不换
    assert maybe_jockey(make_persona(), 0, waits, 10, 30, rng) is None
    # 等够了、邻道快很多、jockey_prob=1：换到 lane1
    assert maybe_jockey(make_persona(jockey_prob=1.0), 0, waits, 300, 30, rng) == 1
    # 差距不足：不换
    assert maybe_jockey(make_persona(jockey_prob=1.0), 0, [200, 190], 300, 30, rng) is None
    # 换队概率为 0：不换
    assert maybe_jockey(make_persona(jockey_prob=0.0), 0, waits, 300, 30, rng) is None


def test_factory_mix_sums_and_ranges():
    f = PersonaFactory(rng=random.Random(123))
    assert abs(sum(f.mix.values()) - 1.0) < 1e-9
    seen = set()
    for _ in range(1000):
        p = f.sample()
        seen.add(p.archetype)
        assert 0.0 <= p.compliance <= 1.0
        assert p.patience_sec >= 30.0
        assert isinstance(p.ego_eligible, bool)
        assert isinstance(p.app_use, bool)
    assert len(seen) == len(f.mix)  # 各原型都能被抽到
