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

    def test_refresh_budget_is_three_retries(self):
        """整列找不到时最多刷新 3 次再兜底；主循环上限要覆盖全部重扫。"""
        from agent.custom.select_support import (
            _DEFAULT_MAX_TURNS,
            _MAX_LIST_REFRESHES,
            _MAX_SCROLLS,
        )

        self.assertEqual(_MAX_LIST_REFRESHES, 3)
        self.assertGreaterEqual(
            _DEFAULT_MAX_TURNS, _MAX_SCROLLS * (1 + _MAX_LIST_REFRESHES)
        )


class TestRefreshButton(unittest.TestCase):
    def test_refresh_point_lands_on_refresh_button_in_fixtures(self):
        """「列表更新」按钮坐标 (930,130) 要落在真实助战帧顶栏的蓝色按钮上。"""
        import cv2
        import numpy as np

        from agent.flow.support_select import SUPPORT_REFRESH_POINT

        cx, cy = SUPPORT_REFRESH_POINT
        self.assertEqual(SUPPORT_REFRESH_POINT, (930, 130))
        for name in ("01_list.png", "02_list.png", "03_list.png"):
            path = (
                ROOT / "tests" / "fixtures" / "captures" / "support" / name
            )
            img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            # 按钮中心 60×36 内应有大量高饱和蓝色像素（按钮底色）与白色文字
            patch_hsv = hsv[cy - 18 : cy + 18, cx - 30 : cx + 30]
            blue = cv2.inRange(patch_hsv, (90, 80, 90), (125, 255, 255))
            self.assertGreater(int((blue > 0).sum()), 300, f"{name} 未落在列表更新按钮上")
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            white = int((gray[cy - 18 : cy + 18, cx - 30 : cx + 30] > 170).sum())
            self.assertGreater(white, 60, f"{name} 按钮文字应包含白色「列表更新」")

    def test_refresh_clicks_button_and_confirms(self):
        """无 OCR 校验时也要点「列表更新」→ 弹窗「是」→ 等刷新。"""
        from agent.custom.select_support import _refresh_support_list
        from agent.flow.support_select import (
            SUPPORT_REFRESH_CONFIRM_POINT,
            SUPPORT_REFRESH_POINT,
        )

        events = []

        def click(x, y):
            events.append(("click", x, y))
            return True

        with mock.patch(
            "agent.custom.select_support._settle_frame", return_value=None
        ):
            ok = _refresh_support_list(
                click, lambda: object(), lambda s: events.append(("sleep", s))
            )
        self.assertTrue(ok)
        self.assertEqual(events[0], ("click", *SUPPORT_REFRESH_POINT))
        self.assertIn(("click", *SUPPORT_REFRESH_CONFIRM_POINT), events)
        self.assertLess(
            events.index(("click", *SUPPORT_REFRESH_POINT)),
            events.index(("click", *SUPPORT_REFRESH_CONFIRM_POINT)),
        )
        self.assertIn(("sleep", 0.9), events)

    def test_refresh_requires_dialog_confirmation_with_ocr(self):
        """传了 OCR：确认框标题必须被识别到才点「是」；识别不到就放弃（不盲点）。"""
        from agent.custom.select_support import _refresh_support_list
        from agent.flow.support_select import (
            SUPPORT_REFRESH_CONFIRM_POINT,
            SUPPORT_REFRESH_POINT,
        )

        class FakeOcr:
            def __init__(self, text):
                self.text = text

            def with_frame(self, frame):
                return lambda roi: self.text

        clicks = []
        with mock.patch(
            "agent.custom.select_support._settle_frame", return_value=None
        ):
            ok = _refresh_support_list(
                lambda x, y: clicks.append((x, y)) or True,
                lambda: object(),
                lambda _s: None,
                ocr=FakeOcr("列表更新"),
            )
        self.assertTrue(ok)
        self.assertEqual(clicks, [SUPPORT_REFRESH_POINT, SUPPORT_REFRESH_CONFIRM_POINT])

        clicks.clear()
        with mock.patch(
            "agent.custom.select_support._settle_frame", return_value=None
        ):
            ok = _refresh_support_list(
                lambda x, y: clicks.append((x, y)) or True,
                lambda: object(),
                lambda _s: None,
                ocr=FakeOcr(""),
            )
        self.assertFalse(ok, "没看到确认弹窗时不能盲点「是」")
        self.assertEqual(clicks, [SUPPORT_REFRESH_POINT])

    def test_refresh_click_failure_reported(self):
        from agent.custom.select_support import _refresh_support_list

        with mock.patch(
            "agent.custom.select_support._settle_frame", return_value=None
        ):
            self.assertFalse(
                _refresh_support_list(
                    lambda x, y: False, lambda: object(), lambda _s: None
                )
            )

    def test_confirm_point_lands_on_yes_button_in_fixture(self):
        """确认框「是」按钮坐标要落在实机弹窗帧右下角的白色按钮中心。"""
        import cv2
        import numpy as np

        from agent.flow.support_select import SUPPORT_REFRESH_CONFIRM_POINT

        path = (
            ROOT / "tests" / "fixtures" / "captures" / "support" / "06_refresh_confirm.png"
        )
        img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(img)
        cx, cy = SUPPORT_REFRESH_CONFIRM_POINT
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        # 按钮内部应为白色/浅灰底（含黑字「是」），中心区域整体明亮
        patch = gray[cy - 20 : cy + 20, cx - 60 : cx + 60]
        self.assertGreater(float(patch.mean()), 170.0)
        # 左边的「否」按钮中心不应落在同一位置
        self.assertLess(float(gray[cy - 20 : cy + 20, 440 - 40 : 440 + 40].mean()), 230.0)
        # 坐标在右半侧
        self.assertGreater(cx, 640)


