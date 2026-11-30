"""意图路由：把问题分到机场服务库 / 市区景点库。

两库物理隔离，避免“哪退税 / 附近哪买卡”误召回围栏外景点。
- airport：围栏内流程与设施（退税、SIM、Wi-Fi、支付、海关、中转、机场设施）
- attractions：围栏外市区景点
- both：意图不明，两库并检，由 rerank + LLM 区分（文档已标注围栏内/外）
"""
from __future__ import annotations

from app.core.config import settings

AIRPORT = {
    "zh": ["退税", "流量卡", "电话卡", "手机卡", "上网卡", "sim", "esim", "wifi", "无线网", "无线网络",
           "网络", "支付", "支付宝", "微信", "云闪付", "数字人民币", "换汇", "兑换", "外汇", "银行",
           "atm", "取现", "现金", "登机", "登机口", "行李", "海关", "边检", "入境卡", "中转", "转机",
           "值机", "安检", "候机", "贵宾", "休息室", "淋浴", "母婴", "医疗", "急救", "洗手间", "厕所",
           "卫生间", "充电", "餐厅", "吃饭", "吃的", "咖啡", "免税", "机场", "航站楼", "卫星厅", "航班",
           "问讯", "寄存", "打包", "失物", "吸烟", "轮椅", "特殊旅客", "接送"],
    "en": ["refund", "tax", "vat", "sim", "esim", "wifi", "internet", "network", "payment", "pay",
           "alipay", "wechat", "weixin", "unionpay", "e-cny", "exchange", "currency", "bank", "atm",
           "cash", "withdraw", "boarding", "gate", "baggage", "luggage", "customs", "immigration",
           "arrival card", "transfer", "transit", "check-in", "check in", "security", "lounge", "shower",
           "restroom", "toilet", "charge", "charging", "restaurant", "eat", "food", "coffee",
           "duty free", "airport", "terminal", "satellite", "flight", "information desk",
           "luggage storage", "smoking", "wheelchair"],
}

ATTRACT = {
    "zh": ["景点", "好玩", "游玩", "游览", "旅游", "观光", "打卡", "市区", "城里", "外滩", "豫园",
           "迪士尼", "迪斯尼", "东方明珠", "明珠", "古镇", "博物馆", "科技馆", "美术馆", "水族馆",
           "海洋馆", "野生动物园", "动物园", "植物园", "城隍庙", "南京路", "淮海路", "新天地",
           "静安寺", "龙华寺", "七宝", "朱家角", "枫泾", "地标", "公园", "寺", "庙", "园林", "老街",
           "景点推荐", "去哪里玩", "有什么玩"],
    "en": ["sightsee", "sightseeing", "attraction", "attractions", "tourist", "tour", "visit",
           "visiting", "city", "things to do", "where can i go", "bund", "yuyuan", "yu garden",
           "disney", "disneyland", "oriental pearl", "museum", "science and technology", "art museum",
           "aquarium", "zoo", "botanical", "garden", "old town", "temple", "nanjing road", "xintiandi",
           "jing'an", "longhua", "qibao", "zhujiajiao", "landmark", "park", "what to do",
           "places to see", "day trip", "downtown"],
}

# 场所限定词：出现且机场意图不弱时，以机场内为准
INSIDE_HINT = ["机场内", "机场里", "航站楼里", "这边", "附近", "inside the airport", "at the airport",
               "nearby", "around here", "in the terminal"]


def _hits(q: str, words) -> int:
    return sum(1 for w in words if w in q)


def classify(question: str) -> str:
    q = question.lower()
    a = _hits(q, AIRPORT["zh"]) + _hits(q, AIRPORT["en"])
    s = _hits(q, ATTRACT["zh"]) + _hits(q, ATTRACT["en"])
    inside = any(h in q for h in INSIDE_HINT)
    if inside and a >= s:
        return "airport"
    if s > 0 and a == 0:
        return "attractions"
    if a > 0 and s == 0:
        return "airport"
    if a > s:
        return "airport"
    if s > a:
        return "attractions"
    return "both"


def _split(s: str):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def dataset_ids_for(domain: str):
    airport = _split(settings.ragflow_airport_ids)
    attract = _split(settings.ragflow_attractions_ids)
    fallback = _split(settings.ragflow_dataset_ids)
    if domain == "airport":
        return airport or fallback
    if domain == "attractions":
        return attract  # 未建景点库则为空，不混入机场库
    ids = list(dict.fromkeys((airport or fallback) + attract))
    return ids or fallback


def any_configured() -> bool:
    return bool(dataset_ids_for("both"))
