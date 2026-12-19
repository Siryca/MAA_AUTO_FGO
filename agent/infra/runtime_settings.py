"""运行期用户设置（跨任务复用，GUI 可改）。

目前包含：

- ``friend_request``：战斗结束后的好友申请怎么处理。
  - ``reject``（默认）：点「结束」，不发申请；
  - ``apply``：点「申请好友」。
- ``update_channel``：资源热更通道。
  - ``stable``（默认）：稳定版，服务端按 rollout 比例灰度；
  - ``canary``：灰度版，优先接收新数据。
- ``region``：区服资源包（全任务统一）。
  - ``cn``（默认）：国服，base + cn；
  - ``jp``：日服，base + jp；
  - ``base``：仅 base，不加载区服覆盖。

为什么单独存 JSON 而不是塞进 ``servant_skills.json``：
前者是「界面行为」，后者是「战斗配置」，生命周期和 GUI 位置都不同。
文件放用户数据目录 ``config/runtime.json``，安装目录保持只读。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

FRIEND_REQUEST_REJECT = "reject"
FRIEND_REQUEST_APPLY = "apply"
FRIEND_REQUEST_CHOICES: tuple[str, ...] = (FRIEND_REQUEST_REJECT, FRIEND_REQUEST_APPLY)
FRIEND_REQUEST_LABELS = {
    FRIEND_REQUEST_REJECT: "自动拒绝（点「结束」）",
    FRIEND_REQUEST_APPLY: "自动申请（点「申请好友」）",
}
DEFAULT_FRIEND_REQUEST = FRIEND_REQUEST_REJECT

UPDATE_CHANNEL_STABLE = "stable"
UPDATE_CHANNEL_CANARY = "canary"
UPDATE_CHANNEL_CHOICES: tuple[str, ...] = (UPDATE_CHANNEL_STABLE, UPDATE_CHANNEL_CANARY)
UPDATE_CHANNEL_LABELS = {
    UPDATE_CHANNEL_STABLE: "稳定版（按灰度比例接收）",
    UPDATE_CHANNEL_CANARY: "灰度版（优先接收新数据）",
}
DEFAULT_UPDATE_CHANNEL = UPDATE_CHANNEL_STABLE

REGION_CN = "cn"
REGION_JP = "jp"
REGION_BASE = "base"
REGION_CHOICES: tuple[str, ...] = (REGION_CN, REGION_JP, REGION_BASE)
REGION_LABELS = {
    REGION_CN: "国服（base + cn）",
    REGION_JP: "日服（base + jp）",
    REGION_BASE: "仅 base",
}
DEFAULT_REGION = REGION_CN

SCHEMA_VERSION = 1


def _default_path() -> Path:
    from agent.infra.paths import paths  # noqa: PLC0415

    return paths().config / "runtime.json"


@dataclass
class RuntimeSettings:
    """可持久化的运行期设置。"""

    friend_request: str = DEFAULT_FRIEND_REQUEST
    update_channel: str = DEFAULT_UPDATE_CHANNEL
    region: str = DEFAULT_REGION
    schema_version: int = SCHEMA_VERSION

    def normalized(self) -> "RuntimeSettings":
        """非法值回落到默认，保证收尾/更新不会因为配置写坏而乱点。"""
        friend = self.friend_request
        if friend not in FRIEND_REQUEST_CHOICES:
            friend = DEFAULT_FRIEND_REQUEST
        channel = self.update_channel
        if channel not in UPDATE_CHANNEL_CHOICES:
            channel = DEFAULT_UPDATE_CHANNEL
        region = self.region
        if region not in REGION_CHOICES:
            region = DEFAULT_REGION
        return RuntimeSettings(
            friend_request=friend,
            update_channel=channel,
            region=region,
            schema_version=SCHEMA_VERSION,
        )


class RuntimeSettingsStore:
    """读写 ``config/runtime.json``；文件不存在时使用默认值。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or _default_path()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> RuntimeSettings:
        if not self._path.exists():
            return RuntimeSettings()
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return RuntimeSettings()
        if not isinstance(raw, dict):
            return RuntimeSettings()
        return RuntimeSettings(
            friend_request=str(raw.get("friend_request", DEFAULT_FRIEND_REQUEST)),
            update_channel=str(raw.get("update_channel", DEFAULT_UPDATE_CHANNEL)),
            region=str(raw.get("region", DEFAULT_REGION)),
        ).normalized()

    def save(self, settings: RuntimeSettings) -> None:
        settings = settings.normalized()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(asdict(settings), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def set_friend_request(self, value: str) -> RuntimeSettings:
        current = self.load()
        settings = RuntimeSettings(
            friend_request=value,
            update_channel=current.update_channel,
            region=current.region,
        ).normalized()
        self.save(settings)
        return settings

    def set_update_channel(self, value: str) -> RuntimeSettings:
        current = self.load()
        settings = RuntimeSettings(
            friend_request=current.friend_request,
            update_channel=value,
            region=current.region,
        ).normalized()
        self.save(settings)
        return settings

    def set_region(self, value: str) -> RuntimeSettings:
        current = self.load()
        settings = RuntimeSettings(
            friend_request=current.friend_request,
            update_channel=current.update_channel,
            region=value,
        ).normalized()
        self.save(settings)
        return settings


__all__ = [
    "DEFAULT_FRIEND_REQUEST",
    "DEFAULT_REGION",
    "DEFAULT_UPDATE_CHANNEL",
    "FRIEND_REQUEST_APPLY",
    "FRIEND_REQUEST_CHOICES",
    "FRIEND_REQUEST_LABELS",
    "FRIEND_REQUEST_REJECT",
    "REGION_BASE",
    "REGION_CHOICES",
    "REGION_CN",
    "REGION_JP",
    "REGION_LABELS",
    "RuntimeSettings",
    "RuntimeSettingsStore",
    "UPDATE_CHANNEL_CANARY",
    "UPDATE_CHANNEL_CHOICES",
    "UPDATE_CHANNEL_LABELS",
    "UPDATE_CHANNEL_STABLE",
]
