"""StopToken 协议：让"能否停止"变成可注入的依赖。

MaaFW 的 tasker.stopping 在真机上用，测试里用 fake 控制。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class StopToken(Protocol):
    def should_stop(self) -> bool:
        """为 True 时调用方必须尽快退出，不再发起新的动作。"""
        ...


class NeverStop:
    """永不停止。用于脚本化与非交互场景。"""

    def should_stop(self) -> bool:
        return False


class ManualStop:
    """测试与 GUI 共用的手动开关。"""

    def __init__(self, stopped: bool = False) -> None:
        self._stopped = stopped

    def stop(self) -> None:
        self._stopped = True

    def reset(self) -> None:
        self._stopped = False

    def should_stop(self) -> bool:
        return self._stopped
