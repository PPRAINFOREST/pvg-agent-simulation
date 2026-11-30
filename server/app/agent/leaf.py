"""叶子装配：上下文隔离、人设组装、能力过滤与结果回收。

每个叶子在全新消息列表中启动，看不到主智能体对话和其他叶子。
人设由 PersonaFactory 从该类型分布抽样，再用 persona_overrides 覆盖。
总超时由 asyncio.wait_for 控制，超时后返回明确状态而非挂死。
"""
from __future__ import annotations

import asyncio
import logging
import random

from app.abm.errands import init_departure, init_needs
from app.abm.personas import Persona, PersonaFactory
from app.agent.registry import CapabilityRegistry, ToolContext
from app.agent.react import run_react
from app.agent.types import (
    AgentResult,
    EnvironmentContext,
    Message,
    PassengerState,
    SpawnSpec,
)

logger = logging.getLogger("agent.leaf")

# 硬约束
DEFAULT_MAX_STEPS = 12
DEFAULT_TOTAL_TIMEOUT = 180.0
DEFAULT_TEMPERATURE = 0.7


def _persona_to_dict(persona: Persona) -> dict:
    return {
        "archetype": persona.archetype,
        "ego_eligible": persona.ego_eligible,
        "app_use": persona.app_use,
        "ego_preference": persona.ego_preference,
        "compliance": persona.compliance,
        "urgency": persona.urgency,
        "patience_sec": persona.patience_sec,
        "jockey_prob": persona.jockey_prob,
        "language": persona.language,
        "nationality": persona.nationality,
    }


def _build_system_prompt(persona: dict, task: str) -> str:
    lines = [
        "你是一名刚抵达上海浦东机场的入境旅客，正在机场内自主行动。",
        f"你的人群类型是 {persona['archetype']}，使用语言 {persona['language']}。",
        f"你是否具备自助通关资格：{persona['ego_eligible']}，是否使用手机应用：{persona['app_use']}。",
        f"你的自助偏好 {round(persona['ego_preference'], 2)}，"
        f"对建议的遵从度 {round(persona['compliance'], 2)}，"
        f"紧迫度 {round(persona['urgency'], 2)}，耐心 {round(persona['patience_sec'], 1)} 秒。",
        "你只能通过 perceive 等工具获得自身周围的信息，不能假设看不到的排队或设施。",
        "等待时间、距离、耗时、资格等客观事实必须调用工具获取，不能凭空估计。",
        "你要像真实旅客一样自主权衡并做出选择。",
        f"你本轮的任务是：{task}",
        "完成后用第一人称简要说明你的决策过程和最终选择。",
    ]
    return "\n".join(lines)


async def run_leaf(spec: SpawnSpec, archetype: str,
                   environment: EnvironmentContext, registry: CapabilityRegistry,
                   factory: PersonaFactory, *, seed: int | None = None,
                   max_steps: int = DEFAULT_MAX_STEPS,
                   total_timeout: float = DEFAULT_TOTAL_TIMEOUT) -> AgentResult:
    rng = random.Random(seed)

    # 人设：工厂抽样 + 主智能体覆盖
    sampled = factory.sample(archetype)
    persona = _persona_to_dict(sampled)
    persona.update(spec.persona_overrides)

    # 初始情境：需求与紧急度从该类型分布抽样，环境侧随机受 rng 控制
    needs = init_needs(archetype, rng)
    departure = init_departure(archetype, rng)
    anchor = spec.initial_state or environment.anchor or {"x": 0.0, "y": 0.0}
    state = PassengerState(
        role_name=spec.role_name,
        x=float(anchor.get("x", 0.0)),
        y=float(anchor.get("y", 0.0)),
        speed=float(anchor.get("speed", 1.2)),
        needs=needs,
        departure=departure,
    )

    context = ToolContext(
        passenger_state=state,
        environment=environment,
        persona=persona,
        rng=rng,
    )

    messages = [
        Message(role="system", content=_build_system_prompt(persona, spec.task)),
        Message(role="user", content=spec.task),
    ]

    try:
        outcome = await asyncio.wait_for(
            run_react(
                messages, registry, spec.capabilities, context,
                max_steps=max_steps, temperature=DEFAULT_TEMPERATURE,
            ),
            timeout=total_timeout,
        )
    except asyncio.TimeoutError:
        logger.warning("叶子 %s 总超时", spec.role_name)
        return AgentResult(
            role_name=spec.role_name,
            status="timeout",
            result=state.public_view(),
            metrics={"elapsed_sec": state.elapsed_sec},
            final_state=state.public_view(),
            trajectory=[],
            summary="该旅客未能在规定时间内完成决策",
        )

    metrics = {
        "elapsed_sec": round(state.elapsed_sec, 1),
        "steps": outcome.steps,
        "errand_count": len(state.errand_done),
        "selected_channel": state.selected_channel,
    }
    return AgentResult(
        role_name=spec.role_name,
        status=outcome.status,
        result=state.public_view(),
        metrics=metrics,
        final_state=state.public_view(),
        trajectory=outcome.trajectory_dicts(),
        summary=outcome.final_content or "",
    )
