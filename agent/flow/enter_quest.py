"""流程导航：从主界面走进副本（模板化，不用硬编码坐标）。

**为什么不用坐标（ADR-015）**

11-10 实机一天之内就撞了三次：

| 入口 | 11-09 记录 | 11-10 实测 | 后果 |
| --- | --- | --- | --- |
| 主页「迦勒底之门」 | (832, 522) | (830, 517)，且横幅会轮换 | 盲点 (832,522) 落进「概念礼装强化」页 |
| 迦勒底之门「每日任务」 | (936, 237) | (853, 281)，还得先下滑 | 找不到入口 |
| 编队页「开始任务」 | 目测 (960, 570) | 真实 (1168, 673) | 连点两次弹出「从者选择」页 |

根因是**坐标靠目测**，而 ViewImage 展示的是 1080×608，实际截图是 1280×720——
按展示图估的坐标天生偏。所以这里一律改成「模板识别 → 点识别中心」。

**已模板化的入口（全部实测判别力）**

| 页面 | 识别的东西 | 模板 | 判别力 |
| --- | --- | --- | --- |
| 主界面 | 左上「通知」标签 | `main_ui.png` | 0.993 vs ≤0.68 |
| 主界面 | 「迦勒底之门」页签 | `chaldea_gate/主界面页签-迦勒底之门.png` | 0.980 |
| 迦勒底之门 | 右上标题 | `chaldea_gate/scene_gate_title.png` | 0.967 |
| 迦勒底之门 | 「每日任务」绿色横幅 | `chaldea_gate/daily_quest_zh.png` | 1.000 vs ≤0.286 |
| 每日任务列表 | 右上标题 | `chaldea_gate/scene_daily_title.png` | 0.952 |
| 每日任务列表 | 关卡行的「中级」标签 | `chaldea_gate/difficulty_mid_zh.png` | 1.000 vs ≤0.690 |
| 编队确认 | 「开始任务」按钮 | `battle/开始任务.png` | 0.999 |

**还没模板化的**：助战选择页的好友列表条目（每次都不一样，且需要「选第一个可用助战」
的语义判断）、关卡选择的具体关卡名（改用难度标签代替，已解决）。

**fail-closed**

认不出的画面不点，等下一帧。理由和 ADR-011/013/014 一致。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from agent.vision.matcher import TemplateLibrary

# ---- 模板与 ROI ----

TPL_MAIN_UI = "main_ui.png"
ROI_MAIN_UI = (40, 0, 140, 90)

TPL_GATE_TAB = "chaldea_gate/主界面页签-迦勒底之门.png"
ROI_GATE_TAB = (690, 130, 330, 490)

TPL_GATE_TITLE = "chaldea_gate/scene_gate_title.png"
ROI_GATE_TITLE = (960, 0, 320, 75)

TPL_DAILY_ENTRY = "chaldea_gate/daily_quest_zh.png"
#: ⚠ **整个右侧列表列**，不是首屏一小块（2026-11-14 实机修正）。
#:
#: 迦勒底之门的列表顶部会按活动期**插入数量不定的活动关卡入口**——
#: 活动多的时候「每日任务」会被挤到下面好几屏（实测要下滚 4 屏，
#: 出现在 y≈562），活动结束后又会升回来。
#: 旧 ROI `(850, 150, 400, 140)` 只覆盖首屏那一小块，
#: 入口一被挤走就永远抓不到 → 滚到底也「找不到入口」。
#: 现在覆盖整列（x 780~1280 / y 100~680），配合滚动逐屏找。
ROI_DAILY_ENTRY = (780, 100, 500, 580)

TPL_DAILY_TITLE = "chaldea_gate/scene_daily_title.png"
ROI_DAILY_TITLE = (980, 0, 300, 75)

TPL_DIFF_MID = "chaldea_gate/difficulty_mid_zh.png"
#: 同样是**整列**而不是首行：每日任务列表的条目顺序也会变
#: （2026-11-14 实测「中级」落在第二行 y=320；旧 ROI 只到 y=220，永远抓不到）。
ROI_DIFF_MID = (950, 120, 330, 580)

TPL_START = "battle/开始任务.png"
ROI_START = (1060, 620, 200, 90)

TPL_SUPPORT_MARK = "助战选择界面标记.png"
ROI_SUPPORT_MARK = (980, 0, 320, 75)

#: 列表滚动区的模糊边界（滑动起点/终点都在这一列内，避开左侧立绘与底部按钮）
_LIST_SWIPE_X = 1050

#: 判定「滚动前后是同一帧」的灰度平均差阈值。
#:
#: 用来识别「已经滚到顶 / 滚到底」：列表在边界处再滑也不动，两帧几乎一样。
#: 阈值取 2.0（0~255 尺度）——静止时实测差 <0.5；有滚动的帧差远大于此。
#: 页面上的横幅有轻微动画，所以不能用 0 判定。
_SAME_FRAME_DIFF = 2.0


def _mean_abs_diff(a, b) -> float:
    """两帧的灰度平均绝对差。尺寸不同直接返回 inf（视为「变了」）。

    只依赖 numpy 的 `__array__` 协议，不假设调用方传进来的就是 ndarray
    （单测会传带 `__array__` 的假帧）。
    """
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
        # 判不了就当「变了」，让调用方继续按次数上限兜底
        return float("inf")


@dataclass
class NavResult:
    """导航结果。"""

    ok: bool
    steps: int
    reason: str = ""
    trace: list[str] = field(default_factory=list)


class EnterDailyQuest:
    """从主界面走进「每日任务 → 中级关卡」，停在助战选择页。

    走到助战选择页就停——助战条目每次都不一样，需要「选第一个可用助战」的语义判断，
    那部分留给上层（`agent/custom/identify_formation` 之后的编队流程）。

    **列表是滚动的（2026-11-14 用户指出 + 实机确认）**

    迦勒底之门列表顶部会按活动期插入数量不定的活动关卡入口，
    「每日任务」的位置因此上下浮动（实测同一入口出现过 y≈215 与 y≈562 两种，
    相差 4 屏滚动）。所以定位流程是：

    1. 先把列表**上滑归顶**（保证每次起点一致，不受上次跑崩的位置影响）；
    2. 在整列 ROI 里找「每日任务」；
    3. 找不到就**下滚一屏**再找，直到滚到底（帧不再变化）。

    滚动要靠调用方注入 `scroll_down` / `scroll_up`——这里不直接依赖 controller，
    和 screencap / click 一样保持可离线单测。

    参数同 `ReturnHome`：screencap / click / library / sleep。
    """

    def __init__(
        self,
        screencap: Callable[[], object | None],
        click: Callable[[int, int], bool],
        library: TemplateLibrary,
        sleep: Callable[[float], None] | None = None,
        *,
        scroll_down: Callable[[], bool] | None = None,
        scroll_up: Callable[[], bool] | None = None,
        max_steps: int = 40,
        step_wait_s: float = 1.6,
        scroll_wait_s: float = 1.1,
        max_scrolls: int = 12,
    ) -> None:
        self._screencap = screencap
        self._click = click
        self._library = library
        self._sleep = sleep or (lambda _s: None)
        self._scroll_down = scroll_down
        self._scroll_up = scroll_up
        self._max_steps = max_steps
        self._step_wait_s = step_wait_s
        self._scroll_wait_s = scroll_wait_s
        self._max_scrolls = max_scrolls

    def _hit(self, frame, tpl: str, roi: tuple[int, int, int, int] | None):
        return self._library.match(frame, tpl) if roi is None else self._library.match(frame, tpl, roi=roi)

    def _decide(self, frame) -> tuple[str, tuple[int, int] | None]:
        """判断当前在哪、下一步点什么。

        顺序：先判「已经在终点」，再按页面从前往后判。
        """
        # 终点：助战选择页（这个页面的标记模板是全屏的）
        mark = self._hit(frame, TPL_SUPPORT_MARK, None)
        if mark.matched:
            return "reached_support", None

        # 编队确认页 → 点「开始任务」进战斗
        start = self._hit(frame, TPL_START, ROI_START)
        if start.matched:
            return "start_battle", start.center

        # 每日任务列表 → 点「中级」
        dtitle = self._hit(frame, TPL_DAILY_TITLE, ROI_DAILY_TITLE)
        if dtitle.matched:
            mid = self._hit(frame, TPL_DIFF_MID, ROI_DIFF_MID)
            if mid.matched:
                return "pick_mid", mid.center
            return "unknown", None

        # 迦勒底之门 → 点「每日任务」横幅
        gtitle = self._hit(frame, TPL_GATE_TITLE, ROI_GATE_TITLE)
        if gtitle.matched:
            entry = self._hit(frame, TPL_DAILY_ENTRY, ROI_DAILY_ENTRY)
            if entry.matched:
                return "daily_entry", entry.center
            # 在这一屏看不到 → 交给 run() 滚动再找（入口位置随活动数量浮动）
            return "seek_daily", None

        # 主界面 → 点「迦勒底之门」页签
        mu = self._hit(frame, TPL_MAIN_UI, ROI_MAIN_UI)
        if mu.matched:
            tab = self._hit(frame, TPL_GATE_TAB, ROI_GATE_TAB)
            if tab.matched:
                return "gate_tab", tab.center
            return "unknown", None

        return "unknown", None

    def run(self) -> NavResult:
        """执行导航，直到到达助战选择页。"""
        trace: list[str] = []
        # 列表定位两个阶段：先归顶（保证起点一致），再逐屏下滚查找。
        phase = "seek_top"
        top_scrolls = 0
        down_scrolls = 0

        for step in range(1, self._max_steps + 1):
            frame = self._screencap()
            if frame is None:
                return NavResult(False, step, "截图失败（设备可能断开）", trace)

            action, point = self._decide(frame)
            if action == "reached_support":
                trace.append(f"[{step}] 已到助战选择页")
                return NavResult(True, step, "已到助战选择页", trace)

            if action == "seek_daily":
                # ---- 阶段一：上滑归顶 ----
                if phase == "seek_top":
                    if self._scroll_up is None:
                        phase = "search"
                        continue
                    self._scroll_up()
                    self._sleep(self._scroll_wait_s)
                    after = self._screencap()
                    if after is None:
                        return NavResult(False, step, "截图失败（设备可能断开）", trace)
                    top_scrolls += 1
                    if _mean_abs_diff(frame, after) < _SAME_FRAME_DIFF:
                        trace.append(f"[{step}] 列表已到顶（上滑 {top_scrolls} 次），开始逐屏查找")
                        phase = "search"
                    elif top_scrolls >= self._max_scrolls:
                        trace.append(f"[{step}] 上滑 {top_scrolls} 次仍未到顶，按当前屏继续查找")
                        phase = "search"
                    else:
                        trace.append(f"[{step}] 上滑归顶（{top_scrolls}）")
                    continue

                # ---- 阶段二：下滚找入口 ----
                if self._scroll_down is None:
                    trace.append(f"[{step}] 本屏没有「每日任务」，且未提供滚动能力")
                    return NavResult(False, step, "找不到「每日任务」入口（无滚动能力）", trace)
                self._scroll_down()
                self._sleep(self._scroll_wait_s)
                after = self._screencap()
                if after is None:
                    return NavResult(False, step, "截图失败（设备可能断开）", trace)
                down_scrolls += 1
                if _mean_abs_diff(frame, after) < _SAME_FRAME_DIFF:
                    trace.append(f"[{step}] 已滚到底（下滚 {down_scrolls} 次），整列都没有「每日任务」")
                    return NavResult(False, step, "滚到底仍未找到「每日任务」入口", trace)
                if down_scrolls >= self._max_scrolls:
                    trace.append(f"[{step}] 下滚 {down_scrolls} 次仍未找到「每日任务」")
                    return NavResult(False, step, f"下滚 {down_scrolls} 次仍未找到「每日任务」入口", trace)
                trace.append(f"[{step}] 下滑找入口（{down_scrolls}）")
                continue

            if action == "unknown":
                trace.append(f"[{step}] 画面未识别，不点击")
                self._sleep(self._step_wait_s)
                continue

            assert point is not None
            self._click(*point)
            trace.append(f"[{step}] {action} @ {point}")
            self._sleep(self._step_wait_s)

        return NavResult(False, self._max_steps, f"{self._max_steps} 步内未到助战选择页", trace)


def make_list_scroller(
    swipe: Callable[..., bool], *, down: bool = True, duration: int = 400
) -> Callable[[], bool]:
    """用 controller 的 `swipe` 造一个「在列表区滚一屏」的回调。

    起点/终点都取在列表列的竖直线上（x 固定），避开左侧立绘和底部按钮，
    这样不会被判成点击。
    """
    if down:  # 手指上移 = 内容上移 = 看后面的条目
        return lambda: swipe(_LIST_SWIPE_X, 540, _LIST_SWIPE_X, 250, duration)
    return lambda: swipe(_LIST_SWIPE_X, 250, _LIST_SWIPE_X, 540, duration)


def build_enter_daily_quest(
    screencap: Callable[[], object | None],
    click: Callable[[int, int], bool],
    library: TemplateLibrary,
    sleep: Callable[[float], None] | None = None,
    *,
    swipe: Callable[..., bool] | None = None,
    scroll_down: Callable[[], bool] | None = None,
    scroll_up: Callable[[], bool] | None = None,
) -> EnterDailyQuest:
    """构造导航器。生产与工具共用同一套逻辑。

    传 `swipe`（controller 的滑动手柄）就会自动生成上下滚动回调；
    也可以直接注入 `scroll_down` / `scroll_up`（单测用）。
    """
    if swipe is not None:
        scroll_down = scroll_down or make_list_scroller(swipe, down=True)
        scroll_up = scroll_up or make_list_scroller(swipe, down=False)
    return EnterDailyQuest(
        screencap, click, library, sleep=sleep,
        scroll_down=scroll_down, scroll_up=scroll_up,
    )


__all__ = [
    "EnterDailyQuest",
    "NavResult",
    "build_enter_daily_quest",
    "make_list_scroller",
]
