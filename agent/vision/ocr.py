"""OCR 封装：把 MaaFW 的原生 OCR 能力包成一个「给 ROI、拿文本」的窄接口。

**为什么要有这一层**

1. **生产与测试要能共用逻辑**。生产跑在 MaaFW 的 `Context` 里（能调
   `run_recognition_direct`）；测试是离线的，不能连设备。接口必须窄到两边都能实现。
2. **OCR 必须用小 ROI**（实测结论，2026-11-10）：
   - 对助战列表整块（900×540）做 OCR，返回 21 段文本全是 `巨`，score 0.157 —— 纯垃圾；
   - 对同一个字用紧 ROI（130×40）做 OCR，返回 `伊什塔尔`，score 接近 1.0。
   所以调用方**必须**自己切好 ROI，本模块不做自动切分（那是业务逻辑的事）。
3. **这不是 `agent/state/glyphs.py` 的替代**。那里读的是 FGO 的描边艺术字数字，
   PP-OCR 在那上面实测失败（把 `633 341` 读成 `二中`）；这里的场景是
   **常规中文字体**（白色描边字 / 金黄色字），实测可读。

用法::

    from maa.pipeline import JOCR, JRecognitionType

    ocr = MaaFWOcr(context)
    text = ocr((300, 483, 480, 42))
"""

from __future__ import annotations

from typing import Protocol


class Ocr(Protocol):
    """读一个 ROI 的文本。返回空串表示没读到。"""

    def items(self, roi: tuple[int, int, int, int]) -> list[tuple[str, tuple[int, int, int, int]]]:
        """读出 ROI 里的**多段**文本及其真实坐标（`(text, (x, y, w, h))`）。

        为什么要这个：助战条目里「好友名」与「从者/宝具」的间距**不是固定的**
        （实测两条好友条目分别是 -141 与 -73），用固定偏移会读到上一条的宝具行。
        让 OCR 自己做文本检测（`only_rec=False`），拿回来的 box 就是真实位置，
        再按「离从者标签最近」挑一条，就不依赖猜偏移了。

        ⚠ `box` 是**相对整帧**的坐标（MaaFW 会加上 ROI 原点）。
        """
        if self._frame is None:
            raise RuntimeError(
                "MaaFWOcr 未绑定帧：MaaFW 不接受 image=None。"
                "请用 ocr.with_frame(frame) 后再调用。"
            )
        from maa.pipeline import JOCR, JRecognitionType  # noqa: PLC0415

        detail = self._context.run_recognition_direct(
            JRecognitionType.OCR, JOCR(roi=list(roi), only_rec=False), self._frame
        )
        if detail is None:
            return []
        out: list[tuple[str, tuple[int, int, int, int]]] = []
        for item in getattr(detail, "all_results", ()) or ():
            text = str(getattr(item, "text", "") or "").strip()
            box = getattr(item, "box", None)
            if not text or box is None:
                continue
            try:
                x, y, w, h = (int(v) for v in box)
            except (TypeError, ValueError):
                continue
            out.append((text, (x, y, w, h)))
        return out

    def __call__(self, roi: tuple[int, int, int, int]) -> str: ...


