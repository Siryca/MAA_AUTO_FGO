"""资源与数据热更客户端。

设计原则（见 docs/03、docs/09-F09）：

1. **清单驱动**：服务端只发布 ``manifest.json``，客户端按文件 sha256 比对；
2. **全批成功才切换**：先下载到 staging，全部校验通过后才 ``os.replace``；
3. **失败不动旧版本**：任何下载/校验失败都清理 staging，旧文件原样保留；
4. **多源 fallback**：GitHub raw 在国内经常不可达，按顺序换源；
5. **资源与数据分开落盘**：
   - ``resource/...`` → ``userdata/hot/resource/...``（MaaFW 与 Python 模板的 overlay）
   - ``data/...`` → ``userdata/data/...``（从者索引等游戏知识）

清单示例::

    {
      "schema_version": 1,
      "channel": "stable",
      "resource_version": 2026121301,
      "min_app_version": "0.5.0",
      "files": {
        "resource/base/templates.json": {"sha256": "…64位…", "size": 1234},
        "data/index/servant_index.json": {"sha256": "…64位…", "size": 4567}
      }
    }

文件 URL 默认与清单同目录、按 key 相对定位；也可以在条目里写 ``url``。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable
from urllib.parse import urljoin

from agent.version import APP_VERSION, version_at_least

#: 默认清单源。第一个是 GitHub raw，第二个是 jsDelivr 镜像。
DEFAULT_MANIFEST_URLS: tuple[str, ...] = (
    "https://raw.githubusercontent.com/Siryca/MAA_AUTO_FGO/main/update/manifest.json",
    "https://cdn.jsdelivr.net/gh/Siryca/MAA_AUTO_FGO@main/update/manifest.json",
)


def manifest_sources() -> list[str]:
    """本地清单优先（开发/离线包），再走远端源。"""
    from agent.infra.paths import paths as _get_paths  # noqa: PLC0415

    app = _get_paths()
    sources: list[str] = []
    for local in (app.hot / "manifest.json", app.root / "update" / "manifest.json"):
        if local.is_file():
            sources.append(local.as_uri())
    sources.extend(DEFAULT_MANIFEST_URLS)
    return sources

MANIFEST_SCHEMA_VERSION = 1
_HTTP_TIMEOUT = 12
_SHA256_HEX = set("0123456789abcdef")


class ManifestError(RuntimeError):
    """清单/下载/校验失败。"""


@dataclass(frozen=True)
class RemoteFile:
    key: str
    url: str
    sha256: str
    size: int


@dataclass(frozen=True)
class UpdateManifest:
    schema_version: int
    channel: str
    resource_version: int | str
    min_app_version: str
    released_at: str
    notes: str
    files: dict[str, RemoteFile]
    source_url: str = ""

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.files.values())


@dataclass
class UpdatePlan:
    manifest: UpdateManifest
    changed: list[RemoteFile] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.changed)

    @property
    def has_update(self) -> bool:
        return bool(self.changed)


@dataclass(frozen=True)
class UpdateResult:
    updated_files: int
    downloaded_bytes: int
    resource_version: int | str
    applied_at: str


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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


def _normalize_key(key: str) -> str:
    text = str(key or "").replace("\\", "/").strip()
    if not text:
        raise ManifestError("清单文件 key 为空")
    path = PurePosixPath(text)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ManifestError(f"非法清单文件路径: {key!r}")
    if not (text.startswith("resource/") or text.startswith("data/")):
        raise ManifestError(
            f"清单文件必须以 resource/ 或 data/ 开头: {key!r}"
        )
    return text


def _looks_sha256(value: str) -> bool:
    return len(value) == 64 and all(ch in _SHA256_HEX for ch in value.lower())


def parse_manifest(
    payload: Any,
    *,
    source_url: str = "",
    app_version: str = APP_VERSION,
) -> UpdateManifest:
    """解析并校验清单；不联网，便于单测。"""
    if not isinstance(payload, dict):
        raise ManifestError("manifest 根节点必须是对象")
    schema = int(payload.get("schema_version") or 0)
    if schema != MANIFEST_SCHEMA_VERSION:
        raise ManifestError(f"不支持的 manifest schema_version={schema}")
    min_version = str(payload.get("min_app_version") or "")
    if min_version and not version_at_least(app_version, min_version):
        raise ManifestError(
            f"清单要求程序 >= {min_version}，当前 {app_version}，请更新程序"
        )
    raw_files = payload.get("files")
    if not isinstance(raw_files, dict) or not raw_files:
        raise ManifestError("manifest.files 必须是非空对象")

    files: dict[str, RemoteFile] = {}
    for raw_key, raw_meta in raw_files.items():
        if not isinstance(raw_meta, dict):
            raise ManifestError(f"文件元信息必须是对象: {raw_key!r}")
        key = _normalize_key(str(raw_key))
        digest = str(raw_meta.get("sha256") or "").lower()
        if not _looks_sha256(digest):
            raise ManifestError(f"文件 sha256 非法: {key}")
        try:
            size = int(raw_meta.get("size"))
        except (TypeError, ValueError) as exc:
            raise ManifestError(f"文件 size 非法: {key}") from exc
        if size < 0:
            raise ManifestError(f"文件 size 不能为负: {key}")
        url = str(raw_meta.get("url") or key)
        files[key] = RemoteFile(
            key=key,
            url=urljoin(source_url, url) if source_url else url,
            sha256=digest,
            size=size,
        )
    return UpdateManifest(
        schema_version=schema,
        channel=str(payload.get("channel") or "stable"),
        resource_version=payload.get("resource_version", 0),
        min_app_version=min_version,
        released_at=str(payload.get("released_at") or ""),
        notes=str(payload.get("notes") or ""),
        files=files,
        source_url=source_url,
    )


class ResourceUpdater:
    """资源/数据热更客户端。"""

    def __init__(
        self,
        hot_root: Path | str | None = None,
        data_root: Path | str | None = None,
        *,
        state_path: Path | str | None = None,
        app_version: str = APP_VERSION,
        opener: Callable[..., Any] | None = None,
        timeout: float = _HTTP_TIMEOUT,
    ) -> None:
        if hot_root is None or data_root is None:
            from agent.infra.paths import paths as _get_paths  # noqa: PLC0415

            app = _get_paths()
            hot_root = hot_root or app.hot
            data_root = data_root or app.data
        self.hot_root = Path(hot_root)
        self.data_root = Path(data_root)
        self.resource_root = self.hot_root / "resource"
        self.state_path = Path(state_path) if state_path else self.hot_root / "update_state.json"
        self.app_version = app_version
        self._opener = opener
        self._timeout = timeout

    # ---------------------------------------------------------------- 路径
    def destination_for(self, key: str) -> Path:
        key = _normalize_key(key)
        path = PurePosixPath(key)
        if path.parts[0] == "resource":
            return self.resource_root.joinpath(*path.parts[1:])
        return self.data_root.joinpath(*path.parts[1:])

    def read_state(self) -> dict[str, Any]:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    # ---------------------------------------------------------------- 网络
    def _urlopen(self, url: str):
        if self._opener is not None:
            try:
                return self._opener(url, timeout=self._timeout)
            except TypeError:
                return self._opener(url)
        request = urllib.request.Request(
            url,
            headers={"User-Agent": f"MAA_AUTO_FGO/{self.app_version}"},
        )
        return urllib.request.urlopen(request, timeout=self._timeout)  # noqa: S310

    def fetch_manifest(
        self,
        urls: Iterable[str] | str = DEFAULT_MANIFEST_URLS,
    ) -> tuple[UpdateManifest, str]:
        """依次尝试多个源，返回 (manifest, 成功的 URL)。"""
        candidates = [urls] if isinstance(urls, str) else list(urls)
        errors: list[str] = []
        for url in candidates:
            try:
                with self._urlopen(url) as response:
                    raw = response.read()
                    final_url = getattr(response, "geturl", lambda: url)() or url
                payload = json.loads(raw.decode("utf-8"))
                manifest = parse_manifest(
                    payload,
                    source_url=final_url,
                    app_version=self.app_version,
                )
                return manifest, final_url
            except Exception as exc:  # noqa: BLE001 - 换源继续
                errors.append(f"{url}: {exc}")
        raise ManifestError("所有清单源都失败：" + " | ".join(errors))

    # ---------------------------------------------------------------- 比对
    def check(self, manifest: UpdateManifest) -> UpdatePlan:
        state = self.read_state()
        state_files = state.get("files") if isinstance(state.get("files"), dict) else {}
        changed: list[RemoteFile] = []
        for key, item in manifest.files.items():
            target = self.destination_for(key)
            if not target.is_file() or target.stat().st_size != item.size:
                changed.append(item)
                continue
            cached = state_files.get(key)
            if isinstance(cached, dict) and cached.get("sha256") == item.sha256:
                continue
            if _sha256_file(target) == item.sha256:
                continue
            changed.append(item)
        return UpdatePlan(manifest=manifest, changed=changed)

    # ---------------------------------------------------------------- 应用
    def apply(self, plan: UpdatePlan) -> UpdateResult:
        manifest = plan.manifest
        if not plan.changed:
            return UpdateResult(0, 0, manifest.resource_version, _now_iso())

        self.hot_root.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=str(self.hot_root)))
        replaced: list[tuple[Path, Path | None]] = []
        try:
            downloads: list[tuple[RemoteFile, Path, Path]] = []
            downloaded_bytes = 0
            for item in plan.changed:
                target = self.destination_for(item.key)
                tmp = staging / "download" / PurePosixPath(item.key)
                tmp.parent.mkdir(parents=True, exist_ok=True)
                self._download(item, tmp)
                downloads.append((item, tmp, target))
                downloaded_bytes += item.size

            # 先备份旧文件，再统一替换；任何一步失败都能回滚。
            backup_root = staging / "backup"
            for _item, tmp, target in downloads:
                backup: Path | None = None
                if target.exists():
                    backup = backup_root / PurePosixPath(_item.key)
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, backup)
                replaced.append((target, backup))
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(tmp, target)

            state = {
                "schema_version": 1,
                "channel": manifest.channel,
                "resource_version": manifest.resource_version,
                "applied_at": _now_iso(),
                "manifest_url": manifest.source_url,
                "files": {
                    key: {"sha256": item.sha256, "size": item.size}
                    for key, item in manifest.files.items()
                },
            }
            _atomic_write_json(self.state_path, state)
            return UpdateResult(
                updated_files=len(downloads),
                downloaded_bytes=downloaded_bytes,
                resource_version=manifest.resource_version,
                applied_at=state["applied_at"],
            )
        except BaseException:
            # 回滚已经替换过的文件；没有旧文件的目标删除。
            for target, backup in reversed(replaced):
                try:
                    if backup is not None and backup.is_file():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(backup, target)
                    elif target.exists():
                        target.unlink()
                except OSError:
                    pass
            raise
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _download(self, item: RemoteFile, target: Path) -> None:
        digest = hashlib.sha256()
        size = 0
        try:
            with self._urlopen(item.url) as response, target.open("wb") as fh:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
        except Exception as exc:  # noqa: BLE001
            raise ManifestError(f"下载失败 {item.key}: {exc}") from exc
        if size != item.size:
            raise ManifestError(f"文件大小不符 {item.key}: {size} != {item.size}")
        if digest.hexdigest() != item.sha256:
            raise ManifestError(f"文件 sha256 不符 {item.key}")

    # ---------------------------------------------------------------- 便捷
    def check_and_apply(
        self,
        urls: Iterable[str] | str = DEFAULT_MANIFEST_URLS,
    ) -> tuple[UpdateManifest, UpdatePlan, UpdateResult]:
        manifest, _url = self.fetch_manifest(urls)
        plan = self.check(manifest)
        result = self.apply(plan)
        return manifest, plan, result


__all__ = [
    "DEFAULT_MANIFEST_URLS",
    "ManifestError",
    "RemoteFile",
    "ResourceUpdater",
    "UpdateManifest",
    "UpdatePlan",
    "UpdateResult",
    "parse_manifest",
]
