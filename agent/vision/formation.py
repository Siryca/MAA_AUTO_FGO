"""编队页解析：定位格子 → 读职阶 + 星数 → 候选约束。

借鉴 MaaAssistantArknights「职业图标定位 + 数据表反查」的完整链路，
把编队页识别拆成三步（实测标定，2026-11-08）：

    1. ClassIconLibrary 匹配职阶徽章（稳定小图标，0.99+ vs 噪声 0.43~0.57），
       定位每个格子并读出职阶；
    2. rarity.count_stars 数金色星星读出稀有度（助战格无星行，返回 None）；
    3. ServantIndex.candidates(职阶, 星数) 把候选从 472 缩到该职阶的几十个。

职阶 + 星数是**稳定的 UI 元素**，不随从者立绘变化——这就是 MAA 的核心：
先识别最小化的稳定信息，再查表反推，而不是直接硬刚会变的立绘像素。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent.vision.class_icon import ClassHit, ClassIconLibrary
from agent.vision.rarity import count_stars


@dataclass(frozen=True)
class SlotInfo:
    """编队页一个格子的解析结果。"""

    index: int  # 0-based，从左到右
    class_name: str
    variant: str
    rarity: int | None  # None = 助战格/无星行
    box: tuple[int, int, int, int]

    def describe(self) -> str:
        r = str(self.rarity) if self.rarity is not None else "?"
        return f"[{self.index}] {self.class_name}/{self.variant} {r}星 box={self.box}"


def read_slots(
    frame: Any,
    image_root: Path | str,
    *,
    min_class_score: float = 0.85,
) -> list[SlotInfo]:
    """解析编队页，返回从左到右的格子列表。"""
    library = ClassIconLibrary(image_root)
    hits = library.detect(frame, min_score=min_class_score)
    slots: list[SlotInfo] = []
    for i, hit in enumerate(hits):
        slots.append(
            SlotInfo(
                index=i,
                class_name=hit.class_name,
                variant=hit.variant,
                rarity=count_stars(frame, hit.box, image_root),
                box=hit.box,
            )
        )
    return slots


def candidates_for(
    slot: SlotInfo,
    index: Any,
) -> list[int]:
    """一个格子对应的候选从者 id 列表（含稀有度约束）。"""
    return index.candidates(slot.class_name, slot.rarity)
