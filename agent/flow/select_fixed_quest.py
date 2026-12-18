"""固定关卡选择：在每日任务列表里按关键词找到**指定**关卡行并点击。

「刷每日任务」是按 AP 自动挑当前可打的难度（`agent/flow/select_daily.py`）；
「刷量子本」这类**固定流程任务**则相反：不管今天其他档完没完成，只打
「打开宝物库之门 极级」（AP 40、术阶敌人），所以这里按关卡名关键词定位。

流程：

1. 先读当前行动力（与 `select_daily` 同一套 ROI / 解析），
   **AP < 关卡消耗** 时通过注入的 `refill(required)` 回调补体力（默认实现
   是黄金果实，见 `agent/flow/refill_ap.py`），补完再读一次确认；
2. 用 OCR 读右侧列表，把所有**同时包含全部关键词**的文本行当作候选，
   取最靠上的那行——关键词默认 `("宝物库", "极级")`，即
   「打开宝物库之门 极级」；
3. 当前屏没有就向下滚一屏再找，滚到底（帧不再变化）后反向向上滚再找一遍
   （列表可能停在上次滚到的位置），盖满整个列表仍没有就失败。

**fail-closed**

- OCR 一屏都读不到（异常）→ 失败，不在列表上乱点；
- 读不到 AP 时**不补体力**，直接继续找关卡：补体力本身也要读 AP，
  `RefillAp.refill` 读不到会拒绝；而且乱点「+」可能打开回复页把流程卡死；
- 没找到关键词行 → 不点，报出读到的文本便于排查；
- 滚动回调没注入 → 只扫当前屏。

pipeline 用法：
    "action": {
      "type": "Custom",
      "param": {
        "custom_action": "select_fixed_quest",
        "custom_action_param": {"keywords": ["宝物库", "极级"], "ap_cost": 40}
      }
    }
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, Sequence

from agent.flow.select_daily import ROI_AP, ROI_AP_TIGHT, ROI_DAILY_LIST, parse_ap
from agent.vision.matcher import TemplateLibrary

#: 默认关卡关键词：每日任务行标题「打开宝物库之门 极级」。
DEFAULT_KEYWORDS: tuple[str, ...] = ("宝物库", "极级")
#: 默认行动力消耗（量子本 极级 = 40）。
DEFAULT_AP_COST = 40

#: 关卡行点击点相对标题文字底边的下移量。行高约 145px，点在标题下方
#: 仍落在整行的可点区（2026-12-17 实机：点 (920, 250) 进入助战选择页）。
_CLICK_DY = 22
#: 点击点 x 的允许区间（列表列内，避开左侧立绘与右侧边缘）。
_CLICK_X_MIN, _CLICK_X_MAX = 760, 1080

#: 向下滚一屏（手指上移）的起止点：x 取列表列中部，避开行内右侧的 i 按钮。
#: 步长 400px（约 2~3 行）：周末每日任务会同时开放多篇「搜集种火」/多个
#: 职阶「修炼场」，列表可能有几十行，必须一路滚到底再滚回顶才能覆盖完整。
SWIPE_DOWN = ((1000, 600), (1000, 200))
#: 反向滚回上方的起止点。
SWIPE_UP = ((1000, 200), (1000, 600))

#: 判定「滚动前后是同一帧」的灰度平均差阈值（与 enter_quest 同源）。
_SAME_FRAME_DIFF = 2.0

#: 默认最多滚几屏（每方向）。滚到「帧不再变化」会提前结束；这个上限只防死循环。
#: 2026-12-19 实机：周末列表 8 屏还没滚到底，旧的 8 屏上限漏掉整个宝物库段。
DEFAULT_MAX_SCROLLS = 40


class Screencap(Protocol):
    def __call__(self) -> Any | None: ...


class Click(Protocol):
    def __call__(self, x: int, y: int) -> bool: ...


class Ocr(Protocol):
    """读一个 ROI，返回 [(text, (x, y, w, h)), ...]，box 是整帧坐标。"""

    def __call__(
        self, frame: Any, roi: tuple[int, int, int, int]
    ) -> list[tuple[str, tuple[int, int, int, int]]]: ...


@dataclass(frozen=True)
class QuestHit:
    """一条命中的关卡行。"""

    text: str
    box: tuple[int, int, int, int]

    @property
    def click_point(self) -> tuple[int, int]:
        x, y, w, h = self.box
        return (
            min(max(x + w // 2, _CLICK_X_MIN), _CLICK_X_MAX),
            y + h + _CLICK_DY,
        )


@dataclass
class SelectFixedResult:
    ok: bool
    point: tuple[int, int] | None = None
    reason: str = ""
    keywords: tuple[str, ...] = ()
    hit: QuestHit | None = None
    #: 当前行动力（读不到为 None）。日志/UI 用它解释补没补体力。
    ap: int | None = None
    trace: list[str] = field(default_factory=list)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def find_quest(
    items: Sequence[tuple[str, tuple[int, int, int, int]]],
    keywords: Sequence[str] = DEFAULT_KEYWORDS,
) -> QuestHit | None:
    """从 OCR 结果里找同时包含全部关键词的行。

    优先认**单段文本包含全部关键词**（FGO 的关卡标题一般会被 OCR 读成一整行
    「打开宝物库之门 极级」）。OCR 把标题拆成两段时（「打开宝物库之门」与
    「极级」），接受**竖直方向相邻**的两段拼起来——两段的中心 y 差不超过
    40px，且拼起来的框仍落在列表列内。多条命中取最靠上的那条。
    """
    keys = tuple(_compact(k) for k in keywords if _compact(k))
    if not keys:
        return None

    single: list[QuestHit] = [
        QuestHit(text=str(text), box=tuple(box))
        for text, box in items
        if all(k in _compact(text) for k in keys)
    ]
    if single:
        return min(single, key=lambda h: (h.box[1], h.box[0]))

    # 两段拼接：找一对（顺序不限）分别含关键词、竖直相邻的文本行
    rows = [
        (_compact(str(text)), tuple(box))
        for text, box in items
        if any(k in _compact(str(text)) for k in keys)
    ]
    pairs: list[QuestHit] = []
    for i, (ta, ba) in enumerate(rows):
        for j, (tb, bb) in enumerate(rows):
            if i == j:
                continue
            if not all(k in (ta + tb) for k in keys):
                continue
            if abs((ba[1] + ba[3] // 2) - (bb[1] + bb[3] // 2)) > 40:
                continue
            x = min(ba[0], bb[0])
            y = min(ba[1], bb[1])
            w = max(ba[0] + ba[2], bb[0] + bb[2]) - x
            h = max(ba[1] + ba[3], bb[1] + bb[3]) - y
            # 只要列表列里的（排除左侧立绘上的活动文字）
            if x < 600:
                continue
            pairs.append(QuestHit(text=f"{ta} {tb}", box=(x, y, w, h)))
    if pairs:
        return min(pairs, key=lambda h: (h.box[1], h.box[0]))
    return None


def _mean_abs_diff(a, b) -> float:
    try:
        import numpy as np  # noqa: PLC0415

        ga = np.asarray(a)
        gb = np.asarray(b)
        if ga.shape != gb.shape:
            return float("inf")
        if ga.ndim == 3:
            ga = ga.mean(axis=2)
        if gb.ndim == 3:
            gb = gb.mean(axis=2)
        return float(np.abs(ga.astype("float32") - gb.astype("float32")).mean())
    except Exception:  # noqa: BLE001
        return float("inf")


def _list_diff(a, b, roi: tuple[int, int, int, int] | None = None) -> float:
    """只比右侧列表 ROI 的帧差：判「到底/到顶」时排除左侧立绘与动画像素。

    帧尺寸不够裁 ROI（如离线单测的 8×8 假帧）时退回整帧差。
    """
    if roi is not None:
        try:
            import numpy as np  # noqa: PLC0415

            ga = np.asarray(a)
            gb = np.asarray(b)
            if ga.ndim >= 2 and ga.shape == gb.shape:
                x, y, w, h = (int(v) for v in roi)
                gh, gw = ga.shape[:2]
                if w > 0 and h > 0 and 0 <= x and 0 <= y and x + w <= gw and y + h <= gh:
                    ga = ga[y : y + h, x : x + w]
                    gb = gb[y : y + h, x : x + w]
                    if ga.ndim == 3:
                        ga = ga.mean(axis=2)
                    if gb.ndim == 3:
                        gb = gb.mean(axis=2)
                    return float(
                        np.abs(ga.astype("float32") - gb.astype("float32")).mean()
                    )
        except Exception:  # noqa: BLE001
            pass
    return _mean_abs_diff(a, b)


class SelectFixedQuest:
    """在每日任务列表里按关键词找固定关卡；AP 不足时先补体力。

    列表查找覆盖**整个列表**：当前屏 → 一路下滚直到「不再移动（到底）」→
    一路上滚直到「不再移动（到顶）」。每屏最多 `max_scrolls` 次（默认 40，
    防死循环）；周末列表有几十行也不会中途放弃。判定是否滚到尽头用右侧
    列表区域的帧差（`_list_diff`），不看左侧立绘。
    """

    def __init__(
        self,
        screencap: Screencap,
        click: Click,
        library: TemplateLibrary,
        ocr: Ocr,
        *,
        keywords: Sequence[str] = DEFAULT_KEYWORDS,
        ap_cost: int = DEFAULT_AP_COST,
        refill: Callable[[int], bool] | None = None,
        swipe: Callable[..., bool] | None = None,
        sleep: Callable[[float], None] | None = None,
        ocr_roi: tuple[int, int, int, int] = ROI_DAILY_LIST,
        ap_roi: tuple[int, int, int, int] = ROI_AP,
        max_scrolls: int = DEFAULT_MAX_SCROLLS,
        scroll_wait_s: float = 0.9,
    ) -> None:
        self._screencap = screencap
        self._click = click
        self._library = library
        self._ocr = ocr
        self._keywords = tuple(str(k) for k in keywords)
        self._ap_cost = int(ap_cost)
        self._refill = refill
        self._swipe = swipe
        self._sleep = sleep or (lambda _s: None)
        self._ocr_roi = ocr_roi
        self._ap_roi = ap_roi
        self._max_scrolls = max(0, int(max_scrolls))
        self._scroll_wait_s = float(scroll_wait_s)

    # ------------------------------------------------------------ AP
    def _read_ap(self, frame: Any) -> int | None:
        rois = [self._ap_roi]
        if self._ap_roi != ROI_AP_TIGHT:
            rois.append(ROI_AP_TIGHT)
        for roi in rois:
            try:
                ap = parse_ap(self._ocr(frame, roi))
            except Exception:  # noqa: BLE001
                continue
            if ap is not None:
                return ap
        return None

    # ------------------------------------------------------------ 找关卡
    def _scan(self, frame: Any) -> tuple[QuestHit | None, str]:
        """读一屏列表；返回 (命中的行, 描述读到的内容用于日志)。"""
        try:
            items = self._ocr(frame, self._ocr_roi)
        except Exception as exc:  # noqa: BLE001
            return None, f"OCR 失败：{exc}"
        hit = find_quest(items, self._keywords)
        summary = " | ".join(_compact(t) for t, _b in items[:6])
        return hit, summary

    def _scroll(self, down: bool) -> Any | None:
        """滚一屏并返回稳定后的帧。没注入 swipe 时返回 None。"""
        if self._swipe is None:
            return None
        (x1, y1), (x2, y2) = SWIPE_DOWN if down else SWIPE_UP
        try:
            self._swipe(x1, y1, x2, y2, 400)
        except Exception:  # noqa: BLE001
            return None
        self._sleep(self._scroll_wait_s)
        return self._screencap()

    def run(self) -> SelectFixedResult:
        trace: list[str] = []
        frame = self._screencap()
        if frame is None:
            return SelectFixedResult(False, reason="截图失败（设备可能断开）", keywords=self._keywords)

        # ---- 1. 读行动力，不足就补 ----
        ap = self._read_ap(frame)
        trace.append(f"行动力={ap}")
        if ap is not None and ap < self._ap_cost:
            if self._refill is None:
                return SelectFixedResult(
                    False,
                    reason=f"行动力不足：当前 {ap}，关卡需要 {self._ap_cost}（未提供补体力）",
                    keywords=self._keywords,
                    ap=ap,
                    trace=trace,
                )
            trace.append(f"行动力 {ap} < {self._ap_cost}，尝试吃苹果补体力")
            try:
                refilled = bool(self._refill(self._ap_cost))
            except Exception as exc:  # noqa: BLE001
                trace.append(f"补体力异常：{exc}")
                refilled = False
            if not refilled:
                return SelectFixedResult(
                    False,
                    reason=f"行动力不足（{ap}<{self._ap_cost}）且补体力失败",
                    keywords=self._keywords,
                    ap=ap,
                    trace=trace,
                )
            frame = self._screencap()
            if frame is None:
                return SelectFixedResult(
                    False, reason="补体力后截图失败（设备可能断开）", keywords=self._keywords, ap=ap, trace=trace
                )
            ap2 = self._read_ap(frame)
            if ap2 is not None:
                ap = ap2
            trace.append(f"补体力后行动力={ap}")
        elif ap is None:
            trace.append("读不到行动力，跳过补体力判断")

        # ---- 2. 当前屏找 ----
        hit, summary = self._scan(frame)
        trace.append(f"屏1：{summary or '（无文本）'}")
        if hit is not None:
            return self._click_hit(hit, ap, trace)

        # ---- 3. 向下滚着找，滚到底再向上滚回来找 ----
        for phase, down in (("下滚", True), ("上滚", False)):
            if self._swipe is None:
                trace.append("未提供滚动能力，只扫当前屏")
                break
            for step in range(1, self._max_scrolls + 1):
                before = frame
                after = self._scroll(down)
                if after is None:
                    trace.append(f"{phase}{step}：滚动或截图失败")
                    break
                frame = after
                unchanged = _list_diff(before, after, self._ocr_roi) < _SAME_FRAME_DIFF
                hit, summary = self._scan(frame)
                trace.append(f"{phase}{step}：{summary or '（无文本）'}")
                if hit is not None:
                    return self._click_hit(hit, ap, trace)
                if unchanged:
                    trace.append(f"{phase}{step}：列表不再移动（{'到底' if down else '到顶'}）")
                    break

        return SelectFixedResult(
            False,
            reason=f"当前列表没有找到关卡行：{'/'.join(self._keywords)}",
            keywords=self._keywords,
            ap=ap,
            trace=trace,
        )

    def _click_hit(self, hit: QuestHit, ap: int | None, trace: list[str]) -> SelectFixedResult:
        point = hit.click_point
        if not self._click(*point):
            return SelectFixedResult(
                False,
                point=point,
                reason=f"点击关卡行失败：{hit.text!r} @ {point}",
                keywords=self._keywords,
                hit=hit,
                ap=ap,
                trace=trace,
            )
        trace.append(f"点击关卡行 {hit.text!r} @ {point}")
        return SelectFixedResult(
            True,
            point=point,
            reason=f"已选关卡：{hit.text}",
            keywords=self._keywords,
            hit=hit,
            ap=ap,
            trace=trace,
        )


def build_select_fixed_quest(
    screencap: Screencap,
    click: Click,
    library: TemplateLibrary,
    ocr: Ocr,
    **kwargs: Any,
) -> SelectFixedQuest:
    return SelectFixedQuest(screencap, click, library, ocr, **kwargs)


__all__ = [
    "DEFAULT_AP_COST",
    "DEFAULT_KEYWORDS",
    "DEFAULT_MAX_SCROLLS",
    "QuestHit",
    "SWIPE_DOWN",
    "SWIPE_UP",
    "SelectFixedQuest",
    "SelectFixedResult",
    "build_select_fixed_quest",
    "find_quest",
]