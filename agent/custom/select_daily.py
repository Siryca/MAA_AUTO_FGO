"""Custom Action：在每日任务列表里选一个当前可打的难度。

背景与判据见 `agent/flow/select_daily.py`。这里只负责把 MaaFW 的
Context 适配成 screencap / click / OCR / TemplateLibrary 四个句柄。

**为什么用 OCR 读行位置**：每日任务的四档 y 每天会变（完成状态、活动入口、
「上次执行」横幅都会推走列表），固定 ROI 的模板匹配会漏。OCR 读整行标题，
拿到的是**当前帧的真实 y**，再在该行下方找「-完成-」丝带。

pipeline 用法：
    "action": {
      "type": "Custom",
      "param": {"custom_action": "select_daily_quest"}
    }
"""

from __future__ import annotations

import json

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.infra.logging import get_logger

log = get_logger("select_daily")


def _preference_from(argv: CustomAction.RunArg) -> tuple[str, ...] | None:
    raw = getattr(argv, "custom_action_param", None)
    if not raw:
        return None
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        log.warning("select_daily_quest 参数不是合法 JSON，使用默认偏好：%r", raw)
        return None
    pref = data.get("preference") if isinstance(data, dict) else None
    if not pref:
        return None
    return tuple(str(item) for item in pref)


class SelectDailyQuestAction(CustomAction):
    def run(self, context_: Context, argv: CustomAction.RunArg):
        try:
            from agent.flow.refill_ap import build_refill_ap  # noqa: PLC0415
            from agent.flow.select_daily import build_select_daily  # noqa: PLC0415
            from agent.vision.ocr import MaaFWOcr  # noqa: PLC0415

            screencap, click = context.controller_adapters(context_)
            library = context.get_templates()

            def ocr(frame, roi):
                # MaaFWOcr 必须绑定当前帧；不绑帧会静默返回空串（ADR-018）。
                return MaaFWOcr(context_).with_frame(frame).items(roi)

            pref = _preference_from(argv)
            kwargs = {"preference": pref} if pref else {}
            # AP 不足且没有更低的未完成档时，允许补一次黄金果实强打首选项。
            # 只有真的走到「所有未完成档都超出当前 AP」才会消耗道具；
            # 有可打低耗档时不会碰苹果。
            refill = build_refill_ap(screencap, click, library, ocr)
            nav = build_select_daily(
                screencap,
                click,
                library,
                ocr,
                refill=refill.run,
                **kwargs,
            )
            result = nav.run()
            for line in result.trace:
                log.info("每日任务行 %s", line)
            if result.ok:
                log.info(
                    "已选难度 %s @ %s（AP=%s）",
                    result.difficulty,
                    result.point,
                    result.ap,
                )
                return True
            log.warning("每日任务选难度失败：%s", result.reason)
            return False
        except Exception:  # noqa: BLE001
            log.exception("每日任务选难度异常")
            return False
