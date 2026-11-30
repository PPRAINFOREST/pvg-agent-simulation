"""航班 cohort 引擎冒烟：打印 3 小时内在场人数、阶段、各登机口排队、登机与关舱。"""
from collections import Counter

from app.venues.venue_store import load_venue
from app.sim.flight_engine import FlightEngine

venue = load_venue()
sim = venue["sim"]
l3 = venue["terminals"]["T2"]["floors"]["L3"]
eng = FlightEngine(l3, sim, seed=42)

print("初始航班数:", len(eng.flights))
print("t=0 在场旅客:", len(eng.walkers))


def snap():
    ph = Counter(w.phase for w in eng.walkers)
    gates = Counter(w.queued_at for w in eng.walkers if w.phase == "queue")
    return len(eng.walkers), dict(ph), dict(gates)


for target in range(0, 3601, 200):
    while eng.tick < target:
        eng.step()
    n, ph, gates = snap()
    boarded = sum(f.boarded for f in eng.flights)
    closed = sum(1 for f in eng.flights if f.done)
    peak = max((len(g) for g in
                ([w for w in eng.walkers if w.queued_at == gid and w.phase == "queue"]
                 for gid in eng.sp_by_id if gid.startswith("gate_"))), default=0)
    print(f"t={eng.tick:4d} ({eng.tick*3//60:3d}min) 在场{n:3d} 阶段{ph} "
          f"最长登机口队{peak:2d} 累计登机{boarded:3d} 已关舱{closed:2d} 活跃航班{len(eng.flights):2d}")

# 校验：每个已关舱航班 boarded == pax（无人遗留）
bad = [(f.flight_id, f.pax, f.boarded) for f in eng.flights if f.done and f.boarded != f.pax]
print("关舱人数不符的航班:", bad if bad else "无")
# 校验：所有在场旅客位置都在空侧
oob = [w.id for w in eng.walkers if w.x < 40]
print("越界到陆侧的旅客:", oob if oob else "无")