class TestRefreshRetries(unittest.TestCase):
    """整列找不到指定助战时：刷新列表重找最多 3 次，仍找不到才走兜底。"""

    @classmethod
    def setUpClass(cls):
        from agent.data.servant_index import load_index

        cls.index = load_index()
        if cls.index is None:
            raise unittest.SkipTest("没有从者索引")

    def _run(self, entries_factory):
        import json
        from types import SimpleNamespace

        from agent.custom import context as actx
        from agent.custom.select_support import SelectSupportAction
        from agent.flow.support_select import SupportEntry

        clicks: list[tuple[int, int]] = []
        swipes: list[tuple] = []
        refresh_clicks: list[tuple[int, int]] = []
        frame = object()

        def click(x, y):
            clicks.append((x, y))
            if (x, y) == (930, 130):
                refresh_clicks.append((x, y))
            return True

        def screencap():
            return frame

        def swipe(*args, **kwargs):
            swipes.append(args)

        entries = [
            SupportEntry(
                row_y=300,
                servant_name="摩根",
                treasure_name="业已无法抵达的理想乡",
                servant_ids=("704000",),
                player_name="别的御主",
                class_name="Berserker",
            )
        ]

        class FakeHit:
            matched = False

        class FakeOcr:
            def with_frame(self, frame):
                return lambda roi: "列表更新"

        class FakeLibrary:
            def match(self, *args, **kwargs):
                return FakeHit()

        slot = SimpleNamespace(
            slot_index=2,
            class_name="Berserker",
            class_score=0.99,
            mark_score=0.99,
            describe=lambda: "助战位=第3格 职阶=Berserker",
        )

        actx.set_task_support_candidates(
            [
                {
                    "servant": "阿尔托莉雅·卡斯特",
                    "servant_ids": ["704700"],
                    "player": "炒肉师傅看见了光明",
                    "group": "指定助战",
                    "label": "指定助战",
                }
            ]
        )
        try:
            with (
                mock.patch("agent.custom.page_gate.enter_page", return_value=None),
                mock.patch.object(actx, "clear_support_hint", lambda: None),
                mock.patch.object(actx, "set_support_hint", lambda *a, **k: None),
                mock.patch.object(actx, "controller_adapters", lambda c: (screencap, click)),
                mock.patch.object(actx, "get_templates", lambda: FakeLibrary()),
                mock.patch.object(actx, "get_index", lambda: self.index),
                mock.patch.object(actx, "get_ce_library", lambda: None),
                mock.patch.object(actx, "swipe_adapter", lambda c: swipe),
                mock.patch(
                    "agent.battle.support_config.SupportConfigStore.load",
                    return_value=SimpleNamespace(),
                ),
                mock.patch(
                    "agent.battle.support_config.candidate_dicts", return_value=[]
                ),
                mock.patch("agent.vision.ocr.MaaFWOcr", lambda c: FakeOcr()),
                mock.patch(
                    "agent.flow.support_select.load_servant_vocabulary",
                    return_value=object(),
                ),
                mock.patch(
                    "agent.flow.support_select.load_treasure_vocabulary",
                    return_value=object(),
                ),
                mock.patch(
                    "agent.flow.support_select.read_entries",
                    side_effect=lambda *a, **k: entries_factory(entries),
                ),
                mock.patch(
                    "agent.flow.support_select.servant_name_point",
                    return_value=(375, 300),
                ),
                mock.patch(
                    "agent.vision.support_slot.is_formation_page", return_value=True
                ),
                mock.patch(
                    "agent.vision.support_slot.find_support_slot", return_value=slot
                ),
                mock.patch(
                    "agent.custom.select_support._settle_frame", return_value=None
                ),
                mock.patch("time.sleep", lambda _s: None),
            ):
                argv = SimpleNamespace(
                    custom_action_param=json.dumps(
                        {"candidates": [{"source": "any"}]}
                    )
                )
                ok = SelectSupportAction().run(SimpleNamespace(), argv)
        finally:
            actx.clear_task_support_candidates()
        return ok, clicks, swipes, refresh_clicks

    def test_refreshes_three_times_then_falls_back(self):
        """列表里始终没有目标：刷新 3 次后才点兜底候选（任意）并完成选择。"""

        def entries_factory(same_entries):
            # 每次读取都返回同一屏条目 → 第 2 次读即触发「条目重复、已到底」
            return list(same_entries)

        ok, clicks, swipes, refresh_clicks = self._run(entries_factory)
        self.assertTrue(ok, "刷新 3 次后应改用兜底候选并选中")
        self.assertEqual(len(refresh_clicks), 3, "应点 3 次「列表更新」再兜底")
        self.assertEqual(clicks[:1], [(565, 128)], "先点狂阶职阶筛选按钮")
        self.assertEqual(
            clicks[1:-1],
            [(930, 130), (838, 565)] * 3,
            "随后 3 次「列表更新 + 确认是」，再走兜底",
        )
        self.assertEqual(clicks[-1], (375, 300), "最后点兜底候选的从者名")
        self.assertGreaterEqual(len(swipes), 4, "每次重扫都应从第一屏开始向下滚")

    def test_finds_target_after_refresh_without_fallback(self):
        """第一遍没刷出来，刷新后出现目标 → 直接选中指定好友的指定从者。"""
        from agent.flow.support_select import SupportEntry

        calls = {"n": 0}
        target = SupportEntry(
            row_y=497,
            servant_name="阿尔托莉雅卡斯特",
            treasure_name="承继宿愿希望之剑",
            servant_ids=("504500", "704700"),
            player_name="炒肉师傅看见了光明",
            class_name="Berserker",
        )

        def entries_factory(other_entries):
            calls["n"] += 1
            # 第 1 遍（刷新前）首屏只有别的从者；刷新后（第 2 遍）首屏出现目标
            if calls["n"] <= 2:
                return list(other_entries)
            return [target]

        ok, clicks, _swipes, refresh_clicks = self._run(entries_factory)
        self.assertTrue(ok)
        self.assertEqual(len(refresh_clicks), 1, "刷新一次找到就不再刷新")
        self.assertEqual(clicks[-1], (375, 300))
        self.assertNotIn((375, 300), clicks[:1])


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