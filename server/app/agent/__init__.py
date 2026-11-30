"""动态派生智能体框架。

主智能体即政策助手，运行时通过能力池组合动态派生模拟旅客叶子，
叶子基于原生 Function Calling 跑 LLM ReAct，依赖调度用 DAG 落地。
"""
from app.agent.types import (
    AgentResult,
    EnvironmentContext,
    Message,
    PassengerState,
    SpawnSpec,
    TemplateSpec,
    ToolSpec,
)

__all__ = [
    "AgentResult",
    "EnvironmentContext",
    "Message",
    "PassengerState",
    "SpawnSpec",
    "TemplateSpec",
    "ToolSpec",
]
