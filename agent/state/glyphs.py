"""数字识别：原生尺寸灰度补丁 NCC。

为什么不用 OCR（实测结论，2026-11-08）：
    FGO 的数字是描边艺术字，PP-OCR 在圣晶石/碎片面板上把整块
    「633 341」识别成「二中」。而 UI 数字是固定字体、固定字号，
    从真实截图上裁下来的补丁做 NCC，峰值尖锐、完全离线、毫秒级。

为什么不用「白色二值化 + 覆盖率」：
    等级行/行动力行的字是**渐变填充**（白 95~220 递变），
    150 阈值会把一个数字切成碎片；金色「等级」标签的白色高光
    又与数字填充同色域，二值化无法区分。灰度 NCC 对渐变、
    描边、抗锯齿全部免疫，而且这些特征反而成为区分度。

为什么补丁要带周边背景：
    补丁 = 字形 + 周围 1~2px 的药丸深底。药丸在所有主界面状态里
    是不透明的深色，背景 servant 立绘透不过来，所以补丁内容在
    截图间几乎不变，NCC 峰值稳定在 0.95+。

检测步骤：
    1. 每个补丁在 ROI 上做 TM_CCOEFF_NORMED（与 matcher.py 同法）。
    2. 贪心取峰：取一个峰把邻域清零，再取下一个（"633" 有两个 3）。
    3. 跨补丁 NMS：同一位置只留分数最高的字形 —— 解决
       「3 补丁在 8 上也有中等分」的形状相似歧义。
    4. 分数 < 阈值的候选丢弃；标签残影、礼盒白块等噪声成不了峰。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

# NCC 采纳下限。实测同位置重现 0.97+，异字形互相蹭分 ≤ 0.75。
MIN_SCORE = 0.80

# NMS 的 x 半径系数：两个候选中心距离 < 0.55 * 补丁宽 视为同一位置。
NMS_RATIO = 0.55

SLASH = "/"


@dataclass(frozen=True)
class Detection:
    """一个检测出的字形。x/y/w/h 为全图坐标。"""

    x: int
    y: int
    w: int
    h: int
    char: str
    score: float


class DigitReader:
    """补丁检测器。模板来自 assets/.../digits/<char>/*.png（BGR 原生尺寸）。

    斜杠的目录名用 `slash`——`/` 不能作目录名（Path 会把 `a//b` 归一成 `a/b`）。
    """

    SLASH_DIR = "slash"

    def __init__(self, digits_root: Path | str) -> None:
        import cv2  # noqa: PLC0415

        root = Path(digits_root)
        files = sorted(root.rglob("*.png"))
        if not files:
            raise FileNotFoundError(f"没有字形补丁: {root}")
        self._tpl: list[tuple[str, np.ndarray]] = []
        for path in files:
            raw = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
            if raw is None:
                continue
            if raw.shape[0] < 6 or raw.shape[1] < 2:
                continue
            char = SLASH if path.parent.name == self.SLASH_DIR else path.parent.name
            self._tpl.append((char, raw))
        if not self._tpl:
            raise FileNotFoundError(f"{root} 下没有可解码的字形补丁")

    def detect(
        self,
        frame: Any,
        roi: tuple[int, int, int, int],
        *,
        chars: str = "0123456789/",
        min_score: float = MIN_SCORE,
    ) -> list[Detection]:
        """在 ROI 内检测字形，按 x 从左到右返回。"""
        import cv2  # noqa: PLC0415

        x0, y0, w, h = roi
        region = frame[y0 : y0 + h, x0 : x0 + w]
        if region.size == 0:
            return []

        candidates: list[Detection] = []
        for char, tpl in self._tpl:
            if char not in chars:
                continue
            th, tw = tpl.shape[:2]
            if tw > w or th > h:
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
                    Detection(x=x0 + loc[0], y=y0 + loc[1], w=tw, h=th, char=char, score=float(max_score))
                )
                lx = max(0, loc[0] - radius)
                rx = min(work.shape[1], loc[0] + radius + 1)
                work[:, lx:rx] = 0.0

        # 跨补丁 NMS：同一位置只留分最高的字形
        candidates.sort(key=lambda d: -d.score)
        kept: list[Detection] = []
        for cand in candidates:
            radius = NMS_RATIO * max(cand.w, 6)
            if any(abs(cand.x + cand.w / 2 - (k.x + k.w / 2)) < radius for k in kept):
                continue
            kept.append(cand)
        kept.sort(key=lambda d: d.x)
        return kept

    def read(
        self,
        frame: Any,
        roi: tuple[int, int, int, int],
        *,
        value_type: str = "int",
        min_score: float = MIN_SCORE,
    ) -> tuple[str, float]:
        """读一个数值区。返回 (字符串, 平均分)。

        ratio 类型：字符串形如 "136/170"；没读到斜杠时返回纯数字串，
        由上层按解析失败处理。
        """
        detections = self.detect(frame, roi, min_score=min_score)
        if not detections:
            return "", 0.0
        text = "".join(d.char for d in detections)
        score = sum(d.score for d in detections) / len(detections)
        if value_type == "ratio":
            parts = text.split(SLASH)
            if len(parts) >= 2 and parts[0]:
                return f"{parts[0]}{SLASH}{parts[1]}", score
            return text, score
        return text, score
