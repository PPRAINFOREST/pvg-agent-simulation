"""内置小型知识库（退税 / 流量卡，中英）+ 轻量检索。

Retriever 端口对齐 RAGFlow：未来用 RAGFlowRetriever 实现同协议即可切换，
真 RAGFlow 在 compose 中以单独 profile 提供。演示内容以现场公告为准。
"""
from typing import Protocol

DOCS = [
    {
        "id": "sim-location", "cat": "sim",
        "keywords": {
            "zh": ["流量卡", "电话卡", "手机卡", "sim", "esim", "上网", "网络", "wifi", "随身", "卡"],
            "en": ["sim", "esim", "data", "internet", "wifi", "phone", "card", "mobile", "hotspot"],
        },
        "title": {"zh": "在哪里办流量卡 / eSIM", "en": "Where to get a SIM / eSIM"},
        "body": {
            "zh": "机场「综合服务点（流量卡 / eSIM）」可办理本地手机卡、eSIM 与随身 Wi‑Fi，出示护照即可，24 小时营业。"
                  "位置：T2 国际到达 L2，9 号门附近（综合服务点）与 2A 出口各有一处。",
            "en": "You can buy a local SIM, eSIM or pocket Wi‑Fi at the Airport Service Kiosk (SIM / eSIM), open 24h — just show your passport. "
                  "On T2 International Arrivals L2: one kiosk near Gate 9, another by Exit 2A.",
        },
    },
    {
        "id": "sim-esim-how", "cat": "sim",
        "keywords": {
            "zh": ["esim", "安装", "扫码", "开通", "实体卡", "怎么用"],
            "en": ["esim", "install", "scan", "activate", "physical", "how"],
        },
        "title": {"zh": "eSIM 怎么开通", "en": "How to activate an eSIM"},
        "body": {
            "zh": "手机支持 eSIM 时，在服务点扫码即可自助开通，无需实体卡；不支持 eSIM 的机型可领取实体 SIM，工作人员会协助安装。",
            "en": "If your phone supports eSIM, scan the QR code at the kiosk to activate instantly — no physical card needed. "
                  "Otherwise pick up a physical SIM and staff will help you install it.",
        },
    },
    {
        "id": "tax-overview", "cat": "tax",
        "keywords": {
            "zh": ["退税", "离境退税", "税", "refund", "tax", "退钱"],
            "en": ["tax", "refund", "vat", "claim", "duty", "money back"],
        },
        "title": {"zh": "离境退税怎么办", "en": "How to claim a tax refund"},
        "body": {
            "zh": "境外旅客在退税商店购物并达到起退点、90 天内离境，可在机场退税点办理增值税退税，需出示退税单、护照、登机牌与原商品。"
                  "位置：T2 国际到达 L2「退税咨询」。具体退税率与起退点以现场公告为准。",
            "en": "Overseas visitors who bought goods at tax-free shops (above the minimum) and leave within 90 days can claim a VAT refund at the airport refund counter — "
                  "bring your tax-free form, passport, boarding pass and the unused goods. On T2 Intl Arrivals L2 at the Tax Refund desk. Rates follow the on-site notice.",
        },
    },
    {
        "id": "tax-method", "cat": "tax",
        "keywords": {
            "zh": ["现金", "银行卡", "到账", "支付", "多久", "退税率", "手续费"],
            "en": ["cash", "card", "credit", "payment", "how long", "rate", "fee"],
        },
        "title": {"zh": "退税方式与到账", "en": "Refund methods and timing"},
        "body": {
            "zh": "可选择现金、银行卡或第三方支付退税，到账时间不同；退税率与手续费以退税点说明为准，建议预留充足办理时间。",
            "en": "You can choose cash, bank card or third-party payment; processing times differ. Rates and fees follow the refund desk notice — please allow enough time.",
        },
    },
]


def intent(question: str) -> str | None:
    q = question.lower()
    if any(k in q for k in ["sim", "esim", "data", "internet", "wifi", "hotspot", "流量", "上网", "电话卡", "手机卡", "随身"]):
        return "sim"
    if any(k in q for k in ["tax", "refund", "vat", "duty", "退税"]):
        return "tax"
    return None


def retrieve(question: str, lang: str, top_k: int = 2):
    q = question.lower()
    scored = []
    for d in DOCS:
        score = sum(1 for k in d["keywords"][lang] if k.lower() in q)
        scored.append((score, d))
    scored.sort(key=lambda x: -x[0])
    top = [d for s, d in scored[:top_k] if s > 0]
    return top or [DOCS[0]]


class Retriever(Protocol):
    def retrieve(self, question: str, lang: str, top_k: int = 2): ...


# 当前使用内置检索；未来 RAGFlowRetriever 实现同协议。
retriever = retrieve
