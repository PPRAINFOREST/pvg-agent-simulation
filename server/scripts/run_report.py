"""自动评估报告入口：跑一次固定参数仿真，生成 Markdown 评估报告。

运行（容器内，./server 挂载到 /app）：
  docker compose exec -T -e PYTHONPATH=/app -w /app api python scripts/run_report.py

本地直接运行：
  python3 scripts/run_report.py --steps 600 --seed 42
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.report import collect_metrics, render_markdown
from app.sim.engine import SimEngine
from app.venues.venue_store import load_venue


def parse_args():
    p = argparse.ArgumentParser(description="生成仿真评估报告")
    p.add_argument("--floor", default="L2", help="场地楼层标识，默认 L2")
    p.add_argument("--steps", type=int, default=600, help="仿真步数，默认 600")
    p.add_argument("--seed", type=int, default=42, help="随机种子，默认 42")
    p.add_argument("--population-scale", type=int, default=200, help="人口规模，默认 200")
    p.add_argument("--floor-share", type=float, default=1.0, help="楼层占比，默认 1.0")
    p.add_argument("--arrival-index", type=int, default=3, help="到达档位，默认 3")
    p.add_argument("--output", default=None, help="报告输出路径，默认 data/reports 下")
    return p.parse_args()


def main():
    args = parse_args()
    venue = load_venue()
    floor = venue["terminals"]["T2"]["floors"][args.floor]
    sim = venue["sim"]

    engine = SimEngine(
        floor, sim,
        population_scale=args.population_scale,
        floor_share=args.floor_share,
        arrival_index=args.arrival_index,
        seed=args.seed,
    )
    for _ in range(args.steps):
        engine.step()

    metrics = collect_metrics(engine, seed=args.seed)
    markdown = render_markdown(metrics)

    if args.output:
        out_path = pathlib.Path(args.output)
    else:
        out_path = (pathlib.Path(__file__).resolve().parent.parent
                    / "app" / "data" / "reports"
                    / f"eval_{args.floor}_seed{args.seed}.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(markdown, encoding="utf-8")

    print("报告已生成：", out_path)
    print("完成服务人次：", metrics["counts"]["services_completed"],
          " 拥堵点：", metrics["bottleneck"]["sp"] if metrics["bottleneck"] else "无")


if __name__ == "__main__":
    main()
