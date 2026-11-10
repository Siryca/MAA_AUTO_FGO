"""日常任务编排：串行清单 + 失败隔离 + 停止响应。

编排规则（docs/04 §5）：
1. 每个子任务可单独勾选，也可一键全跑；
2. **失败不阻塞后续**：某任务失败记一条结果，继续下一个，最后汇总；
3. 任务之间用「回主界面」复位（由 runner 实现负责，本层只下发契约）；
4. 任意时刻 StopToken.should_stop() 为 True，必须在 1 秒内退出
   （M1-5）：本层在每个任务边界检查，任务内部由 runner 自己响应；
5. 「每日一抽」默认关闭（能力令牌 allow_consume，M1-7），
   它不在默认勾选清单里，只有显式传入才会执行。

本层只做编排，不做页面操作 —— 页面操作是 runner（pipeline 执行器）
的职责，测试里用 fake runner 替换。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol

from agent.infra.stop_token import NeverStop, StopToken


@dataclass(frozen=True)
class DailyTask:
    """一个日常子任务的声明。"""

    key: str
    label: str
    entry: str  # pipeline 入口节点名
    description: str = ""
    # 需要用户显式授权才能执行的任务（每日一抽消耗有偿圣晶石）
    requires_consent: bool = False


@dataclass(frozen=True)
class TaskResult:
    """单个子任务的执行结果。"""

    key: str
    ok: bool
    skipped: bool = False
    message: str = ""
    elapsed_s: float = 0.0


@dataclass
class DailySummary:
    """整轮日常的汇总。"""

    results: list[TaskResult] = field(default_factory=list)
    stopped: bool = False

    @property
    def ok_count(self) -> int:
        return sum(1 for r in self.results if r.ok)

    @property
    def fail_count(self) -> int:
        return sum(1 for r in self.results if not r.ok and not r.skipped)

    @property
    def skip_count(self) -> int:
        return sum(1 for r in self.results if r.skipped)

    def describe(self) -> str:
        lines = [f"完成 {self.ok_count} / 失败 {self.fail_count} / 跳过 {self.skip_count}"]
        for r in self.results:
            mark = "OK " if r.ok else ("跳过" if r.skipped else "失败")
            line = f"  [{mark}] {r.key}"
            if r.message:
                line += f"  {r.message}"
            lines.append(line)
        if self.stopped:
            lines.append("  （中途停止）")
        return "\n".join(lines)


class DailyRunner(Protocol):
    """执行一个子任务。实现方负责 pipeline 调度、回主界面、软停判别。"""

    def run(self, task: DailyTask, stop_token: StopToken) -> TaskResult: ...


# 默认日常清单（顺序即执行顺序）。
# 每日一抽 requires_consent=True：不在默认勾选集合里（M1-7）。
DAILY_TASKS: tuple[DailyTask, ...] = (
    DailyTask("login", "登录", "登录调度", "启动游戏、公告处理、登录奖励"),
    DailyTask("daily_summon", "每日一抽", "每日一抽", "有偿圣晶石 1 抽", requires_consent=True),
    DailyTask("friend_summon", "友情十连", "友情十连", "友情点 10 连召唤"),
    DailyTask("tree", "种树", "种树", "蓝苹果兑换（种树）"),
    DailyTask("gift_box", "礼物盒", "礼物盒整理", "按星级领取礼物盒"),
)


def run_daily(
    runner: DailyRunner,
    tasks: Iterable[DailyTask] = DAILY_TASKS,
    *,
    stop_token: StopToken | None = None,
    consented: Iterable[str] = (),
    on_event: Callable[[str], None] | None = None,
    stop_probe: Callable[[], Any] | None = None,
) -> DailySummary:
    """串行执行日常清单。

    consented：显式授权的 requires_consent 任务 key 集合；
    其余 requires_consent 任务记为 skipped（不是失败）。
    on_event：每个任务开始/结束时回调，GUI 用它刷新界面。
    stop_probe：测试注入点 —— 每个任务结束后调用，可模拟用户点停止。
    """
    token = stop_token or NeverStop()
    summary = DailySummary()
    consent_set = set(consented)

    for task in tasks:
        if token.should_stop():
            summary.stopped = True
            summary.results.append(TaskResult(key=task.key, ok=False, skipped=True, message="停止，未执行"))
            continue

        if task.requires_consent and task.key not in consent_set:
            summary.results.append(
                TaskResult(key=task.key, ok=False, skipped=True, message="未授权消耗，跳过")
            )
            if on_event:
                on_event(f"{task.label} 跳过（未授权）")
            continue

        if on_event:
            on_event(f"{task.label} 开始")
        result = runner.run(task, token)
        summary.results.append(result)
        if on_event:
            on_event(f"{task.label} {'完成' if result.ok else '失败'}")

        if token.should_stop():
            # 任务内部响应了停止：整体标记停止，余下任务跳过
            summary.stopped = True
            if stop_probe is not None:
                stop_probe()
            continue
        if stop_probe is not None:
            stop_probe()

    return summary
