"""焦点旅客异步运行时：把引擎的待决策请求经信号量发给大模型，结果回写引擎。

引擎保持同步、可独立测试，本模块承担唯一的异步与网络职责：
- 信号量把在飞请求锁死在配置并发数，避免压垮模型额度；
- 每次调用用 asyncio.wait_for 卡超时，超时或任何异常都回退规则，不抛进主循环；
- 模型未返回 tool_call 时视为无效结果，回退规则。

运行时只负责发起调用与回收，旅客的移动、选点、生效与版本校验全部在引擎内完成，
因此把模型换成测试目录里的假模型即可离线复现，不依赖真实网络。
"""
from __future__ import annotations

import asyncio
import logging

from app.agent.llm_provider import focus_chat_with_failover
from app.core.config import settings

logger = logging.getLogger("agent.focus")


class FocusRuntime:
    def __init__(self, semaphore: int | None = None, timeout: float | None = None):
        self._semaphore = (
            settings.focus_semaphore if semaphore is None else semaphore)
        self._timeout = settings.focus_timeout if timeout is None else timeout
        self._sem: asyncio.Semaphore | None = None
        self._tasks: set[asyncio.Task] = set()

    def _semaphore_obj(self):
        # 延迟到运行事件循环内创建，避免在同步构造时绑定错误的循环。
        if self._sem is None:
            self._sem = asyncio.Semaphore(self._semaphore)
        return self._sem

    async def pump(self, engine):
        """取走引擎待决策请求并发起调用，已在飞的任务继续保留、不重复发起。"""
        for req in engine.drain_pending_focus():
            task = asyncio.create_task(self._run_one(engine, req))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _run_one(self, engine, req):
        try:
            async with self._semaphore_obj():
                resp = await asyncio.wait_for(
                    focus_chat_with_failover(
                        req.messages, req.tools, timeout=self._timeout),
                    timeout=self._timeout,
                )
        except Exception as exc:  # 任何失败都回退规则，保证主循环不被网络异常打断
            logger.warning("焦点决策失败，回退规则 walker=%s：%s",
                           req.walker_id, exc)
            engine.fallback_focus_decision(req.walker_id, req.decision_seq)
            return
        if not resp.tool_calls:
            engine.fallback_focus_decision(req.walker_id, req.decision_seq)
            return
        engine.apply_focus_decision(
            req.walker_id, req.decision_seq, resp.tool_calls[0])

    async def shutdown(self):
        """停止前等待在飞任务收尾，避免事件循环关闭时遗留任务告警。"""
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    def in_flight(self) -> int:
        return len(self._tasks)
