"""助战选择偏好：指定从者候选链与持久化。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent.battle.support_config import (
    DEFAULT_CLASS,
    SOURCE_ANY,
    SOURCE_GUEST,
    SupportConfig,
    SupportConfigStore,
    candidate_dicts,
)


class TestSupportConfigStore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "support.json"
        self.store = SupportConfigStore(self.path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_defaults(self):
        cfg = self.store.load()
        self.assertEqual(cfg.servant, "")
        self.assertEqual(cfg.class_name, DEFAULT_CLASS)
        self.assertEqual(cfg.source, SOURCE_ANY)

    def test_save_and_load_specific_servant(self):
        self.store.set(
            SupportConfig(
                servant="阿尔托莉雅·卡斯特",
                player="伊兰迪斯",
                class_name="Caster",
                source="friend",
            )
        )
        cfg = self.store.load()
        self.assertEqual(cfg.servant, "阿尔托莉雅·卡斯特")
        self.assertEqual(cfg.player, "伊兰迪斯")
        self.assertEqual(cfg.source, "friend")

    def test_invalid_source_falls_back(self):
        self.path.write_text('{"servant":"梅林","source":"nope"}', encoding="utf-8")
        self.assertEqual(self.store.load().source, SOURCE_ANY)

    def test_candidate_chain_specific_first(self):
        chain = candidate_dicts(
            SupportConfig(
                servant="阿尔托莉雅·卡斯特",
                player="伊兰迪斯",
                class_name="Caster",
                source="friend",
            )
        )
        self.assertEqual(chain[0]["servant"], "阿尔托莉雅·卡斯特")
        self.assertEqual(chain[0]["player"], "伊兰迪斯")
        self.assertEqual(chain[0]["source"], "friend")
        self.assertEqual(chain[1]["class_name"], "Caster")
        self.assertEqual(chain[2]["source"], SOURCE_GUEST)
        self.assertEqual(chain[3]["source"], SOURCE_ANY)

    def test_candidate_chain_without_servant_starts_with_class(self):
        chain = candidate_dicts(SupportConfig(servant="", class_name="Caster"))
        self.assertEqual(chain[0], {"class_name": "Caster"})


if __name__ == "__main__":
    unittest.main()
