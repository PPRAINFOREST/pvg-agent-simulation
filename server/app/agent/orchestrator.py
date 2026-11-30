"""主智能体编排器：政策助手本身，持有对话上下文、助手工具与派生元工具。

主智能体直接回答政策问题，同时通过 spawn 动态派生模拟旅客叶子，
通过 define_template 在运行时生成人群类型模板。多叶子结果做结构化聚合，
完整轨迹保留在叶子结果中可下钻。
"""
from __future__ import annotations

import logging
import random
from collections import Counter
from typing import Any

from app.abm.personas import PersonaFactory
from app.agent.leaf import run_leaf
from app.agent.registry import CapabilityRegistry, ToolContext
from app.agent.react import run_react
from app.agent.scheduler import DAGScheduler
from app.agent.template_store import PASSENGER_CAPABILITIES, TemplateStore
from app.agent.types import (
    AgentResult,
    EnvironmentContext,
    Message,
    SpawnSpec,
)
from app.agent.tools.assistant_tools import register_assistant_tools
from app.agent.tools.passenger_tools import register_passenger_tools
from app.venues.venue_store import load_venue

logger = logging.getLogger("agent.orchestrator")

MASTER_TEMPERATURE = 0.3
MASTER_MAX_STEPS = 12


def aggregate_results(results: list[AgentResult]) -> dict[str, Any]:
    """多叶子聚合统计：选道比例、耗时、差事频率、状态分布。"""
    channel_counter = Counter(r.final_state.get("selected_channel") for r in results)
    status_counter = Counter(r.status for r in results)
    errand_counter: Counter = Counter()
    elapsed = []
    for r in results:
        errand_counter.update(r.final_state.get("errand_done", []))
        elapsed.append(r.metrics.get("elapsed_sec", 0.0))
    elapsed_sorted = sorted(elapsed)
    mean_elapsed = sum(elapsed) / len(elapsed) if elapsed else 0.0
    if elapsed_sorted:
        p90_index = min(
            len(elapsed_sorted) - 1,
            int(round(0.9 * (len(elapsed_sorted) - 1))),
        )
        p90 = elapsed_sorted[p90_index]
    else:
        p90 = 0.0
    return {
        "leaf_count": len(results),
        "channel_distribution": dict(channel_counter),
        "status_distribution": dict(status_counter),
        "errand_frequency": dict(errand_counter),
        "elapsed_sec": {
            "mean": round(mean_elapsed, 1),
            "p90": round(p90, 1),
            "max": round(max(elapsed, default=0.0), 1),
        },
    }


