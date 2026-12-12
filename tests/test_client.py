"""桌面客户端后端测试：不依赖 PySide6，也不连设备。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.device.probe import DeviceInfo
from app.client import DeviceSession, format_node_event, load_tasks, ordered_resource_packs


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


if __name__ == "__main__":
    unittest.main()
