"""异常类型。SafetyStop 与 SoftStop 是两档停止的唯一表达。"""

from __future__ import annotations


class MaaAutoError(Exception):
    """所有自定义异常的基类。"""


class ConfigError(MaaAutoError):
    """配置缺失或非法。"""


class DeviceError(MaaAutoError):
    """设备连接失败或掉线。"""


class ResourceError(MaaAutoError):
    """资源加载失败、模板缺失、schema 不匹配。"""


class SafetyStop(MaaAutoError):
    """硬停：命中危险区域或不可逆操作。

    触发后必须人工确认并重启任务，**不提供继续**。
    见 docs/adr/ADR-003-安全停止两档.md
    """

    def __init__(self, reason: str, *, template: str | None = None) -> None:
        self.reason = reason
        self.template = template
        super().__init__(f"SafetyStop: {reason}" + (f" [{template}]" if template else ""))


class SoftStop(MaaAutoError):
    """软停：不可识别但无不可逆风险，用户处理后可继续。"""

    def __init__(self, reason: str, *, screenshot: str | None = None) -> None:
        self.reason = reason
        self.screenshot = screenshot
        super().__init__(f"SoftStop: {reason}")


class Stopped(MaaAutoError):
    """用户主动停止（StopToken 触发）。属于正常退出，不是错误。"""
