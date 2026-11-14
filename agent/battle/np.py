"""宝具（NP）满槽识别：谁这一回合可以放宝具。

为什么需要它：宝具卡在上排的位置**随「本回合有几张宝具卡」重排**（ADR-009），
所以「点第几张」必须先知道「一共几张」。没有这个判定，宝具卡只能靠方案里
写死的 `np_charged`，自动编排就没法用宝具。

判据：宝具槽满时显示「100%」，未满显示 80%/72%/9%…… 。用「100%」这几个字
做模板，在每条槽的固定文字带上匹配。

实测（threshold 0.85）：
    100% → 0.932 ~ 1.000
    其余 → ≤ 0.703（80 / 72 / 45 / 9 / 0 都试过）

ROI 必须收紧：早先把 ROI 放宽到整条槽，负样本能到 0.912（模板对上了旁边的
亮字），判别力归零。现在每槽只圈 x 宽 190、y 640~700 的文字带。
"""

from __future__ import annotations

import re
from typing import Any

from agent.vision.matcher import TemplateLibrary

NP_FULL_TPL = "battle/np_full_label.png"

# 三条宝具槽的「百分比」文字带（整帧坐标）。
#: 三条宝具槽的「百分比」文字带（整帧坐标）。
#:
#: ⚠ 2026-11-14 实机修正：原来的 x 起点（255/500/820）把 1 号槽的
#: 「100%」**切掉了 30px**（实测文字框在 x=230，2 号在 548、3 号在 866，
#: 间距 318），于是 1 号槽永远 0.29 分、判成「没满」。
#: 现在每个槽都留足左侧余量（起点 = 文字框 - 30）。
NP_BAR_ROI: dict[int, tuple[int, int, int, int]] = {
    1: (200, 645, 190, 50),
    2: (518, 645, 190, 50),
    3: (836, 645, 190, 50),
}


#: 宝具槽百分比里的数字。OCR 有时会把 `%` 读成别的，所以只抓数字。
_NP_PERCENT_RE = re.compile(r"(\d{1,3})")
#: PP-OCR 会把「100%」读成 **「10.0%」**（在百位后插一个小数点），
#: 也会把「105%」读成「10.5%」。这种「两位数.一位数」先拼回三位数。
_NP_DOTTED_RE = re.compile(r"(\d{1,2})\.(\d{1,2})")


def parse_np_percent(text: str) -> int | None:
    """从「100%」这类文本里取出百分比数值；取不到返回 None。

    ⚠ PP-OCR 实测会把 `100%` 读成 `10.0%`、`105%` 读成 `10.5%`——
    小数点是被插进去的，必须拼回去，否则 100% 会被解析成 10（判成没满）。
    """
    raw = str(text or "")
    dotted = _NP_DOTTED_RE.search(raw)
    if dotted:
        return int(dotted.group(1) + dotted.group(2))
    match = _NP_PERCENT_RE.search(raw)
    return int(match.group(1)) if match else None


def read_np_charged(
    frame: Any,
    library: TemplateLibrary,
    ocr: Any = None,
) -> tuple[int, ...]:
    """返回本回合 NP 已满的从者槽位（升序，1~3）。

    **优先用 OCR 读数字**（2026-11-14 加）：宝具槽可以超过 100%——
    实测摩根被自充后显示 `105%`、三人满充后能到 `130%`。
    模板只认「正好 100%」，这些都会被判成「没满」，宝具就被白白跳过
    （3T 里等于少放一张宝具、多打一回合）。

    `ocr` 为 None 时退回模板匹配（离线单测用，不依赖 OCR 引擎）。

    读不到一律当「没满」：这是 fail-closed 方向——少放一次宝具只是慢一回合，
    点错宝具卡位置会选到别的从者，代价更大。
    """
    if ocr is not None:
        return _read_by_ocr(ocr, frame, library)
    if NP_FULL_TPL not in library:
        return ()
    out: list[int] = []
    for slot, roi in NP_BAR_ROI.items():
        if library.match(frame, NP_FULL_TPL, roi=roi).matched:
            out.append(slot)
    return tuple(out)


#: 宝具槽百分比的合理上限（游戏内最高 300%）。
#: OCR 会多吐数字：实测把 `51%` 读成 **`519%`**，
#: 不加范围约束就会被当成「已满」，然后去点一张根本不存在的宝具卡，
#: 三个回合都点不中、每帧重试同一计划（2026-11-14 实机死循环）。
NP_PERCENT_MAX = 300


def _read_by_ocr(ocr: Any, frame: Any, library: Any = None) -> tuple[int, ...]:
    """OCR 读三条宝具槽的百分比，**100 ≤ 值 ≤ 300** 记为已满。

    `ocr` 要实现 `with_frame(frame)`（MaaFWOcr）或本身就是绑好帧的闭包。
    数字离谱（>300）时退回模板判定——模板只认「正好 100%」，
    但至少不会因为多读了一位就把空槽当成满。
    """
    binder = getattr(ocr, "with_frame", None)
    bound = binder(frame) if callable(binder) else ocr
    has_tpl = library is not None and NP_FULL_TPL in library
    out: list[int] = []
    for slot, roi in NP_BAR_ROI.items():
        try:
            text = bound(roi) or ""
        except Exception:  # noqa: BLE001 - 读不到就当没满
            continue
        value = parse_np_percent(text)
        if value is None or value > NP_PERCENT_MAX:
            # 读不出或读飞了：用模板兜底（宁可漏放，不能对着空槽点）
            if has_tpl and library.match(frame, NP_FULL_TPL, roi=roi).matched:
                out.append(slot)
            continue
        if value >= 100:
            out.append(slot)
    return tuple(out)
