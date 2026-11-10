"""星数（稀有度）计数：编队页格子上的金色星星。

稀有度必须数星星，不能看职阶徽章颜色（Golden/Silver 图形几乎相同，
实测同位置都能 0.99）——这是 MAA「状态单独识别」思想的体现。

布局（1280x720 逻辑坐标，实测标定）：
    星星是**左对齐**的单排，第 1 颗相对职阶徽章左上角偏移约 (+92, +11)，
    星距约 10px，最多 5 颗。星模板取多颗星的平均（`formation/star.png`），
    比单颗样本对渲染差异更鲁棒。

已知限制（如实记录，不掩盖）：
    - **助战格无星行**：好友助战格的名牌被「+助战」标记覆盖，星星缺失或
      位置不同，计数会返回 None。调用方对助战格应跳过稀有度约束。
    - 星星分数在 0.55~1.0 之间（首颗最高、末颗最低），阈值取 0.5 偏宽松，
      是为兼容不同格子的背景差异；若误报，优先怀疑星距/偏移标定。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

# 星模板与偏移（相对职阶徽章 box 左上角）
STAR_OFFSET_X = 92
STAR_OFFSET_Y = 11
STAR_PITCH = 10
STAR_MAX = 5
MIN_STAR_SCORE = 0.50

STAR_TEMPLATE = "formation/star.png"


def count_stars(
    frame: Any,
    badge_box: tuple[int, int, int, int],
    image_root: Path | str,
    *,
    min_score: float = MIN_STAR_SCORE,
    max_stars: int = STAR_MAX,
) -> int | None:
    """数一个格子里的星星。返回 0~max_stars；识别不到返回 None。

    badge_box 是职阶徽章 box（来自 ClassIconLibrary.detect）。
    计数用「固定位置探测」：在 max_stars 个候选位置各做一次模板匹配，
    分数 >= min_score 记为有星。这比连通域/贪心峰更确定（星星是连排
    无间隙的）。
    """
    import cv2  # noqa: PLC0415

    template_path = Path(image_root) / STAR_TEMPLATE
    raw = cv2.imdecode(np.fromfile(str(template_path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if raw is None:
        raise FileNotFoundError(f"缺少星模板: {template_path}")
    th, tw = raw.shape[:2]

    bx, by, _, _ = badge_box
    pad = 3
    count = 0
    for k in range(max_stars):
        x = bx + STAR_OFFSET_X + k * STAR_PITCH
        y = by + STAR_OFFSET_Y
        region = frame[y - pad : y + th + pad, x - pad : x + tw + pad]
        if region.size == 0 or region.shape[0] <= th or region.shape[1] <= tw:
            continue
        result = cv2.matchTemplate(region, raw, cv2.TM_CCOEFF_NORMED)
        score = float(np.nan_to_num(result, nan=0.0, posinf=0.0, neginf=0.0).max())
        if score >= min_score:
            count += 1
    if count == 0:
        return None
    return count
