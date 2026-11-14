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

#: 详情页左上角「关闭」按钮。
#:
#: ⚠ 与「从者选择」页的关闭 (60,40)、编队页的「◀返回」位置都不同——
#: 点错会退出编队流程，所以调用前必须确认「真的在详情页」。
DETAIL_CLOSE = (20, 23)

#: 详情页**右上角**的从者名（大字、右对齐）。
#:
#: 2026-11-14 实机标定：`(700, 0, 580, 50)` 读「伊吹童子」干净无噪声；
#: 往左放宽到 (600, 5, 680, 45) 会多读出一个装饰字符（`國伊吹童子`），
#: 靠词表能纠掉，但窄一点更好。
#:
#: ⚠ 名字**右对齐**：长名字会一直往左延伸——「阿周那〔Alter〕」实测超出 x=700
#: （读成 `阿周那「Aterl`），所以左边界放到 560。放宽后可能带进装饰符
#: （`國伊吹童子`），由词表解析纠掉。
NAME_ROI = (560, 0, 720, 50)

#: 名字的亮度阈值（白字带描边，纯白会漏笔画）——与助战页同一套路
_NAME_TEXT_LUMA = 180

_WAIT_ENTER_DETAIL = 2.0
_WAIT_BACK_FORMATION = 1.1
#: 长按按住多久才触发详情（实测 1.2s 稳定，短按会进「从者选择」）
LONG_PRESS_HOLD_S = 1.2


Screencap = Callable[[], Any]
Click = Callable[[int, int], bool]
#: 长按：`long_press(x, y, hold_s) -> bool`
LongPress = Callable[..., bool]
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


def _class_of_id(servant_id: str, servant_index: Any) -> str | None:
    """用 ServantIndex 查从者 ID 的职阶（100% 准确，比读 UI 靠谱）。"""
    if servant_index is None:
        return None
    try:
        entry = servant_index.get(int(servant_id))
    except (TypeError, ValueError, AttributeError):
        return None
    return getattr(entry, "class_name", None) if entry is not None else None


def _pick_id_by_class(
    ids: tuple[str, ...], classes: list[str | None] | None, slot: int, servant_index: Any
) -> str:
    """同名多版本时按**职阶**选一个；选不出来返回空串（不猜）。"""
    if len(ids) == 1:
        return ids[0]
    if not ids:
        return ""
    if not classes or slot - 1 >= len(classes):
        return ""
    want = classes[slot - 1]
    if not want:
        return ""
    matched = [sid for sid in ids if _class_of_id(sid, servant_index) == want]
    return matched[0] if len(matched) == 1 else ""


def identify_formation_ocr(
    screencap: Screencap,
    long_press: LongPress,
    ocr: Ocr,
    vocab: Any,
    slots: tuple[int, ...],
    slot_boxes: list[tuple[int, int, int, int]],
    *,
    classes: list[str | None] | None = None,
    servant_index: Any = None,
    click: Click | None = None,
    sleep: Sleeper = _noop_sleep,
    click_dy: int = 120,
) -> OcrFormationResult:
    """逐格**长按**进详情页、OCR 从者名、词表解析。

    **为什么是长按而不是点击**（2026-11-14 实机）

    在队伍确认页点从者格子，进的是「从者选择」（换人界面）——那里只有立绘和等级，
    **没有从者名**，读不出是谁。而**长按**直接打开从者详情，右上角就是大字名字，
    读完后点左上「关闭」原地返回。

    实测：
        长按第一格 (75,300) → 详情页右上角「伊吹童子」→ OCR + 词表 → 157400 ✓

    参数
    ----
    slot_boxes:
        6 个格子的职阶徽章 box（`read_slots` 给出），用于算长按点。
    vocab:
        `NameVocabulary`（从者词表）。解析不出就记空。
    classes:
        每格的职阶（`read_slots` 给出）。**同名从者靠它消歧**——
        「伊吹童子」有 Saber(104600) 和 Berserker(704300)，
        「宫本武藏」有 Saber(101700) 和 Berserker(703600)，
        只靠名字会判成「有多个版本，ID 不猜」，白丢一条信息。
    servant_index:
        `ServantIndex`，用来查 ID 对应的职阶。
    click:
        关闭详情页用；不传则无法返回（会停在详情页，调用方自己处理）。
    """
    result = OcrFormationResult()

    for slot in slots:
        if slot - 1 >= len(slot_boxes):
            result.trace.append(f"slot{slot}: 编队格子不足，跳过")
            break
        x, y, w, h = slot_boxes[slot - 1]
        point = (x + w // 2, y + h // 2 + click_dy)

        long_press(point[0], point[1], LONG_PRESS_HOLD_S)
        sleep(_WAIT_ENTER_DETAIL)
        frame = screencap()
        if frame is None:
            result.trace.append(f"slot{slot}: 截图失败")
            break

        # ⚠ 每格都是**新的一帧**（详情页），必须重新绑帧再读；
        # 绑着编队页那一帧去读详情页会读出一堆无关文字。
        text = ""
        try:
            binder = getattr(ocr, "with_frame", None)
            bound = binder(frame) if callable(binder) else ocr
            text = (bound(NAME_ROI) or "").strip()
        except Exception:  # noqa: BLE001 - OCR 失败按读不到处理
            text = ""

        name = vocab.resolve_name(text) if vocab is not None and text else None
        ids = vocab.resolve(text) if vocab is not None and text else ()
        if name:
            result.names[slot] = name
            chosen = _pick_id_by_class(ids, classes, slot, servant_index)
            result.servants[slot] = chosen
            if len(ids) > 1 and not chosen:
                result.trace.append(f"slot{slot}: {name} 有多个同名版本且职阶消歧失败，ID 不猜")
            result.trace.append(f"slot{slot}: OCR={text!r} → {name} ids={ids} → {chosen or '?'}")
        else:
            result.trace.append(f"slot{slot}: OCR={text!r} → 解析不出（记空）")

        # ⚠ 只有确认「读到了名字」才点关闭：没进详情页时，`DETAIL_CLOSE` 那个位置
        # 在编队页上是「◀返回」，点下去会退出整个编队流程。
        if name and click is not None:
            click(*DETAIL_CLOSE)
            sleep(_WAIT_BACK_FORMATION)
        elif click is None:
            result.trace.append(f"slot{slot}: 未提供 click，停在详情页")
            break
        else:
            result.trace.append(f"slot{slot}: 没读到名字，不敢点关闭（可能没进详情页）")
            break

    return result


__all__ = [
    "DETAIL_CLOSE",
    "LONG_PRESS_HOLD_S",
    "NAME_ROI",
    "OcrFormationResult",
    "identify_formation_ocr",
]
