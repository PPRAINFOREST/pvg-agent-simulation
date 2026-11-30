"""应用设置（从环境变量读取，compose 注入）。"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    database_url: str = "postgresql+asyncpg://pvg:pvgpass@db:5432/pvg"
    redis_url: str = "redis://redis:6379/0"
    debug: bool = True

    # AI / RAG
    retriever: str = "builtin"  # builtin | ragflow
    ragflow_base: str = "http://host.docker.internal:9380"
    ragflow_api_key: str = ""
    ragflow_dataset_ids: str = ""  # 兜底：逗号分隔（未分别配置机场/景点库时使用）
    ragflow_airport_ids: str = ""  # 机场服务库（围栏内），逗号分隔
    ragflow_attractions_ids: str = ""  # 市区景点库（围栏外），逗号分隔
    ragflow_rerank_id: str = ""  # 留空=不启用 rerank；在 RAGFlow 添加 reranker 后填入（如 BAAI/bge-reranker-v2-m3@SILICONFLOW）
    rag_top_k: int = 3
    deepseek_api_key: str = ""
    deepseek_base: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-chat"


settings = Settings()
