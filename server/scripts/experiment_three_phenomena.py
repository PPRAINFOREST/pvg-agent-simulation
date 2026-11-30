"""切片⑥：三现象实验 —— 拥挤 / 排队 / 人流波动。

检验航班 cohort 引擎在"平峰 → 高峰 → 回落"脉冲下是否真的涌现出：
  1. 拥挤：高峰段外籍人工边检过载（峰值队尾等待 15~30 分钟），自助边检随到随走；
  2. 排队：人工边检峰值队长显著高于自助，队列沿几何排满；
  3. 人流波动：波次沿 值机→安检→边检→登机口 相位滞后；登机口在起飞前窄窗聚集、起飞后清空。

测量口径（历史共识，避免系统低估）：
  - 队列只取"峰值队长"与由峰值换算的"队尾等待"，不用已完成者 p90；
  - 误机率用干净口径 board_final（未到登机口）；board_gate_close 是关舱时已排队、随后补登，
    属于正常赶上，不计误机。
  - 不使用 matplotlib，只用 ASCII 线框出图。

运行（容器内，./server 挂载到 /app）：
  docker compose exec -T -e PYTHONPATH=/app -w /app api python scripts/experiment_three_phenomena.py scan
  docker compose exec -T -e PYTHONPATH=/app -w /app api python scripts/experiment_three_phenomena.py pulse
"""
import argparse
import math
import statistics
from collections import deque

from app.venues.venue_store import load_venue
from app.sim.flight_engine import FlightEngine
from app.sim.flights import TICK_PER_MIN

# ---------------------------------------------------------------------------
# 实验参数
# ---------------------------------------------------------------------------
SEEDS = [42, 7, 123]
SCAN_INTERVALS = [20, 12, 8, 6, 5, 4]      # 分钟/班（稳态扫描）
SCAN_MINUTES = 240
SCAN_WARMUP = 60

# 脉冲时刻表：按"起飞时刻"分段（分钟），旅客提前 70~165 分钟进入陆侧。
#
# 调参结论（见 scan 阶段）：国际旅客提前 70~165 分钟到达，任一时刻在边检排队的旅客来自
# 未来约 165 分钟窗口内的所有航班叠加，因此"起飞高峰"会被提前到达分布显著平滑。
# 1 小时、2 小时的高峰几乎不排人工边检（峰值队尾 <5 分钟）；只有当密集航班持续覆盖
# 约 2.5 小时（对应真实早高峰 7~10 点），165 分钟提前窗口在高峰核心被填满，外籍人工
# 边检才稳定过载（峰值队尾约 27 分钟，自助仍随到随走）。故高峰定为 3 分钟/班、持续 150 分钟。
PULSE_SEGMENTS = [
    (180, 240, 20),    # 平峰：20 分钟/班
    (240, 390, 3),     # 高峰：3 分钟/班，持续 2.5 小时（50 班，约 2000 人）
    (390, 470, 20),    # 回落：20 分钟/班
]
PULSE_END_MIN = 530
PULSE_SEED = 42

# 判据采样窗口（按边检实际相位，不是起飞时刻）
CALM_WINDOW = (30, 85)       # 纯平峰段：高峰最早家庭旅客约 115 分钟才到边检，此前只有平峰航班
PEAK_WINDOW = (200, 370)     # 高峰段边检（高峰起飞提前 40~120 分钟）
TAIL_WINDOW = (420, 500)     # 回落段队列是否清空
PHASE_WINDOW = (170, 390)    # 波次相位峰值搜索窗口

# 陆侧关注的服务点
LANDSIDE_WATCH = ["checkin", "security", "emig_manual", "emig_ego"]
MANUAL = "emig_manual"
EGO = "emig_ego"


# ---------------------------------------------------------------------------
# 引擎构造
# ---------------------------------------------------------------------------
def _fresh_l3(interval_min=None):
    venue = load_venue()
    sim = venue["sim"]
    l3 = venue["terminals"]["T2"]["floors"]["L3"]
    if interval_min is not None:
        l3["flightSchedule"]["intervalMin"] = interval_min
    return venue, sim, l3


