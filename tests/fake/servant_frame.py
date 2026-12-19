"""合成「从者详情页」画面，供识别层测试使用。

历史上 `tests/test_vision.py` 与 `tests/test_formation.py` 直接读取工作目录里
实机采集的 `.probe/detail_1280.png`；该采集目录是 gitignored 的临时产物，
不随仓库分发。清理后无法复现，现改为用立绘库里同一张
`ServantStatus/<id>/status_servant_1.png`，按实测的详情页几何
（200x200 贴在 (525, 255)）合成等价的 1280x720 画面，断言不变。

注意：本模块依赖 cv2/numpy，只在 `@needs_cv2` 的用例里延迟导入。
"""

from __future__ import annotations

from pathlib import Path

# 实测的详情页立绘几何（与 agent/vision/servant.py 的 DETAIL_SEARCH_* 对齐）
DETAIL_LEFT = 525
DETAIL_TOP = 255
DETAIL_SIZE = 200
# 合成画布的底色（深灰，模拟游戏详情页的暗色背景）
BACKGROUND = 28


def synthetic_detail_canvas(
    image_root: Path | str,
    servant_id: str = "4000100",
    variant: str = "status_servant_1.png",
):
    """返回一张 1280x720 的 BGR 合成详情页画面。

    servant_id 默认 4000100（U-奥尔加玛丽，5 星 Beast），
    与原先 `.probe/detail_1280.png` 上两条用例的断言对象一致。
    """
    import cv2
    import numpy as np

    from agent.vision.servant import _read_rgba

    path = Path(image_root) / "ServantStatus" / servant_id / variant
    bgr, alpha = _read_rgba(path)
    portrait = cv2.resize(bgr, (DETAIL_SIZE, DETAIL_SIZE), interpolation=cv2.INTER_AREA)
    mask = cv2.resize(alpha, (DETAIL_SIZE, DETAIL_SIZE), interpolation=cv2.INTER_AREA)

    canvas = np.full((720, 1280, 3), BACKGROUND, np.uint8)
    roi = canvas[DETAIL_TOP : DETAIL_TOP + DETAIL_SIZE, DETAIL_LEFT : DETAIL_LEFT + DETAIL_SIZE]
    roi[mask > 127] = portrait[mask > 127]
    return canvas