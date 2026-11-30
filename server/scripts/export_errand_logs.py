"""导出旅客在边检后自由活动区的路径绕行决策意愿日志（留档 / 评审 / 演示）。

过完海关后，每位旅客带着四个随时间累积的需求（厕所/购物/餐饮/充电）和一个同速倒计时
的离场紧急度，决定“顺路去办点事，还是直接出关”。本脚本跑一段权威仿真，收集每位旅客
进入自由活动后的第一次决策 trace（看到了什么、每个候选点往返+停留耗时、做完会不会来
不及、概率掷骰、中文思考、最终决定），按原型各取 PER_GROUP 条，输出：
  - server/app/data/logs/errand_traces.jsonl     （每类 N 条，原始结构化）
  - 工程根「旅客绕行意愿决策留档_180条.md」       （可读中文留档）

真机运行不产生额外开销，trace 由需求状态机的纯函数决策生成，本脚本只在开发/留档时运行。
固定种子，可复现。
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app.venues.venue_store import load_venue
from app.sim.engine import SimEngine

PER_GROUP = 30
WARMUP_TICKS = 240   # 先预热，等旅客陆续过完海关、形成真实差事分布
MAX_TICKS = 6000
SEED = 20261014

ARCH_ORDER = [
    "transfer_rushed", "young_student", "business_frequent",
    "first_time_foreign", "elderly_group", "family_with_kids",
]
VIA_CN = {"exit": "普通出口（迎客区）", "vertical": "电梯/扶梯（去停车场/地铁/出租）"}
NEED_CN = {"toilet": "上厕所", "shop": "购物", "food": "餐饮/咖啡", "charge": "手机充电"}


def collect(per_group: int):
    venue = load_venue()
    l2 = venue["terminals"]["T2"]["floors"]["L2"]
    sim = venue["sim"]
    eng = SimEngine(l2, sim, population_scale=600, floor_share=1.0,
                    arrival_index=3, seed=SEED)
    bucket = {a: [] for a in ARCH_ORDER}
    seen = set()

    for _ in range(WARMUP_TICKS):
        eng.step()

    def hook(etype, **kw):
        if etype == "errand_decide" and kw.get("trace"):
            wid = kw["walker_id"]
            a = kw["archetype"]
            # 每位旅客只取进入自由活动后的第一次决策
            if a in bucket and wid not in seen and len(bucket[a]) < per_group:
                seen.add(wid)
                bucket[a].append(kw["trace"])

    eng.events.log = hook
    for _ in range(MAX_TICKS):
        eng.step()
        if all(len(v) >= per_group for v in bucket.values()):
            break
    for a in ARCH_ORDER:
        bucket[a] = bucket[a][:per_group]
    return bucket


def fmt_candidate(c):
    head = f"    · {c['category_zh']}（{c['poi_name']}）：需求 {c['need']} / 阈值 {c['threshold']}"
    timing = (f"走过去 {c['walk_to_sec']} 秒、停留 {c['dwell_sec']} 秒、"
              f"走回离场点 {c['walk_back_sec']} 秒，共 {c['total_sec']} 秒，"
              f"做完紧急度 {c['dep_after']}%")
    if not c["time_ok"]:
        verdict = f" → 来不及（超过安全线），放弃"
    elif c["accepted"]:
        verdict = f" → 来得及，接受概率 {c['accept_prob']:.0%}、掷骰 {c['roll']} → 决定去"
    else:
        verdict = f" → 虽来得及，但概率 {c['accept_prob']:.0%}、掷骰 {c['roll']} → 忍住没去"
    return head + "；" + timing + verdict


def group_summary(traces):
    n = len(traces)
    do = [t for t in traces if t["action"] == "errand"]
    leave = n - len(do)
    vertical = sum(1 for t in traces if t.get("exit_via") == "vertical")
    cats = {}
    for t in do:
        cats[t["chosen_category"]] = cats.get(t["chosen_category"], 0) + 1
    avg_dep = sum(t["departure"] for t in traces) / n
    return n, len(do), leave, vertical, cats, avg_dep


def main():
    bucket = collect(PER_GROUP)
    logs_dir = HERE.parent / "app" / "data" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = logs_dir / "errand_traces.jsonl"
    md_path = HERE.parent.parent / "旅客绕行意愿决策留档_180条.md"

    flat = [t for a in ARCH_ORDER for t in bucket[a]]
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for t in flat:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")

    lines = []
    lines.append("# 旅客边检后路径绕行意愿决策留档（6 类人群 × 30 条 = 180 条）\n")
    lines.append("> 场景：上海浦东机场 T2 国际到达层。旅客过完海关后进入行李厅/到达大厅，"
                 "四个需求（厕所/购物/餐饮/充电）随时间累积，离场紧急度像一个同速倒计时一直上涨。"
                 "他们决定顺路去办点事，还是直接出关；办事前会估算“走过去+停留+走回离场点”的"
                 "时间，来不及就放弃，紧急度到 100% 则立刻离开。\n")
    lines.append("> 离场方式：普通出口（迎客区）或电梯/扶梯（去往停车场/地铁/出租车，在门口聚集"
                 "后离开本层）。以下记录他们「接收到的信息 → 如何权衡各候选 → 思考 → 决定」。"
                 "决策在本地毫秒级完成，不调用大模型。\n")

    total_do = total_leave = total_vertical = 0
    total_cats = {}
    for a in ARCH_ORDER:
        traces = bucket[a]
        if not traces:
            lines.append(f"\n## {a}（未采集到，请增加 MAX_TICKS）\n")
            continue
        n, do, leave, vertical, cats, avg_dep = group_summary(traces)
        total_do += do; total_leave += leave; total_vertical += vertical
        for k, v in cats.items():
            total_cats[k] = total_cats.get(k, 0) + v
        name = traces[0]["persona_name"].get("zh", a)
        cat_txt = "、".join(f"{NEED_CN.get(k, k)} {v}" for k, v in
                            sorted(cats.items(), key=lambda x: -x[1])) or "无"
        lines.append(f"\n## {name}（{a}）  共 {n} 条\n")
        lines.append(f"进入自由活动时平均离场紧急度 {avg_dep:.0f}%；选择顺路办事 {do} 条、"
                     f"直接出关 {leave} 条；离场方式中走电梯/扶梯 {vertical} 条、"
                     f"其余走普通出口；办事类别：{cat_txt}。\n")
        for i, t in enumerate(traces, 1):
            if t["action"] == "errand":
                result = (f"去【{t['chosen_poi_name']}】{NEED_CN.get(t['chosen_category'], t['chosen_category'])}"
                          f"（停留约 {round(t['dwell_sec'])} 秒）")
            else:
                result = "直接出关，不绕行"
            lines.append(f"### {i}. 旅客 #{t['walker_id']}（第 {t['tick']} 仿真步）→ 决定：{result}")
            lines.append(f"- 接收信息：离场紧急度 {t['departure']}%；离场方式："
                         f"{VIA_CN.get(t.get('exit_via'), t.get('exit_via'))}；"
                         f"四类需求：厕所 {t['needs']['toilet']}、购物 {t['needs']['shop']}、"
                         f"餐饮 {t['needs']['food']}、充电 {t['needs']['charge']}（超过自身阈值才会考虑）。")
            if t["candidates"]:
                lines.append("- 权衡过的候选点：")
                for c in t["candidates"]:
                    lines.append(fmt_candidate(c))
            else:
                lines.append("- 权衡过的候选点：无需求超过阈值，没有可考虑的点。")
            lines.append(f"- 思考：{t['reason_zh']}")
            lines.append("")

    lines.append("\n## 总体统计（180 条首次决策）\n")
    lines.append(f"- 选择顺路办事 {total_do} 条，直接出关 {total_leave} 条。")
    lines.append(f"- 办事类别：" + "、".join(f"{NEED_CN.get(k, k)} {v}" for k, v in
                 sorted(total_cats.items(), key=lambda x: -x[1])))
    lines.append(f"- 走电梯/扶梯离开 {total_vertical} 条，其余走普通出口。")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"已写出 {len(flat)} 条：\n  {jsonl_path}\n  {md_path}")
    for a in ARCH_ORDER:
        n, do, leave, vertical, cats, avg_dep = group_summary(bucket[a])
        print(f"  {a:20s} n={n:2d} 办事={do:2d} 直接走={leave:2d} 电梯={vertical:2d} 平均紧急度={avg_dep:.0f}")


if __name__ == "__main__":
    main()
