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

    # 焦点旅客运行时大模型（参考 MiroFish 思路，实时场景改造）
    enable_focus_llm: bool = True       # 测试环境关闭走纯规则，正式环境开启
    focus_count: int = 10               # 每层常驻焦点目标数
    focus_semaphore: int = 8            # 在飞模型请求并发上限（对齐 ChatECNU 额度）
    focus_timeout: float = 8.0          # 单次调用超时秒数，超时回退规则

    # ChatECNU（OpenAI 兼容，校内免费额度）
    chatecnu_api_key: str = ""
    chatecnu_base: str = "https://chat.ecnu.edu.cn/open/api/v1"
    chatecnu_plus_model: str = "ecnu-plus"
    chatecnu_max_model: str = "ecnu-max"


settings = Settings()
