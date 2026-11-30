"""用户存储：昵称即玩，重名加编号，分配头像色与水果皮肤。"""
import random
import uuid

from sqlalchemy import text

from app.db.database import engine

AVATAR_COLORS = [
    "#0EA5E9", "#22C55E", "#EC4899", "#A855F7", "#F97316",
    "#EAB308", "#14B8A6", "#EF4444", "#3B82F6", "#F43F5E",
]

# 与前端 FruitId 保持一致；新用户随机分配，之后可通过 PUT /me/fruit 更换。
FRUIT_SKINS = ["strawberry", "watermelon", "orange", "grape", "peach", "pineapple"]


def random_fruit() -> str:
    return random.choice(FRUIT_SKINS)


async def create_user(name: str, shard: str) -> dict:
    clean = (name.strip()[:20] or ("Traveler" if shard != "zh-CN" else "旅客"))
    async with engine.begin() as conn:
        cnt = (await conn.execute(
            text("SELECT count(*) FROM users WHERE name = :n AND shard = :s"),
            {"n": clean, "s": shard},
        )).scalar()
        tag = int(cnt) + 1
        uid = "u_" + uuid.uuid4().hex[:12]
        avatar = AVATAR_COLORS[(tag - 1) % len(AVATAR_COLORS)]
        fruit = random_fruit()
        await conn.execute(
            text("""INSERT INTO users (id, name, name_tag, shard, avatar, fruit_skin)
                    VALUES (:id, :n, :tag, :s, :av, :fruit)"""),
            {"id": uid, "n": clean, "tag": tag, "s": shard, "av": avatar, "fruit": fruit},
        )
    return {"id": uid, "name": clean, "name_tag": tag, "shard": shard,
            "avatar": avatar, "fruit_skin": fruit}


async def get_user(uid: str) -> dict | None:
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE users SET last_seen = now() WHERE id = :id"), {"id": uid})
    async with engine.connect() as conn:
        row = (await conn.execute(
            text("SELECT id, name, name_tag, shard, avatar, fruit_skin FROM users WHERE id = :id"),
            {"id": uid},
        )).first()
    if not row:
        return None
    return dict(zip(("id", "name", "name_tag", "shard", "avatar", "fruit_skin"), row))


async def set_fruit(uid: str, fruit: str) -> dict | None:
    if fruit not in FRUIT_SKINS:
        raise ValueError("unknown fruit skin")
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE users SET fruit_skin = :f WHERE id = :id"),
            {"f": fruit, "id": uid},
        )
    return await get_user(uid)
