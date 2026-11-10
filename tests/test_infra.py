"""infra 层的基础测试。用标准库 unittest，不依赖 pytest。

运行：
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.infra import (  # noqa: E402
    BattlePhase,
    BattleResult,
    Frame,
    ManualStop,
    Page,
    SafetyStop,
    SoftStop,
    reset_paths,
)
from agent.infra.paths import paths  # noqa: E402
from agent.infra.timeouts import Timeouts  # noqa: E402


class TestPaths(unittest.TestCase):
    def test_root_points_to_project(self) -> None:
        p = paths()
        self.assertTrue((p.root / "run.py").is_file(), f"root={p.root}")
        self.assertTrue((p.root / "interface.json").is_file())

    def test_userdata_is_outside_install_dir(self) -> None:
        p = paths()
        self.assertNotEqual(p.userdata, p.root)
        self.assertIn("MAA_AUTO_FGO", str(p.userdata))

    def test_reset_with_explicit_root(self) -> None:
        p = reset_paths(root=ROOT, userdata=ROOT / ".tmp_userdata")
        self.assertEqual(p.root, ROOT.resolve())
        self.assertEqual(p.config, p.userdata / "config")
        reset_paths()  # 复原


class TestPageEnums(unittest.TestCase):
    def test_page_has_exactly_five_members(self) -> None:
        # PD-2：新增页面必须同时改 assert_never 分支，这里锁住基线
        self.assertEqual(
            {p.value for p in Page},
            {"map", "quest_list", "formation", "battle", "result"},
        )

    def test_defeat_dialog_is_separate_phase(self) -> None:
        # 战败弹窗必须独立，否则会落进 unknown 被通用兜底处理
        self.assertIn("defeat_dialog", {p.value for p in BattlePhase})
        self.assertNotIn(BattlePhase.DEFEAT_DIALOG, {BattlePhase.UNKNOWN})

    def test_battle_result_covers_four_outcomes(self) -> None:
        self.assertEqual({r.value for r in BattleResult}, {"win", "lose", "timeout", "aborted"})


class TestStopToken(unittest.TestCase):
    def test_manual_stop(self) -> None:
        token = ManualStop()
        self.assertFalse(token.should_stop())
        token.stop()
        self.assertTrue(token.should_stop())
        token.reset()
        self.assertFalse(token.should_stop())


class TestFrameStaleness(unittest.TestCase):
    def test_fresh_frame_is_not_stale(self) -> None:
        frame = Frame(image=object(), ts=__import__("time").monotonic(), seq=10, method="test")
        stale, reason = frame.is_stale(max_age=0.5, seq_gap=3.0, seq_since=0.0)
        self.assertFalse(stale, reason)

    def test_expired_frame_is_stale(self) -> None:
        frame = Frame(image=object(), ts=0.0, seq=10, method="test")
        stale, _ = frame.is_stale(max_age=0.5, seq_gap=3.0, seq_since=0.0)
        self.assertTrue(stale)

    def test_frozen_seq_is_stale_even_if_ts_fresh(self) -> None:
        # 关键：加载页可以合法地"像素不变"，所以判据必须是 seq 不增长，不是像素 diff
        frame = Frame(image=object(), ts=__import__("time").monotonic(), seq=10, method="test")
        stale, reason = frame.is_stale(max_age=0.5, seq_gap=3.0, seq_since=5.0)
        self.assertTrue(stale)
        self.assertIn("seq", reason)

    def test_missing_image_is_stale(self) -> None:
        frame = Frame(image=None, ts=__import__("time").monotonic(), seq=1, method="test")
        stale, _ = frame.is_stale(max_age=0.5, seq_gap=3.0, seq_since=0.0)
        self.assertTrue(stale)


class TestSafetyExceptions(unittest.TestCase):
    def test_safety_stop_carries_reason(self) -> None:
        exc = SafetyStop("检测到圣晶石续关", template="safety/quartz_continue.png")
        self.assertEqual(exc.reason, "检测到圣晶石续关")
        self.assertEqual(exc.template, "safety/quartz_continue.png")
        self.assertIn("SafetyStop", str(exc))

    def test_soft_stop_is_distinct_type(self) -> None:
        self.assertNotIsInstance(SoftStop("未知界面"), SafetyStop)


class TestTimeouts(unittest.TestCase):
    def test_battle_animation_longer_than_runtime_unknown(self) -> None:
        t = Timeouts()
        self.assertGreater(t.battle_animation, t.runtime_unknown)
        self.assertGreater(t.startup_unknown, t.runtime_unknown)

    def test_all_values_positive(self) -> None:
        t = Timeouts()
        for name in ("startup_unknown", "runtime_unknown", "battle_animation", "heartbeat_gap"):
            self.assertGreater(getattr(t, name), 0, name)


class TestInfraIsFrameworkFree(unittest.TestCase):
    def test_importing_infra_does_not_load_frameworks(self) -> None:
        """M0-10：infra 必须能脱离 MaaFW / Qt 使用，否则纯内存测试全部退化。"""
        code = (
            "import sys;"
            f"sys.path.insert(0, {str(ROOT)!r});"
            "import agent.infra;"
            "from agent.infra import page_driver, stop_token, frame_source;"
            "bad = {'maa','PySide6','onnx'} & set(sys.modules);"
            "print('LEAKED:' + ','.join(sorted(bad)) if bad else 'clean')"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8"
        )
        self.assertEqual(result.stdout.strip(), "clean", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
