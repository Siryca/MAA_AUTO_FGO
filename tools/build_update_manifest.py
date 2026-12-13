"""构建资源/数据热更清单（manifest.json + 可下载文件副本）。

默认只收 **JSON 配置与数据索引**（几 MB），适合热更 pipeline、模板清单、
从者名表、从者索引与数据资源图鉴；图片/模型体积大，用 ``--include-all`` 一并收。

用法：

    python tools/build_update_manifest.py
    python tools/build_update_manifest.py --include-all
    python tools/build_update_manifest.py --version 2026121302 --notes "新从者"
    python tools/build_update_manifest.py --channel canary --out publish/canary
    python tools/build_update_manifest.py --channel stable --out publish/stable --rollout 20

产物：

    <out>/manifest.json
    <out>/resource/base/templates.json
    <out>/data/index/servant_index.json
    <out>/data/index/atlas_index.json
    <out>/data/index/ce_face_index.npz
    ...

发布时把 ``publish/stable`` 与 ``publish/canary`` 推到 ``update`` 分支；
客户端默认从 ``raw.githubusercontent.com`` 和 jsDelivr 两个源拉取。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.version import APP_VERSION  # noqa: E402

DEFAULT_ASSETS = ROOT / "assets" / "resource"
DEFAULT_DATA = ROOT / "data"
DEFAULT_OUT = ROOT / "update"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_payload(src: Path, dest: Path) -> None:
    """复制发布文件；JSON 统一成 LF，保证 Windows/Linux 产出的哈希一致。"""
    if src.suffix.lower() == ".json":
        dest.write_bytes(src.read_bytes().replace(b"\r\n", b"\n"))
    else:
        shutil.copy2(src, dest)


def _selected_files(
    assets: Path,
    data: Path,
    *,
    include_all: bool,
) -> list[tuple[str, Path]]:
    """返回 [(清单 key, 源文件)]。key 以 resource/ 或 data/ 开头。"""
    out: list[tuple[str, Path]] = []
    if assets.is_dir():
        for path in sorted(assets.rglob("*")):
            if not path.is_file():
                continue
            if not include_all and path.suffix.lower() != ".json":
                continue
            rel = path.relative_to(assets).as_posix()
            out.append((f"resource/{rel}", path))
    index = data / "index" / "servant_index.json"
    if index.is_file():
        out.append(("data/index/servant_index.json", index))
    atlas = data / "index" / "atlas_index.json"
    if atlas.is_file():
        out.append(("data/index/atlas_index.json", atlas))
    ce_faces = data / "index" / "ce_face_index.npz"
    if ce_faces.is_file():
        out.append(("data/index/ce_face_index.npz", ce_faces))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建资源/数据热更清单")
    parser.add_argument("--assets", default=str(DEFAULT_ASSETS))
    parser.add_argument("--data", default=str(DEFAULT_DATA))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--version", type=int, default=0, help="资源版本号；默认按时间生成")
    parser.add_argument("--min-app-version", default=APP_VERSION)
    parser.add_argument("--channel", choices=("stable", "canary"), default="stable")
    parser.add_argument(
        "--rollout",
        type=int,
        default=100,
        help="stable 通道灰度比例 0~100；canary 通常为 100",
    )
    parser.add_argument(
        "--rollout-salt",
        default="maa-fgo",
        help="灰度分桶盐；同一 salt 下同一安装保持同一桶",
    )
    parser.add_argument("--notes", default="")
    parser.add_argument("--include-all", action="store_true", help="图片/模型也一起收")
    args = parser.parse_args(argv)

    if not 0 <= args.rollout <= 100:
        print("--rollout 必须在 0~100 之间")
        return 2

    assets = Path(args.assets)
    data = Path(args.data)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    selected = _selected_files(assets, data, include_all=args.include_all)
    if not selected:
        print("没有找到可发布文件")
        return 1

    files: dict[str, dict[str, object]] = {}
    total = 0
    for key, src in selected:
        dest = out / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        _copy_payload(src, dest)
        size = dest.stat().st_size
        files[key] = {"sha256": _sha256(dest), "size": size}
        total += size

    version = args.version or int(datetime.now().strftime("%Y%m%d%H%M"))
    manifest = {
        "schema_version": 1,
        "channel": args.channel,
        "resource_version": version,
        "min_app_version": str(args.min_app_version),
        "released_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rollout": args.rollout,
        "rollout_salt": args.rollout_salt,
        "notes": args.notes or "资源与数据热更",
        "files": files,
    }
    manifest_path = out / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"清单: {manifest_path}")
    print(f"文件: {len(files)} 个，{total / 1048576:.2f} MB")
    for key in sorted(files):
        print(f"  {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
