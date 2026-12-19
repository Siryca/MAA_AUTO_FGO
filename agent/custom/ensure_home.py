"""Custom Action：把界面归位到主界面（主线闭环的第一步）。

**为什么要它**

主线闭环要求「从哪里开始就回到哪里」。但实机起点不可控——冷启动是
「从者信息页 → 标题页 → 若干公告弹窗」，跑崩了可能停在结算页或子页面。

以前这件事散在 pipeline 的两段里（`登录调度` 只管冷启动、`回主界面` 只管点返回），
而且**两段都是终点**——点完就没了，后面接不上。
所以这里做成一个 Custom Action：一条状态机走到主界面为止，返回后 pipeline 接着往下走。

**fail-closed**：认不出的画面不点，只等下一帧（理由见 ADR-011）。

pipeline 用法：
    "action": {
      "type": "Custom",
      "param": {"custom_action": "ensure_home"}
    }
"""

from __future__ import annotations

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.infra.logging import get_logger

log = get_logger("ensure_home")


def run_ensure_home(context_, *, label: str = "ensure_home", sleep=None):
    """构建并运行 EnsureHome（含安全守卫），返回 EnsureHomeResult。

    失败且属于安全停止时把停止信息写进进程级 context（供 Runner → GUI 决定
    「继续」还是「请手动处理后重新开始」）。`agent/custom/goto_daily.py` 的
    进本导航遇到「不是导航页」时也调这里回主界面。
    """
    import time  # noqa: PLC0415

    from agent.flow.ensure_home import build_ensure_home  # noqa: PLC0415
    from agent.safety.guard import (  # noqa: PLC0415
        ENSURE_HOME_UNKNOWN_TIMEOUT_S,
        build_guard,
    )

    screencap, click = context.controller_adapters(context_)
    library = context.get_templates()
    # 归位的软停阈值单独放宽：冷启动的白加载页实测 20~25s 都落在
    # 「未识别」里，用默认 25s 会在冷启动中途误停。
    guard = build_guard(
        library,
        unknown_timeout_s=ENSURE_HOME_UNKNOWN_TIMEOUT_S,
        label=label,
    )
    nav = build_ensure_home(
        screencap, click, library, sleep=sleep or time.sleep, guard=guard
    )
    result = nav.run()
    if not result.ok and result.stop_kind:
        # 把「哪一档停、截图在哪」交给 Runner → GUI，让界面能给出
        # 「继续」（软停）或「请手动处理后重新开始」（硬停）。
        context.set_stop_info(
            result.stop_kind, result.reason, result.screenshot or None
        )
    return result


class EnsureHomeAction(CustomAction):
    """Custom Action 入口：跑归位状态机（含安全守卫），成功/失败各记一条日志。"""

    def run(self, context_: Context, argv: CustomAction.RunArg):
        """执行归位；返回 True=已确认在主界面，False=失败（安全停止信息已写入进程级 context）。"""
        try:
            result = run_ensure_home(context_)
            for line in result.trace:
                log.info("归位 %s", line)
            if result.ok:
                log.info("已在主界面，可以进副本")
                return True
            log.error("归位失败：%s", result.reason)
            return False
        except Exception:  # noqa: BLE001
            log.exception("归位异常")
            return False