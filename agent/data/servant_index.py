"""从者索引：id → 职阶/稀有度/中文名/别名，及候选集约束。

数据来自 chaldea 的 ``servants.*.json`` 与 ``mappingData.*.json``。
索引由 ``tools/build_index.py`` 离线构建，运行时只读版本化 JSON，
**不再依赖本机的 chaldea 安装目录**。这样：

- 打包产物自带一份 ``data/index/servant_index.json``；
- 数据热更可以只替换这一份 JSON；
- 新从者/新职阶只需重跑构建脚本，不改识别流水线。

``class_name`` 使用英文规范名（``AlterEgo``，不是 ``Alterego``），
与 ``assets/resource/base/image/battle/Class`` 的图标文件保持一致。
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: 索引格式版本。读取端拒绝比它更高的版本，避免新数据把旧程序喂坏。
INDEX_SCHEMA_VERSION = 2
SUPPORTED_INDEX_SCHEMAS: tuple[int, ...] = (1, 2)

# classId → 职阶英文名（与 battle/职阶 图标文件名 Class 对齐）
CLASS_ID_TO_NAME: dict[int, str] = {
    1: "Saber",
    2: "Archer",
    3: "Lancer",
    4: "Rider",
    5: "Caster",
    6: "Assassin",
    7: "Berserker",
    8: "Shielder",
    9: "Ruler",
    10: "AlterEgo",
    11: "Avenger",
    23: "MoonCancer",
    25: "Foreigner",
    28: "Pretender",
    # Beast：兽阶有多个 classId，统一归到 "Beast"
    20: "Beast",
    22: "Beast",
    24: "Beast",
    26: "Beast",
    29: "Beast",
    33: "Beast",
    38: "Beast",  # スペース・エレシュキガル（兽阶特殊形态）
    40: "Beast",  # U-オルガマリー
}

#: 界面展示顺序（与游戏内的职阶排序接近）。
CLASS_ORDER: tuple[str, ...] = (
    "Saber",
    "Archer",
    "Lancer",
    "Rider",
    "Caster",
    "Assassin",
    "Berserker",
    "Shielder",
    "Ruler",
    "Avenger",
    "AlterEgo",
    "MoonCancer",
    "Foreigner",
    "Pretender",
    "Beast",
)

#: 旧配置/旧版本可能写成 Alterego，读入时统一。
CLASS_ALIASES: dict[str, str] = {
    "alterego": "AlterEgo",
    "alter_ego": "AlterEgo",
    "mooncancer": "MoonCancer",
    "moon_cancer": "MoonCancer",
    # 编队页的「U-兽」徽章对应图鉴里的 Beast 条目；助战位偶尔会读到。
    "unbeast": "Beast",
}

#: chaldea 的 cards 是 1/2/3 编码。
CARD_ID_TO_NAME: dict[str, str] = {
    "1": "arts",
    "2": "busters",
    "3": "quick",
}


def normalize_class_name(value: str | None) -> str:
    """把职阶名规范成索引里的英文名；未知值原样返回（去空白）。"""
    text = (value or "").strip()
    if not text:
        return ""
    return CLASS_ALIASES.get(text.lower(), text)


@dataclass(frozen=True)
class ServantEntry:
    """一个从者的索引条目。

    前六个字段保持旧位置参数兼容：
    ``ServantEntry(id, no, name, class_name, rarity)``。
    """

    servant_id: int
    collection_no: int
    name: str  # 日文原名（chaldea 原始数据）
    class_name: str  # 职阶英文名，见 CLASS_ID_TO_NAME
    rarity: int
    name_cn: str = ""  # 中文名（mappingData 的 CN，缺省时回退日文）
    aliases: tuple[str, ...] = ()
    cards: tuple[str, ...] = ()
    atk_max: int = 0

    def __post_init__(self) -> None:
        # frozen=True 时也能安全地做规范化（只在构造期执行一次）。
        object.__setattr__(self, "class_name", normalize_class_name(self.class_name))
        object.__setattr__(self, "aliases", tuple(dict.fromkeys(a for a in self.aliases if a)))

    @property
    def display_name(self) -> str:
        """显示名：优先中文名，回退日文原名。"""
        return self.name_cn or self.name

    @property
    def search_text(self) -> str:
        return " ".join(
            (self.display_name, self.name, self.class_name, str(self.servant_id), *self.aliases)
        ).lower()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.servant_id,
            "no": self.collection_no,
            "name": self.name,
            "name_cn": self.name_cn,
            "aliases": list(self.aliases),
            "class": self.class_name,
            "rarity": self.rarity,
            "cards": list(self.cards),
            "atk_max": self.atk_max,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ServantEntry":
        return cls(
            servant_id=int(raw.get("id") or raw.get("servant_id") or 0),
            collection_no=int(raw.get("no") or raw.get("collectionNo") or 0),
            name=str(raw.get("name") or ""),
            class_name=str(raw.get("class") or raw.get("class_name") or ""),
            rarity=int(raw.get("rarity") or 0),
            name_cn=str(raw.get("name_cn") or ""),
            aliases=tuple(str(x) for x in (raw.get("aliases") or ()) if str(x).strip()),
            cards=tuple(str(x) for x in (raw.get("cards") or ()) if str(x).strip()),
            atk_max=int(raw.get("atk_max") or 0),
        )


class ServantIndex:
    """从者 id → 职阶/稀有度 索引，以及候选集约束。"""

    def __init__(
        self,
        entries: dict[int, ServantEntry],
        meta: dict[str, Any] | None = None,
    ) -> None:
        self._entries = dict(entries)
        self.meta: dict[str, Any] = dict(meta or {})

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, servant_id: int) -> ServantEntry | None:
        try:
            return self._entries.get(int(servant_id))
        except (TypeError, ValueError):
            return None

    def classes(self) -> list[str]:
        present = {e.class_name for e in self._entries.values()}
        order = {name: i for i, name in enumerate(CLASS_ORDER)}
        return sorted(present, key=lambda x: (order.get(x, 99), x))

    def class_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for entry in self._entries.values():
            counts[entry.class_name] = counts.get(entry.class_name, 0) + 1
        return {name: counts[name] for name in self.classes() if name in counts}

    def all_entries(self) -> list[ServantEntry]:
        """全部从者条目（按图鉴号/ID 升序），供配置页面的从者列表/搜索用。"""
        return sorted(
            self._entries.values(),
            key=lambda e: (e.collection_no if e.collection_no > 0 else 10**9, e.servant_id),
        )

    def search(self, query: str, limit: int = 50) -> list[ServantEntry]:
        """按名字/别名/职阶/ID 模糊搜索。

        排序优先级：完全相等 → 前缀 → 包含 → ID；同分按图鉴号。
        空查询返回前 ``limit`` 个。
        """
        q = (query or "").strip().lower()
        entries = self.all_entries()
        if not q:
            return entries[:limit] if limit > 0 else entries

        scored: list[tuple[int, int, int, ServantEntry]] = []
        for e in entries:
            name = e.display_name.lower()
            if q == name or q == e.name.lower():
                score = 0
            elif name.startswith(q) or e.name.lower().startswith(q):
                score = 1
            elif any(a.lower() == q for a in e.aliases):
                score = 1
            elif q in e.search_text:
                score = 2
            else:
                continue
            scored.append((score, e.collection_no, e.servant_id, e))
        scored.sort(key=lambda x: (x[0], x[1], x[2]))
        hits = [x[3] for x in scored]
        return hits[:limit] if limit > 0 else hits

    def candidates(self, class_name: str, rarity: int | None = None) -> list[int]:
        """给定职阶（+可选稀有度），返回候选从者 id 列表。"""
        wanted = normalize_class_name(class_name)
        ids = [
            sid
            for sid, e in self._entries.items()
            if e.class_name == wanted and (rarity is None or e.rarity == rarity)
        ]
        return sorted(ids)

    def to_payload(self) -> dict[str, Any]:
        meta = dict(self.meta)
        meta.setdefault("schema_version", INDEX_SCHEMA_VERSION)
        meta["servant_count"] = len(self)
        meta["class_counts"] = self.class_counts()
        return {
            "schema_version": INDEX_SCHEMA_VERSION,
            "meta": meta,
            "servants": [e.to_dict() for e in self.all_entries()],
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "ServantIndex":
        if not isinstance(payload, dict):
            raise ValueError("索引根节点必须是对象")
        version = int(payload.get("schema_version") or 0)
        if version not in SUPPORTED_INDEX_SCHEMAS:
            raise ValueError(f"不支持的索引 schema_version={version}")
        raw = payload.get("servants")
        if not isinstance(raw, list):
            raise ValueError("索引缺少 servants 数组")
        entries: dict[int, ServantEntry] = {}
        for item in raw:
            if not isinstance(item, dict):
                continue
            entry = ServantEntry.from_dict(item)
            if entry.servant_id <= 0 or not entry.class_name:
                continue
            entries[entry.servant_id] = entry
        meta = payload.get("meta")
        return cls(entries, meta if isinstance(meta, dict) else {})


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


def save_index(index: ServantIndex, path: Path | str) -> Path:
    """原子写入索引 JSON。"""
    target = Path(path)
    _atomic_write_json(target, index.to_payload())
    return target


def default_index_paths() -> list[Path]:
    """按优先级返回索引候选路径：用户数据（热更）→ 打包内置。"""
    from agent.infra.paths import paths as _get_paths  # noqa: PLC0415

    app = _get_paths()
    return [
        app.index / "servant_index.json",
        app.root / "data" / "index" / "servant_index.json",
    ]


def load_index(path: Path | str | None = None) -> ServantIndex | None:
    """读取索引；找不到/损坏/版本过高时返回 None（由调用方降级）。"""
    candidates = [Path(path)] if path is not None else default_index_paths()
    for candidate in candidates:
        target = candidate / "servant_index.json" if candidate.is_dir() else candidate
        if not target.is_file():
            continue
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
            return ServantIndex.from_payload(payload)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
    return None


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _file_md5(path: Path) -> str:
    digest = hashlib.md5()  # noqa: S324 - 只做源文件变更标记，不用于安全校验
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _iter_servant_files(root: Path) -> list[Path]:
    return sorted(root.glob("servants.*.json"), key=lambda p: p.name)


def _split_aliases(name: str) -> tuple[str, ...]:
    """从中文名生成保守别名：全名、括号前主名、按间隔号拆出的前缀。

    只生成 >=2 个字的别名，并去重；不把「阿尔托莉雅」这种可能歧义的
    短名强行当作识别词表（识别仍以官方全名为准）。
    """
    if not name:
        return ()
    out: list[str] = [name]
    base = name
    for sep in ("〔", "（", "("):
        if sep in base:
            base = base.split(sep, 1)[0]
            break
    if base and base != name and len(base) >= 2:
        out.append(base)
    for token in name.replace("・", "·").split("·"):
        token = token.strip()
        if len(token) >= 4 and token not in out:
            out.append(token)
    return tuple(dict.fromkeys(out))


def build_index(
    chaldea_dir: Path | str,
    name_cn_path: Path | str | None = None,
) -> ServantIndex:
    """从 chaldea 导出数据构建索引。

    中文名优先取 ``mappingData.*.json`` / ``mappingPatch.json`` 的
    ``svt_names.CN``；``name_cn_path`` 作为人工补充覆盖。
    """
    root = Path(chaldea_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"chaldea 数据目录不存在: {root}")

    cn_names: dict[str, str] = {}
    for path in sorted(root.glob("mappingData.*.json")) + [root / "mappingPatch.json"]:
        if not path.is_file():
            continue
        try:
            raw = _read_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        for name, translations in (raw.get("svt_names") or {}).items():
            if not isinstance(translations, dict):
                continue
            value = translations.get("CN") or translations.get("TW")
            if value:
                cn_names[str(name)] = str(value)
    if name_cn_path is not None and Path(name_cn_path).is_file():
        try:
            extra = _read_json(Path(name_cn_path))
            if isinstance(extra, dict):
                cn_names.update({str(k): str(v) for k, v in extra.items() if v})
        except (OSError, json.JSONDecodeError):
            pass

    entries: dict[int, ServantEntry] = {}
    source_files: dict[str, str] = {}
    for path in _iter_servant_files(root):
        try:
            data = _read_json(path)
            source_files[path.name] = _file_md5(path)
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, list):
            continue
        for svt in data:
            if not isinstance(svt, dict):
                continue
            if int(svt.get("collectionNo") or 0) <= 0:
                continue
            if svt.get("type") == "enemyCollectionDetail":
                continue
            class_id = int(svt.get("classId") or 0)
            class_name = CLASS_ID_TO_NAME.get(class_id)
            if class_name is None:
                continue
            sid = int(svt.get("id") or 0)
            if sid <= 0:
                continue
            jp_name = str(svt.get("name") or "").strip()
            cn_name = cn_names.get(jp_name, "")
            display = cn_name or jp_name
            cards = tuple(
                CARD_ID_TO_NAME.get(str(card), str(card))
                for card in (svt.get("cards") or ())
            )
            entries[sid] = ServantEntry(
                servant_id=sid,
                collection_no=int(svt.get("collectionNo") or 0),
                name=jp_name,
                name_cn=cn_name,
                class_name=class_name,
                rarity=int(svt.get("rarity") or 0),
                aliases=_split_aliases(display),
                cards=cards,
                atk_max=int(svt.get("atkMax") or 0),
            )

    game: dict[str, Any] = {}
    version_path = root / "version.json"
    if version_path.is_file():
        try:
            version = _read_json(version_path)
            game = {
                "timestamp": version.get("timestamp"),
                "utc": version.get("utc"),
                "minimal_app": version.get("minimalApp"),
            }
        except (OSError, json.JSONDecodeError):
            pass
    meta = {
        "schema_version": INDEX_SCHEMA_VERSION,
        "game": game,
        "source": "chaldea",
        "source_files": source_files,
        "cn_name_count": sum(1 for e in entries.values() if e.name_cn),
    }
    return ServantIndex(entries, meta)


def diff_index_payloads(
    old: dict[str, Any] | None,
    new: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    """比较两份索引 payload，供数据管线打印/落盘变更报告。"""
    old_map = {
        int(item["id"]): item
        for item in ((old or {}).get("servants") or ())
        if isinstance(item, dict) and item.get("id") is not None
    }
    new_map = {
        int(item["id"]): item
        for item in (new.get("servants") or ())
        if isinstance(item, dict) and item.get("id") is not None
    }
    added = [new_map[sid] for sid in sorted(new_map.keys() - old_map.keys())]
    removed = [old_map[sid] for sid in sorted(old_map.keys() - new_map.keys())]
    changed: list[dict[str, Any]] = []
    for sid in sorted(old_map.keys() & new_map.keys()):
        a, b = old_map[sid], new_map[sid]
        keys = ("name", "name_cn", "class", "rarity", "aliases")
        diff = {k: {"old": a.get(k), "new": b.get(k)} for k in keys if a.get(k) != b.get(k)}
        if diff:
            changed.append({"id": sid, "name": b.get("name_cn") or b.get("name"), "diff": diff})
    return {"added": added, "removed": removed, "changed": changed}


def index_checksum(payload: dict[str, Any]) -> str:
    """索引内容校验和（发布 manifest / 本地状态用）。

    排除 ``built_at`` 与 ``checksum`` 自身，保证同一份 chaldea 数据重复构建
    得到相同校验和，便于判断是否真的发生内容变化。
    """
    stable = dict(payload)
    meta = dict(stable.get("meta") or {})
    meta.pop("built_at", None)
    meta.pop("checksum", None)
    stable["meta"] = meta
    canonical = json.dumps(stable, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


__all__ = [
    "CARD_ID_TO_NAME",
    "CLASS_ALIASES",
    "CLASS_ID_TO_NAME",
    "CLASS_ORDER",
    "INDEX_SCHEMA_VERSION",
    "SUPPORTED_INDEX_SCHEMAS",
    "ServantEntry",
    "ServantIndex",
    "build_index",
    "default_index_paths",
    "diff_index_payloads",
    "index_checksum",
    "load_index",
    "normalize_class_name",
    "save_index",
]
