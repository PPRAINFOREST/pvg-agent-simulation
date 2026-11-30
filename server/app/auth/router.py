"""鉴权 REST：昵称注册、凭 token 恢复身份。"""
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.auth import users as user_store
from app.auth.security import create_token, decode_token

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    name: str
    shard: str = "zh-CN"


async def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="missing token")
    payload = decode_token(authorization.split(" ", 1)[1])
    if not payload:
        raise HTTPException(status_code=401, detail="invalid token")
    u = await user_store.get_user(payload["sub"])
    if not u:
        raise HTTPException(status_code=401, detail="user not found")
    return u


@router.post("/register")
async def register(body: RegisterIn):
    u = await user_store.create_user(body.name, body.shard)
    return {"token": create_token(u), "user": u}


@router.get("/me")
async def me(u: dict = Depends(current_user)):
    return u


class FruitIn(BaseModel):
    fruit: str


@router.put("/me/fruit")
async def update_fruit(body: FruitIn, u: dict = Depends(current_user)):
    try:
        updated = await user_store.set_fruit(u["id"], body.fruit)
    except ValueError:
        raise HTTPException(status_code=400, detail="unknown fruit skin")
    return updated
