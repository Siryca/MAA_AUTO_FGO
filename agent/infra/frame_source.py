"""FrameSource 协议：截图的唯一持有者。

设计要点（见 ADR-003 与 test-strategy）：
- 只允许一个线程调 controller 截图，其余模块订阅缓存帧，避免原生对象并发调用。
- 缓存帧带 (ts, seq, method)，用于 stale 判定。
- stale 的判据**不是像素没变**（加载页可以合法静止），而是 seq 不增长或 ts 过期。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class Frame:
    image: Any
    """原始画面。numpy ndarray 或 None（截图失败）。"""

    ts: float
    """采集时刻（time.monotonic）。"""

    seq: int
    """采集序号，严格单调递增。"""

    method: str
    """实际使用的截图方法名，如 EmulatorExtras / RawWithGzip / Encode。"""

    @property
    def age(self) -> float:
        return time.monotonic() - self.ts

    def is_stale(self, *, max_age: float, seq_gap: float, seq_since: float) -> tuple[bool, str]:
        """返回 (是否过期, 原因)。seq_since 为"seq 未增长的持续时长"。"""
        if self.image is None:
            return True, "截图失败（image 为空）"
        if self.age > max_age:
            return True, f"帧年龄 {self.age:.2f}s 超过 {max_age}s"
        if seq_since > seq_gap:
            return True, f"seq 已 {seq_since:.1f}s 未增长"
        return False, ""


@runtime_checkable
class FrameSource(Protocol):
    def latest(self, max_age: float = 0.5) -> Frame:
        """取最近一帧。超过 max_age 时由实现决定是否重截。"""
        ...

    def capture(self) -> Frame:
        """强制重新截图。只有内部与自检使用。"""
        ...
