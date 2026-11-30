"""大模型定性解读层：基于确定性指标生成不可复现的分析文字。

模型只能看到 collect_metrics 给出的真实指标，prompt 强制约束只能引用
其中已有数字、不得编造。无可用 provider 时返回 None，由上层回退到
纯确定性报告，不阻断流程。
"""
import json
import logging

from app.agent.llm_provider import LLMUnavailable, chat_with_failover
from app.agent.types import Message

logger = logging.getLogger("report.llm")

SYSTEM_PROMPT = """你是机场客流仿真分析助手。用户会给你一份仿真评估指标（JSON），其中所有数字都是权威事实。

你的任务是基于这些指标写一段定性解读，包括：
1. 整体运行状态判断
2. 拥堵点与可能成因
3. 人工通道与自助通道的表现对比
4. 可操作的疏导建议

硬约束：
- 只能引用输入中已经存在的数字，严禁编造或估算任何新数据
- 不得预测未来的具体数值，只能给出方向性判断
- 引用数字时原样使用，不做四舍五入、换算或合并
- 用中文，分小节，语言简洁专业
"""


def _messages(metrics):
    return [
        Message(role="system", content=SYSTEM_PROMPT),
        Message(role="user",
                content="仿真指标如下，请据此解读：\n"
                + json.dumps(metrics, ensure_ascii=False, indent=1)),
    ]


async def generate_insight(metrics, temperature=0.8):
    """返回模型解读文本，provider 不可用或返回空时返回 None。"""
    try:
        resp = await chat_with_failover(
            _messages(metrics), temperature=temperature, timeout=60)
    except LLMUnavailable as exc:
        logger.warning("大模型不可用，跳过模型解读：%s", exc)
        return None
    content = (resp.content or "").strip()
    return content or None
