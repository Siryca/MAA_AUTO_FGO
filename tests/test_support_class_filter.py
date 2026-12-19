"""助战选择：先按指定从者切换职阶筛选列表，再找指定好友的指定从者。

2026-12-19 实机问题：每日任务指定助战 = 阿尔托莉雅·卡斯特（Berserker, 704700）+
好友 炒肉师傅看见了光明；助战选择页停留在上次的职阶筛选列表（骑阶），
旧逻辑从不点顶部职阶筛选按钮，翻 13 屏找不到目标，兜底错选了骑阶欧罗巴。
"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


class TestClassFilterGeometry(unittest.TestCase):
    def test_common_classes_have_own_buttons(self):
        from agent.flow.support_select import CLASS_FILTER_CENTERS, class_filter_point

        expected = {
            "Saber": (160, 128),
            "Archer": (228, 128),
            "Lancer": (295, 128),
            "Rider": (362, 128),
            "Caster": (430, 128),
            "Assassin": (498, 128),
            "Berserker": (565, 128),
        }
        self.assertEqual(CLASS_FILTER_CENTERS, expected)
        for name, point in expected.items():
            self.assertEqual(class_filter_point(name), point)

    def test_extra_classes_share_extra_button(self):
        from agent.flow.support_select import CLASS_FILTER_EXTRA_POINT, class_filter_point

        for name in (
            "Shielder",
            "Ruler",
            "Avenger",
            "AlterEgo",
            "MoonCancer",
            "Foreigner",
            "Pretender",
            "Beast",
        ):
            self.assertEqual(class_filter_point(name), CLASS_FILTER_EXTRA_POINT, name)
        # 别名（旧写法）也能归一
        self.assertEqual(class_filter_point("alterego"), CLASS_FILTER_EXTRA_POINT)

    def test_unknown_or_empty_returns_none(self):
        from agent.flow.support_select import class_filter_point

        self.assertIsNone(class_filter_point(""))
        self.assertIsNone(class_filter_point(None))
        self.assertIsNone(class_filter_point("UnknownClass"))

    def test_coordinates_land_on_filter_buttons_in_real_fixture(self):
        """坐标必须落在 2026-12-19 实机助战帧顶部那排职阶按钮上（亮色菱形）。"""
        import cv2
        import numpy as np

        from agent.flow.support_select import CLASS_FILTER_CENTERS, CLASS_FILTER_EXTRA_POINT

        path = ROOT / "tests" / "fixtures" / "captures" / "support" / "01_list.png"
        img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(img)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        for name, (cx, cy) in {
            **CLASS_FILTER_CENTERS,
            "EXTRA": CLASS_FILTER_EXTRA_POINT,
        }.items():
            patch = gray[cy - 30 : cy + 30, cx - 30 : cx + 30]
            bright = int((patch > 150).sum())
            self.assertGreater(bright, 250, f"{name} 按钮中心 {cx, cy} 不在亮色图标上")


class TestCandidateClass(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from agent.data.servant_index import load_index

        cls.index = load_index()
        if cls.index is None:
            raise unittest.SkipTest("没有从者索引")

    def test_prefers_explicit_class_name(self):
        from agent.flow.support_select import SupportCandidate, candidate_class

        self.assertEqual(
            candidate_class(SupportCandidate(class_name="Caster"), self.index),
            "Caster",
        )
        # 显式 class_name 优先于 ID 推导
        self.assertEqual(
            candidate_class(
                SupportCandidate(class_name="Caster", servant_ids=("704700",)),
                self.index,
            ),
            "Caster",
        )

    def test_derives_class_from_servant_id(self):
        """同名不同职阶的 Castoria 必须靠 ID 区分（704700=Berserker, 504500=Caster）。"""
        from agent.flow.support_select import SupportCandidate, candidate_class

        self.assertEqual(
            candidate_class(SupportCandidate(servant_ids=("704700",)), self.index),
            "Berserker",
        )
        self.assertEqual(
            candidate_class(SupportCandidate(servant_ids=("504500",)), self.index),
            "Caster",
        )

    def test_derives_class_from_unique_name(self):
        from agent.flow.support_select import SupportCandidate, candidate_class

        self.assertEqual(
            candidate_class(SupportCandidate(servant="摩根"), self.index), "Berserker"
        )

    def test_ambiguous_name_without_id_returns_none(self):
        """同名多职阶且没有 ID：不猜，返回 None（保持当前筛选列表）。"""
        from agent.flow.support_select import SupportCandidate, candidate_class

        self.assertIsNone(
            candidate_class(SupportCandidate(servant="阿尔托莉雅·卡斯特"), self.index)
        )
        self.assertIsNone(
            candidate_class(SupportCandidate(servant="不存在的从者"), self.index)
        )

    def test_daily_task_candidate_resolves_to_berserker(self):
        """每日任务指定助战（从者 704700 + 好友）→ 应切换到 Berserker 职阶列表。"""
        from agent.custom.select_support import _candidate_from_dict, _target_class
        from agent.flow.task_support import build_support_candidates

        items = build_support_candidates(
            servant="阿尔托莉雅·卡斯特",
            servant_ids=("704700",),
            friend="炒肉师傅看见了光明",
        )
        cands = [_candidate_from_dict(item) for item in items]
        self.assertEqual(_target_class(cands, self.index), "Berserker")
        self.assertEqual(cands[0].player, "炒肉师傅看见了光明")


class TestApplyClassFilter(unittest.TestCase):
    def test_clicks_class_button_before_scanning(self):
        from agent.custom.select_support import _apply_class_filter

        events = []

        def click(x, y):
            events.append(("click", x, y))
            return True

        def sleep(seconds):
            events.append(("sleep", seconds))

        switched, point = _apply_class_filter(
            "Berserker", click, lambda: object(), sleep
        )
        self.assertTrue(switched)
        self.assertEqual(point, (565, 128))
        self.assertEqual(events[0], ("click", 565, 128), "必须先点职阶筛选按钮")

    def test_unknown_class_does_not_click(self):
        from agent.custom.select_support import _apply_class_filter

        clicks = []
        switched, point = _apply_class_filter(
            "Unknown", lambda x, y: clicks.append((x, y)) or True, lambda: object(), lambda _s: None
        )
        self.assertFalse(switched)
        self.assertIsNone(point)
        self.assertEqual(clicks, [])

    def test_click_failure_is_reported(self):
        from agent.custom.select_support import _apply_class_filter

        switched, point = _apply_class_filter(
            "Berserker", lambda x, y: False, lambda: object(), lambda _s: None
        )
        self.assertFalse(switched)
        self.assertEqual(point, (565, 128))


class TestLongListCoverage(unittest.TestCase):
    def test_scroll_budget_covers_full_class_list(self):
        """职阶筛选后列表可能很长（实测狂阶约 20 屏），滚动上限不能只有 12 屏。"""
        from agent.custom.select_support import _DEFAULT_MAX_TURNS, _MAX_SCROLLS

        self.assertGreaterEqual(_MAX_SCROLLS, 60)
        self.assertGreater(_DEFAULT_MAX_TURNS, _MAX_SCROLLS)


class TestPickSpecifiedFriendServant(unittest.TestCase):
    def test_picks_specified_friends_servant_in_class_list(self):
        """切到狂阶列表后，候选（从者 ID + 好友名）要选中该好友的阿尔托莉雅·卡斯特。"""
        from agent.flow.support_select import (
            SupportCandidate,
            SupportEntry,
            pick_support,
        )

        entries = [
            SupportEntry(
                row_y=300,
                servant_text="阿尔托莉雅·卡斯特",
                servant_name="阿尔托莉雅卡斯特",
                servant_ids=("504500", "704700"),
                class_name="Berserker",
                player_name="别的御主",
                is_guest=False,
            ),
            SupportEntry(
                row_y=500,
                servant_text="阿尔托莉雅·卡斯特",
                servant_name="阿尔托莉雅卡斯特",
                servant_ids=("504500", "704700"),
                class_name="Berserker",
                player_name="炒肉师傅看见了光明",
                is_guest=False,
            ),
        ]
        cand = SupportCandidate(
            servant="阿尔托莉雅·卡斯特",
            servant_ids=("704700",),
            player="炒肉师傅看见了光明",
            group="指定助战",
        )
        picked = pick_support(entries, [cand])
        self.assertIsNotNone(picked)
        entry, _ = picked
        self.assertEqual(entry.row_y, 500)
        self.assertEqual(entry.player_name, "炒肉师傅看见了光明")

    def test_friend_name_with_decoration_still_matches(self):
        from agent.flow.support_select import (
            SupportCandidate,
            SupportEntry,
            pick_support,
        )

        entry = SupportEntry(
            row_y=480,
            servant_name="阿尔托莉雅卡斯特",
            servant_ids=("504500", "704700"),
            player_name="🌙炒肉师傅看见了光明✨",
        )
        cand = SupportCandidate(
            servant_ids=("704700",), player="炒肉师傅看见了光明"
        )
        picked = pick_support([entry], [cand])
        self.assertIsNotNone(picked)


if __name__ == "__main__":
    unittest.main()