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
ROI_DAILY_ENTRY = (850, 150, 400, 140)

TPL_DAILY_TITLE = "chaldea_gate/scene_daily_title.png"
ROI_DAILY_TITLE = (980, 0, 300, 75)

TPL_DIFF_MID = "chaldea_gate/difficulty_mid_zh.png"
ROI_DIFF_MID = (1000, 160, 200, 60)

TPL_START = "battle/开始任务.png"
ROI_START = (1060, 620, 200, 90)

TPL_SUPPORT_MARK = "助战选择界面标记.png"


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

    参数同 `ReturnHome`：screencap / click / library / sleep。
    """

    def __init__(
        self,
        screencap: Callable[[], object | None],
        click: Callable[[int, int], bool],
        library: TemplateLibrary,
        sleep: Callable[[float], None] | None = None,
        max_steps: int = 24,
        step_wait_s: float = 1.6,
    ) -> None:
        self._screencap = screencap
        self._click = click
        self._library = library
        self._sleep = sleep or (lambda _s: None)
        self._max_steps = max_steps
        self._step_wait_s = step_wait_s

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
            return "unknown", None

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
        for step in range(1, self._max_steps + 1):
            frame = self._screencap()
            if frame is None:
                return NavResult(False, step, "截图失败（设备可能断开）", trace)

            action, point = self._decide(frame)
            if action == "reached_support":
                trace.append(f"[{step}] 已到助战选择页")
                return NavResult(True, step, "已到助战选择页", trace)
            if action == "unknown":
                trace.append(f"[{step}] 画面未识别，不点击")
                self._sleep(self._step_wait_s)
                continue

            assert point is not None
            self._click(*point)
            trace.append(f"[{step}] {action} @ {point}")
            self._sleep(self._step_wait_s)

        return NavResult(False, self._max_steps, f"{self._max_steps} 步内未到助战选择页", trace)


def build_enter_daily_quest(
    screencap: Callable[[], object | None],
    click: Callable[[int, int], bool],
    library: TemplateLibrary,
    sleep: Callable[[float], None] | None = None,
) -> EnterDailyQuest:
    """构造导航器。生产与工具共用同一套逻辑。"""
    return EnterDailyQuest(screencap, click, library, sleep=sleep)


__all__ = ["EnterDailyQuest", "NavResult", "build_enter_daily_quest"]