def build_uniform(interval_min, seed, queue_hint="none"):
    """固定间隔滚动时刻表（稳态扫描用）。"""
    _, sim, l3 = _fresh_l3(interval_min)
    eng = FlightEngine(l3, sim, seed=seed, queue_hint=queue_hint)
    eng.events.buf = deque(maxlen=4_000_000)
    return eng


def build_pulse(segments, seed, queue_hint="none"):
    """分段起飞时刻表（脉冲实验用）。关闭滚动生成，按段直接构造航班。"""
    _, sim, l3 = _fresh_l3()
    l3["flightSchedule"]["enabled"] = False
    eng = FlightEngine(l3, sim, seed=seed, queue_hint=queue_hint)
    eng.events.buf = deque(maxlen=4_000_000)
    eng.flights.clear()
    eng.flight_by_id.clear()
    seq = 0
    for start, end, interval in segments:
        t = start
        while t < end:
            fl = eng._make_flight(t * TICK_PER_MIN, seq)
            eng.flights.append(fl)
            eng.flight_by_id[fl.flight_id] = fl
            t += interval
            seq += 1
    eng.next_seq = 10 ** 12   # 不再滚动生成（enabled 已 False，双保险）
    eng.flights.sort(key=lambda f: f.depart_tick)
    return eng


# ---------------------------------------------------------------------------
# 采样与测量
# ---------------------------------------------------------------------------
def run_and_sample(eng, minutes, sample_every_min=1):
    """推进 minutes 分钟，每分钟采样一次队列/在场。返回样本列表。"""
    rows = []
    for m in range(minutes):
        for _ in range(TICK_PER_MIN):
            eng.step()
        if m % sample_every_min == 0:
            ql = eng.queue_lengths()
            gate_total = sum(v for k, v in ql.items() if k.startswith("gate_"))
            gate_max = max((v for k, v in ql.items() if k.startswith("gate_")),
                           default=0)
            rows.append({
                "min": m,
                "q": dict(ql),
                "present": len(eng.walkers),
                "airside": sum(1 for w in eng.walkers if w.airside),
                "gate_total": gate_total,
                "gate_max": gate_max,
            })
    return rows


def sp_map(eng):
    return {s["id"]: s for s in eng.service_point_defs()}


def tail_wait_min(sp, n):
    """峰值队长 n 换算的队尾等待（分钟）：每通道 n/lanes 人，每人 3600/rate 秒。"""
    lanes = sp.get("lanes", 1)
    rate = sp.get("serviceRatePerHour", 90)
    return (n / lanes) * (3600.0 / rate) / 60.0


def peak_in_window(rows, key, lo=None, hi=None):
    vals = [r["q"].get(key, 0) for r in rows
            if (lo is None or r["min"] >= lo) and (hi is None or r["min"] < hi)]
    return max(vals, default=0)


def event_counts(eng):
    recs = eng.events.records()
    c = {}
    for t in ["spawn", "board", "board_gate_close", "board_final", "enqueue"]:
        c[t] = sum(1 for r in recs if r.get("type") == t)
    return c


# ---------------------------------------------------------------------------
# Part A：稳态扫描
# ---------------------------------------------------------------------------
def scan():
    print("=" * 78)
    print("稳态扫描：不同发车间隔下人工/自助边检的峰值队长与队尾等待（3 个 seed）")
    print(f"窗口 {SCAN_MINUTES} 分钟，跳过前 {SCAN_WARMUP} 分钟预热；队尾等待由峰值队长换算")
    print("=" * 78)
    header = f"{'间隔':>5} | {'人工峰值队长(中位/范围)':>22} | {'人工队尾min':>12} | {'自助峰值':>10} | {'自助队尾min':>11}"
    print(header)
    print("-" * len(header))
    for iv in SCAN_INTERVALS:
        m_peaks, e_peaks, m_tw, e_tw = [], [], [], []
        for seed in SEEDS:
            eng = build_uniform(iv, seed)
            rows = run_and_sample(eng, SCAN_MINUTES)
            rows = [r for r in rows if r["min"] >= SCAN_WARMUP]
            sps = sp_map(eng)
            mp = max((r["q"].get(MANUAL, 0) for r in rows), default=0)
            ep = max((r["q"].get(EGO, 0) for r in rows), default=0)
            m_peaks.append(mp)
            e_peaks.append(ep)
            m_tw.append(tail_wait_min(sps[MANUAL], mp))
            e_tw.append(tail_wait_min(sps[EGO], ep))
        print(f"{iv:>4}′ | {statistics.median(m_peaks):>10.0f}  "
              f"{min(m_peaks):>3d}~{max(m_peaks):<3d}      | "
              f"{statistics.median(m_tw):>10.1f}  | "
              f"{statistics.median(e_peaks):>5.0f} {min(e_peaks):>2d}~{max(e_peaks):<2d} | "
              f"{statistics.median(e_tw):>9.2f}")
    print()
    print("读法：人工队尾 15~30 分钟即达到目标拥挤区间；自助应始终 <3 分钟（随到随走）。")


