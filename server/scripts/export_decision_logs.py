"""导出旅客在边检分流点的可解释决策意愿日志（留档 / 评审 / 演示）。

跑一段权威仿真，收集每位旅客在分流点的决策轨迹 trace（看到了什么信息、各通道
效用如何分解、中文思考、最终选哪条道），按原型各取 PER_GROUP 条，输出：
  - server/app/data/logs/decision_traces.jsonl  （每类 N 条，原始结构化）
  - 工程根「旅客意愿决策留档_180条.md」          （可读中文留档）

真机运行时不产生额外开销：trace 由决策核心的 explained 版本生成，本脚本只在
开发/留档时运行。固定种子，可复现。
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app.venues.venue_store import load_venue
from app.sim.engine import SimEngine

PER_GROUP = 30
WARMUP_TICKS = 180   # 先预热，等人工/自助队列形成真实差异再采集，避免开局空队的伪推荐
MAX_TICKS = 4000
SEED = 20260929

ARCH_ORDER = [
    "business_frequent", "transfer_rushed", "young_student",
    "family_with_kids", "first_time_foreign", "elderly_group",
]
MODE_CN = {"imm_manual": "人工通道", "imm_ego": "自助通关"}


def collect(per_group: int):
    venue = load_venue()
    l2 = venue["terminals"]["T2"]["floors"]["L2"]
    sim = venue["sim"]
    eng = SimEngine(l2, sim, population_scale=600, floor_share=1.0,
                    arrival_index=3, seed=SEED)
    bucket: dict[str, list[dict]] = {a: [] for a in ARCH_ORDER}

    # 预热：让人工/自助队列长度、等待差先建立起来
    for _ in range(WARMUP_TICKS):
        eng.step()

    def hook(etype, **kw):
        if etype == "choose_channel" and kw.get("trace"):
            a = kw["archetype"]
            if a in bucket and len(bucket[a]) < per_group:
                bucket[a].append(kw["trace"])

    eng.events.log = hook
    for _ in range(MAX_TICKS):
        eng.step()
        if all(len(v) >= per_group for v in bucket.values()):
            break
    for a in ARCH_ORDER:
        bucket[a] = bucket[a][:per_group]
    return bucket


def fmt_channel_row(r):
    if not r["feasible"]:
        return (f"    · {MODE_CN.get(r['id'], r['id'])}：不可选（{r['infeasible_reason']}），"
                f"当前约 {r['queue_len']} 人 / 预估 {round(r['wait_sec'])} 秒")
    return (f"    · {MODE_CN.get(r['id'], r['id'])}：可选，当前约 {r['queue_len']} 人 / "
            f"预估 {round(r['wait_sec'])} 秒；"
            f"等待项 {r['wait_term']:+.2f}、自助意愿项 {r['preference_term']:+.2f}、"
            f"推荐项 {r['recommend_term']:+.2f}，合计 {r['total']:+.2f}，选择概率 {r['prob']:.0%}")


def group_summary(traces):
    n = len(traces)
    ego = sum(1 for t in traces if t["chosen"] == "imm_ego")
    recv = sum(1 for t in traces if t["recommendation_received"])
    # 收到推荐但没照做
    reject = sum(1 for t in traces
                 if t["recommendation_received"] and t["recommendation"] != t["chosen"])
    inelig = sum(1 for t in traces if not t["persona"]["ego_eligible"])
    return n, ego, recv, reject, inelig


def main():
    bucket = collect(PER_GROUP)
    logs_dir = HERE.parent / "app" / "data" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = logs_dir / "decision_traces.jsonl"
    md_path = HERE.parent.parent / "旅客意愿决策留档_180条.md"

    flat = [t for a in ARCH_ORDER for t in bucket[a]]
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for t in flat:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")

    lines = []
    lines.append("# 旅客分流意愿决策留档（6 类人群 × 30 条 = 180 条）\n")
    lines.append("> 场景：上海浦东机场 T2 国际到达层边检分流点。每位旅客到达分流点时，"
                 "根据自己能不能走自助、用不用小程序、看得到的两边排队情况、个人偏好与对推荐的"
                 "遵从度，自主选择人工或自助通道。以下记录他们「接收到的信息 → 如何权衡 → 决定」。\n")
    lines.append("> 说明：等待为 Little 法则按当时队列长度/通道数/服务时长的实时预估；"
                 "效用越大约可能被选（含随机 softmax 抽样，所以同一类人也会有不同选择）；"
                 "真机上这些决策在本地毫秒级完成、不调用大模型。\n")

    total_ego = total_recv = total_reject = total_inelig = 0
    for a in ARCH_ORDER:
        traces = bucket[a]
        if not traces:
            lines.append(f"\n## {a}（未采集到，请增加 MAX_TICKS）\n")
            continue
        n, ego, recv, reject, inelig = group_summary(traces)
        total_ego += ego; total_recv += recv; total_reject += reject; total_inelig += inelig
        name = traces[0]["persona_name"].get("zh", a)
        lines.append(f"\n## {name}（{a}）  共 {n} 条\n")
        lines.append(f"选自助 {ego} 条 / 选人工 {n - ego} 条；"
                     f"收到小程序推荐 {recv} 条，其中收到推荐但没照做 {reject} 条；"
                     f"本身不具备自助资格 {inelig} 条。\n")
        for i, t in enumerate(traces, 1):
            p = t["persona"]
            chosen_cn = MODE_CN.get(t["chosen"], t["chosen"])
            lines.append(f"### {i}. 旅客 #{t['walker_id']}（第 {t['tick']} 仿真步）→ 选择：{chosen_cn}")
            # 接收到的信息
            rec_txt = "未收到（没用小程序）" if not t["recommendation_received"] else (
                "收到，推荐走" + MODE_CN.get(t["recommendation"], t["recommendation"]))
            lines.append(f"- 接收信息：用小程序 = {'是' if p['app_use'] else '否'}；"
                         f"自助通关资格 = {'有' if p['ego_eligible'] else '无'}；"
                         f"系统推荐 = {rec_txt}。")
            lines.append("- 看到的通道：")
            order = sorted(t["channels"], key=lambda r: (r["mode"] != "manual", r["id"]))
            for r in order:
                lines.append(fmt_channel_row(r))
            lines.append(f"- 个人倾向：自助意愿 {p['ego_preference']:.2f}、"
                         f"对推荐的遵从度 {p['compliance']:.2f}、紧迫度 {p['urgency']:.2f}、"
                         f"耐心 {round(p['patience_sec'])} 秒、换队倾向 {p['jockey_prob']:.2f}。")
            lines.append(f"- 思考：{t['reason_zh']}")
            lines.append("")

    lines.append("\n## 总体统计（180 条）\n")
    lines.append(f"- 最终选自助通关 {total_ego} 条，选人工通道 {180 - total_ego} 条。")
    lines.append(f"- 收到小程序推荐 {total_recv} 条，其中收到但未照做 {total_reject} 条"
                 f"（遵从度低或个人偏好压过推荐）。")
    lines.append(f"- 因不具备自助资格、只能走人工 {total_inelig} 条。")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"已写出 {len(flat)} 条：\n  {jsonl_path}\n  {md_path}")
    for a in ARCH_ORDER:
        n, ego, recv, reject, inelig = group_summary(bucket[a])
        print(f"  {a:20s} n={n:2d} 自助={ego:2d} 人工={n-ego:2d} 收到推荐={recv:2d} 拒听={reject:2d} 无资格={inelig:2d}")


if __name__ == "__main__":
    main()
