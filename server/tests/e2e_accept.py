"""B6 系统级端到端验收（在 api 容器内运行，无需本机虚拟环境）。

运行：
  docker compose exec api python tests/e2e_accept.py
默认连容器内 localhost:8000；也可用 E2E_BASE 指定，例如从容器内测热点地址：
  docker compose exec -e E2E_BASE=http://172.20.10.9:8000 api python tests/e2e_accept.py

覆盖：注册/JWT → WS hello → env.individuals/heat/queue → 频道(history+发言回推) →
附近真人 presence → AI 退税/流量卡(action+实时排队) → 好友请求/接受 → 跨服私信 →
/join 新用户上线出现在附近。全程断言，输出 PASS/FAIL。
"""
import asyncio
import json
import os
import sys

import httpx
import websockets

BASE = os.getenv("E2E_BASE", "http://localhost:8000").rstrip("/")
WSBASE = (BASE.replace("https://", "wss://").replace("http://", "ws://")) + "/ws"
_TS = 0


def ts() -> int:
    global _TS
    _TS += 1
    return _TS


results = []


def check(name: str, ok: bool, detail: str = ""):
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + ("  -- " + detail if detail and not ok else ""))


async def register(client: httpx.AsyncClient, name: str, shard: str):
    r = await client.post(BASE + "/auth/register", json={"name": name, "shard": shard})
    r.raise_for_status()
    d = r.json()
    return d["token"], d["user"]


class Session:
    def __init__(self, tag: str):
        self.tag = tag
        self.collected: dict[str, list] = {}

    async def start(self, token: str, shard: str):
        self.ws = await websockets.connect(WSBASE + "?token=" + token)
        await self.ws.send(json.dumps({"type": "hello", "payload": {"shard": shard}, "ts": ts(), "v": 1}))

        async def consumer():
            async for raw in self.ws:
                m = json.loads(raw)
                self.collected.setdefault(m["type"], []).append(m)

        self.task = asyncio.create_task(consumer())

    async def send(self, typ: str, payload: dict):
        await self.ws.send(json.dumps({"type": typ, "payload": payload, "ts": ts(), "v": 1}))

    async def wait(self, typ: str, predicate=None, timeout: float = 9.0):
        end = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < end:
            for m in self.collected.get(typ, []):
                if predicate is None or predicate(m):
                    return m
            await asyncio.sleep(0.05)
        raise AssertionError(self.tag + " timeout waiting " + typ)

    async def close(self):
        await self.ws.close()
        self.task.cancel()


async def main():
    async with httpx.AsyncClient(timeout=10) as http:
        h = (await http.get(BASE + "/health")).json()
        check("health all ok", h["checks"]["redis"] == "ok" and h["checks"]["postgis"].startswith("ok"),
              json.dumps(h))

        token_a, ua = await register(http, "e2e_旅客", "zh-CN")
        check("A register + token", bool(token_a) and ua["shard"] == "zh-CN", ua.get("name", ""))
        A = Session("A")
        await A.start(token_a, "zh-CN")
        await A.wait("hello.ack")

        ind = await A.wait("env.individuals", lambda m: len(m["payload"]["npcs"]) > 0)
        check("env.individuals npc>0", len(ind["payload"]["npcs"]) > 0,
              "npcs=%d" % len(ind["payload"]["npcs"]))
        heat = await A.wait("env.heat", lambda m: len(m["payload"]["cells"]) > 0)
        check("env.heat zone cells", len(heat["payload"]["cells"]) >= 6,
              "cells=%d" % len(heat["payload"]["cells"]))
        q = await A.wait("env.queue", lambda m: len(m["payload"]["queues"]) >= 3)
        spids = {x["service_point_id"] for x in q["payload"]["queues"]}
        check("env.queue has imm/customs/sim", {"imm", "customs", "sim-kiosk"} <= spids, str(sorted(spids)))

        await A.send("location.update", {"x": -380, "y": -70})

        await A.send("channel.join", {"channel_id": "T2/L2"})
        await A.wait("channel.history")
        check("channel.history received", True)
        await A.send("channel.message", {"channel_id": "T2/L2", "body": "e2e 你好浦东"})
        mine = await A.wait("channel.message", lambda m: m["payload"]["body"] == "e2e 你好浦东")
        check("channel message echo", mine["payload"]["sender"]["id"] == ua["id"])

        ra = (await http.post(BASE + "/ai/ask",
                              json={"question": "怎么退税", "shard": "zh-CN", "floor": "L2"})).json()
        check("AI tax answer", len(ra["answer"]) > 0 and len(ra.get("citations", [])) > 0)
        check("AI tax action=tax-refund", ra.get("action", {}).get("poi_id") == "tax-refund",
              str(ra.get("action", {}).get("poi_id")))

        rb = (await http.post(BASE + "/ai/ask",
                              json={"question": "哪里办流量卡", "shard": "zh-CN", "floor": "L2"})).json()
        check("AI sim action=sim-kiosk", rb.get("action", {}).get("poi_id") == "sim-kiosk",
              str(rb.get("action", {}).get("poi_id")))
        check("AI sim queue present", "queue" in (rb.get("action") or {}),
              str((rb.get("action") or {}).get("queue")))

        token_b, ub = await register(http, "e2e_Traveler", "en-US")
        B = Session("B")
        await B.start(token_b, "en-US")
        await B.wait("hello.ack")
        await B.send("location.update", {"x": -370, "y": -80})
        await asyncio.sleep(1.2)
        b_visible = any(ub["id"] in {u["id"] for u in m["payload"]["users"]}
                        for m in A.collected.get("presence.human", []))
        check("cross-shard NOT nearby", not b_visible)

        fr = await http.post(BASE + "/friends/request",
                             headers={"Authorization": "Bearer " + token_a},
                             json={"to_user_id": ub["id"]})
        check("friend request created", fr.json().get("ok") is True or fr.json().get("status") == "pending",
              str(fr.json()))
        freq = await B.wait("friend.request", lambda m: m["payload"]["from"]["id"] == ua["id"])
        rid = freq["payload"]["request_id"]
        await http.post(BASE + "/friends/accept",
                        headers={"Authorization": "Bearer " + token_b},
                        json={"request_id": rid})
        fup = await A.wait("friend.update",
                           lambda m: any(f["id"] == ub["id"] for f in m["payload"]["friends"]))
        check("friend accepted -> A list", any(f["id"] == ub["id"] for f in fup["payload"]["friends"]))

        await A.send("dm.send", {"to_user": ub["id"], "body": "hello cross-shard"})
        dm = await B.wait("dm.message", lambda m: m["payload"]["body"] == "hello cross-shard")
        check("cross-shard DM delivered", dm["payload"]["from_user"]["id"] == ua["id"])

        token_c, uc = await register(http, "e2e_同服旅客", "zh-CN")
        C = Session("C")
        await C.start(token_c, "zh-CN")
        await C.wait("hello.ack")
        await C.send("location.update", {"x": -372, "y": -82})
        see_c = await A.wait("presence.human",
                             lambda m: uc["id"] in {u["id"] for u in m["payload"]["users"]})
        check("same-shard nearby appears", uc["id"] in {u["id"] for u in see_c["payload"]["users"]})

        fl = (await http.get(BASE + "/friends", headers={"Authorization": "Bearer " + token_a})).json()
        check("GET /friends has B", any(f["id"] == ub["id"] for f in fl))

        for s in (A, B, C):
            await s.close()

    failed = [r for r in results if not r[1]]
    print("\n==== %d checks, %d failed ====" % (len(results), len(failed)))
    sys.exit(1 if failed else 0)


asyncio.run(main())
