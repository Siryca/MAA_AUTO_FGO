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
        # 识别了几格就报几格（默认 1..3；传了 6 格时全都报出来）
        for slot in sorted(self.servants) or [1, 2, 3]:
            sid = self.servants.get(slot)
            parts.append(f"slot{slot}={sid or '?'}")
        unidentified = [
            i + 1 for i, _ in enumerate(self.slots) if (i + 1) not in self.servants
        ]
        text = " ".join(parts)
        if unidentified:
            text += f"（第 {'/'.join(str(i) for i in unidentified)} 格未识别）"
        return text


def identify_formation(
    screencap: Screencap,
    click: Click,
    library: Any,
    index: Any,
    image_root: Any,
    *,
    sleep: Sleeper = _noop_sleep,
    slots_to_identify: tuple[int, ...] = (1, 2, 3),
    templates: Any = None,
) -> FormationServants:
    """识别编队页，返回出战从者映射。

    - library：ServantLibrary（详情页立绘匹配）
    - index：ServantIndex（职阶/星数候选约束）
    - image_root：图片资源根（read_slots 用）
    - slots_to_identify：要识别的出战位（默认 1..3）
    - templates：**TemplateLibrary**，用来判「现在还在不在编队页」。
      不传就从 image_root 推一个（`<resource>/base/templates.json`）。
      这个判据是安全属性：详情页没打开时绝不能点左上角（会退回或弹取消编队框）。
    """
    from agent.vision.formation import read_slots  # noqa: PLC0415

    if templates is None:
        from pathlib import Path as _Path  # noqa: PLC0415

        resource = _Path(image_root).parent.parent
        from agent.vision.matcher import TemplateLibrary  # noqa: PLC0415

        templates = TemplateLibrary(resource / "base" / "templates.json", resource)

    frame = screencap()
    slots = read_slots(frame, image_root)
    servants: dict[int, str] = {}

    for slot in slots_to_identify:
        if slot - 1 >= len(slots):
            break  # 编队格子不足
        info = slots[slot - 1]
        candidates = [str(x) for x in index.candidates(info.class_name, info.rarity)]
        sid = _identify_slot(
            info, candidates, screencap, click, library, sleep, templates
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
    templates: Any,
) -> str | None:
    """识别单个格子：点进详情页 → 立绘匹配 → 返回。失败返回 None。

    ⚠ **必须校验「详情页到底打开了没有」**（2026-11-10 实机踩到，很危险）：

    编队页左上角 (15,36) 是「◀ 返回/关闭」——
    - 在**队伍确认页**点它 = 退回助战选择页（页面点飞）；
    - 在**队伍编制页**点它 = 弹「取消队伍编制，恢复成变更前的状态？」（再点决定就废队伍）。

    原来这里是盲点的：点格子 → 假设进了详情页 → 点 (15,36) 返回。
    一旦详情页没打开，那一击就把页面点飞或弹出危险确认框。

    现在：点格子后先判**是否还在编队页**（右下角「开始任务」还在 = 没进详情页）。
    还在 → **不点任何东西**，该格记 None，直接跳过。
    """
    from agent.vision.support_slot import is_formation_page  # noqa: PLC0415

    x, y, w, h = info.box
    click_point = (x + w // 2, y + h // 2 + SLOT_CLICK_DY)

    for _ in range(MAX_RETRY + 1):
        click(*click_point)
        sleep(_WAIT_ENTER_DETAIL)
        frame = screencap()
        if frame is None:
            continue

        if is_formation_page(frame, templates):
            # 还在编队页 → 详情页没打开。**绝不能点左上角**，那会退回/弹确认框。
            click(*click_point)  # 再试一次同一个格子
            sleep(_WAIT_ENTER_DETAIL)
            frame = screencap()
            if frame is None or is_formation_page(frame, templates):
                return None

        hit = library.identify_detail_panel(frame, candidate_ids=candidates)
        if hit is not None and hit.accepted:
            click(*DETAIL_CLOSE)
            sleep(_WAIT_BACK_FORMATION)
            return hit.servant_id

    # 识别失败：只在**确实不在编队页**时才点关闭返回（否则会把页面点飞）
    frame = screencap()
    if frame is not None and not is_formation_page(frame, templates):
        click(*DETAIL_CLOSE)
        sleep(_WAIT_BACK_FORMATION)
    return None
