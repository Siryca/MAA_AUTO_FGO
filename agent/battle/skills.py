"""技能可用性（CD 状态）识别：技能阶段读取 3 名从者 × 3 个技能的可用状态。

判据（ADR-007，2026-11-09 实机重标定）：
    冷却中的技能图标左下角会浮现「剩余 N」字样，N 是本回合起还需等待的回合数。
    只截「剩余」两字做白字掩码模板（数字随 CD 变化，不能入模板），在图标
    左下角的搜索窗内做 CCOEFF 匹配；命中 = 冷却中，未命中 = 可用。

为什么不用前两版判据（都实测失效，别再走回头路）：
1. **饱和度占比**（本模块初版）：1 个都分不出。CD 图标并非变灰，只是被压暗，
   实测 CD 4 个图标彩色占比 0.55~0.86，可用 5 个 0.55~0.88，完全重叠——
   9 个技能全被报成可用，是"看起来在工作、其实永远返回可用"的哑判据。
2. **亮度均值 mV**：被图标本身的画风带偏。同一帧里 CD 的伊吹1 mV=107.9，
   而另一段录像里**可用**的伊吹1 mV=101.8，区间重叠；全库 263 帧统计，
   可用侧最低 129.4、CD 侧最高 108.7，中间只隔 20，换个从者就翻车。

「剩余」字样的判别力（SQDIFF_NORMED 反相成相似度，全库 2880 个图标样本）：

    冷却中 0.9926~1.0000（305 个）      可用 0.0000~0.9761（2575 个）
    0.980~0.990 区间零样本，阈值 0.984 就在这个空档里

为什么不直接用相关系数（CCOEFF，本模块的第一版改动）：阈值订在 0.7 时，
摩根3 的「剩余7」实测 0.699 —— 刚好压线漏判，被报成「可用」。CCOEFF 受底图
亮度影响太大（亮金色图标底图稀释相关值）。SQDIFF 比的是「掩码位置上的绝对
像素差」，暗底亮底都能压到 0.008 以下，同批样本正负比 4.7 倍。

只在技能阶段调用（出卡阶段看不到技能图标，见 coords 注释）。只读不点。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.battle import coords
from agent.vision.matcher import TemplateLibrary

# 「剩余」白字模板（34x20，不含数字）。
CD_LABEL_TPL = "battle/skill_cd_label.png"
LABEL_W, LABEL_H = 34, 20

# 搜索窗。x 相对技能图标点击点（实测「剩余」左上角落在 dx∈[-39,-33]，
# 偏差来自 SERVANT_SKILL_CLICK 本身 ±5px 的误差，用窗口吃掉，不要去改点击坐标）。
# y 用**绝对坐标**：实测 9 个图标的「剩余」都从 y=596 起，而点击点 y 在
# 568~583 之间抖（MaaFgo 给的 ROI 高度不一致），按 cy 推反而会切掉文字。
LABEL_DX0, LABEL_DX1 = -46, 4
LABEL_Y0, LABEL_H_WIN = 594, 24
LABEL_WIN_W = 50


@dataclass(frozen=True)
class SkillState:
    """一个技能图标的可用状态。"""

    servant_slot: int  # 1~3
    index: int  # 1~3
    available: bool
    cd_score: float = 0.0
    """「剩余」模板的匹配分。仅 available=False 时有判据意义（>= 模板阈值）。"""

    def describe(self) -> str:
        mark = "可用" if self.available else "CD中"
        return f"从者{self.servant_slot}技能{self.index}={mark}"


def label_roi(cx: int, frame_shape: tuple[int, ...]) -> tuple[int, int, int, int]:
    """技能图标左下角「剩余」字样的搜索窗（整帧坐标，已裁剪到画面内）。

    只用 cx：窗宽 50 覆盖「模板 34 + dx 抖动 10 + 余量」，窗高 24 只圈住文字带，
    避免把图标内部的亮部（如金色技能图）卷进匹配。
    """
    x0 = max(0, min(cx + LABEL_DX0, frame_shape[1] - 1))
    y0 = max(0, min(LABEL_Y0, frame_shape[0] - 1))
    w = min(LABEL_WIN_W, frame_shape[1] - x0)
    h = min(LABEL_H_WIN, frame_shape[0] - y0)
    return x0, y0, w, h


def read_skills(
    frame: Any,
    library: TemplateLibrary,
) -> tuple[SkillState, ...]:
    """读取 9 个技能（3 从者 × 3 技能）的可用状态。

    模板缺失时退化为「全部可用」——这是改造前的行为，不是新引入的风险；
    缺失由 tools/validate_templates.py 负责发现，不在热路径里抛异常。
    """
    has_tpl = CD_LABEL_TPL in library

    out: list[SkillState] = []
    for servant_slot in (1, 2, 3):
        for index in (1, 2, 3):
            cx, _cy = coords.SERVANT_SKILL_CLICK[(servant_slot, index)]
            score = 0.0
            on_cd = False
            if has_tpl:
                hit = library.match(frame, CD_LABEL_TPL, roi=label_roi(cx, frame.shape))
                score = hit.score
                on_cd = hit.matched
            out.append(
                SkillState(
                    servant_slot=servant_slot,
                    index=index,
                    available=not on_cd,
                    cd_score=score,
                )
            )
    return tuple(out)


def available_skills(states: tuple[SkillState, ...], servant_slot: int) -> list[int]:
    """返回某从者当前可用的技能 index 列表（升序）。"""
    return [st.index for st in states if st.servant_slot == servant_slot and st.available]
