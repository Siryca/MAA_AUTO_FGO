"""助战选择偏好：指定从者候选链与持久化。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent.battle.support_config import (
    CLASS_CHOICES,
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

    def test_servant_ids_roundtrip_and_candidate(self):
        self.store.set(
            SupportConfig(
                servant="阿尔托莉雅·卡斯特",
                class_name="Caster",
                servant_ids=("504500",),
            )
        )
        cfg = self.store.load()
        self.assertEqual(cfg.servant_ids, ("504500",))
        chain = candidate_dicts(cfg)
        self.assertEqual(chain[0]["servant_ids"], ["504500"])

    def test_legacy_class_alias_is_normalized(self):
        self.path.write_text(
            '{"servant":"某从者","class_name":"Alterego","schema_version":1}',
            encoding="utf-8",
        )
        cfg = self.store.load()
        self.assertEqual(cfg.class_name, "AlterEgo")
        self.assertIn(("AlterEgo", "AlterEgo / 丑"), CLASS_CHOICES)

    def test_servant_ids_accept_legacy_string(self):
        self.path.write_text(
            '{"servant":"某从者","servant_ids":"504500"}',
            encoding="utf-8",
        )
        self.assertEqual(self.store.load().servant_ids, ("504500",))
        chain = candidate_dicts(self.store.load())
        self.assertEqual(chain[0]["servant_ids"], ["504500"])

    # ------------------------------------------------------------ 指定礼装
    def test_ce_roundtrip_and_candidate_chain(self):
        self.store.set(
            SupportConfig(
                servant="摩根",
                class_name="Berserker",
                ce="万华镜",
                ce_ids=("9400340",),
                player="伊兰迪斯",
            )
        )
        cfg = self.store.load()
        self.assertEqual(cfg.ce, "万华镜")
        self.assertEqual(cfg.ce_ids, ("9400340",))
        chain = candidate_dicts(cfg)
        # 0：从者 + 礼装 + 好友名（最严）
        self.assertEqual(chain[0]["servant"], "摩根")
        self.assertEqual(chain[0]["ce"], "万华镜")
        self.assertEqual(chain[0]["ce_ids"], ["9400340"])
        self.assertEqual(chain[0]["player"], "伊兰迪斯")
        # 1：去掉礼装条件，保留从者/好友名（礼装认不出时的降级）
        self.assertEqual(chain[1]["servant"], "摩根")
        self.assertNotIn("ce", chain[1])
        self.assertNotIn("ce_ids", chain[1])
        self.assertEqual(chain[2], {"class_name": "Berserker"})
        self.assertEqual(chain[3]["source"], SOURCE_GUEST)
        self.assertEqual(chain[4]["source"], SOURCE_ANY)

    def test_ce_only_without_servant_does_not_insert_empty_candidate(self):
        chain = candidate_dicts(SupportConfig(servant="", class_name="Caster", ce="万华镜"))
        self.assertEqual(chain[0]["ce"], "万华镜")
        # 没从者/好友名时不插「去礼装」空候选，下一条直接是职阶兜底。
        self.assertEqual(chain[1], {"class_name": "Caster"})

    def test_without_ce_chain_is_unchanged(self):
        chain = candidate_dicts(
            SupportConfig(servant="摩根", class_name="Berserker", player="伊兰迪斯")
        )
        self.assertEqual(len(chain), 4)
        self.assertEqual(chain[0]["servant"], "摩根")
        self.assertNotIn("ce", chain[0])
        self.assertEqual(chain[1], {"class_name": "Berserker"})

    def test_ce_ids_reject_non_digits_and_accept_legacy_string(self):
        self.path.write_text(
            '{"servant":"摩根","ce":"万华镜","ce_ids":"9400340"}',
            encoding="utf-8",
        )
        self.assertEqual(self.store.load().ce_ids, ("9400340",))
        self.path.write_text(
            '{"servant":"摩根","ce_ids":["9400340","abc",""]}',
            encoding="utf-8",
        )
        self.assertEqual(self.store.load().ce_ids, ("9400340",))


if __name__ == "__main__":
    unittest.main()
