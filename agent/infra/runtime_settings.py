"""运行期用户设置（跨任务复用，GUI 可改）。

目前只有一项：

- ``friend_request``：战斗结束后的好友申请怎么处理。
  - ``reject``（默认）：点「结束」，不发申请；
  - ``apply``：点「申请好友」。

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
SCHEMA_VERSION = 1


def _default_path() -> Path:
    from agent.infra.paths import paths  # noqa: PLC0415

    return paths().config / "runtime.json"


@dataclass
class RuntimeSettings:
    """可持久化的运行期设置。"""

    friend_request: str = DEFAULT_FRIEND_REQUEST
    schema_version: int = SCHEMA_VERSION

    def normalized(self) -> "RuntimeSettings":
        """非法值回落到默认（拒绝），保证收尾永远不会因为配置写坏而乱点。"""
        value = self.friend_request
        if value not in FRIEND_REQUEST_CHOICES:
            value = DEFAULT_FRIEND_REQUEST
        return RuntimeSettings(friend_request=value, schema_version=SCHEMA_VERSION)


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
        ).normalized()

    def save(self, settings: RuntimeSettings) -> None:
        settings = settings.normalized()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(asdict(settings), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def set_friend_request(self, value: str) -> RuntimeSettings:
        settings = RuntimeSettings(friend_request=value).normalized()
        self.save(settings)
        return settings


__all__ = [
    "DEFAULT_FRIEND_REQUEST",
    "FRIEND_REQUEST_APPLY",
    "FRIEND_REQUEST_CHOICES",
    "FRIEND_REQUEST_LABELS",
    "FRIEND_REQUEST_REJECT",
    "RuntimeSettings",
    "RuntimeSettingsStore",
]
