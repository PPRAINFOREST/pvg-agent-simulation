"""把确定性指标渲染为 Markdown 评估报告。

结论部分由程序基于指标的阈值规则组织语言，所有出现的数字均来自
collect_metrics 的输出，不引入任何外部数据，也不做趋势臆测。
"""
from __future__ import annotations

from datetime import datetime


def _pct(x):
    return f"{round(x * 100, 1)}%"


def _conclusions(m):
    out = []
    bn = m["bottleneck"]
    ov = m["wait"]["overall"]
    jk = m["jockey"]
    rec = m["recommendation"]
    modes = m["channels"]["mode_split"]

    if bn and bn["level"] == "red":
        out.append(f"当前最拥堵的服务点为 {bn['sp']}，估算等待 {bn['estimated_wait_sec']} 秒，"
                   f"已达红色拥堵等级，需重点关注。")
    elif bn and bn["level"] == "amber":
        out.append(f"当前最拥堵的服务点为 {bn['sp']}，估算等待 {bn['estimated_wait_sec']} 秒，"
                   f"处于黄色预警，建议持续观察。")
    else:
        out.append("各服务点当前估算等待均在绿色区间，未出现明显拥堵。")

    if ov["samples"]:
        if ov["p90"] >= 900:
            out.append(f"已完成服务的旅客中九成等待不超过 {ov['p90']} 秒，尾部等待偏长。")
        elif ov["p90"] >= 300:
            out.append(f"已完成服务的旅客平均等待 {ov['mean']} 秒，九成等待不超过 "
                       f"{ov['p90']} 秒，等待处于中等水平。")
        else:
            out.append(f"已完成服务的旅客平均等待 {ov['mean']} 秒，九成等待不超过 "
                       f"{ov['p90']} 秒，整体等待较短。")

    if jk["total"]:
        if jk["rate_per_enqueue"] >= 0.1:
            out.append(f"累计换队 {jk['total']} 次，占入队人次的 {_pct(jk['rate_per_enqueue'])}，"
                       f"换队较频繁，反映各通道进度不均衡。")
        else:
            out.append(f"累计换队 {jk['total']} 次，占入队人次的 {_pct(jk['rate_per_enqueue'])}，"
                       f"换队比例较低，通道进度基本均衡。")

    if rec["received"]:
        if rec["compliance_rate"] >= 0.8:
            out.append(f"分流推荐的采纳率为 {_pct(rec['compliance_rate'])}，引导效果较好。")
        elif rec["compliance_rate"] >= 0.5:
            out.append(f"分流推荐的采纳率为 {_pct(rec['compliance_rate'])}，"
                       f"约半数旅客按推荐选择，引导仍有提升空间。")
        else:
            out.append(f"分流推荐的采纳率为 {_pct(rec['compliance_rate'])}，引导效果偏弱。")

    ego = modes.get("ego")
    manual = modes.get("manual")
    if ego and manual:
        out.append(f"自助通道分流了 {_pct(ego['share'])} 的选择，"
                   f"人工通道占 {_pct(manual['share'])}。")
    return out


