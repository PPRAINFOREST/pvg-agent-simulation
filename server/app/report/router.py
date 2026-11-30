"""自动评估报告 HTTP 入口：单报告与多方案对比。

请求体用 Pydantic 校验并限制参数范围，运行在独立引擎上，不干扰
实时 EnvService。未知楼层或非法通道数返回 400。
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.report import (
    RunConfig,
    render_comparison_markdown,
    render_markdown,
    run_comparison,
    run_single,
)
from app.report.llm_insight import generate_insight

router = APIRouter(prefix="/report", tags=["report"])


class ScenarioRequest(BaseModel):
    label: str = "默认方案"
    floor_id: str = "L2"
    steps: int = Field(default=600, ge=1, le=5000)
    seed: int = 42
    population_scale: int = Field(default=200, ge=1, le=5000)
    floor_share: float = Field(default=1.0, gt=0, le=1.0)
    arrival_index: int = Field(default=3, ge=0, le=10)
    lane_overrides: dict[str, int] = Field(default_factory=dict)
    use_llm: bool = False


class CompareRequest(BaseModel):
    scenarios: list[ScenarioRequest] = Field(min_length=1, max_length=12)


def _to_config(req: ScenarioRequest) -> RunConfig:
    return RunConfig(
        label=req.label,
        floor_id=req.floor_id,
        steps=req.steps,
        seed=req.seed,
        population_scale=req.population_scale,
        floor_share=req.floor_share,
        arrival_index=req.arrival_index,
        lane_overrides=req.lane_overrides,
    )


@router.post("/run")
async def run_report(req: ScenarioRequest):
    try:
        result = run_single(_to_config(req))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    insight = await generate_insight(result["metrics"]) if req.use_llm else None
    return {
        "label": result["label"],
        "markdown": render_markdown(result["metrics"], insight=insight),
        "metrics": result["metrics"],
        "llm_used": bool(insight),
        "insight": insight,
    }


@router.post("/compare")
def compare_report(req: CompareRequest):
    cfgs = [_to_config(s) for s in req.scenarios]
    try:
        results = run_comparison(cfgs)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "markdown": render_comparison_markdown(results),
        "results": [
            {"label": r["label"], "metrics": r["metrics"]} for r in results
        ],
    }
