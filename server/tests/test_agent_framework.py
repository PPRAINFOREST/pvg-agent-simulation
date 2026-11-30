"""动态派生智能体框架测试。

不依赖真实大模型和数据库，ReAct 用脚本化 mock 驱动，验证：
- 模板库预置与动态生成、沉淀、清理
- 两个工具池的注册与能力隔离
- 旅客状态机的感知、选道、差事与耗时累计
- DAG 环检测、缺失依赖、依赖顺序与并行
- 无 key 失败路径与 ReAct 收敛、死循环检测
- 多叶子聚合统计
"""
import asyncio
import random

import pytest

import app.agent.react as react_module
from app.abm.personas import PersonaFactory
from app.agent.llm_provider import (
    ChatResponse,
    LLMUnavailable,
    build_providers,
    chat_with_failover,
)
from app.agent.orchestrator import aggregate_results
from app.agent.registry import CapabilityRegistry, ToolContext
from app.agent.scheduler import CyclicGraphError, DAGScheduler
from app.agent.template_store import TemplateStore
from app.agent.tools.assistant_tools import register_assistant_tools
from app.agent.tools.passenger_tools import register_passenger_tools
from app.agent.types import (
    AgentResult,
    EnvironmentContext,
    Message,
    PassengerState,
    ToolCall,
)


# ----------------------------------------------------------------------
# 辅助构造
# ----------------------------------------------------------------------
def build_environment(queue_len=6):
    from app.venues.venue_store import load_venue
    venue = load_venue()
    floor = venue["terminals"]["T2"]["floors"]["L2"]
    points = [
        {
            "id": sp["id"],
            "mode": sp.get("mode"),
            "lanes": sp.get("lanes", 1),
            "service_sec": round(3600.0 / max(1, sp.get("serviceRatePerHour", 120)), 1),
            "queue_len": queue_len,
        }
        for sp in floor["servicePoints"]
    ]
    return EnvironmentContext(
        service_points=points, pois=list(floor["pois"]),
        anchor={"x": 0.0, "y": 0.0},
    )


def make_passenger(seed=7):
    state = PassengerState(
        role_name="测试旅客", x=0.0, y=0.0,
        needs={"toilet": 0.5, "shop": 0.1, "food": 0.2, "charge": 0.3},
        departure=30.0,
    )
    registry = CapabilityRegistry()
    register_passenger_tools(registry)
    context = ToolContext(
        passenger_state=state, environment=build_environment(),
        persona={"archetype": "young_student", "ego_eligible": True},
        rng=random.Random(seed),
    )
    return registry, context, state


def install_fake_chat(responses):
    counter = {"n": 0}

    async def fake_chat(messages, tools=None, temperature=0.7, timeout=60.0):
        value = responses[min(counter["n"], len(responses) - 1)]
        counter["n"] += 1
        return value

    react_module.chat_with_failover = fake_chat
    return counter


def restore_chat():
    # 每个测试结束后恢复真实函数，避免污染后续测试
    from app.agent.llm_provider import chat_with_failover as real_chat
    react_module.chat_with_failover = real_chat


# ----------------------------------------------------------------------
# 模板库与工具注册
# ----------------------------------------------------------------------
def test_template_store_seed():
    store = TemplateStore()
    assert len(store.list_all()) == 6
    assert store.get("young_student") is not None
    assert store.get("not_exist") is None


def test_dynamic_template_lifecycle():
    store = TemplateStore()
    spec = store.define(
        "custom_x", "自定义类",
        {"archetype": "young_student"}, ["perceive"],
    )
    assert spec.ephemeral is True
    assert len(store.list_all()) == 7
    # 临时模板在清理时被删除
    assert store.cleanup_ephemeral() == 1
    assert store.get("custom_x") is None
    # 沉淀后不再被清理
    spec2 = store.define("custom_y", "自定义类2", {"archetype": "business_frequent"})
    store.promote("custom_y")
    assert store.cleanup_ephemeral() == 0
    assert store.get("custom_y") is not None


def test_tool_pools_isolated():
    passenger = CapabilityRegistry()
    register_passenger_tools(passenger)
    assistant = CapabilityRegistry()
    register_assistant_tools(assistant)
    # 旅客池 9 个动作，助手池 5 个工具，无交集
    assert len(passenger.names()) == 9
    assert len(assistant.names()) == 5
    assert set(passenger.names()).isdisjoint(set(assistant.names()))


# ----------------------------------------------------------------------
# 旅客状态机
# ----------------------------------------------------------------------
def test_passenger_state_machine():
    async def scenario():
        registry, context, state = make_passenger()
        seen = await registry.execute("perceive", {}, context)
        assert len(seen["data"]["service_points"]) == 4

        wait = await registry.execute("estimate_wait",
                                      {"channel_id": "imm_manual"}, context)
        assert wait["ok"] is True
        assert wait["data"]["estimated_wait_sec"] > 0

        feasible = await registry.execute("check_feasible", {}, context)
        assert any(c["feasible"] for c in feasible["data"]["channels"])

        poi = await registry.execute("find_poi", {"category": "toilet"}, context)
        target = poi["data"]["found"]["id"]

        plan = await registry.execute("plan_trip", {"poi_id": target}, context)
        assert plan["data"]["total_sec"] > 0

        channel = await registry.execute(
            "select_channel", {"channel_id": "imm_ego"}, context
        )
        assert state.selected_channel == "imm_ego"
        assert channel["data"]["waited_sec"] >= 0

        errand = await registry.execute(
            "run_errand", {"poi_id": target, "category": "toilet"}, context
        )
        assert state.needs["toilet"] == 0.0
        # 按差事类别记录并去重，一次行程每类差事最多一次
        assert "toilet" in state.errand_done
        assert state.elapsed_sec > 0
        return errand

    asyncio.run(scenario())


