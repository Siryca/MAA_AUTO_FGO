"""基础设施层。零框架依赖，可被纯内存测试直接 import。

禁止在此包内 import maa / PySide6 / onnx（cv2 与 numpy 仅在 imaging.py 放开）。

对外导出的是各业务层真正在用的基础设施：
- ``errors``：统一异常（配置 / 设备 / 资源 / 安全停止 / 软停 / 停止）；
- ``frame_source``：帧数据结构（``Frame``）与只取最近一帧的协议（``FrameSource``）；
- ``stop_token``：协作式停止令牌（``StopToken`` / ``ManualStop`` / ``NeverStop``）；
- ``paths``：安装目录 / 用户数据目录解析（``AppPaths`` / ``paths`` / ``reset_paths``）。

（历史上的 ``page`` / ``page_driver`` / ``timeouts`` / ``circuit_breaker`` 属于
主线推进 M3 的脚手架，生产代码从未使用，已在 0.13.0 删除。）
"""

from .errors import (
    ConfigError,
    DeviceError,
    MaaAutoError,
    ResourceError,
    SafetyStop,
    SoftStop,
    Stopped,
)
from .frame_source import Frame, FrameSource
from .paths import AppPaths, reset_paths
from .paths import paths as app_paths
from .stop_token import ManualStop, NeverStop, StopToken

__all__ = [
    "AppPaths",
    "ConfigError",
    "DeviceError",
    "Frame",
    "FrameSource",
    "MaaAutoError",
    "ManualStop",
    "NeverStop",
    "ResourceError",
    "SafetyStop",
    "SoftStop",
    "StopToken",
    "Stopped",
    "app_paths",
    "reset_paths",
]