"""把 MaaDevice 包成 FrameSource：唯一持有截图权，维护 seq 与时间戳。

设计要点：
- 每次 capture 递增 seq，seq 严格单调。stale 判定靠 seq/ts，不靠像素比对。
- latest() 在缓存过期时才会重截，供预览/编辑器订阅，避免和识别循环抢截图。
- 所有调用方共享同一个实例；不要让预览、编辑器各自持有 controller。
"""

from __future__ import annotations

import threading
import time

from agent.device.controller import MaaDevice
from agent.infra.errors import DeviceError
from agent.infra.frame_source import Frame
from agent.infra.logging import get_logger

log = get_logger("frame_source")


class DeviceFrameSource:
    def __init__(self, device: MaaDevice) -> None:
        self._device = device
        self._lock = threading.Lock()
        self._seq = 0
        self._last: Frame | None = None

    @property
    def seq(self) -> int:
        return self._seq

    def capture(self) -> Frame:
        with self._lock:
            self._seq += 1
            seq = self._seq
            try:
                image = self._device.screencap()
            except DeviceError as exc:
                log.warning("截图失败 seq=%s: %s", seq, exc)
                image = None
            frame = Frame(image=image, ts=time.monotonic(), seq=seq, method=_method_name(self._device))
            self._last = frame
            return frame

    def latest(self, max_age: float = 0.5) -> Frame:
        last = self._last
        if last is not None and last.image is not None and last.age <= max_age:
            return last
        return self.capture()


def _method_name(device: MaaDevice) -> str:
    """尽力给出实际使用的截图方法，用于日志与阈值标定的维度区分。"""
    controller = getattr(device, "_controller", None)
    name = getattr(controller, "screencap_method", None)
    if isinstance(name, str) and name:
        return name
    return "unknown"
