"""数据资源图鉴索引测试：用最小 chaldea 样本验证解析与搜索。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.data.atlas_index import (  # noqa: E402
    AtlasEntry,
    AtlasIndex,
    atlas_checksum,
    build_atlas,
)


def _write(root: Path, name: str, data: object) -> None:
    (root / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class TestAtlasIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root

        _write(
            root,
            "mappingData.1.json",
            {
                "svt_names": {"アルトリア": {"CN": "阿尔托莉雅"}, "マシュ": {"CN": "玛修"}},
                "ce_names": {"頑強": {"CN": "顽强"}},
                "cc_names": {"コード：モータル": {"CN": "纹章：人类"}},
                "item_names": {"聖晶石": {"CN": "圣晶石"}},
                "mc_names": {"魔術礼装･カルデア": {"CN": "魔术礼装·迦勒底"}},
                "quest_names": {"屋敷跡": {"CN": "宅邸残迹"}},
                "war_names": {"特異点F": {"CN": "特异点F"}},
                "spot_names": {"未確認座標Ｘ－Ａ": {"CN": "未确认坐标X-A"}},
                "td_names": {"約束された勝利の剣": {"CN": "誓约胜利之剑"}},
                "skill_names": {"魔力放出": {"CN": "魔力放出"}},
                "skill_detail": {
                    "自身のNPを30%チャージした状態でバトルを開始する": {"CN": "自身以NP已达30%的状态开始战斗"},
                    "自身のNPを50%チャージした状態でバトルを開始する[最大解放]": {"CN": "自身以NP已达50%的状态开始战斗[最大解放]"},
                },
            },
        )
        _write(
            root,
            "mappingPatch.json",
            {"item_names": {"聖晶石": {"CN": "圣晶石（补丁）"}}},
        )
        _write(
            root,
            "servants.1.json",
            [
                {
                    "id": 100100,
                    "collectionNo": 2,
                    "name": "アルトリア",
                    "classId": 1,
                    "rarity": 5,
                    "cost": 16,
                    "lvMax": 90,
                    "atkMax": 11221,
                    "hpMax": 15150,
                    "cards": ["1", "2", "3"],
                    "extraAssets": {
                        "faces": {"ascension": {"1": "https://example.test/f_1001000.png"}}
                    },
                    "profile": {"illustrator": "武内崇", "cv": "川澄綾子"},
                    "skills": [{"id": 1001}],
                    "noblePhantasms": [{"id": 2001}],
                }
            ],
        )
        _write(
            root,
            "baseSkills.json",
            [
                {"id": 1001, "name": "魔力放出"},
                {
                    "id": 990001,
                    "name": "頑強",
                    "unmodifiedDetail": "自身のNPを30%チャージした状態でバトルを開始する",
                },
                {
                    "id": 990002,
                    "name": "頑強",
                    "unmodifiedDetail": "自身のNPを50%チャージした状態でバトルを開始する[最大解放]",
                },
            ],
        )
        _write(
            root,
            "baseTds.json",
            [{"id": 2001, "name": "約束された勝利の剣"}],
        )
        _write(
            root,
            "craftEssences.1.json",
            [
                {
                    "id": 9400010,
                    "collectionNo": 1,
                    "name": "頑強",
                    "rarity": 5,
                    "cost": 12,
                    "atkMax": 2000,
                    "hpMax": 0,
                    "profile": {"illustrator": "画师A"},
                    "skills": [
                        {"id": 990001, "strengthStatus": 1},
                        {"id": 990002, "strengthStatus": 99, "condLimitCount": 4},
                    ],
                    "extraAssets": {
                        "equipFace": {"equip": {"9400010": "https://example.test/f_94000100.png"}}
                    },
                }
            ],
        )
        _write(
            root,
            "wiki.craftEssences.1.json",
            [{"collectionNo": 1, "profile": {"CN": "坚固的存在。"}}],
        )
        _write(
            root,
            "commandCodes.json",
            [
                {
                    "id": 8400010,
                    "collectionNo": 1,
                    "name": "コード：モータル",
                    "rarity": 1,
                    "illustrator": "秋田犬",
                    "comment": "結び目",
                    "extraAssets": {
                        "faces": {"cc": {"8400010": "https://example.test/c_8400010.png"}}
                    },
                }
            ],
        )
        _write(
            root,
            "items.json",
            [
                {
                    "id": 2,
                    "name": "聖晶石",
                    "type": "eventItem",
                    "detail": "聖なる石",
                    "icon": "https://example.test/6.png",
                }
            ],
        )
        _write(
            root,
            "mysticCodes.json",
            [
                {
                    "id": 1,
                    "name": "魔術礼装･カルデア",
                    "shortName": "カルデア",
                    "detail": "魔術礼装",
                    "maxLv": 10,
                    "skills": [{"id": 1001}],
                    "extraAssets": {
                        "item": {"male": "https://example.test/masterequip00001.png"}
                    },
                }
            ],
        )
        _write(
            root,
            "wars.1.json",
            [
                {
                    "id": 100,
                    "name": "特異点F",
                    "banner": "https://example.test/banner.png",
                    "spots": [{"id": 10001, "name": "未確認座標Ｘ－Ａ"}],
                }
            ],
        )
        _write(
            root,
            "questPhases.1.json",
            [
                {
                    "id": 93000001,
                    "name": "屋敷跡",
                    "type": "free",
                    "consume": 20,
                    "warId": 100,
                    "spotId": 10001,
                    "exp": 100,
                    "bond": 25,
                    "gifts": [{"objectId": 2, "num": 1}],
                    "drops": [{"objectId": 2}],
                    "giftIcon": "https://example.test/6.png",
                }
            ],
        )
        _write(root, "version.json", {"utc": "2026-11-22T15:06:54"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_build_counts_and_chinese_names(self):
        atlas = build_atlas(self.root)
        self.assertEqual(
            atlas.counts(),
            {
                "servant": 1,
                "craft_essence": 1,
                "command_code": 1,
                "item": 1,
                "mystic_code": 1,
                "quest": 1,
            },
        )
        servant = atlas.entries("servant")[0]
        self.assertEqual(servant.display_name, "阿尔托莉雅")
        self.assertIn("魔力放出", dict(servant.fields)["技能"])
        self.assertIn("誓约胜利之剑", dict(servant.fields)["宝具"])
        self.assertTrue(servant.image.startswith("https://"))

        ce = atlas.entries("craft_essence")[0]
        self.assertEqual(ce.display_name, "顽强")
        self.assertEqual(dict(ce.fields)["技能效果"], "自身以NP已达30%的状态开始战斗")
        self.assertEqual(dict(ce.fields)["最大解放"], "自身以NP已达50%的状态开始战斗")

        item = atlas.entries("item")[0]
        self.assertEqual(item.display_name, "圣晶石（补丁）")
        self.assertEqual(item.tags, ("活动道具",))
        quest = atlas.entries("quest")[0]
        self.assertEqual(quest.subtitle, "自由关卡 · 未确认坐标X-A")
        self.assertIn("圣晶石（补丁）×1", dict(quest.fields)["首通奖励"])
        self.assertEqual(quest.image, "https://example.test/banner.png")

    def test_search_filter_and_roundtrip(self):
        atlas = build_atlas(self.root)
        self.assertEqual(len(atlas.filter("servant", "阿尔托莉雅")), 1)
        self.assertEqual(atlas.facets("servant"), ["Saber"])
        self.assertEqual(atlas.rarities("servant"), [5])
        self.assertEqual(atlas.filter("servant", "", "Saber", 5)[0].entry_id, 100100)
        self.assertEqual(atlas.filter("servant", "", "Caster"), [])

        payload = atlas.to_payload()
        self.assertEqual(payload["meta"]["schema_version"], 1)
        restored = AtlasIndex.from_payload(payload)
        self.assertEqual(restored.counts(), atlas.counts())
        self.assertEqual(atlas_checksum(payload), atlas_checksum(restored.to_payload()))

    def test_schema_and_invalid_entries(self):
        with self.assertRaises(ValueError):
            AtlasIndex.from_payload({"schema_version": 99, "entries": {}})
        entry = AtlasEntry.from_dict(
            "servant",
            {"id": 0, "name": "bad", "fields": [{"label": "", "value": "x"}]},
        )
        restored = AtlasIndex.from_payload(
            {"schema_version": 1, "entries": {"servant": [entry.to_dict()]}}
        )
        self.assertEqual(len(restored), 0)


if __name__ == "__main__":
    unittest.main()
