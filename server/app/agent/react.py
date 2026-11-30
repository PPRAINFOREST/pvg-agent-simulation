"""ReAct 循环引擎：主智能体与叶子共用，基于原生 Function Calling。

每轮调用大模型，模型返回 tool_calls 时框架执行工具并以 tool 角色喂回，
直到模型不再调用工具给出最终答案。内置最大步数、死循环检测和完整轨迹记录。
超时由上层 asyncio.wait_for 控制，本模块不吞超时异常。
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from app.agent.llm_provider import LLMError, chat_with_failover
from app.agent.registry import CapabilityRegistry, ToolContext
from app.agent.types import Message, ToolCall, TrajectoryStep

logger = logging.getLogger("agent.react")


@dataclass
class ReActOutcome:
    status: str  # completed | max_steps | loop_detected | error
    final_content: str | None
    steps: int
    trajectory: list[TrajectoryStep] = field(default_factory=list)
    messages: list[Message] = field(default_factory=list)

    def trajectory_dicts(self) -> list[dict]:
        return [t.to_dict() for t in self.trajectory]


def _signature(call: ToolCall) -> str:
    return call.name + ":" + json.dumps(call.arguments, sort_keys=True, ensure_ascii=False)


async def _run_tool_calls(calls: list[ToolCall], registry: CapabilityRegistry,
                          context: ToolContext) -> list[Message]:
    messages: list[Message] = []
    for call in calls:
        result = await registry.execute(call.name, call.arguments, context)
        messages.append(
            Message(
                role="tool",
                tool_call_id=call.id,
                content=json.dumps(result, ensure_ascii=False),
            )
        )
    return messages


async def run_react(initial_messages: list[Message], registry: CapabilityRegistry,
                    capabilities: list[str], context: ToolContext,
                    *, max_steps: int = 12, temperature: float = 0.7,
                    step_timeout: float = 60.0) -> ReActOutcome:
    messages = list(initial_messages)
    specs = registry.specs_for(capabilities)
    trajectory: list[TrajectoryStep] = []
    last_signature: str | None = None
    repeat_count = 0
    forced_stop: str | None = None

    for step in range(1, max_steps + 1):
        try:
            response = await chat_with_failover(
                messages, tools=specs, temperature=temperature,
                timeout=step_timeout,
            )
        except LLMError as exc:
            logger.warning("ReAct 大模型调用失败：%s", exc)
            return ReActOutcome(
                status="error", final_content=None, steps=step,
                trajectory=trajectory, messages=messages,
            )

        assistant = Message(role="assistant", content=response.content,
                            tool_calls=response.tool_calls or None)
        messages.append(assistant)

        if not response.tool_calls:
            return ReActOutcome(
                status="completed", final_content=response.content,
                steps=step, trajectory=trajectory, messages=messages,
            )

        tool_messages: list[Message] = []
        for call in response.tool_calls:
            signature = _signature(call)
            if signature == last_signature:
                repeat_count += 1
            else:
                repeat_count = 1
                last_signature = signature

            if repeat_count >= 3:
                # 连续三次同一调用，判定死循环，强制跳出
                forced_stop = "loop_detected"
                break
            if repeat_count == 2:
                # 第二次重复，先警告并给机会换方案
                tool_messages.append(
                    Message(
                        role="tool",
                        tool_call_id=call.id,
                        content=json.dumps(
                            {"ok": False,
                             "error": "你已连续重复同一调用，请基于已有信息换一种方案"},
                            ensure_ascii=False,
                        ),
                    )
                )
                trajectory.append(
                    TrajectoryStep(
                        step=step, thought=response.content,
                        tool_name=call.name, tool_arguments=call.arguments,
                        observation="重复调用警告",
                    )
                )
                continue

            result = await registry.execute(call.name, call.arguments, context)
            tool_messages.append(
                Message(
                    role="tool",
                    tool_call_id=call.id,
                    content=json.dumps(result, ensure_ascii=False),
                )
            )
            trajectory.append(
                TrajectoryStep(
                    step=step, thought=response.content,
                    tool_name=call.name, tool_arguments=call.arguments,
                    observation=result,
                )
            )

        if forced_stop:
            break
        messages.extend(tool_messages)

    # 达到步数上限或死循环：给一次不带工具的机会，基于已有信息给最佳答案
    if forced_stop:
        status = "loop_detected"
    else:
        status = "max_steps"
    fallback = await _final_answer(messages, temperature, step_timeout)
    return ReActOutcome(
        status=status, final_content=fallback, steps=max_steps,
        trajectory=trajectory, messages=messages,
    )


async def _final_answer(messages: list[Message], temperature: float,
                        step_timeout: float) -> str | None:
    messages = list(messages)
    messages.append(
        Message(
            role="system",
            content="工具调用已停止，请基于以上全部信息，直接给出当前最合理的答案。",
        )
    )
    try:
        response = await chat_with_failover(
            messages, tools=None, temperature=temperature,
            timeout=step_timeout,
        )
        return response.content
    except LLMError:
        return None
