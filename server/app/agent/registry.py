"""能力注册表：工具注册、JSON Schema 生成、按能力清单过滤与统一执行。

工具 handler 统一签名为 async (arguments, context)，执行时由注册表捕获异常，
把错误结构化返回，避免单个工具失败导致整个 ReAct 循环崩溃。
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from app.agent.types import EnvironmentContext, PassengerState, ToolSpec

logger = logging.getLogger("agent.registry")

ToolHandler = Callable[[dict[str, Any], "ToolContext"], Awaitable[Any]]


@dataclass
class ToolContext:
    """工具执行的运行时上下文。

    叶子工具读写 passenger_state 与 environment，orchestrator 仅主智能体
    元工具使用，用于回调 spawn 等派生能力。
    """
    passenger_state: PassengerState | None = None
    environment: EnvironmentContext | None = None
    persona: dict[str, Any] = field(default_factory=dict)
    orchestrator: Any = None
    rng: random.Random | None = None


@dataclass
class ToolEntry:
    spec: ToolSpec
    handler: ToolHandler


class CapabilityRegistry:
    def __init__(self):
        self._entries: dict[str, ToolEntry] = {}

    def register(self, name: str, description: str, parameters: dict[str, Any],
                 handler: ToolHandler, strict: bool = False) -> None:
        if name in self._entries:
            raise ValueError(f"工具已注册：{name}")
        self._entries[name] = ToolEntry(
            spec=ToolSpec(
                name=name,
                description=description,
                parameters=parameters,
                strict=strict,
            ),
            handler=handler,
        )

    def has(self, name: str) -> bool:
        return name in self._entries

    def names(self) -> list[str]:
        return list(self._entries.keys())

    def specs_for(self, capability_names: list[str]) -> list[ToolSpec]:
        specs: list[ToolSpec] = []
        for name in capability_names:
            entry = self._entries.get(name)
            if entry is not None:
                specs.append(entry.spec)
        return specs

    async def execute(self, name: str, arguments: dict[str, Any],
                      context: ToolContext) -> dict[str, Any]:
        entry = self._entries.get(name)
        if entry is None:
            return {"ok": False, "error": f"工具不存在：{name}"}
        try:
            data = await entry.handler(arguments, context)
            return {"ok": True, "data": data}
        except Exception as exc:  # 工具失败不崩溃，作为观察结果喂回
            logger.exception("工具 %s 执行失败", name)
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
