"""参数化仿真运行服务：脚本与 HTTP 入口共用。

每次运行都深拷贝场地楼层，再按配置覆盖通道数等参数，避免污染
load_venue 缓存的全局对象。返回的指标与报告全部来自独立引擎。
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

from app.report import collect_metrics, render_markdown
from app.sim.engine import SimEngine
from app.venues.venue_store import load_venue


@dataclass
class RunConfig:
    label: str = "默认方案"
    floor_id: str = "L2"
    steps: int = 600
    seed: int = 42
    population_scale: int = 200
    floor_share: float = 1.0
    arrival_index: int = 3
    lane_overrides: dict[str, int] = field(default_factory=dict)


def _build_floor(venue, cfg: RunConfig):
    floors = venue["terminals"]["T2"]["floors"]
    if cfg.floor_id not in floors:
        raise KeyError(f"未知楼层：{cfg.floor_id}")
    floor = copy.deepcopy(floors[cfg.floor_id])
    if cfg.lane_overrides:
        known = {sp["id"] for sp in floor["servicePoints"]}
        for sid, lanes in cfg.lane_overrides.items():
            if sid not in known:
                raise KeyError(f"未知服务点：{sid}")
            if lanes < 1:
                raise ValueError("通道数至少为 1")
        for sp in floor["servicePoints"]:
            if sp["id"] in cfg.lane_overrides:
                sp["lanes"] = int(cfg.lane_overrides[sp["id"]])
    return floor


def run_single(cfg: RunConfig, venue=None) -> dict:
    venue = venue or load_venue()
    floor = _build_floor(venue, cfg)
    engine = SimEngine(
        floor, venue["sim"],
        population_scale=cfg.population_scale,
        floor_share=cfg.floor_share,
        arrival_index=cfg.arrival_index,
        seed=cfg.seed,
    )
    for _ in range(cfg.steps):
        engine.step()
    metrics = collect_metrics(engine, seed=cfg.seed)
    return {
        "label": cfg.label,
        "config": cfg,
        "metrics": metrics,
        "markdown": render_markdown(metrics),
    }


def run_comparison(cfgs: list[RunConfig], venue=None) -> list[dict]:
    venue = venue or load_venue()
    return [run_single(cfg, venue=venue) for cfg in cfgs]
