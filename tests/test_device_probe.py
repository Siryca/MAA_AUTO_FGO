"""模拟器探测：实例选择、ADB 就绪判断与跨模拟器回退。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from agent.device.probe import (
    DeviceInfo,
    _adb_ready,
    list_devices,
    pick_default_device,
    probe_default_device,
    probe_ldplayer_all,
    probe_mumu,
    probe_mumu_all,
)


def _device(
    emulator: str = "mumu",
    address: str = "127.0.0.1:16448",
    *,
    adb_ready: bool = True,
    running: bool = True,
    instance: int = 2,
) -> DeviceInfo:
    return DeviceInfo(
        emulator=emulator,
        adb_path=Path("adb.exe"),
        address=address,
        instance=instance,
        running=running,
        adb_ready=adb_ready,
    )


class TestAdbReady(unittest.TestCase):
    def test_connect_refused_is_not_ready(self):
        def fake_run(args, timeout=10.0):
            return CompletedProcess(args, 1, "", "cannot connect to 127.0.0.1:16384: 10061")

        with patch("agent.device.probe._run", side_effect=fake_run):
            self.assertFalse(_adb_ready(Path("adb.exe"), "127.0.0.1:16384"))

    def test_shell_ok_is_ready(self):
        def fake_run(args, timeout=10.0):
            if "connect" in args:
                return CompletedProcess(args, 0, "connected to 127.0.0.1:16448", "")
            return CompletedProcess(args, 0, "ok\n", "")

        with patch("agent.device.probe._run", side_effect=fake_run):
            self.assertTrue(_adb_ready(Path("adb.exe"), "127.0.0.1:16448"))

    def test_connect_ok_but_shell_fails_is_not_ready(self):
        def fake_run(args, timeout=10.0):
            if "connect" in args:
                return CompletedProcess(args, 0, "connected", "")
            return CompletedProcess(args, 1, "", "device offline")

        with patch("agent.device.probe._run", side_effect=fake_run):
            self.assertFalse(_adb_ready(Path("adb.exe"), "127.0.0.1:16448"))


class TestProbeMumu(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.manager = Path(self._tmp.name) / "MuMuManager.exe"
        self.manager.write_bytes(b"")
        (Path(self._tmp.name) / "adb.exe").write_bytes(b"")

    def tearDown(self):
        self._tmp.cleanup()

    @staticmethod
    def _info(index: int, port: int, *, started: bool = True) -> dict:
        return {
            "index": str(index),
            "adb_port": port,
            "is_process_started": started,
            "is_android_started": started,
        }

    def test_skips_started_instance_with_dead_adb(self):
        """实例 0 进程在跑但 ADB 拒绝，应选实例 2（ADR-022 的实际环境）。"""
        mapping = {0: self._info(0, 16384), 2: self._info(2, 16448)}

        def fake_info(manager, index):
            return mapping.get(index)

        def fake_ready(adb, address):
            return address.endswith("16448")

        with patch("agent.device.probe._mumu_info", side_effect=fake_info), patch(
            "agent.device.probe._adb_ready", side_effect=fake_ready
        ):
            info = probe_mumu(manager=self.manager, max_index=4)

        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.instance, 2)
        self.assertEqual(info.address, "127.0.0.1:16448")
        self.assertTrue(info.adb_ready)

    def test_returns_unready_when_no_instance_has_adb(self):
        mapping = {0: self._info(0, 16384)}

        with patch(
            "agent.device.probe._mumu_info", side_effect=lambda manager, index: mapping.get(index)
        ), patch("agent.device.probe._adb_ready", return_value=False):
            info = probe_mumu(manager=self.manager, max_index=2)

        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.instance, 0)
        self.assertTrue(info.running)
        self.assertFalse(info.adb_ready)
        self.assertIn("ADB 未就绪", info.label)

    def test_returns_stopped_fallback_when_instance_not_started(self):
        mapping = {0: self._info(0, 16384, started=False)}

        with patch(
            "agent.device.probe._mumu_info", side_effect=lambda manager, index: mapping.get(index)
        ):
            info = probe_mumu(manager=self.manager, max_index=2)

        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.instance, 0)
        self.assertFalse(info.running)
        self.assertFalse(info.adb_ready)
        self.assertIn("未启动", info.label)

    def test_explicit_instance_only_checks_that_one(self):
        with patch(
            "agent.device.probe._mumu_info", return_value=self._info(2, 16448)
        ) as mocked, patch("agent.device.probe._adb_ready", return_value=True):
            info = probe_mumu(instance=2, manager=self.manager)

        assert info is not None
        self.assertEqual(info.instance, 2)
        mocked.assert_called_once()
        self.assertEqual(mocked.call_args.args[1], 2)


class TestProbeAllDevices(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.manager = Path(self._tmp.name) / "MuMuManager.exe"
        self.manager.write_bytes(b"")
        (Path(self._tmp.name) / "adb.exe").write_bytes(b"")

    def tearDown(self):
        self._tmp.cleanup()

    def test_mumu_all_keeps_ready_and_unready_instances(self):
        mapping = {
            "0": {
                "index": "0",
                "adb_port": 16384,
                "is_process_started": True,
                "is_android_started": True,
                "name": "MuMu安卓设备",
            },
            "2": {
                "index": "2",
                "adb_port": 16448,
                "is_process_started": True,
                "is_android_started": True,
                "name": "MuMu安卓设备-1-1",
            },
        }

        def fake_run(args, timeout=10.0):
            return CompletedProcess(args, 0, json.dumps(mapping), "")

        def fake_ready(adb, address):
            return address.endswith("16448")

        with patch("agent.device.probe._run", side_effect=fake_run), patch(
            "agent.device.probe._adb_ready", side_effect=fake_ready
        ):
            devices = probe_mumu_all(manager=self.manager)

        self.assertEqual([d.instance for d in devices], [0, 2])
        self.assertFalse(devices[0].adb_ready)
        self.assertEqual(devices[0].name, "MuMu安卓设备")
        self.assertTrue(devices[1].adb_ready)
        self.assertEqual(devices[1].address, "127.0.0.1:16448")
        self.assertIn("MuMu安卓设备-1-1", devices[1].label)

    def test_mumu_all_returns_empty_for_missing_manager(self):
        self.assertEqual(probe_mumu_all(manager=Path("missing.exe")), [])

    def test_ldplayer_all_parses_instances(self):
        console = Path(self._tmp.name) / "ldconsole.exe"
        console.write_bytes(b"")
        (Path(self._tmp.name) / "adb.exe").write_bytes(b"")

        def fake_run(args, timeout=10.0):
            return CompletedProcess(
                args,
                0,
                "0,雷电模拟器,0,0,1,0,0\n1,雷电模拟器-1,0,0,0,0,0\n",
                "",
            )

        with patch("agent.device.probe._run", side_effect=fake_run), patch(
            "agent.device.probe._adb_ready", return_value=True
        ):
            devices = probe_ldplayer_all(console=console)

        self.assertEqual([d.instance for d in devices], [0, 1])
        self.assertTrue(devices[0].running)
        self.assertFalse(devices[1].running)
        self.assertFalse(devices[1].adb_ready)
        self.assertEqual(devices[1].address, "127.0.0.1:5557")

    def test_list_devices_combines_emulators(self):
        mumu = _device("mumu", "127.0.0.1:16448", instance=2)
        ld = _device("ldplayer", "127.0.0.1:5555", instance=0)
        with patch("agent.device.probe.probe_mumu_all", return_value=[mumu]), patch(
            "agent.device.probe.probe_ldplayer_all", return_value=[ld]
        ):
            devices = list_devices()

        self.assertEqual(devices, [mumu, ld])

    def test_pick_default_prefers_ready_then_running(self):
        unready = _device("mumu", "127.0.0.1:16384", adb_ready=False, instance=0)
        ready = _device("mumu", "127.0.0.1:16448", adb_ready=True, instance=2)
        stopped = _device("mumu", "127.0.0.1:16480", adb_ready=False, running=False, instance=3)

        self.assertIs(pick_default_device([unready, ready, stopped]), ready)
        self.assertIs(pick_default_device([unready, stopped]), unready)
        self.assertIsNone(pick_default_device([]))


class TestProbeDefaultDevice(unittest.TestCase):
    def test_prefers_ready_ldplayer_over_unready_mumu(self):
        mumu = _device("mumu", "127.0.0.1:16384", adb_ready=False, instance=0)
        ld = _device("ldplayer", "127.0.0.1:5555", adb_ready=True, instance=0)

        with patch("agent.device.probe.probe_mumu", return_value=mumu), patch(
            "agent.device.probe.probe_ldplayer", return_value=ld
        ):
            info = probe_default_device()

        self.assertIs(info, ld)

    def test_returns_first_unready_as_fallback(self):
        mumu = _device("mumu", "127.0.0.1:16384", adb_ready=False, instance=0)

        with patch("agent.device.probe.probe_mumu", return_value=mumu), patch(
            "agent.device.probe.probe_ldplayer", return_value=None
        ):
            info = probe_default_device()

        self.assertIs(info, mumu)

    def test_probe_exception_does_not_block_next_emulator(self):
        ld = _device("ldplayer", "127.0.0.1:5555", adb_ready=True, instance=0)

        with patch("agent.device.probe.probe_mumu", side_effect=RuntimeError("boom")), patch(
            "agent.device.probe.probe_ldplayer", return_value=ld
        ):
            info = probe_default_device()

        self.assertIs(info, ld)

    def test_no_device_returns_none(self):
        with patch("agent.device.probe.probe_mumu", return_value=None), patch(
            "agent.device.probe.probe_ldplayer", return_value=None
        ):
            self.assertIsNone(probe_default_device())


if __name__ == "__main__":
    unittest.main()
