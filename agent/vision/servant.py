"""从者身份识别：用立绘库匹配。

为什么不从编队页直接识别（实测结论，2026-11-08）：
    编队页每格是「放大裁切的胸像 + 顶部标签条 + 底部技能条」，
    与库里的立绘构图、缩放、背景都不同。
    六格直接匹配的最高分只有 0.57，且无区分度，不可用。
    所以编队的识别流程是：点第 i 格 → 进详情页 → 读立绘 → 返回。

为什么详情页可用：
    详情页左侧显示的是与 `ServantStatus` 同一套立绘（含灵基再临阶段），
    构图接近 1:1。实测同一从者 0.9207、次名 0.4514，差值 0.4694。

匹配方法为什么必须用「掩码归一化互相关」：
    `ServantStatus` 是带 alpha 的抠图（40% 像素全透明）。
    直接 `TM_CCOEFF_NORMED` 会把透明区域的预填色 (76,112,71) 当成内容；
    带掩码的 `TM_CCORR_NORMED` 不减均值，会偏向明亮模板
    （实测合成图自检只有 2/5 排第一，且 top1 与正解只差 0.002）。
    正确做法是只在 alpha>0 的像素上算均值、方差与相关系数，自检 5/5。

性能为什么是「两级索引」：
    1566 张立绘逐张全分辨率打分约 500 ms/次，详情页搜索要试几十个窗口，
    实测 24.8 s，不可用。
    改为两级：先用 coarse 网格（40x40）的归一化描述子一次性点积，
    扫完所有窗口（约 4 ms/窗口）；再只对排名前 K 的窗口用 fine 网格（96x96）
    复核。整页搜索 0.9 s，单窗口复核 30 ms，结果与单级一致。
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import numpy as np

# 判定门限。实测：同图 0.92、异从者 ≤0.47，所以 0.80 有足够裕度。
MIN_SCORE = 0.80
MIN_MARGIN = 0.15

# 详情页左侧立绘的默认搜索几何（1280x720 逻辑坐标）。
# 立绘面板位置固定，只需在其附近做小幅搜索。
DETAIL_SEARCH_LEFT = (515, 525, 535)
DETAIL_SEARCH_TOP = (245, 255, 265)
DETAIL_SEARCH_SIZE = (195, 200, 205, 210)

# 索引参数
FINE_GRID = 96
COARSE_GRID = 40
INDEX_VERSION = 2

# 复核阶段只看粗排前 K 个样本。K=64 时漏检概率可忽略，且足够快。
REFINE_TOP = 64

# 粗排分低于此值直接判定「这块没有立绘」，省掉复核开销。
COARSE_FLOOR = 0.30

# 复核后最佳分落在 [低, 高) 区间时，属于「可能是但不够确信」，
# 补一次全量复核，避免真解被粗排挡在 K 名之外。
UNCERTAIN_LOW = 0.55
UNCERTAIN_HIGH = 0.85


@dataclass(frozen=True)
class ServantHit:
    """一次识别结果。"""

    servant_id: str
    variant: str
    score: float
    margin: float
    second_id: str
    second_score: float
    grid: tuple[int, int, int] | None = None

    @property
    def accepted(self) -> bool:
        return self.score >= MIN_SCORE and self.margin >= MIN_MARGIN

    def describe(self) -> str:
        verdict = "采信" if self.accepted else "判为 unknown"
        return (
            f"{self.servant_id}/{self.variant} score={self.score:.4f} "
            f"margin={self.margin:.4f} (次名 {self.second_id} {self.second_score:.4f}) → {verdict}"
        )


def _read_rgba(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """读 PNG 并返回 (BGR uint8, alpha uint8)。中文路径必须走 imdecode。"""
    import cv2  # noqa: PLC0415

    raw = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise ValueError(f"无法解码: {path}")
    if raw.ndim == 2:
        raw = cv2.cvtColor(raw, cv2.COLOR_GRAY2BGR)
    if raw.shape[2] == 3:
        return raw, np.full(raw.shape[:2], 255, np.uint8)
    return raw[:, :, :3].copy(), raw[:, :, 3].copy()


def _unit(flat: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """掩码内零均值 + L2 归一化。flat (k,D3) float, mask (k,D) 或 (k,D3) bool。

    mask 按像素给时自动展开成三通道（与 flat 的 BGR 三元组顺序一致）。
    返回 (k,D3) float32，掩码外恒为 0，所以直接点积即为掩码内的相关系数分子。
    """
    if mask.ndim == 2 and mask.shape[1] * 3 == flat.shape[1]:
        mask = np.repeat(mask, 3, axis=1)
    m = mask.astype(np.float32)
    count = np.maximum(m.sum(axis=1, keepdims=True), 1.0)
    mean = (flat * m).sum(axis=1, keepdims=True) / count
    dev = (flat - mean) * m
    norm = np.sqrt((dev * dev).sum(axis=1, keepdims=True))
    return dev / np.maximum(norm, 1e-6)


def _thumb(bgr: np.ndarray, alpha: np.ndarray, grid: int) -> tuple[np.ndarray, np.ndarray]:
    """把一张图缩到 grid 网格，返回 (flat bgr uint8, flat mask bool)。"""
    import cv2  # noqa: PLC0415

    small = cv2.resize(bgr, (grid, grid), interpolation=cv2.INTER_AREA)
    mask = cv2.resize(alpha, (grid, grid), interpolation=cv2.INTER_AREA) > 127
    return small.reshape(-1, 3), mask.reshape(-1)


class ServantLibrary:
    """立绘库。加载一次，反复查询。

    内存：fine 缩略图 43 MB + alpha 14 MB + coarse 描述子 30 MB（uint8/float32），
    不保存任何全分辨率图像。
    """

    def __init__(
        self,
        image_root: Path | str,
        *,
        fine_grid: int = FINE_GRID,
        coarse_grid: int = COARSE_GRID,
        cache_dir: Path | str | None = None,
    ) -> None:
        import cv2  # noqa: PLC0415  (确认依赖存在，缺失时给出明确报错)

        self.image_root = Path(image_root)
        self.fine_grid = fine_grid
        self.coarse_grid = coarse_grid
        status_dir = self.image_root / "ServantStatus"
        if not status_dir.is_dir():
            raise FileNotFoundError(f"缺少立绘库目录: {status_dir}")

        files = sorted(status_dir.rglob("*.png"))
        if not files:
            raise FileNotFoundError(f"{status_dir} 下没有立绘")
        self._files = files
        self._servant_ids = [p.parent.name for p in files]
        self._variants = [p.stem for p in files]

        cached = self._load_cache(cache_dir) if cache_dir is not None else None
        if cached is None:
            started = time.perf_counter()
            self._build()
            self._build_ms = (time.perf_counter() - started) * 1000
            if cache_dir is not None:
                self._save_cache(cache_dir)
        else:
            self._apply_cache(cached)
            self._build_ms = -1.0

        self._finalize()

    # ------------------------------------------------------------------ 构建

    def _build(self) -> None:
        n = len(self._files)
        fine = self.fine_grid
        coarse = self.coarse_grid
        self._thumb = np.zeros((n, fine * fine, 3), np.uint8)
        self._talpha = np.zeros((n, fine * fine), bool)
        self._cthumb = np.zeros((n, coarse * coarse, 3), np.uint8)
        self._calpha = np.zeros((n, coarse * coarse), bool)
        bad: list[str] = []
        for i, path in enumerate(self._files):
            try:
                bgr, alpha = _read_rgba(path)
            except ValueError:
                bad.append(str(path))
                continue
            self._thumb[i], self._talpha[i] = _thumb(bgr, alpha, fine)
            self._cthumb[i], self._calpha[i] = _thumb(bgr, alpha, coarse)
        self._bad = bad

    def _finalize(self) -> None:
        # 掩码内像素过少的样本无法可靠归一化（多半是空图或全是描边），直接排除
        min_ratio = 0.05
        pixels = self._thumb.shape[1]
        self._usable = self._talpha.sum(axis=1) > (pixels * min_ratio)

        # coarse 描述子：一次算好，查询时只剩一次矩阵向量积
        q = self._cthumb.reshape(len(self._files), -1).astype(np.float32)
        self._coarse = _unit(q, self._calpha)
        self._coarse[~self._usable] = 0.0

    def _score_exact(self, bgr: Any, idx: np.ndarray) -> np.ndarray:
        """对指定样本做精确的掩码归一化互相关。

        查询块没有 alpha，但**必须以样本的掩码来中心化**：
        均值只在立绘轮廓内算，轮廓外（背景）不参与。
        只对整块求均值会把背景混进分子分母，实测同一从者从 0.92 掉到 0.74。
        """
        q = self._query_unit(bgr, self.fine_grid)
        if q is None:
            return np.full(len(idx), -1.0, np.float32)

        t = self._thumb[idx].reshape(len(idx), -1).astype(np.float32)
        m = np.repeat(self._talpha[idx], 3, axis=1).astype(np.float32)
        cnt = np.maximum(m.sum(axis=1), 1.0)

        mean_t = (t * m).sum(axis=1) / cnt
        dev_t = (t - mean_t[:, None]) * m
        std_t = np.sqrt((dev_t * dev_t).sum(axis=1))

        mean_q = (q * m).sum(axis=1) / cnt
        dev_q = (q[None, :] - mean_q[:, None]) * m
        std_q = np.sqrt((dev_q * dev_q).sum(axis=1))

        cov = (dev_q * dev_t).sum(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            score = cov / (std_t * std_q)
        score = np.nan_to_num(score, nan=-1.0, posinf=-1.0, neginf=-1.0)
        return score.astype(np.float32)

    def _cache_key(self) -> str:
        return f"v{INDEX_VERSION}-f{self.fine_grid}-c{self.coarse_grid}-n{len(self._files)}"

    def _cache_path(self, cache_dir: Path | str) -> Path:
        return Path(cache_dir) / f"servant_{self._cache_key()}.npz"

    def _load_cache(self, cache_dir: Path | str) -> dict[str, np.ndarray] | None:
        path = self._cache_path(cache_dir)
        if not path.is_file():
            return None
        try:
            with np.load(path) as data:
                if str(data["files_hash"]) != self._files_hash():
                    return None
                return {
                    "thumb": data["thumb"],
                    "talpha": data["talpha"],
                    "cthumb": data["cthumb"],
                    "calpha": data["calpha"],
                }
        except Exception:  # noqa: BLE001  缓存损坏一律重建
            return None

    def _save_cache(self, cache_dir: Path | str) -> None:
        path = self._cache_path(cache_dir)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(
                path,
                files_hash=np.array(self._files_hash()),
                thumb=self._thumb,
                talpha=self._talpha,
                cthumb=self._cthumb,
                calpha=self._calpha,
            )
        except OSError:
            pass  # 缓存只是加速手段，失败不影响功能

    def _apply_cache(self, data: dict[str, np.ndarray]) -> None:
        self._thumb = data["thumb"]
        self._talpha = data["talpha"].astype(bool)
        self._cthumb = data["cthumb"]
        self._calpha = data["calpha"].astype(bool)
        self._bad = []

    def _files_hash(self) -> str:
        """库内容指纹。只取路径数量 + 首尾文件名，够用且不读全量。"""
        import hashlib  # noqa: PLC0415

        h = hashlib.sha1()
        h.update(str(len(self._files)).encode())
        for path in self._files[:3] + self._files[-3:]:
            h.update(path.name.encode())
        return h.hexdigest()[:16]

    def __len__(self) -> int:
        return len(self._files)

    def servant_ids(self) -> list[str]:
        return sorted(set(self._servant_ids))

    @property
    def build_ms(self) -> float:
        """索引构建耗时。-1 表示命中缓存。"""
        return self._build_ms

    # ------------------------------------------------------------------ 查询

    def _query_unit(self, bgr: Any, grid: int) -> np.ndarray | None:
        """把查询块转成与库同尺度的描述子。整块都参与（无 alpha 可用）。"""
        import cv2  # noqa: PLC0415

        if getattr(bgr, "shape", (0,))[0] < 4 or bgr.shape[1] < 4:
            return None
        small = cv2.resize(bgr, (grid, grid), interpolation=cv2.INTER_AREA)
        flat = small.reshape(1, -1).astype(np.float32)
        return _unit(flat, np.ones(flat.shape, bool))[0]

    def score_crop(
        self,
        bgr: Any,
        *,
        full: bool = False,
        candidate_ids: Iterable[str] | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """对一个裁切块给样本打分，返回 (分数数组, 样本索引)。

        两级：coarse 全量点积取前 REFINE_TOP，再对它们做精确打分；
        没进复核的样本记 -1。full=True 时复核全部样本（搜索时不用，太慢）。

        candidate_ids：候选从者 id 白名单（MAA「白名单约束」的 FGO 版本）。
        给定时，白名单外的样本直接记 -1 不参与排名——识别层先读出职阶/星数，
        把候选从 472 缩到几十个，立绘匹配只在子集内做，margin 被显著拉开。
        """
        n = len(self._files)
        out = np.full(n, -1.0, np.float32)
        qc = self._query_unit(bgr, self.coarse_grid)
        if qc is None:
            return out, np.arange(n)

        allowed = None
        if candidate_ids is not None:
            wanted = set(candidate_ids)
            allowed = np.array([sid in wanted for sid in self._servant_ids], dtype=bool)

        coarse = self._coarse @ qc
        coarse[~self._usable] = -1.0
        if allowed is not None:
            coarse[~allowed] = -1.0
        if not full and coarse.max() < COARSE_FLOOR:
            return out, np.arange(n)  # 粗排全军覆没，没必要复核

        top = n if full else min(REFINE_TOP, n)
        pick = np.argpartition(-coarse, top - 1)[:top]
        if allowed is not None:
            pick = pick[allowed[pick]]  # 白名单外的样本绝不参与复核
        out[pick] = self._score_exact(bgr, pick)
        return out, np.arange(n)

    def rank(self, bgr: Any, top: int = 3, *, full: bool = True) -> list[tuple[str, str, float]]:
        """返回按从者聚合的排名 [(servant_id, variant, score)]。

        单块诊断默认全量复核（约 0.7 s），要快就传 full=False（只复核前 64）。
        """
        score, _ = self.score_crop(bgr, full=full)
        best: dict[str, tuple[float, str]] = {}
        for i, sid in enumerate(self._servant_ids):
            s = float(score[i])
            if s < 0:
                continue
            if sid not in best or s > best[sid][0]:
                best[sid] = (s, self._variants[i])
        ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
        return [(sid, v, s) for sid, (s, v) in ranked[:top]]

    def identify_crop(
        self,
        bgr: Any,
        *,
        full: bool = False,
        candidate_ids: Iterable[str] | None = None,
    ) -> ServantHit | None:
        """识别一个裁切块。按从者聚合（取该从者各灵基的最高分）。"""
        score, _ = self.score_crop(bgr, full=full, candidate_ids=candidate_ids)
        if score.max() < 0:
            return None

        per_servant: dict[str, tuple[float, str]] = {}
        for i, sid in enumerate(self._servant_ids):
            s = float(score[i])
            if s < 0:
                continue
            if sid not in per_servant or s > per_servant[sid][0]:
                per_servant[sid] = (s, self._variants[i])

        if not per_servant:
            return None
        ranked = sorted(per_servant.items(), key=lambda kv: -kv[1][0])
        best_id, (best_score, best_variant) = ranked[0]
        if len(ranked) > 1:
            second_id, (second_score, _) = ranked[1]
        else:
            second_id, second_score = "", 0.0
        return ServantHit(
            servant_id=best_id,
            variant=best_variant,
            score=best_score,
            margin=best_score - second_score,
            second_id=second_id,
            second_score=second_score,
        )

    def identify_in(
        self,
        frame: Any,
        region: tuple[int, int, int, int],
        *,
        sizes: Iterable[int] | None = None,
        step: int = 10,
        refine_top: int = 6,
        candidate_ids: Iterable[str] | None = None,
    ) -> ServantHit | None:
        """在一个区域内搜索最佳裁切块并识别。

        region 为 (left, top, width, height)，内部滑动一个正方形窗口。
        先用 coarse 粗扫找出前 refine_top 个窗口，再对它们做完整识别。
        candidate_ids 可选：白名单约束（职阶+星数候选），只在这些从者里打分。
        """
        left, top, width, height = region
        if sizes is None:
            sizes = DETAIL_SEARCH_SIZE
        frame_h, frame_w = frame.shape[:2]

        scanned: list[tuple[float, int, int, int]] = []
        for left_off, top_off, size in itertools.product(
            range(0, max(1, width), step),
            range(0, max(1, height), step),
            sizes,
        ):
            x, y = left + left_off, top + top_off
            if x + size > frame_w or y + size > frame_h:
                continue
            qc = self._query_unit(frame[y : y + size, x : x + size], self.coarse_grid)
            if qc is None:
                continue
            coarse = self._coarse @ qc
            coarse[~self._usable] = -1.0
            scanned.append((float(coarse.max()), x, y, size))

        if not scanned:
            return None
        scanned.sort(key=lambda item: -item[0])

        best: ServantHit | None = None
        best_box: tuple[int, int, int] | None = None
        for _, x, y, size in scanned[: max(1, refine_top)]:
            hit = self.identify_crop(frame[y : y + size, x : x + size], candidate_ids=candidate_ids)
            if hit is None:
                continue
            if best is None or hit.score > best.score:
                best = ServantHit(
                    servant_id=hit.servant_id,
                    variant=hit.variant,
                    score=hit.score,
                    margin=hit.margin,
                    second_id=hit.second_id,
                    second_score=hit.second_score,
                    grid=(x, y, size),
                )
                best_box = (x, y, size)

        # 灰区：最高分不高不低，可能真解被粗排挡在 K 名之外，只对这一个窗口全量复核
        if best is not None and best_box is not None and UNCERTAIN_LOW <= best.score < UNCERTAIN_HIGH:
            x, y, size = best_box
            alt = self.identify_crop(frame[y : y + size, x : x + size], full=True, candidate_ids=candidate_ids)
            if alt is not None and alt.score > best.score:
                best = ServantHit(
                    servant_id=alt.servant_id,
                    variant=alt.variant,
                    score=alt.score,
                    margin=alt.margin,
                    second_id=alt.second_id,
                    second_score=alt.second_score,
                    grid=best_box,
                )
        return best

    def identify_detail_panel(self, frame: Any, candidate_ids: Iterable[str] | None = None) -> ServantHit | None:
        """识别从者详情页左侧的立绘。默认几何经实测标定。"""
        region = (
            DETAIL_SEARCH_LEFT[0],
            DETAIL_SEARCH_TOP[0],
            DETAIL_SEARCH_LEFT[-1] - DETAIL_SEARCH_LEFT[0],
            DETAIL_SEARCH_TOP[-1] - DETAIL_SEARCH_TOP[0],
        )
        return self.identify_in(frame, region, sizes=DETAIL_SEARCH_SIZE, step=5, candidate_ids=candidate_ids)
