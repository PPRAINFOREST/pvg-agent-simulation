"""切片⑧：差事排队四基线在脉冲下的 CRN 配对对比（多 seed 稳健性）。

模式：
  none   现状规则（就近，看不到排队）
  live   带排队贪心（App 实时显性队列）
  oracle 全知（再计入在逛/在途的隐形负载）——理论上界
  random 随机选点（下界）
两差距：现状→live（信息价值），live→oracle（预测/编排价值，决定是否上 DQN）。
"""
from collections import defaultdict, deque

from scripts.experiment_three_phenomena import build_pulse, PULSE_SEGMENTS, PULSE_END_MIN, TICK_PER_MIN

SEEDS = [42, 7, 123]
MODES = ["none", "live", "oracle", "random"]


def run(mode, seed):
    eng = build_pulse(PULSE_SEGMENTS, seed, queue_hint=mode)
    eng.events.buf = deque(maxlen=2_000_000)
    end = PULSE_END_MIN * TICK_PER_MIN
    while eng.tick < end:
        eng.step()
    recs = eng.events.records()

    peak = defaultdict(int)
    cur = defaultdict(int)
    total_wait = 0
    forced = done = 0
    for r in recs:
        t = r.get("type")
        if t == "poi_enqueue":
            pid = r.get("poi")
            cur[pid] += 1
            peak[pid] = max(peak[pid], cur[pid])
        elif t == "poi_service_start":
            cur[r.get("poi")] -= 1
            total_wait += r.get("wait_sec", 0)
        elif t == "poi_service_complete":
            done += 1
        elif t == "airside_errand_forced":
            forced += 1
    miss = [r for r in recs if r.get("type") == "board_final"]
    miss_air = sum(1 for r in miss if r.get("where") == "airside")
    miss_land = sum(1 for r in miss if r.get("where") == "landside")
    n = sum(1 for r in recs if r.get("type") in ("board", "board_gate_close", "board_final"))
    return {
        "wait_pp": total_wait / max(1, n),
        "forced": forced, "done": done,
        "charge_peak": max(peak.get("charge1", 0), peak.get("charge2", 0)),
        "shop_peak": max(peak.get("cdf1", 0), peak.get("cdf2", 0), peak.get("cdf3", 0)),
        "miss_air": miss_air, "miss_land": miss_land,
    }


agg = {m: defaultdict(list) for m in MODES}
for seed in SEEDS:
    for mode in MODES:
        m = run(mode, seed)
        for k, v in m.items():
            agg[mode][k].append(v)

print(f"{'模式':8s} {'人均排队s':>9s} {'硬中断':>6s} {'差事完成':>7s} "
      f"{'充电峰值':>7s} {'购物峰值':>7s} {'空侧误机':>7s} {'边检误机':>7s}")
for mode in MODES:
    a = agg[mode]
    row = lambda k: sum(a[k]) / len(a[k])
    print(f"{mode:8s} {row('wait_pp'):9.0f} {row('forced'):6.0f} {row('done'):7.0f} "
          f"{row('charge_peak'):7.0f} {row('shop_peak'):7.0f} "
          f"{row('miss_air'):7.0f} {row('miss_land'):7.0f}")
