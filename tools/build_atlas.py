"""从 chaldea 构建数据资源图鉴索引。

用法：

    python tools/build_atlas.py
    python tools/build_atlas.py --chaldea G:/FGO_Auto/chaldea/userdata/game
    python tools/build_atlas.py --check
    python tools/build_atlas.py --strict

产物：

- ``data/index/atlas_index.json``：图鉴页运行时索引
- ``data/index/atlas_report.json``：相对上一版的数量/增删报告
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.data.atlas_index import (  # noqa: E402
    ATLAS_KINDS,
    ATLAS_KIND_LABELS,
    ATLAS_SCHEMA_VERSION,
    AtlasIndex,
    atlas_checksum,
    build_atlas,
)

DEFAULT_CHALDEA = Path(os.environ.get("MAA_FGO_CHALDEA_DIR", "G:/FGO_Auto/chaldea/userdata/game"))
DEFAULT_OUT = ROOT / "data" / "index"

#: 低于这些数量通常说明某个分片没下全。
MIN_EXPECTED = {
    "servant": 400,
    "craft_essence": 2000,
    "command_code": 200,
    "item": 1000,
    "mystic_code": 20,
    "quest": 300,
}


def _read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(tmp, path)


def _build_payload(index: AtlasIndex) -> dict:
    payload = index.to_payload()
    meta = payload.setdefault("meta", {})
    meta["schema_version"] = ATLAS_SCHEMA_VERSION
    meta["built_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta["entry_count"] = len(index)
    meta.pop("checksum", None)
    meta["checksum"] = atlas_checksum(payload)
    return payload


def _diff(old: dict | None, new: dict) -> dict:
    old_entries = (old or {}).get("entries") or {}
    new_entries = new.get("entries") or {}

    def summary(item: dict) -> dict:
        return {
            "id": item.get("id"),
            "no": item.get("no"),
            "name": item.get("name_cn") or item.get("name"),
            "subtitle": item.get("subtitle"),
        }

    result: dict[str, dict] = {}
    for kind in ATLAS_KINDS:
        old_map = {
            int(item["id"]): item
            for item in old_entries.get(kind, [])
            if isinstance(item, dict) and item.get("id") is not None
        }
        new_map = {
            int(item["id"]): item
            for item in new_entries.get(kind, [])
            if isinstance(item, dict) and item.get("id") is not None
        }
        added = [summary(new_map[key]) for key in sorted(new_map.keys() - old_map.keys())]
        removed = [summary(old_map[key]) for key in sorted(old_map.keys() - new_map.keys())]
        changed = []
        for key in sorted(old_map.keys() & new_map.keys()):
            before, after = old_map[key], new_map[key]
            keys = ("name", "name_cn", "subtitle", "description", "rarity", "fields", "tags", "image")
            diff = {name: {"old": before.get(name), "new": after.get(name)} for name in keys if before.get(name) != after.get(name)}
            if diff:
                changed.append({"id": key, "name": after.get("name_cn") or after.get("name"), "diff": diff})
        result[kind] = {"added": added, "removed": removed, "changed": changed}
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 chaldea 数据资源图鉴索引")
    parser.add_argument("--chaldea", help="chaldea 的 userdata/game 目录")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="索引输出目录")
    parser.add_argument("--check", action="store_true", help="只比对，不写任何文件")
    parser.add_argument("--strict", action="store_true", help="数量异常/有移除时退出码 1")
    args = parser.parse_args(argv)

    chaldea = Path(args.chaldea) if args.chaldea else DEFAULT_CHALDEA
    if not chaldea.is_dir():
        print(f"找不到 chaldea 数据目录: {chaldea}")
        return 1

    out = Path(args.out)
    index_path = out / "atlas_index.json"
    report_path = out / "atlas_report.json"
    index = build_atlas(chaldea)
    payload = _build_payload(index)
    old = None
    if index_path.is_file():
        try:
            candidate = _read_json(index_path)
            old = candidate if isinstance(candidate, dict) else None
        except (OSError, ValueError):
            old = None
    diff = _diff(old, payload)

    warnings: list[str] = []
    counts = index.counts()
    for kind in ATLAS_KINDS:
        if counts[kind] < MIN_EXPECTED[kind]:
            warnings.append(
                f"{ATLAS_KIND_LABELS[kind]}数量 {counts[kind]} 低于下限 {MIN_EXPECTED[kind]}，检查 chaldea 分片"
            )
    for kind in ATLAS_KINDS:
        if diff[kind]["removed"]:
            warnings.append(
                f"{ATLAS_KIND_LABELS[kind]}相对上一版移除 {len(diff[kind]['removed'])} 条，确认上游不是回滚"
            )

    report = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chaldea_dir": "chaldea/userdata/game",
        "data_version": payload["meta"].get("data_version"),
        "counts": counts,
        "added": {kind: diff[kind]["added"] for kind in ATLAS_KINDS},
        "removed": {kind: diff[kind]["removed"] for kind in ATLAS_KINDS},
        "changed": {kind: diff[kind]["changed"] for kind in ATLAS_KINDS},
        "warnings": warnings,
    }

    print(f"chaldea: {chaldea}")
    print(f"图鉴: {len(index)} 条 · 数据版本 {payload['meta'].get('data_version') or '未知'}")
    for kind in ATLAS_KINDS:
        print(f"  {ATLAS_KIND_LABELS[kind]}: {counts[kind]}")
    if old:
        for kind in ATLAS_KINDS:
            print(
                f"  {ATLAS_KIND_LABELS[kind]}增删改: "
                f"+{len(diff[kind]['added'])} / -{len(diff[kind]['removed'])} / ~{len(diff[kind]['changed'])}"
            )
    else:
        print("上一版图鉴索引不存在，本次是全量首次构建")
    for warning in warnings:
        print(f"! {warning}")

    if args.check:
        print("--check：未写任何文件")
        return 0

    _write_json(index_path, payload)
    _write_json(report_path, report)
    print(f"已写: {index_path}")
    print(f"已写: {report_path}")

    if args.strict and warnings:
        print("--strict：存在警告/移除，退出码 1")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
