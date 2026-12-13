"""编队卡面头像匹配：用职阶候选 + ORB 卡面特征识别从者。

为什么用 ``NarrowFigures`` 而不是 ``Faces`` / ``ServantStatus``
============================================================
编队卡片顶部显示的是**窄立绘**（NarrowFigures，185x184 的胸像），
不是详情页立绘（ServantStatus，构图/缩放不同），也不是 158x158 的头像
（Faces，构图更紧）。用 NarrowFigures 做模板，卡面和模板是同一套素材，
ORB 对卡片上的职阶徽章/星级/技能条遮挡、以及游戏内缩放有较好的鲁棒性。

识别流程
--------
1. ``read_slots`` 给出 6 个固定槽位与每格职阶；
2. ``ServantIndex.candidates(class_name)`` 只按职阶缩候选（不用星级，
   羁绊礼装图标会污染星数）；
3. 在本库中对候选从者的所有灵基做 ORB 匹配，按从者聚合最高分；
4. top1 分数/领先第二名（margin）/good matches 同时过线才采信，否则
   fail-closed。单候选格（如唯一的 Shielder 玛修）用较低的门限，但仍
   要求至少 3 个 good match。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import numpy as np

#: 编队卡面模板目录
NARROW_DIR = "NarrowFigures"

#: ORB 参数。600 个特征点在 181x181 卡面上足够，且构建 2000+ 张图约 2~3s。
ORB_FEATURES = 600
ORB_FAST_THRESHOLD = 8
#: Lowe ratio test
MATCH_RATIO = 0.75
#: 单格识别门限（归一化 good matches / min(kp)）。
MIN_SCORE = 0.006
#: 第一名相对第二名的最小领先；单候选时 margin=score，自然满足。
MIN_MARGIN = 0.0015
#: 至少要有几个 good match 才允许采信（防止低纹理卡面靠偶然匹配蒙对）。
MIN_GOOD = 3
#: 查询卡面裁剪内缩，避开卡片边框/顶部标签。
CARD_INSET = 5


@dataclass(frozen=True)
class FaceHit:
    """一个编队卡面的头像匹配结果。"""

    servant_id: str
    variant: str
    score: float
    margin: float
    second_id: str
    second_score: float
    good: int
    card_box: tuple[int, int, int, int]
    accepted: bool = False

    def describe(self) -> str:
        verdict = "采信" if self.accepted else "unknown"
        return (
            f"{self.servant_id}/{self.variant} score={self.score:.4f} "
            f"margin={self.margin:.4f} good={self.good} "
            f"(次名 {self.second_id or '-'} {self.second_score:.4f}) → {verdict}"
        )


def _read_bgr(path: Path) -> Any:
    import cv2  # noqa: PLC0415

    raw = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    return raw


class ServantFaceLibrary:
    """窄立绘库：加载一次，按候选从者做 ORB 匹配。"""

    def __init__(
        self,
        image_root: Path | str,
        *,
        min_score: float = MIN_SCORE,
        min_margin: float = MIN_MARGIN,
        min_good: int = MIN_GOOD,
        orb_features: int = ORB_FEATURES,
    ) -> None:
        import cv2  # noqa: PLC0415

        self.image_root = Path(image_root)
        self.min_score = float(min_score)
        self.min_margin = float(min_margin)
        self.min_good = int(min_good)
        root = self.image_root / NARROW_DIR
        if not root.is_dir():
            raise FileNotFoundError(f"缺少编队卡面模板目录: {root}")

        self._orb = cv2.ORB_create(
            nfeatures=int(orb_features), fastThreshold=ORB_FAST_THRESHOLD
        )
        self._bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
        #: servant_id → [(ascension, keypoints, descriptors)]
        self._db: dict[str, list[tuple[str, Any, Any]]] = {}
        started = time.perf_counter()
        for path in sorted(root.glob("*.png")):
            stem = path.stem
            if not stem.startswith("f_"):
                continue
            body = stem[2:]
            if not body.isdigit():
                continue
            sid = str(int(body[:-1]))
            asc = str(int(body[-1]))
            image = _read_bgr(path)
            if image is None:
                continue
            kp, des = self._orb.detectAndCompute(
                cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), None
            )
            if des is None or not kp:
                continue
            self._db.setdefault(sid, []).append((asc, kp, des))
        self._build_ms = (time.perf_counter() - started) * 1000
        if not self._db:
            raise FileNotFoundError(f"{root} 下没有可用的编队卡面")

    def __len__(self) -> int:
        return len(self._db)

    @property
    def build_ms(self) -> float:
        return self._build_ms

    def servant_ids(self) -> list[str]:
        return sorted(self._db)

    def _query(self, frame: Any, box: tuple[int, int, int, int]) -> tuple[Any, Any]:
        import cv2  # noqa: PLC0415

        x, y, w, h = box
        x += CARD_INSET
        y += CARD_INSET
        w = max(1, w - CARD_INSET * 2)
        h = max(1, h - CARD_INSET * 2)
        crop = frame[y : y + h, x : x + w]
        if crop.size == 0:
            return None, None
        return self._orb.detectAndCompute(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), None)

    def identify_card(
        self,
        frame: Any,
        box: tuple[int, int, int, int],
        *,
        candidate_ids: Iterable[str | int] | None = None,
    ) -> FaceHit | None:
        """识别一张编队卡片。

        candidate_ids 为空或 None 时不做候选约束（很慢，诊断用）。
        """
        kp_q, des_q = self._query(frame, box)
        if des_q is None or kp_q is None or len(kp_q) < 8:
            return None

        allowed: set[str] | None = None
        if candidate_ids is not None:
            allowed = set()
            for item in candidate_ids:
                text = str(item).strip()
                if not text:
                    continue
                try:
                    allowed.add(str(int(text)))
                except (TypeError, ValueError):
                    continue
            if not allowed:
                return None

        per_servant: dict[str, tuple[float, str, int]] = {}
        for sid, items in self._db.items():
            if allowed is not None and sid not in allowed:
                continue
            best_score = 0.0
            best_variant = ""
            best_good = 0
            for asc, kp_t, des_t in items:
                matches = self._bf.knnMatch(des_q, des_t, k=2)
                good = [m for m, n in matches if m.distance < MATCH_RATIO * n.distance]
                denom = max(min(len(kp_q), len(kp_t)), 1)
                score = len(good) / denom
                if score > best_score or (score == best_score and len(good) > best_good):
                    best_score = float(score)
                    best_variant = asc
                    best_good = len(good)
            if best_score > 0:
                per_servant[sid] = (best_score, best_variant, best_good)

        if not per_servant:
            return None
        ranked = sorted(per_servant.items(), key=lambda item: -item[1][0])
        sid, (score, variant, good) = ranked[0]
        if len(ranked) > 1:
            second_id, (second_score, _, _) = ranked[1]
        else:
            second_id, second_score = "", 0.0

        hit = FaceHit(
            servant_id=sid,
            variant=variant,
            score=score,
            margin=score - second_score,
            second_id=second_id,
            second_score=second_score,
            good=good,
            card_box=box,
        )
        # 单候选时 margin=score；只要 good/score 过线即可。多候选额外要求领先。
        accepted = (
            hit.score >= self.min_score
            and hit.good >= self.min_good
            and (len(ranked) == 1 or hit.margin >= self.min_margin)
        )
        return FaceHit(
            servant_id=hit.servant_id,
            variant=hit.variant,
            score=hit.score,
            margin=hit.margin,
            second_id=hit.second_id,
            second_score=hit.second_score,
            good=hit.good,
            card_box=box,
            accepted=accepted,
        )


__all__ = [
    "CARD_INSET",
    "FaceHit",
    "MATCH_RATIO",
    "MIN_GOOD",
    "MIN_MARGIN",
    "MIN_SCORE",
    "NARROW_DIR",
    "ORB_FEATURES",
    "ORB_FAST_THRESHOLD",
    "ServantFaceLibrary",
]
