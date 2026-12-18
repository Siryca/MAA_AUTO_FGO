"""Custom Action：拉起游戏（可选先强杀）——「启动游戏」任务的第一步。

逻辑见 `agent/flow/launch_game.py`；这里只做 MaaFW Context → 句柄的适配
（`context.app_control_adapters`）和日志输出。
后续的「从者信息页 → 标题 → 公告 → 终端」由 pipeline 里下一个
`ensure_home` 节点负责。

pipeline 用法（参数写 JSON 对象，不要写字符串——见 agent/custom/params.py）：
    "action": {
      "type": "Custom",
      "param": {
        "custom_action": "launch_game",
        "custom_action_param": {"package": "com.bilibili.fatego", "restart": true}
      }
    }
"""

from __future__ import annotations

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.custom.params import parse_param
from agent.infra.logging import get_logger

log = get_logger("launch_game")


def _as_bool(value) -> bool:
    """把 param 里的布尔值归一：兼容 bool / 数字 / "true" / "1"。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False


def _as_float(value, default: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed >= 0 else default


def _params(
    argv: CustomAction.RunArg,
) -> tuple[str | None, bool, float | None, float | None]:
    """读 custom_action_param 里的 package / restart / wait_*；缺省返回 None/默认值。"""
    from agent.flow.launch_game import (  # noqa: PLC0415
        DEFAULT_WAIT_AFTER_LAUNCH_S,
        DEFAULT_WAIT_BEFORE_LAUNCH_S,
    )

    data = parse_param(getattr(argv, "custom_action_param", None))
    raw_package = data.get("package")
    package: str | None = None
    if isinstance(raw_package, str) and raw_package.strip():
        package = raw_package.strip()
    restart = _as_bool(data.get("restart", False))
    wait_before = (
        _as_float(data.get("wait_before_launch_s"), DEFAULT_WAIT_BEFORE_LAUNCH_S)
        if "wait_before_launch_s" in data
        else None
    )
    wait_after = (
        _as_float(data.get("wait_after_launch_s"), DEFAULT_WAIT_AFTER_LAUNCH_S)
        if "wait_after_launch_s" in data
        else None
    )
    return package, restart, wait_before, wait_after


class LaunchGameAction(CustomAction):
    def run(self, context_: Context, argv: CustomAction.RunArg):
        try:
            from agent.flow.launch_game import (  # noqa: PLC0415
                DEFAULT_PACKAGE,
                DEFAULT_WAIT_AFTER_LAUNCH_S,
                DEFAULT_WAIT_BEFORE_LAUNCH_S,
                build_launch_game,
            )

            start_app, stop_app = context.app_control_adapters(context_)
            package, restart, wait_before, wait_after = _params(argv)
            launcher = build_launch_game(
                start_app,
                stop_app,
                wait_before_launch_s=(
                    wait_before
                    if wait_before is not None
                    else DEFAULT_WAIT_BEFORE_LAUNCH_S
                ),
                wait_after_launch_s=(
                    wait_after if wait_after is not None else DEFAULT_WAIT_AFTER_LAUNCH_S
                ),
            )
            result = launcher.run(package=package or DEFAULT_PACKAGE, restart=restart)
            for line in result.trace:
                log.info("启动游戏 %s", line)
            if result.ok:
                log.info("已拉起游戏 %s（restarted=%s），交给归位", result.package, result.restarted)
                return True
            log.error("拉起游戏失败：%s", result.reason)
            return False
        except Exception:  # noqa: BLE001
            log.exception("拉起游戏异常")
            return False