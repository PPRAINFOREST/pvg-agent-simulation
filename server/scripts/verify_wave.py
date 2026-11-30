"""验证固化后的 L3 出港波次（12 gate + 每波 12 班）是否达标。

直接用真实 venue（不再覆盖 schedule），跑预热后 180 分钟（3 个完整波次），检查：
1. 波峰空侧餐饮/购物/厕所出现可见排队、波谷消散（曲线）；
2. 零误机（board_final = 关舱还没到登机口的旅客）；
3. 真机单步性能：波峰时单个 tick 的 wall-clock 耗时（simRate=3 秒/tick，须明显小于 3 秒）。
"""
import sys
import time
import pathlib

SERVER = pathlib.Path(__file__).resolve().parent.parent
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

from app.venues.venue_store import load_venue
from app.sim.flight_engine import FlightEngine, TICK_PER_MIN
from app.abm import errands as er

MINUTES = 180
CAT_OF = {raw: need for need, raws in er.POI_CATEGORY_MAP.items() for raw in raws}


def main():
    v = load_venue()
    l3 = v["terminals"]["T2"]["floors"]["L3"]
    print("gates 数量:", len(l3["gates"]), "| flightSchedule:", l3["flightSchedule"])
    eng = FlightEngine(l3, v["sim"], seed=911, queue_hint="rl")
    poicat = {p["id"]: CAT_OF.get(p["category"], p["category"])
              for p in eng.airside_pois}

    peak_poi = {p["id"]: 0 for p in eng.airside_pois}
    counts = {"board": 0, "board_gate_close": 0, "board_final": 0}
    step_total = 0.0
    step_max = 0.0
    curve = []
    for m in range(MINUTES):
        for _ in range(TICK_PER_MIN):
            t0 = time.perf_counter()
            eng.step()
            dt = time.perf_counter() - t0
            step_total += dt
            step_max = max(step_max, dt)
        for ev in eng.events.buf:
            kind = ev.get("type") if isinstance(ev, dict) else None
            if kind in counts:
                counts[kind] += 1
        q = {p["id"]: eng._poi_queue_len(p["id"]) for p in eng.airside_pois}
        air = sum(1 for w in eng.walkers if w.kind == "flight" and w.airside)
        curve.append((m, air, sum(q.values())))
        for pid, n in q.items():
            peak_poi[pid] = max(peak_poi[pid], n)
        eng.events.buf.clear()

    print("每 5 分钟 (空侧人数 / 差事总排队):")
    print("  " + " ".join(f"{m:3d}m[{a:3d}/{t:2d}]" for m, a, t in curve if m % 5 == 0))
    air_n = [a for _, a, _ in curve]
    tot_q = [t for _, _, t in curve]
    print(f"空侧人数 峰值/均值: {max(air_n)}/{sum(air_n)//len(air_n)}; "
          f"差事总排队 峰值/均值: {max(tot_q)}/{sum(tot_q)/len(tot_q):.1f}")
    cat_peak = {}
    for pid, n in peak_poi.items():
        c = poicat[pid]
        cat_peak[c] = max(cat_peak.get(c, 0), n)
    print("类别单店最长排队:", {c: cat_peak.get(c, 0) for c in er.NEED_CATEGORIES})
    print("各 POI 最长排队:", {k: n for k, n in peak_poi.items() if n > 0})
    nb = counts["board"]
    nc = counts["board_gate_close"]
    nf = counts["board_final"]
    print(f"登机: 正常 {nb} | 关舱时已在队 {nc} | 关舱未到口(误机) {nf}")
    steps = MINUTES * TICK_PER_MIN
    print(f"单步耗时: 平均 {step_total/steps*1000:.1f}ms, "
          f"最大 {step_max*1000:.1f}ms (真机 3000ms/tick)")


if __name__ == "__main__":
    main()