# ---------------------------------------------------------------------------
# Part B：3h 脉冲 + ASCII 线框
# ---------------------------------------------------------------------------
def _series(rows, key):
    return {r["min"]: r["q"].get(key, 0) for r in rows}


def ascii_chart(series, x_min, x_max, width=96, height=18, title="",
                bands=None, mark=None):
    """多曲线 ASCII 线框。series: [(字符, 名称, {minute: value})]。
    bands: [(lo, hi, 字符标注)] 背景分段；mark: {minute: 文本} 竖线。"""
    y_max = max((v for _, _, d in series for v in d.values()), default=1)
    y_max = max(1, y_max)
    cols = x_max - x_min
    grid = [[" "] * cols for _ in range(height)]
    # 背景分段
    if bands:
        for lo, hi, tag in bands:
            for x in range(max(0, lo - x_min), min(cols, hi - x_min)):
                for y in range(height):
                    grid[y][x] = "."
    # 画曲线
    for ch, _, d in series:
        for x in range(cols):
            minute = x_min + x
            v = d.get(minute)
            if v is None:
                continue
            y = height - 1 - int(round((v / y_max) * (height - 1)))
            y = max(0, min(height - 1, y))
            grid[y][x] = ch
    # 顶部标注
    print(title)
    print("    " + "".join(grid[y] for y in range(0, 0)) if False else "")
    for y in range(height):
        val = y_max * (height - 1 - y) / (height - 1)
        print(f"{val:>5.0f} |" + "".join(grid[y]))
    print("      +" + "-" * cols)
    # 横轴刻度
    axis = [" "] * cols
    labels = list(range(x_min, x_max + 1, 20))
    for lab in labels:
        x = lab - x_min
        if 0 <= x < cols:
            s = str(lab)
            for k, cch in enumerate(s):
                if x + k < cols:
                    axis[x + k] = cch
    print("       " + "".join(axis) + "  分钟")
    legend = "  ".join(f"{ch} {name}" for ch, name, _ in series)
    print("图例：" + legend)
    if bands:
        print("背景：" + "  ".join(f"'.'={tag}[{lo}-{hi}]" for lo, hi, tag in bands))


