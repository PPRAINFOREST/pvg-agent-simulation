"""切片⑧临时诊断：差事在旅客行程的什么位置被触发（决定为何热点过载）。"""
from collections import Counter, defaultdict, deque

from app.venues.venue_store import load_venue
from app.abm import errands as er
from scripts.experiment_three_phenomena import build_pulse, PULSE_SEGMENTS, PULSE_END_MIN

eng = build_pulse(PULSE_SEGMENTS, 42)
eng.events.buf = deque(maxlen=2_000_000)
end = PULSE_END_MIN * 20
while eng.tick < end:
    eng.step()
recs = eng.events.records()

bins = [50, 150, 250, 350, 450]
def bucket(x):
    for i in range(len(bins) - 1):
        if bins[i] <= x < bins[i + 1]:
            return f"{bins[i]}-{bins[i+1]}"
    return "other"

# 每类差事，触发位置分布 + 每类的触发概率（按进空侧人数）
by_cat_pos = defaultdict(Counter)
by_cat_poi = defaultdict(Counter)
for r in recs:
    if r.get("type") == "poi_enqueue":
        by_cat_pos[r.get("category")][bucket(r.get("wx", 0))] += 1
        by_cat_poi[r.get("category")][r.get("poi")] += 1

n_air = sum(1 for r in recs if r.get("type") == "airside")
print(f"进空侧人数 {n_air}")
for cat in er.NEED_CATEGORIES:
    total = sum(by_cat_pos[cat].values())
    print(f"\n{cat:7s} 总触发 {total}（占进空侧 {total/max(1,n_air)*100:.0f}%）")
    print("  触发位置分布:", dict(by_cat_pos[cat]))
    print("  各点:", dict(by_cat_poi[cat]))
