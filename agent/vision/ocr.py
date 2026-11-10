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

    def __call__(self, roi: tuple[int, int, int, int]) -> str: ...


class MaaFWOcr:
    """生产实现：MaaFW 原生 OCR。

    只读不点。调用方负责给**小而准**的 ROI。
    """

    def __init__(self, context) -> None:
        self._context = context

    def __call__(self, roi: tuple[int, int, int, int]) -> str:
        from maa.pipeline import JOCR, JRecognitionType  # noqa: PLC0415

        detail = self._context.run_recognition_direct(
            JRecognitionType.OCR, JOCR(roi=roi, only_rec=True), None
        )
        if detail is None:
            return ""
        parts = [
            str(getattr(item, "text", "") or "")
            for item in detail.all_results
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

    def __call__(self, roi: tuple[int, int, int, int]) -> str:
        self.calls.append(roi)
        if roi in self._table:
            return self._table[roi]
        return self._table.get(None, "")


__all__ = ["MaaFWOcr", "Ocr", "StaticOcr"]
