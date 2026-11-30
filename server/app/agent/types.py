"""动态派生智能体框架的核心数据结构。

只依赖标准库，与具体大模型和工程框架解耦。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Any


# ----------------------------------------------------------------------
# 大模型消息与工具调用
# ----------------------------------------------------------------------
@dataclass
class ToolCall:
    """一次函数调用请求，对齐 OpenAI tool_calls 结构。"""
    id: str
    name: str
    arguments: dict[str, Any]

    def to_provider(self) -> dict:
        return {
            "id": self.id,
            "type": "function",
            "function": {
                "name": self.name,
                # OpenAI 兼容协议要求 arguments 为 JSON 字符串，不是对象
                "arguments": json.dumps(self.arguments, ensure_ascii=False),
            },
        }


@dataclass
class Message:
    """一条聊天消息。tool_calls 仅 assistant 角色使用，tool_call_id 仅 tool 角色使用。"""
    role: str
    content: str | None = None
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None
    name: str | None = None

    def to_provider(self) -> dict:
        out: dict[str, Any] = {"role": self.role}
        if self.content is not None:
            out["content"] = self.content
        if self.name is not None:
            out["name"] = self.name
        if self.tool_calls:
            out["tool_calls"] = [tc.to_provider() for tc in self.tool_calls]
        if self.tool_call_id is not None:
            out["tool_call_id"] = self.tool_call_id
        return out


@dataclass
class ToolSpec:
    """一个可调用工具的规格，parameters 为 JSON Schema。"""
    name: str
    description: str
    parameters: dict[str, Any]
    strict: bool = False

    def to_provider(self) -> dict:
        function: dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }
        if self.strict:
            function["strict"] = True
        return {"type": "function", "function": function}


# ----------------------------------------------------------------------
# 旅客情境状态与环境上下文
# ----------------------------------------------------------------------
@dataclass
class PassengerState:
    """一个模拟旅客在独立 ReAct 循环中的情境状态。

    叶子每次调用工具都会更新该状态，框架不依赖完整 SimEngine 步进，
    以便多个叶子并行运行且互不干扰。
    """
    role_name: str
    x: float = 0.0
    y: float = 0.0
    speed: float = 1.2
    needs: dict[str, float] = field(default_factory=dict)
    departure: float = 0.0
    selected_channel: str | None = None
    errand_done: list[str] = field(default_factory=list)
    current_phase: str = "start"
    finished: bool = False
    elapsed_sec: float = 0.0

    def public_view(self) -> dict:
        return {
            "role_name": self.role_name,
            "position": {"x": round(self.x, 1), "y": round(self.y, 1)},
            "needs": {k: round(v, 2) for k, v in self.needs.items()},
            "departure": round(self.departure, 1),
            "selected_channel": self.selected_channel,
            "errand_done": list(self.errand_done),
            "phase": self.current_phase,
            "finished": self.finished,
            "elapsed_sec": round(self.elapsed_sec, 1),
        }


@dataclass
class EnvironmentContext:
    """叶子可感知的环境上下文，由场地数据和排队快照构造。

    服务点描述通道与排队，POI 描述四类差事的可达点位。
    叶子只能通过 perceive 工具读取该上下文，看不到全局之外的信息。
    """
    service_points: list[dict] = field(default_factory=list)
    pois: list[dict] = field(default_factory=list)
    anchor: dict[str, float] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)


# ----------------------------------------------------------------------
# 轨迹与结果
# ----------------------------------------------------------------------
@dataclass
class TrajectoryStep:
    """ReAct 单步记录，用于可解释轨迹。"""
    step: int
    thought: str | None = None
    tool_name: str | None = None
    tool_arguments: dict[str, Any] | None = None
    observation: Any = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class AgentResult:
    """叶子收敛后的结构化结果。"""
    role_name: str
    status: str
    result: dict[str, Any]
    metrics: dict[str, Any]
    final_state: dict[str, Any]
    trajectory: list[dict[str, Any]]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ----------------------------------------------------------------------
# 派生规格与类型模板
# ----------------------------------------------------------------------
@dataclass
class SpawnSpec:
    """spawn 元工具的参数。"""
    role_name: str
    task: str
    capabilities: list[str]
    template_ref: str | None = None
    persona_overrides: dict[str, Any] = field(default_factory=dict)
    initial_state: dict[str, Any] = field(default_factory=dict)


@dataclass
class TemplateSpec:
    """人群类型模板，纯数据结构，不运行。"""
    template_id: str
    display_name: str
    persona: dict[str, Any]
    default_capabilities: list[str]
    ephemeral: bool = True
    usage_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
