"""宝具范围表与 3T 编队校验。

**用户纠正**（2026-11-14）：「狂阶武藏是群体宝具，关于宝具的信息，
你可以从从者资料库里找找有没有相关描述」。

这条纠正推翻了一个错误假设：**宝具的「种类」字段不能用来判断攻击范围**。

| 从者 | 宝具 | type（种类） | effectFlags（真实范围） |
| --- | --- | --- | --- |
| 狂阶武藏 703600 | 魔剣破り、承る！ | 対人宝具 | attackEnemyAll（全体） |
| 剑阶武藏 101700 | 六道五輪・倶利伽羅天象 | 対人宝具 | attackEnemyOne（单体） |

两个都写「対人宝具」，但一个是全体一个是单体。表是从 `effectFlags` 生成的。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from agent.battle.np_types import (
    NP_AOE,
    NP_ASSIST,
    NP_SINGLE,
    NP_UNKNOWN,
    NpTypeTable,
    check_3t_team,
    get_np_type_table,
    reset_np_type_table,
)

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "assets" / "resource" / "base" / "np_types.json"


class TestNpTypeTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = NpTypeTable(MANIFEST)

    def test_table_is_shipped_and_populated(self):
        """表要随仓库分发（运行时不依赖 chaldea 目录）。"""
        self.assertTrue(MANIFEST.is_file(), f"缺 {MANIFEST}；跑 tools/build_np_types.py")
        self.assertGreater(len(self.table), 400, "从者数太少，表可能生成不完整")

    def test_berserker_musashi_is_aoe(self):
        """用户点名的例子：狂阶武藏是**群体**宝具（种类写「対人」但 effectFlags 是全体）。"""
        self.assertEqual(self.table.np_type(703600), NP_AOE)
        self.assertIn("破", self.table.np_name(703600))

    def test_saber_musashi_is_single(self):
        """同名从者的另一种形态是单体——证明不能按名字/种类判，必须按 ID + effectFlags。"""
        self.assertEqual(self.table.np_type(101700), NP_SINGLE)

    def test_merlin_is_assist(self):
        """梅林：辅助宝具，没有伤害（用户上一轮指出的）。"""
        self.assertEqual(self.table.np_type(500800), NP_ASSIST)
        self.assertTrue(self.table.is_assist(500800))

    def test_morgan_is_aoe(self):
        self.assertEqual(self.table.np_type(704000), NP_AOE)

    def test_unknown_id_is_unknown(self):
        self.assertEqual(self.table.np_type("999999"), NP_UNKNOWN)
        self.assertEqual(self.table.np_type(""), NP_UNKNOWN)

    def test_missing_file_degrades_gracefully(self):
        """表缺失时不能崩——全部按 unknown，决策层会当伤害宝具处理。"""
        t = NpTypeTable(Path("/tmp/definitely-not-here.json"))
        self.assertEqual(len(t), 0)
        self.assertEqual(t.np_type(703600), NP_UNKNOWN)

    def test_singleton_reuses_table(self):
        reset_np_type_table()
        a = get_np_type_table()
        b = get_np_type_table()
        self.assertIs(a, b)
        reset_np_type_table()


class TestCheck3TTeam(unittest.TestCase):
    """3T 速刷要求三人都是全体伤害宝具（用户明确过的硬前提）。"""

    @classmethod
    def setUpClass(cls):
        cls.table = NpTypeTable(MANIFEST)

    def _check(self, ids):
        return check_3t_team(ids, table=self.table)

    def test_all_aoe_passes(self):
        ok, problems = self._check([703600, 704000, 703600])
        self.assertTrue(ok, problems)
        self.assertEqual(problems, [])

    def test_assist_reported(self):
        ok, problems = self._check([703600, 704000, 500800])
        self.assertFalse(ok)
        self.assertTrue(any("辅助" in p for p in problems), problems)

    def test_single_reported(self):
        ok, problems = self._check([101700, 704000, 703600])
        self.assertFalse(ok)
        self.assertTrue(any("单体" in p for p in problems), problems)

    def test_unknown_is_not_a_problem(self):
        """查不到 ≠ 打不了：新从者/联动角色不该被一律拦下。"""
        ok, problems = self._check([703600, 704000, 999999])
        self.assertTrue(ok, problems)

    def test_wrong_team_size(self):
        ok, problems = self._check([703600, 704000])
        self.assertFalse(ok)
        self.assertTrue(any("3 名" in p for p in problems), problems)


class TestSkillConfigPriority(unittest.TestCase):
    """`np_type_of` 的优先级：用户配置 > 数据表 > unknown。"""

    def setUp(self):
        import tempfile

        self._tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self._path = Path(self._tmp.name)
        self._tmp.close()
        self._path.unlink(missing_ok=True)

    def tearDown(self):
        self._path.unlink(missing_ok=True)

    def test_reads_from_table_by_default(self):
        from agent.battle.skill_config import SkillConfigStore

        store = SkillConfigStore(self._path)
        self.assertEqual(store.np_type_of(703600), NP_AOE, "没配置时应查表")
        self.assertEqual(store.np_type_of(500800), NP_ASSIST)

    def test_user_config_overrides_table(self):
        from agent.battle.skill_config import SkillConfigStore

        store = SkillConfigStore(self._path)
        store.set_np_type(703600, NP_SINGLE)
        self.assertEqual(store.np_type_of(703600), NP_SINGLE, "用户配置优先于表")

    def test_legacy_attack_value_maps_to_unknown(self):
        """旧配置写的 `attack` 语义模糊，归到 unknown（= 回落到表）。"""
        from agent.battle.skill_config import SkillConfigStore

        store = SkillConfigStore(self._path)
        store.set_np_type(703600, "attack")
        self.assertEqual(store.np_type_of(703600), NP_AOE, "unknown 会回落到数据表")

    def test_schema_roundtrip_keeps_np_type(self):
        from agent.battle.skill_config import SkillConfigStore

        store = SkillConfigStore(self._path)
        store.set_np_type(500800, NP_ASSIST)
        store.save()
        again = SkillConfigStore(self._path)
        self.assertEqual(again.np_type_of(500800), NP_ASSIST)


class TestTableIsFresh(unittest.TestCase):
    def test_counts_are_sane(self):
        """三类的数量都不该是 0——否则说明 effectFlags 的映射写错了。"""
        d = json.loads(MANIFEST.read_text(encoding="utf-8"))
        counts = d.get("counts") or {}
        for kind in (NP_AOE, NP_SINGLE, NP_ASSIST):
            self.assertGreater(counts.get(kind, 0), 50, f"{kind} 数量异常: {counts}")


if __name__ == "__main__":
    unittest.main()
