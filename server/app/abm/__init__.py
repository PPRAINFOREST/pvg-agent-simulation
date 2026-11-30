"""旅客行为决策核心（ABM）。

纯 Python、只依赖标准库，不碰网络 / WebSocket / 数据库。
- personas.py：人格卡与个体抽样（含标定配置加载）
- decision.py：资格判定、JSQ 推荐、多重 logit 选道、换队（jockeying）
- events.py：JSONL 事件日志
SimEngine（真机）与未来 rl/ 训练环境都调用本包，保证"同一套旅客"。
"""
from app.abm.personas import Persona, PersonaFactory
from app.abm.decision import (
    expected_wait_sec,
    jsq_recommend,
    choose_channel,
    choose_channel_explained,
    choose_initial_lane,
    maybe_jockey,
)
from app.abm.events import EventLogger

__all__ = [
    "Persona",
    "PersonaFactory",
    "expected_wait_sec",
    "jsq_recommend",
    "choose_channel",
    "choose_channel_explained",
    "choose_initial_lane",
    "maybe_jockey",
    "EventLogger",
]
