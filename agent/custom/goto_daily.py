"""Custom Action：按页面识别结果路由的进本导航（goto_daily，Phase 2）。

从主界面走到「每日任务」列表：每轮先看统一页面识别库说当前是哪一页（home →
点迦勒底之门页签；quest_gate → 找/点每日任务入口；弹窗/其它已知页 → 调
`ensure_home` 回主界面；战斗页或认不出 → fail-closed 失败）。逻辑在
`agent/flow/goto_daily.py`，这里只做 MaaFW Context → 句柄的适配。

pipeline 用法：
    "action": {
      "type": "Custom",
      "param": {"custom_action": "goto_daily"}
    }
"""

from __future__ import annotations

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.custom.ensure_home import run_ensure_home
from agent.infra.logging import get_logger

log = get_logger("goto_daily")


class GotoDailyAction(CustomAction):
    """MaaFW 胶水：把 Context 适配成 GotoDaily 需要的 screencap / click / library / recognizer / swipe。

    返回 True = 已到每日任务列表（pipeline 继续下一个节点）；返回 False 由节点的
    ``on_error``（页面回退）接手；异常一律吞掉记日志后返回 False——MaaFW Custom
    Action 只认 True/False，异常穿透会把整条任务栈打崩。
    """

    def run(self, context_: Context, argv: CustomAction.RunArg):
        """执行一次「任意画面 → 每日任务列表」的路由导航；返回是否到达。"""
        import time  # noqa: PLC0415

        try:
            from agent.flow.goto_daily import build_goto_daily  # noqa: PLC0415

            screencap, click = context.controller_adapters(context_)
            library = context.get_templates()
            pages = context.get_pages()
            swipe = context.swipe_adapter(context_)

            def ensure_home() -> bool:
                """遇到非导航页（弹窗/登录页/编队…）时复用归位状态机回主界面，并转记归位 trace。"""
                res = run_ensure_home(context_, label="goto_daily")
                for line in res.trace:
                    log.info("归位 %s", line)
                return res.ok

            nav = build_goto_daily(
                screencap,
                click,
                library,
                pages,
                sleep=time.sleep,
                swipe=swipe,
                ensure_home=ensure_home,
            )
            result = nav.run()
            for line in result.trace:
                log.info("进本导航 %s", line)
            if result.ok:
                log.info("已到每日任务列表")
                return True
            log.warning("进本导航失败：%s", result.reason)
            return False
        except Exception:  # noqa: BLE001
            log.exception("进本导航异常")
            return False