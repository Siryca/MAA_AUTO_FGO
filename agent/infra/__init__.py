"""基础设施层。零框架依赖，可被纯内存测试直接 import。

禁止在此包内 import maa / PySide6 / onnx（cv2 与 numpy 仅在 imaging.py 放开）。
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
from .page import BattlePhase, BattleResult, Page
from .page_driver import PageDriver
from .paths import AppPaths, reset_paths
from .paths import paths as app_paths
from .stop_token import ManualStop, NeverStop, StopToken
from .timeouts import DEFAULT_TIMEOUTS, Timeouts

__all__ = [
    "AppPaths",
    "BattlePhase",
    "BattleResult",
    "ConfigError",
    "DEFAULT_TIMEOUTS",
    "DeviceError",
    "Frame",
    "FrameSource",
    "MaaAutoError",
    "ManualStop",
    "NeverStop",
    "Page",
    "PageDriver",
    "ResourceError",
    "SafetyStop",
    "SoftStop",
    "StopToken",
    "Stopped",
    "Timeouts",
    "app_paths",
    "reset_paths",
]
