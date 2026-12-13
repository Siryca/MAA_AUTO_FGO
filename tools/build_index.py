"""从 chaldea 原始导出构建版本化从者索引。

用法（开发机，chaldea 已更新到最新）：

    python tools/build_index.py
    python tools/build_index.py --chaldea G:/FGO_Auto/chaldea/userdata/game
    python tools/build_index.py --check          # 只比对，不写文件
    python tools/build_index.py --strict         # 有移除/数量异常时退出码 1
    python tools/build_index.py --strict --allow-field-changes  # 自动发布：允许字段变化

产物：

- ``data/index/servant_index.json``：运行时索引（也会随包发布）
- ``data/index/chaldea_report.json``：本次相对上一版的增删改报告
- ``assets/resource/base/servant_names_cn.json``：OCR 词表 id → 中文名

**chaldea 更新注意事项**

1. 新从者通常只出现在新的 ``servants.*.json`` 分片里，``mappingData`` 的
   ``svt_names`` 也会一起更新；构建时两者都读。
2. 上游偶尔会临时移除/改名某条数据。``--strict`` 会把「移除」当作失败，
   发布前必须人工确认不是 chaldea 数据回滚。
3. 中文名取 ``CN``，没有 ``CN`` 时回退 ``TW``；两者都没有时保留日文名，
   程序仍可用，只是设置页显示日文。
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

from agent.data.servant_index import (  # noqa: E402
    CLASS_ID_TO_NAME,
    INDEX_SCHEMA_VERSION,
    build_index,
    diff_index_payloads,
    index_checksum,
)

DEFAULT_CHALDEA = Path(os.environ.get("MAA_FGO_CHALDEA_DIR", "G:/FGO_Auto/chaldea/userdata/game"))
DEFAULT_OUT = ROOT / "data" / "index"
DEFAULT_NAMES = ROOT / "assets" / "resource" / "base" / "servant_names_cn.json"

#: 正常账号可见的从者数量下限。低于它通常说明上游分片没下全。
MIN_EXPECTED_SERVANTS = 400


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


def _find_chaldea(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    if DEFAULT_CHALDEA.is_dir():
        return DEFAULT_CHALDEA
    raise SystemExit(
        "找不到 chaldea 数据目录。请用 --chaldea 指定，"
        "或设置环境变量 MAA_FGO_CHALDEA_DIR。"
    )


def _build_payload(index) -> dict:
    payload = index.to_payload()
    meta = payload.setdefault("meta", {})
    game = meta.get("game") or {}
    meta["schema_version"] = INDEX_SCHEMA_VERSION
    meta["built_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta["data_version"] = game.get("utc") or meta["built_at"][:10]
    meta["servant_count"] = len(index)
    # checksum 不包含自身，先算再写。
    meta.pop("checksum", None)
    meta["checksum"] = index_checksum(payload)
    return payload


def _name_map(payload: dict) -> dict[str, str]:
    return {
        str(item["id"]): str(item.get("name_cn") or item.get("name") or "")
        for item in payload.get("servants") or ()
        if item.get("id") is not None
    }


def _load_old(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = _read_json(path)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 chaldea 从者索引")
    parser.add_argument("--chaldea", help="chaldea 的 userdata/game 目录")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="索引输出目录")
    parser.add_argument("--names-out", default=str(DEFAULT_NAMES), help="OCR 词表输出")
    parser.add_argument("--no-names", action="store_true", help="不写 OCR 词表")
    parser.add_argument("--check", action="store_true", help="只比对，不写任何文件")
    parser.add_argument(
        "--allow-field-changes",
        action="store_true",
        help="字段变化只提示，不算 --strict 失败；自动发布用",
    )
    parser.add_argument("--strict", action="store_true", help="有移除/数量异常时退出码 1")
    args = parser.parse_args(argv)

    chaldea = _find_chaldea(args.chaldea)
    out = Path(args.out)
    index_path = out / "servant_index.json"
    report_path = out / "chaldea_report.json"
    names_path = Path(args.names_out)

    index = build_index(chaldea)
    payload = _build_payload(index)
    old = _load_old(index_path)
    diff = diff_index_payloads(old, payload)
    warnings: list[str] = []
    if len(index) < MIN_EXPECTED_SERVANTS:
        warnings.append(f"从者数量 {len(index)} 低于下限 {MIN_EXPECTED_SERVANTS}，检查 chaldea 分片是否完整")
    if diff["removed"]:
        warnings.append(f"相对上一版移除 {len(diff['removed'])} 名从者，确认上游不是回滚")
    if diff["changed"]:
        warnings.append(f"{len(diff['changed'])} 名从者字段发生变化（名字/职阶/星级）")
    unknown_classes = sorted(
        {e.class_name for e in index.all_entries()} - set(CLASS_ID_TO_NAME.values())
    )
    if unknown_classes:
        warnings.append(f"出现未登记职阶：{', '.join(unknown_classes)}")

    report = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chaldea_dir": "chaldea/userdata/game",
        "data_version": payload["meta"].get("data_version"),
        "servant_count": len(index),
        "class_counts": index.class_counts(),
        "cn_name_count": sum(1 for e in index.all_entries() if e.name_cn),
        "added": diff["added"],
        "removed": diff["removed"],
        "changed": diff["changed"],
        "warnings": warnings,
    }

    print(f"chaldea: {chaldea}")
    print(f"从者: {len(index)}（中文名 {report['cn_name_count']}）")
    print("职阶: " + ", ".join(f"{k}={v}" for k, v in index.class_counts().items()))
    if old:
        old_version = str((old.get("meta") or {}).get("data_version") or "")
        new_version = str(payload["meta"].get("data_version") or "")
        if old_version and new_version and new_version < old_version:
            warnings.append(
                f"chaldea data_version 倒退：{new_version} < {old_version}，确认不是上游回滚"
            )
        elif old_version and new_version and new_version == old_version:
            print(f"chaldea 数据版本未变化：{new_version}（本次仅重建索引）")
        print(
            "相对上一版: "
            f"新增 {len(diff['added'])} / 移除 {len(diff['removed'])} / 变更 {len(diff['changed'])}"
        )
        for item in diff["added"][:10]:
            print(f"  + {item.get('id')} {item.get('name_cn') or item.get('name')}")
        for item in diff["removed"][:10]:
            print(f"  - {item.get('id')} {item.get('name_cn') or item.get('name')}")
    else:
        print("上一版索引不存在，本次是全量首次构建")
    for warning in warnings:
        print(f"! {warning}")

    if args.check:
        print("--check：未写任何文件")
        return 0

    _write_json(index_path, payload)
    _write_json(report_path, report)
    if not args.no_names:
        _write_json(names_path, _name_map(payload))
    print(f"已写: {index_path}")
    print(f"已写: {report_path}")
    if not args.no_names:
        print(f"已写: {names_path}")

    if args.strict and (warnings or diff["removed"]):
        strict_warnings = warnings
        if args.allow_field_changes:
            changed_warning = (
                f"{len(diff['changed'])} 名从者字段发生变化（名字/职阶/星级）"
            )
            strict_warnings = [w for w in warnings if w != changed_warning]
        if strict_warnings or diff["removed"]:
            print("--strict：存在警告/移除，退出码 1")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
