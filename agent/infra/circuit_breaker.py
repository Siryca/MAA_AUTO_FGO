"""循环熔断（PD-13）：连续 N 次卡在同一状态就中止，防死循环。

零框架、纯内存。key = (phase, turn, party_hash)；只要中间有任何一次不同，
计数就清零。战斗回合循环与主线推进都能复用。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Hashable


@dataclass
class CircuitBreaker:
    def __init__(self, threshold: int = 3) -> None:
        if threshold < 1:
            raise ValueError("threshold 必须 ≥ 1")
        self.threshold = threshold
        self._last_key: Hashable | None = None
        self._streak = 0
        self._tripped = False

    @property
    def tripped(self) -> bool:
        return self._tripped

    @property
    def streak(self) -> int:
        return self._streak

    def observe(self, phase: str, turn: int, party_hash: str) -> bool:
        """记一次状态；返回 True 表示应当中止。"""
        key = (phase, turn, party_hash)
        if key == self._last_key:
            self._streak += 1
        else:
            self._last_key = key
            self._streak = 1
        if self._streak >= self.threshold:
            self._tripped = True
        return self._tripped

    def reset(self) -> None:
        self._last_key = None
        self._streak = 0
        self._tripped = False
