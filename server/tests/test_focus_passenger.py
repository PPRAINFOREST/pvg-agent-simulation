"""焦点旅客运行时大模型的 mock 测试。

假模型只存在于本测试文件，通过替换 FocusRuntime 内部调用的 LLM 函数实现，
不发起任何真实网络请求。覆盖七类路径：
1. 动态补位只标 flow 旅客且不超过目标数；
2. 合法 function calling 动作生效；
3. 模型无 tool_call 回退规则；
4. 模型异常或超时回退规则；
5. 过期 decision_seq 结果被丢弃；
6. 单 step 性能在 0.12 秒预算内；
7. L3 空侧焦点旅客的差事决策经模型生效到去办差事。
"""
import asyncio
import time

from app.abm import errands as er
from app.agent.focus_runtime import FocusRuntime
from app.agent.llm_provider import ChatResponse, LLMError
from app.agent.types import ToolCall
from app.sim.engine import SimEngine
from app.sim.flight_engine import FlightEngine

FOCUS_TARGET = 10


def make_engine(l2, sim, **kw):
    return SimEngine(l2, sim, population_scale=200, floor_share=1.0,
                     arrival_index=3, enable_focus_llm=True, **kw)


def make_runtime(monkeypatch, tool_call=None, error=None, no_tool=False):
    """构造一个把 LLM 调用替换成假模型的运行时。"""
    runtime = FocusRuntime()

    async def fake_chat(messages, tools, *, temperature=0.2, timeout=8.0):
        if error is not None:
            raise error
        if no_tool or tool_call is None:
            return ChatResponse(content=None, tool_calls=[],
                                finish_reason="stop")
        return ChatResponse(content=None, tool_calls=[tool_call],
                            finish_reason="tool_calls")

    monkeypatch.setattr(
        "app.agent.focus_runtime.focus_chat_with_failover", fake_chat)
    return runtime


def channel_tool_call(channel_id):
    return ToolCall(
        id="call_1", name="select_channel",
        arguments={"channel_id": channel_id, "reason": "测试选择"})


async def pump_until(engine, runtime, steps):
    for _ in range(steps):
        engine.step()
        await runtime.pump(engine)
        await asyncio.sleep(0)  # 让假模型的即时任务执行完


def test_focus_assignment_only_flow(l2, sim):
    e = make_engine(l2, sim)
    for _ in range(300):
        e.step()
    focus = [w for w in e.walkers if w.is_focus]
    assert focus, "持续到达后应补出焦点旅客"
    assert all(w.kind == "flow" for w in focus), "背景漫游者不能被标为焦点"
    assert len(focus) <= FOCUS_TARGET
    assert all(w.focus_history for w in focus)


def test_valid_channel_decision_applies(l2, sim, monkeypatch):
    e = make_engine(l2, sim)
    # 先跑到出现挂起的焦点旅客，再取其候选通道构造合法 tool_call
    pending_id = None
    for _ in range(300):
        e.step()
        aw = [w for w in e.walkers if w.phase == "awaitChannel"]
        if aw:
            pending_id = aw[0].id
            break
    assert pending_id is not None
    w = e._walker_by_id(pending_id)
    seq = w.decision_seq
    step = e._current_step(w)
    dp = e.dp_by_id[step["decisionPointId"]]
    chosen = dp["options"][0]
    runtime = make_runtime(monkeypatch, channel_tool_call(chosen))

    async def scenario():
        await runtime.pump(e)
        await asyncio.sleep(0)
    asyncio.run(scenario())
    assert w.phase == "toQueue"
    assert w.chosen_sp == chosen
    assert w.decision_seq == seq  # 生效不改变序号
    assert any("大模型决定走通道" in h["text"] for h in w.focus_history)


