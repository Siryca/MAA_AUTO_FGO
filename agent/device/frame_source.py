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
    """``FrameSource`` 的真实实现：包住 MaaDevice.screencap，维护 seq 与时间戳。

    - ``capture()``：强制重截一帧（seq 自增；截图失败不抛异常，image=None 交给 ``Frame.is_stale``）；
    - ``latest(max_age)``：缓存帧还新鲜就直接复用，避免预览/识别循环重复抢截图；
    - 线程安全：单锁保护 seq 与最近一帧。
    """

    def __init__(self, device: MaaDevice) -> None:
        """绑定设备；seq 从 0 起，最近一帧初始为空。"""
        self._device = device
        self._lock = threading.Lock()
        self._seq = 0
        self._last: Frame | None = None

    @property
    def seq(self) -> int:
        """已采集的帧序号（严格单调递增）。"""
        return self._seq

    def capture(self) -> Frame:
        """强制重新截图一次并记录为最新帧（设备断开时 image=None，不抛异常）。"""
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
        """取最近一帧：缓存仍新鲜（age ≤ max_age）就复用，否则重新 capture。"""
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
