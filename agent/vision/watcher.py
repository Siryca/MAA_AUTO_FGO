"""短间隔截图识别循环。

这是「不用固定 sleep」的核心：每一轮 = 截一帧 + 在同一帧上匹配全部候选模板。
循环之间不插入固定延时，识别完立刻下一帧。MAA 与 MaaFgo 的差别不在于
「有没有循环」，而在于：

| 环节 | 固定 sleep 轮询 | 本模块 |
|---|---|---|
| 帧间隔 | 硬编码 1s | 由截图耗时决定，约 10–30ms |
| 每轮匹配数 | 通常 1 个 | 全部候选，一次决策一帧 |
| 等待方式 | 睡够时间再试 | 命中即返回，不睡 |

两点必须守住：

1. **一次决策只截一帧。** 同一轮的多个 ROI 打在同一帧上。分多次截图会让
   「技能面板已开」和「手牌已出现」基于不同时刻的画面，判出互相矛盾的状态。
2. **循环之间不 sleep。** 唯一的延时是最小间隔下限，用于防止把模拟器打满，
   默认 0。真正的节流靠 ROI 把单轮耗时压下来，而不是靠睡。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from agent.infra.frame_source import FrameSource
from agent.vision.matcher import Hit, TemplateLibrary


@dataclass(frozen=True)
class WatchResult:
    hit: Hit | None
    frames: int
    elapsed: float
    reason: str
    """hit / timeout / stopped / error"""
    cycle_ms: float
    detail: str = ""
    history: tuple[Hit, ...] = field(default=())

    @property
    def ok(self) -> bool:
        return self.hit is not None


def watch(
    source: FrameSource,
    library: TemplateLibrary,
    names: list[str] | tuple[str, ...],
    *,
    timeout: float = 6.0,
    min_interval: float = 0.0,
    stop: Callable[[], bool] | None = None,
    on_miss: Callable[[int, dict[str, Hit]], None] | None = None,
) -> WatchResult:
    """短间隔循环，直到任一模板命中或超时。

    names 的顺序即优先级：调用方按「最可能出现的页面」排，先命中的先返回，
    语义与 MaaFW 的 next 列表一致。
    """
    if not names:
        return WatchResult(None, 0, 0.0, "error", 0.0, "候选列表为空")

    start = time.perf_counter()
    frames = 0
    last_cycle = 0.0

    while True:
        if stop is not None and stop():
            elapsed = time.perf_counter() - start
            return WatchResult(
                None, frames, elapsed, "stopped",
                (elapsed / frames * 1000) if frames else 0.0,
                f"在第 {frames} 帧收到停止信号",
            )

        cycle_start = time.perf_counter()
        frame = source.capture()
        frames += 1

        if frame.image is None:
            elapsed = time.perf_counter() - start
            if elapsed >= timeout:
                return WatchResult(None, frames, elapsed, "error",
                                   (elapsed / frames * 1000), "连续截图失败")
            last_cycle = (time.perf_counter() - cycle_start) * 1000
            _throttle(min_interval, last_cycle)
            continue

        hit, hits = library.first_hit(frame.image, names, seq=frame.seq, ts=frame.ts)
        last_cycle = (time.perf_counter() - cycle_start) * 1000

        if hit is not None:
            elapsed = time.perf_counter() - start
            return WatchResult(hit, frames, elapsed, "hit", last_cycle,
                               f"命中 {hit.name} 分值 {hit.score:.4f}")

        if on_miss is not None:
            on_miss(frames, hits)

        elapsed = time.perf_counter() - start
        if elapsed >= timeout:
            best = max(hits.values(), key=lambda h: h.score, default=None)
            detail = f"超时，最高分 {best.name} {best.score:.4f}" if best else "超时，无候选"
            return WatchResult(None, frames, elapsed, "timeout", last_cycle, detail)

        _throttle(min_interval, last_cycle)


def wait_freeze(
    source: FrameSource,
    *,
    stable_ms: float = 300.0,
    timeout: float = 8.0,
    tolerance: float = 2.0,
    min_interval: float = 0.0,
    stop: Callable[[], bool] | None = None,
) -> tuple[bool, int, float]:
    """等画面稳定（连续 stable_ms 内帧间差异小于 tolerance）。

    用途：滑动/点击之后需要「等动画放完」但又不知道会到哪一页的场景。
    注意与 stale 判据的区别：这里的像素比对是合法的，因为要判的就是
    「画面是否还在动」；而 stale 判的是「截图是否还活着」，只能看 seq/ts。
    """
    import numpy as np  # noqa: PLC0415

    start = time.perf_counter()
    frames = 0
    prev = None
    stable_since = None

    while True:
        if stop is not None and stop():
            return False, frames, time.perf_counter() - start

        frame = source.capture()
        frames += 1
        if frame.image is None:
            prev = None
            stable_since = None
            if time.perf_counter() - start >= timeout:
                return False, frames, time.perf_counter() - start
            continue

        image = frame.image
        if prev is not None and prev.shape == image.shape:
            diff = float(np.abs(image.astype(np.int16) - prev.astype(np.int16)).mean())
            if diff <= tolerance:
                if stable_since is None:
                    stable_since = time.perf_counter()
                elif (time.perf_counter() - stable_since) * 1000 >= stable_ms:
                    return True, frames, time.perf_counter() - start
            else:
                stable_since = None
        prev = image

        if time.perf_counter() - start >= timeout:
            return False, frames, time.perf_counter() - start

        _throttle(min_interval, 0.0)


def _throttle(min_interval: float, last_cycle_ms: float) -> None:
    """唯一允许的延时：保证两轮之间至少间隔 min_interval 秒。"""
    if min_interval <= 0:
        return
    spare = min_interval * 1000 - last_cycle_ms
    if spare > 0:
        time.sleep(spare / 1000)
