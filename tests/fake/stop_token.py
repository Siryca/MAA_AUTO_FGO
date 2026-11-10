"""可控停止令牌 fake（PD-1 / M1-5 用）。

零框架：只依赖标准库，不 import maa / cv2 / PySide6。
"""

from __future__ import annotations


class TimedStopToken:
    """调用 should_stop 达到 `stop_after` 次后开始报停止。

    用调用次数而不是真实时钟，让「任意时刻点停止 ≤1 s 退出」变成可重跑的
    纯内存断言（PD-1）。
    """

    def __init__(self, stop_after: int = 1) -> None:
        self._stop_after = stop_after
        self._calls = 0
        self._forced = False

    @property
    def calls(self) -> int:
        return self._calls

    def stop(self) -> None:
        self._forced = True

    def should_stop(self) -> bool:
        self._calls += 1
        return self._forced or self._calls >= self._stop_after
