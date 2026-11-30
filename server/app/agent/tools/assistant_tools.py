"""助手工具池：仅政策问答主智能体使用，包装 ai 与 venues 模块。

包含知识检索、条件判定、中英翻译、设施查询、准备清单五个工具。
后端 app 内没有独立翻译模块，LocalTranslator 位于 runtime/project 且依赖本地
OPUS-MT 模型和 torch，是同步重模块，因此框架内 translate 走大模型，保持全异步、
不引入重依赖，需要纯离线翻译时再适配 LocalTranslator。
"""
from __future__ import annotations

from app.agent.llm_provider import chat_with_failover
from app.agent.registry import CapabilityRegistry, ToolContext
from app.agent.types import Message
from app.ai import intent_router, knowledge
from app.ai.ragflow_client import ragflow_client
from app.core.config import settings
from app.venues import venue_store

# 各场景的条件与材料清单，条目依据内置知识库文档
CHECKLISTS: dict[str, list[dict]] = {
    "tax_refund": [
        {"key": "tax_form", "label": "退税单"},
        {"key": "passport", "label": "本人护照"},
        {"key": "boarding_pass", "label": "登机牌"},
        {"key": "original_goods", "label": "未使用的原商品"},
        {"key": "minimum_reached", "label": "购物金额达到起退点"},
        {"key": "within_90_days", "label": "90 天内离境"},
    ],
    "sim_card": [
        {"key": "passport", "label": "本人护照"},
    ],
    "entry": [
        {"key": "passport", "label": "有效护照"},
        {"key": "visa_or_visa_free", "label": "有效签证或免签资格"},
        {"key": "arrival_card", "label": "入境卡"},
    ],
}


# ----------------------------------------------------------------------
async def knowledge_search(args: dict, ctx: ToolContext) -> dict:
    question = args["question"]
    use_rag = (
        settings.retriever == "ragflow"
        and bool(settings.ragflow_api_key)
        and intent_router.any_configured()
    )
    if use_rag:
        domain = intent_router.classify(question)
        ids = intent_router.dataset_ids_for(domain)
        page_size = settings.rag_top_k + (2 if domain == "both" else 0)
        chunks = await ragflow_client.retrieve(question, dataset_ids=ids, page_size=page_size)
        return {
            "backend": "ragflow",
            "domain": domain,
            "chunks": [
                {"content": c["content"], "doc": c.get("doc"), "score": c.get("score")}
                for c in chunks
            ],
        }
    lang = args.get("lang", "zh")
    docs = knowledge.retrieve(question, lang, settings.rag_top_k)
    return {
        "backend": "builtin",
        "chunks": [
            {"content": d["body"][lang], "doc": d["title"][lang]} for d in docs
        ],
    }


async def condition_check(args: dict, ctx: ToolContext) -> dict:
    scenario = args["scenario"]
    items = CHECKLISTS.get(scenario)
    if items is None:
        raise ValueError(f"未知场景：{scenario}")
    supplied = args.get("facts", {})
    rows = []
    for item in items:
        value = supplied.get(item["key"])
        if value is None:
            state = "unknown"
        elif bool(value):
            state = "satisfied"
        else:
            state = "missing"
        rows.append({"key": item["key"], "label": item["label"], "state": state})
    ready = all(r["state"] == "satisfied" for r in rows)
    return {"scenario": scenario, "conditions": rows, "ready": ready}


async def translate(args: dict, ctx: ToolContext) -> dict:
    text = args["text"]
    target = args.get("target_language", "en")
    direction = "中译英" if target == "en" else "英译中"
    messages = [
        Message(
            role="system",
            content=f"你是专业翻译，负责{direction}。保留数字、专有名词、时间和地点，"
                    "只输出译文，不添加解释。",
        ),
        Message(role="user", content=text),
    ]
    response = await chat_with_failover(messages, tools=None, temperature=0.2)
    return {
        "source": text,
        "target_language": target,
        "translated": (response.content or "").strip(),
    }


async def find_facility(args: dict, ctx: ToolContext) -> dict:
    terminal = args.get("terminal", "T2")
    floor_id = args.get("floor", "L2")
    category = args.get("category")
    q = args.get("q")
    pois = venue_store.pois("pvg", terminal, floor_id, category, q) or []
    return {
        "terminal": terminal,
        "floor": floor_id,
        "facilities": [
            {
                "id": p["id"],
                "name": p["name"],
                "category": p.get("category"),
                "position": {"x": p.get("x"), "y": p.get("y")},
            }
            for p in pois
        ],
    }


async def prepare_checklist(args: dict, ctx: ToolContext) -> dict:
    scenario = args["scenario"]
    items = CHECKLISTS.get(scenario)
    if items is None:
        raise ValueError(f"未知场景：{scenario}")
    return {
        "scenario": scenario,
        "checklist": [{"key": i["key"], "label": i["label"]} for i in items],
    }


# ----------------------------------------------------------------------
def register_assistant_tools(registry: CapabilityRegistry) -> None:
    registry.register(
        "knowledge_search",
        "检索官方知识库，回答入境流程、退税、流量卡、支付、设施等问题，返回带出处的资料片段。",
        {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "要检索的问题"},
                "lang": {"type": "string", "enum": ["zh", "en"], "description": "语言"},
            },
            "required": ["question"],
        },
        knowledge_search,
    )
    registry.register(
        "condition_check",
        "根据场景和已提供的事实，逐项核对政策条件是否满足，标明满足、缺失或未知。",
        {
            "type": "object",
            "properties": {
                "scenario": {
                    "type": "string",
                    "enum": list(CHECKLISTS.keys()),
                    "description": "业务场景",
                },
                "facts": {
                    "type": "object",
                    "description": "已掌握的事实，键为条件 key，值为是否具备",
                },
            },
            "required": ["scenario"],
        },
        condition_check,
    )
    registry.register(
        "translate",
        "在中文和英文之间翻译文本，保留数字、专有名词、时间和地点。",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "待翻译文本"},
                "target_language": {"type": "string", "enum": ["zh", "en"],
                                    "description": "目标语言"},
            },
            "required": ["text"],
        },
        translate,
    )
    registry.register(
        "find_facility",
        "按名称或类别查询机场设施的楼层、位置等信息。",
        {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "设施名称关键词"},
                "category": {"type": "string", "description": "设施类别"},
                "terminal": {"type": "string", "description": "航站楼"},
                "floor": {"type": "string", "description": "楼层"},
            },
            "required": [],
        },
        find_facility,
    )
    registry.register(
        "prepare_checklist",
        "返回指定场景的入境或办理准备清单。",
        {
            "type": "object",
            "properties": {
                "scenario": {
                    "type": "string",
                    "enum": list(CHECKLISTS.keys()),
                    "description": "业务场景",
                },
            },
            "required": ["scenario"],
        },
        prepare_checklist,
    )
