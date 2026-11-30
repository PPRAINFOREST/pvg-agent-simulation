"""自动评估报告层：从仿真结果生成确定性 Markdown 评估报告与多方案对比。"""
from app.report.metrics import collect_metrics
from app.report.report_generator import render_comparison_markdown, render_markdown
from app.report.runner import RunConfig, run_comparison, run_single

__all__ = [
    "collect_metrics",
    "render_markdown",
    "render_comparison_markdown",
    "RunConfig",
    "run_single",
    "run_comparison",
]
