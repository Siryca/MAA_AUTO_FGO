"""概念礼装卡面向量索引的加载入口。

索引由 ``tools/build_ce_face_index.py`` 离线构建，运行时只读
``data/index/ce_face_index.npz``（或热更目录中的同名文件）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

CE_FACE_FILE = "ce_face_index.npz"


def default_ce_face_paths() -> list[Path]:
    from agent.infra.paths import paths as _get_paths  # noqa: PLC0415

    app = _get_paths()
    return [
        app.index / CE_FACE_FILE,
        app.root / "data" / "index" / CE_FACE_FILE,
    ]


def load_ce_face_index(
    path: Path | str | None = None,
) -> tuple[np.ndarray, np.ndarray] | None:
    """返回 ``(ids, faces)``；faces 形状为 ``(N, 29, 64)`` float16。"""
    candidates = [Path(path)] if path is not None else default_ce_face_paths()
    for candidate in candidates:
        target = candidate / CE_FACE_FILE if candidate.is_dir() else candidate
        if not target.is_file():
            continue
        try:
            with np.load(target, allow_pickle=False) as payload:
                ids = np.asarray(payload["ids"], dtype=np.int64)
                faces = np.asarray(payload["faces"], dtype=np.float16)
        except (OSError, ValueError, KeyError):
            continue
        if ids.size and faces.size and ids.shape[0] == faces.shape[0]:
            return ids, faces
    return None


def ce_face_checksum(path: Path | str | None = None) -> str:
    """返回索引文件的 md5，供热更清单使用；找不到时返回空串。"""
    import hashlib  # noqa: PLC0415

    candidates = [Path(path)] if path is not None else default_ce_face_paths()
    for candidate in candidates:
        target = candidate / CE_FACE_FILE if candidate.is_dir() else candidate
        if target.is_file():
            digest = hashlib.md5()  # noqa: S324 - 仅做文件一致性标记
            with target.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    digest.update(chunk)
            return digest.hexdigest()
    return ""


__all__ = [
    "CE_FACE_FILE",
    "ce_face_checksum",
    "default_ce_face_paths",
    "load_ce_face_index",
]
