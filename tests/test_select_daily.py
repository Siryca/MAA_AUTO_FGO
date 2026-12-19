"""每日任务难度选择器：固定点「中级」在完成行上会 20s 超时。

2026-12-12 实机帧：中级/上级已打完（行尾「-完成-」），只剩初级可打。
本测试钉死三件事：

1. 完成丝带模板在已完成行命中、在未完成行不命中；
2. OCR 给出的真实行 y 能把「中级已完成」跳过，选中初级；
3. pipeline 不再引用旧的固定点中级节点。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRAME = ROOT / "tests/fixtures/captures/daily/01_mid_done.png"

#: 同一帧的 MaaFW OCR 结果（2026-12-12 实机，只保留难度行与一条噪声）
OCR_ITEMS = [
    ("每日替换 搜集种火<剑·骑篇>初级", (781, 133, 295, 17)),
    ("每日替换搜集种火<剑·骑篇>中级", (780, 321, 296, 17)),
    ("每日替换 搜集种火<剑·骑篇>上级", (778, 506, 299, 21)),
    ("消耗", (782, 178, 35, 19)),
    ("AP10", (783, 201, 62, 30)),
]


class _Hit:
    def __init__(self, matched: bool, score: float = 1.0) -> None:
        self.matched = matched
        self.score = score


class _AllDoneLibrary:
    """所有丝带都命中的假库：用来验证「四档全完成」不点。"""

    def __contains__(self, name: str) -> bool:
        return True

    def match(self, frame, name, roi=None):
        return _Hit(True)


def _frame():
    from agent.infra.imaging import load_image

    return load_image(str(FRAME))


def _lib():
    from agent.vision.matcher import TemplateLibrary

    return TemplateLibrary(
        ROOT / "assets/resource/base/templates.json", ROOT / "assets/resource"
    )


class TestCompletedRibbon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = _lib()
        cls.frame = _frame()

    def test_mid_and_advanced_rows_hit_ribbon(self):
        for name, roi in (
            ("中级", (635, 413, 245, 80)),
            ("上级", (635, 598, 245, 80)),
        ):
            hit = self.lib.match(
                self.frame, "chaldea_gate/daily_completed_zh.png", roi=roi
            )
            self.assertTrue(hit.matched, f"{name} 行应命中完成丝带")
            self.assertGreaterEqual(hit.score, 0.95, f"{name} 行分数应 ≥0.95")

    def test_beginner_row_does_not_hit_ribbon(self):
        hit = self.lib.match(
            self.frame, "chaldea_gate/daily_completed_zh.png", roi=(635, 225, 245, 80)
        )
        self.assertFalse(hit.matched, "未完成的初级行不应命中完成丝带")
        self.assertLess(hit.score, 0.5)


class TestSelectDailyQuest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = _lib()
        cls.frame = _frame()

    def _nav(self, items, library=None, clicks=None, ap_items=None, refill=None):
        from agent.flow.select_daily import ROI_AP, SelectDailyQuest

        clicks = clicks if clicks is not None else []

        def click(x, y):
            clicks.append((x, y))
            return True

        def ocr(frame, roi):
            if roi == ROI_AP:
                return list(ap_items or [])
            return list(items)

        return SelectDailyQuest(
            lambda: self.frame,
            click,
            library or self.lib,
            ocr,
            refill=refill,
        ), clicks

    def test_skips_completed_mid_and_clicks_beginner(self):
        nav, clicks = self._nav(OCR_ITEMS)
        result = nav.run()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.difficulty, "初级")
        self.assertEqual(len(clicks), 1)
        x, y = clicks[0]
        self.assertTrue(800 <= x <= 1000, f"点击 x 应在行标题区，实际 {x}")
        self.assertTrue(160 <= y <= 190, f"点击 y 应落在初级行，实际 {y}")
        self.assertIn("中级 y=321 已完成", result.trace)

    def test_all_completed_does_not_click(self):
        nav, clicks = self._nav(OCR_ITEMS, library=_AllDoneLibrary())
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertIn("没有可打难度", result.reason)
        self.assertEqual(clicks, [])

    def test_empty_ocr_fails_closed(self):
        nav, clicks = self._nav([])
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertIn("未读到任何难度行", result.reason)
        self.assertEqual(clicks, [])

    def test_banner_word_does_not_beat_real_row(self):
        items = [
            ("活动 初级 登场", (700, 50, 300, 20)),
            ("每日替换 搜集种火<剑·骑篇>初级", (781, 133, 295, 17)),
        ]
        nav, clicks = self._nav(items)
        result = nav.run()
        self.assertTrue(result.ok)
        self.assertEqual(clicks[0][1], 175, "应点真实行 y=175，而不是顶部横幅")

    def test_ap_is_read_and_low_cost_row_chosen(self):
        """AP 只够初级时，不选已完成的中级/上级，也不选更贵的超级。"""
        nav, clicks = self._nav(
            OCR_ITEMS,
            ap_items=[("35/140", (236, 661, 74, 20))],
        )
        result = nav.run()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.difficulty, "初级")
        self.assertEqual(result.ap, 35)
        self.assertEqual(len(clicks), 1)


class _CompletedBeginnerLibrary:
    """只把初级行标成完成，超级行保持可打。

    初级行 box y=100 → 丝带搜索带 y≈192；超级行 y=500 → 丝带 y≈592。
    用 400 分界，避开写死单行偏移。
    """

    def __contains__(self, name: str) -> bool:
        return True

    def match(self, frame, name, roi=None):
        return _Hit(bool(roi and roi[1] < 400))


class TestSelectDailyWithApRefill(unittest.TestCase):
    def test_unaffordable_only_row_refills_then_clicks(self):
        from agent.flow.select_daily import ROI_AP, SelectDailyQuest

        calls = []
        clicks = []
        items = [
            ("每日替换 搜集种火<剑·骑篇>初级", (780, 100, 295, 17)),
            ("每日替换 搜集种火<剑·骑篇>超级", (780, 500, 295, 17)),
        ]

        def ocr(frame, roi):
            if roi == ROI_AP:
                return [("35/140", (236, 661, 74, 20))]
            return items

        nav = SelectDailyQuest(
            lambda: _frame(),
            lambda x, y: clicks.append((x, y)) or True,
            _CompletedBeginnerLibrary(),
            ocr,
            refill=lambda required: calls.append(required) or True,
        )
        result = nav.run()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(calls, [40], "超级需要 40 AP，应请求补 40")
        self.assertEqual(result.difficulty, "超级")
        self.assertEqual(clicks[0][1], 542)

    def test_refill_failure_does_not_click(self):
        from agent.flow.select_daily import ROI_AP, SelectDailyQuest

        clicks = []
        items = [("每日替换 搜集种火<剑·骑篇>超级", (780, 500, 295, 17))]

        def ocr(frame, roi):
            if roi == ROI_AP:
                return [("35/140", (236, 661, 74, 20))]
            return items

        nav = SelectDailyQuest(
            lambda: _frame(),
            lambda x, y: clicks.append((x, y)) or True,
            _CompletedBeginnerLibrary(),
            ocr,
            refill=lambda required: False,
        )
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertIn("补体力失败", result.reason)
        self.assertEqual(clicks, [])

    def test_parse_ap_variants(self):
        from agent.flow.select_daily import parse_ap

        self.assertEqual(parse_ap([("35/140", (0, 0, 10, 10))]), 35)
        self.assertEqual(parse_ap([("行动力35/140", (0, 0, 10, 10))]), 35)
        self.assertIsNone(parse_ap([("AP10", (0, 0, 10, 10))]))
        self.assertIsNone(parse_ap([("140/35", (0, 0, 10, 10))]))


class TestPipelineWiring(unittest.TestCase):
    def _nodes(self):
        nodes = {}
        for path in (ROOT / "assets/resource/base/pipeline").glob("*.json"):
            nodes.update(json.loads(path.read_text(encoding="utf-8")))
        return nodes

    def test_daily_list_goes_to_selector(self):
        nodes = self._nodes()
        self.assertIn("日常-选择可用难度", nodes)
        # 2026-12-19 Phase 2：进每日任务列表改为 Custom goto_daily 节点（主线-进入每日任务）
        self.assertEqual(
            nodes["主线-进入每日任务"]["next"], ["日常-选择可用难度"]
        )
        param = nodes["日常-选择可用难度"]["action"]["param"]
        self.assertEqual(param["custom_action"], "select_daily_quest")

    def test_old_fixed_mid_node_removed(self):
        nodes = self._nodes()
        self.assertNotIn("日常-选中级关卡-点中级", nodes)
        self.assertNotIn("日常-选中级关卡", nodes)


if __name__ == "__main__":
    unittest.main()
