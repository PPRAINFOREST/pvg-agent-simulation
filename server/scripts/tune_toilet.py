"""厕所坑位/服务时间敏感性实验：在固化的出港波次下，让波峰洗手间出现可见短队。

真实枢纽机场波峰排队的主要是女厕（坑位周转慢、占用时间长），中性坑位给太多会
掩盖波峰。这里只扫厕所两类参数：各洗手间坑位 servers、service 占用区间（秒），
其余品类与波次时刻表保持不变。目标：波峰单洗手间 8~12 人、波谷消散、零误机。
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

MINUTES = 120

# (名称, (wc1,wc2,wc3 servers), (service_low, service_high))
SCENARIOS = [
    ("现状-12/8/8坑-65s", (12, 8, 8), (40, 90)),
    ("T1-8/6/6坑-90s", (8, 6, 6), (60, 120)),
    ("T2-6/5/5坑-120s", (6, 5, 5), (80, 160)),
]


def run(name, servers, svc):
    v = load_venue()
    l3 = copy.deepcopy(v["terminals"]["T2"]["floors"]["L3"])
    for poi, s in zip(("wc1", "wc2", "wc3"), servers):
        next(p for p in l3["pois"] if p["id"] == poi)["servers"] = s
    er.ERRAND_TIMING["toilet"]["service"] = list(svc)
    eng = FlightEngine(l3, v["sim"], seed=911, queue_hint="rl")
    peak = {"wc1": 0, "wc2": 0, "wc3": 0}
    curve = []
    miss = 0
    for m in range(MINUTES):
        for _ in range(TICK_PER_MIN):
            eng.step()
        for ev in eng.events.buf:
            if ev.get("type") == "board_final":
                miss += 1
        q = {p["id"]: eng._poi_queue_len(p["id"]) for p in eng.airside_pois}
        wc_total = sum(q.get(w, 0) for w in peak)
        curve.append((m, wc_total))
        for w in peak:
            peak[w] = max(peak[w], q.get(w, 0))
        eng.events.buf.clear()
    print(f"{name:22s} 厕所总排队峰值={max(t for _, t in curve):2d} "
          f"单店峰值 {peak} 波谷(100-115m)={[t for mm,t in curve if 100<=mm<116]} "
          f"误机={miss}")


def main():
    for name, servers, svc in SCENARIOS:
        run(name, servers, svc)


if __name__ == "__main__":
    main()
