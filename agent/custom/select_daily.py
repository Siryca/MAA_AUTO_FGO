"""Custom Action：按「每日任务」设置（副本类型 + 难度）在每日任务列表里选关。

设置来自 `agent/flow/daily_config.py`（设置页 → 每日任务，存 `config/daily.json`）：

- 副本类型：经验本（每日替换 搜集种火）/ 材料本（每日替换 修炼场）/ 量子本（打开宝物库之门）；
- 难度：初级 / 中级 / 上级 / 超级 / 极级（AP 10/20/30/40/40）；
- 指定助战（均可留空）：从者 / 礼装 / 好友——选关成功后写进进程级提示
  （`context.set_task_support_candidates`），紧随其后的 `select_support` 取走并
  插到候选链最前。

选关本身复用固定关卡选择器 `SelectFixedQuest`（`agent/flow/select_fixed_quest.py`）：
OCR 读右侧列表找同时含「副本关键字 + 难度（+ 轮换职阶）」的行，当前屏没有就
下滚、到底再回滚找；AP 不足先用黄金果实补一次（`RefillAp`），找不到/补体力
失败就失败，不在列表上乱点。

`custom_action_param`（可选，JSON 对象）可临时覆盖用户设置，便于单测/调试：
    {"category": "class", "difficulty": "极级"}
"""

from __future__ import annotations

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.custom.params import parse_param
from agent.infra.logging import get_logger

log = get_logger("select_daily")


def _today_weekday() -> int:
    """本地日期的 weekday（0=周一 … 6=周日）。测试可替换。"""
    from agent.flow.daily_config import today_weekday  # noqa: PLC0415

    return today_weekday()


def _config_from(argv: CustomAction.RunArg):
    """读取每日任务设置；custom_action_param 的 category/difficulty 优先（保留指定助战）。"""
    from dataclasses import replace  # noqa: PLC0415

    from agent.flow.daily_config import DailyQuestConfigStore  # noqa: PLC0415

    cfg = DailyQuestConfigStore().load()
    data = parse_param(getattr(argv, "custom_action_param", None))
    category = data.get("category")
    difficulty = data.get("difficulty")
    if (category is None or category == cfg.category) and (
        difficulty is None or difficulty == cfg.difficulty
    ):
        return cfg.normalized()
    return replace(
        cfg,
        category=str(category or cfg.category),
        difficulty=str(difficulty or cfg.difficulty),
    ).normalized()


class SelectDailyQuestAction(CustomAction):
    """Custom Action：读「每日任务」设置（副本类型 + 难度），在每日任务列表里 OCR 找对应关卡行并点击。"""

    def run(self, context_: Context, argv: CustomAction.RunArg):
        """入口页校验 → 读设置 → SelectFixedQuest 找关卡（AP 不足先补体力）→ 写任务级指定助战提示。"""
        import time  # noqa: PLC0415

        try:
            from agent.flow.daily_config import CATEGORY_SHORT_LABELS  # noqa: PLC0415
            from agent.flow.refill_ap import build_refill_ap  # noqa: PLC0415
            from agent.flow.select_fixed_quest import (  # noqa: PLC0415
                build_select_fixed_quest,
            )
            from agent.vision.ocr import MaaFWOcr  # noqa: PLC0415

            # 每次进选关都清掉上一次残留的「指定助战」提示（只有本次选关成功才重新写）。
            context.clear_task_support_candidates()

            # 页面校验：不在每日任务列表就不往下干（节点 on_error → 页面回退 接手）。
            from agent.custom.page_gate import enter_page  # noqa: PLC0415
            from agent.flow.page_gate import EXPECT_DAILY  # noqa: PLC0415

            gate = enter_page(context_, argv, EXPECT_DAILY, logger=log)
            if gate is not None:
                return gate

            screencap, click = context.controller_adapters(context_)
            library = context.get_templates()
            swipe = context.swipe_adapter(context_)

            def ocr(frame, roi):
                """把 MaaFW OCR 绑到指定帧上再读 ROI（每帧新建一个绑帧 OCR 实例）。"""
                # MaaFWOcr 必须绑定当前帧；不绑帧会静默返回空串（ADR-018）。
                return MaaFWOcr(context_).with_frame(frame).items(roi)

            cfg = _config_from(argv)
            weekday = _today_weekday()
            keywords = cfg.keywords(weekday)
            ap_cost = cfg.ap_cost()
            log.info("每日任务设置：%s", cfg.describe(weekday))
            log.info("每日任务%s", cfg.describe_support())

            # AP 不足时用黄金果实补一次（不碰圣晶石）；已有可打档时不会走到这里。
            refill = build_refill_ap(screencap, click, library, ocr)
            nav = build_select_fixed_quest(
                screencap,
                click,
                library,
                ocr,
                keywords=keywords,
                ap_cost=ap_cost,
                refill=refill.run,
                swipe=swipe,
                sleep=time.sleep,
            )
            result = nav.run()
            for line in result.trace:
                log.info("每日任务 %s", line)
            if result.ok:
                log.info(
                    "已选每日任务 %s · %s（%s）@ %s（AP=%s）",
                    CATEGORY_SHORT_LABELS.get(cfg.category, cfg.category),
                    cfg.difficulty,
                    "+".join(keywords),
                    result.point,
                    result.ap,
                )
                candidates = cfg.support_candidates()
                if candidates:
                    # 交给紧随其后的「助战-选择」节点（select_support 取走并插到候选链最前）
                    context.set_task_support_candidates(candidates)
                return True
            log.warning("每日任务选关失败：%s", result.reason)
            return False
        except Exception:  # noqa: BLE001
            log.exception("每日任务选关异常")
            return False