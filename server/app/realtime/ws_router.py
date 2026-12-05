"""WebSocket /ws：JWT 握手鉴权（失败 close 4401）、消息分发。"""
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.auth import users as user_store
from app.auth.security import decode_token
from app.realtime.env_service import env_service
from app.realtime.hub import Conn, hub

router = APIRouter()


@router.websocket("/ws")
async def ws_endpoint(websocket: WebSocket, token: str = Query(default="")):
    await websocket.accept()
    payload = decode_token(token)
    if not payload:
        await websocket.close(code=4401)
        return
    u = await user_store.get_user(payload["sub"])
    if not u:
        await websocket.close(code=4401)
        return

    conn = Conn(ws=websocket, uid=u["id"], name=u["name"], avatar=u["avatar"],
                shard=u["shard"], fruit=u.get("fruit_skin") or "strawberry")
    await hub.start()
    await hub.add(conn)
    await hub.drain_offline_dm(conn.uid)
    await websocket.send_json({"type": "hello.ack", "payload": {"user": u, "shard": conn.shard}})

    try:
        while True:
            msg = await websocket.receive_json()
            await route(conn, msg)
    except WebSocketDisconnect:
        await hub.remove(conn.uid)
    except Exception:  # noqa: BLE001
        await hub.remove(conn.uid)


async def route(c: Conn, msg: dict) -> None:
    t = msg.get("type")
    p = msg.get("payload", {})

    if t == "hello":
        c.shard = p.get("shard", c.shard)
    elif t == "subscribe.view":
        c.terminal = p.get("terminal", c.terminal)
        c.floor = p.get("floor", c.floor)
        await hub._write_presence(c)  # noqa: SLF001 楼层切换立即生效于附近真人
    elif t == "channel.join":
        c.channels.add(p["channel_id"])
        history = await hub.channel_history(c.shard, p["channel_id"])
        await hub.send(c.uid, {"type": "channel.history",
                               "payload": {"channel_id": p["channel_id"], "messages": history}})
    elif t == "channel.leave":
        c.channels.discard(p["channel_id"])
    elif t == "channel.message":
        await hub.channel_post(c, p["channel_id"], str(p.get("body", ""))[:500])
    elif t == "bubble.send":
        env_service.add_human_bubble(c, str(p.get("body", "")))
    elif t == "dm.send":
        await hub.dm(c, p["to_user"], str(p.get("body", ""))[:500])
    elif t == "location.update":
        c.x = float(p.get("x", c.x))
        c.y = float(p.get("y", c.y))
        c.floor = p.get("floor", c.floor)
        await hub._write_presence(c)  # noqa: SLF001
    elif t == "presence.query":
        await hub.send(c.uid, {"type": "presence.human",
                               "payload": {"users": hub.nearby_humans(c)}})
    elif t == "focus.query":
        try:
            walker_id = int(p.get("walker_id", 0))
        except (TypeError, ValueError):
            walker_id = 0
        detail = env_service.focus_detail(c.floor or "", walker_id)
        await hub.send(c.uid, {"type": "focus.detail",
                               "payload": {"walker_id": walker_id,
                                           "detail": detail}})
