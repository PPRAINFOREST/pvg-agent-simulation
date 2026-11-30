"""DAG 依赖调度：无依赖并行、有依赖等待，基于 asyncio。

节点声明依赖关系，调度器保证前置节点完成后再启动，信号量把同时运行的
叶子数限制在并发上限内。含环检测，构造出有环图时直接拒绝。
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

logger = logging.getLogger("agent.scheduler")

RunFactory = Callable[[], Awaitable[Any]]


@dataclass
class TaskNode:
    id: str
    run: RunFactory
    deps: list[str]


class CyclicGraphError(RuntimeError):
    pass


class DAGScheduler:
    def __init__(self, max_concurrency: int = 8):
        self._nodes: dict[str, TaskNode] = {}
        self._semaphore = asyncio.Semaphore(max_concurrency)

    def add(self, node_id: str, run: RunFactory,
            deps: list[str] | None = None) -> None:
        if node_id in self._nodes:
            raise ValueError(f"节点已存在：{node_id}")
        self._nodes[node_id] = TaskNode(id=node_id, run=run, deps=list(deps or []))

    def _topo_order(self) -> list[str]:
        """Kahn 拓扑排序，同时检测环和缺失依赖。"""
        indegree = {nid: 0 for nid in self._nodes}
        graph: dict[str, list[str]] = {nid: [] for nid in self._nodes}
        for node in self._nodes.values():
            for dep in node.deps:
                if dep not in self._nodes:
                    raise ValueError(f"节点 {node.id} 依赖了不存在的节点 {dep}")
                indegree[node.id] += 1
                graph[dep].append(node.id)

        queue = [nid for nid, deg in indegree.items() if deg == 0]
        order: list[str] = []
        while queue:
            current = queue.pop(0)
            order.append(current)
            for nxt in graph[current]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)
        if len(order) != len(self._nodes):
            raise CyclicGraphError("依赖图存在环，无法调度")
        return order

    async def execute(self) -> dict[str, Any]:
        order = self._topo_order()
        futures: dict[str, asyncio.Task] = {}

        async def worker(node: TaskNode) -> Any:
            for dep in node.deps:
                # 依赖失败时此处抛出，节点随之失败并向后传播
                await futures[dep]
            async with self._semaphore:
                logger.info("节点启动：%s", node.id)
                return await node.run()

        for node_id in order:
            futures[node_id] = asyncio.create_task(worker(self._nodes[node_id]))

        results: dict[str, Any] = {}
        for node_id in order:
            results[node_id] = await futures[node_id]
        return results
