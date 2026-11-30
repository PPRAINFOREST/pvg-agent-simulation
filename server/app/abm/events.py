"""旅客行为事件日志（JSONL）。

真机默认只在内存保留最近 keep 条（供指标/调试，不压垮内存）；
离线沙盘或统计时给 path，逐条落 JSONL 文件，供公平性审计与等待分布分析。
事件类型：spawn / reach_decision / choose_channel / enqueue / jockey / service_complete / exit。
"""
from __future__ import annotations

import json
import time
from collections import deque


class EventLogger:
    def __init__(self, path: str | None = None, keep: int = 4000):
        self.path = path
        self.keep = keep
        self.buf: deque[dict] = deque(maxlen=keep)
        self.tick = 0
        self._fh = None
        if path:
            self._fh = open(path, "a", encoding="utf-8")

    def set_tick(self, tick: int) -> None:
        self.tick = tick

    def log(self, event_type: str, **fields) -> None:
        rec = {"ts": round(time.time(), 3), "tick": self.tick, "type": event_type}
        rec.update(fields)
        self.buf.append(rec)
        if self._fh is not None:
            self._fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self._fh.flush()

    def records(self) -> list[dict]:
        return list(self.buf)

    def close(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
