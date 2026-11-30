"""自动评估报告层测试：指标计数、口径与渲染正确性。"""
from app.report import collect_metrics, render_markdown
from app.report.metrics import _percentile
from app.sim.engine import SimEngine


def make_engine(l2, sim, steps=400, seed=42):
    e = SimEngine(l2, sim, population_scale=200, floor_share=1.0,
                  arrival_index=3, seed=seed)
    for _ in range(steps):
        e.step()
    return e


def test_percentile_known_values():
    s = sorted([1, 2, 3, 4])
    assert _percentile(s, 0) == 1
    assert _percentile(s, 1) == 4
    assert _percentile(s, 0.5) == 2.5


def test_counts_match_events(l2, sim):
    e = make_engine(l2, sim)
    m = collect_metrics(e, seed=42)
    expected = {"spawn": 0, "exit": 0, "enqueue": 0,
                "service_complete": 0, "jockey": 0}
    for r in e.events.records():
        if r["type"] in expected:
            expected[r["type"]] += 1
    assert m["counts"]["spawned"] == expected["spawn"]
    assert m["counts"]["exited"] == expected["exit"]
    assert m["counts"]["enqueued"] == expected["enqueue"]
    assert m["counts"]["services_completed"] == expected["service_complete"]
    assert m["counts"]["jockeys"] == expected["jockey"]


def test_wait_samples_equal_completions(l2, sim):
    e = make_engine(l2, sim)
    m = collect_metrics(e, seed=42)
    total = sum(st["samples"] for st in m["wait"]["by_sp"].values())
    assert total == m["wait"]["overall"]["samples"]
    assert total == m["counts"]["services_completed"]


def test_channel_shares_sum_to_one(l2, sim):
    e = make_engine(l2, sim)
    m = collect_metrics(e, seed=42)
    assert abs(sum(c["share"] for c in m["channels"]["by_sp"]) - 1.0) < 0.01
    assert sum(c["count"] for c in m["channels"]["by_sp"]) == \
        m["channels"]["total_choices"]


def test_recommendation_compliance(l2, sim):
    e = make_engine(l2, sim)
    rec = collect_metrics(e, seed=42)["recommendation"]
    assert 0 <= rec["compliance_rate"] <= 1
    if rec["received"]:
        assert abs(rec["compliance_rate"]
                   - rec["followed"] / rec["received"]) < 0.001


def test_jockey_rate(l2, sim):
    e = make_engine(l2, sim)
    m = collect_metrics(e, seed=42)
    jk = m["jockey"]
    if jk["total"]:
        assert abs(jk["rate_per_enqueue"]
                   - jk["total"] / m["counts"]["enqueued"]) < 0.001


def test_meta_and_floor(l2, sim):
    e = make_engine(l2, sim)
    meta = collect_metrics(e, seed=42)["meta"]
    assert meta["floor_id"] == "L2"
    assert meta["seed"] == 42
    assert meta["tick"] == 400
    assert meta["elapsed_sec"] == round(400 * sim["simRate"], 1)


def test_empty_engine_does_not_crash(l2, sim):
    e = SimEngine(l2, sim, population_scale=50, floor_share=1.0)
    md = render_markdown(collect_metrics(e))
    assert "评估报告" in md


def test_markdown_contains_metrics(l2, sim):
    e = make_engine(l2, sim)
    m = collect_metrics(e, seed=42)
    md = render_markdown(m, generated_at="2026-01-01 00:00:00")
    assert str(m["counts"]["spawned"]) in md
    assert "L2" in md
    assert "2026-01-01" in md


def test_markdown_with_insight(l2, sim):
    e = make_engine(l2, sim, steps=200)
    md = render_markdown(collect_metrics(e), insight="模型观点文本")
    assert "大模型解读" in md and "模型观点文本" in md
    assert "不作为确定性结论" in md


def test_llm_insight_paths(l2, sim, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app.report import llm_insight
    from app.agent.llm_provider import LLMUnavailable

    async def boom(messages, **kw):
        raise LLMUnavailable("no key")

    async def ok(messages, **kw):
        return SimpleNamespace(content="模型解读")

    monkeypatch.setattr(llm_insight, "chat_with_failover", boom)
    assert asyncio.run(llm_insight.generate_insight({})) is None

    monkeypatch.setattr(llm_insight, "chat_with_failover", ok)
    assert asyncio.run(llm_insight.generate_insight({})) == "模型解读"
