"""临时调试：订阅 L3，把视角移到东侧登机口，统计登机口排队人数与排队标记。"""
import asyncio
import json

import httpx
import websockets

BASE = "http://localhost:8000"


async def main():
    async with httpx.AsyncClient(base_url=BASE) as c:
        r = await c.post("/auth/register", json={"name": "probe_gate", "shard": "zh-CN"})
        tok = r.json()["token"]
    async with websockets.connect(f"ws://localhost:8000/ws?token={tok}") as ws:
        await ws.send(json.dumps({"type": "subscribe.view",
                                 "payload": {"terminal": "T2", "floor": "L3"}}))
        await ws.send(json.dumps({"type": "location.update",
                                 "payload": {"x": 350, "y": 0, "floor": "L3"}}))
        last = None
        for _ in range(16):
            try:
                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.0))
            except asyncio.TimeoutError:
                break
            p = m.get("payload", {})
            if m["type"] == "env.individuals":
                n = p["npcs"]
                q = sum(1 for w in n if w.get("q") == 1)
                last = ("npc", len(n), "排队(q=1)", q,
                        "x范围", [round(min(w["x"] for w in n)), round(max(w["x"] for w in n))] if n else [])
            elif m["type"] == "env.queue":
                qs = [(x["service_point_id"], x["length"], x["level"]) for x in p["queues"] if x["length"] > 0]
                last = ("有排队的登机口", qs)
        print(json.dumps(last, ensure_ascii=False))


asyncio.run(main())
