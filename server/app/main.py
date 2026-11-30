"""PVG 在场社交地图后端（FastAPI）。

B0：健康检查（Redis / PostGIS）。
B1：场所只读接口 + PostGIS 空间表 seed 与空间检索。
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.db.init_db import init as init_db
from app.auth.router import router as auth_router
from app.realtime.env_service import env_service
from app.realtime.hub import hub
from app.realtime.ws_router import router as ws_router
from app.ai.router import router as ai_router
from app.agent.router import router as agent_router
from app.join.router import router as join_router
from app.friends.router import router as friends_router
from app.spatial.router import router as spatial_router
from app.venues.router import router as venues_router
from app.report.router import router as report_router

DATABASE_URL = settings.database_url
REDIS_URL = settings.redis_url


@asynccontextmanager
async def lifespan(app: FastAPI):
    import asyncio
    try:
        n = await init_db()
        print("[startup] seeded pois:", n)
    except Exception as exc:  # noqa: BLE001
        print("[startup] seed failed:", exc)
    await hub.start()
    env_task = asyncio.create_task(env_service.run())
    yield
    env_task.cancel()


app = FastAPI(title="PVG Social Map API", version="0.1.0", lifespan=lifespan)

# CORS：内网演示。JWT 走 Authorization 头、不依赖 cookie，允许任意来源（本地各端口 + Capacitor）。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
engine = create_async_engine(DATABASE_URL, future=True)

app.include_router(auth_router)
app.include_router(venues_router)
app.include_router(spatial_router)
app.include_router(ws_router)
app.include_router(ai_router)
app.include_router(agent_router)
app.include_router(join_router)
app.include_router(friends_router)
app.include_router(report_router)


@app.get("/health")
async def health():
    checks = {"api": "ok", "redis": "unknown", "postgis": "unknown"}
    try:
        await redis_client.ping()
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["redis"] = "error: %s" % exc
    try:
        async with engine.connect() as conn:
            row = (await conn.execute(text("SELECT postgis_version()"))).scalar()
        ver = str(row).split()[0] if row else ""
        checks["postgis"] = "ok (%s)" % ver if ver else "ok"
    except Exception as exc:  # noqa: BLE001
        checks["postgis"] = "error: %s" % exc
    healthy = checks["redis"] == "ok" and checks["postgis"].startswith("ok")
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ok" if healthy else "degraded", "checks": checks},
    )


@app.get("/")
async def root():
    return {"name": "PVG Social Map API", "docs": "/docs", "health": "/health"}
