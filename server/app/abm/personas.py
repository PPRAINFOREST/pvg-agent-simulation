"""人格卡：一张原型（archetype）是一组人群分布，spawn 时从分布抽样出具体旅客。

数据来源 server/app/data/personas.json：
- objective 为客观固定量表（资格、服务时间、人群占比、权重），不被大模型标定；
- archetypes 为每类人群的倾向分布，离线标定脚本产出、运行时不调大模型。
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

_PROFILE_PATH = Path(__file__).resolve().parent.parent / "data" / "personas.json"


def load_profile(path: str | Path | None = None) -> dict:
    with open(path or _PROFILE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


@dataclass
class Persona:
    """一个具体旅客的人格快照（决策核心只读这些字段）。"""
    archetype: str
    ego_eligible: bool       # 资格（硬约束，客观）：能否走自助查验
    app_use: bool            # 是否用 App / 看得到推荐（info_level）
    ego_preference: float    # 有资格时偏好自助的基础意愿 0-1
    compliance: float        # 对推荐的遵从度 0-1
    urgency: float           # 紧迫度 0-1
    patience_sec: float      # 排队等待超过该值后开始考虑换队
    jockey_prob: float       # 超过耐心后、每次复查真正换队的概率
    language: str = "zh"
    nationality: str = "cn"  # 国籍 cn / foreign（切片⑦：外籍自助资格与分流统计）

    @property
    def name_i18n(self) -> dict:
        return getattr(self, "_name", {"zh": self.archetype, "en": self.archetype})


class PersonaFactory:
    """从原型分布批量生成个体。线程不安全，仿真主循环内串行使用。"""

    def __init__(self, profile: dict | None = None, rng: random.Random | None = None):
        self.profile = profile or load_profile()
        self.rng = rng or random
        self.objective = self.profile["objective"]
        self.archetypes = self.profile["archetypes"]
        self.mix = self.objective["archetypeMix"]
        self.elig = self.objective["egoEligibility"]
        # 预计算原型抽样累积分布
        ids = list(self.mix.keys())
        cum = []
        acc = 0.0
        for k in ids:
            acc += self.mix[k]
            cum.append(acc)
        total = acc or 1.0
        self._ids = ids
        self._cum = [c / total for c in cum]

    def _pick_archetype(self) -> str:
        r = self.rng.random()
        for k, c in zip(self._ids, self._cum):
            if r <= c:
                return k
        return self._ids[-1]

    def sample(self, archetype: str | None = None) -> Persona:
        a = archetype or self._pick_archetype()
        cfg = self.archetypes[a]
        g = self.rng
        urgency = _clamp(g.gauss(cfg["urgency"], 0.10))
        base_pat = g.gauss(cfg["patienceSec"], cfg.get("patienceSdSec", 0))
        patience = max(30.0, base_pat * (1.0 - 0.35 * urgency))
        p = Persona(
            archetype=a,
            ego_eligible=g.random() < self.elig.get(a, 0.5),
            app_use=g.random() < cfg["appUse"],
            ego_preference=_clamp(g.gauss(cfg["egoPreference"], 0.08)),
            compliance=_clamp(g.gauss(cfg["compliance"], 0.10)),
            urgency=urgency,
            patience_sec=round(patience, 1),
            jockey_prob=_clamp(g.gauss(cfg["jockeyProb"], 0.08), 0.0, 0.9),
            language="en" if a == "first_time_foreign" else "zh",
        )
        p._name = cfg.get("name", {"zh": a, "en": a})  # type: ignore[attr-defined]
        return p