def pulse():
    print("=" * 78)
    print("脉冲实验：平峰 20′ → 高峰 3′(2.5h) → 回落 20′ ，seed=%d" % PULSE_SEED)
    print("=" * 78)
    eng = build_pulse(PULSE_SEGMENTS, PULSE_SEED)
    # 跑之前快照航班表：关舱后航班会被 _cleanup 回收，窄窗统计必须用快照
    flight_plan = [(f.gate_id, f.depart_tick // TICK_PER_MIN) for f in eng.flights]
    rows = run_and_sample(eng, PULSE_END_MIN)
    sps = sp_map(eng)

    # ---- 图1：边检双队列对比（拥挤 / 排队） ----
    ascii_chart(
        [("M", "人工边检", _series(rows, MANUAL)),
         ("E", "自助边检", _series(rows, EGO))],
        x_min=120, x_max=PULSE_END_MIN, height=16,
        title="\n图1 出境边检队长随时间（M=人工  E=自助）",
        bands=[(240, 390, "高峰起飞段")],
    )

    # ---- 图2：波次相位（值机/安检/人工边检/登机口） ----
    ascii_chart(
        [("C", "值机", _series(rows, "checkin")),
         ("S", "安检", _series(rows, "security")),
         ("M", "人工边检", _series(rows, MANUAL)),
         ("G", "登机口(全场合计)", {r["min"]: r["gate_total"] for r in rows})],
        x_min=120, x_max=PULSE_END_MIN, height=16,
        title="\n图2 波次沿 值机→安检→边检→登机口 相位滞后（峰值依次右移）",
        bands=[(240, 390, "高峰起飞段")],
    )

    # ---- 图3：单个登机口的窄窗聚集（取被多班共用的 gate_101） ----
    g101 = _series(rows, "gate_101")
    if any(g101.values()):
        ascii_chart(
            [("G", "gate_101 队长", g101)],
            x_min=180, x_max=PULSE_END_MIN, height=10,
            title="\n图3 登机口窄窗聚集：一班一尖峰、起飞后归零（gate_101）",
        )

    # ---- 量化判据 ----
    print("\n" + "=" * 78)
    print("三现象判据")
    print("=" * 78)
    calm_lo, calm_hi = CALM_WINDOW
    q_lo, q_hi = PEAK_WINDOW
    tail_lo, tail_hi = TAIL_WINDOW

    mp_peak = peak_in_window(rows, MANUAL, q_lo, q_hi)
    ep_peak = peak_in_window(rows, EGO, q_lo, q_hi)
    mp_calm = peak_in_window(rows, MANUAL, calm_lo, calm_hi)
    mp_tail = peak_in_window(rows, MANUAL, tail_lo, tail_hi)
    m_tw = tail_wait_min(sps[MANUAL], mp_peak)
    e_tw = tail_wait_min(sps[EGO], ep_peak)

    print(f"\n[拥挤] 边检拥堵相位窗口约 {q_lo}-{q_hi} 分钟（高峰起飞 {240}-{390} 提前 40~120′）：")
    print(f"  人工边检 峰值队长 {mp_peak}，峰值队尾等待 {m_tw:.1f} 分钟"
          f"（目标 15~30 分钟）")
    print(f"  自助边检 峰值队长 {ep_peak}，峰值队尾等待 {e_tw:.2f} 分钟（目标 <3 分钟）")
    print(f"  人工/自助 峰值队长倍数 {mp_peak / max(1, ep_peak):.1f}x")
    print(f"[排队] 人工长龙纵深 {math.ceil(mp_peak / sps[MANUAL].get('lanes',1))} 格 × 4.2m，"
          f"约 {math.ceil(mp_peak / sps[MANUAL].get('lanes',1))*4.2:.0f}m；自助约 "
          f"{math.ceil(ep_peak / sps[EGO].get('lanes',1))*4.2:.0f}m")
    print(f"\n[波动-边检涨落] 平峰段峰值 {mp_calm} → 拥堵段峰值 {mp_peak} → "
          f"回落段峰值 {mp_tail}（先涨后落，证明非恒定）")
    # 波次相位：各阶段峰值时刻
    print("[波动-相位滞后] 各阶段峰值出现时刻（分钟）：")
    ph_lo, ph_hi = PHASE_WINDOW
    for key, label in [("checkin", "值机"), ("security", "安检"),
                       (MANUAL, "人工边检")]:
        d = _series(rows, key)
        sub = {m: v for m, v in d.items() if ph_lo <= m <= ph_hi}
        if sub:
            tpk = max(sub, key=sub.get)
            print(f"  {label:>6} 峰值 @ {tpk} 分钟，队长 {sub[tpk]}")
    gt = {r["min"]: r["gate_total"] for r in rows}
    gsub = {m: v for m, v in gt.items() if 240 - 60 <= m <= 390 + 20}
    if gsub:
        tpk = max(gsub, key=gsub.get)
        print(f"  {'登机口':>6} 峰值 @ {tpk} 分钟，全场合计 {gsub[tpk]}")

    # 登机口窄窗相位：每个航班其登机口队长峰值发生在起飞前多少分钟
    per_flight_lead = []
    for gid, dep in flight_plan:
        best, best_m = 0, None
        for r in rows:
            if dep - 60 <= r["min"] <= dep and r["q"].get(gid, 0) > best:
                best = r["q"][gid]
                best_m = r["min"]
        if best_m is not None and best > 0:
            per_flight_lead.append(dep - best_m)
    if per_flight_lead:
        print(f"\n[波动-登机口窄窗] {len(per_flight_lead)} 个航班的登机口队长峰值，"
              f"平均发生在起飞前 {statistics.mean(per_flight_lead):.0f} 分钟"
              f"（中位 {statistics.median(per_flight_lead):.0f}，"
              f"范围 {min(per_flight_lead)}~{max(per_flight_lead)}）；目标 15~40 分钟")

    # ---- 误机率（干净口径）+ 归因 ----
    c = event_counts(eng)
    closed = c["board"] + c["board_gate_close"] + c["board_final"]
    miss = c["board_final"]
    print("\n" + "-" * 60)
    print(f"旅客出生 {c['spawn']}，已结束登机的航班累计登机 {closed} 人")
    print(f"  正常登机 board {c['board']}，关舱补登 board_gate_close {c['board_gate_close']}")
    print(f"  误机 board_final {miss}，误机率 {100*miss/max(1,closed):.2f}%")
    print("  （board_gate_close 为关舱时仍在排队、随后补登，属正常赶上，不计误机）")
    if miss:
        recs = eng.events.records()
        finals = [r for r in recs if r.get("type") == "board_final"]
        by_where = {}
        by_phase = {}
        for r in finals:
            by_where[r.get("where", "?")] = by_where.get(r.get("where", "?"), 0) + 1
            by_phase[r.get("phase", "?")] = by_phase.get(r.get("phase", "?"), 0) + 1
        print(f"  误机归因：按位置 {by_where}；按阶段 {by_phase}")
        print("  （landside + queue@emig_manual 即人工边检积压所致，是 RL 分流要消除的对象）")


def pulse_robustness():
    """同一脉冲 profile 在多个 seed 下的关键指标分布（不出图，只汇总）。"""
    print("\n" + "=" * 78)
    print("多 seed 稳健性（同一脉冲 profile，%d 个 seed）" % len(SEEDS))
    print("=" * 78)
    manual, ego, miss_pct, leads = [], [], [], []
    sps = None
    for seed in SEEDS:
        eng = build_pulse(PULSE_SEGMENTS, seed)
        if sps is None:
            sps = sp_map(eng)
        plan = [(f.gate_id, f.depart_tick // TICK_PER_MIN) for f in eng.flights]
        rows = run_and_sample(eng, PULSE_END_MIN)
        mp = peak_in_window(rows, MANUAL, *PEAK_WINDOW)
        ep = peak_in_window(rows, EGO, *PEAK_WINDOW)
        manual.append(mp)
        ego.append(ep)
        c = event_counts(eng)
        closed = c["board"] + c["board_gate_close"] + c["board_final"]
        miss_pct.append(100 * c["board_final"] / max(1, closed))
        for gid, dep in plan:
            best, best_m = 0, None
            for r in rows:
                if dep - 60 <= r["min"] <= dep and r["q"].get(gid, 0) > best:
                    best = r["q"][gid]
                    best_m = r["min"]
            if best_m is not None and best > 0:
                leads.append(dep - best_m)
    print(f"人工边检峰值队长（各 seed）：{manual}，中位 {statistics.median(manual):.0f}，"
          f"队尾等待 {tail_wait_min(sps[MANUAL], statistics.median(manual)):.1f} 分钟")
    print(f"自助边检峰值队长（各 seed）：{ego}，中位 {statistics.median(ego):.0f}，"
          f"队尾等待 {tail_wait_min(sps[EGO], statistics.median(ego)):.2f} 分钟")
    print(f"误机率（各 seed）：{['%.2f%%' % x for x in miss_pct]}")
    print(f"登机口窄窗峰值相位：{len(leads)} 航班，中位起飞前 "
          f"{statistics.median(leads):.0f} 分钟")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="all",
                    choices=["scan", "pulse", "all"])
    args = ap.parse_args()
    if args.mode in ("scan", "all"):
        scan()
    if args.mode in ("pulse", "all"):
        pulse()
        pulse_robustness()


if __name__ == "__main__":
    main()
