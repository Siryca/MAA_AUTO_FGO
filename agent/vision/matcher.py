"""模板匹配库：绿幕掩码 + 逐模板阈值 + ROI 限定。

三个设计决定，都来自实测：

1. **绿幕必须自动识别。** MaaFgo 的图标类模板把背景填成精确的 (0,255,0) 抠图色键。
   实测 `菜单.png` 不加掩码在正确页面上只有 0.4189，加掩码 0.9987——不识别绿幕，
   这些模板等于废的，而且不会报错，只会"永远识别不到"。

2. **阈值逐模板给出，不设全局默认。** 低对比度模板的噪声底可达 0.97，全局 0.85
   会让它在所有页面稳定误命中。阈值来自 templates.json。

3. **ROI 是性能与安全的双重手段。** 性能上，全屏匹配 8 个模板约 60–100ms，
   限定 ROI 后降到几毫秒；安全上，点击落点必须在识别 ROI 之内，否则就是
   "认了 A 点了 B"。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from agent.infra.imaging import load_image

# 抠图色键容差。实测 MaaFgo 的绿幕是精确 (0,255,0)，留一点容差以容忍 PNG 重编码。
GREEN_TOLERANCE = 24
# 绿幕像素占比超过这个值才认为是抠图模板，避免误伤画面里恰好有绿色的普通模板。
GREEN_MIN_RATIO = 0.15


def green_mask_of(image: Any, tolerance: int = GREEN_TOLERANCE) -> tuple[Any | None, float]:
    """检测抠图绿幕，返回 (掩码, 绿幕占比)。掩码中 0=透明，255=参与匹配。"""
    import numpy as np  # noqa: PLC0415

    b = image[:, :, 0].astype(np.int16)
    g = image[:, :, 1].astype(np.int16)
    r = image[:, :, 2].astype(np.int16)
    chroma = (np.abs(b) <= tolerance) & (np.abs(g - 255) <= tolerance) & (np.abs(r) <= tolerance)
    ratio = float(chroma.mean())
    if ratio < GREEN_MIN_RATIO:
        return None, ratio
    return np.where(chroma, 0, 255).astype(np.uint8), ratio


# 白字掩码阈值：只把「三通道都超过此值」的像素当文字。实测标题页文字
# 旧版 255 / LB6 后 228，背景浅蓝白最高 243，深色背景 ~60；200 能在两边都
# 把白字与背景分开（浅背景的 243 会被 200 误收，但配合「从深背景截图提取模板」
# 就能避开——模板侧只有白字，匹配侧归一化抵消亮度差）。
WHITE_TEXT_MIN = 200


def white_mask_of(image: Any, threshold: int = WHITE_TEXT_MIN) -> tuple[Any, float]:
    """白字掩码：掩码中 255=白字像素（参与匹配），0=背景（忽略）。

    用于「白字印在会变化的背景上」的场景（如标题页的「点击屏幕」「清除缓存」），
    背景随剧情/活动换肤，但白字本身稳定。只匹配白字，忽略背景。
    """
    import numpy as np  # noqa: PLC0415

    b = image[:, :, 0].astype(np.int16)
    g = image[:, :, 1].astype(np.int16)
    r = image[:, :, 2].astype(np.int16)
    white = (r > threshold) & (g > threshold) & (b > threshold)
    ratio = float(white.mean())
    return np.where(white, 255, 0).astype(np.uint8), ratio


@dataclass(frozen=True)
class TemplateSpec:
    name: str
    path: Path
    threshold: float
    role: str
    host: tuple[str, ...]
    anchor: tuple[int, int, int, int] | None
    roi: tuple[int, int, int, int] | None
    green_ratio: float
    white_mask: bool = False
    method: str = "auto"
    """匹配算法。auto=按掩码类型沿用旧行为（绿幕 CCORR，无掩码 CCOEFF）。

    为什么要逐模板指定：白字模板的「白字所占面积」通常只有 7~10%，此时
    CCORR_NORMED 会被画面里的其它亮块拉满（实测负样本也能到 0.99，等于没有
    判别力）；换成 CCOEFF_NORMED（先减均值再算相关）后同批样本正 0.89~1.00、
    负 0.37~0.59，才有阈值可言。见 ADR-007。
    """

    @property
    def needs_green_mask(self) -> bool:
        return self.green_ratio >= GREEN_MIN_RATIO


@dataclass(frozen=True)
class Hit:
    name: str
    score: float
    box: tuple[int, int, int, int]
    """匹配位置，整帧坐标 (x, y, w, h)。"""
    threshold: float
    matched: bool
    seq: int
    ts: float
    cost_ms: float
    green_masked: bool

    @property
    def center(self) -> tuple[int, int]:
        x, y, w, h = self.box
        return x + w // 2, y + h // 2

    def __str__(self) -> str:
        flag = "HIT " if self.matched else "miss"
        return f"{flag} {self.name} {self.score:.4f}/{self.threshold} @{self.center}"


class TemplateLibrary:
    """按清单加载模板，提供单帧多模板匹配。"""

    def __init__(
        self,
        manifest_path: Path | str,
        image_root: Path | str,
        image_roots: Iterable[Path | str] | None = None,
        overlay_manifest: Path | str | None = None,
    ) -> None:
        self.manifest_path = Path(manifest_path)
        self.image_root = Path(image_root)
        #: 多根查找，后者覆盖前者。热更根放在最后即可覆盖安装目录。
        roots = [Path(r) for r in (image_roots if image_roots is not None else (image_root,))]
        self.image_roots = tuple(dict.fromkeys(roots))
        self._specs: dict[str, TemplateSpec] = {}
        self._images: dict[str, Any] = {}
        self._masks: dict[str, Any | None] = {}
        self._load_manifest()

        # 热更清单是**叠加**层，不是替换层：整体替换会让新版本随包新增的
        # 模板对老用户永久不可见（用户数据里的旧 templates.json 会一直覆
        # 盖安装目录里的新清单）。2026-12-13 加队伍编制锚点时踩到这一点。
        if overlay_manifest is not None:
            overlay = Path(overlay_manifest)
            if overlay.is_file() and overlay.resolve() != self.manifest_path.resolve():
                self._load_manifest(overlay)

    def _resolve_image(self, layer: str, name: str) -> Path | None:
        for root in reversed(self.image_roots):
            candidate = root / layer / "image" / name
            if candidate.is_file():
                return candidate
        for root in reversed(self.image_roots):
            candidate = root / "base" / "image" / name
            if candidate.is_file():
                return candidate
        return None

    def _load_manifest(self, manifest_path: Path | None = None) -> None:
        manifest_path = manifest_path or self.manifest_path
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        templates = data.get("templates", {})
        if not isinstance(templates, dict):
            raise ValueError(f"{manifest_path}: templates 必须是对象")

        for name, meta in templates.items():
            layer = meta.get("layer", "base")
            path = self._resolve_image(str(layer), str(name))
            if path is None:
                # 清单里可能有尚未采集的模板，加载时跳过而不是报错。
                # 真正的"该有却没有"由 validate_templates 判定，这里不重复报。
                continue

            anchor = meta.get("anchor")
            roi = meta.get("roi")
            self._specs[name] = TemplateSpec(
                name=name,
                path=path,
                threshold=float(meta.get("threshold") or 0.0),
                role=str(meta.get("role", "")),
                host=tuple(meta.get("host", ())),
                anchor=tuple(anchor) if anchor else None,
                roi=tuple(roi) if roi else None,
                green_ratio=float(meta.get("green_ratio", 0.0)),
                white_mask=bool(meta.get("white_mask", False)),
                method=str(meta.get("method", "auto")),
            )

    # ---- 查询 ----

    def __len__(self) -> int:
        return len(self._specs)

    def __contains__(self, name: str) -> bool:
        return name in self._specs

    def spec(self, name: str) -> TemplateSpec:
        return self._specs[name]

    def names(self) -> list[str]:
        return list(self._specs)

    def by_role(self, role: str) -> list[str]:
        return [n for n, s in self._specs.items() if s.role == role]

    def for_page(self, page: str) -> list[str]:
        return [n for n, s in self._specs.items() if page in s.host]

    def missing_threshold(self) -> list[str]:
        return [n for n, s in self._specs.items() if s.threshold <= 0]

    def decidable(self, name: str) -> bool:
        """阈值 <=0 的模板永远不会判为命中，参与匹配只是白付算力。

        实测：一个未标定模板的全屏匹配要 55ms，而带 ROI 的只要 1ms。
        把它留在循环里会让整套识别慢一个数量级，却不会带来任何判定能力。
        """
        spec = self._specs.get(name)
        return spec is not None and spec.threshold > 0

    def decision_targets(self, page: str | None = None) -> list[str]:
        """可用于决策的模板：有阈值（能命中），且尽量有 ROI（够快）。"""
        pool = self.for_page(page) if page else self.names()
        return [n for n in pool if self.decidable(n)]

    def page_candidates(self) -> list[str]:
        """可用于「当前在哪一页」判定的模板，按可信度排序。

        必须排除 shared_element：菜单/返回这类元素在多个页面同坐标出现，
        一旦参与页面判定，结果会永远报成「菜单」——看起来有结论，实际没有信息量。

        排序理由：页面标题（page_anchor）才是"这是哪一页"的权威答案；
        入口横幅（click_target）只是恰好在某页出现，命中它会报出一个像按钮名的页面名。
        """
        excluded = {"shared_element", "deprecated", "forbidden"}
        priority = {"page_anchor": 0, "phase_indicator": 1, "click_target": 2}
        pool = [
            (n, s) for n, s in self._specs.items()
            if self.decidable(n) and s.role not in excluded
        ]
        pool.sort(key=lambda item: (priority.get(item[1].role, 3), item[0]))
        return [n for n, _ in pool]

    # ---- 匹配 ----

    def _materialize(self, name: str) -> tuple[Any, Any | None]:
        if name not in self._images:
            image = load_image(str(self._specs[name].path))
            if self._specs[name].white_mask:
                mask, _ = white_mask_of(image)
            else:
                mask, _ = green_mask_of(image)
            self._images[name] = image
            self._masks[name] = mask
        return self._images[name], self._masks[name]

    def _match_raw(
        self,
        frame: Any,
        name: str,
        roi: tuple[int, int, int, int] | None,
    ) -> tuple[Any, tuple[int, int, int, int], bool, float]:
        """核心匹配：返回 (结果矩阵, 最佳框, 是否用了掩码, 耗时ms)。

        `match()` 与 `match_all()` 共用，保证两条路径的分数语义完全一致。
        """
        import cv2
        import numpy as np

        spec = self._specs[name]
        tpl, mask = self._materialize(name)

        x0, y0, rw, rh = roi or spec.roi or (0, 0, frame.shape[1], frame.shape[0])
        x0 = max(0, min(x0, frame.shape[1] - 1))
        y0 = max(0, min(y0, frame.shape[0] - 1))
        region = frame[y0 : y0 + rh, x0 : x0 + rw]

        start = time.perf_counter()
        # 算法选择：auto 保持历史行为（有掩码用 CCORR，无掩码用 CCOEFF），
        # 模板可在清单里显式指定 ccoeff/ccorr/sqdiff。
        # sqdiff（TM_SQDIFF_NORMED，0=完全一致）在这里被反相成相似度 1-x，
        # 好让 Hit.score 的语义（越大越像）在全库统一。
        method_name = spec.method
        if method_name == "sqdiff":
            method = cv2.TM_SQDIFF_NORMED
        elif method_name == "ccoeff":
            method = cv2.TM_CCOEFF_NORMED
        elif method_name == "ccorr":
            method = cv2.TM_CCORR_NORMED
        else:
            method = cv2.TM_CCORR_NORMED if mask is not None else cv2.TM_CCOEFF_NORMED
        if tpl.shape[0] > region.shape[0] or tpl.shape[1] > region.shape[1]:
            masked = False
            # 模板比区域还大 → 无从匹配。返回空矩阵（best score 0）。
            sim = np.zeros((1, 1), dtype=np.float32)
            loc = (0, 0)
        else:
            masked = mask is not None
            if mask is not None:
                result = cv2.matchTemplate(region, tpl, method, mask=mask)
            else:
                result = cv2.matchTemplate(region, tpl, method)
            # 常量画面（纯色、黑帧）会让相关系数除零产生 NaN，必须收敛成 0
            # （sqdiff 侧最差是 1.0），否则 minMaxLoc 可能给出 1.0，
            # 出现「黑屏全命中」的荒谬结果。
            worst = 1.0 if method == cv2.TM_SQDIFF_NORMED else 0.0
            result = np.nan_to_num(result, nan=worst, posinf=worst, neginf=worst)
            # 统一成「越大越像」的相似度矩阵：sqdiff 原生是越小越像，反相一下。
            # 这样 match() / match_all() 的分数语义一致，不用各自判断 method。
            if method == cv2.TM_SQDIFF_NORMED:
                sim = 1.0 - result
            else:
                sim = result
            _, _, _, loc = cv2.minMaxLoc(sim)
        cost_ms = (time.perf_counter() - start) * 1000.0
        h, w = tpl.shape[:2]
        box = (x0 + loc[0], y0 + loc[1], w, h)
        return sim, box, masked, cost_ms

    def match(
        self,
        frame: Any,
        name: str,
        *,
        roi: tuple[int, int, int, int] | None = None,
        seq: int = 0,
        ts: float = 0.0,
    ) -> Hit:
        spec = self._specs[name]
        result, box, masked, cost_ms = self._match_raw(frame, name, roi)
        score = self._best_score(result)
        return Hit(
            name=name,
            score=score,
            box=box,
            threshold=spec.threshold,
            matched=score >= spec.threshold > 0,
            seq=seq,
            ts=ts,
            cost_ms=cost_ms,
            green_masked=masked,
        )

    @staticmethod
    def _best_score(sim: Any) -> float:
        """从相似度矩阵取最佳分（矩阵已统一成「越大越像」）。"""
        import numpy as np  # noqa: PLC0415

        if sim is None or getattr(sim, "size", 0) == 0:
            return 0.0
        return float(np.max(sim))

    def match_all(
        self,
        frame: Any,
        name: str,
        *,
        roi: tuple[int, int, int, int] | None = None,
        threshold: float | None = None,
        max_count: int = 32,
        nms_ratio: float = 0.5,
        seq: int = 0,
        ts: float = 0.0,
    ) -> list[Hit]:
        """找出 ROI 里的**所有**命中（`match()` 只给最佳一个）。

        场景：同一个模板在一屏里出现多次（助战列表里每条都有一个「从者」标签）。

        参数
        ----
        threshold:
            命中阈值；缺省用模板自带的 `spec.threshold`。
        max_count:
            最多返回多少个（防止噪点刷屏）。
        nms_ratio:
            NMS 的抑制半径（相对模板宽高的比例）。同一处字形的多个重叠命中会被合并。
        """
        import cv2  # noqa: PLC0415

        spec = self._specs[name]
        thr = spec.threshold if threshold is None else threshold
        sim, _, masked, cost_ms = self._match_raw(frame, name, roi)
        if sim is None or getattr(sim, "size", 0) == 0:
            return []

        tpl_h, tpl_w = self._materialize(name)[0].shape[:2]
        x_off = (roi or spec.roi or (0, 0, 0, 0))[0]
        y_off = (roi or spec.roi or (0, 0, 0, 0))[1]

        work = sim.copy()
        hits: list[Hit] = []
        for _ in range(max_count):
            _, score, _, loc = cv2.minMaxLoc(work)
            if score < thr:
                break
            box = (x_off + loc[0], y_off + loc[1], tpl_w, tpl_h)
            hits.append(
                Hit(
                    name=name,
                    score=float(score),
                    box=box,
                    threshold=thr,
                    matched=True,
                    seq=seq,
                    ts=ts,
                    cost_ms=cost_ms,
                    green_masked=masked,
                )
            )
            # 抑制邻域
            rx = max(1, int(tpl_w * nms_ratio))
            ry = max(1, int(tpl_h * nms_ratio))
            x1 = max(0, loc[0] - rx)
            y1 = max(0, loc[1] - ry)
            x2 = min(work.shape[1], loc[0] + rx + 1)
            y2 = min(work.shape[0], loc[1] + ry + 1)
            work[y1:y2, x1:x2] = -1.0
        return hits

    def match_many(
        self,
        frame: Any,
        names: Iterable[str],
        *,
        seq: int = 0,
        ts: float = 0.0,
    ) -> dict[str, Hit]:
        """在同一帧上匹配多个模板。一次决策只用一帧，不做重复截图。

        未标定阈值（threshold<=0）的模板会被跳过：它们不可能判为命中，
        留在循环里只是把每轮耗时抬高一到两个数量级。
        """
        return {
            name: self.match(frame, name, seq=seq, ts=ts)
            for name in names
            if name in self._specs and self._specs[name].threshold > 0
        }

    def first_hit(
        self,
        frame: Any,
        names: Iterable[str],
        *,
        seq: int = 0,
        ts: float = 0.0,
    ) -> tuple[Hit | None, dict[str, Hit]]:
        """按 names 的顺序返回第一个命中的，语义对齐 MaaFW 的 next 列表。"""
        order = [n for n in names if self.decidable(n)]
        hits = self.match_many(frame, order, seq=seq, ts=ts)
        for name in order:
            hit = hits.get(name)
            if hit is not None and hit.matched:
                return hit, hits
        return None, hits

    def best_hit(
        self,
        frame: Any,
        names: Iterable[str],
        *,
        seq: int = 0,
        ts: float = 0.0,
    ) -> tuple[Hit | None, dict[str, Hit]]:
        """返回分值最高的命中项，用于诊断而不是决策。"""
        order = [n for n in names if self.decidable(n)]
        hits = self.match_many(frame, order, seq=seq, ts=ts)
        matched = [h for h in hits.values() if h.matched]
        if not matched:
            return None, hits
        return max(matched, key=lambda h: h.score), hits
