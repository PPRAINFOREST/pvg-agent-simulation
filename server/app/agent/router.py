"""动态派生智能体 FastAPI 入口，暴露 /agent/chat。

与现有 /ai/ask 并存，不改动旧接口。主智能体在同一入口既回答政策问题，
又可在需要时动态派生模拟旅客。
"""
from __future__ import annotations

import logging

from fastapi import APIRouter
from pydantic import BaseModel

from app.agent.orchestrator import orchestrator

router = APIRouter(prefix="/agent", tags=["agent"])
logger = logging.getLogger("agent.router")


class AgentChatIn(BaseModel):
    question: str
    session_id: str | None = None


class AgentChatOut(BaseModel):
    answer: str
    status: str
    steps: int
    session_id: str


@router.post("/chat", response_model=AgentChatOut)
async def agent_chat(body: AgentChatIn) -> AgentChatOut:
    import uuid

    result = await orchestrator.chat(body.question)
    return AgentChatOut(
        answer=result["answer"],
        status=result["status"],
        steps=result["steps"],
        session_id=body.session_id or uuid.uuid4().hex[:8],
    )
