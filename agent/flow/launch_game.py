"""启动游戏：把游戏从关闭/后台状态拉起到「可从标题页走到终端」的那一步。

**为什么要单独做成一个任务**

冷启动（或从后台唤起）FGO 之后，画面还会依次经过
「白加载页 → 从者信息页（请点击游戏界面）→ FGO 标题页（点击屏幕）
→ 公告/推荐弹窗 → 终端主界面」。这段路以前只存在于临时实机脚本里
（2026-12-17 冷启动验证：26 步 / 44.4s 到主界面），没有进 pipeline，
也不能在 GUI 队列里排在刷本任务前面。

所以这里把「拉起游戏」这一步拆成纯逻辑状态机（本模块），
后面的「踩过登录页/公告弹窗走到终端」复用 `EnsureHome`
（见 `agent/flow/ensure_home.py`），最后用 `main_ui.png` 模板确认。

**两种拉起方式**

- `restart=False`（默认）：直接 `start_app(package)`。游戏已在后台/前台时
  是唤回前台，不丢进度；新开游戏时效果与冷启动一致。
- `restart=True`：先 `stop_app(package)`（force-stop）再 `start_app`，
  保证从关闭状态冷启动，走完整的「从者信息页 → 标题 → 公告 → 终端」。
  stop 失败（比如本来就没运行）只记 trace，不阻断后续启动。

**fail-closed**

- 包名为空 → 失败；
- `start_app` 返回 False 或抛异常 → 失败，不继续往下踩界面；
- 等待回调只用注入的 `sleep`（测试可替换成记录器）。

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

import time
from dataclasses import dataclass, field
from typing import Any, Callable

#: 国服（B 站渠道）FGO 包名。日服/台服等可经 custom_action_param.package 覆盖。
DEFAULT_PACKAGE = "com.bilibili.fatego"

#: force-stop 之后等系统把进程收干净再 start（秒）。
DEFAULT_WAIT_BEFORE_LAUNCH_S = 2.0
#: start_app 之后留一点时间让系统起 Activity，再交给 EnsureHome 截图（秒）。
DEFAULT_WAIT_AFTER_LAUNCH_S = 2.0


@dataclass(frozen=True)
class LaunchGameResult:
    """一次「拉起游戏」的结果。"""

    ok: bool
    reason: str = ""
    package: str = ""
    restarted: bool = False
    trace: list[str] = field(default_factory=list)


class LaunchGame:
    """冷启动/唤起游戏的状态机。只做「stop + start + 等待」，不碰画面。"""

    def __init__(
        self,
        start_app: Callable[[str], bool],
        stop_app: Callable[[str], bool] | None = None,
        *,
        sleep: Callable[[float], Any] = time.sleep,
        wait_before_launch_s: float = DEFAULT_WAIT_BEFORE_LAUNCH_S,
        wait_after_launch_s: float = DEFAULT_WAIT_AFTER_LAUNCH_S,
    ) -> None:
        """注入 start_app / stop_app 回调与启动前后等待秒数（等待用 sleep，单测可替换）。"""
        self._start_app = start_app
        self._stop_app = stop_app
        self._sleep = sleep
        self._wait_before = max(0.0, float(wait_before_launch_s))
        self._wait_after = max(0.0, float(wait_after_launch_s))

    def run(
        self,
        package: str = DEFAULT_PACKAGE,
        restart: bool = False,
    ) -> LaunchGameResult:
        """拉起 ``package``；``restart=True`` 时先 force-stop 再启动（保证冷启动）。

        只做「（可选）强杀 → 等待 → 启动 → 等待」，不判断画面；登录流程交给下一个
        ensure_home 节点。stop_app 未注入时跳过强杀并在 trace 里注明。
        """
        trace: list[str] = []
        pkg = (package or "").strip()
        if not pkg:
            return LaunchGameResult(ok=False, reason="未指定游戏包名", trace=trace)

        restarted = False
        if restart:
            if self._stop_app is None:
                trace.append("未注入 stop_app，跳过强杀")
            else:
                try:
                    stopped = bool(self._stop_app(pkg))
                except Exception as exc:  # noqa: BLE001
                    stopped = False
                    trace.append(f"强杀 {pkg} 异常：{exc}")
                else:
                    trace.append(f"强杀 {pkg}：{'成功' if stopped else '失败'}")
                restarted = stopped
                if self._wait_before > 0:
                    self._sleep(self._wait_before)

        try:
            started = bool(self._start_app(pkg))
        except Exception as exc:  # noqa: BLE001
            trace.append(f"启动 {pkg} 异常：{exc}")
            return LaunchGameResult(
                ok=False,
                reason=f"启动游戏异常：{exc}",
                package=pkg,
                restarted=restarted,
                trace=trace,
            )
        if not started:
            trace.append(f"启动 {pkg}：失败")
            return LaunchGameResult(
                ok=False,
                reason=f"启动游戏失败：{pkg}",
                package=pkg,
                restarted=restarted,
                trace=trace,
            )

        trace.append(f"已发送启动：{pkg}")
        if self._wait_after > 0:
            self._sleep(self._wait_after)
        return LaunchGameResult(
            ok=True,
            reason=f"已启动 {pkg}",
            package=pkg,
            restarted=restarted,
            trace=trace,
        )


def build_launch_game(
    start_app: Callable[[str], bool],
    stop_app: Callable[[str], bool] | None = None,
    *,
    sleep: Callable[[float], Any] = time.sleep,
    wait_before_launch_s: float = DEFAULT_WAIT_BEFORE_LAUNCH_S,
    wait_after_launch_s: float = DEFAULT_WAIT_AFTER_LAUNCH_S,
) -> LaunchGame:
    """构造 LaunchGame（与 build_ensure_home 同风格，pipeline/测试共用）。"""
    return LaunchGame(
        start_app,
        stop_app,
        sleep=sleep,
        wait_before_launch_s=wait_before_launch_s,
        wait_after_launch_s=wait_after_launch_s,
    )