"""按页面识别结果路由的进本导航：任意画面 → 每日任务列表（Phase 2）。

**为什么替换掉模板链**

原来从主界面进每日任务是一串 MaaFW 模板节点（00_common 一套 + 60_qp 复制一套，共
18 个节点）：进入迦勒底之门 → 点/回顶部 → 已到达 → 进入每日任务 → 就绪 →
查找/点击/向下滚动 → 已进入。它们每一步只认自己那一个模板，中间被弹窗盖住、
用户点走一步或者卡顿时，只能等 20s 超时失败。

现在合成一个「按页面路由」的导航器：每一轮先让统一页面识别库
（`agent/vision/pages.py::PageRecognizer`）判断当前是哪一页，再决定下一步：

| 识别到的页面 | 动作 |
| --- | --- |
| `daily`（目标页） | 完成 |
| `home` | 点「迦勒底之门」页签（找不到就列表上滑归顶，最多 10 次） |
| `quest_gate` | 找「每日任务」横幅并点击（本屏没有就下滚，最多 8 屏） |
| 其它已知页面（公告/居中弹窗/登录页/编队/助战……） | 调 `ensure_home` 回主界面，重新路由 |
| 战斗 / 结算页（`battle_*`） | fail-closed：导航器不碰战斗，直接失败 |
| 认不出 | 先等（转场/加载/静止 loading 帧，全程不点击）；连续 `max_unknown`=20 帧（约 25s，实机见过点开每日任务后 10s+ 的慢加载）认不出 → fail-closed 失败 |

点击目标的口径与原模板节点完全一致（同一模板、同一 ROI、同一滑动参数）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from agent.infra.imaging import FRAME_DIFF_THRESHOLD, mean_abs_diff

#: 主界面右侧列表里的「迦勒底之门」页签（点击目标；页面判定由 recognizer 做 home）
TPL_GATE_TAB = "chaldea_gate/主界面页签-迦勒底之门.png"
ROI_GATE_TAB = (690, 130, 330, 490)

#: 迦勒底之门页上的「每日任务」绿色横幅（ROI 覆盖整列，入口会被活动挤下去）
TPL_DAILY_ENTRY = "chaldea_gate/daily_quest_zh.png"
ROI_DAILY_ENTRY = (780, 100, 500, 580)

#: 主界面列表「上滑归顶」（同原 进入迦勒底之门-回顶部 的滑动参数）
SWIPE_HOME_TOP = (900, 560, 900, 160)
#: 迦勒底之门列表「下滚一屏」（同原 日常-向下滚动 的滑动参数）
SWIPE_GATE_DOWN = (1050, 480, 1050, 260)
SWIPE_DURATION = 500

#: 战斗/结算页面：导航器绝不在这上面操作（fail-closed）
BATTLE_PAGES = frozenset({"battle_skill", "battle_card", "battle_result", "battle_loot"})

TARGET_DAILY = "daily"


@dataclass
class GotoResult:
    """一次进本导航的结果：``ok`` 是否到达每日任务列表，``steps`` 用了几步，``trace`` 每步日志。"""

    ok: bool
    steps: int
    reason: str = ""
    trace: list[str] = field(default_factory=list)


class GotoDaily:
    """从任意画面走到「每日任务」列表（识别结果驱动的状态机）。"""

    def __init__(
        self,
        screencap: Callable[[], Any],
        click: Callable[[int, int], bool],
        library: Any,
        recognizer: Any,
        *,
        sleep: Callable[[float], None] | None = None,
        swipe: Callable[..., bool] | None = None,
        ensure_home: Callable[[], bool] | None = None,
        max_steps: int = 40,
        step_wait_s: float = 1.2,
        scroll_wait_s: float = 1.1,
        max_home_scrolls: int = 10,
        max_gate_scrolls: int = 8,
        max_unknown: int = 20,
    ) -> None:
        """注入 IO（screencap / click / swipe / ensure_home）与页面识别器；各参数即对应步骤的预算。"""
        self._screencap = screencap
        self._click = click
        self._library = library
        self._recognizer = recognizer
        self._sleep = sleep or (lambda _s: None)
        self._swipe = swipe
        self._ensure_home = ensure_home
        self._max_steps = max_steps
        self._step_wait_s = step_wait_s
        self._scroll_wait_s = scroll_wait_s
        self._max_home_scrolls = max_home_scrolls
        self._max_gate_scrolls = max_gate_scrolls
        self._max_unknown = max_unknown

    def run(self) -> GotoResult:
        """主循环：每轮截图 → 识别当前页 → 按页面路由（路由表见模块 docstring）。

        预算：最多 ``max_steps`` 轮；``home`` 找不到页签最多上滑 ``max_home_scrolls`` 次；
        ``quest_gate`` 找不到入口最多下滚 ``max_gate_scrolls`` 次；认不出画面最多连续
        ``max_unknown`` 帧（期间只等待、不点击）→ 超限 fail-closed。
        """
        trace: list[str] = []
        unknown = 0
        home_scrolls = 0
        gate_scrolls = 0
        prev = None

        for step in range(1, self._max_steps + 1):
            frame = self._screencap()
            if frame is None:
                return GotoResult(False, step, "截图失败（设备可能断开）", trace)

            result = self._recognizer.recognize(frame)
            page = result.page
            last, prev = prev, frame

            if page == TARGET_DAILY:
                trace.append(f"[{step}] 已到每日任务列表（{result.hit.template if result.hit else 'daily'}）")
                return GotoResult(True, step, "已到每日任务列表", trace)

            if page is None:
                # 2026-12-19 实机：点开每日任务后的转场里出现过一帧静止的 loading 画面，
                # 旧策略「静止 unknown 立刻 fail-closed」触发了一次多余回退（回退后重走成功）。
                # 现在认不出一律先等（全程不点击），连续 max_unknown 帧仍认不出才 fail-closed。
                # 2026-12-19 16:31 实机第二次：点开每日任务后慢加载 ~13s（静止 loading 帧），
                # 10 帧预算刚好不够 → 默认预算提到 20 帧（约 25s）。
                moving = last is not None and mean_abs_diff(last, frame) >= FRAME_DIFF_THRESHOLD
                unknown += 1
                if last is None:
                    state = "首帧，先等一帧看是否在动"
                else:
                    state = "在动" if moving else "静止"
                trace.append(
                    f"[{step}] 画面未识别（{state}，等待 {unknown}/{self._max_unknown}）"
                )
                if unknown >= self._max_unknown:
                    return GotoResult(
                        False,
                        step,
                        f"连续 {unknown} 帧认不出画面（fail-closed，不点击）",
                        trace,
                    )
                self._sleep(self._step_wait_s)
                continue

            unknown = 0

            if page in BATTLE_PAGES:
                trace.append(f"[{step}] 识别到 {page}：导航器不碰战斗/结算，直接失败")
                return GotoResult(False, step, f"停在战斗/结算页 {page}（fail-closed）", trace)

            if page == "home":
                hit = self._library.match(frame, TPL_GATE_TAB, roi=ROI_GATE_TAB)
                if hit.matched:
                    x, y = hit.center
                    self._click(x, y)
                    trace.append(f"[{step}] home → 点「迦勒底之门」页签 @ ({x}, {y})")
                    self._sleep(self._step_wait_s)
                    continue
                if self._swipe is None or home_scrolls >= self._max_home_scrolls:
                    trace.append(f"[{step}] home 找不到「迦勒底之门」页签")
                    return GotoResult(False, step, "主界面找不到「迦勒底之门」页签", trace)
                self._swipe(*SWIPE_HOME_TOP, SWIPE_DURATION)
                home_scrolls += 1
                trace.append(
                    f"[{step}] home 看不到页签 → 列表上滑归顶（{home_scrolls}/{self._max_home_scrolls}）"
                )
                self._sleep(self._scroll_wait_s)
                continue

            if page == "quest_gate":
                hit = self._library.match(frame, TPL_DAILY_ENTRY, roi=ROI_DAILY_ENTRY)
                if hit.matched:
                    x, y = hit.center
                    self._click(x, y)
                    trace.append(f"[{step}] quest_gate → 点「每日任务」入口 @ ({x}, {y})")
                    self._sleep(self._step_wait_s)
                    continue
                if self._swipe is None or gate_scrolls >= self._max_gate_scrolls:
                    trace.append(f"[{step}] quest_gate 找不到「每日任务」入口")
                    return GotoResult(False, step, "迦勒底之门找不到「每日任务」入口", trace)
                self._swipe(*SWIPE_GATE_DOWN, SWIPE_DURATION)
                gate_scrolls += 1
                trace.append(
                    f"[{step}] quest_gate 本屏没有入口 → 下滚一屏（{gate_scrolls}/{self._max_gate_scrolls}）"
                )
                self._sleep(self._scroll_wait_s)
                continue

            # 其它已知页面（弹窗 / 登录页 / 编队 / 助战 / 其它子页）→ 归位回主界面再路由
            if self._ensure_home is None:
                trace.append(f"[{step}] 停在 {page}，没有归位器可用")
                return GotoResult(False, step, f"停在 {page}，无法继续", trace)
            trace.append(f"[{step}] 页面 {page} 不是导航页 → 走归位回主界面")
            ok = self._ensure_home()
            trace.append(f"[{step}] 归位{'成功' if ok else '失败'}")
            if not ok:
                return GotoResult(False, step, f"从 {page} 归位失败", trace)
            continue

        return GotoResult(
            False, self._max_steps, f"{self._max_steps} 步内没走到每日任务列表", trace
        )


def build_goto_daily(
    screencap: Callable[[], Any],
    click: Callable[[int, int], bool],
    library: Any,
    recognizer: Any,
    *,
    sleep: Callable[[float], None] | None = None,
    swipe: Callable[..., bool] | None = None,
    ensure_home: Callable[[], bool] | None = None,
) -> GotoDaily:
    """生产与单测共用的构造入口。"""
    return GotoDaily(
        screencap,
        click,
        library,
        recognizer,
        sleep=sleep,
        swipe=swipe,
        ensure_home=ensure_home,
    )


__all__ = [
    "BATTLE_PAGES",
    "GotoDaily",
    "GotoResult",
    "ROI_DAILY_ENTRY",
    "ROI_GATE_TAB",
    "SWIPE_DURATION",
    "SWIPE_GATE_DOWN",
    "SWIPE_HOME_TOP",
    "TARGET_DAILY",
    "TPL_DAILY_ENTRY",
    "TPL_GATE_TAB",
    "build_goto_daily",
]