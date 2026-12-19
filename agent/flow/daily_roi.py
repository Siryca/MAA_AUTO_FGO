"""每日任务列表的公共 ROI 与「行动力」读数解析。

**谁在用**

- `agent/flow/select_fixed_quest.py`：每日任务 / 量子本选关前读当前 AP，
  AP 不足就调 `refill` 补体力；
- `agent/flow/refill_ap.py`：黄金果实补体力前后读 AP 确认。

**为什么单独成文件**

这些常量与 `parse_ap` 以前放在 `agent/flow/select_daily.py`（旧的「按 AP 自动挑
可打难度」选择器，0.8.0 起已不被任务调用）。0.13.0 删掉那个过期选择器后，
把仍被上面两处共用的 ROI 与解析收敛到这里，避免为了几个常量保留整个旧模块。
"""

from __future__ import annotations

import re
from typing import Any, Sequence

#: OCR 区域：每日任务列表右侧整列（x=640 起，避开左侧立绘；y=100~700）。
ROI_DAILY_LIST = (640, 100, 640, 600)

#: 行动力读数区域：主界面 / 每日列表左下「行动力 35/140」。
#: 2026-12-12 实机 OCR 实测：
#:   - `(180,645,240,55)` → `行动力38/140`（0.990）
#:   - 只切数字 `(235,655,100,35)` → `38/140`（0.990）
#: 宽 ROI 更耐列表滚动 / 底部遮挡；解析只用正则取第一段「数字/数字」。
ROI_AP = (180, 645, 240, 55)

#: 窄 ROI 兜底：宽 ROI 把标签读花时再试一次。
ROI_AP_TIGHT = (235, 655, 100, 35)

#: OCR 结果的形状：[(text, (x, y, w, h)), ...]，box 是整帧坐标。
OcrItems = Sequence[tuple[str, tuple[int, int, int, int]]]


def parse_ap(items: OcrItems) -> int | None:
    """从 AP ROI 的 OCR 结果里取当前行动力（读不到返回 None）。

    OCR 可能返回 `35/140`、`行动力35/140` 或带噪声的多个片段；只认第一个
    `数字/数字`。分母是当前上限（≤300，排除等级 137/190 的误读）；分子允许
    大于分母——黄金果实会把 AP 补到 `176/140` 这样的溢出态，这是合法的。
    """
    text = "".join(text for text, _box in items)
    match = re.search(r"(\d{1,3})\s*/\s*(\d{1,3})", text)
    if match is None:
        return None
    current, maximum = int(match.group(1)), int(match.group(2))
    if maximum <= 0 or maximum > 300:
        return None
    # 允许果实造成的溢出（176/140），但拒绝把等级 140/35 之类反向读数
    # 当成 AP：溢出不会超过当前上限的两倍。
    if current > maximum * 2:
        return None
    return current


def read_ap(
    ocr: Any, frame: Any, ap_roi: tuple[int, int, int, int] = ROI_AP
) -> int | None:
    """读当前 AP：先用给定（宽）ROI，失败退到窄 ROI 兜底；都失败返回 None。

    OCR 抛异常视为「这一次读不到」而不是任务失败——补体力本身也会再读一次 AP，
    读不到时由调用方 fail-closed（不补体力）。
    """
    rois = [ap_roi]
    if ap_roi != ROI_AP_TIGHT:
        rois.append(ROI_AP_TIGHT)
    for roi in rois:
        try:
            ap = parse_ap(ocr(frame, roi))
        except Exception:  # noqa: BLE001 - AP 读失败不能把整轮选关打死
            continue
        if ap is not None:
            return ap
    return None


__all__ = [
    "ROI_AP",
    "ROI_AP_TIGHT",
    "ROI_DAILY_LIST",
    "parse_ap",
    "read_ap",
]