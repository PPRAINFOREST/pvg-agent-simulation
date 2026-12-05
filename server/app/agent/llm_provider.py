"""异步大模型封装：OpenAI 兼容协议，主备自动切换，支持函数调用。

工程全异步，使用 httpx.AsyncClient。主模型为 DeepSeek，备用为火山方舟豆包，
备用配置通过环境变量注入，未配置时自动跳过。全部不可用时抛 LLMUnavailable，
由上层回退确定性 pipeline。
任何密钥只在运行时读取，不写入交付文档。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass

import httpx

from app.agent.types import Message, ToolCall, ToolSpec
from app.core.config import settings

logger = logging.getLogger("agent.llm")


class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    """未配置可用 provider 或全部 provider 调用失败。"""


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    model: str
    api_key: str


@dataclass
class ChatResponse:
    """标准化的大模型响应。"""
    content: str | None
    tool_calls: list[ToolCall]
    finish_reason: str | None = None


def build_providers() -> list[ProviderConfig]:
    """构造 provider 列表，主 DeepSeek，备豆包，无 key 的自动剔除。"""
    providers = [
        ProviderConfig(
            name="deepseek",
            base_url=settings.deepseek_base.rstrip("/"),
            model=settings.deepseek_model,
            api_key=settings.deepseek_api_key,
        ),
    ]
    ark_key = os.environ.get("ARK_API_KEY", "")
    if ark_key:
        providers.append(
            ProviderConfig(
                name="doubao",
                base_url=os.environ.get(
                    "ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3"
                ).rstrip("/"),
                model=os.environ.get("ARK_MODEL", "doubao-pro"),
                api_key=ark_key,
            )
        )
    return [p for p in providers if p.api_key]


def build_focus_providers() -> list[ProviderConfig]:
    """焦点旅客专用 provider 顺序：ecnu-plus 主、ecnu-max 备、DeepSeek 兜底。

    与问答链路 build_providers 分开，避免免费校内通道的可用性影响通用问答。
    ChatECNU 同 base_url 下两个模型按延迟与能力拆成两个 provider，plus 失败再切 max。
    """
    providers: list[ProviderConfig] = []
    if settings.chatecnu_api_key:
        base = settings.chatecnu_base.rstrip("/")
        providers.append(
            ProviderConfig(
                name="ecnu-plus",
                base_url=base,
                model=settings.chatecnu_plus_model,
                api_key=settings.chatecnu_api_key,
            )
        )
        providers.append(
            ProviderConfig(
                name="ecnu-max",
                base_url=base,
                model=settings.chatecnu_max_model,
                api_key=settings.chatecnu_api_key,
            )
        )
    if settings.deepseek_api_key:
        providers.append(
            ProviderConfig(
                name="deepseek",
                base_url=settings.deepseek_base.rstrip("/"),
                model=settings.deepseek_model,
                api_key=settings.deepseek_api_key,
            )
        )
    return providers


async def focus_chat_with_failover(messages: list[Message], tools: list[ToolSpec],
                                   *, temperature: float = 0.2,
                                   timeout: float) -> ChatResponse:
    """焦点决策调用：按 plus → max → DeepSeek 顺序切换，全部不可用抛 LLMUnavailable。

    温度压低到 0.2，让封闭枚举决策尽量稳定可复现；tools 为必填，无 tool_call 时
    由上层回退规则。
    """
    providers = build_focus_providers()
    if not providers:
        raise LLMUnavailable("未配置焦点旅客可用大模型 API key")

    last_error: Exception | None = None
    for cfg in providers:
        try:
            provider = LLMProvider(cfg, timeout=timeout, max_retries=0)
            return await provider.chat(messages, tools, temperature)
        except LLMError as exc:
            last_error = exc
            logger.warning("焦点 provider %s 不可用，尝试切换：%s", cfg.name, exc)
    raise LLMUnavailable(f"焦点全部 provider 不可用：{last_error}")


class LLMProvider:
    def __init__(self, config: ProviderConfig, *, timeout: float = 60.0,
                 max_retries: int = 2):
        self.config = config
        self.timeout = timeout
        self.max_retries = max_retries

    async def chat(self, messages: list[Message], tools: list[ToolSpec] | None = None,
                   temperature: float = 0.7) -> ChatResponse:
        payload: dict = {
            "model": self.config.model,
            "messages": [m.to_provider() for m in messages],
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = [t.to_provider() for t in tools]

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    resp = await client.post(
                        f"{self.config.base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.config.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                # 4xx 参数错误不重试，重试无意义；429 与 5xx 走退避重试
                if resp.status_code >= 400 and resp.status_code not in (429,) and resp.status_code < 500:
                    raise LLMError(
                        f"{self.config.name} 参数错误 {resp.status_code}: {resp.text[:200]}"
                    )
                resp.raise_for_status()
                return self._parse(resp.json())
            except (httpx.HTTPError, LLMError) as exc:
                last_error = exc
                if isinstance(exc, LLMError) and "参数错误" in str(exc):
                    break
                if attempt < self.max_retries:
                    backoff = float(2 ** attempt)
                    logger.warning(
                        "%s 调用失败，%s 秒后重试：%s",
                        self.config.name, backoff, exc,
                    )
                    await asyncio.sleep(backoff)
        raise LLMError(f"{self.config.name} 调用失败：{last_error}")

    def _parse(self, data: dict) -> ChatResponse:
        choice = data["choices"][0]
        message = choice.get("message", {})
        tool_calls: list[ToolCall] = []
        for raw in message.get("tool_calls") or []:
            fn = raw.get("function", {})
            raw_args = fn.get("arguments", "{}")
            if isinstance(raw_args, str):
                try:
                    arguments = json.loads(raw_args) if raw_args.strip() else {}
                except json.JSONDecodeError:
                    arguments = {}
            else:
                arguments = raw_args
            tool_calls.append(
                ToolCall(
                    id=raw.get("id", "call"),
                    name=fn.get("name", ""),
                    arguments=arguments,
                )
            )
        return ChatResponse(
            content=message.get("content"),
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason"),
        )


async def chat_with_failover(messages: list[Message], tools: list[ToolSpec] | None = None,
                             temperature: float = 0.7,
                             timeout: float = 60.0) -> ChatResponse:
    """按顺序遍历 provider，单个失败后切换，全部不可用时抛 LLMUnavailable。"""
    providers = build_providers()
    if not providers:
        raise LLMUnavailable("未配置任何可用大模型 API key")

    last_error: Exception | None = None
    for cfg in providers:
        try:
            provider = LLMProvider(cfg, timeout=timeout)
            return await provider.chat(messages, tools, temperature)
        except LLMError as exc:
            last_error = exc
            logger.warning("provider %s 不可用，尝试切换：%s", cfg.name, exc)
    raise LLMUnavailable(f"全部 provider 不可用：{last_error}")
