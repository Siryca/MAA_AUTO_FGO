"""职阶图标识别：编队页格子定位 + 职阶判定。

借鉴 MaaAssistantArknights 的「职业图标定位」思想，实测结论（2026-11-08）：

    MAA 识别干员不是匹配头像，而是先匹配**稳定的职业小图标**定位格子，
    再在格子内做精确识别。FGO 编队页每个格子左上角有一个职阶徽章
    （剑/枪/弓/骑/术/杀/狂/盾/裁/仇/他人/月/外/伪/兽），这是稳定的小图标，
    实测在 formation.png 上真命中 0.99+，噪声底只有 0.43~0.57，
    margin 远大于直接匹配从者立绘（0.5683）。

职阶图标来自 MaaFgo 图库 `battle/职阶/`（41 个，已沿用其目录结构导入）。
文件名 `{Class}_{Variant}.png`：Class 是英文职阶，Variant 是徽章颜色/形态
（Golden/Silver/Bronze/Grand/Black）。**Variant 不能当稀有度**——
Golden 和 Silver 图形几乎相同（同位置都能 0.99），稀有度必须数星星。

检测方法：与 DigitReader 同一套路 —— 每个图标模板滑窗 TM_CCOEFF_NORMED，
贪心取峰（一个格子一个峰，6 个格子 6 个峰），跨模板 NMS 去重。
同一职阶可能有多个 variant 命中同一位置，取分数最高者。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

# 采纳下限：噪声底 0.43~0.57，真命中 0.99+，取 0.85 有足够裕度。
MIN_SCORE = 0.85

# NMS 的 x 半径系数。徽章宽约 32px，两个格子中心距约 200px。
NMS_RATIO = 0.55

# 职阶图标根目录（沿用 MaaFgo 目录结构）
CLASS_ICON_DIR = "battle/职阶"

# 职阶英文名 → 中文标签（供日志/诊断展示，不是识别依据）
CLASS_LABELS = {
    "Saber": "剑士",
    "Archer": "弓兵",
    "Lancer": "枪兵",
    "Rider": "骑兵",
    "Caster": "魔术师",
    "Assassin": "暗匿者",
    "Berserker": "狂战士",
    "Shielder": "盾兵",
    "Ruler": "裁决者",
    "AlterEgo": "他人格",
    "Avenger": "复仇者",
    "MoonCancer": "月之癌",
    "Foreigner": "异乡人",
    "Pretender": "伪装者",
    "Beast": "兽",
    "UnBeast": "兽（人类恶）",
}


@dataclass(frozen=True)
class ClassHit:
    """一次职阶图标命中。"""

    class_name: str
    variant: str
    score: float
    box: tuple[int, int, int, int]  # x, y, w, h

    @property
    def center(self) -> tuple[int, int]:
        x, y, w, h = self.box
        return (x + w // 2, y + h // 2)

    def describe(self) -> str:
        label = CLASS_LABELS.get(self.class_name, self.class_name)
        return f"{self.class_name}({label})/{self.variant} score={self.score:.4f}"


class ClassIconLibrary:
    """职阶图标库。加载一次，反复检测。"""

    def __init__(self, image_root: Path | str) -> None:
        import cv2  # noqa: PLC0415

        root = Path(image_root) / CLASS_ICON_DIR
        if not root.is_dir():
            raise FileNotFoundError(f"缺少职阶图标目录: {root}")
        files = sorted(root.glob("*.png"))
        if not files:
            raise FileNotFoundError(f"{root} 下没有职阶图标")
        self._tpl: list[tuple[str, str, np.ndarray]] = []
        for path in files:
            stem = path.stem  # e.g. "Saber_Golden"
            if "_" not in stem:
                continue
            class_name, variant = stem.split("_", 1)
            raw = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
            if raw is None:
                continue
            self._tpl.append((class_name, variant, raw))
        if not self._tpl:
            raise FileNotFoundError(f"{root} 下没有可解码的职阶图标")

    def classes(self) -> list[str]:
        """所有可识别的职阶。"""
        return sorted({c for c, _, _ in self._tpl})

    def detect(
        self,
        frame: Any,
        roi: tuple[int, int, int, int] | None = None,
        *,
        min_score: float = MIN_SCORE,
    ) -> list[ClassHit]:
        """在整帧或 ROI 内检测职阶徽章，按 x 从左到右返回。

        同一职阶多个 variant 命中同一位置时，只留分数最高者。
        """
        import cv2  # noqa: PLC0415

        x0, y0, rw, rh = roi or (0, 0, frame.shape[1], frame.shape[0])
        region = frame[y0 : y0 + rh, x0 : x0 + rw]
        if region.size == 0:
            return []

        candidates: list[ClassHit] = []
        for class_name, variant, tpl in self._tpl:
            th, tw = tpl.shape[:2]
            if tw > rw or th > rh:
                continue
            result = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
            result = np.nan_to_num(result, nan=0.0, posinf=0.0, neginf=0.0)
            work = result.copy()
            radius = max(2, int(tw * NMS_RATIO))
            while True:
                _, max_score, _, loc = cv2.minMaxLoc(work)
                if max_score < min_score:
                    break
                candidates.append(
                    ClassHit(
                        class_name=class_name,
                        variant=variant,
                        score=float(max_score),
                        box=(x0 + loc[0], y0 + loc[1], tw, th),
                    )
                )
                lx = max(0, loc[0] - radius)
                rx = min(work.shape[1], loc[0] + radius + 1)
                work[:, lx:rx] = 0.0

        # 跨模板 NMS：同位置只留分最高的（Golden/Silver 同形会双命中）
        candidates.sort(key=lambda h: -h.score)
        kept: list[ClassHit] = []
        for cand in candidates:
            radius = NMS_RATIO * max(cand.box[2], 8)
            if any(
                abs(cand.box[0] + cand.box[2] / 2 - (k.box[0] + k.box[2] / 2)) < radius
                for k in kept
            ):
                continue
            kept.append(cand)
        kept.sort(key=lambda h: h.box[0])
        return kept
