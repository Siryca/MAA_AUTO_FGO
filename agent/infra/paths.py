"""统一的路径解析。唯一入口，禁止各模块自己拼 __file__。

见 docs/adr/ADR-002-资源根与超时阶梯.md
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "MAA_AUTO_FGO"


def is_frozen() -> bool:
    """是否为 PyInstaller 打包产物。判据只有这一处。"""
    return bool(getattr(sys, "frozen", False))


def _default_root() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    # src 布局：agent/infra/paths.py -> 上溯三级 = 项目根
    return Path(__file__).resolve().parents[2]


def _default_userdata() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / f".{APP_NAME.lower()}"


@dataclass(frozen=True)
class AppPaths:
    """全部路径的唯一来源。

    只读属性通过 resolve() 一次性确定，运行期不再变化。
    """

    root: Path
    userdata: Path

    @property
    def assets(self) -> Path:
        return self.root / "assets"

    @property
    def resource(self) -> Path:
        return self.assets / "resource"

    @property
    def schema(self) -> Path:
        return self.assets / "schema"

    @property
    def deps(self) -> Path:
        return self.root / "deps"

    @property
    def interface(self) -> Path:
        """只有一份，在程序根目录。"""
        return self.root / "interface.json"

    @property
    def config(self) -> Path:
        return self.userdata / "config"

    @property
    def logs(self) -> Path:
        return self.userdata / "logs"

    @property
    def data(self) -> Path:
        return self.userdata / "data"

    @property
    def pack(self) -> Path:
        return self.data / "pack"

    @property
    def index(self) -> Path:
        return self.data / "index"

    @property
    def hot(self) -> Path:
        """热更根目录。资源 overlay 与更新状态都在这里。"""
        return self.userdata / "hot"

    @property
    def hot_resource(self) -> Path:
        """热更资源包根目录，结构与 ``assets/resource`` 相同。"""
        return self.hot / "resource"

    def resource_file(self, relative: str | Path) -> Path:
        """返回资源文件的最佳路径：热更覆盖优先，安装目录兜底。

        ``relative`` 例如 ``base/templates.json`` 或 ``cn/image/foo.png``。
        """
        rel = Path(relative)
        for root in (self.hot_resource, self.resource):
            candidate = root / rel
            if candidate.is_file():
                return candidate
        return self.resource / rel

    def ensure_userdata(self) -> None:
        """创建用户数据目录。安装目录保持只读，不往里写。"""
        for path in (
            self.userdata,
            self.config,
            self.logs,
            self.data,
            self.pack,
            self.index,
            self.hot,
            self.hot_resource,
        ):
            path.mkdir(parents=True, exist_ok=True)

    @classmethod
    def resolve(cls, root: Path | None = None, userdata: Path | None = None) -> "AppPaths":
        return cls(
            root=(root or _default_root()).resolve(),
            userdata=(userdata or _default_userdata()).resolve(),
        )


_cached: AppPaths | None = None


def paths() -> AppPaths:
    """进程内单例。测试可调用 reset_paths(root=..., userdata=...) 覆盖。"""
    global _cached
    if _cached is None:
        _cached = AppPaths.resolve()
    return _cached


def reset_paths(root: Path | None = None, userdata: Path | None = None) -> AppPaths:
    global _cached
    _cached = AppPaths.resolve(root=root, userdata=userdata)
    return _cached
