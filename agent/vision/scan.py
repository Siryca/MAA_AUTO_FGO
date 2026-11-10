"""列表扫描：滑一次、比一帧、见到目标就停，见到边界就反向。

为什么不靠「滑 N 次再找」：
    FGO 的许多列表随版本增删条目，固定次数要么不够要么滑过头；
    更麻烦的是**不同列表的滑动方向语义相反**（有的向下逐条，有的向上），
    靠猜只会在某个界面上翻车一次，而且很难复现。

可靠的做法只有一个：**每滑一次都重新识别，并用帧间差异判断是否到边界**。
到边界意味着"这个方向上已经没有更多内容"，此时要么命中，要么换方向。

这条逻辑放在 Python 而不是 pipeline JSON：pipeline 没有"比较前后两帧"的
能力，只能用 max_hit 硬猜次数。凡是需要"根据画面变化决定下一步"的循环，
都归 Python。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from agent.infra.frame_source import FrameSource
from agent.vision.matcher import Hit, TemplateLibrary
from agent.vision.watcher import wait_freeze

# 帧间平均绝对差低于此值即认为画面不再变化（已到列表边界）
BOUNDARY_TOLERANCE = 1.5


@dataclass(frozen=True)
class ScanResult:
    hit: Hit | None
    steps: int
    boundaries: tuple[str, ...]
    """到达过边界的方向，用于诊断「是不是这个列表里根本没有目标」。"""
    elapsed: float

    @property
    def found(self) -> bool:
        return self.hit is not None

    def describe(self) -> str:
        if self.hit is not None:
            return f"命中 {self.hit.name} {self.hit.score:.4f} @{self.hit.center}（{self.steps} 步）"
        return f"未找到（{self.steps} 步，到达边界: {'/'.join(self.boundaries) or '无'}）"


def scan_list(
    source: FrameSource,
    library: TemplateLibrary,
    name: str,
    *,
    swipe_back: Callable[[], None],
    swipe_forward: Callable[[], None],
    max_steps: int = 10,
    tolerance: float = BOUNDARY_TOLERANCE,
    stop: Callable[[], bool] | None = None,
) -> ScanResult:
    """在当前列表里找目标模板。

    `swipe_back` / `swipe_forward` 是两个方向的滑动动作。先沿 back 方向滑到边界
    （通常是列表顶部），再沿 forward 方向扫一遍，保证覆盖整个列表且只走一遍。
    """
    import numpy as np  # noqa: PLC0415

    start = time.perf_counter()
    steps = 0
    boundaries: list[str] = []

    def look() -> Hit | None:
        frame = source.capture()
        if frame.image is None:
            return None
        hit = library.match(frame.image, name, seq=frame.seq, ts=frame.ts)
        return hit if hit.matched else None

    hit = look()
    if hit is not None:
        return ScanResult(hit, 0, (), time.perf_counter() - start)

    for label, swipe in (("back", swipe_back), ("forward", swipe_forward)):
        direction_steps = 0
        while direction_steps < max_steps:
            if stop is not None and stop():
                return ScanResult(None, steps, tuple(boundaries), time.perf_counter() - start)

            before = source.latest(max_age=0.1)
            swipe()
            steps += 1
            direction_steps += 1
            wait_freeze(source, stable_ms=250, timeout=3.0, stop=stop)

            after = source.capture()
            if after.image is None or before.image is None:
                continue

            if before.image.shape == after.image.shape:
                diff = float(
                    np.abs(after.image.astype(np.int16) - before.image.astype(np.int16)).mean()
                )
                if diff <= tolerance:
                    boundaries.append(label)
                    break

            hit = look()
            if hit is not None:
                return ScanResult(hit, steps, tuple(boundaries), time.perf_counter() - start)

    return ScanResult(None, steps, tuple(boundaries), time.perf_counter() - start)
