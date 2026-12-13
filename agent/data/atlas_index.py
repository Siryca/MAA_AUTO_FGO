"""数据资源图鉴索引。

把 chaldea 的从者、概念礼装、指令纹章、道具、魔术礼装和关卡整理成
一份通用的只读索引，供桌面客户端“数据资源图鉴”页使用。

设计原则与 ``servant_index`` 一致：

- 构建在 ``tools/build_atlas.py`` 离线完成，运行时只读版本化 JSON；
- 每个分类的条目结构一致，GUI 不需要认识 chaldea 的原始字段；
- 中文名从 ``mappingData.*.json`` / ``mappingPatch.json`` 取，缺失时保留日文；
- 索引可以单独热更，不要求客户端重新打包。
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from agent.data.servant_index import CLASS_ID_TO_NAME, CLASS_ORDER, normalize_class_name

ATLAS_SCHEMA_VERSION = 1
SUPPORTED_ATLAS_SCHEMAS: tuple[int, ...] = (1,)

#: 图鉴分类，顺序就是界面标签顺序。
ATLAS_KINDS: tuple[str, ...] = (
    "servant",
    "craft_essence",
    "command_code",
    "item",
    "mystic_code",
    "quest",
)

ATLAS_KIND_LABELS: dict[str, str] = {
    "servant": "从者",
    "craft_essence": "概念礼装",
    "command_code": "指令纹章",
    "item": "道具",
    "mystic_code": "魔术礼装",
    "quest": "关卡",
}

ITEM_TYPE_LABELS: dict[str, str] = {
    "eventItem": "活动道具",
    "svtCoin": "从者硬币",
    "itemSelect": "选择券",
    "skillLvUp": "技能强化",
    "eventPoint": "活动点数",
    "friendshipUpItem": "羁绊道具",
    "boostItem": "强化道具",
    "continueItem": "续关道具",
    "tdLvUp": "宝具强化",
    "commandCardPrmUp": "指令卡强化",
    "classBoardResetItem": "星盘重置",
    "rpAdd": "稀有魔力棱镜",
    "dice": "骰子",
    "exchangeSvtCoin": "硬币兑换",
    "eventPassiveSkillGiven": "活动技能",
    "costumeRelease": "灵衣开放",
    "stoneFragments": "圣晶石碎片",
    "apAdd": "行动力增加",
    "apRecover": "行动力回复",
    "battleItem": "战斗道具",
    "stone": "圣晶石",
    "chargeStone": "有偿圣晶石",
    "aniplexPlusChargeStone": "Aniplex 有偿石",
    "mana": "魔力",
    "purePri": "纯净棱镜",
    "rarePri": "稀有棱镜",
    "purePriShopReset": "纯净棱镜交换",
    "revivalItem": "复活道具",
    "anonymous": "匿名道具",
    "gachaTicket": "召唤券",
    "tradeAp": "AP 兑换",
    "stormpod": "风暴之荚",
    "qp": "QP",
    "friendPoint": "友情点",
    "questRewardQp": "关卡奖励 QP",
    "euqipSkillUseItem": "礼装技能道具",
    "reduceTradeTime": "缩短交易时间",
}

QUEST_TYPE_LABELS: dict[str, str] = {
    "free": "自由关卡",
    "event": "活动关卡",
    "main": "主线关卡",
    "daily": "每日关卡",
    "interlude": "幕间",
    "quest": "关卡",
}


@dataclass(frozen=True)
class AtlasEntry:
    """图鉴中的一个条目，字段保持分类无关。"""

    kind: str
    entry_id: int
    no: int
    name: str
    name_cn: str = ""
    subtitle: str = ""
    description: str = ""
    rarity: int = 0
    tags: tuple[str, ...] = ()
    fields: tuple[tuple[str, str], ...] = ()
    image: str = ""

    @property
    def display_name(self) -> str:
        return self.name_cn or self.name

    @property
    def search_text(self) -> str:
        parts: list[str] = [
            self.display_name,
            self.name,
            self.subtitle,
            self.description,
            str(self.entry_id),
            str(self.no),
            *self.tags,
        ]
        parts.extend(f"{label} {value}" for label, value in self.fields)
        return " ".join(part for part in parts if part).lower()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.entry_id,
            "no": self.no,
            "name": self.name,
            "name_cn": self.name_cn,
            "subtitle": self.subtitle,
            "description": self.description,
            "rarity": self.rarity,
            "tags": list(self.tags),
            "fields": [[label, value] for label, value in self.fields],
            "image": self.image,
        }

    @classmethod
    def from_dict(cls, kind: str, raw: dict[str, Any]) -> "AtlasEntry":
        fields_raw = raw.get("fields") or ()
        fields: list[tuple[str, str]] = []
        for item in fields_raw:
            if isinstance(item, dict):
                label = str(item.get("label") or "").strip()
                value = str(item.get("value") or "").strip()
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                label = str(item[0] or "").strip()
                value = str(item[1] or "").strip()
            else:
                continue
            if label and value:
                fields.append((label, value))
        return cls(
            kind=str(raw.get("kind") or kind),
            entry_id=int(raw.get("id") or raw.get("entry_id") or 0),
            no=int(raw.get("no") or 0),
            name=str(raw.get("name") or "").strip(),
            name_cn=str(raw.get("name_cn") or "").strip(),
            subtitle=str(raw.get("subtitle") or "").strip(),
            description=str(raw.get("description") or "").strip(),
            rarity=int(raw.get("rarity") or 0),
            tags=tuple(str(t) for t in (raw.get("tags") or ()) if str(t).strip()),
            fields=tuple(fields),
            image=str(raw.get("image") or "").strip(),
        )


class AtlasIndex:
    """按分类保存图鉴条目，并提供搜索/筛选。"""

    def __init__(
        self,
        entries: dict[str, Iterable[AtlasEntry]],
        meta: dict[str, Any] | None = None,
    ) -> None:
        self._entries: dict[str, tuple[AtlasEntry, ...]] = {
            kind: tuple(sorted(group, key=lambda e: (e.no if e.no > 0 else 10**9, e.entry_id)))
            for kind, group in entries.items()
            if kind in ATLAS_KINDS
        }
        self.meta = dict(meta or {})

    def __len__(self) -> int:
        return sum(len(group) for group in self._entries.values())

    def counts(self) -> dict[str, int]:
        return {kind: len(self._entries.get(kind, ())) for kind in ATLAS_KINDS}

    def entries(self, kind: str) -> tuple[AtlasEntry, ...]:
        return self._entries.get(kind, ())

    def get(self, kind: str, entry_id: int) -> AtlasEntry | None:
        try:
            wanted = int(entry_id)
        except (TypeError, ValueError):
            return None
        for entry in self.entries(kind):
            if entry.entry_id == wanted:
                return entry
        return None

    def facets(self, kind: str) -> list[str]:
        values = {entry.tags[0] for entry in self.entries(kind) if entry.tags}
        return sorted(values, key=lambda value: _facet_sort_key(kind, value))

    def rarities(self, kind: str) -> list[int]:
        return sorted({entry.rarity for entry in self.entries(kind) if entry.rarity > 0}, reverse=True)

    def filter(
        self,
        kind: str,
        query: str = "",
        facet: str = "",
        rarity: int = 0,
        limit: int = 0,
    ) -> list[AtlasEntry]:
        """按名称/字段搜索，再按分类和星级过滤。"""
        q = (query or "").strip().lower()
        facet = (facet or "").strip()
        candidates: list[AtlasEntry] = []
        for entry in self.entries(kind):
            if facet and (not entry.tags or entry.tags[0] != facet):
                continue
            if rarity and entry.rarity != rarity:
                continue
            candidates.append(entry)

        if not q:
            result = candidates
        else:
            scored: list[tuple[int, int, int, AtlasEntry]] = []
            for entry in candidates:
                name = entry.display_name.lower()
                if q == name or q == entry.name.lower():
                    score = 0
                elif name.startswith(q) or entry.name.lower().startswith(q):
                    score = 1
                elif q in entry.search_text:
                    score = 2
                else:
                    continue
                scored.append((score, entry.no or entry.entry_id, entry.entry_id, entry))
            scored.sort(key=lambda item: (item[0], item[1], item[2]))
            result = [item[3] for item in scored]
        return result[:limit] if limit > 0 else result

    def to_payload(self) -> dict[str, Any]:
        meta = dict(self.meta)
        meta["schema_version"] = ATLAS_SCHEMA_VERSION
        meta["counts"] = self.counts()
        meta["entry_count"] = len(self)
        return {
            "schema_version": ATLAS_SCHEMA_VERSION,
            "meta": meta,
            "entries": {
                kind: [entry.to_dict() for entry in self.entries(kind)]
                for kind in ATLAS_KINDS
            },
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "AtlasIndex":
        if not isinstance(payload, dict):
            raise ValueError("图鉴索引根节点必须是对象")
        version = int(payload.get("schema_version") or 0)
        if version not in SUPPORTED_ATLAS_SCHEMAS:
            raise ValueError(f"不支持的图鉴索引 schema_version={version}")
        raw = payload.get("entries")
        if not isinstance(raw, dict):
            raise ValueError("图鉴索引缺少 entries 对象")
        entries: dict[str, list[AtlasEntry]] = {kind: [] for kind in ATLAS_KINDS}
        for kind in ATLAS_KINDS:
            group = raw.get(kind)
            if not isinstance(group, list):
                continue
            for item in group:
                if not isinstance(item, dict):
                    continue
                entry = AtlasEntry.from_dict(kind, item)
                if entry.entry_id > 0 and entry.name:
                    entries[kind].append(entry)
        meta = payload.get("meta")
        return cls(entries, meta if isinstance(meta, dict) else {})


def _facet_sort_key(kind: str, value: str) -> tuple[int, int | str]:
    if kind == "servant":
        order = {name: index for index, name in enumerate(CLASS_ORDER)}
        return (0, order.get(normalize_class_name(value), 99))
    if value.startswith("★") and value[1:].isdigit():
        return (0, -int(value[1:]))
    return (1, value)


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def save_atlas(index: AtlasIndex, path: Path | str) -> Path:
    target = Path(path)
    _atomic_write_json(target, index.to_payload())
    return target


def default_atlas_paths() -> list[Path]:
    from agent.infra.paths import paths as _get_paths  # noqa: PLC0415

    app = _get_paths()
    return [
        app.index / "atlas_index.json",
        app.root / "data" / "index" / "atlas_index.json",
    ]


def load_atlas(path: Path | str | None = None) -> AtlasIndex | None:
    candidates = [Path(path)] if path is not None else default_atlas_paths()
    for candidate in candidates:
        target = candidate / "atlas_index.json" if candidate.is_dir() else candidate
        if not target.is_file():
            continue
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
            return AtlasIndex.from_payload(payload)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
    return None


def atlas_checksum(payload: dict[str, Any]) -> str:
    stable = dict(payload)
    meta = dict(stable.get("meta") or {})
    meta.pop("built_at", None)
    meta.pop("checksum", None)
    stable["meta"] = meta
    canonical = json.dumps(stable, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 构建
# ---------------------------------------------------------------------------


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _md5(path: Path) -> str:
    digest = hashlib.md5()  # noqa: S324 - 只做源文件变更标记
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _iter_json(root: Path, pattern: str) -> list[Path]:
    return sorted(root.glob(pattern), key=lambda p: p.name)


def _load_mapping(root: Path, keys: Iterable[str]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {key: {} for key in keys}
    paths = list(_iter_json(root, "mappingData.*.json"))
    patch = root / "mappingPatch.json"
    if patch.is_file():
        paths.append(patch)
    for path in paths:
        try:
            data = _read_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        for key in result:
            group = data.get(key)
            if not isinstance(group, dict):
                continue
            for jp_name, translations in group.items():
                if not isinstance(translations, dict):
                    continue
                value = translations.get("CN") or translations.get("TW")
                if value:
                    result[key][str(jp_name)] = str(value).strip()
    return result


def _translated(mapping: dict[str, str], value: str) -> str:
    return mapping.get(value, "") or ""


def _first_http(value: Any) -> str:
    if isinstance(value, str):
        return value if value.startswith(("http://", "https://")) else ""
    if isinstance(value, dict):
        for key in sorted(value, key=lambda item: str(item)):
            found = _first_http(value[key])
            if found:
                return found
        return ""
    if isinstance(value, (list, tuple)):
        for item in value:
            found = _first_http(item)
            if found:
                return found
    return ""


def _asset_group(extra: Any, *path: str) -> str:
    value: Any = extra
    for key in path:
        if not isinstance(value, dict):
            return ""
        value = value.get(key)
    return _first_http(value)


def _names(values: Iterable[Any]) -> str:
    return " / ".join(str(value).strip() for value in values if str(value).strip())


def _fmt_int(value: Any) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ""
    return f"{number:,}" if number else ""


def _fields(*pairs: tuple[str, Any]) -> tuple[tuple[str, str], ...]:
    out: list[tuple[str, str]] = []
    for label, value in pairs:
        text = str(value).strip() if value is not None else ""
        if text:
            out.append((label, text))
    return tuple(out)


def _card_text(cards: Any) -> str:
    labels = {"1": "蓝卡", "2": "红卡", "3": "绿卡"}
    return " ".join(labels.get(str(card), str(card)) for card in (cards or ()))


def _quest_type_label(value: str) -> str:
    return QUEST_TYPE_LABELS.get(value, value or "关卡")


def _item_type_label(value: str) -> str:
    return ITEM_TYPE_LABELS.get(value, value or "道具")


def build_atlas(chaldea_dir: Path | str) -> AtlasIndex:
    """从 chaldea 的 ``userdata/game`` 构建完整图鉴索引。"""
    root = Path(chaldea_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"chaldea 数据目录不存在: {root}")

    maps = _load_mapping(
        root,
        (
            "svt_names",
            "ce_names",
            "cc_names",
            "item_names",
            "mc_names",
            "quest_names",
            "war_names",
            "spot_names",
            "td_names",
            "skill_names",
            "skill_detail",
        ),
    )
    source_files: dict[str, str] = {}

    def read(name: str) -> Any:
        path = root / name
        if not path.is_file():
            return None
        try:
            source_files[name] = _md5(path)
            return _read_json(path)
        except (OSError, json.JSONDecodeError):
            return None

    # 基础表：技能/宝具名称用于从者详情。
    base_skills: dict[int, dict[str, Any]] = {}
    for row in read("baseSkills.json") or ():
        if isinstance(row, dict) and row.get("id") is not None:
            base_skills[int(row["id"])] = row
    base_tds: dict[int, dict[str, Any]] = {}
    for row in read("baseTds.json") or ():
        if isinstance(row, dict) and row.get("id") is not None:
            base_tds[int(row["id"])] = row

    # 道具先读，关卡掉落和首通奖励要用 id → 名称。
    items_raw: list[dict[str, Any]] = []
    for path in _iter_json(root, "items.json"):
        data = read(path.name)
        if isinstance(data, list):
            items_raw.extend(row for row in data if isinstance(row, dict))
    item_names_by_id: dict[int, str] = {}
    for row in items_raw:
        if row.get("id") is None:
            continue
        jp_name = str(row.get("name") or "").strip()
        item_names_by_id[int(row["id"])] = _translated(maps["item_names"], jp_name) or jp_name

    # 概念礼装中文资料（wiki 分片）。
    ce_profiles: dict[int, str] = {}
    for path in _iter_json(root, "wiki.craftEssences.*.json"):
        data = read(path.name)
        if not isinstance(data, list):
            continue
        for row in data:
            if not isinstance(row, dict) or row.get("collectionNo") is None:
                continue
            profile = row.get("profile")
            if isinstance(profile, dict):
                text = profile.get("CN") or ""
                if text:
                    ce_profiles[int(row["collectionNo"])] = str(text)

    # 章节/地点 id → 名称；关卡页比只显示 ID 更有用。
    war_names: dict[int, str] = {}
    war_images: dict[int, str] = {}
    spot_names: dict[int, str] = {}
    for path in _iter_json(root, "wars.*.json"):
        data = read(path.name)
        if not isinstance(data, list):
            continue
        for war in data:
            if not isinstance(war, dict):
                continue
            war_id = int(war.get("id") or 0)
            war_jp = str(war.get("name") or "").strip()
            if war_id:
                war_names[war_id] = _translated(maps["war_names"], war_jp) or war_jp
                war_images[war_id] = _first_http(war.get("banner")) or _first_http(war.get("headerImage"))
            for spot in war.get("spots") or ():
                if not isinstance(spot, dict):
                    continue
                spot_id = int(spot.get("id") or 0)
                spot_jp = str(spot.get("name") or "").strip()
                if spot_id:
                    spot_names[spot_id] = _translated(maps["spot_names"], spot_jp) or spot_jp

    by_kind: dict[str, list[AtlasEntry]] = {kind: [] for kind in ATLAS_KINDS}

    # ---- 从者 ----
    for path in _iter_json(root, "servants.*.json"):
        data = read(path.name)
        if not isinstance(data, list):
            continue
        for row in data:
            if not isinstance(row, dict):
                continue
            if int(row.get("collectionNo") or 0) <= 0:
                continue
            if row.get("type") == "enemyCollectionDetail":
                continue
            class_name = CLASS_ID_TO_NAME.get(int(row.get("classId") or 0))
            if class_name is None:
                continue
            sid = int(row.get("id") or 0)
            if sid <= 0:
                continue
            jp_name = str(row.get("name") or "").strip()
            rarity = int(row.get("rarity") or 0)
            profile = row.get("profile") if isinstance(row.get("profile"), dict) else {}
            skill_names: list[str] = []
            for skill in row.get("skills") or ():
                if not isinstance(skill, dict):
                    continue
                info = base_skills.get(int(skill.get("id") or 0))
                if info:
                    name = _translated(maps["skill_names"], str(info.get("name") or "")) or str(info.get("name") or "")
                    if name:
                        skill_names.append(name)
            np_names: list[str] = []
            for np in row.get("noblePhantasms") or ():
                if not isinstance(np, dict):
                    continue
                info = base_tds.get(int(np.get("id") or 0))
                if info:
                    name = _translated(maps["td_names"], str(info.get("name") or "")) or str(info.get("name") or "")
                    if name:
                        np_names.append(name)
            image = (
                _asset_group(row.get("extraAssets"), "faces", "ascension")
                or _asset_group(row.get("extraAssets"), "charaGraph", "ascension")
            )
            by_kind["servant"].append(
                AtlasEntry(
                    kind="servant",
                    entry_id=sid,
                    no=int(row.get("collectionNo") or 0),
                    name=jp_name,
                    name_cn=_translated(maps["svt_names"], jp_name),
                    subtitle=f"{class_name} · ★{rarity}",
                    description="",
                    rarity=rarity,
                    tags=(class_name, f"★{rarity}"),
                    fields=_fields(
                        ("职阶", class_name),
                        ("稀有度", f"★{rarity}"),
                        ("Cost", row.get("cost")),
                        ("Lv 上限", row.get("lvMax")),
                        ("ATK", _fmt_int(row.get("atkMax"))),
                        ("HP", _fmt_int(row.get("hpMax"))),
                        ("卡组", _card_text(row.get("cards"))),
                        ("宝具", _names(np_names)),
                        ("技能", _names(skill_names)),
                        ("画师", profile.get("illustrator")),
                        ("CV", profile.get("cv")),
                    ),
                    image=image,
                )
            )

    # ---- 概念礼装 ----
    def ce_skill_effects(row: dict[str, Any]) -> tuple[str, str]:
        """返回 (普通效果, 最大解放效果)。

        chaldea 的 ``craftEssences.*.json`` 用 ``skills`` 引用 ``baseSkills``；
        效果原文在 ``unmodifiedDetail``，中文翻译在 ``mappingData.*`` 的
        ``skill_detail``。``strengthStatus == 99`` / ``condLimitCount > 0``
        是最大解放版本。
        """
        normal: list[str] = []
        maximum: list[str] = []
        for skill in row.get("skills") or ():
            if not isinstance(skill, dict):
                continue
            info = base_skills.get(int(skill.get("id") or 0))
            if not info:
                continue
            detail = str(
                info.get("unmodifiedDetail") or info.get("detail") or ""
            ).strip()
            if not detail:
                continue
            translated = _translated(maps["skill_detail"], detail) or detail
            translated = translated.replace("[最大解放]", "").strip()
            is_max = (
                int(skill.get("strengthStatus") or 0) == 99
                or int(skill.get("condLimitCount") or 0) > 0
                or "[最大解放]" in detail
            )
            bucket = maximum if is_max else normal
            if translated and translated not in bucket:
                bucket.append(translated)
        return "；".join(normal), "；".join(maximum)

    for path in _iter_json(root, "craftEssences.*.json"):
        data = read(path.name)
        if not isinstance(data, list):
            continue
        for row in data:
            if not isinstance(row, dict):
                continue
            no = int(row.get("collectionNo") or 0)
            ce_id = int(row.get("id") or 0)
            jp_name = str(row.get("name") or "").strip()
            if ce_id <= 0 or not jp_name:
                continue
            rarity = int(row.get("rarity") or 0)
            profile = row.get("profile") if isinstance(row.get("profile"), dict) else {}
            image = (
                _asset_group(row.get("extraAssets"), "equipFace", "equip")
                or _asset_group(row.get("extraAssets"), "faces", "equip")
                or _asset_group(row.get("extraAssets"), "charaGraph", "equip")
            )
            effect, effect_max = ce_skill_effects(row)
            by_kind["craft_essence"].append(
                AtlasEntry(
                    kind="craft_essence",
                    entry_id=ce_id,
                    no=no or ce_id,
                    name=jp_name,
                    name_cn=_translated(maps["ce_names"], jp_name),
                    subtitle=f"概念礼装 · ★{rarity}",
                    description=ce_profiles.get(no, ""),
                    rarity=rarity,
                    tags=(f"★{rarity}",),
                    fields=_fields(
                        ("图鉴号", no or ""),
                        ("稀有度", f"★{rarity}"),
                        ("Cost", row.get("cost")),
                        ("ATK", _fmt_int(row.get("atkMax"))),
                        ("HP", _fmt_int(row.get("hpMax"))),
                        ("技能效果", effect),
                        ("最大解放", effect_max),
                        ("画师", profile.get("illustrator")),
                    ),
                    image=image,
                )
            )

    # ---- 指令纹章 ----
    for path in _iter_json(root, "commandCodes.json"):
        data = read(path.name)
        if not isinstance(data, list):
            continue
        for row in data:
            if not isinstance(row, dict):
                continue
            cc_id = int(row.get("id") or 0)
            jp_name = str(row.get("name") or "").strip()
            if cc_id <= 0 or not jp_name:
                continue
            rarity = int(row.get("rarity") or 0)
            image = (
                _asset_group(row.get("extraAssets"), "faces", "cc")
                or _asset_group(row.get("extraAssets"), "charaGraph", "cc")
            )
            by_kind["command_code"].append(
                AtlasEntry(
                    kind="command_code",
                    entry_id=cc_id,
                    no=int(row.get("collectionNo") or 0) or cc_id,
                    name=jp_name,
                    name_cn=_translated(maps["cc_names"], jp_name),
                    subtitle=f"指令纹章 · ★{rarity}",
                    description=str(row.get("comment") or "").strip(),
                    rarity=rarity,
                    tags=(f"★{rarity}",),
                    fields=_fields(
                        ("图鉴号", row.get("collectionNo")),
                        ("稀有度", f"★{rarity}"),
                        ("画师", row.get("illustrator")),
                    ),
                    image=image,
                )
            )

    # ---- 道具 ----
    for row in items_raw:
        item_id = int(row.get("id") or 0)
        jp_name = str(row.get("name") or "").strip()
        if item_id <= 0 or not jp_name:
            continue
        type_key = str(row.get("type") or "").strip()
        type_label = _item_type_label(type_key)
        by_kind["item"].append(
            AtlasEntry(
                kind="item",
                entry_id=item_id,
                no=item_id,
                name=jp_name,
                name_cn=_translated(maps["item_names"], jp_name),
                subtitle=f"道具 · {type_label}",
                description=str(row.get("detail") or "").strip(),
                tags=(type_label,),
                fields=_fields(
                    ("类型", type_label),
                    ("背景", row.get("background")),
                    ("道具 ID", item_id),
                ),
                image=str(row.get("icon") or ""),
            )
        )

    # ---- 魔术礼装 ----
    for path in _iter_json(root, "mysticCodes.json"):
        data = read(path.name)
        if not isinstance(data, list):
            continue
        for row in data:
            if not isinstance(row, dict):
                continue
            mc_id = int(row.get("id") or 0)
            jp_name = str(row.get("name") or "").strip()
            if mc_id <= 0 or not jp_name:
                continue
            skill_names = []
            for skill in row.get("skills") or ():
                if not isinstance(skill, dict):
                    continue
                info = base_skills.get(int(skill.get("id") or 0))
                if info:
                    name = _translated(maps["skill_names"], str(info.get("name") or "")) or str(info.get("name") or "")
                    if name:
                        skill_names.append(name)
            image = (
                _asset_group(row.get("extraAssets"), "item", "male")
                or _asset_group(row.get("extraAssets"), "item", "female")
                or _asset_group(row.get("extraAssets"), "masterFace", "male")
            )
            by_kind["mystic_code"].append(
                AtlasEntry(
                    kind="mystic_code",
                    entry_id=mc_id,
                    no=mc_id,
                    name=jp_name,
                    name_cn=_translated(maps["mc_names"], jp_name),
                    subtitle=f"魔术礼装 · Lv.{row.get('maxLv') or '—'}",
                    description=str(row.get("detail") or "").strip(),
                    tags=("魔术礼装",),
                    fields=_fields(
                        ("短名", row.get("shortName")),
                        ("最大等级", row.get("maxLv")),
                        ("技能", _names(skill_names)),
                        ("礼装 ID", mc_id),
                    ),
                    image=image,
                )
            )

    # ---- 关卡 ----
    for path in _iter_json(root, "questPhases.*.json"):
        data = read(path.name)
        if not isinstance(data, list):
            continue
        for row in data:
            if not isinstance(row, dict):
                continue
            quest_id = int(row.get("id") or 0)
            jp_name = str(row.get("name") or "").strip().lstrip("\t ")
            if quest_id <= 0 or not jp_name:
                continue
            type_key = str(row.get("type") or "")
            type_label = _quest_type_label(type_key)
            war = war_names.get(int(row.get("warId") or 0), "")
            spot = spot_names.get(int(row.get("spotId") or 0), "")
            gift_names = []
            for gift in row.get("gifts") or ():
                if not isinstance(gift, dict):
                    continue
                item_id = int(gift.get("objectId") or 0)
                num = gift.get("num")
                name = item_names_by_id.get(item_id, str(item_id) if item_id else "")
                if name:
                    gift_names.append(f"{name}×{num}" if num else name)
            drop_names = []
            for drop in row.get("drops") or ():
                if not isinstance(drop, dict):
                    continue
                object_id = int(drop.get("objectId") or 0)
                name = item_names_by_id.get(object_id, "")
                if name and name not in drop_names:
                    drop_names.append(name)
            tags = (type_label,)
            by_kind["quest"].append(
                AtlasEntry(
                    kind="quest",
                    entry_id=quest_id,
                    no=quest_id,
                    name=jp_name,
                    name_cn=_translated(maps["quest_names"], jp_name),
                    subtitle=f"{type_label} · {spot or war or '未知地点'}",
                    description="",
                    tags=tags,
                    fields=_fields(
                        ("类型", type_label),
                        ("AP 消耗", row.get("consume")),
                        ("章节", war),
                        ("地点", spot),
                        ("EXP", _fmt_int(row.get("exp"))),
                        ("羁绊", _fmt_int(row.get("bond"))),
                        ("首通奖励", _names(gift_names)),
                        ("主要掉落", _names(drop_names[:8])),
                    ),
                    image=war_images.get(int(row.get("warId") or 0)) or str(row.get("giftIcon") or ""),
                )
            )

    version: dict[str, Any] = {}
    version_path = root / "version.json"
    if version_path.is_file():
        try:
            raw_version = _read_json(version_path)
            source_files[version_path.name] = _md5(version_path)
            if isinstance(raw_version, dict):
                version = {
                    "timestamp": raw_version.get("timestamp"),
                    "utc": raw_version.get("utc"),
                    "minimal_app": raw_version.get("minimalApp"),
                }
        except (OSError, json.JSONDecodeError):
            pass

    counts = {kind: len(by_kind[kind]) for kind in ATLAS_KINDS}
    meta = {
        "schema_version": ATLAS_SCHEMA_VERSION,
        "source": "chaldea",
        "data_version": version.get("utc") or "",
        "game": version,
        "source_files": source_files,
        "counts": counts,
    }
    return AtlasIndex(by_kind, meta)


__all__ = [
    "ATLAS_KINDS",
    "ATLAS_KIND_LABELS",
    "ATLAS_SCHEMA_VERSION",
    "SUPPORTED_ATLAS_SCHEMAS",
    "AtlasEntry",
    "AtlasIndex",
    "atlas_checksum",
    "build_atlas",
    "default_atlas_paths",
    "load_atlas",
    "save_atlas",
]