def test_no_tool_call_falls_back(l2, sim, monkeypatch):
    e = make_engine(l2, sim)
    runtime = make_runtime(monkeypatch, no_tool=True)

    async def scenario():
        await pump_until(e, runtime, 250)
    asyncio.run(scenario())
    # 回退后没有旅客卡在等待态，且焦点旅客仍在正常流程内推进
    assert not [w for w in e.walkers
                if w.phase in ("awaitChannel", "awaitErrand")]


def test_provider_error_falls_back(l2, sim, monkeypatch):
    e = make_engine(l2, sim)
    runtime = make_runtime(monkeypatch, error=LLMError("模拟超时"))

    async def scenario():
        await pump_until(e, runtime, 250)
    asyncio.run(scenario())
    assert not [w for w in e.walkers
                if w.phase in ("awaitChannel", "awaitErrand")]


def test_stale_decision_is_dropped(l2, sim):
    e = make_engine(l2, sim)
    target = None
    for _ in range(300):
        e.step()
        aw = [w for w in e.walkers if w.phase == "awaitChannel"]
        if aw:
            target = aw[0]
            break
    assert target is not None
    stale_seq = target.decision_seq - 1
    # 用一个过期序号直接生效，旅客应保持挂起状态不变
    e.apply_focus_decision(
        target.id, stale_seq, channel_tool_call(target.id))
    assert target.phase == "awaitChannel"
    assert target.chosen_sp is None


def test_single_step_performance(l2, sim):
    e = SimEngine(l2, sim, population_scale=2000, floor_share=1.0,
                  arrival_index=3, enable_focus_llm=False)
    for _ in range(40):
        e.step()
    timings = []
    for _ in range(20):
        t0 = time.perf_counter()
        e.step()
        timings.append(time.perf_counter() - t0)
    worst = max(timings)
    assert worst < 0.12, "单 step 必须稳在 0.12 秒预算内，实测 %.4f 秒" % worst


def make_l3_engine(venue, sim, seed=7):
    l3 = venue["terminals"]["T2"]["floors"]["L3"]
    eng = FlightEngine(l3, sim, seed=seed)
    # conftest 已把 settings 的焦点开关关闭，这里在引擎上显式开启。
    eng.enable_focus_llm = True
    return eng


def make_l3_runtime(monkeypatch, engine):
    """按工具名分流的假模型：通道请求选第一条，差事请求选一个时间可行的类别。"""
    runtime = FocusRuntime()

    async def fake_chat(messages, tools, *, temperature=0.2, timeout=8.0):
        if tools[0].name == "select_channel":
            channel_id = tools[0].parameters["properties"]["channel_id"]["enum"][0]
            args = {"channel_id": channel_id, "reason": "测试选择"}
        else:
            category = None
            for w in (x for x in engine.walkers if x.phase == "awaitErrand"):
                for cat in er.NEED_CATEGORIES:
                    if engine._rule_trace_for_category(w, cat) is not None:
                        category = cat
                        break
                if category:
                    break
            if category:
                args = {"action": "errand", "category": category, "reason": "测试"}
            else:
                args = {"action": "wait", "reason": "测试"}
        return ChatResponse(
            content=None,
            tool_calls=[ToolCall(id="call_1", name=tools[0].name, arguments=args)],
            finish_reason="tool_calls")

    monkeypatch.setattr(
        "app.agent.focus_runtime.focus_chat_with_failover", fake_chat)
    return runtime


def test_l3_airside_errand_decision_applies(venue, sim, monkeypatch):
    eng = make_l3_engine(venue, sim)
    runtime = make_l3_runtime(monkeypatch, eng)

    async def scenario():
        for _ in range(1500):
            eng.step()
            await runtime.pump(eng)
            await asyncio.sleep(0)
            if any(w.phase == "toErrand" and w.is_focus for w in eng.walkers):
                return True
        return False

    applied = asyncio.run(scenario())
    assert applied, "空侧差事决策应经模型生效到 toErrand"
    w = next(w for w in eng.walkers if w.phase == "toErrand" and w.is_focus)
    assert w.errand_cat and w.errand_poi_id
    assert any("大模型决定去" in h["text"] for h in w.focus_history)