class MaaFWOcr:
    """生产实现：MaaFW 原生 OCR。

    只读不点。调用方负责给**小而准**的 ROI。

    ⚠⚠ **必须绑定一帧**（2026-11-14 实机踩到，代价很大）

    MaaFW 的识别接口第三个参数传 `None` **不会**「自动截当前屏幕」，
    而是抛 `TypeError: value must be a numpy.ndarray`。异常被上层
    `except` 吞掉，表现为**所有 OCR 都返回空串**：

    - 助战名字一直是 `从者=? 宝具=?` → 候选链永远落到「客将/任意」；
    - 战斗 HUD 读不出 → 波次永远停在 1；
    - 编队详情页名字读不出。

    ADR-017 §9.3 曾把它误判成「补模型就好」，ADR-018 补了模型后产线仍然读不出，
    直到 2026-11-14 用探针逐个试四种调用组合才定位到 `image=None` 这一条。

    所以现在的契约是：**先 `with_frame(frame)` 再用**。
    没绑帧就抛异常——静默返回空串会让人误判成「识别能力不足」。
    """

    def __init__(self, context, frame=None) -> None:
        self._context = context
        self._frame = frame

    def with_frame(self, frame):
        """绑定一帧，返回新实例（不改自身，方便同一次任务里复用 context）。"""
        return MaaFWOcr(self._context, frame)

    def items(self, roi: tuple[int, int, int, int]) -> list[tuple[str, tuple[int, int, int, int]]]:
        """读出 ROI 里的**多段**文本及其真实坐标（`(text, (x, y, w, h))`）。

        为什么要这个：助战条目里「好友名」与「从者/宝具」的间距**不是固定的**
        （实测两条好友条目分别是 -141 与 -73），用固定偏移会读到上一条的宝具行。
        让 OCR 自己做文本检测（`only_rec=False`），拿回来的 box 就是真实位置，
        再按「离从者标签最近」挑一条，就不依赖猜偏移了。

        ⚠ `box` 是**相对整帧**的坐标（MaaFW 会加上 ROI 原点）。
        """
        if self._frame is None:
            raise RuntimeError(
                "MaaFWOcr 未绑定帧：MaaFW 不接受 image=None。"
                "请用 ocr.with_frame(frame) 后再调用。"
            )
        from maa.pipeline import JOCR, JRecognitionType  # noqa: PLC0415

        detail = self._context.run_recognition_direct(
            JRecognitionType.OCR, JOCR(roi=list(roi), only_rec=False), self._frame
        )
        if detail is None:
            return []
        out: list[tuple[str, tuple[int, int, int, int]]] = []
        for item in getattr(detail, "all_results", ()) or ():
            text = str(getattr(item, "text", "") or "").strip()
            box = getattr(item, "box", None)
            if not text or box is None:
                continue
            try:
                x, y, w, h = (int(v) for v in box)
            except (TypeError, ValueError):
                continue
            out.append((text, (x, y, w, h)))
        return out

    def __call__(self, roi: tuple[int, int, int, int]) -> str:
        if self._frame is None:
            raise RuntimeError(
                "MaaFWOcr 未绑定帧：MaaFW 不接受 image=None。"
                "请用 ocr.with_frame(frame) 后再调用。"
            )
        from maa.pipeline import JOCR, JRecognitionType  # noqa: PLC0415

        detail = self._context.run_recognition_direct(
            JRecognitionType.OCR, JOCR(roi=list(roi), only_rec=True), self._frame
        )
        if detail is None:
            return ""
        parts = [
            str(getattr(item, "text", "") or "")
            for item in getattr(detail, "all_results", ()) or ()
            if getattr(item, "text", None)
        ]
        return "".join(parts).strip()


class StaticOcr:
    """离线实现：按 ROI 查表返回固定文本。

    用途：单元测试与固定帧回放。键是 ROI 的元组（或 None 表示任意 ROI）。
    """

    def __init__(self, table: dict[tuple[int, int, int, int] | None, str]) -> None:
        self._table = dict(table)
        self.calls: list[tuple[int, int, int, int]] = []

    def items(self, roi: tuple[int, int, int, int]) -> list[tuple[str, tuple[int, int, int, int]]]:
        """读出 ROI 里的**多段**文本及其真实坐标（`(text, (x, y, w, h))`）。

        为什么要这个：助战条目里「好友名」与「从者/宝具」的间距**不是固定的**
        （实测两条好友条目分别是 -141 与 -73），用固定偏移会读到上一条的宝具行。
        让 OCR 自己做文本检测（`only_rec=False`），拿回来的 box 就是真实位置，
        再按「离从者标签最近」挑一条，就不依赖猜偏移了。

        ⚠ `box` 是**相对整帧**的坐标（MaaFW 会加上 ROI 原点）。
        """
        if self._frame is None:
            raise RuntimeError(
                "MaaFWOcr 未绑定帧：MaaFW 不接受 image=None。"
                "请用 ocr.with_frame(frame) 后再调用。"
            )
        from maa.pipeline import JOCR, JRecognitionType  # noqa: PLC0415

        detail = self._context.run_recognition_direct(
            JRecognitionType.OCR, JOCR(roi=list(roi), only_rec=False), self._frame
        )
        if detail is None:
            return []
        out: list[tuple[str, tuple[int, int, int, int]]] = []
        for item in getattr(detail, "all_results", ()) or ():
            text = str(getattr(item, "text", "") or "").strip()
            box = getattr(item, "box", None)
            if not text or box is None:
                continue
            try:
                x, y, w, h = (int(v) for v in box)
            except (TypeError, ValueError):
                continue
            out.append((text, (x, y, w, h)))
        return out

    def items(self, roi: tuple[int, int, int, int]) -> list[tuple[str, tuple[int, int, int, int]]]:
        """离线替身：把查表结果当成一段位于 ROI 起点的文本。"""
        text = self(roi)
        return [(text, roi)] if text else []

    def __call__(self, roi: tuple[int, int, int, int]) -> str:
        self.calls.append(roi)
        if roi in self._table:
            return self._table[roi]
        return self._table.get(None, "")


__all__ = ["MaaFWOcr", "Ocr", "StaticOcr"]
