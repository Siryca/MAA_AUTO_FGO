"""Custom Action：在每日任务列表里选**固定关卡**（量子本「打开宝物库之门 极级」）。

逻辑见 `agent/flow/select_fixed_quest.py`；这里只做 MaaFW Context → 句柄的适配，
以及把「AP 不足时补体力」接到 `RefillAp`（黄金果实）。

pipeline 用法（参数写 JSON 对象，不要写字符串——见 agent/custom/params.py）：
    "action": {
      "type": "Custom",
      "param": {
        "custom_action": "select_fixed_quest",
        "custom_action_param": {"keywords": ["宝物库", "极级"], "ap_cost": 40}
      }
    }
"""

from __future__ import annotations

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.custom.params import parse_param
from agent.infra.logging import get_logger

log = get_logger("select_fixed_quest")


def _params(argv: CustomAction.RunArg) -> tuple[tuple[str, ...] | None, int | None]:
    """读 custom_action_param 里的 keywords / ap_cost；缺省返回 None 用默认值。"""
    data = parse_param(getattr(argv, "custom_action_param", None))
    raw_keywords = data.get("keywords")
    keywords: tuple[str, ...] | None = None
    if isinstance(raw_keywords, (list, tuple)):
        cleaned = tuple(str(k).strip() for k in raw_keywords if str(k).strip())
        if cleaned:
            keywords = cleaned
    elif isinstance(raw_keywords, str) and raw_keywords.strip():
        keywords = (raw_keywords.strip(),)
    raw_cost = data.get("ap_cost")
    ap_cost: int | None = None
    try:
        if raw_cost is not None and int(raw_cost) > 0:
            ap_cost = int(raw_cost)
    except (TypeError, ValueError):
        ap_cost = None
    return keywords, ap_cost


class SelectFixedQuestAction(CustomAction):
    def run(self, context_: Context, argv: CustomAction.RunArg):
        try:
            from agent.flow.refill_ap import build_refill_ap  # noqa: PLC0415
            from agent.flow.select_fixed_quest import (  # noqa: PLC0415
                DEFAULT_AP_COST,
                DEFAULT_KEYWORDS,
                build_select_fixed_quest,
            )
            from agent.vision.ocr import MaaFWOcr  # noqa: PLC0415

            # 固定关卡流程不用每日任务的「指定助战」；清掉可能残留的提示，避免串用。
            context.clear_daily_support_candidates()

            screencap, click = context.controller_adapters(context_)
            library = context.get_templates()
            swipe = context.swipe_adapter(context_)

            def ocr(frame, roi):
                # MaaFWOcr 必须绑定当前帧；不绑帧会静默返回空串（ADR-018）。
                return MaaFWOcr(context_).with_frame(frame).items(roi)

            keywords, ap_cost = _params(argv)
            refill = build_refill_ap(screencap, click, library, ocr)
            nav = build_select_fixed_quest(
                screencap,
                click,
                library,
                ocr,
                keywords=keywords or DEFAULT_KEYWORDS,
                ap_cost=ap_cost or DEFAULT_AP_COST,
                refill=refill.run,
                swipe=swipe,
            )
            result = nav.run()
            for line in result.trace:
                log.info("固定关卡 %s", line)
            if result.ok:
                log.info("已选固定关卡 %s @ %s（AP=%s）", result.reason, result.point, result.ap)
                return True
            log.warning("固定关卡选择失败：%s", result.reason)
            return False
        except Exception:  # noqa: BLE001
            log.exception("固定关卡选择异常")
            return False