class Orchestrator:
    def __init__(self):
        # 模板库与人格工厂
        self.template_store = TemplateStore()
        self.factory = PersonaFactory(rng=random.Random(20260921))

        # 叶子 registry：旅客动作池，与助手工具物理隔离，先建以便 spawn schema 引用
        self.passenger_registry = CapabilityRegistry()
        register_passenger_tools(self.passenger_registry)

        # 主智能体 registry：助手工具 + 派生元工具
        self.master_registry = CapabilityRegistry()
        register_assistant_tools(self.master_registry)
        self._register_meta_tools()

        # 场地与环境上下文
        self.venue = load_venue()
        self.environment = self._build_environment()

        # 多轮对话历史
        self.history: list[Message] = []
        self._seed = 1000

    # ------------------------------------------------------------------
    # 环境构造
    # ------------------------------------------------------------------
    def _build_environment(self, queue_snapshot: dict | None = None,
                           terminal: str = "T2", floor_id: str = "L2") -> EnvironmentContext:
        floor = self.venue["terminals"][terminal]["floors"][floor_id]
        snapshot = queue_snapshot or {}
        service_points = []
        for sp in floor.get("servicePoints", []):
            service_sec = 3600.0 / max(1, sp.get("serviceRatePerHour", 120))
            service_points.append({
                "id": sp["id"],
                "mode": sp.get("mode"),
                "lanes": sp.get("lanes", 1),
                "service_sec": round(service_sec, 1),
                "queue_len": snapshot.get(sp["id"], 0),
            })
        return EnvironmentContext(
            service_points=service_points,
            pois=list(floor.get("pois", [])),
            anchor={"x": 0.0, "y": 0.0},
            meta={"terminal": terminal, "floor": floor_id},
        )

    def update_queue_snapshot(self, snapshot: dict) -> None:
        """注入实时排队快照，让仿真环境贴近当前真实状态。"""
        self.environment = self._build_environment(queue_snapshot=snapshot)

    # ------------------------------------------------------------------
    # 元工具注册
    # ------------------------------------------------------------------
    def _register_meta_tools(self) -> None:
        self.master_registry.register(
            "spawn",
            "动态派生一个或多个模拟旅客叶子，在独立上下文中自主决策，返回结构化结果和聚合统计。",
            {
                "type": "object",
                "properties": {
                    "role_name": {"type": "string", "description": "角色名"},
                    "task": {"type": "string", "description": "该旅客本轮任务"},
                    "template_ref": {
                        "type": "string",
                        "description": (
                            "引用的人群类型模板 id，必须从系统提示列出的模板 id "
                            "中选择，不要自行编造"
                        ),
                    },
                    "capabilities": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "string",
                            "enum": self.passenger_registry.names(),
                        },
                        "description": (
                            "授予的旅客能力清单，只能从给定枚举中选择，"
                            "决定该旅客的能力边界"
                        ),
                    },
                    "persona_overrides": {
                        "type": "object",
                        "description": "个人人设覆盖",
                    },
                    "count": {
                        "type": "integer",
                        "description": "派生同类叶子数量，默认 1",
                    },
                },
                "required": ["role_name", "task", "capabilities"],
            },
            self._spawn_handler,
        )
        self.master_registry.register(
            "define_template",
            "运行时动态生成一个人群类型模板，默认用完即弃，稳定后可沉淀。",
            {
                "type": "object",
                "properties": {
                    "template_id": {"type": "string", "description": "模板 id"},
                    "display_name": {"type": "string", "description": "模板显示名"},
                    "persona": {"type": "object", "description": "该类型人设"},
                    "capabilities": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "默认能力清单",
                    },
                },
                "required": ["template_id", "display_name", "persona"],
            },
            self._define_template_handler,
        )

    async def _spawn_handler(self, args: dict, ctx: ToolContext) -> dict:
        return await self.handle_spawn(args)

    async def _define_template_handler(self, args: dict, ctx: ToolContext) -> dict:
        return self.handle_define_template(args)

    # ------------------------------------------------------------------
    # 派生与模板
    # ------------------------------------------------------------------
    def _resolve_archetype(self, args: dict) -> str:
        template_ref = args.get("template_ref")
        if template_ref:
            template = self.template_store.get(template_ref)
            if template is not None:
                self.template_store.mark_used(template_ref)
                return template.persona.get("archetype", template_ref)
        return args.get("persona_overrides", {}).get("archetype", "young_student")

    def _normalize_capabilities(self, args: dict) -> list[str]:
        raw = args.get("capabilities") or []
        valid = [name for name in raw if self.passenger_registry.has(name)]
        if valid:
            return valid
        # 模型传入的能力名全部无效时，回退到模板默认能力，避免叶子空转
        template_ref = args.get("template_ref")
        template = self.template_store.get(template_ref) if template_ref else None
        if template is not None:
            return list(template.default_capabilities)
        return list(PASSENGER_CAPABILITIES)

    async def handle_spawn(self, args: dict) -> dict:
        count = max(1, int(args.get("count", 1)))
        archetype = self._resolve_archetype(args)
        capabilities = self._normalize_capabilities(args)

        scheduler = DAGScheduler(max_concurrency=8)
        for index in range(count):
            spec = SpawnSpec(
                role_name=f"{args['role_name']}_{index + 1}",
                task=args["task"],
                capabilities=capabilities,
                template_ref=args.get("template_ref"),
                persona_overrides=args.get("persona_overrides", {}),
                initial_state=args.get("initial_state", {}),
            )
            seed = self._seed
            self._seed += 1

            def make_run(leaf_spec, leaf_seed):
                async def run():
                    return await run_leaf(
                        leaf_spec, archetype, self.environment,
                        self.passenger_registry, self.factory, seed=leaf_seed,
                    )
                return run

            scheduler.add(spec.role_name, make_run(spec, seed))

        raw = await scheduler.execute()
        results = list(raw.values())
        return {
            "leaves": [r.to_dict() for r in results],
            "aggregate": aggregate_results(results),
        }

    def handle_define_template(self, args: dict) -> dict:
        spec = self.template_store.define(
            template_id=args["template_id"],
            display_name=args["display_name"],
            persona=args["persona"],
            capabilities=args.get("capabilities"),
        )
        return spec.to_dict()

    def promote_template(self, template_id: str) -> dict:
        return self.template_store.promote(template_id).to_dict()

    # ------------------------------------------------------------------
    # 主智能体对话
    # ------------------------------------------------------------------
    def _master_system_prompt(self) -> str:
        template_ids = "、".join(
            t.template_id for t in self.template_store.list_all()
        )
        tool_names = "、".join(self.passenger_registry.names())
        return "\n".join([
            "你是浦东机场入境旅客政策助手，负责回答入境流程、签证、退税、流量卡、"
            "支付、设施位置等问题，并可动态派生模拟旅客进行仿真演示。",
            "回答政策问题时优先调用 knowledge_search 获取带出处的资料，不编造政策细节。",
            "需要核对条件、翻译、查设施或列清单时调用对应工具。",
            "需要演示某类旅客行为时调用 spawn，需要新人群类型时调用 define_template。",
            "模拟旅客只能使用旅客动作，你自己使用助手工具，两者不混用。",
            f"当前可用模板 id：{template_ids}，spawn 的 template_ref 必须从中选择。",
            f"旅客可用工具名：{tool_names}，spawn 的 capabilities 只能从这些工具名里选。",
            "回答简洁准确，引用资料时说明出处，政策以现场公告为准。",
        ])

    async def chat(self, question: str) -> dict[str, Any]:
        if not self.history:
            self.history.append(
                Message(role="system", content=self._master_system_prompt())
            )
        self.history.append(Message(role="user", content=question))

        context = ToolContext(orchestrator=self)
        outcome = await run_react(
            self.history, self.master_registry,
            self.master_registry.names(), context,
            max_steps=MASTER_MAX_STEPS, temperature=MASTER_TEMPERATURE,
        )
        # 保留完整消息历史，支持多轮
        self.history = outcome.messages
        return {
            "answer": outcome.final_content or "",
            "status": outcome.status,
            "steps": outcome.steps,
        }


orchestrator = Orchestrator()
