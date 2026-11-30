"""AI 问答接口，对齐技术方案 8.6。

retriever=ragflow 且配置了 RAGFlow 时：RAGFlow 检索（含 rerank）→ DeepSeek 生成。
否则走内置知识库（knowledge.py，关键词检索 + 直接拼接）。
RAGFlow 路径失败时明确返回 502，不偷偷降级到内置答案。
"""
import logging
import uuid

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.ai import intent_router, knowledge, llm
from app.ai.ragflow_client import ragflow_client
from app.core.config import settings

router = APIRouter(prefix="/ai", tags=["ai"])
logger = logging.getLogger("ai")


class AskIn(BaseModel):
    question: str
    shard: str = "zh-CN"
    terminal: str | None = None
    floor: str | None = None
    session_id: str | None = None


def _build_action(cat: str | None):
    if cat == "sim":
        from app.realtime.env_service import env_service
        queues = env_service._queue_payload(env_service.engine.queue_lengths())  # noqa: SLF001
        qp = next((q for q in queues if q["service_point_id"] == "sim-kiosk"), None)
        return {
            "type": "poi", "poi_id": "sim-kiosk", "floor": "T2-L2",
            "queue": {"p50_sec": qp["p50"] if qp else 0, "p90_sec": qp["p90"] if qp else 0},
        }
    if cat == "tax":
        return {"type": "poi", "poi_id": "tax-refund", "floor": "T2-L2"}
    return None


def _disclaimer(lang: str):
    return "（以现场公告为准）" if lang == "zh" else " (subject to on-site notice)."


@router.post("/ask")
async def ask(body: AskIn):
    lang = "en" if body.shard.startswith("en") else "zh"
    cat = knowledge.intent(body.question)
    domain = intent_router.classify(body.question)
    use_rag = (
        settings.retriever == "ragflow"
        and bool(settings.ragflow_api_key)
        and intent_router.any_configured()
    )

    if use_rag:
        ids = intent_router.dataset_ids_for(domain)
        page_size = settings.rag_top_k + (2 if domain == "both" else 0)
        try:
            chunks = await ragflow_client.retrieve(
                body.question, dataset_ids=ids, page_size=page_size
            )
            if not chunks:
                answer = (
                    "抱歉，我暂时没有相关信息，建议到「综合服务点」咨询。"
                    if lang == "zh"
                    else "Sorry, I don't have that information yet — please ask at the Airport Service Kiosk."
                ) + _disclaimer(lang)
                citations = []
            else:
                answer = (await llm.generate(body.question, chunks, lang)) + _disclaimer(lang)
                citations = [
                    {"title": c["doc"] or "PVG knowledge", "snippet": c["content"][:120]}
                    for c in chunks
                ]
        except Exception as exc:  # 明确失败，不伪造
            logger.exception("ragflow ask failed: %s", exc)
            return JSONResponse(status_code=502, content={"detail": "AI service unavailable"})
    else:
        docs = knowledge.retrieve(body.question, lang)
        answer = "\n\n".join(d["body"][lang] for d in docs) + _disclaimer(lang)
        citations = [
            {"title": d["title"][lang], "snippet": d["body"][lang][:120]} for d in docs
        ]

    return {
        "answer": answer,
        "citations": citations,
        "action": _build_action(cat),
        "session_id": body.session_id or uuid.uuid4().hex[:8],
    }
