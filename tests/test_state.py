"""状态层测试：主界面数值读取（M1-8 / M1-9）。

需要 cv2；用真实截图做正样本，用「等级行贴到 AP 行」的合成帧做串位负样本。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MANIFEST = ROOT / "assets" / "resource" / "base" / "templates.json"
IMAGE_ROOT = ROOT / "assets" / "resource"
NUMERIC = ROOT / "assets" / "resource" / "base" / "numeric.json"
DIGITS = ROOT / "assets" / "resource" / "base" / "image" / "digits"


def _has_cv2() -> bool:
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


needs_cv2 = unittest.skipUnless(_has_cv2(), "需要 cv2/numpy")


@needs_cv2
class TestParseValue(unittest.TestCase):
    def test_int(self):
        from agent.state.status import parse_value

        self.assertEqual(parse_value("633", "int"), (633, None, ""))
        self.assertEqual(parse_value("", "int")[2], "empty")
        self.assertEqual(parse_value("12a", "int")[2], "not_digits")

    def test_ratio(self):
        from agent.state.status import parse_value

        self.assertEqual(parse_value("136/170", "ratio"), (136, 170, ""))
        self.assertEqual(parse_value("136170", "ratio")[2], "no_slash")
        self.assertEqual(parse_value("136/", "ratio")[2], "malformed")


@needs_cv2
class TestStatusReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from agent.vision.matcher import TemplateLibrary
        from agent.state.status import StatusReader

        cls.reader = StatusReader(NUMERIC, TemplateLibrary(MANIFEST, IMAGE_ROOT), DIGITS)

    def test_reads_all_fields_on_real_captures(self):
        """M1-8：多张真实截图，四项数值全读对。"""
        cases = [
            ("tests/fixtures/captures/20261108-143000/home.png", dict(level=136, ap=8, quartz=633, quartz_fragment=341)),
            ("tests/fixtures/captures/20261108-161000/home_alt.png", dict(level=136, ap=28, quartz=646, quartz_fragment=354)),
            ("tests/fixtures/captures/20261108-140513/home.png", dict(level=136, ap=3, quartz=633, quartz_fragment=340)),
            ("tests/fixtures/captures/20261108-154000/home.png", dict(level=136, ap=8, quartz=633, quartz_fragment=341)),
            ("tests/fixtures/captures/20261108-161000/home.png", dict(level=136, ap=8, quartz=633, quartz_fragment=341)),
        ]
        known = {"ap": 139}
        for rel, expect in cases:
            snapshot = self.reader.read(_load(rel), known=known)
            self.assertTrue(
                snapshot.ok(),
                f"{rel}: {snapshot.describe()}",
            )
            for key, value in expect.items():
                self.assertEqual(snapshot.value(key), value, f"{rel}: {key}")

    def test_menu_open_state_is_unreadable(self):
        """菜单展开态没有数值面板，必须整体不可读而不是给出错误值。"""
        snapshot = self.reader.read(_load("tests/fixtures/captures/20261108-141607/home.png"))
        self.assertFalse(snapshot.ok())
        self.assertTrue(all(r.reason.startswith("anchor_miss") for r in snapshot.readings.values()))

    def test_swapped_row_is_rejected_by_denominator_check(self):
        """M1-9：把 AP 的偏移错配成等级行的偏移（串位的真实形态），
        构造「AP=136/170」的读数。

        136 在 AP 值域 [0,200] 内，值域校验拦不住 —— 必须靠分母稳定性：
        170 != 已知上限 139，拒绝采信。
        """
        from dataclasses import replace

        reader = self._swapped_reader()
        snapshot = reader.read(_load("tests/fixtures/captures/20261108-143000/home.png"), known={"ap": 139})

        ap = snapshot.readings["ap"]
        self.assertFalse(ap.ok, "串位读数必须被拒绝")
        self.assertEqual(ap.text, "136/170")
        self.assertIn("denominator_mismatch", ap.reason)
        self.assertIsNone(snapshot.value("ap"), "拒绝后不得给出可写状态的值")

    def test_read_stable_never_returns_value_when_all_rejected(self):
        """M1-9：重试用尽仍失败 → 快照不可用，没有值可写。"""
        reader = self._swapped_reader()

        calls = []
        frame = _load("tests/fixtures/captures/20261108-143000/home.png")

        def grab():
            calls.append(1)
            return frame

        snapshot = reader.read_stable(grab, known={"ap": 139}, attempts=3, delay_s=0.0)
        self.assertEqual(len(calls), 3, "拒绝后必须真的重截帧重读")
        self.assertFalse(snapshot.ok())
        self.assertIsNone(snapshot.value("ap"))

    def test_read_stable_recovers_on_retry(self):
        """M1-9：拒绝 → 重读 → 恢复，重读必须重新截帧。"""
        good = _load("tests/fixtures/captures/20261108-143000/home.png")
        frames = [_bad_frame(good), _bad_frame(good), good]
        calls = []

        def grab():
            calls.append(1)
            return frames[len(calls) - 1]

        snapshot = self.reader.read_stable(grab, known={"ap": 139}, attempts=3, delay_s=0.0)
        self.assertEqual(len(calls), 3)
        self.assertTrue(snapshot.ok())
        self.assertEqual(snapshot.value("ap"), 8)

    def _swapped_reader(self):
        """AP 偏移错配成等级行偏移的独立 reader（模拟配置串位，不污染共享实例）。"""
        from dataclasses import replace

        from agent.state.status import StatusReader
        from agent.vision.matcher import TemplateLibrary

        reader = StatusReader(NUMERIC, TemplateLibrary(MANIFEST, IMAGE_ROOT), DIGITS)
        reader.fields["ap"] = replace(reader.fields["ap"], offset=reader.fields["level"].offset)
        return reader


def _load(rel: str):
    from agent.infra.imaging import load_image

    return load_image(str(ROOT / rel))


def _bad_frame(good):
    """构造坏帧：内容换一张会让 read_stable 首次拒绝的帧。

    直接用菜单展开态截图 —— 锚点缺失，整帧不可读，是最可靠的坏帧。
    """
    return _load("tests/fixtures/captures/20261108-141607/home.png")


if __name__ == "__main__":
    unittest.main()
