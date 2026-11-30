"""好友请求 / 关系存储（Postgres）。"""
import uuid

from sqlalchemy import bindparam, text

from app.db.database import engine


async def create_request(from_uid: str, to_uid: str) -> dict | None:
    if from_uid == to_uid:
        return None
    async with engine.begin() as conn:
        ex = (await conn.execute(text(
            "SELECT id, status FROM friend_requests WHERE "
            "((from_user=:a AND to_user=:b) OR (from_user=:b AND to_user=:a)) "
            "ORDER BY created_at DESC LIMIT 1"),
            {"a": from_uid, "b": to_uid})).first()
        if ex and ex.status in ("pending", "accepted"):
            return {"id": ex[0], "dup": ex.status}
        rid = "fr_" + uuid.uuid4().hex[:10]
        await conn.execute(text(
            "INSERT INTO friend_requests(id, from_user, to_user, status) "
            "VALUES(:id, :a, :b, 'pending')"),
            {"id": rid, "a": from_uid, "b": to_uid})
    return {"id": rid, "dup": None}


async def _set_status(rid: str, uid: str, status: str) -> str | None:
    async with engine.begin() as conn:
        row = (await conn.execute(text(
            "SELECT from_user, to_user, status FROM friend_requests WHERE id=:id"),
            {"id": rid})).first()
        if not row or row.to_user != uid or row.status != "pending":
            return None
        await conn.execute(text("UPDATE friend_requests SET status=:s WHERE id=:id"),
                           {"s": status, "id": rid})
        return row.from_user


async def accept_request(rid: str, uid: str) -> str | None:
    return await _set_status(rid, uid, "accepted")


async def decline_request(rid: str, uid: str) -> str | None:
    return await _set_status(rid, uid, "declined")


async def list_friends(uid: str) -> list:
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT from_user, to_user FROM friend_requests WHERE status='accepted' "
            "AND (from_user=:u OR to_user=:u)"), {"u": uid})).all()
        ids = [(b if a == uid else a) for a, b in rows]
        if not ids:
            return []
        stmt = text("SELECT id, name, avatar, fruit_skin, shard FROM users WHERE id IN :ids").bindparams(
            bindparam("ids", expanding=True))
        urows = (await conn.execute(stmt, {"ids": ids})).all()
        return [{"id": r.id, "name": r.name, "avatar": r.avatar,
                 "fruit": r.fruit_skin or "strawberry", "shard": r.shard} for r in urows]


async def list_pending(uid: str) -> list:
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT fr.id, fr.from_user, u.name, u.avatar, u.fruit_skin FROM friend_requests fr "
            "JOIN users u ON u.id=fr.from_user WHERE fr.to_user=:u AND fr.status='pending'"),
            {"u": uid})).all()
        return [{"request_id": r.id,
                 "from": {"id": r.from_user, "name": r.name, "avatar": r.avatar,
                          "fruit": r.fruit_skin or "strawberry"}} for r in rows]
