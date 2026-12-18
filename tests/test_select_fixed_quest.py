"""量子本固定关卡选择：按关键词找「打开宝物库之门 极级」+ AP 不足先补体力。

2026-12-17 实机帧（1280×720 归一）里的 OCR 行：
    ("打开宝物库之门 极级", (800, 184, 230, 24))
测试用同一几何；不依赖 gitignored 的 captures 目录。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]

QUEST_ROW = ("打开宝物库之门 极级", (800, 184, 230, 24))
OTHER_ROWS = [
    ("每日替换 搜集种火<剑·骑篇>初级", (781, 133, 295, 17)),
    ("消耗", (782, 202, 35, 19)),
    ("AP 40", (783, 226, 62, 30)),
]
AP_OK = [("行动力50/140", (0, 0, 10, 10))]
AP_LOW = [("行动力20/140", (0, 0, 10, 10))]


def _frame(fill: float) -> np.ndarray:
    """假帧：不同 fill 的灰度平均差 > 2.0，代表列表滚动了。"""
    return np.full((8, 8, 3), fill, dtype=np.uint8)


class TestFindQuest(unittest.TestCase):
    def test_single_line_hit_and_click_point(self):
        from agent.flow.select_fixed_quest import find_quest

        hit = find_quest([OTHER_ROWS[0], QUEST_ROW, OTHER_ROWS[1]])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.text, "打开宝物库之门 极级")
        x, y = hit.click_point
        self.assertEqual(x, 915)
        self.assertEqual(y, 230)

    def test_click_x_is_clamped_into_list_column(self):
        from agent.flow.select_fixed_quest import find_quest

        hit = find_quest([("打开宝物库之门 极级", (700, 184, 120, 24))])
        self.assertEqual(hit.click_point[0], 760)  # 700+60=760
        hit2 = find_quest([("打开宝物库之门 极级", (1020, 184, 120, 24))])
        self.assertEqual(hit2.click_point[0], 1080)

    def test_two_adjacent_segments_are_joined(self):
        from agent.flow.select_fixed_quest import find_quest

        items = [
            ("每日替换 搜集种火<剑·骑篇>初级", (781, 133, 295, 17)),
            ("打开宝物库之门", (800, 184, 170, 24)),
            ("极级", (990, 188, 40, 20)),
        ]
        hit = find_quest(items)
        self.assertIsNotNone(hit)
        self.assertIn("宝物库", hit.text)
        self.assertIn("极级", hit.text)
        self.assertTrue(800 <= hit.click_point[0] <= 1080)

    def test_two_segments_far_apart_do_not_join(self):
        from agent.flow.select_fixed_quest import find_quest

        items = [("打开宝物库之门", (800, 184, 170, 24)), ("极级", (990, 330, 40, 20))]
        self.assertIsNone(find_quest(items))

    def test_segments_left_of_list_column_are_ignored(self):
        from agent.flow.select_fixed_quest import find_quest

        items = [("打开宝物库之门", (200, 184, 170, 24)), ("极级", (400, 188, 40, 20))]
        self.assertIsNone(find_quest(items))

    def test_no_hit_and_empty_keywords(self):
        from agent.flow.select_fixed_quest import find_quest

        self.assertIsNone(find_quest(OTHER_ROWS))
        self.assertIsNone(find_quest([QUEST_ROW], keywords=()))
        # 关键词只要缺一个就不算命中
        self.assertIsNone(find_quest([("打开宝物库之门 初级", (800, 184, 230, 24))]))

    def test_multiple_hits_take_topmost(self):
        from agent.flow.select_fixed_quest import find_quest

        hit = find_quest(
            [
                ("打开宝物库之门 极级", (800, 330, 230, 24)),
                ("打开宝物库之门 极级", (800, 184, 230, 24)),
            ]
        )
        self.assertEqual(hit.click_point[1], 230)


class TestSelectFixedQuest(unittest.TestCase):
    def _nav(self, frames, list_items, ap_items, *, refill=None, swipe=None, clicks=None, swipes=None):
        """构造 SelectFixedQuest 的测试桩。

        ``ap_items`` 可以是 list（所有次读 AP 都返回它）或 callable(frame)；
        ``list_items`` 同理（用来模拟滚动后列表变化）。frames 是每次截屏
        依次返回的帧。
        """
        from agent.flow.select_daily import ROI_AP, ROI_AP_TIGHT
        from agent.flow.select_fixed_quest import SelectFixedQuest

        frames_iter = iter(frames)
        clicks = clicks if clicks is not None else []
        swipes = swipes if swipes is not None else []

        def screencap():
            return next(frames_iter, None)

        def click(x, y):
            clicks.append((x, y))
            return True

        def ocr(frame, roi):
            if roi == ROI_AP:
                return ap_items(frame) if callable(ap_items) else list(ap_items)
            if roi == ROI_AP_TIGHT:
                return []
            return list_items(frame) if callable(list_items) else list(list_items)

        def do_swipe(*args):
            swipes.append(args)
            return True

        nav = SelectFixedQuest(
            screencap,
            click,
            None,  # library 不参与固定关卡选择
            ocr,
            refill=refill,
            swipe=(do_swipe if swipe else None),
            sleep=lambda _s: None,
        )
        return nav, clicks, swipes

    def test_ap_enough_clicks_quest_directly(self):
        nav, clicks, _swipes = self._nav(
            [_frame(0)], [OTHER_ROWS[0], QUEST_ROW], AP_OK, refill=lambda _n: self.fail("不应补体力")
        )
        result = nav.run()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.ap, 50)
        self.assertEqual(clicks, [(915, 230)])
        self.assertEqual(result.point, (915, 230))

    def test_ap_low_refills_then_clicks(self):
        calls = []
        frames = [_frame(0), _frame(5)]
        ap_reads = iter(
            [
                [("行动力20/140", (0, 0, 10, 10))],
                [("行动力42/140", (0, 0, 10, 10))],
            ]
        )

        def refill(required):
            calls.append(required)
            return True

        nav, clicks, _swipes = self._nav(
            frames,
            [OTHER_ROWS[0], QUEST_ROW],
            lambda _f: next(ap_reads, []),
            refill=refill,
        )
        result = nav.run()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(calls, [40])
        self.assertEqual(result.ap, 42)
        self.assertEqual(clicks, [(915, 230)])

    def test_ap_low_refill_failure_does_not_click(self):
        nav, clicks, _swipes = self._nav(
            [_frame(0)], [OTHER_ROWS[0], QUEST_ROW], AP_LOW, refill=lambda _n: False
        )
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertIn("补体力失败", result.reason)
        self.assertEqual(clicks, [])

    def test_ap_low_without_refill_callback_fails(self):
        nav, clicks, _swipes = self._nav(
            [_frame(0)], [OTHER_ROWS[0], QUEST_ROW], AP_LOW, refill=None
        )
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertIn("未提供补体力", result.reason)
        self.assertEqual(clicks, [])

    def test_ap_unreadable_skips_refill_and_still_clicks(self):
        calls = []

        def refill(required):
            calls.append(required)
            return True

        nav, clicks, _swipes = self._nav(
            [_frame(0)], [OTHER_ROWS[0], QUEST_ROW], [], refill=refill
        )
        result = nav.run()
        self.assertTrue(result.ok, result.reason)
        self.assertIsNone(result.ap)
        self.assertEqual(calls, [])
        self.assertEqual(clicks, [(915, 230)])

    def test_scrolls_down_to_find_quest(self):
        # 第 1 屏没有；向下滚 1 次后出现
        seq = iter(
            [
                [OTHER_ROWS[0]],
                [OTHER_ROWS[2], QUEST_ROW],
            ]
        )
        nav, clicks, swipes = self._nav(
            [_frame(0), _frame(40)],
            lambda _f: next(seq),
            AP_OK,
            refill=None,
            swipe=True,
        )
        result = nav.run()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(len(swipes), 1)
        self.assertEqual(swipes[0], (1000, 600, 1000, 200, 400))
        self.assertEqual(clicks, [(915, 230)])

    def test_long_weekend_list_scrolls_past_old_8_screen_limit(self):
        """2026-12-19 周末实机：列表有几十行，旧上限 8 屏漏掉整个宝物库段。

        模拟 12 屏都没命中（超过旧上限 8）、第 13 屏才命中 → 必须能一路滚到。
        """
        frames = [_frame(i * 10) for i in range(13)]
        calls = {"n": 0}

        def list_items(_frame_obj):
            calls["n"] += 1
            if calls["n"] < 13:
                return [OTHER_ROWS[0]]
            return [OTHER_ROWS[2], QUEST_ROW]

        nav, clicks, swipes = self._nav(
            frames, list_items, AP_OK, refill=None, swipe=True
        )
        result = nav.run()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(len(swipes), 12)
        self.assertEqual(clicks, [(915, 230)])

    def test_reaches_bottom_then_scrolls_up(self):
        # 一直没找到；下滚到底（帧不变）后反向回顶，帧不变即停。
        nav, clicks, swipes = self._nav(
            [_frame(0), _frame(0)], [OTHER_ROWS[0]], AP_OK, refill=None, swipe=True
        )
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertIn("没有找到关卡行", result.reason)
        self.assertEqual(clicks, [])
        self.assertEqual(len(swipes), 2)
        self.assertEqual(swipes[0], (1000, 600, 1000, 200, 400))
        self.assertEqual(swipes[1], (1000, 200, 1000, 600, 400))

    def test_ocr_error_fails_closed_without_click(self):
        from agent.flow.select_fixed_quest import SelectFixedQuest

        clicks = []

        def screencap():
            return _frame(0)

        def ocr(frame, roi):
            raise RuntimeError("ocr boom")

        nav = SelectFixedQuest(
            screencap,
            lambda x, y: clicks.append((x, y)) or True,
            None,
            ocr,
            refill=None,
            swipe=None,
        )
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertEqual(clicks, [])
        self.assertIsNone(result.ap)

    def test_screencap_none_fails(self):
        nav, clicks, _swipes = self._nav([], [QUEST_ROW], AP_OK, swipe=True)
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertIn("截图失败", result.reason)
        self.assertEqual(clicks, [])

    def test_custom_keywords_and_ap_cost_override(self):
        calls = []

        def refill(required):
            calls.append(required)
            return False

        frames = iter([_frame(0), _frame(0)])
        list_items = [("打开宝物库之门 初级", (800, 184, 230, 24))]

        def ocr(frame, roi):
            from agent.flow.select_daily import ROI_AP, ROI_AP_TIGHT

            if roi == ROI_AP:
                return [("行动力5/140", (0, 0, 10, 10))]
            if roi == ROI_AP_TIGHT:
                return []
            return list_items

        from agent.flow.select_fixed_quest import SelectFixedQuest

        nav = SelectFixedQuest(
            lambda: next(frames, None),
            lambda x, y: True,
            None,
            ocr,
            keywords=("宝物库", "初级"),
            ap_cost=10,
            refill=refill,
        )
        result = nav.run()
        # AP 5 < 10 先补体力（参数 ap_cost 生效），补体力失败直接返回
        self.assertEqual(calls, [10])
        self.assertFalse(result.ok)
        self.assertIn("10", result.reason)


class TestCustomActionParams(unittest.TestCase):
    def test_params_default_and_override(self):
        from agent.custom.select_fixed_quest import _params

        class _Arg:
            custom_action_param = None

        self.assertEqual(_params(_Arg()), (None, None))
        arg = _Arg()
        arg.custom_action_param = {"keywords": ["宝物库", "极级"], "ap_cost": 40}
        self.assertEqual(_params(arg), (("宝物库", "极级"), 40))
        arg.custom_action_param = {"keywords": "宝物库", "ap_cost": "bad"}
        self.assertEqual(_params(arg), (("宝物库",), None))


class TestPipelineWiring(unittest.TestCase):
    def _nodes(self):
        nodes = {}
        for path in (ROOT / "assets/resource/base/pipeline").glob("*.json"):
            nodes.update(json.loads(path.read_text(encoding="utf-8")))
        return nodes

    def test_qp_task_entry_and_selector(self):
        nodes = self._nodes()
        self.assertIn("量子本-调度", nodes)
        node = nodes["量子本-选关卡"]
        param = node["action"]["param"]
        self.assertEqual(param["custom_action"], "select_fixed_quest")
        self.assertEqual(param["custom_action_param"]["keywords"], ["宝物库", "极级"])
        self.assertEqual(param["custom_action_param"]["ap_cost"], 40)
        # 选完关卡接助战选择（用户偏好：从者/礼装/好友名），再回编队识别
        self.assertEqual(node["next"], ["助战-选择", "战斗-识别出战从者"])

    def test_interface_declares_qp_task(self):
        data = json.loads((ROOT / "interface.json").read_text(encoding="utf-8"))
        tasks = {t["entry"]: t for t in data["task"]}
        self.assertIn("量子本-调度", tasks)
        self.assertIn("量子本", tasks["量子本-调度"]["name"])

    def test_qp_flow_does_not_enter_auto_difficulty_selector(self):
        nodes = self._nodes()
        # 量子本流程的节点不能连到「日常-选择可用难度」（自动挑难度）
        for name, node in nodes.items():
            if not name.startswith("量子本-"):
                continue
            nxt = node.get("next")
            flat = nxt if isinstance(nxt, list) else ([nxt] if nxt else [])
            self.assertNotIn("日常-选择可用难度", flat, f"{name} 不应接自动难度选择")


if __name__ == "__main__":
    unittest.main()