"""连接中心：WS 会话、Redis presence、频道 pubsub、私信、附近真人。"""
import json
import time
import uuid
from dataclasses import dataclass, field

import redis.asyncio as aioredis
from fastapi import WebSocket

from app.core.config import settings

PRESENCE_TTL = 30
CHAN_COOLDOWN = 5
CHAN_KEEP = 200


@dataclass
class Conn:
    ws: WebSocket
    uid: str
    name: str
    avatar: str
    shard: str
    fruit: str = "strawberry"
    terminal: str = "T2"
    floor: str = "L2"
    x: float = 0.0
    y: float = 0.0
    channels: set = field(default_factory=set)
    last_chan: dict = field(default_factory=dict)


class Hub:
    def __init__(self):
        self.conns: dict[str, Conn] = {}
        self.redis = aioredis.from_url(settings.redis_url, decode_responses=True)
        self._listener_started = False

    async def start(self) -> None:
        if not self._listener_started:
            self._listener_started = True
            import asyncio
            asyncio.create_task(self._pubsub_listen())

    async def add(self, c: Conn) -> None:
        self.conns[c.uid] = c
        await self._write_presence(c)

    async def remove(self, uid: str) -> None:
        c = self.conns.pop(uid, None)
        await self.redis.delete(f"pvg:presence:{uid}")
        if c:
            await self.broadcast_shard(c.shard, {"type": "presence.leave", "payload": {"user_id": uid}})

    async def _write_presence(self, c: Conn) -> None:
        key = f"pvg:presence:{c.uid}"
        await self.redis.hset(key, mapping={
            "id": c.uid, "name": c.name, "avatar": c.avatar, "fruit": c.fruit, "shard": c.shard,
            "terminal": c.terminal, "floor": c.floor, "x": c.x, "y": c.y,
        })
        await self.redis.expire(key, PRESENCE_TTL)

    async def send(self, uid: str, message: dict) -> bool:
        c = self.conns.get(uid)
        if not c:
            return False
        await c.ws.send_json(message)
        return True

    async def broadcast_shard(self, shard: str, message: dict, exclude: str | None = None) -> None:
        for c in list(self.conns.values()):
            if c.shard == shard and c.uid != exclude:
                await c.ws.send_json(message)

    # ---------------- 频道 ----------------

    async def channel_post(self, c: Conn, channel_id: str, body: str) -> None:
        now = time.time()
        if now - c.last_chan.get(channel_id, 0) < CHAN_COOLDOWN:
            await self.send(c.uid, {"type": "error",
                                    "payload": {"code": "cooldown", "msg": "发言太快啦，歇 5 秒"}})
            return
        c.last_chan[channel_id] = now
        record = {
            "id": "m_" + uuid.uuid4().hex[:10], "channel_id": channel_id,
            "sender": {"id": c.uid, "name": c.name, "avatar": c.avatar, "fruit": c.fruit},
            "body": body, "created_at": int(now * 1000),
        }
        key = f"pvg:chan:{c.shard}:{channel_id}"
        await self.redis.lpush(key, json.dumps(record, ensure_ascii=False))
        await self.redis.ltrim(key, 0, CHAN_KEEP - 1)
        await self.redis.publish(key, json.dumps(record, ensure_ascii=False))

    async def channel_history(self, shard: str, channel_id: str, limit: int = 50) -> list:
        rows = await self.redis.lrange(f"pvg:chan:{shard}:{channel_id}", 0, limit - 1)
        return [json.loads(r) for r in rows]

    async def _pubsub_listen(self) -> None:
        pubsub = self.redis.pubsub()
        await pubsub.psubscribe("pvg:chan:*")
        async for message in pubsub.listen():
            if message.get("type") != "pmessage":
                continue
            parts = message["channel"].split(":")  # pvg:chan:{shard}:{cid}
            shard = parts[2]
            record = json.loads(message["data"])
            for c in list(self.conns.values()):
                if c.shard == shard and record["channel_id"] in c.channels:
                    await c.ws.send_json({"type": "channel.message", "payload": record})

    # ---------------- 私信 ----------------

    async def dm(self, c: Conn, to_uid: str, body: str) -> bool:
        msg = {"type": "dm.message", "payload": {
            "id": "d_" + uuid.uuid4().hex[:10],
            "from_user": {"id": c.uid, "name": c.name, "avatar": c.avatar, "fruit": c.fruit},
            "body": body, "created_at": int(time.time() * 1000),
        }}
        if await self.send(to_uid, msg):
            return True
        await self.redis.lpush(f"pvg:dm:{to_uid}", json.dumps(msg, ensure_ascii=False))
        await self.redis.ltrim(f"pvg:dm:{to_uid}", 0, 99)
        return False

    async def drain_offline_dm(self, uid: str) -> None:
        key = f"pvg:dm:{uid}"
        rows = await self.redis.lrange(key, 0, -1)
        if not rows:
            return
        await self.redis.delete(key)
        for r in reversed(rows):
            await self.send(uid, json.loads(r))

    # ---------------- 附近真人 ----------------

    def nearby_humans(self, c: Conn, radius: float = 100) -> list:
        out = []
        for o in self.conns.values():
            if o.uid == c.uid or o.shard != c.shard or o.floor != c.floor:
                continue
            d2 = (o.x - c.x) ** 2 + (o.y - c.y) ** 2
            if d2 <= radius ** 2:
                out.append({"id": o.uid, "name": o.name, "avatar": o.avatar, "fruit": o.fruit,
                            "x": o.x, "y": o.y, "shard": o.shard})
        return out


hub = Hub()
