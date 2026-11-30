"""出港波次（flight bank）调参实验。

真机原时刻表是均匀的（每 8 分钟一班、每班 40 人），客流被提前到达摊平，
空侧店铺/厕所利用率仅两三成，几乎不排队。真实枢纽机场按"波次"出港：
波峰里十几架机密集起飞，波前几百人同时进入空侧，商铺/餐饮/厕所瞬间排队，
波谷再散去。

本脚本扫描多组 wave 参数（与真机同口径 queue_hint=rl），跑预热后 180 分钟，
输出每 5 分钟的空侧人数 / 空侧差事总排队，以及各类别与各 POI 的排队峰值、
波峰窗与波谷窗的平均排队，供挑出"肉眼可见、会起伏"的一组固化进 venue。
"""
import copy
import sys
import pathlib

SERVER = pathlib.Path(__file__).resolve().parent.parent
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

from app.venues.venue_store import load_venue
from app.sim.flight_engine import FlightEngine, TICK_PER_MIN
from app.abm import errands as er

CATS = er.NEED_CATEGORIES
# 原始 POI category（含 drink）→ 需求类别（drink 归 food）
CAT_OF = {raw: need for need, raws in er.POI_CATEGORY_MAP.items() for raw in raws}

# (名称, flightSchedule 覆盖)
SCENARIOS = [
    ("baseline-均匀8min", {"enabled": True, "intervalMin": 8, "paxRange": [34, 46]}),
    ("A-60分波/20峰/12班", {"enabled": True, "paxRange": [34, 46],
                            "wave": {"periodMin": 60, "peakMin": 20, "flights": 12}}),
    ("B-60分波/20峰/16班", {"enabled": True, "paxRange": [34, 46],
                            "wave": {"periodMin": 60, "peakMin": 20, "flights": 16}}),
    ("C-60分波/25峰/18班", {"enabled": True, "paxRange": [34, 46],
                            "wave": {"periodMin": 60, "peakMin": 25, "flights": 18}}),
    ("D-45分波/15峰/12班", {"enabled": True, "paxRange": [34, 46],
                            "wave": {"periodMin": 45, "peakMin": 15, "flights": 12}}),
]

MINUTES = 180


def build(schedule, seed=911):
    v = load_venue()
    l3 = copy.deepcopy(v["terminals"]["T2"]["floors"]["L3"])
    l3["flightSchedule"] = schedule
    return FlightEngine(l3, v["sim"], seed=seed, queue_hint="rl")


def errand_queues(eng):
    """返回 {poi_id: 排队人数}，只统计空侧 errandQueue。"""
    return {p["id"]: eng._poi_queue_len(p["id"]) for p in eng.airside_pois}


def run(name, schedule):
    eng = build(schedule)
    curve = []          # (min, 空侧人数, 差事总排队)
    peak_poi = {p["id"]: 0 for p in eng.airside_pois}
    poicat = {p["id"]: CAT_OF.get(p["category"], p["category"])
              for p in eng.airside_pois}
    for m in range(MINUTES):
        for _ in range(TICK_PER_MIN):
            eng.step()
        q = errand_queues(eng)
        air = sum(1 for w in eng.walkers if w.kind == "flight" and w.airside)
        curve.append((m, air, sum(q.values())))
        for pid, n in q.items():
            peak_poi[pid] = max(peak_poi[pid], n)
        eng.events.buf.clear()
    # 类别单店最长排队（drink 归 food）
    cat_peak = {}
    for pid, n in peak_poi.items():
        c = poicat[pid]
        cat_peak[c] = max(cat_peak.get(c, 0), n)
    return eng, curve, peak_poi, cat_peak


def main():
    for name, sched in SCENARIOS:
        eng, curve, peak_poi, cat_peak = run(name, sched)
        print("=" * 78)
        print("场景:", name, "| schedule:", sched)
        print("每 5 分钟  (空侧人数 / 差事总排队):")
        line = []
        for m, air, tot in curve:
            if m % 5 == 0:
                line.append(f"{m:3d}m[{air:3d}/{tot:2d}]")
        print("  " + " ".join(line))
        tot_q = [t for _, _, t in curve]
        air_n = [a for _, a, _ in curve]
        print(f"  空侧人数 峰值/均值: {max(air_n)}/{sum(air_n)//len(air_n)}; "
              f"差事总排队 峰值/均值: {max(tot_q)}/{sum(tot_q)/len(tot_q):.1f}")
        # 类别峰值（单店最长）
        print("  类别单店最长排队:", {c: cat_peak.get(c, 0) for c in CATS})
        busy = {pid: n for pid, n in peak_poi.items() if n > 0}
        print("  各 POI 最长排队:", busy)


if __name__ == "__main__":
    main()
