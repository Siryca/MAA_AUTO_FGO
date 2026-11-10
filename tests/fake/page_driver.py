"""假页面驱动器 fake（PD-1 ~ PD-14 用）。

预置一条页面序列，每次点击推进一格；所有点击按序记录，
供 PD-14「点击序列 golden」直接断言。零框架，不碰设备。
"""

from __future__ import annotations

from typing import Any

from agent.infra.page import Page


class FakePageDriver:
    def __init__(self, pages: list[Page]) -> None:
        self._pages = list(pages)
        self._index = 0
        self.clicks: list[str] = []

    @property
    def index(self) -> int:
        return self._index

    def _advance(self) -> None:
        if self._index < len(self._pages) - 1:
            self._index += 1

    def current(self) -> Page:
        return self._pages[min(self._index, len(self._pages) - 1)]

    def shoot(self) -> Any:
        return None

    def wait(self, page: Page, timeout: float) -> bool:
        return self.current() is page

    def click_next(self) -> bool:
        self.clicks.append("next")
        self._advance()
        return True

    def click_back(self) -> bool:
        self.clicks.append("back")
        self._advance()
        return True

    def click_top_available(self) -> bool:
        self.clicks.append("top_available")
        self._advance()
        return True

    def enter_next_chapter(self) -> bool:
        self.clicks.append("next_chapter")
        self._advance()
        return True
