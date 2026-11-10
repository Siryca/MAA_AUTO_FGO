"""状态判别：分清「过场中」和「不认识的页面」。

实测动机：宝具演出时全屏特效盖住所有 UI，三个锚点同时掉到 0.80 以下。
如果把这判成「未知页面」并软停，用户每次放宝具都会被打断——而它其实
只需要等两秒。

所以「认不出」必须再分两种：

| 状态 | 判据 | 处置 |
|---|---|---|
| `page` | 有锚点命中 | 正常 |
| `transition` | 全部未命中，但画面仍在变化 | 继续等，用长超时（过场/加载/宝具） |
| `unidentified` | 全部未命中，且画面静止 | 软停，交人工 |

判据只用「帧间差异」判断画面是否在动，这是合法的——要判的就是运动本身。
而 stale（截图是否还活着）只能看 seq/ts，两者不能混。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from agent.infra.frame_source import FrameSource
from agent.vision.matcher import Hit, TemplateLibrary

PAGE = "page"
TRANSITION = "transition"
UNIDENTIFIED = "unidentified"


@dataclass(frozen=True)
class Snapshot:
    state: str
    hit: Hit | None
    best: Hit | None
    scores: dict[str, float]
    moving: bool
    frames: int
    elapsed: float

    @property
    def page(self) -> str | None:
        return self.hit.name if self.hit is not None else None

    def describe(self) -> str:
        if self.hit is not None:
            return f"页面={self.hit.name} 分值={self.hit.score:.4f}"
        top = self.best
        tail = f"最高分 {top.name} {top.score:.4f}" if top else "无候选"
        return f"{self.state}（{'画面在动' if self.moving else '画面静止'}，{tail}）"


def snapshot(
    source: FrameSource,
    library: TemplateLibrary,
    names: list[str] | tuple[str, ...],
    *,
    timeout: float = 2.5,
    diff_tolerance: float = 2.0,
    static_grace: float = 0.6,
    min_interval: float = 0.0,
    stop: Callable[[], bool] | None = None,
) -> Snapshot:
    """连续取帧直到锚点命中或超时，并顺带判断画面是否仍在变化。

    `static_grace` 是「提前认定静止」的窗口：超过这个时长画面一次都没动过，
    就没必要继续等满 timeout——未知静止页要尽早交给人工，而不是空转 30 秒。
    动画/加载则在 grace 内必然产生帧间差异，会继续等到 timeout。
    """
    import numpy as np  # noqa: PLC0415

    start = time.perf_counter()
    frames = 0
    prev = None
    moved_at_least_once = False
    last_best: Hit | None = None
    last_scores: dict[str, float] = {}

    while True:
        if stop is not None and stop():
            break

        frame = source.capture()
        frames += 1
        if frame.image is None:
            if time.perf_counter() - start >= timeout:
                break
            continue

        image = frame.image
        if prev is not None and prev.shape == image.shape:
            diff = float(np.abs(image.astype(np.int16) - prev.astype(np.int16)).mean())
            if diff > diff_tolerance:
                moved_at_least_once = True
        prev = image

        hit, hits = library.first_hit(image, names, seq=frame.seq, ts=frame.ts)
        last_scores = {n: h.score for n, h in hits.items()}
        if hits:
            last_best = max(hits.values(), key=lambda h: h.score)

        if hit is not None:
            return Snapshot(PAGE, hit, last_best, last_scores, moved_at_least_once, frames,
                            time.perf_counter() - start)

        if time.perf_counter() - start >= timeout:
            break

        # 画面从第一帧起就没动过，且已过观察窗口 → 认定为静止未知页，不再空等
        if not moved_at_least_once and (time.perf_counter() - start) >= static_grace:
            break

        if min_interval > 0:
            time.sleep(min_interval)

    state = TRANSITION if moved_at_least_once else UNIDENTIFIED
    return Snapshot(state, None, last_best, last_scores, moved_at_least_once, frames,
                    time.perf_counter() - start)


def wait_until_page(
    source: FrameSource,
    library: TemplateLibrary,
    names: list[str] | tuple[str, ...],
    *,
    transition_timeout: float = 30.0,
    total_timeout: float = 180.0,
    stop: Callable[[], bool] | None = None,
) -> Snapshot:
    """等到出现已知页面。

    transition（画面在动）用较长的总超时，因为它可能是宝具演出；
    unidentified（画面静止又认不出）立刻返回，让上层软停而不是空转。
    """
    start = time.perf_counter()
    while True:
        left = total_timeout - (time.perf_counter() - start)
        if left <= 0:
            return snapshot(source, library, names, timeout=0.1, stop=stop)

        snap = snapshot(
            source, library, names,
            timeout=min(transition_timeout, left),
            stop=stop,
        )
        if snap.state != TRANSITION:
            return snap
        if stop is not None and stop():
            return snap
