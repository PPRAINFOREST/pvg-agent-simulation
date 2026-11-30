"""人群类型模板库：预置六类、运行时动态生成、用完即弃与沉淀。

模板是纯数据结构，不运行智能体。动态生成的模板默认 ephemeral，本次任务用完即弃，
只有被主智能体标记为稳定的模板才 promote 沉淀。模板总数受上限约束，防止膨胀。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.agent.types import TemplateSpec

logger = logging.getLogger("agent.template")

# 旅客动作池默认能力清单
PASSENGER_CAPABILITIES = [
    "perceive", "estimate_wait", "check_feasible", "find_poi", "plan_trip",
    "move", "select_channel", "run_errand", "wait",
]

# 预置六类人群的身份标识
_SEED_TEMPLATES = [
    ("transfer_rushed", "中转赶时间旅客", {"archetype": "transfer_rushed",
                                           "language": "zh", "nationality": "cn"}),
    ("young_student", "年轻学生旅客", {"archetype": "young_student",
                                      "language": "zh", "nationality": "cn"}),
    ("business_frequent", "商务常旅客", {"archetype": "business_frequent",
                                        "language": "zh", "nationality": "cn"}),
    ("first_time_foreign", "外籍首访旅客", {"archetype": "first_time_foreign",
                                           "language": "en", "nationality": "foreign"}),
    ("elderly_group", "老年团体旅客", {"archetype": "elderly_group",
                                      "language": "zh", "nationality": "cn"}),
    ("family_with_kids", "带娃家庭旅客", {"archetype": "family_with_kids",
                                         "language": "zh", "nationality": "cn"}),
]


class TemplateLimitExceeded(RuntimeError):
    pass


@dataclass
class TemplateStore:
    max_templates: int = 32
    _templates: dict[str, TemplateSpec] = None  # type: ignore[assignment]

    def __post_init__(self):
        self._templates = {}
        for template_id, display_name, persona in _SEED_TEMPLATES:
            self._templates[template_id] = TemplateSpec(
                template_id=template_id,
                display_name=display_name,
                persona=dict(persona),
                default_capabilities=list(PASSENGER_CAPABILITIES),
                ephemeral=False,
            )

    def get(self, template_id: str) -> TemplateSpec | None:
        return self._templates.get(template_id)

    def list_all(self) -> list[TemplateSpec]:
        return list(self._templates.values())

    def define(self, template_id: str, display_name: str, persona: dict,
               capabilities: list[str] | None = None) -> TemplateSpec:
        """运行时动态生成模板，默认 ephemeral 用完即弃。

        达到上限时先清理临时模板，仍无空间则拒绝，避免无节制膨胀。
        """
        if template_id in self._templates:
            raise ValueError(f"模板已存在：{template_id}")
        if len(self._templates) >= self.max_templates:
            self._drop_ephemeral()
        if len(self._templates) >= self.max_templates:
            raise TemplateLimitExceeded(
                f"模板库已达上限 {self.max_templates}，且无临时模板可清理"
            )
        spec = TemplateSpec(
            template_id=template_id,
            display_name=display_name,
            persona=dict(persona),
            default_capabilities=list(capabilities or PASSENGER_CAPABILITIES),
            ephemeral=True,
        )
        self._templates[template_id] = spec
        logger.info("动态生成模板：%s", template_id)
        return spec

    def promote(self, template_id: str) -> TemplateSpec:
        """把表现稳定的临时模板沉淀为持久模板。"""
        spec = self._templates.get(template_id)
        if spec is None:
            raise ValueError(f"模板不存在：{template_id}")
        spec.ephemeral = False
        logger.info("模板沉淀：%s", template_id)
        return spec

    def mark_used(self, template_id: str) -> None:
        spec = self._templates.get(template_id)
        if spec is not None:
            spec.usage_count += 1

    def _drop_ephemeral(self) -> int:
        doomed = [tid for tid, spec in self._templates.items() if spec.ephemeral]
        for tid in doomed:
            del self._templates[tid]
        return len(doomed)

    def cleanup_ephemeral(self) -> int:
        """任务结束后清理用完即弃模板。"""
        return self._drop_ephemeral()
