"""助战选择偏好（用户级，GUI 可改）。

用户要能「指定特定英灵」。助战页的条目只显示从者名/宝具/好友名，
所以配置也按这三样描述，而不是让用户填从者 ID。

优先级（在 pipeline 自带候选之前插入）：

1. 指定从者（可再叠加好友名）——最严；
2. 职阶兜底（默认 Caster）；
3. 客将从者；
4. 任意一条。

只填「指定从者」时，好友名留空表示不限定好友；找不到该从者会继续走
职阶→客将→任意，不会因为好友没挂而卡死。

存到用户数据目录 ``config/support.json``，安装目录保持只读。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from agent.data.servant_index import normalize_class_name

SOURCE_ANY = "any"
SOURCE_FRIEND = "friend"
SOURCE_GUEST = "guest"
SOURCE_CHOICES: tuple[str, ...] = (SOURCE_ANY, SOURCE_FRIEND, SOURCE_GUEST)
SOURCE_LABELS = {
    SOURCE_ANY: "不限（好友/客将）",
    SOURCE_FRIEND: "只找好友",
    SOURCE_GUEST: "只找客将",
}

#: 职阶筛选用英文名（与 ServantIndex.class_name 对齐）；GUI 显示中文。
CLASS_CHOICES: tuple[tuple[str, str], ...] = (
    ("Saber", "Saber / 剑"),
    ("Archer", "Archer / 弓"),
    ("Lancer", "Lancer / 枪"),
    ("Rider", "Rider / 骑"),
    ("Caster", "Caster / 术"),
    ("Assassin", "Assassin / 杀"),
    ("Berserker", "Berserker / 狂"),
    ("Shielder", "Shielder / 盾"),
    ("Ruler", "Ruler / 裁"),
    ("Avenger", "Avenger / 仇"),
    ("AlterEgo", "AlterEgo / 丑"),
    ("MoonCancer", "MoonCancer / 月"),
    ("Foreigner", "Foreigner / 降"),
    ("Pretender", "Pretender / 伪"),
    ("Beast", "Beast / 兽"),
)
DEFAULT_CLASS = "Caster"
DEFAULT_SOURCE = SOURCE_ANY
SCHEMA_VERSION = 2


def _default_path() -> Path:
    from agent.infra.paths import paths  # noqa: PLC0415

    return paths().config / "support.json"


@dataclass
class SupportConfig:
    """助战选择偏好。空字符串表示不限制。

    ``servant_ids`` 是 GUI 从索引里选中从者时附带的精确 ID。助战条目本身
    只显示名字，但词表能把名字解析回 ID；带 ID 可以区分「同名不同职阶」
    （如 Castoria 的 Caster/Berserker 两个版本）。
    """

    servant: str = ""
    player: str = ""
    class_name: str = DEFAULT_CLASS
    source: str = DEFAULT_SOURCE
    servant_ids: tuple[str, ...] = field(default_factory=tuple)
    schema_version: int = SCHEMA_VERSION

    def normalized(self) -> "SupportConfig":
        source = self.source if self.source in SOURCE_CHOICES else DEFAULT_SOURCE
        class_name = normalize_class_name(self.class_name) or DEFAULT_CLASS
        raw_ids = (self.servant_ids,) if isinstance(self.servant_ids, str) else self.servant_ids
        ids = tuple(
            dict.fromkeys(
                str(x).strip() for x in raw_ids if str(x).strip().isdigit()
            )
        )
        return SupportConfig(
            servant=(self.servant or "").strip(),
            player=(self.player or "").strip(),
            class_name=class_name,
            source=source,
            servant_ids=ids,
            schema_version=SCHEMA_VERSION,
        )


class SupportConfigStore:
    """读写 ``config/support.json``；文件不存在时使用默认值。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or _default_path()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> SupportConfig:
        if not self._path.exists():
            return SupportConfig()
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return SupportConfig()
        if not isinstance(raw, dict):
            return SupportConfig()
        raw_ids = raw.get("servant_ids") or ()
        if isinstance(raw_ids, str):
            raw_ids = (raw_ids,)
        return SupportConfig(
            servant=str(raw.get("servant", "") or ""),
            player=str(raw.get("player", "") or ""),
            class_name=str(raw.get("class_name", DEFAULT_CLASS) or DEFAULT_CLASS),
            source=str(raw.get("source", DEFAULT_SOURCE) or DEFAULT_SOURCE),
            servant_ids=tuple(str(x) for x in raw_ids if str(x).strip()),
        ).normalized()

    def save(self, config: SupportConfig) -> None:
        config = config.normalized()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(asdict(config), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def set(self, config: SupportConfig) -> SupportConfig:
        self.save(config)
        return config.normalized()


def candidate_dicts(config: SupportConfig) -> list[dict[str, object]]:
    """把用户偏好展开成有序候选链（给 select_support 的 custom_action_param）。

    指定从者 → 职阶 → 客将 → 任意。指定从者那一条不强制来源，
    这样好友没挂时还能在其他好友/客将里找到同一个从者。
    """
    config = config.normalized()
    out: list[dict[str, object]] = []
    if config.servant or config.servant_ids:
        item: dict[str, object] = {"servant": config.servant, "source": config.source}
        if config.servant_ids:
            item["servant_ids"] = list(config.servant_ids)
        if config.player:
            item["player"] = config.player
        out.append(item)
    if config.class_name:
        out.append({"class_name": config.class_name})
    out.append({"source": SOURCE_GUEST})
    out.append({"source": SOURCE_ANY})
    return out


__all__ = [
    "CLASS_CHOICES",
    "DEFAULT_CLASS",
    "DEFAULT_SOURCE",
    "SOURCE_ANY",
    "SOURCE_CHOICES",
    "SOURCE_FRIEND",
    "SOURCE_GUEST",
    "SOURCE_LABELS",
    "SupportConfig",
    "SupportConfigStore",
    "candidate_dicts",
]
