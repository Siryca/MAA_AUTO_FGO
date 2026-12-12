"""战败画面识别：模板未标定前的 OCR 兜底。

为什么单独一层
--------------
M2 的结束态要求「胜 / 败 / 超时」三者可区分，但战败弹窗目前没有可靠模板
（见 `perception.py` 的注释）。没有识别时，战败画面会落到 `other`，只能等
`max_stall_steps=120`（约 60 秒）的保护退出，最终结果还是 `timeout`，不是
`lose`——上层无法区分「打输了」和「卡死了」。

这里不猜按钮、不点「撤退」，只读屏幕中央的标题文字，命中就返回 True。
真正的模板标定仍要做（拿到实机战败帧后补 `battle/defeat_zh.png`），
本模块只负责在标定前把「战败」从「未知卡死」里分出来。

ROI 取屏幕中央偏上：FGO 战败标题「战斗不能」在这个区域；不读全屏，
避免把结算页、活动公告里的同类词误当成战败。
"""

from __future__ import annotations

from typing import Any, Protocol

#: 战败标题可能出现的区域（1280×720 逻辑坐标）。
#: 取宽一点覆盖「战斗不能」整行；只在上半屏，避免按钮文字。
DEFEAT_ROI = (320, 160, 640, 320)

#: 只放标题级关键词。不要放「撤退」——它在正常菜单/编队页也会出现。
DEFEAT_KEYWORDS = (
    "战斗不能",
    "戰鬥不能",
    "GAME OVER",
    "GAMEOVER",
)


class OcrLike(Protocol):
    def __call__(self, roi: tuple[int, int, int, int]) -> str: ...


def _read_text(ocr: Any, roi: tuple[int, int, int, int]) -> str:
    """优先用 items()（带文本检测），没有就退回 __call__。"""
    if hasattr(ocr, "items"):
        return " ".join(text for text, _box in ocr.items(roi))
    return str(ocr(roi) or "")


def looks_like_defeat(ocr: Any, frame: Any, roi: tuple[int, int, int, int] = DEFEAT_ROI) -> bool:
    """读一帧中央标题，判断是否战败。

    `ocr` 可以是已绑帧的 OCR，也可以是 `MaaFWOcr` 这种需要 `with_frame(frame)`
    的生产实现。异常不在这里吞：调用方（BattleRuntime）负责记录并继续等，
    避免一次 OCR 失败被误判成战败。
    """
    bound = ocr.with_frame(frame) if hasattr(ocr, "with_frame") else ocr
    text = _read_text(bound, roi)
    compact = "".join(text.split()).upper()
    return any(keyword.upper() in compact for keyword in DEFEAT_KEYWORDS)


__all__ = ["DEFEAT_KEYWORDS", "DEFEAT_ROI", "looks_like_defeat"]
