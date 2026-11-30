"""自动评估报告层：从仿真结果生成确定性 Markdown 评估报告。"""
from app.report.metrics import collect_metrics
from app.report.report_generator import render_markdown

__all__ = ["collect_metrics", "render_markdown"]
