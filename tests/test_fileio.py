"""agent/infra/fileio.py（原子写 JSON）与 imaging.mean_abs_diff 的单测。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


class TestAtomicWriteJson(unittest.TestCase):
    def test_writes_utf8_json_and_leaves_no_tmp(self) -> None:
        from agent.infra.fileio import atomic_write_json

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sub" / "config.json"
            atomic_write_json(target, {"名称": "摩根", "n": 1})
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["名称"], "摩根")
            leftovers = [p.name for p in target.parent.iterdir() if p.name != "config.json"]
            self.assertEqual(leftovers, [], "临时文件应被替换/清理掉")

    def test_failure_keeps_old_file_and_cleans_tmp(self) -> None:
        from agent.infra.fileio import atomic_write_json

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            target.write_text('{"old": true}\n', encoding="utf-8")
            with self.assertRaises(TypeError):
                atomic_write_json(target, {"bad": object()})  # 不可 JSON 序列化
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"old": True})
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["config.json"])


class TestMeanAbsDiff(unittest.TestCase):
    def test_identical_and_different_frames(self) -> None:
        import numpy as np

        from agent.infra.imaging import mean_abs_diff

        a = np.zeros((20, 30, 3), dtype="uint8")
        b = a.copy()
        self.assertEqual(mean_abs_diff(a, b), 0.0)
        b[:, :, :] = 100
        self.assertAlmostEqual(mean_abs_diff(a, b), 100.0, places=3)

    def test_roi_only_compares_region(self) -> None:
        import numpy as np

        from agent.infra.imaging import mean_abs_diff

        a = np.zeros((20, 30, 3), dtype="uint8")
        b = a.copy()
        b[0:5, 0:5, :] = 255  # ROI 之外变化
        self.assertEqual(mean_abs_diff(a, b, roi=(10, 10, 10, 10)), 0.0)
        self.assertGreater(mean_abs_diff(a, b), 0.0)

    def test_shape_mismatch_is_inf(self) -> None:
        import numpy as np

        from agent.infra.imaging import mean_abs_diff

        self.assertEqual(mean_abs_diff(np.zeros((2, 2, 3)), np.zeros((3, 3, 3))), float("inf"))


if __name__ == "__main__":
    unittest.main()