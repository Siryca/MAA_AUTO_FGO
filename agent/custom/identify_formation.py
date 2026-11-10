"""Custom Action：识别出战从者（编队确认页触发）。

在编队确认页识别前 3 个出战位，把 slot→servant_id 写入进程级单例，
供后续 auto_battle 读取。识别不到的格子记 None（fail-closed），不影响战斗，
只是该位回退默认技能顺序。

pipeline 用法（节点 recognition 识别编队确认页，action 触发本动作）：
    "action": {
      "type": "Custom",
      "param": { "custom_action": "identify_formation" }
    }
"""

from __future__ import annotations

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.infra.logging import get_logger

log = get_logger("identify_formation")


class IdentifyFormationAction(CustomAction):
    def run(self, context_: Context, argv: CustomAction.RunArg):
        import time  # noqa: PLC0415

        try:
            screencap, click = context.controller_adapters(context_)
            library = context.get_library()
            index = context.get_index()
            image_root = context._get_paths().resource / "base" / "image"

            from agent.battle.formation_identify import identify_formation  # noqa: PLC0415

            result = identify_formation(
                screencap, click, library, index, image_root,
                sleep=time.sleep, slots_to_identify=(1, 2, 3),
            )
            context.set_servant_map(result.servants)
            log.info("出战从者识别完成: %s", result.describe())
            return True
        except Exception:  # noqa: BLE001
            log.exception("出战从者识别失败")
            return False
