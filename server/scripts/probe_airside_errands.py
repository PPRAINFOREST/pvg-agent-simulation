"""切片④诊断：空侧候机需求状态机（差事绕行/需求清零/紧急度/硬中断/正常登机）。"""
from collections import Counter, deque

from app.venues.venue_store import load_venue
from app.sim.flight_engine import FlightEngine
from app.abm import errands as er

venue = load_venue()
sim = venue["sim"]
l3 = venue["terminals"]["T2"]["floors"]["L3"]
eng = FlightEngine(l3, sim, seed=42)
# 诊断用：放大事件缓冲，避免长窗口被默认 4000 条环形缓冲挤掉
eng.events.buf = deque(maxlen=2_000_000)

print("空侧候选 POI:", [(p["id"], p["category"]) for p in eng.airside_pois])

MINUTES = 150
end = MINUTES * 20
while eng.tick < end:
    eng.step()

recs = eng.events.records()
def cnt(etype):
    return sum(1 for r in recs if r.get("type") == etype)

print("\n=== 事件计数 ===")
for t in ["spawn", "airside", "airside_errand_decide", "airside_errand_arrive",
          "airside_errand_done", "airside_errand_forced", "to_gate", "enqueue",
          "board", "board_gate_close", "board_final", "flight_close"]:
    print(f"  {t:26s} {cnt(t)}")

# 差事决策结果与类别分布
decisions = [r for r in recs if r.get("type") == "airside_errand_decide"]
act = Counter(r.get("action") for r in decisions)
print("\n差事决策 action 分布:", dict(act))
done_cat = Counter(r.get("category") for r in recs
                   if r.get("type") == "airside_errand_done")
print("完成差事类别:", dict(done_cat))
forced_cat = Counter(r.get("category") for r in recs
                     if r.get("type") == "airside_errand_forced")
print("被硬中断的差事:", dict(forced_cat) if forced_cat else "无")

# 差事绕行是否都在空侧（x>=50）
arrive = [r for r in recs if r.get("type") == "airside_errand_arrive"]
landside_poi = {"info-checkin", "wc-land", "charge-land", "cvs-land",
                "luckin-land", "food-land"}
bad_poi = [r.get("poi") for r in arrive if r.get("poi") in landside_poi]
print("去了陆侧店的差事（应为空）:", bad_poi if bad_poi else "无")

# 每人做了几件差事
done_by_walker = Counter(r.get("walker_id") for r in recs
                         if r.get("type") == "airside_errand_done")
multi = {k: v for k, v in done_by_walker.items() if v >= 2}
print(f"做过差事的人数 {len(done_by_walker)}，连做2件及以上的人数 {len(multi)}，"
      f"最多一人做 {max(done_by_walker.values(), default=0)} 件")

# 进空侧时的紧急度（按人群）
air = [r for r in recs if r.get("type") == "airside"]
by_arch = {}
for r in air:
    by_arch.setdefault(r.get("archetype"), []).append(r.get("departure"))
print("\n进空侧时登机紧急度（按人群，均值）:")
for a, vals in by_arch.items():
    print(f"  {a:20s} n={len(vals):3d} 均值={sum(vals)/len(vals):5.1f}")

# 登机结果
board = cnt("board")
gclose = cnt("board_gate_close")
final = cnt("board_final")
tot = board + gclose + final
print(f"\n正常登机 {board}，关舱补登已排队 {gclose}，真正误机 {final}，"
      f"误机率 {final/max(1, tot)*100:.2f}%")
print("误机旅客（位置/阶段）:",
      dict(Counter((r.get("where"), r.get("phase"))
                   for r in recs if r.get("type") == "board_final")))

# 差事绕行的点位是否真在空侧店铺坐标附近（抽样到达事件的 POI 都在 airside 清单）
airside_ids = {p["id"] for p in eng.airside_pois}
wrong = [r.get("poi") for r in arrive if r.get("poi") not in airside_ids]
print("差事到达点位不在空侧清单的（应为空）:", wrong if wrong else "无")

# 抽样一条完整中文 trace
sample = next((r for r in recs if r.get("type") == "airside_errand_decide"
               and r.get("action") == "errand"), None)
if sample:
    print("\n抽样差事决策思考:\n ", sample["trace"]["reason_zh"])
