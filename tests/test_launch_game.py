"""「启动游戏」任务：launch_game 状态机 + Custom Action 参数 + pipeline 接线。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestLaunchGame(unittest.TestCase):
    def test_start_success_without_restart(self):
        from agent.flow.launch_game import LaunchGame

        calls = []
        sleeps = []
        launcher = LaunchGame(
            lambda pkg: calls.append(("start", pkg)) or True,
            lambda pkg: calls.append(("stop", pkg)) or True,
            sleep=sleeps.append,
            wait_before_launch_s=2.0,
            wait_after_launch_s=3.0,
        )
        result = launcher.run()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.package, "com.bilibili.fatego")
        self.assertFalse(result.restarted)
        self.assertEqual(calls, [("start", "com.bilibili.fatego")])
        self.assertEqual(sleeps, [3.0])
        self.assertIn("已发送启动：com.bilibili.fatego", result.trace)

    def test_start_failure(self):
        from agent.flow.launch_game import LaunchGame

        launcher = LaunchGame(lambda pkg: False, sleep=lambda _s: None)
        result = launcher.run()
        self.assertFalse(result.ok)
        self.assertIn("启动游戏失败", result.reason)

    def test_start_exception(self):
        from agent.flow.launch_game import LaunchGame

        def boom(pkg):
            raise RuntimeError("adb gone")

        launcher = LaunchGame(boom, sleep=lambda _s: None)
        result = launcher.run()
        self.assertFalse(result.ok)
        self.assertIn("adb gone", result.reason)

    def test_restart_stops_then_starts(self):
        from agent.flow.launch_game import LaunchGame

        calls = []
        sleeps = []
        launcher = LaunchGame(
            lambda pkg: calls.append(("start", pkg)) or True,
            lambda pkg: calls.append(("stop", pkg)) or True,
            sleep=sleeps.append,
            wait_before_launch_s=1.5,
            wait_after_launch_s=0.5,
        )
        result = launcher.run("com.bilibili.fatego", restart=True)
        self.assertTrue(result.ok, result.reason)
        self.assertTrue(result.restarted)
        self.assertEqual(
            calls,
            [("stop", "com.bilibili.fatego"), ("start", "com.bilibili.fatego")],
        )
        self.assertEqual(sleeps, [1.5, 0.5])
        self.assertIn("强杀 com.bilibili.fatego：成功", result.trace)

    def test_restart_stop_failure_still_starts(self):
        from agent.flow.launch_game import LaunchGame

        calls = []
        launcher = LaunchGame(
            lambda pkg: calls.append(("start", pkg)) or True,
            lambda pkg: calls.append(("stop", pkg)) or False,
            sleep=lambda _s: None,
        )
        result = launcher.run(restart=True)
        self.assertTrue(result.ok, result.reason)
        self.assertFalse(result.restarted)
        self.assertEqual(calls, [("stop", "com.bilibili.fatego"), ("start", "com.bilibili.fatego")])

    def test_restart_stop_exception_still_starts(self):
        from agent.flow.launch_game import LaunchGame

        def boom(pkg):
            raise RuntimeError("stop boom")

        calls = []
        launcher = LaunchGame(
            lambda pkg: calls.append("start") or True, boom, sleep=lambda _s: None
        )
        result = launcher.run(restart=True)
        self.assertTrue(result.ok, result.reason)
        self.assertFalse(result.restarted)
        self.assertEqual(calls, ["start"])

    def test_restart_without_stop_app_skips_stop(self):
        from agent.flow.launch_game import LaunchGame

        calls = []
        launcher = LaunchGame(lambda pkg: calls.append(pkg) or True, None, sleep=lambda _s: None)
        result = launcher.run(restart=True)
        self.assertTrue(result.ok, result.reason)
        self.assertFalse(result.restarted)
        self.assertEqual(calls, ["com.bilibili.fatego"])
        self.assertTrue(any("跳过强杀" in line for line in result.trace))

    def test_empty_package_fails_without_calls(self):
        from agent.flow.launch_game import LaunchGame

        calls = []
        launcher = LaunchGame(lambda pkg: calls.append(pkg) or True, sleep=lambda _s: None)
        for package in ("", "   ", None):
            result = launcher.run(package=package, restart=True)  # type: ignore[arg-type]
            self.assertFalse(result.ok)
            self.assertIn("未指定游戏包名", result.reason)
        self.assertEqual(calls, [])

    def test_zero_wait_does_not_sleep(self):
        from agent.flow.launch_game import LaunchGame

        sleeps = []
        launcher = LaunchGame(
            lambda pkg: True,
            lambda pkg: True,
            sleep=sleeps.append,
            wait_before_launch_s=0,
            wait_after_launch_s=0,
        )
        result = launcher.run(restart=True)
        self.assertTrue(result.ok)
        self.assertEqual(sleeps, [])

    def test_build_launch_game_returns_state_machine(self):
        from agent.flow.launch_game import LaunchGame, build_launch_game

        launcher = build_launch_game(lambda pkg: True, lambda pkg: True, sleep=lambda _s: None)
        self.assertIsInstance(launcher, LaunchGame)
        self.assertTrue(launcher.run().ok)


class TestCustomActionParams(unittest.TestCase):
    def test_params_default(self):
        from agent.custom.launch_game import _params

        class _Arg:
            custom_action_param = None

        self.assertEqual(_params(_Arg()), (None, False, None, None))

    def test_params_override(self):
        from agent.custom.launch_game import _params

        arg = SimpleNamespace(
            custom_action_param={
                "package": "  com.bilibili.fatego ",
                "restart": True,
                "wait_before_launch_s": 0.5,
                "wait_after_launch_s": 3,
            }
        )
        self.assertEqual(_params(arg), ("com.bilibili.fatego", True, 0.5, 3.0))

    def test_params_tolerates_string_bool_and_bad_values(self):
        from agent.custom.launch_game import _params

        arg = SimpleNamespace(
            custom_action_param={"package": "   ", "restart": "true", "wait_before_launch_s": "bad"}
        )
        self.assertEqual(_params(arg), (None, True, 2.0, None))
        arg = SimpleNamespace(custom_action_param={"restart": "0"})
        self.assertEqual(_params(arg), (None, False, None, None))

    def test_params_accepts_json_string(self):
        from agent.custom.launch_game import _params

        arg = SimpleNamespace(custom_action_param='{"package": "com.aniplex.fategrandorder", "restart": 1}')
        self.assertEqual(_params(arg), ("com.aniplex.fategrandorder", True, None, None))


class _FakeJob:
    def __init__(self, ok: bool):
        self.status = SimpleNamespace(succeeded=ok)

    def wait(self):
        return self


class _FakeController:
    def __init__(self, start_ok=True, stop_ok=True):
        self.start_ok = start_ok
        self.stop_ok = stop_ok
        self.started: list[str] = []
        self.stopped: list[str] = []

    def post_start_app(self, intent: str):
        self.started.append(intent)
        return _FakeJob(self.start_ok)

    def post_stop_app(self, intent: str):
        self.stopped.append(intent)
        return _FakeJob(self.stop_ok)


class TestAppControlAdapters(unittest.TestCase):
    def test_adapters_call_maafw_controller(self):
        from agent.custom import context

        controller = _FakeController()
        fake = SimpleNamespace(tasker=SimpleNamespace(controller=controller))
        start_app, stop_app = context.app_control_adapters(fake)
        self.assertTrue(start_app("com.bilibili.fatego"))
        self.assertTrue(stop_app("com.bilibili.fatego"))
        self.assertEqual(controller.started, ["com.bilibili.fatego"])
        self.assertEqual(controller.stopped, ["com.bilibili.fatego"])

    def test_adapters_report_failure(self):
        from agent.custom import context

        controller = _FakeController(start_ok=False, stop_ok=False)
        fake = SimpleNamespace(tasker=SimpleNamespace(controller=controller))
        start_app, stop_app = context.app_control_adapters(fake)
        self.assertFalse(start_app("com.bilibili.fatego"))
        self.assertFalse(stop_app("com.bilibili.fatego"))


class TestLaunchGameAction(unittest.TestCase):
    def test_action_runs_launcher(self):
        from agent.custom import context
        from agent.custom.launch_game import LaunchGameAction

        controller = _FakeController()
        fake = SimpleNamespace(tasker=SimpleNamespace(controller=controller))
        argv = SimpleNamespace(
            custom_action_param={
                "package": "com.bilibili.fatego",
                "restart": True,
                "wait_before_launch_s": 0,
                "wait_after_launch_s": 0,
            }
        )
        with mock.patch.object(context, "app_control_adapters", return_value=context.app_control_adapters(fake)):
            self.assertTrue(LaunchGameAction().run(SimpleNamespace(), argv))
        self.assertEqual(controller.stopped, ["com.bilibili.fatego"])
        self.assertEqual(controller.started, ["com.bilibili.fatego"])

    def test_action_returns_false_when_start_fails(self):
        from agent.custom import context
        from agent.custom.launch_game import LaunchGameAction

        fake = SimpleNamespace(tasker=SimpleNamespace(controller=_FakeController(start_ok=False)))
        argv = SimpleNamespace(
            custom_action_param={"wait_before_launch_s": 0, "wait_after_launch_s": 0}
        )
        with mock.patch.object(context, "app_control_adapters", return_value=context.app_control_adapters(fake)):
            self.assertFalse(LaunchGameAction().run(SimpleNamespace(), argv))


class TestPipelineWiring(unittest.TestCase):
    def _nodes(self):
        nodes = {}
        for path in (ROOT / "assets/resource/base/pipeline").glob("*.json"):
            nodes.update(json.loads(path.read_text(encoding="utf-8")))
        return nodes

    def test_launch_entry_chain(self):
        nodes = self._nodes()
        self.assertIn("启动游戏", nodes)
        entry = nodes["启动游戏"]
        self.assertEqual(entry["next"], ["启动游戏-拉起"])
        self.assertEqual(entry["max_hit"], 1)

        launch = nodes["启动游戏-拉起"]
        param = launch["action"]["param"]
        self.assertEqual(launch["action"]["type"], "Custom")
        self.assertEqual(param["custom_action"], "launch_game")
        self.assertEqual(param["custom_action_param"]["package"], "com.bilibili.fatego")
        self.assertTrue(param["custom_action_param"]["restart"])
        self.assertEqual(launch["next"], ["启动游戏-归位"])

        home = nodes["启动游戏-归位"]
        self.assertEqual(home["action"]["param"]["custom_action"], "ensure_home")
        self.assertEqual(home["next"], ["启动游戏-确认主界面"])

        confirm = nodes["启动游戏-确认主界面"]
        rec = confirm["recognition"]["param"]
        self.assertEqual(confirm["recognition"]["type"], "TemplateMatch")
        self.assertEqual(rec["template"], "main_ui.png")
        self.assertEqual(rec["roi"], [40, 0, 140, 90])
        self.assertEqual(rec["threshold"], 0.95)
        self.assertEqual(confirm["next"], [])

    def test_interface_declares_launch_task(self):
        nodes = self._nodes()
        data = json.loads((ROOT / "interface.json").read_text(encoding="utf-8"))
        tasks = {t["entry"]: t for t in data["task"]}
        self.assertIn("启动游戏", tasks)
        task = tasks["启动游戏"]
        self.assertEqual(task["name"], "启动游戏")
        self.assertEqual(task["group"], ["基础"])
        self.assertEqual(task["controller"], ["安卓设备"])
        self.assertIn(task["entry"], nodes)

    def test_launch_game_action_registered(self):
        from agent.custom import register_all

        registered = []
        fake_resource = SimpleNamespace(
            register_custom_action=lambda name, action: registered.append(name)
        )
        register_all(fake_resource)
        self.assertIn("launch_game", registered)

    def test_versions_in_sync(self):
        from agent.version import APP_VERSION

        data = json.loads((ROOT / "interface.json").read_text(encoding="utf-8"))
        self.assertEqual(data["version"], APP_VERSION)


if __name__ == "__main__":
    unittest.main()