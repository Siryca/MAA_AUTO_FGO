"""从者技能顺序配置模型测试。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestSkillConfigStore(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.path = Path(self._dir.name) / "servant_skills.json"
        self.store = _new_store(self.path)

    def tearDown(self):
        self._dir.cleanup()

    def test_default_order_for_unconfigured(self):
        self.assertEqual(self.store.order_for("2500100"), (1, 2, 3))

    def test_set_order_roundtrip(self):
        self.store.set_order("2500100", (1, 3, 2))
        self.store.save()
        reloaded = _new_store(self.path)
        self.assertEqual(reloaded.order_for("2500100"), (1, 3, 2))

    def test_remove_resets_to_default(self):
        self.store.set_order("2500100", (3, 2, 1))
        self.store.remove("2500100")
        self.assertEqual(self.store.order_for("2500100"), (1, 2, 3))

    def test_reject_duplicate_index(self):
        with self.assertRaises(ValueError):
            self.store.set_order("x", (1, 1, 2))

    def test_reject_out_of_range_index(self):
        with self.assertRaises(ValueError):
            self.store.set_order("x", (1, 9))

    def test_accept_int_servant_id(self):
        self.store.set_order(2500100, (2, 1, 3))
        self.assertEqual(self.store.order_for(2500100), (2, 1, 3))

    def test_enabled_defaults_true(self):
        self.assertTrue(self.store.enabled)

    def test_disable_forces_default_all_on(self):
        """关掉开关 = 走默认全开（ADR-005）：已配置从者也回到 (1,2,3)。"""
        self.store.set_order("2500100", (1, 3, 2))
        self.store.set_enabled(False)
        self.assertEqual(self.store.order_for("2500100"), (1, 2, 3))

    def test_enable_roundtrip(self):
        self.store.set_order("2500100", (1, 3, 2))
        self.store.set_enabled(False)
        self.store.save()
        reloaded = _new_store(self.path)
        self.assertFalse(reloaded.enabled)
        self.assertEqual(reloaded.order_for("2500100"), (1, 2, 3))

    def test_enable_true_persisted(self):
        self.store.set_order("2500100", (1, 3, 2))
        self.store.save()
        reloaded = _new_store(self.path)
        self.assertTrue(reloaded.enabled)
        self.assertEqual(reloaded.order_for("2500100"), (1, 3, 2))


def _new_store(path: Path):
    from agent.battle.skill_config import SkillConfigStore

    return SkillConfigStore(path)


if __name__ == "__main__":
    unittest.main()
