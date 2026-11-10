"""画面静止等待：用「等画面不动」替代「猜毫秒数」。

背景（两晚实机踩出来的）：同一个动作内部的两下点击之间必须等界面稳定，否则第二下
会被动画吞掉。我们先后猜过三个常量——

    CARD_SETTLE_S = 0.35   连点 3 张卡，第 2 下被吞
    SKILL_SETTLE_S = 0.55  7 个技能连放，只成 3 个
    MENU_SETTLE_S = 0.45   御主技能面板展开

猜毫秒数的两个毛病：短了丢点击，长了白等。而 MaaFramework 本来就有「等画面静止」：

- **生产路径**用 `Context.wait_freezes`（框架原生，`ContextFreezeSettler`）；
- **工具与测试**没有 MaaFW Context，用两次截图比对实现的 `FrameFreezeSettler`。

两者都返回 bool：True = 画面已静止，False = 超时仍未静止（调用方可据此记日志或重试）。
"""

from __future__ import annotations

import time
from typing import Any, Callable

from agent.infra.logging import get_logger

log = get_logger("battle.settle")

# 静止判定：连续这么多毫秒画面没有明显变化，就算稳定。
DEFAULT_STABLE_MS = 150
# 单次等待上限：超过就放弃（fail-open，交给下一步的感知去发现异常）。
DEFAULT_TIMEOUT_MS = 3000
# 轮询间隔：越小越灵敏，但截图有成本。
DEFAULT_POLL_MS = 60
# 结构相似度阈值（1 - 平均绝对差）。0.9985 对应「几乎完全一致」。
DEFAULT_THRESHOLD = 0.9985
# 比对用的小图尺寸：降到这个尺寸再做差，既快又对压缩噪声不敏感。
_COMPARE_SIZE = (320, 180)

Settle = Callable[[], bool]


class ContextFreezeSettler:
    """MaaFW 原生实现：`Context.wait_freezes`（生产路径用这个）。

    `target=True` 表示等整屏静止。战斗画面纹理丰富，整屏判定比取小区域更稳
    （空白区域的截图噪声会让「静止」判不出来）。
    """

    def __init__(
        self,
        mfa_context: Any,
        stable_ms: int = DEFAULT_STABLE_MS,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
        poll_ms: int = DEFAULT_POLL_MS,
    ) -> None:
        self._ctx = mfa_context
        self._stable_ms = int(stable_ms)
        self._timeout_ms = int(timeout_ms)
        self._poll_ms = int(poll_ms)

    def __call__(self) -> bool:
        try:
            from maa.pipeline import JWaitFreezes  # noqa: PLC0415

            param = JWaitFreezes(
                time=self._stable_ms,
                target=True,
                rate_limit=self._poll_ms,
                timeout=self._timeout_ms,
            )
            return bool(
                self._ctx.wait_freezes(time=0, box=None, wait_freezes_param=param)
            )
        except Exception:  # noqa: BLE001
            # 框架调用失败不该让整场战斗崩掉：记一条日志，退化为「不等」。
            log.warning("wait_freezes 调用失败，本次跳过等待", exc_info=True)
            return False


class FrameFreezeSettler:
    """纯 Python 实现：连拍两帧比对，用于工具与测试。

    没有 MaaFW Context 时（`tools/battle_probe.py`、单测）用这个。判定方式与框架一致：
    连续 `stable_ms` 内画面差异都小于阈值 → 静止。
    """

    def __init__(
        self,
        screencap: Callable[[], Any],
        sleep: Callable[[float], None] = time.sleep,
        stable_ms: int = DEFAULT_STABLE_MS,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
        poll_ms: int = DEFAULT_POLL_MS,
        threshold: float = DEFAULT_THRESHOLD,
    ) -> None:
        self._screencap = screencap
        self._sleep = sleep
        self._stable_s = max(stable_ms, 1) / 1000.0
        self._timeout_s = max(timeout_ms, 1) / 1000.0
        self._poll_s = max(poll_ms, 1) / 1000.0
        self._threshold = threshold

    def __call__(self) -> bool:
        started = time.perf_counter()
        prev = self._screencap()
        if prev is None:
            return False
        stable_since: float | None = None
        while time.perf_counter() - started < self._timeout_s:
            self._sleep(self._poll_s)
            cur = self._screencap()
            if cur is None:
                return False
            if _similar(prev, cur, self._threshold):
                if stable_since is None:
                    stable_since = time.perf_counter()
                elif time.perf_counter() - stable_since >= self._stable_s:
                    return True
            else:
                stable_since = None
            prev = cur
        return False


def _similar(a: Any, b: Any, threshold: float) -> bool:
    """两帧是否「几乎一样」。灰度降采样后取平均绝对差。"""
    try:
        import cv2  # noqa: PLC0415
        import numpy as np  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        # 没有 cv2 时退化为「按字节比较」，至少保证语义正确。
        return bytes(a) == bytes(b)  # type: ignore[arg-type]

    if getattr(a, "shape", None) != getattr(b, "shape", None):
        return False
    ga = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY) if a.ndim == 3 else a
    gb = cv2.cvtColor(b, cv2.COLOR_BGR2GRAY) if b.ndim == 3 else b
    sa = cv2.resize(ga, _COMPARE_SIZE, interpolation=cv2.INTER_AREA)
    sb = cv2.resize(gb, _COMPARE_SIZE, interpolation=cv2.INTER_AREA)
    diff = float(np.abs(sa.astype("int16") - sb.astype("int16")).mean()) / 255.0
    return (1.0 - diff) >= threshold
