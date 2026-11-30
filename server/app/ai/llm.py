"""调用 DeepSeek（OpenAI 兼容）基于检索上下文生成答案。"""
import httpx

from app.core.config import settings

SYSTEM_PROMPT = {
    "zh": (
        "你是上海浦东机场的入境服务助手。只能依据下面提供的资料回答，"
        "简洁、口语化、分点清晰；资料里没有的内容就明确说不确定，"
        "并建议旅客到「综合服务点」咨询。绝对不要编造地点、时间或政策。"
    ),
    "en": (
        "You are an arrival assistant at Shanghai Pudong Airport. Answer only from "
        "the provided context, concisely and in a friendly tone. If the context does "
        "not cover it, say so and suggest the Airport Service Kiosk. Never invent "
        "locations, opening hours or policies."
    ),
}


async def generate(question: str, contexts: list[dict], lang: str) -> str:
    context = "\n\n".join(f"[{i + 1}] {c['content']}" for i, c in enumerate(contexts))
    payload = {
        "model": settings.deepseek_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT[lang]},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
        ],
        "temperature": 0.2,
        "max_tokens": 600,
    }
    async with httpx.AsyncClient(timeout=90) as client:
        resp = await client.post(
            f"{settings.deepseek_base}/chat/completions",
            headers={"Authorization": f"Bearer {settings.deepseek_api_key}"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
    return data["choices"][0]["message"]["content"].strip()
