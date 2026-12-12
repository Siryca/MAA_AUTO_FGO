"""版本化从者索引：构建、中文名、过滤、序列化与 chaldea 变更报告。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.data.servant_index import (
    ServantIndex,
    build_index,
    diff_index_payloads,
    load_index,
    save_index,
)


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class TestBuildIndex(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _write(
            self.root / "servants.1.json",
            [
                {
                    "id": 100100,
                    "collectionNo": 2,
                    "name": "アルトリア・ペンドラゴン",
                    "classId": 1,
                    "rarity": 5,
                    "type": None,
                    "cards": ["1", "2", "1", "3", "2"],
                    "atkMax": 11221,
                },
                {
                    "id": 100200,
                    "collectionNo": 3,
                    "name": "アルトリア・ペンドラゴン〔オルタ〕",
                    "classId": 10,
                    "rarity": 4,
                    "type": None,
                    "cards": ["1", "1", "2", "2", "3"],
                },
                # 未实装/剧透卡：collectionNo=0 必须过滤
                {"id": 999001, "collectionNo": 0, "name": "未実装", "classId": 1},
                # 敌人图鉴：必须过滤
                {
                    "id": 999002,
                    "collectionNo": 99,
                    "name": "敵",
                    "classId": 1,
                    "type": "enemyCollectionDetail",
                },
                # 未登记职阶：必须过滤
                {"id": 999003, "collectionNo": 100, "name": "特殊", "classId": 999},
            ],
        )
        _write(
            self.root / "mappingData.3.json",
            {
                "svt_names": {
                    "アルトリア・ペンドラゴン": {"CN": "阿尔托莉雅·潘德拉贡"},
                    "アルトリア・ペンドラゴン〔オルタ〕": {"CN": "阿尔托莉雅·潘德拉贡〔Alter〕"},
                }
            },
        )
        _write(self.root / "version.json", {"utc": "2026-12-01T00:00:00", "timestamp": 1})

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_filters_and_names(self) -> None:
        index = build_index(self.root)
        self.assertEqual(len(index), 2)
        self.assertEqual(index.get(100100).display_name, "阿尔托莉雅·潘德拉贡")
        self.assertEqual(index.get(100200).class_name, "AlterEgo")
        self.assertEqual(index.get(100100).cards[0], "arts")
        self.assertEqual(index.get(100100).atk_max, 11221)
        self.assertEqual(index.meta["game"]["utc"], "2026-12-01T00:00:00")

    def test_search_by_alias_and_class(self) -> None:
        index = build_index(self.root)
        self.assertTrue(any(e.servant_id == 100100 for e in index.search("阿尔托莉雅")))
        self.assertTrue(any(e.servant_id == 100100 for e in index.search("Saber")))
        self.assertEqual(index.candidates("AlterEgo"), [100200])

    def test_save_load_roundtrip(self) -> None:
        index = build_index(self.root)
        path = self.root / "index" / "servant_index.json"
        save_index(index, path)
        loaded = load_index(path)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded.get(100200).display_name, "阿尔托莉雅·潘德拉贡〔Alter〕")

    def test_schema_too_new_is_rejected(self) -> None:
        path = self.root / "servant_index.json"
        path.write_text(
            json.dumps({"schema_version": 99, "servants": []}),
            encoding="utf-8",
        )
        self.assertIsNone(load_index(path))

    def test_diff_report(self) -> None:
        old = {"servants": [{"id": 1, "name": "A", "name_cn": "甲", "class": "Saber"}]}
        new = {
            "servants": [
                {"id": 1, "name": "A", "name_cn": "甲改", "class": "Saber"},
                {"id": 2, "name": "B", "name_cn": "乙", "class": "Caster"},
            ]
        }
        diff = diff_index_payloads(old, new)
        self.assertEqual([x["id"] for x in diff["added"]], [2])
        self.assertEqual([x["id"] for x in diff["changed"]], [1])

    def test_empty_index_class_counts(self) -> None:
        index = ServantIndex({})
        self.assertEqual(index.class_counts(), {})
        self.assertEqual(index.search("x"), [])


if __name__ == "__main__":
    unittest.main()
