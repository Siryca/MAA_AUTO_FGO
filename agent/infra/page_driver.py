"""PageDriver 协议：把页面 IO 与决策逻辑解耦。

为什么放 infra 而不是 agent/custom：
`agent/custom/__init__.py` 会执行 register_all() 并 import 各 custom action，
而那些模块必然 import MaaFW。Python 在 import submodule 前先执行父包 __init__，
所以协议一旦放进 agent/custom/，任何纯内存测试都会把 MaaFW dll 拉起来。

见 docs/qa/test-strategy.md §4
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .page import Page


@runtime_checkable
class PageDriver(Protocol):
    """主线导航需要的最小 IO 面。真机实现与 fake 实现都满足它。"""

    def current(self) -> Page:
        """识别当前页面。识别不出时返回 Page.MAP 之外的兜底由实现决定。"""
        ...

    def shoot(self) -> Any:
        """取一帧原始画面（供落盘与调试）。"""
        ...

    def wait(self, page: Page, timeout: float) -> bool:
        """等待进入指定页面。超时返回 False。"""
        ...

    def click_next(self) -> bool:
        """点击地图上的 NEXT 标记。无可点时返回 False。"""
        ...

    def click_back(self) -> bool:
        """点返回/关闭。"""
        ...

    def click_top_available(self) -> bool:
        """在副本列表里选最上方的可推进项。"""
        ...

    def enter_next_chapter(self) -> bool:
        """本章无 NEXT 时尝试进入下一章节入口。"""
        ...
