"""临时调试：连真实 WS，订阅指定楼层，打印推流是否到达（用于多楼层链路自检）。

用法（容器内）：
    python scripts/probe_ws.py L3
    python scripts/probe_ws.py L3 L2
"""
import asyncio
import json
import sys

import httpx
import websockets

BASE = "http://localhost:8000"


async def probe(floor: str) -> dict:
    async with httpx.AsyncClient(base_url=BASE) as c:
        r = await c.post("/auth/register", json={"name": "probe_" + floor, "shard": "zh-CN"})
        tok = r.json()["token"]
    out: dict = {}
    async with websockets.connect(f"ws://localhost:8000/ws?token={tok}") as ws:
        await ws.send(json.dumps({"type": "subscribe.view",
                                 "payload": {"terminal": "T2", "floor": floor}}))
        for _ in range(12):
            try:
                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.0))
            except asyncio.TimeoutError:
                break
            p = m.get("payload", {})
            if m["type"] == "env.individuals":
                n = p["npcs"]
                out["floor"] = p["floor"]
                out["npc"] = len(n)
                if n:
                    xs = [w["x"] for w in n]
                    ys = [w["y"] for w in n]
                    out["x"] = [round(min(xs)), round(max(xs))]
                    out["y"] = [round(min(ys)), round(max(ys))]
            elif m["type"] == "env.heat":
                out["heat"] = p["floor"]
                out["zones"] = sorted(z["cell"] for z in p["cells"])
            elif m["type"] == "env.queue":
                out["queue"] = p["floor"]
                out["qpts"] = len(p["queues"])
    return out


async def main():
    floors = sys.argv[1:] or ["L3", "L2"]
    for fl in floors:
        print(fl, json.dumps(await probe(fl), ensure_ascii=False), flush=True)


asyncio.run(main())
