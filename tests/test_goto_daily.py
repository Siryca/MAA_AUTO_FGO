"""按页面识别结果路由的进本导航（agent/flow/goto_daily.py）的离线测试。

覆盖：
- home → 点迦勒底之门页签 → quest_gate → 点每日任务入口 → daily；
- 已在 daily 直接完成；找不到页签时列表归顶重试；找不到每日任务入口时下滚重试；
- 下滚超过上限 / 归位失败 / 停在战斗结算页 / 静止认不出 → fail-closed 失败；
- 认不出但画面在动（转场/加载）→ 等待后继续；
- 其它已知页面（公告等）→ 调 ensure_home 回主界面再路由；
- pipeline 接线：两处 goto_daily 节点 + 旧的「进入迦勒底之门→每日任务」模板链已删；
- Custom Action 胶水注册与返回值。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PIPELINE_DIR = ROOT / "assets/resource/base/pipeline"


def _load_nodes() -> dict[str, dict]:
    nodes: dict[str, dict] = {}
    for path in sorted(PIPELINE_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for name, node in data.items():
            if isinstance(node, dict):
                nodes[name] = node
    return nodes


class _FakeRecognizer:
    def __init__(self, page_of: dict[int, str | None]):
        self._page_of = page_of

    def recognize(self, frame):
        from agent.vision.pages import PageHit, PageResult

        page = self._page_of.get(id(frame))
        if page is None:
            return PageResult()
        hit = PageHit(page=page, template="t.png", score=1.0, box=(0, 0, 1, 1), threshold=0.9)
        return PageResult(page=page, hit=hit, hits=(hit,), kind="page")


class _FakeLibrary:
    def __init__(self, table: dict[tuple[int, str], tuple[int, int]]):
        self._table = table

    def match(self, frame, tpl, roi=None):
        center = self._table.get((id(frame), tpl))
        return SimpleNamespace(matched=center is not None, center=center or (0, 0))


class _World:
    """每帧一个纯色小图（颜色不同 = 画面在动），按 id 映射页面与命中。"""

    def __init__(self):
        import numpy as np

        self._np = np
        self.frames: list = []
        self.page_of: dict[int, str | None] = {}
        self.matches: dict[tuple[int, str], tuple[int, int]] = {}
        self.clicks: list[tuple[int, int]] = []
        self.swipes: list[tuple] = []
        self.ensure_home_calls = 0
        self.ensure_home_ok = True

    def add(self, page: str | None, color: int = 0):
        import numpy as np

        arr = np.full((4, 4, 3), color % 256, dtype="uint8")
        self.frames.append(arr)
        self.page_of[id(arr)] = page
        return arr

    def set_match(self, frame, tpl: str, center: tuple[int, int]):
        self.matches[(id(frame), tpl)] = center

    def ensure_home(self) -> bool:
        self.ensure_home_calls += 1
        return self.ensure_home_ok

    def run(self, **kwargs):
        from agent.flow.goto_daily import GotoDaily

        frames = list(self.frames)

        def screencap():
            return frames.pop(0) if frames else None

        nav = GotoDaily(
            screencap,
            lambda x, y: self.clicks.append((x, y)) or True,
            _FakeLibrary(self.matches),
            _FakeRecognizer(self.page_of),
            sleep=lambda _s: None,
            swipe=lambda *a: self.swipes.append(a) or True,
            ensure_home=self.ensure_home,
            **kwargs,
        )
        return nav.run()


class TestGotoDaily(unittest.TestCase):
    def test_home_gate_daily_happy_path(self):
        from agent.flow.goto_daily import TPL_DAILY_ENTRY, TPL_GATE_TAB

        w = _World()
        f1 = w.add("home")
        w.set_match(f1, TPL_GATE_TAB, (800, 300))
        f2 = w.add("quest_gate")
        w.set_match(f2, TPL_DAILY_ENTRY, (900, 220))
        w.add("daily")
        res = w.run()
        self.assertTrue(res.ok, res.reason)
        self.assertEqual(w.clicks, [(800, 300), (900, 220)])
        self.assertEqual(w.swipes, [])
        self.assertEqual(w.ensure_home_calls, 0)
        self.assertEqual(res.steps, 3)
        joined = "\n".join(res.trace)
        self.assertIn("点「迦勒底之门」页签", joined)
        self.assertIn("点「每日任务」入口", joined)
        self.assertIn("已到每日任务列表", joined)

    def test_already_daily_returns_ok_without_clicks(self):
        w = _World()
        w.add("daily")
        res = w.run()
        self.assertTrue(res.ok)
        self.assertEqual(w.clicks, [])
        self.assertEqual(res.steps, 1)

    def test_home_tab_missing_scrolls_top_then_clicks(self):
        from agent.flow.goto_daily import (
            SWIPE_DURATION,
            SWIPE_HOME_TOP,
            TPL_DAILY_ENTRY,
            TPL_GATE_TAB,
        )

        w = _World()
        w.add("home")  # 第一帧看不到页签 → 上滑归顶
        f2 = w.add("home")
        w.set_match(f2, TPL_GATE_TAB, (810, 310))
        f3 = w.add("quest_gate")
        w.set_match(f3, TPL_DAILY_ENTRY, (900, 220))
        w.add("daily")
        res = w.run()
        self.assertTrue(res.ok, res.reason)
        self.assertEqual(w.swipes, [(*SWIPE_HOME_TOP, SWIPE_DURATION)])
        self.assertEqual(w.clicks, [(810, 310), (900, 220)])

    def test_quest_gate_entry_missing_scrolls_down(self):
        from agent.flow.goto_daily import SWIPE_DURATION, SWIPE_GATE_DOWN, TPL_DAILY_ENTRY

        w = _World()
        w.add("quest_gate")  # 首屏没有入口 → 下滚
        f2 = w.add("quest_gate")
        w.set_match(f2, TPL_DAILY_ENTRY, (920, 240))
        w.add("daily")
        res = w.run()
        self.assertTrue(res.ok, res.reason)
        self.assertEqual(w.swipes, [(*SWIPE_GATE_DOWN, SWIPE_DURATION)])
        self.assertEqual(w.clicks, [(920, 240)])

    def test_quest_gate_scroll_limit_fails(self):
        w = _World()
        for i in range(12):
            w.add("quest_gate", color=i)
        res = w.run(max_gate_scrolls=3)
        self.assertFalse(res.ok)
        self.assertIn("找不到「每日任务」入口", res.reason)
        self.assertEqual(len(w.swipes), 3)
        self.assertEqual(w.clicks, [])

    def test_other_known_page_calls_ensure_home_then_routes(self):
        from agent.flow.goto_daily import TPL_DAILY_ENTRY, TPL_GATE_TAB

        w = _World()
        w.add("announcement")  # 公告盖着 → 归位
        f2 = w.add("home")
        w.set_match(f2, TPL_GATE_TAB, (800, 300))
        f3 = w.add("quest_gate")
        w.set_match(f3, TPL_DAILY_ENTRY, (900, 220))
        w.add("daily")
        res = w.run()
        self.assertTrue(res.ok, res.reason)
        self.assertEqual(w.ensure_home_calls, 1)
        self.assertEqual(w.clicks, [(800, 300), (900, 220)])
        self.assertTrue(any("走归位回主界面" in line for line in res.trace), res.trace)

    def test_ensure_home_failure_fails(self):
        w = _World()
        w.add("center_popup")
        w.add("daily")
        w.ensure_home_ok = False
        res = w.run()
        self.assertFalse(res.ok)
        self.assertIn("归位失败", res.reason)
        self.assertEqual(w.clicks, [])

    def test_battle_page_fails_closed_without_click(self):
        for page in ("battle_skill", "battle_card", "battle_result", "battle_loot"):
            w = _World()
            w.add(page)
            res = w.run()
            self.assertFalse(res.ok, page)
            self.assertIn("fail-closed", res.reason)
            self.assertEqual(w.clicks, [], page)
            self.assertEqual(w.swipes, [], page)

    def test_unknown_static_waits_until_budget_then_fails_closed(self):
        """静止的认不出画面（loading 帧）也先等，等满 max_unknown 帧才 fail-closed 且全程不点击。"""
        w = _World()
        for _ in range(6):
            w.add(None, color=7)
        res = w.run(max_unknown=3)
        self.assertFalse(res.ok)
        self.assertIn("连续 3 帧认不出画面", res.reason)
        self.assertIn("fail-closed", res.reason)
        self.assertEqual(res.steps, 3)
        self.assertEqual(w.clicks, [])
        self.assertEqual(w.swipes, [])
        self.assertTrue(any("静止" in line and "画面未识别" in line for line in res.trace), res.trace)

    def test_unknown_moving_waits_then_continues(self):
        w = _World()
        w.add(None, color=1)
        w.add(None, color=200)  # 画面在动（转场/加载）→ 等
        w.add("daily")
        res = w.run()
        self.assertTrue(res.ok, res.reason)
        self.assertEqual(res.steps, 3)
        self.assertTrue(any("在动" in line and "画面未识别" in line for line in res.trace), res.trace)

    def test_budget_exhausted_fails(self):
        w = _World()
        for i in range(10):
            w.add("quest_gate", color=i)
        res = w.run(max_steps=2, max_gate_scrolls=99)
        self.assertFalse(res.ok)
        self.assertIn("步内没走到每日任务列表", res.reason)


class TestGotoDailyAction(unittest.TestCase):
    def test_action_ok(self):
        from agent.custom.goto_daily import GotoDailyAction
        from agent.flow.goto_daily import GotoResult

        fake = SimpleNamespace(run=lambda: GotoResult(True, 3, "已到每日任务列表", ["[1] ok"]))
        with (
            mock.patch("agent.custom.context.controller_adapters", return_value=(lambda: None, lambda x, y: True)),
            mock.patch("agent.custom.context.get_templates", return_value=object()),
            mock.patch("agent.custom.context.get_pages", return_value=object()),
            mock.patch("agent.custom.context.swipe_adapter", return_value=lambda *a: True),
            mock.patch("agent.flow.goto_daily.build_goto_daily", return_value=fake),
        ):
            ok = GotoDailyAction().run(SimpleNamespace(), SimpleNamespace())
        self.assertTrue(ok)

    def test_action_false_and_exception(self):
        from agent.custom.goto_daily import GotoDailyAction
        from agent.flow.goto_daily import GotoResult

        fake = SimpleNamespace(run=lambda: GotoResult(False, 2, "画面认不出（fail-closed，不点击）", []))
        with (
            mock.patch("agent.custom.context.controller_adapters", return_value=(lambda: None, lambda x, y: True)),
            mock.patch("agent.custom.context.get_templates", return_value=object()),
            mock.patch("agent.custom.context.get_pages", return_value=object()),
            mock.patch("agent.custom.context.swipe_adapter", return_value=lambda *a: True),
            mock.patch("agent.flow.goto_daily.build_goto_daily", return_value=fake),
        ):
            self.assertFalse(GotoDailyAction().run(SimpleNamespace(), SimpleNamespace()))
        with mock.patch("agent.custom.context.controller_adapters", side_effect=RuntimeError("boom")):
            self.assertFalse(GotoDailyAction().run(SimpleNamespace(), SimpleNamespace()))


class TestPipelineWiring(unittest.TestCase):
    def test_main_flow_uses_goto_daily(self):
        nodes = _load_nodes()
        self.assertEqual(nodes["主线-确保主界面"]["next"], ["主线-进入每日任务"])
        node = nodes["主线-进入每日任务"]
        self.assertEqual(node["action"]["param"]["custom_action"], "goto_daily")
        self.assertEqual(node["next"], ["日常-选择可用难度"])
        self.assertEqual(node["on_error"], ["页面回退"])

    def test_qp_flow_uses_goto_daily(self):
        nodes = _load_nodes()
        self.assertEqual(nodes["量子本-确认主界面"]["next"], ["量子本-进入每日任务"])
        node = nodes["量子本-进入每日任务"]
        self.assertEqual(node["action"]["param"]["custom_action"], "goto_daily")
        self.assertEqual(node["next"], ["量子本-选关卡"])
        self.assertEqual(node["on_error"], ["页面回退"])
        self.assertEqual(nodes["量子本-归位"].get("on_error"), ["页面回退"])

    def test_old_template_chains_removed(self):
        nodes = _load_nodes()
        for name in (
            "进入迦勒底之门",
            "进入迦勒底之门-点击",
            "进入迦勒底之门-回顶部",
            "进入迦勒底之门-已到达",
            "日常-进入每日任务",
            "日常-进入每日任务-就绪",
            "日常-查找每日任务",
            "日常-点击每日任务",
            "日常-向下滚动",
            "日常-每日任务-已进入",
            "量子本-进迦勒底之门",
            "量子本-点迦勒底之门",
            "量子本-回顶部",
            "量子本-已到迦勒底之门",
            "量子本-找每日任务",
            "量子本-点每日任务",
            "量子本-下滚找每日任务",
            "量子本-已进每日任务",
        ):
            self.assertNotIn(name, nodes, f"旧模板链节点应已删除: {name}")

    def test_stamina_nav_nodes_have_recover(self):
        nodes = _load_nodes()
        for name in (
            "体力合成-归位",
            "体力合成-确认主界面",
            "体力合成-打开行动力回复",
            "体力合成-确认回复页",
            "体力合成-点击兑换树苗",
            "体力合成-确认兑换页",
            "体力合成-拖到最大",
            "体力合成-点击交换",
            "体力合成-关闭完成",
            "体力合成-关闭回复页",
        ):
            self.assertEqual(nodes[name].get("on_error"), ["页面回退"], name)

    def test_goto_daily_action_registered(self):
        from agent.custom import register_all

        class _Res:
            def __init__(self):
                self.names = []

            def register_custom_action(self, name, action):
                self.names.append(name)

        res = _Res()
        register_all(res)
        self.assertIn("goto_daily", res.names)


if __name__ == "__main__":
    unittest.main()