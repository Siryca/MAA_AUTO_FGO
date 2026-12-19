"""行动力不足时用苹果补体力（每日任务选关的前置动作）。

只做 **黄金果实**：它是账号里最充裕的 100% 回复道具（2026-12-12 实机 869 个），
补一次 +140，足够覆盖四档每日任务（10/20/30/40 AP）。不碰圣晶石，也不自动
选择更贵的回复方式。

流程（2026-12-12 实机标定）：
    主界面/每日列表点行动力「+」→ 行动力回复页
    → 点「黄金果实」行（640,285）→ 确认弹窗「是否执行？」
    → 点「决定」（820,570）→ 关闭回复页（640,616）
    → 回原页面，重新读 AP。

为什么不在 `select_daily` 里直接点：选关需要先知道 AP，补体力又要离开列表；
拆成独立类后，选关逻辑只依赖一个 `refill(required) -> bool` 回调，失败不会
误点关卡。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, Sequence

from agent.flow.daily_roi import ROI_AP, parse_ap
from agent.vision.matcher import TemplateLibrary

#: 行动力条左侧的「+」
AP_PLUS = (165, 690)

#: 行动力回复页标题（已有模板，国服）
TPL_RECOVER_TITLE = "stamina/recover_title_zh.png"

#: 黄金果实行中心（实机 2026-12-12；行高约 165，点在文字区）
GOLD_ROW = (640, 285)

#: 确认弹窗文字区。只读「是否执行？」，不读按钮，避免把按钮上的
#: 「决定」当成已经出现弹窗的证据。
CONFIRM_ROI = (400, 240, 480, 220)

#: 确认弹窗「决定」按钮中心（实机标定，两个按钮：取消 430 / 决定 820）
CONFIRM_OK = (820, 570)

#: 回复页底部「关闭」按钮中心（与体力合成收尾同一个点）
RECOVER_CLOSE = (640, 616)


class Screencap(Protocol):
    """截图：返回一帧 ndarray，设备断开返回 None。"""

    def __call__(self) -> Any | None: ...


class Click(Protocol):
    """点击 (x, y)；返回是否点击成功。"""

    def __call__(self, x: int, y: int) -> bool: ...


class Ocr(Protocol):
    """读一个 ROI，返回 [(text, (x, y, w, h)), ...]，box 是整帧坐标。"""

    def __call__(
        self, frame: Any, roi: tuple[int, int, int, int]
    ) -> list[tuple[str, tuple[int, int, int, int]]]: ...


@dataclass
class RefillResult:
    """一次补体力的结果：补前/补后 AP 与逐步 trace（UI/日志解释为什么成功/失败）。"""

    ok: bool
    reason: str = ""
    ap_before: int | None = None
    ap_after: int | None = None
    trace: list[str] = field(default_factory=list)


class RefillAp:
    """用黄金果实把 AP 补到至少 `required`。"""

    def __init__(
        self,
        screencap: Screencap,
        click: Click,
        library: TemplateLibrary,
        ocr: Ocr,
        *,
        sleep: Callable[[float], None] = time.sleep,
        recover_wait_attempts: int = 8,
        recover_wait_s: float = 0.4,
    ) -> None:
        """注入 IO；recover_wait_* 控制点「+」后轮询行动力回复页的次数与间隔。"""
        self._screencap = screencap
        self._click = click
        self._library = library
        self._ocr = ocr
        self._sleep = sleep
        self._recover_wait_attempts = max(1, int(recover_wait_attempts))
        self._recover_wait_s = max(0.0, float(recover_wait_s))

    def read_ap(self, frame: Any) -> int | None:
        """读当前 AP（复用 daily_roi.parse_ap）；OCR 抛错或读不到返回 None。"""
        try:
            return parse_ap(self._ocr(frame, ROI_AP))
        except Exception:  # noqa: BLE001
            return None

    def _recover_open(self, frame: Any) -> bool:
        """这一帧是不是「行动力回复页」（标题模板命中）。模板未注册属配置错误，直接抛。"""
        if TPL_RECOVER_TITLE not in self._library:
            raise RuntimeError(f"行动力回复页模板 {TPL_RECOVER_TITLE!r} 未注册")
        return bool(self._library.match(frame, TPL_RECOVER_TITLE).matched)

    def _wait_recover(self, trace: list[str]) -> Any | None:
        """点「+」后轮询行动力回复页是否出现；出现返回该帧，超时/异常返回 None。"""
        for _ in range(self._recover_wait_attempts):
            self._sleep(self._recover_wait_s)
            frame = self._screencap()
            if frame is None:
                continue
            try:
                if self._recover_open(frame):
                    return frame
            except Exception as exc:  # noqa: BLE001
                trace.append(f"回复页识别异常：{exc}")
                return None
        return None

    def _confirm_visible(self, frame: Any) -> bool:
        """确认弹窗是否可见：只看「是否执行 / 是否確認」文字，不把按钮文字当证据。"""
        try:
            text = "".join(t for t, _box in self._ocr(frame, CONFIRM_ROI))
        except Exception:  # noqa: BLE001
            return False
        compact = "".join(text.split())
        return "是否执行" in compact or "是否確認" in compact

    def run(self, required: int) -> bool:
        """``refill`` 的布尔简写（给 select_fixed_quest 的 refill 回调注入用）。"""
        result = self.refill(required)
        return result.ok

    def refill(self, required: int) -> RefillResult:
        """补到 required；已够时直接成功，不消耗任何道具。"""
        trace: list[str] = []
        frame = self._screencap()
        if frame is None:
            return RefillResult(False, "截图失败（设备可能断开）", trace=trace)

        ap_before = self.read_ap(frame)
        if ap_before is None:
            return RefillResult(False, "读不到当前行动力，拒绝补体力", trace=trace)
        trace.append(f"补体力前 AP={ap_before}，目标={required}")
        if ap_before >= required:
            return RefillResult(
                True, f"AP 已够（{ap_before}≥{required}）", ap_before, ap_before, trace
            )

        if not self._click(*AP_PLUS):
            return RefillResult(False, "点击行动力「+」失败", ap_before=ap_before, trace=trace)

        frame = self._wait_recover(trace)
        if frame is None:
            return RefillResult(
                False, "未进入行动力回复页", ap_before=ap_before, trace=trace
            )
        trace.append("已进入行动力回复页")

        if not self._click(*GOLD_ROW):
            return RefillResult(
                False, "点击黄金果实失败", ap_before=ap_before, trace=trace
            )
        self._sleep(0.8)
        frame = self._screencap()
        if frame is None:
            return RefillResult(
                False, "确认弹窗截图失败", ap_before=ap_before, trace=trace
            )
        if not self._confirm_visible(frame):
            return RefillResult(
                False,
                "未识别到「是否执行？」确认弹窗，已停止（未点决定）",
                ap_before=ap_before,
                trace=trace,
            )
        trace.append("已识别黄金果实确认弹窗")

        if not self._click(*CONFIRM_OK):
            return RefillResult(
                False, "点击「决定」失败", ap_before=ap_before, trace=trace
            )
        self._sleep(1.5)

        # 回复后回到行动力回复页；点底部关闭回原页面。
        if not self._click(*RECOVER_CLOSE):
            return RefillResult(
                False, "关闭行动力回复页失败", ap_before=ap_before, trace=trace
            )
        self._sleep(0.6)
        frame = self._screencap()
        if frame is None:
            return RefillResult(
                False, "补体力后截图失败", ap_before=ap_before, trace=trace
            )
        ap_after = self.read_ap(frame)
        trace.append(f"补体力后 AP={ap_after}")
        if ap_after is None:
            return RefillResult(
                False,
                "补体力后读不到 AP，无法确认是否成功",
                ap_before=ap_before,
                trace=trace,
            )
        if ap_after < required:
            return RefillResult(
                False,
                f"补体力后 AP 仍不足（{ap_after}<{required}）",
                ap_before,
                ap_after,
                trace,
            )
        return RefillResult(
            True,
            f"已用黄金果实补到 {ap_after}",
            ap_before,
            ap_after,
            trace,
        )


def build_refill_ap(
    screencap: Screencap,
    click: Click,
    library: TemplateLibrary,
    ocr: Ocr,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> RefillAp:
    """构造 RefillAp（生产与单测共用的入口）。"""
    return RefillAp(screencap, click, library, ocr, sleep=sleep)


__all__ = [
    "AP_PLUS",
    "CONFIRM_OK",
    "CONFIRM_ROI",
    "GOLD_ROW",
    "RECOVER_CLOSE",
    "RefillAp",
    "RefillResult",
    "TPL_RECOVER_TITLE",
    "build_refill_ap",
]
