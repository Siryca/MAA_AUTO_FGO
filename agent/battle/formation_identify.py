"""编队页从者自动识别：把编队格子映射到 servant_id（出战从者）。

这是「编队 → servant_id」自动接上的关键一环，供战斗引擎的 servant_map 使用。

流程（docs/05 §3 采纳的「详情页匹配」）：
    1. 截编队页 → read_slots 定位 6 格 + 读职阶 + 星数；
    2. 对前 3 格（出战位），点格子中心进详情页；
    3. 截详情页 → identify_detail_panel（+ 职阶/星数候选约束）→ servant_id；
    4. 点左上角「关闭」返回编队页；
    5. 重复，返回 slot(1..3) → servant_id 映射。

为什么走详情页而不是直接匹配编队页胸像：编队页格子里是胸像，直接匹配只有
0.5683；详情页是与 ServantStatus 同源的立绘，实测 0.92，加上候选约束 margin
从 0.47 拉到 0.64。

纪律：本模块负责「点格子 + 识别 + 返回」的完整流程，识别结果 fail-closed
（识别不到该格记 None，不硬猜）。所有坐标集中在文件顶部，便于实测校准。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

# 格子点击点 = 职阶图标 box 中心 + 向下偏移（点到胸像，避开职阶图标/星数/礼装）。
SLOT_CLICK_DY = 120
# 详情页左上角「关闭」按钮（白色标签 ◀关闭），返回编队页。
DETAIL_CLOSE = (15, 36)
# 点击后的页面切换等待（秒）。
_WAIT_ENTER_DETAIL = 0.8
_WAIT_BACK_FORMATION = 0.5
# 详情页识别失败后的重试次数。
MAX_RETRY = 2

Screencap = Callable[[], Any]
Click = Callable[[int, int], bool]
Sleeper = Callable[[float], None]


def _noop_sleep(_s: float) -> None:
    return None


@dataclass
class FormationServants:
    """编队识别结果。"""

    slots: list[Any]  # 完整 6 格 SlotInfo
    servants: dict[int, str]  # 出战位 slot(1..3) → servant_id；识别不到则不在此表

    def describe(self) -> str:
        parts = []
        for slot in (1, 2, 3):
            sid = self.servants.get(slot)
            parts.append(f"slot{slot}={sid or '?'}")
        return " ".join(parts)


def identify_formation(
    screencap: Screencap,
    click: Click,
    library: Any,
    index: Any,
    image_root: Any,
    *,
    sleep: Sleeper = _noop_sleep,
    slots_to_identify: tuple[int, ...] = (1, 2, 3),
) -> FormationServants:
    """识别编队页，返回出战从者映射。

    - library：ServantLibrary（详情页立绘匹配）
    - index：ServantIndex（职阶/星数候选约束）
    - image_root：图片资源根（read_slots 用）
    - slots_to_identify：要识别的出战位（默认 1..3）
    """
    from agent.vision.formation import read_slots  # noqa: PLC0415

    frame = screencap()
    slots = read_slots(frame, image_root)
    servants: dict[int, str] = {}

    for slot in slots_to_identify:
        if slot - 1 >= len(slots):
            break  # 编队格子不足
        info = slots[slot - 1]
        candidates = [str(x) for x in index.candidates(info.class_name, info.rarity)]
        sid = _identify_slot(
            info, candidates, screencap, click, library, sleep
        )
        if sid is not None:
            servants[slot] = sid

    return FormationServants(slots=slots, servants=servants)


def _identify_slot(
    info: Any,
    candidates: list[str],
    screencap: Screencap,
    click: Click,
    library: Any,
    sleep: Sleeper,
) -> str | None:
    """识别单个格子：点进详情页 → 立绘匹配 → 返回。失败返回 None。"""
    x, y, w, h = info.box
    click_point = (x + w // 2, y + h // 2 + SLOT_CLICK_DY)

    for _ in range(MAX_RETRY + 1):
        click(*click_point)
        sleep(_WAIT_ENTER_DETAIL)
        frame = screencap()
        if frame is None:
            continue
        hit = library.identify_detail_panel(frame, candidate_ids=candidates)
        if hit is not None and hit.accepted:
            click(*DETAIL_CLOSE)
            sleep(_WAIT_BACK_FORMATION)
            return hit.servant_id

    # 失败也要返回编队页（可能卡在详情页）
    click(*DETAIL_CLOSE)
    sleep(_WAIT_BACK_FORMATION)
    return None
