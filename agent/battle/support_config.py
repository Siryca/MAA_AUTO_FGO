"""助战选择偏好（用户级，GUI 可改）。

用户要能「指定特定英灵」，2026-12-17 起还可以同时指定**礼装**与**好友名**
（刷量子本这类固定流程要锁定「挂万华镜的某好友的摩根」）。

优先级（在 pipeline 自带候选之前插入）：

1. 指定从者（+ 指定礼装、好友名）——最严；
2. 指定从者（去掉礼装条件）——礼装识别是 fail-closed（认不出就不算命中，
   见 agent/flow/support_select.py 的 identify_support_ce），认不出礼装时
   退回只按从者/好友名选，不让整条任务卡死；
3. 职阶兜底（默认 Caster）；
4. 客将从者；
5. 任意一条。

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

    ``ce`` / ``ce_ids`` 是**指定礼装**（概念礼装名与图鉴 ID，例：万华镜 9400340）。
    助战条目左侧卡片底部有礼装缩略条，但现有图像索引认不准（见
    support_select.identify_support_ce 的说明），所以它目前是「有则认、
    认不出 fail-closed」的条件；配置了礼装时也保留一级去掉礼装条件的降级候选。
    """

    servant: str = ""
    player: str = ""
    class_name: str = DEFAULT_CLASS
    source: str = DEFAULT_SOURCE
    servant_ids: tuple[str, ...] = field(default_factory=tuple)
    ce: str = ""
    ce_ids: tuple[str, ...] = field(default_factory=tuple)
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
        raw_ce_ids = (self.ce_ids,) if isinstance(self.ce_ids, str) else self.ce_ids
        ce_ids = tuple(
            dict.fromkeys(
                str(x).strip() for x in (raw_ce_ids or ()) if str(x).strip().isdigit()
            )
        )
        return SupportConfig(
            servant=(self.servant or "").strip(),
            player=(self.player or "").strip(),
            class_name=class_name,
            source=source,
            servant_ids=ids,
            ce=(self.ce or "").strip(),
            ce_ids=ce_ids,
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
        raw_ce_ids = raw.get("ce_ids") or ()
        if isinstance(raw_ce_ids, str):
            raw_ce_ids = (raw_ce_ids,)
        return SupportConfig(
            servant=str(raw.get("servant", "") or ""),
            player=str(raw.get("player", "") or ""),
            class_name=str(raw.get("class_name", DEFAULT_CLASS) or DEFAULT_CLASS),
            source=str(raw.get("source", DEFAULT_SOURCE) or DEFAULT_SOURCE),
            servant_ids=tuple(str(x) for x in raw_ids if str(x).strip()),
            ce=str(raw.get("ce", "") or ""),
            ce_ids=tuple(str(x) for x in raw_ce_ids if str(x).strip()),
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

    指定从者（可叠加礼装/好友名）→ 去掉礼装条件的同一条 → 职阶 → 客将 → 任意。
    指定从者那一条不强制来源，这样好友没挂时还能在其他好友/客将里找到同一个从者。
    没配礼装时链与旧版完全一致（不插入多余候选）。
    """
    config = config.normalized()
    out: list[dict[str, object]] = []
    if config.servant or config.servant_ids or config.ce or config.ce_ids:
        item: dict[str, object] = {"servant": config.servant, "source": config.source}
        if config.servant_ids:
            item["servant_ids"] = list(config.servant_ids)
        if config.player:
            item["player"] = config.player
        if config.ce or config.ce_ids:
            with_ce = dict(item)
            with_ce["ce"] = config.ce
            if config.ce_ids:
                with_ce["ce_ids"] = list(config.ce_ids)
            # 「带礼装」和「去礼装降级」同组：select_support 会把同组候选一起当
            # 主目标扫完整个助战列表（礼装图像识别不可靠，降到去礼装那条也能命中）。
            with_ce["group"] = "指定助战"
            out.append(with_ce)
            # 去礼装降级：只有从者/好友名有实质条件时才加，否则空候选（只剩 source）
            # 会抢在职阶兜底前面，把兜底废掉。
            if config.servant or config.servant_ids or config.player:
                degraded = dict(item)
                degraded["group"] = "指定助战"
                out.append(degraded)
        else:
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