def render_markdown(m, generated_at=None, insight=None):
    meta = m["meta"]
    counts = m["counts"]
    now = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    floor_label = meta["floor_name"] or meta["floor_id"] or "未标注"
    lines = [
        "# 浦东机场旅客分流仿真评估报告",
        "",
        f"- 生成时间：{now}",
        f"- 评估楼层：{floor_label}（{meta['floor_id'] or '未标注'}）",
        f"- 随机种子：{meta['seed'] if meta['seed'] is not None else '未固定'}",
        "",
        "## 一、实验设置",
        "",
        "| 项目 | 数值 |",
        "| --- | --- |",
        f"| 模拟时长 | {meta['elapsed_sec']} 秒（{meta['tick']} 个仿真步，每步 {meta['sim_rate']} 秒） |",
        f"| 在场配额 | {meta['quota']} 人 |",
        f"| 人口规模 / 楼层占比 | {meta['population_scale']} / {meta['floor_share']} |",
        f"| 到达档位 | {meta['arrival_index']} |",
        f"| 累计生成旅客 | {counts['spawned']} 人 |",
        f"| 累计完成服务 | {counts['services_completed']} 人次 |",
        f"| 累计离场 | {counts['exited']} 人 |",
        "",
        "## 二、总体结论",
        "",
    ]
    lines += [f"{i}. {c}" for i, c in enumerate(_conclusions(m), 1)]

    if insight:
        lines += [
            "",
            "## 大模型解读（模型生成，内容不可复现，仅代表模型观点）",
            "",
            insight,
        ]

    lines += [
        "",
        "## 三、等待时间",
        "",
        "等待时间取自 service_complete 事件记录的实际等待，单位为秒。",
        "",
        "| 服务点 | 样本数 | 平均 | 中位数 | 九成不超过 | 最大 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for sid, st in m["wait"]["by_sp"].items():
        lines.append(f"| {sid} | {st['samples']} | {st['mean']} | {st['median']} "
                     f"| {st['p90']} | {st['max']} |")
    ov = m["wait"]["overall"]
    lines.append(f"| 全部合计 | {ov['samples']} | {ov['mean']} | {ov['median']} "
                 f"| {ov['p90']} | {ov['max']} |")

    lines += [
        "",
        "## 四、当前排队与拥堵点",
        "",
        "估算等待 = 当前排队人数 / 单通道服务能力，绿色、黄色、红色阈值分别为 "
        "300 秒与 900 秒。",
        "",
        "| 服务点 | 模式 | 当前排队 | 通道数 | 估算等待（秒） | 等级 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for q in m["current_queues"]:
        lines.append(f"| {q['sp']} | {q['mode']} | {q['length']} | {q['lanes']} "
                     f"| {q['estimated_wait_sec']} | {q['level']} |")

    lines += [
        "",
        "## 五、分流比例",
        "",
        "分流比例取自 choose_channel 事件记录的旅客实际选择。",
        "",
        "| 服务点 | 模式 | 选择人次 | 占比 |",
        "| --- | --- | --- | --- |",
    ]
    for c in m["channels"]["by_sp"]:
        lines.append(f"| {c['sp']} | {c['mode']} | {c['count']} | {_pct(c['share'])} |")

    jk = m["jockey"]
    lines += [
        "",
        "## 六、换队情况",
        "",
        f"累计换队 {jk['total']} 次，换队率（换队次数 / 入队人次）为 "
        f"{_pct(jk['rate_per_enqueue'])}。",
        "",
        "| 服务点 | 换队次数 |",
        "| --- | --- |",
    ]
    for sid, n in sorted(jk["by_sp"].items(), key=lambda kv: -kv[1]):
        lines.append(f"| {sid} | {n} |")

    rec = m["recommendation"]
    lines += [
        "",
        "## 七、分流推荐采纳",
        "",
        f"收到推荐的选择共 {rec['received']} 次，其中按推荐选择 {rec['followed']} 次，"
        f"采纳率为 {_pct(rec['compliance_rate'])}。",
        "",
        "## 数据口径说明",
        "",
        "1. 本报告全部数字由仿真事件日志与引擎实时状态聚合得到，未引入外部数据。",
        "2. 等待时间为旅客从入队到完成服务的真实计时，当前估算等待为基于服务能力的瞬时推算。",
        "3. 结论由程序依据固定阈值规则生成，仅用于组织语言，不代表对未来走势的预测。",
    ]
    if insight:
        lines.append("4. 大模型解读仅基于上述指标生成，不包含任何新的数字，"
                     "其文字每次生成可能不同，不作为确定性结论。")
    lines += [""]
    return "\n".join(lines)


def render_comparison_markdown(results, generated_at=None):
    """把多个方案的运行结果渲染为横向对比 Markdown。"""
    now = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# 浦东机场分流仿真多方案对比报告",
        "",
        f"- 生成时间：{now}",
        f"- 对比方案数：{len(results)}",
        "",
        "## 一、方案设置",
        "",
        "| 方案 | 楼层 | 步数 | 种子 | 到达档位 | 通道覆盖 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        cfg = r["config"]
        cover = "默认" if not cfg.lane_overrides else ", ".join(
            f"{k}={v}" for k, v in sorted(cfg.lane_overrides.items()))
        lines.append(f"| {r['label']} | {cfg.floor_id} | {cfg.steps} | "
                     f"{cfg.seed} | {cfg.arrival_index} | {cover} |")

    lines += [
        "",
        "## 二、核心指标对比",
        "",
        "等待时间单位为秒，换队率、采纳率与自助占比为百分比。",
        "",
        "| 方案 | 完成服务 | 平均等待 | 中位等待 | 九成不超过 | 最大等待 "
        "| 换队率 | 推荐采纳率 | 自助占比 | 拥堵点（估算等待秒） |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        m = r["metrics"]
        ov = m["wait"]["overall"]
        ego = m["channels"]["mode_split"].get("ego", {}).get("share", 0.0)
        bn = m["bottleneck"]
        bn_txt = f"{bn['sp']}（{bn['estimated_wait_sec']}）" if bn else "无"
        lines.append(
            f"| {r['label']} | {m['counts']['services_completed']} | "
            f"{ov['mean']} | {ov['median']} | {ov['p90']} | {ov['max']} | "
            f"{_pct(m['jockey']['rate_per_enqueue'])} | "
            f"{_pct(m['recommendation']['compliance_rate'])} | {_pct(ego)} | "
            f"{bn_txt} |")

    lines += [
        "",
        "## 三、数据口径说明",
        "",
        "1. 各方案在独立引擎上运行，全部数字来自事件日志与实时状态，未引入外部数据。",
        "2. 方案之间仅在设置表列出的参数上不同，其余条件保持一致。",
        "",
    ]
    return "\n".join(lines)
