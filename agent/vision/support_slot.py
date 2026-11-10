"""助战位定位：编队页里「**哪一格**是助战位」。

**为什么不能写死格位**（用户纠正，2026-11-10）

用户原话：

> 你错了，第四格是普通从者位，不是助战位，而且助战的位置是可以自己换的，
> 第一格到第六格都可以是助战位，在从者职介右侧会有标记「助战」两字的是助战位。

FGO 编队页 6 个槽位（前排 3 + 后排 3）里，助战从者占哪一格**由玩家决定**，
而且**不是每次都一样**（游戏会记住上次编队，玩家也能随时换）。
所以「第 4 格是助战位」这种假设是错的——我一度就是这么错的，
那次第 4 格其实站着个普通盾兵。

**判据只有一个**：**从者职阶徽章右侧紧贴着那个「+助战」红字按钮的那一格**。

实测（2026-11-10，两张真实编队页帧 `04_formation.png` / `05_guest_filled.png`）：

| 帧 | 6 个职阶徽章 x 中心 | 「+助战」按钮 box | 判定 |
| --- | --- | --- | --- |
| `04_formation.png` | 73 / 273 / **473** / 688 / 888 / 1088 | (500, 182, 106, 30) | 助战位 = 第 3 格 |
| `05_guest_filled.png` | 同上 | (500, 182, 106, 30) | 助战位 = 第 3 格 |

按钮左沿 500 = 徽章右沿 489 + 11px，**紧邻右侧**——这就是用户说的
「职阶图标右侧有『助战』二字」。

模板判别力（实测）：

| 画面 | `support/btn_add_support.png` 得分 |
| --- | --- |
| 编队页（助战位） | **1.000 / 0.924** |
| 助战选择页 | 0.353 |
| 助战选择页标记模板（右上标题） | 0.282 |

阈值 0.80，噪声底差 0.45，够稳。**这个模板可以放心用整行 ROI**——
不必因为「助战位可能换格」而缩小搜索范围（那正是旧版 pipeline 的毛病）。

**本模块是编队页几何的唯一来源**，别处不要另写 ROI 字面量。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------- 几何常量（实测）

#: 「+助战」按钮模板（红字白底小按钮，编队页助战位上）
SUPPORT_MARK_TEMPLATE = "support/btn_add_support.png"
#: 编队页 6 个槽位的职阶徽章 x 中心（左→右）。两张真实编队页帧完全一致。
#:
#: 前 3 格是前排（先攻/备位成员），后 3 格是后排（支援成员），
#: 所以 3→4 的间距 215 比其它 200 多 15px。
SLOT_BADGE_X: tuple[int, ...] = (73, 273, 473, 688, 888, 1088)
#: 职阶徽章的 y 上沿与高度
SLOT_BADGE_Y = 168
SLOT_BADGE_H = 27
#: 整行搜索 ROI：6 个槽位的徽章 + 「+助战」按钮都在这一行
SUPPORT_ROW_ROI = (0, 150, 1280, 80)
#: 「+助战」标记的命中阈值（实测命中 1.000 / 0.924，噪声 0.353）
MARK_MIN_SCORE = 0.80
#: 标记左沿与徽章右沿的最大间距（实测 11px，留 40px 裕度）
MARK_GAP_MAX = 40
#: 职阶徽章的命中下限（与 ClassIconLibrary.MIN_SCORE 一致）
CLASS_MIN_SCORE = 0.85
#: 编队页右下角「开始任务」按钮（判「确实回到了编队页」）
TPL_START_TASK = "battle/开始任务.png"
#: 「开始任务」的搜索 ROI
FORMATION_ROI = (1060, 620, 200, 90)
#: 「开始任务」的命中阈值（实测 0.9995，噪声底 0.6118）
START_TASK_MIN_SCORE = 0.95


# ---------------------------------------------------------------- 结果类型


@dataclass(frozen=True)
class SupportSlot:
    """编队页里的助战位。

    `slot_index` 是 0-based 的槽位序号（0 = 最左），由固定几何推出来
    （槽位位置是编队页的布局常量，与「谁当助战」无关）。
    """

    slot_index: int
    #: 「+助战」按钮的 box (x, y, w, h)——助战位的判定依据
    mark_box: tuple[int, int, int, int]
    #: 该槽位职阶徽章的 box；识别不到时为 None
    icon_box: tuple[int, int, int, int] | None = None
    #: 该槽位从者的职阶（英文 class_name）；识别不到时为 None
    class_name: str | None = None
    #: 职阶识别的置信分
    class_score: float = 0.0
    #: 「+助战」标记的匹配分
    mark_score: float = 0.0

    @property
    def mark_point(self) -> tuple[int, int]:
        """「+助战」按钮中心（点击点）。"""
        x, y, w, h = self.mark_box
        return (x + w // 2, y + h // 2)

    def describe(self) -> str:
        return (
            f"助战位=第{self.slot_index + 1}格 职阶={self.class_name or '?'}"
            f"({self.class_score:.3f}) 标记分={self.mark_score:.3f} mark={self.mark_box}"
        )


# ---------------------------------------------------------------- 职阶图标库（缓存）


_class_lib_cache: dict[str, Any] = {}


def _class_library(image_root: Path | str | None):
    """职阶图标库单例（构造要读 41 张 PNG，不能每次重建）。"""
    if image_root is None:
        from agent.infra.paths import paths  # noqa: PLC0415

        image_root = paths().resource / "base" / "image"
    key = str(Path(image_root))
    lib = _class_lib_cache.get(key)
    if lib is None:
        from agent.vision.class_icon import ClassIconLibrary  # noqa: PLC0415

        lib = ClassIconLibrary(image_root)
        _class_lib_cache[key] = lib
    return lib


# ---------------------------------------------------------------- 定位


def slot_index_of(mark_x: int) -> int:
    """由「+助战」按钮的 x 推它是第几格。

    取**最靠左且仍在按钮左边**的那个槽位徽章——按钮紧贴在徽章右侧，
    所以「左边最近的徽章」就是它所属的槽位。

    例：按钮 x=500 → 徽章 473（第 3 格）→ 返回 2。
    """
    best = -1
    for i, badge_x in enumerate(SLOT_BADGE_X):
        if badge_x < mark_x:
            best = i
        else:
            break
    return best


def find_support_slot(
    frame: Any,
    library: Any,
    *,
    image_root: Path | str | None = None,
    min_mark_score: float = MARK_MIN_SCORE,
) -> SupportSlot | None:
    """找出编队页里的助战位。

    找不到「+助战」标记就返回 None（fail-closed：认不出来就不点）。
    职阶徽章是**加分项**：读不到职阶不影响助战位的判定，
    因为助战位的判据是标记本身，不是徽章。
    """
    hit = library.match(frame, SUPPORT_MARK_TEMPLATE, roi=SUPPORT_ROW_ROI)
    mark_score = float(getattr(hit, "score", 0.0))
    if mark_score < min_mark_score:
        return None
    mark_box = tuple(int(v) for v in hit.box)

    index = slot_index_of(mark_box[0])
    slot = SupportSlot(
        slot_index=index,
        mark_box=mark_box,  # type: ignore[arg-type]
        mark_score=mark_score,
    )

    # ---- 职阶徽章（尽力而为）----
    try:
        icons = _class_library(image_root).detect(
            frame, roi=SUPPORT_ROW_ROI, min_score=CLASS_MIN_SCORE
        )
    except Exception:  # noqa: BLE001 - 读不到职阶不影响助战位判定
        return slot

    # 徽章右沿紧邻标记左沿的那个，就是这一格的徽章
    best = None
    for icon in icons:
        right = icon.box[0] + icon.box[2]
        gap = mark_box[0] - right
        if 0 <= gap <= MARK_GAP_MAX and (best is None or right > best.box[0] + best.box[2]):
            best = icon
    if best is not None:
        slot = SupportSlot(
            slot_index=slot.slot_index,
            mark_box=slot.mark_box,
            icon_box=tuple(int(v) for v in best.box),  # type: ignore[arg-type]
            class_name=best.class_name,
            class_score=float(best.score),
            mark_score=slot.mark_score,
        )
    return slot


def is_formation_page(
    frame: Any,
    library: Any,
    *,
    threshold: float = START_TASK_MIN_SCORE,
) -> bool:
    """当前画面是不是编队确认页。

    判据是右下角「开始任务」按钮（实测 0.9995 / 噪声底 0.6118）。

    **为什么要专门判这个**：ADR-015 的教训是「像素差 ≠ 到达期望界面」，
    点完之后只做「画面变了」或「不再是助战页」这种检查是不够的——
    落到别的页面上也算「不再是助战页」。必须认准一个**只出现在编队页**的元素。
    """
    hit = library.match(frame, TPL_START_TASK, roi=FORMATION_ROI)
    return float(getattr(hit, "score", 0.0)) >= threshold


__all__ = [
    "CLASS_MIN_SCORE",
    "FORMATION_ROI",
    "MARK_GAP_MAX",
    "MARK_MIN_SCORE",
    "SLOT_BADGE_H",
    "SLOT_BADGE_X",
    "SLOT_BADGE_Y",
    "START_TASK_MIN_SCORE",
    "SUPPORT_MARK_TEMPLATE",
    "SUPPORT_ROW_ROI",
    "SupportSlot",
    "TPL_START_TASK",
    "find_support_slot",
    "is_formation_page",
    "slot_index_of",
]
