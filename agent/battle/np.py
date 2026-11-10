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

from typing import Any

from agent.vision.matcher import TemplateLibrary

NP_FULL_TPL = "battle/np_full_label.png"

# 三条宝具槽的「百分比」文字带（整帧坐标）。
NP_BAR_ROI: dict[int, tuple[int, int, int, int]] = {
    1: (255, 640, 190, 60),
    2: (500, 640, 190, 60),
    3: (820, 640, 190, 60),
}


def read_np_charged(frame: Any, library: TemplateLibrary) -> tuple[int, ...]:
    """返回本回合 NP 已满的从者槽位（升序，1~3）。

    模板缺失时返回空元组（= 不放宝具）。这是 fail-closed 方向：少放一次宝具
    只是慢一回合，点错宝具卡位置会选到别的从者，代价更大。
    """
    if NP_FULL_TPL not in library:
        return ()
    out: list[int] = []
    for slot, roi in NP_BAR_ROI.items():
        if library.match(frame, NP_FULL_TPL, roi=roi).matched:
            out.append(slot)
    return tuple(out)
