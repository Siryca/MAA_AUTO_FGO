"""桌面客户端后端测试：不依赖 PySide6，也不连设备。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.device.probe import DeviceInfo
from app.client import (
    DeviceSession,
    TaskSpec,
    format_node_event,
    load_tasks,
    ordered_resource_packs,
    task_feature_points,
)


class TestLoadTasks(unittest.TestCase):
    def test_reads_entry_and_label(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "interface.json"
            path.write_text(
                json.dumps(
                    {
                        "task": [
                            {
                                "name": "回主界面",
                                "label": "回主界面（连通性自检）",
                                "entry": "回主界面",
                                "description": "从任意页面退回主界面",
                                "group": ["基础"],
                            },
                            {"name": "没有入口"},
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            tasks = load_tasks(path)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].label, "回主界面（连通性自检）")
        self.assertEqual(tasks[0].entry, "回主界面")
        self.assertEqual(tasks[0].group, "基础")
        self.assertEqual(tasks[0].features, ())

    def test_features_loaded_and_fallback_split(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "interface.json"
            path.write_text(
                json.dumps(
                    {
                        "task": [
                            {
                                "name": "A",
                                "label": "任务 A",
                                "entry": "A",
                                "description": "整段描述",
                                "features": ["要点一", "  ", "要点二"],
                            },
                            {
                                "name": "B",
                                "label": "任务 B",
                                "entry": "B",
                                "description": "第一句。第二句；第三句",
                            },
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            tasks = load_tasks(path)
        self.assertEqual(tasks[0].features, ("要点一", "要点二"))
        self.assertEqual(task_feature_points(tasks[0]), ["要点一", "要点二"])
        # 没写 features → description 按句拆成要点兜底
        self.assertEqual(tasks[1].features, ())
        self.assertEqual(task_feature_points(tasks[1]), ["第一句", "第二句", "第三句"])
        self.assertEqual(task_feature_points(TaskSpec(name="C", label="C", entry="C")), [])

    def test_shipped_interface_has_features_for_every_task(self) -> None:
        root = Path(__file__).resolve().parents[1]
        tasks = load_tasks(root / "interface.json")
        self.assertGreaterEqual(len(tasks), 5)
        for task in tasks:
            self.assertTrue(task.features, f"{task.name} 缺 features")
            self.assertGreaterEqual(len(task_feature_points(task)), 2, task.name)

    def test_missing_file_returns_empty(self) -> None:
        self.assertEqual(load_tasks(Path("Z:/no/such/interface.json")), [])

    def test_task_without_entry_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "interface.json"
            path.write_text(
                json.dumps({"task": [{"name": "任务A"}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            tasks = load_tasks(path)
        self.assertEqual(tasks, [])


class TestResourcePacks(unittest.TestCase):
    def test_base_then_region(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "base").mkdir()
            (root / "cn").mkdir()
            packs = ordered_resource_packs(root, "cn")
        self.assertEqual([p.name for p in packs], ["base", "cn"])

    def test_base_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "base").mkdir()
            packs = ordered_resource_packs(root, "base")
        self.assertEqual([p.name for p in packs], ["base"])

    def test_hot_overlay_loads_last(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hot = root / "hot"
            (root / "base").mkdir()
            (root / "cn").mkdir()
            (hot / "base").mkdir(parents=True)
            (hot / "cn").mkdir(parents=True)
            packs = ordered_resource_packs(root, "cn", overlay_root=hot)
        self.assertEqual([p.name for p in packs], ["base", "cn", "base", "cn"])
        self.assertEqual(packs[-1], hot / "cn")


class TestDeviceSession(unittest.TestCase):
    @staticmethod
    def _info(instance: int, ready: bool = True) -> DeviceInfo:
        return DeviceInfo(
            emulator="mumu",
            adb_path=Path("adb.exe"),
            address=f"127.0.0.1:{16384 + 32 * instance}",
            instance=instance,
            adb_ready=ready,
        )

    def test_probe_all_preserves_manual_selection(self) -> None:
        selected = self._info(0, ready=False)
        other = self._info(2)
        session = DeviceSession()
        session.info = selected
        with patch("app.client.list_devices", return_value=[selected, other]), patch(
            "app.client.pick_default_device", return_value=other
        ):
            devices = session.probe_all()
        self.assertEqual(devices, [selected, other])
        self.assertIs(session.info, selected)

    def test_probe_all_selects_default_when_nothing_selected(self) -> None:
        other = self._info(2)
        session = DeviceSession()
        with patch("app.client.list_devices", return_value=[other]), patch(
            "app.client.pick_default_device", return_value=other
        ):
            session.probe_all()
        self.assertIs(session.info, other)


class TestFormatNodeEvent(unittest.TestCase):
    def test_pipeline_start(self) -> None:
        self.assertEqual(
            format_node_event("Node.PipelineNode.Starting", {"name": "回主界面"}),
            "▶ 回主界面",
        )

    def test_pipeline_succeeded_prefers_node_details(self) -> None:
        self.assertEqual(
            format_node_event(
                "Node.PipelineNode.Succeeded",
                {"name": "回主界面", "node_details": {"name": "回主界面-已到达"}},
            ),
            "✓ 回主界面-已到达",
        )

    def test_task_events(self) -> None:
        self.assertEqual(format_node_event("Tasker.Task.Succeeded", {}), "任务完成")
        self.assertEqual(format_node_event("Tasker.Task.Failed", {}), "任务失败")

    def test_unknown_is_ignored(self) -> None:
        self.assertIsNone(format_node_event("Node.Action.Succeeded", {"name": "x"}))
        self.assertIsNone(format_node_event("Resource.Loading.Succeeded", {}))


class TestRunnerStopInfo(unittest.TestCase):
    """Runner 要把 Custom Action 写下的两档停止读出来交给 GUI。"""

    def test_run_reads_soft_stop_from_context(self) -> None:
        from agent.custom import context
        from app.client import AutomationRunner

        class _Job:
            class _Status:
                succeeded = False

            status = _Status()

            def wait(self) -> None:
                # 模拟 Custom Action 在 MaaFW 线程里写了停止信息
                context.set_stop_info("soft", "画面连续 41s 未识别", "logs/safety/x.png")

        class _Tasker:
            def post_task(self, entry: str) -> _Job:
                return _Job()

        runner = AutomationRunner(object())  # noqa: DTZ - 设备只在 preflight 用
        runner._prepared = True  # noqa: SLF001 - 跳过 4~5 秒的 bundle 加载
        runner._tasker = _Tasker()  # noqa: SLF001
        try:
            with patch.object(runner, "preflight", return_value=(True, "")):
                ok, message = runner.run("刷每日任务")
            self.assertFalse(ok)
            self.assertIn("失败", message)
            info = runner.last_stop
            self.assertIsNotNone(info)
            self.assertEqual(info["kind"], "soft")
            self.assertEqual(info["screenshot"], "logs/safety/x.png")
        finally:
            context.clear_stop_info()

    def test_preflight_hard_stop_sets_stop_info(self) -> None:
        from app.client import AutomationRunner

        runner = AutomationRunner(object())  # noqa: DTZ
        runner._prepared = True  # noqa: SLF001
        runner._tasker = object()  # noqa: SLF001
        with patch.object(
            runner, "preflight", return_value=(False, "硬停：检测到「购买圣晶石」")
        ):
            ok, message = runner.run("任务")
        self.assertFalse(ok)
        self.assertIn("硬停", message)
        self.assertEqual(runner.last_stop["kind"], "hard")

    def test_run_clears_stale_stop_info(self) -> None:
        from agent.custom import context
        from app.client import AutomationRunner

        class _Job:
            class _Status:
                succeeded = True

            status = _Status()

            def wait(self) -> None:
                pass

        class _Tasker:
            def post_task(self, entry: str) -> _Job:
                return _Job()

        context.set_stop_info("hard", "上一次的残留", None)
        runner = AutomationRunner(object())  # noqa: DTZ
        runner._prepared = True  # noqa: SLF001
        runner._tasker = _Tasker()  # noqa: SLF001
        try:
            with patch.object(runner, "preflight", return_value=(True, "")):
                ok, _ = runner.run("任务")
            self.assertTrue(ok)
            self.assertIsNone(runner.last_stop, "上一场的停止信息不能带进下一场")
        finally:
            context.clear_stop_info()


if __name__ == "__main__":
    unittest.main()
