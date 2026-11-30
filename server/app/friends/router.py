"""好友关系 REST + 实时 WS 通知。"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.router import current_user
from app.friends import store
from app.realtime.hub import hub

router = APIRouter(prefix="/friends", tags=["friends"])


class ReqIn(BaseModel):
    to_user_id: str


class AccIn(BaseModel):
    request_id: str


def _with_online(lst: list) -> list:
    for f in lst:
        f["online"] = f["id"] in hub.conns
    return lst


@router.post("/request")
async def friend_request(body: ReqIn, u: dict = Depends(current_user)):
    r = await store.create_request(u["id"], body.to_user_id)
    if not r:
        return {"ok": False}
    if r["dup"] is None:
        await hub.send(body.to_user_id, {"type": "friend.request", "payload": {
            "request_id": r["id"],
            "from": {"id": u["id"], "name": u["name"], "avatar": u["avatar"]}}})
    return {"ok": True, "request_id": r["id"], "dup": r["dup"]}


@router.post("/accept")
async def friend_accept(body: AccIn, u: dict = Depends(current_user)):
    from_uid = await store.accept_request(body.request_id, u["id"])
    if not from_uid:
        return {"ok": False}
    await hub.send(from_uid, {"type": "friend.update",
                             "payload": {"friends": _with_online(await store.list_friends(from_uid))}})
    return {"ok": True, "friends": _with_online(await store.list_friends(u["id"]))}


@router.post("/decline")
async def friend_decline(body: AccIn, u: dict = Depends(current_user)):
    await store.decline_request(body.request_id, u["id"])
    return {"ok": True}


@router.get("")
async def friends(u: dict = Depends(current_user)):
    return _with_online(await store.list_friends(u["id"]))


@router.get("/requests")
async def requests(u: dict = Depends(current_user)):
    return await store.list_pending(u["id"])
