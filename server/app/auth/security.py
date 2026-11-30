"""JWT 签发与校验（python-jose）。"""
import os
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

SECRET = os.getenv("JWT_SECRET", "pvg-dev-secret-change-me")
ALGO = "HS256"
EXPIRE_DAYS = 30


def create_token(user: dict) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=EXPIRE_DAYS)
    payload = {"sub": user["id"], "name": user["name"], "shard": user["shard"], "exp": expire}
    return jwt.encode(payload, SECRET, algorithm=ALGO)


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, SECRET, algorithms=[ALGO])
    except JWTError:
        return None
