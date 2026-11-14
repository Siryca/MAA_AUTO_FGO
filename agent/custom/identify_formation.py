"""Custom Action：识别出战从者（编队确认页触发）。

在编队确认页识别出战位从者，把 slot→servant_id 写入进程级单例，
供后续 auto_battle 读取。识别不到的格子记 None（fail-closed），不影响战斗，
只是该位回退默认技能顺序。

**识别几格由参数决定**：

- 战斗引擎只关心**前 3 位**（在场从者），默认 `[1,2,3]`；
- 但「确认编队里到底是谁」需要**全部 6 格**（前排 3 + 后排 3），
  用 `{"slots": [1,2,3,4,5,6]}` 要求全识。

⚠ 识别一格 = 点进详情页 + 立绘匹配 + 返回，单格约 1.3~2s。全识 6 格要 10s 左右，
所以只在需要「看到全队」时才传 6 格。

pipeline 用法（节点 recognition 识别编队确认页，action 触发本动作）：
    "action": {
      "type": "Custom",
      "param": {
        "custom_action": "identify_formation",
        "custom_action_param": "{\\"slots\\": [1,2,3,4,5,6]}"
      }
    }
"""

from __future__ import annotations

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.infra.logging import get_logger

log = get_logger("identify_formation")

#: 默认识别前 3 位（战斗引擎的在场从者）
_DEFAULT_SLOTS = (1, 2, 3)


def _parse_slots(param) -> tuple[int, ...]:
    """从 custom_action_param 解析要识别的槽位，缺省/非法时退回 1..3。"""
    from agent.custom.params import parse_param  # noqa: PLC0415

    raw = parse_param(param).get("slots")
    if not isinstance(raw, list) or not raw:
        return _DEFAULT_SLOTS
    slots: list[int] = []
    for item in raw:
        try:
            slot = int(item)
        except (TypeError, ValueError):
            continue
        # 编队页只有 6 格，越界的一律忽略（不猜）
        if 1 <= slot <= 6:
            slots.append(slot)
    return tuple(sorted(set(slots))) or _DEFAULT_SLOTS


def _report_3t_team(servants: dict) -> None:
    """按宝具范围给出「这队能不能打 3T」的提示。

    用户 2026-11-14 明确：3T 速刷要求**三人都是群体（全体）伤害宝具**。
    这里**只告警不阻塞**——同一条流水线也可能在打主线/高难，
    那种场合单体与辅助宝具是正常的。真正确认要不要 3T 由方案决定。
    """
    from agent.battle.np_types import check_3t_team  # noqa: PLC0415

    front = [servants.get(slot) for slot in (1, 2, 3)]
    if any(not sid for sid in front):
        log.info("前 3 位没识别全，跳过 3T 编队检查")
        return
    ok, problems = check_3t_team([sid for sid in front if sid])
    if ok:
        log.info("3T 编队检查通过：前 3 位都是全体伤害宝具")
    else:
        log.warning("这队打不了 3T：%s", "；".join(problems))


class IdentifyFormationAction(CustomAction):
    def run(self, context_: Context, argv: CustomAction.RunArg):
        import time  # noqa: PLC0415

        try:
            screencap, click = context.controller_adapters(context_)
            library = context.get_library()
            index = context.get_index()
            image_root = context._get_paths().resource / "base" / "image"

            from agent.battle.formation_identify import identify_formation  # noqa: PLC0415

            slots = _parse_slots(argv.custom_action_param)
            result = identify_formation(
                screencap, click, library, index, image_root,
                sleep=time.sleep,
                slots_to_identify=slots,
                # 落点守卫用的模板库（判「还在不在编队页」）
                templates=context.get_templates(),
            )
            context.set_servant_map(result.servants)
            log.info(
                "出战从者识别完成（识别 %s）: %s",
                list(slots), result.describe(),
            )
            _report_3t_team(result.servants)
            return True
        except Exception:  # noqa: BLE001
            log.exception("出战从者识别失败")
            return False
