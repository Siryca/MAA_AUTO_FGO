"""任务编排测试：失败隔离、停止响应、授权门（M1-3 / M1-4 / M1-5 / M1-7）。

全部用 fake runner，不依赖设备与 cv2。
"""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.infra.stop_token import ManualStop  # noqa: E402
from agent.tasks.daily import DAILY_TASKS, DailyTask, TaskResult, run_daily  # noqa: E402


class FakeRunner:
    """按脚本返回结果的 fake。脚本缺省视为成功。"""

    def __init__(self, script: dict[str, TaskResult] | None = None, delay: float = 0.0):
        self.script = script or {}
        self.delay = delay
        self.executed: list[str] = []

    def run(self, task: DailyTask, stop_token) -> TaskResult:
        self.executed.append(task.key)
        time.sleep(self.delay)
        return self.script.get(task.key, TaskResult(key=task.key, ok=True, message="fake"))


def _task(key: str, **kw) -> DailyTask:
    return DailyTask(key=key, label=key, entry=f"{key}_entry", **kw)


class TestRunDaily(unittest.TestCase):
    def test_default_list_shape(self):
        """M1-3：五个子任务各自独立，每日一抽默认不勾选。"""
        keys = [t.key for t in DAILY_TASKS]
        self.assertEqual(keys, ["login", "daily_summon", "friend_summon", "tree", "gift_box"])
        consent = [t.key for t in DAILY_TASKS if t.requires_consent]
        self.assertEqual(consent, ["daily_summon"], "每日一抽必须挂授权门")

    def test_failure_does_not_block_following(self):
        """M1-4：第 2 个任务失败，第 3~5 个仍执行。"""
        tasks = [_task(k) for k in ["t1", "t2", "t3", "t4", "t5"]]
        runner = FakeRunner({"t2": TaskResult(key="t2", ok=False, message="注入失败")})
        summary = run_daily(runner, tasks)
        self.assertEqual(runner.executed, ["t1", "t2", "t3", "t4", "t5"], "失败不得中断后续")
        self.assertEqual(summary.fail_count, 1)
        self.assertEqual(summary.ok_count, 4)

    def test_stop_before_task_skips_rest(self):
        """M1-5：任务边界发现停止，余下任务全部跳过且不执行。"""
        tasks = [_task(k) for k in ["t1", "t2", "t3"]]
        token = ManualStop()
        runner = FakeRunner()
        summary = run_daily(runner, tasks, stop_token=token, stop_probe=token.stop)
        self.assertTrue(summary.stopped)
        self.assertEqual(runner.executed, ["t1"], "停止后不得发起新任务")
        self.assertEqual(summary.skip_count, 2)

    def test_stop_inside_runner_is_respected(self):
        """M1-5：任务内部响应停止（runner 返回失败并置位 token），编排层随即收尾。"""
        tasks = [_task(k) for k in ["t1", "t2", "t3"]]
        token = ManualStop()

        class StopInsideRunner(FakeRunner):
            def run(self, task, stop_token):
                result = super().run(task, stop_token)
                if task.key == "t2":
                    token.stop()  # 模拟任务内部发现停止
                    return TaskResult(key="t2", ok=False, message="stop_token 响应")
                return result

        runner = StopInsideRunner()
        summary = run_daily(runner, tasks, stop_token=token)
        self.assertTrue(summary.stopped)
        self.assertEqual(runner.executed, ["t1", "t2"], "t2 执行完才停，t3 不再发起")

    def test_consent_gate(self):
        """M1-7：每日一抽默认跳过；显式授权才执行。"""
        summon = next(t for t in DAILY_TASKS if t.key == "daily_summon")
        runner = FakeRunner()
        summary = run_daily(runner, [summon])
        self.assertEqual(runner.executed, [], "默认不执行")
        self.assertEqual(summary.skip_count, 1)

        summary = run_daily(runner, [summon], consented={"daily_summon"})
        self.assertEqual(runner.executed, ["daily_summon"])
        self.assertEqual(summary.ok_count, 1)

    def test_summary_describe(self):
        runner = FakeRunner({"tree": TaskResult(key="tree", ok=False, message="找不到入口")})
        summary = run_daily(runner, [_task("login"), _task("tree")])
        text = summary.describe()
        self.assertIn("完成 1", text)
        self.assertIn("失败 1", text)
        self.assertIn("找不到入口", text)


if __name__ == "__main__":
    unittest.main()
