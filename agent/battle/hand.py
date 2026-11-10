"""手牌识别：出卡阶段下排 5 张指令卡的卡色（红/蓝/绿）。

设计要点（源自对 MAA 思路的借鉴 + 对 FGO 实机截图的像素验证）：

1. 卡片位置**基本固定**——5 张卡扇形排列，中心 x 分别约 140/390/640/890/1140
   （间距 250px）。手牌在选卡时会滑动，但中心 x 不变，所以用**固定位置**而非
   动态分割。动态分割（颜色列直方图找间隙）对相邻同色卡失效：两红卡之间没有
   颜色间隙，会把两张卡并成一段。

2. 颜色判定只用卡片**中部放射状图案**（y500~640，约占卡片垂直 40%~75%）——
   卡片顶部是从者立绘（彩色、会变）、底部是伤害数字预览，都不能用。中部放射
   图案是纯色、稳定，HSV 色调判定干净（红 0.71~0.78 / 蓝 0.66~0.77 占主导）。

3. 只在本层读颜色，不点屏幕、不决策（三层纪律）。是否处于出卡阶段由调用方
   先用 perceive_phase 判定；本模块在非出卡画面会因彩色像素不足返回空手牌。

FGO 三色指令卡：
- 红 = 力击 / Buster  → hue 0°/180° 附近
- 蓝 = 技击 / Arts    → hue 90°~135°
- 绿 = 迅击 / Quick   → hue 45°~90°
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

import numpy as np


class CardColor(str, Enum):
    """指令卡颜色（卡色 = 攻击属性，不是从者归属）。"""

    BUSTER = "buster"   # 红 / 力击
    ARTS = "arts"       # 蓝 / 技击
    QUICK = "quick"     # 绿 / 迅击
    UNKNOWN = "unknown"


# 5 张卡的中心 x（1280×720 逻辑坐标，实测质心标定）。扇形排列、间距约 250px。
# 实测彩色像素质心：(139, 387, 635, 905, 1171)，取整并与 MaaFgo CARD_ROI 中心对齐。
CARD_CX: tuple[int, ...] = (140, 388, 640, 905, 1160)
# 每张卡颜色采样半宽（中心 ±100px，覆盖卡片中部放射图案，避开两侧邻卡）。
CARD_HALF_W = 100
# 手牌颜色采样行范围（卡片中部放射图案，避开顶部立绘与底部数字）。
HAND_Y0, HAND_Y1 = 500, 640
# 饱和度 / 明度下限：过滤灰色描边、暗背景、立绘灰调。
MIN_SAT = 80
MIN_VAL = 80
# 主导色占比下限：低于此值视为「无卡 / 不确定」（手牌可能不满 5 张）。
MIN_DOMINANT = 0.35
# 每张卡最少需要的彩色像素，低于则判 unknown。
MIN_COLOR_PX = 200


@dataclass(frozen=True)
class Card:
    """一张指令卡。slot 为 0~4（左→右），cx 为卡片中心 x。"""

    slot: int
    cx: int
    color: CardColor
    dominant_ratio: float = 0.0

    @property
    def is_buster(self) -> bool:
        return self.color is CardColor.BUSTER

    @property
    def is_arts(self) -> bool:
        return self.color is CardColor.ARTS

    @property
    def is_quick(self) -> bool:
        return self.color is CardColor.QUICK

    def describe(self) -> str:
        return f"slot{self.slot}@{self.cx}={self.color.value}"


@dataclass(frozen=True)
class HandState:
    """一次手牌读取结果。cards 按 slot 升序。"""

    cards: tuple[Card, ...]

    @property
    def count(self) -> int:
        return len([c for c in self.cards if c.color is not CardColor.UNKNOWN])

    def colors(self) -> list[CardColor]:
        return [c.color for c in self.cards]

    def describe(self) -> str:
        return " ".join(c.describe() for c in self.cards) if self.cards else "(空手牌)"


def _dominant_hue(hue: np.ndarray) -> tuple[str, float] | None:
    """在已筛出「饱和+亮」像素的 hue 数组上，返回 (主色, 占比)。

    主色 ∈ {R,G,B}；占比 = 主色像素 / 全部像素。像素太少返回 None。
    """
    n = len(hue)
    if n < MIN_COLOR_PX:
        return None
    red = int(((hue < 15) | (hue > 165)).sum())
    green = int(((hue >= 45) & (hue < 90)).sum())
    blue = int(((hue >= 90) & (hue < 135)).sum())
    best = max(red, green, blue)
    if best == 0:
        return None
    ratio = best / n
    if ratio < MIN_DOMINANT:
        return None
    if best == red:
        return "R", ratio
    if best == green:
        return "G", ratio
    return "B", ratio


def read_hand(frame: Any) -> HandState:
    """读取出卡阶段下排 5 张指令卡的卡色。

    非出卡画面（技能面板 / 主界面等）会因彩色像素不足，逐张判为 UNKNOWN。
    """
    import cv2  # noqa: PLC0415

    roi = frame[HAND_Y0:HAND_Y1, :]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    h = hsv[:, :, 0].astype(int)
    s = hsv[:, :, 1].astype(int)
    v = hsv[:, :, 2].astype(int)
    sat = (s >= MIN_SAT) & (v >= MIN_VAL)

    cards: list[Card] = []
    for slot, cx in enumerate(CARD_CX):
        x0 = max(0, cx - CARD_HALF_W)
        x1 = min(roi.shape[1], cx + CARD_HALF_W)
        hue = h[:, x0:x1][sat[:, x0:x1]]
        got = _dominant_hue(hue)
        if got is None:
            color = CardColor.UNKNOWN
            ratio = 0.0
        else:
            label, ratio = got
            color = {"R": CardColor.BUSTER, "G": CardColor.QUICK, "B": CardColor.ARTS}[label]
        cards.append(Card(slot=slot, cx=cx, color=color, dominant_ratio=ratio))
    return HandState(cards=tuple(cards))
