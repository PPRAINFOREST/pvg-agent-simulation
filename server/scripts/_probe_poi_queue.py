"""切片⑧临时诊断：空侧差事 POI 排队是否真的发生（峰值队列/等待时长/卡点）。

用法：python scripts/_probe_poi_queue.py [minutes] [pulse]
  pulse=1 用脉冲客流（3min/班高峰），否则用普通时刻表。
"""
import sys
from collections import Counter, defaultdict, deque

from app.venues.venue_store import load_venue
from app.sim.flight_engine import FlightEngine
from app.abm import errands as er
from scripts.experiment_three_phenomena import build_pulse, PULSE_SEGMENTS, PULSE_END_MIN

pulse = len(sys.argv) > 1 and sys.argv[1] == "pulse"
minutes = PULSE_END_MIN if pulse else (int(sys.argv[1]) if len(sys.argv) > 1 else 150)

venue = load_venue()
sim = venue["sim"]
l3 = venue["terminals"]["T2"]["floors"]["L3"]
seed = 42
if pulse:
    eng = build_pulse(PULSE_SEGMENTS, seed)
else:
    eng = FlightEngine(l3, sim, seed=seed)
eng.events.buf = deque(maxlen=2_000_000)

end = minutes * 20
while eng.tick < end:
    eng.step()

recs = eng.events.records()
enq = [r for r in recs if r.get("type") == "poi_enqueue"]
svc = [r for r in recs if r.get("type") == "poi_service_start"]
done = [r for r in recs if r.get("type") == "airside_errand_done"]
forced = [r for r in recs if r.get("type") == "airside_errand_forced"]

peak = {}
enq_by_poi = Counter(r.get("poi") for r in enq)
ql = defaultdict(int)
for r in enq:
    p = r.get("poi")
    # enqueue 记录的是"含自己"的队列长度，近似峰值
    peak[p] = max(peak.get(p, 0), r.get("queue_len", 0))
waits = defaultdict(list)
for r in svc:
    waits[r.get("poi")].append(r.get("wait_sec", 0))

print(f"窗口 {minutes} 分钟  客流模式={'脉冲' if pulse else '普通'}")
print(f"差事入队 {len(enq)}，开始服务 {len(svc)}，完成差事 {len(done)}，被硬中断 {len(forced)}")
print(f"\n{'POI':12s}{'类别':8s}{'容量':>4s}{'入队':>5s}{'峰值队列':>8s}{'平均等待s':>9s}{'最长等待s':>9s}{'等待>0占比':>10s}")
for poi in eng.airside_pois:
    pid = poi["id"]
    if pid not in enq_by_poi:
        continue
    ws = waits.get(pid, [])
    avgw = sum(ws) / len(ws) if ws else 0
    maxw = max(ws) if ws else 0
    pos = sum(1 for x in ws if x > 0) / len(ws) if ws else 0
    print(f"{pid:12s}{poi.get('category'):8s}{er.poi_servers(poi):4d}"
          f"{enq_by_poi[pid]:5d}{peak.get(pid,0):8d}{avgw:9.1f}{maxw:9.0f}{pos*100:9.1f}%")

# 登机结果
board = sum(1 for r in recs if r.get("type") == "board")
final = sum(1 for r in recs if r.get("type") == "board_final")
tot = board + final
print(f"\n正常登机 {board}，误机 {final}，误机率 {final/max(1,tot)*100:.2f}%")
# 被中断的差事类别（排队/办事中被拉去登机）
print("被硬中断差事类别:", dict(Counter(r.get("category") for r in forced)) or "无")
print("被硬中断时阶段:", dict(Counter(r.get("phase") for r in forced)) or "无")
