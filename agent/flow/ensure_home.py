"""流程导航：把界面送到**主界面**（不管当前在哪）。

**为什么需要它**

主线闭环的起点必须是主界面，但实机起点是不可控的：

| 起点 | 现象 |
| --- | --- |
| 冷启动 | 蓝色从者信息页 → FGO 标题页 → 若干公告弹窗 |
| 游戏已在跑 | 可能停在迦勒底之门 / 每日任务 / 编队页 |
| 上次跑崩了 | 停在结算页或某个子页面 |

所以「进副本」之前必须先把界面归位。以前这件事散落在 pipeline 的
`登录调度`（只管冷启动）和 `回主界面`（只管点返回）两段里，
而且**两段都是终点**——点完就没了，后面接不上（这就是「任务入口缺失」的一部分原因）。

**这个模块是两者合体**：一条状态机，从任意画面走到主界面为止。

**fail-closed**

认不出的画面**不点**，只等下一帧。理由和 ADR-011/013/014 一致：
在这个界面上乱点，点到「撤退」「放弃」「购买」的代价远大于多等两秒。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from agent.vision.matcher import TemplateLibrary

# ---- 模板与 ROI（全部实测，见 templates.json 的 measured 字段）----

#: 主界面锚点：左上角「通知」标签
TPL_MAIN_UI = "main_ui.png"
ROI_MAIN_UI = (40, 0, 140, 90)

#: 冷启动第一页（蓝色从者信息页）底部的「请点击游戏界面」
TPL_SPLASH = "login/请点击游戏界面.png"
ROI_SPLASH = (300, 520, 680, 190)

#: FGO 标题页底部的「点击屏幕」
TPL_TITLE = "login/点击屏幕.png"
ROI_TITLE = (480, 555, 320, 100)

#: 标题页备用锚点：左下「清除缓存」按钮（永久 UI，不随剧情/背景变化）
TPL_CLEAR_CACHE = "login/清除缓存.png"
ROI_CLEAR_CACHE = (0, 540, 240, 90)

#: 公告/弹窗右上角的关闭按钮
TPL_CLOSE = "login/公告关闭.png"
#: 网页活动弹窗（游玩指引/最新情报）右上角的「×」——**另一个视觉变体**
#:
#: ⚠ 「×」有两个变体，公告那个模板在网页弹窗上只有 0.8527（低于 0.9），
#: 实机归位会卡在这个弹窗上 45 步、整条主线失败。
#: 两个模板各自 0.9，靠「任选其一命中」覆盖——不要靠调低阈值兼容变体。
TPL_CLOSE_WEB = "login/弹窗关闭_网页.png"
ROI_CLOSE = (1180, 0, 100, 80)

#: 左上角「戻る」按钮（FGO 中文版在**关卡列表类**页面显示日文返回）
TPL_BACK = "back.png"
ROI_BACK = (40, 0, 140, 80)

#: 左上角中文「◀ 返回」按钮（**编队页 / 助战选择页**）
#:
#: ⚠ 中文「返回」和日文「戻る」是**两个不同的模板**，不能混用：
#: 迦勒底之门 / 每日任务列表 / 关卡列表 → 日文「戻る」（back.png，实测 0.9695）；
#: 编队页 / 助战选择页 → 中文「◀ 返回」（本模板，实测 1.0000）。
#: 只认 back.png 的话，跑崩停在编队页时归位会 30 步全部「画面未识别」——
#: 那里根本没有日文「戻る」（2026-11-10 实机踩到）。
TPL_BACK_ZH = "back_zh.png"

#: 标题页推进点击点（点画面中央，不点「清除缓存」按钮本身）
TAP_CENTER = (640, 600)


class Screencap(Protocol):
    def __call__(self) -> "object | None": ...


@dataclass
class EnsureHomeResult:
    """归位结果。"""

    ok: bool
    steps: int
    reason: str = ""
    trace: list[str] = field(default_factory=list)


class EnsureHome:
    """把界面送回主界面。

    参数同 `ReturnHome` / `EnterDailyQuest`：screencap / click / library / sleep。
    """

    def __init__(
        self,
        screencap: Screencap,
        click: Callable[[int, int], bool],
        library: TemplateLibrary,
        sleep: Callable[[float], None] | None = None,
        max_steps: int = 45,
        step_wait_s: float = 1.5,
    ) -> None:
        self._screencap = screencap
        self._click = click
        self._library = library
        self._sleep = sleep or (lambda _s: None)
        self._max_steps = max_steps
        self._step_wait_s = step_wait_s

    # ---- 判别 ----

    def _hit(self, frame, tpl: str, roi: tuple[int, int, int, int]):
        return self._library.match(frame, tpl, roi=roi)

    def _decide(self, frame) -> tuple[str, tuple[int, int] | None]:
        """判断当前在哪、下一步点什么。

        **顺序要紧**：主界面必须先判。主界面左上角那块区域和「戻る」按钮的
        ROI 是重叠的（都在 (40,0,140,~85)），先判主界面才不会在主界面上点「返回」。
        同理，弹窗关闭按钮在右上角，和其它锚点不重叠，放前面只是为了让
        「有弹窗就先关弹窗」。
        """
        # 1) 终点：主界面
        if self._hit(frame, TPL_MAIN_UI, ROI_MAIN_UI).matched:
            return "done", None

        # 2) 弹窗关闭（公告/回归奖励/补偿/网页活动……内容天天变，× 按钮固定）
        #    两个视觉变体都要试：公告弹窗 / 网页活动弹窗
        for tag, tpl in (("close_popup", TPL_CLOSE), ("close_web_popup", TPL_CLOSE_WEB)):
            close = self._hit(frame, tpl, ROI_CLOSE)
            if close.matched:
                return tag, close.center

        # 3) 冷启动第一页：从者信息页
        splash = self._hit(frame, TPL_SPLASH, ROI_SPLASH)
        if splash.matched:
            return "splash", splash.center

        # 4) FGO 标题页
        title = self._hit(frame, TPL_TITLE, ROI_TITLE)
        if title.matched:
            return "title", title.center

        # 5) 标题页备用锚点：命中说明在标题页，但要点画面中央（避开按钮本身）
        if self._hit(frame, TPL_CLEAR_CACHE, ROI_CLEAR_CACHE).matched:
            return "title_center", TAP_CENTER

        # 6) 任意子页面：点左上「返回」逐层退出。
        #    中文「◀ 返回」（编队页/助战页）和日文「戻る」（关卡列表类页面）
        #    是两个模板，两个都要试。
        back_zh = self._hit(frame, TPL_BACK_ZH, ROI_BACK)
        if back_zh.matched:
            return "back_zh", back_zh.center
        back = self._hit(frame, TPL_BACK, ROI_BACK)
        if back.matched:
            return "back", back.center

        # 认不出 → 不点（fail-closed）
        return "unknown", None

    def run(self) -> EnsureHomeResult:
        """执行归位，直到回到主界面。"""
        trace: list[str] = []
        # 45 步 × 1.5s ≈ 67s：冷启动的白加载页就要 ≈20~25s（实测抓帧），
        # 加上「蓝色从者信息页 → 标题页 → 公告」三次点击的等待，30 步只剩几秒余量，太紧。
        for step in range(1, self._max_steps + 1):
            frame = self._screencap()
            if frame is None:
                return EnsureHomeResult(False, step, "截图失败（设备可能断开）", trace)

            action, point = self._decide(frame)
            if action == "done":
                trace.append(f"[{step}] 已在主界面")
                return EnsureHomeResult(True, step, "已在主界面", trace)
            if action == "unknown":
                trace.append(f"[{step}] 画面未识别，不点击")
                self._sleep(self._step_wait_s)
                continue

            assert point is not None
            self._click(*point)
            trace.append(f"[{step}] {action} @ {point}")
            self._sleep(self._step_wait_s)

        return EnsureHomeResult(False, self._max_steps, f"{self._max_steps} 步内未回到主界面", trace)


def build_ensure_home(
    screencap: Screencap,
    click: Callable[[int, int], bool],
    library: TemplateLibrary,
    sleep: Callable[[float], None] | None = None,
) -> EnsureHome:
    """构造归位器。生产与工具共用同一套逻辑。"""
    return EnsureHome(screencap, click, library, sleep=sleep)


__all__ = [
    "EnsureHome",
    "EnsureHomeResult",
    "build_ensure_home",
]
