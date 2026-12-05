"""焦点旅客决策契约：决策请求、function calling 工具 schema 与提示词构造。

参考 MiroFish 用封闭枚举约束大模型输出的思路，但把它的 prompt 加 JSON 输出模式
换成 OpenAI function calling，模型只能调用本模块声明的工具、参数受 JSON Schema 约束，
不允许自由文本决策。引擎只接管两类意图分叉：通道选择与差事决策，走路位移仍归规则。

本模块只负责生成 LLM 调用所需的 messages 与 tools，不持有引擎状态，也不发起网络请求，
因此可在同步引擎内直接调用，并被单测稳定复现。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.agent.types import Message, ToolSpec
from app.abm.errands import NEED_NAME_ZH

# 决策类型：通道选择 / 到达层差事 / 空侧差事
KIND_CHANNEL = "channel"
KIND_ARRIVAL_ERRAND = "arrival_errand"
KIND_AIRSIDE_ERRAND = "airside_errand"


@dataclass
class FocusRequest:
    """一个焦点旅客在某个决策点产生的一次模型调用请求。

    decision_seq 取自旅客的单调递增序号，引擎在结果返回时据此识别过期结果。
    payload 是给引擎生效用的本地快照（候选通道等），不发送给模型。
    """
    walker_id: int
    decision_seq: int
    kind: str
    messages: list[Message]
    tools: list[ToolSpec]
    created_tick: int
    payload: dict = field(default_factory=dict)


# ----------------------------------------------------------------------
# 工具 schema
# ----------------------------------------------------------------------
def channel_tool(channel_ids: list[str]) -> ToolSpec:
    """通道选择工具，channel_id 只能取当前分流点的候选服务点。"""
    return ToolSpec(
        name="select_channel",
        description="在分流点从候选通道中选择一条通关通道，只能从给定编号中选择。",
        parameters={
            "type": "object",
            "properties": {
                "channel_id": {
                    "type": "string",
                    "enum": list(channel_ids),
                    "description": "选择的通道编号",
                },
                "reason": {
                    "type": "string",
                    "maxLength": 80,
                    "description": "一句话说明选择理由",
                },
            },
            "required": ["channel_id", "reason"],
        },
    )


def errand_tool(kind: str) -> ToolSpec:
    """差事决策工具，到达层在 errand/leave 间选择，空侧在 errand/wait 间选择。"""
    negative = "leave" if kind == KIND_ARRIVAL_ERRAND else "wait"
    neg_desc = ("leave 表示不办差事、直接离开" if kind == KIND_ARRIVAL_ERRAND
                else "wait 表示暂不办差事、继续候机")
    return ToolSpec(
        name="decide_errand",
        description=("决定是否去办一件差事。选 errand 时必须给出 category，"
                     f"选 {negative} 时不需要 category。"),
        parameters={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["errand", negative],
                    "description": f"errand 表示去办一件差事，{neg_desc}。",
                },
                "category": {
                    "type": "string",
                    "enum": list(NEED_NAME_ZH.keys()),
                    "description": "action 为 errand 时选择要办的差事类别",
                },
                "reason": {
                    "type": "string",
                    "maxLength": 80,
                    "description": "一句话说明决策理由",
                },
            },
            "required": ["action", "reason"],
        },
    )


# ----------------------------------------------------------------------
# 提示词构造
# ----------------------------------------------------------------------
def _system_prompt() -> str:
    return (
        "你是上海浦东国际机场内的一名旅客，正在按真实流程移动。你只能通过调用工具"
        "表达决定，参数必须符合工具要求，不要输出与决策无关的内容。你的资格、排队"
        "和时间信息以下面的情境为准，不要假设看不到的信息。"
    )


def build_channel_request(walker, channels: list[dict], tick: int) -> FocusRequest:
    """构造通道选择请求。channels 项含 id、mode、queue_len、预计等待与资格信息。"""
    persona = walker.persona
    name = persona.name_i18n.get("zh", walker.archetype)
    lines = [f"你现在位于通关分流点，需要选择一条通道。你的身份是{name}。"]
    lines.append("自助通关资格：" + ("有" if persona.ego_eligible else "无"))
    lines.append(f"赶飞机紧迫度：{round(persona.urgency, 2)}（0 到 1，越高越赶时间）")
    lines.append("各通道当前情况：")
    for c in channels:
        mode_name = "自助通关" if c.get("mode") == "ego" else "人工通道"
        lines.append(
            f"- 编号 {c['id']}（{mode_name}）：排队 {c['queue_len']} 人，"
            f"预计等待约 {round(c['wait_sec'])} 秒"
        )
    lines.append("请结合自身资格、各通道排队和紧迫度，调用 select_channel 选择通道。")
    tool = channel_tool([c["id"] for c in channels])
    return FocusRequest(
        walker_id=walker.id,
        decision_seq=walker.decision_seq,
        kind=KIND_CHANNEL,
        messages=[Message(role="system", content=_system_prompt()),
                  Message(role="user", content="\n".join(lines))],
        tools=[tool],
        created_tick=tick,
        payload={"channel_ids": [c["id"] for c in channels]},
    )


def build_errand_request(walker, kind: str, tick: int,
                         candidates: list[dict] | None = None) -> FocusRequest:
    """构造差事决策请求。candidates 给出可选差事的当前需求与预计耗时。"""
    persona = walker.persona
    name = persona.name_i18n.get("zh", walker.archetype)
    scene = ("入境手续已办完，位于行李厅或到达大厅" if kind == KIND_ARRIVAL_ERRAND
             else "已通过出境边检，位于空侧候机厅")
    lines = [f"你是{name}，{scene}。"]
    lines.append(f"离场或登机紧急度：{round(walker.departure, 1)}（100 为必须立刻行动）")
    lines.append("当前各项需求（0 到 1，越高越想办）：")
    for cat, zh in NEED_NAME_ZH.items():
        lines.append(f"- {zh}：{round(walker.needs[cat], 2)}")
    if candidates:
        lines.append("若去办，各候选差事的预计情况：")
        for row in candidates:
            lines.append(
                f"- {NEED_NAME_ZH[row['category']]}：往返约 {row['total_sec']} 秒，"
                f"办完后紧急度约 {row['dep_after']}"
                + ("" if row["time_ok"] else "（时间不够）")
            )
    if kind == KIND_ARRIVAL_ERRAND:
        lines.append("请调用 decide_errand 决定去办一件差事，还是直接离开。")
    else:
        lines.append("请调用 decide_errand 决定去办一件差事，还是继续候机。")
    tool = errand_tool(kind)
    return FocusRequest(
        walker_id=walker.id,
        decision_seq=walker.decision_seq,
        kind=kind,
        messages=[Message(role="system", content=_system_prompt()),
                  Message(role="user", content="\n".join(lines))],
        tools=[tool],
        created_tick=tick,
        payload={},
    )