def test_invalid_tool_returns_error():
    async def scenario():
        registry, context, state = make_passenger()
        bad = await registry.execute("estimate_wait",
                                     {"channel_id": "ghost"}, context)
        assert bad["ok"] is False
        assert "error" in bad
    asyncio.run(scenario())


# ----------------------------------------------------------------------
# DAG 调度
# ----------------------------------------------------------------------
async def _noop(value=None):
    return value


def test_dag_cycle_detected():
    scheduler = DAGScheduler()
    scheduler.add("a", lambda: _noop("a"), deps=["b"])
    scheduler.add("b", lambda: _noop("b"), deps=["a"])
    with pytest.raises(CyclicGraphError):
        asyncio.run(scheduler.execute())


def test_dag_missing_dependency():
    scheduler = DAGScheduler()
    scheduler.add("a", lambda: _noop("a"), deps=["ghost"])
    with pytest.raises(ValueError):
        asyncio.run(scheduler.execute())


def test_dag_dependency_order():
    order = []

    async def record(name):
        order.append(name)
        return name

    scheduler = DAGScheduler()
    scheduler.add("a", lambda: record("a"), deps=["b"])
    scheduler.add("b", lambda: record("b"), deps=[])
    result = asyncio.run(scheduler.execute())
    assert order == ["b", "a"]
    assert result == {"a": "a", "b": "b"}


def test_dag_parallel_execution():
    async def slow(name):
        import asyncio as aio
        await aio.sleep(0.05)
        return name

    scheduler = DAGScheduler(max_concurrency=4)
    for node_id in ("x", "y", "z"):
        scheduler.add(node_id, lambda n=node_id: slow(n), deps=[])
    result = asyncio.run(scheduler.execute())
    assert set(result) == {"x", "y", "z"}


# ----------------------------------------------------------------------
# 失败路径与 ReAct
# ----------------------------------------------------------------------
def test_no_key_failover():
    async def scenario():
        from app.core.config import settings
        original = settings.deepseek_api_key
        settings.deepseek_api_key = ""
        try:
            assert build_providers() == []
            with pytest.raises(LLMUnavailable):
                await chat_with_failover([Message(role="user", content="hi")])
        finally:
            settings.deepseek_api_key = original
    asyncio.run(scenario())


def test_react_converges():
    async def scenario():
        registry, context, state = make_passenger()
        install_fake_chat([
            ChatResponse(None, [ToolCall("c1", "perceive", {})]),
            ChatResponse(None, [ToolCall("c2", "select_channel",
                                         {"channel_id": "imm_ego"})]),
            ChatResponse("我选择自助通关。", []),
        ])
        try:
            outcome = await react_module.run_react(
                [Message(role="user", content="走一遍")],
                registry, registry.names(), context, max_steps=12,
            )
        finally:
            restore_chat()
        assert outcome.status == "completed"
        assert outcome.final_content == "我选择自助通关。"
        assert state.selected_channel == "imm_ego"
        assert len(outcome.trajectory) == 2
    asyncio.run(scenario())


def test_react_loop_detected():
    async def scenario():
        registry, context, state = make_passenger()
        install_fake_chat([
            ChatResponse(None, [ToolCall("cx", "perceive", {})]),
        ])
        try:
            outcome = await react_module.run_react(
                [Message(role="user", content="卡住")],
                registry, registry.names(), context, max_steps=12,
            )
        finally:
            restore_chat()
        assert outcome.status == "loop_detected"
    asyncio.run(scenario())


def test_react_max_steps():
    async def scenario():
        registry, context, state = make_passenger()
        # 每次都调用不同工具，避免触发死循环，但始终不收敛
        sequence = [
            ChatResponse(None, [ToolCall(f"c{i}", "perceive", {"i": i})])
            for i in range(20)
        ]
        install_fake_chat(sequence)
        try:
            outcome = await react_module.run_react(
                [Message(role="user", content="不收敛")],
                registry, registry.names(), context, max_steps=4,
            )
        finally:
            restore_chat()
        assert outcome.status == "max_steps"
    asyncio.run(scenario())


# ----------------------------------------------------------------------
# 聚合
# ----------------------------------------------------------------------
def test_aggregate_results():
    def make(name, channel, elapsed, errand):
        state = {
            "selected_channel": channel,
            "errand_done": [errand] if errand else [],
        }
        return AgentResult(
            role_name=name, status="completed", result=state,
            metrics={"elapsed_sec": elapsed}, final_state=state,
            trajectory=[], summary="",
        )

    results = [
        make("p1", "imm_ego", 100.0, "toilet"),
        make("p2", "imm_manual", 200.0, "food"),
        make("p3", "imm_ego", 150.0, "toilet"),
    ]
    aggregate = aggregate_results(results)
    assert aggregate["leaf_count"] == 3
    assert aggregate["channel_distribution"] == {"imm_ego": 2, "imm_manual": 1}
    assert aggregate["errand_frequency"] == {"toilet": 2, "food": 1}
    assert aggregate["elapsed_sec"]["mean"] == 150.0
    assert aggregate["elapsed_sec"]["max"] == 200.0
