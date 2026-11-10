"""纯内存的 FrameSource 假实现，用于短间隔识别循环的测试。

只依赖 agent.infra（零框架），不 import maa / cv2，因此系统 Python 也能跑。
"""

from __future__ import annotations

import time

from agent.infra.frame_source import Frame


class FakeFrameSource:
    """按顺序吐出预置帧，最后一帧重复直到停止。

    - `frames=None` 的元素表示截图失败（image 为 None）。
    - `seq` 严格单调，与真实实现一致。
    """

    def __init__(self, frames: list, *, clock=None) -> None:
        self._frames = list(frames)
        self._index = 0
        self._seq = 0
        self._clock = clock or time.monotonic

    @property
    def seq(self) -> int:
        return self._seq

    def capture(self) -> Frame:
        if not self._frames:
            image = None
        else:
            image = self._frames[min(self._index, len(self._frames) - 1)]
        self._index += 1
        self._seq += 1
        return Frame(image=image, ts=self._clock(), seq=self._seq, method="fake")

    def latest(self, max_age: float = 0.5) -> Frame:
        return self.capture()


class ListStopToken:
    """第 n 次 should_stop() 返回 True，用于测试停止响应。"""

    def __init__(self, after: int) -> None:
        self._after = after
        self._calls = 0

    def should_stop(self) -> bool:
        self._calls += 1
        return self._calls > self._after
