"""RAGFlow 检索客户端：调用 POST /api/v1/retrieval（向量 + rerank）。

仅负责"检索"，生成交给 DeepSeek（llm.py）。api 容器经 host.docker.internal
访问发布在宿主的 RAGFlow（9380）。
"""
import httpx

from app.core.config import settings


class RAGFlowClient:
    def __init__(self):
        self.base = settings.ragflow_base.rstrip("/")
        self.key = settings.ragflow_api_key
        self._doc_names: dict[str, str] = {}

    def _dataset_ids(self):
        return [s.strip() for s in settings.ragflow_dataset_ids.split(",") if s.strip()]

    async def _load_doc_names(self, ids):
        """建 document_id -> 文档名 映射，让引用标题可读。"""
        async with httpx.AsyncClient(timeout=30) as client:
            for ds in ids:
                page = 1
                while True:
                    resp = await client.get(
                        f"{self.base}/api/v1/datasets/{ds}/documents",
                        headers={"Authorization": self.key},
                        params={"page": page, "page_size": 100},
                    )
                    docs = resp.json().get("data", {}).get("docs", [])
                    if not docs:
                        break
                    for doc in docs:
                        self._doc_names[doc["id"]] = doc["name"]
                    if len(docs) < 100:
                        break
                    page += 1

    async def retrieve(self, question: str, dataset_ids=None, page_size: int | None = None):
        ids = dataset_ids or self._dataset_ids()
        body = {
            "question": question,
            "dataset_ids": ids,
            "page_size": page_size or settings.rag_top_k,
            "similarity_threshold": 0.05,
            "vector_similarity_weight": 0.7,
            "highlight": False,
        }
        if settings.ragflow_rerank_id:
            body["rerank_id"] = settings.ragflow_rerank_id
            body["rerank_candidates_count"] = 32
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"{self.base}/api/v1/retrieval",
                json=body,
                headers={"Authorization": self.key},
            )
            resp.raise_for_status()
            data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"ragflow retrieval error: {data.get('message')}")

        await self._load_doc_names(ids)
        chunks = data.get("data", {}).get("chunks", [])
        result = []
        for c in chunks:
            doc_id = c.get("document_id") or ""
            result.append({
                "content": c.get("content", ""),
                "doc": self._doc_names.get(doc_id) or c.get("document_name") or doc_id,
                "score": c.get("similarity", 0),
            })
        return result


ragflow_client = RAGFlowClient()
