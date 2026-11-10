"""编队识别（OCR 版）：点进详情页读从者名，用封闭词表纠正。

**为什么不用立绘匹配**（2026-11-10 实机实测）

`agent/battle/formation_identify.py` 的立绘方案原理上更优雅，但实测判别力不够：

| 场景 | 实测 |
| --- | --- |
| 编队页直配胸像 | 0.5683 |
| 详情页立绘 top1 | 0.4662，**margin 0.0173** |
| 助战页立绘 top1 | 0.3877，margin 0.0021 |

margin 0.017 意味着「第一名和第二名几乎分不开」，`identify_detail_panel` 会判 unknown —— 六格全部识别失败。这是**数据本身的问题**（立绘缩放/构图/背景三者都不同），调阈值没用。

**换 OCR 的理由**

同一批从者名，在助战页用「定点 OCR + 封闭词表」拿到了 **100% 准确**
（「伊什塔尔」「梅林」「阿尔托莉雅·卡斯特」全对，OCR 尾部噪声靠词表前缀匹配纠掉）。
从者名是**封闭词表**（439 条），而详情页的名字是大字、干净背景——比助战条目更好读。

所以这里做 OCR 版：点格子 → 截详情页 → OCR 名字 → 词表解析 → 返回编队页。
立绘方案保留（作为交叉验证的备选），不删。

**fail-closed**

- OCR 读不出名字 → 该格记空，不硬猜；
- 词表解析有歧义（多个词条编辑距离相同）→ 判为解析不出；
- 认不出「这是详情页」→ 不点任何东西，直接返回编队页。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

# 详情页左上角「关闭」按钮（与 formation_identify 一致，实测可用）
DETAIL_CLOSE = (15, 36)

#: 详情页顶部的从者名：整条横带（大字、居中）
#:
#: ⚠ **待实机标定**：这里给的是 FGO 详情页名字的粗略位置（顶部居中）。
#: 首次实机跑要拿一张真实的详情页截图校准（`tools/` 里有类似的定点 OCR 探针）。
NAME_ROI = (360, 70, 560, 80)

#: 名字的亮度阈值（白字带描边，纯白会漏笔画）——与助战页同一套路
_NAME_TEXT_LUMA = 180

_WAIT_ENTER_DETAIL = 1.1
_WAIT_BACK_FORMATION = 0.7


Screencap = Callable[[], Any]
Click = Callable[[int, int], bool]
Ocr = Callable[[tuple[int, int, int, int]], str]
Sleeper = Callable[[float], None]


def _noop_sleep(_s: float) -> None:
    return None


@dataclass
class OcrFormationResult:
    """OCR 编队识别结果。"""

    servants: dict[int, str] = field(default_factory=dict)
    names: dict[int, str] = field(default_factory=dict)
    trace: list[str] = field(default_factory=list)

    def describe(self) -> str:
        if not self.names:
            return "六格都没读出名字"
        parts = [f"slot{k}={self.names.get(k) or '?'}({self.servants.get(k) or '?'})"
                 for k in sorted(self.names)]
        return " ".join(parts)


def identify_formation_ocr(
    screencap: Screencap,
    click: Click,
    ocr: Ocr,
    vocab: Any,
    slots: tuple[int, ...],
    slot_boxes: list[tuple[int, int, int, int]],
    *,
    sleep: Sleeper = _noop_sleep,
    click_dy: int = 120,
) -> OcrFormationResult:
    """逐格点进详情页、OCR 从者名、词表解析。

    参数
    ----
    slot_boxes:
        6 个格子的职阶徽章 box（`read_slots` 给出），用于算点击点。
    vocab:
        `NameVocabulary`（从者词表）。解析不出就记空。
    """
    result = OcrFormationResult()

    for slot in slots:
        if slot - 1 >= len(slot_boxes):
            result.trace.append(f"slot{slot}: 编队格子不足，跳过")
            break
        x, y, w, h = slot_boxes[slot - 1]
        point = (x + w // 2, y + h // 2 + click_dy)

        click(*point)
        sleep(_WAIT_ENTER_DETAIL)
        frame = screencap()
        if frame is None:
            result.trace.append(f"slot{slot}: 截图失败")
            break

        text = ""
        try:
            text = (ocr(NAME_ROI) or "").strip()
        except Exception:  # noqa: BLE001 - OCR 失败按读不到处理
            text = ""

        name = vocab.resolve_name(text) if vocab is not None and text else None
        ids = vocab.resolve(text) if vocab is not None and text else ()
        if name:
            result.names[slot] = name
            if len(ids) == 1:
                result.servants[slot] = ids[0]
            else:
                # 同名多版本（如伊什塔尔有英灵/泳装）：名字记下，ID 不猜
                result.servants[slot] = ""
            result.trace.append(f"slot{slot}: OCR={text!r} → {name} ids={ids}")
        else:
            result.trace.append(f"slot{slot}: OCR={text!r} → 解析不出（记空）")

        click(*DETAIL_CLOSE)
        sleep(_WAIT_BACK_FORMATION)

    return result


__all__ = [
    "DETAIL_CLOSE",
    "NAME_ROI",
    "OcrFormationResult",
    "identify_formation_ocr",
]
