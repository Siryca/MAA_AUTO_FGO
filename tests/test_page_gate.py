"""页面校验门（agent/flow/page_gate.py + agent/custom/page_gate.py +
agent/custom/page_recover.py）的离线测试。

覆盖：
- check_page：页面符合 pass / 别的已知页面 recover / 认不出时静止 blocked、
  画面在动（转场）先等再看 / 截图失败 blocked；
- enter_page 胶水：pass 返回 None、recover/blocked 返回 False 并写标记；
- PageRecoverAction：override_next 把「页面回退」指到任务重来起点、回退次数上限、
  blocked 不回退、未登记入口 / override 失败 → 失败；
- 三个导航动作入口被拦下时不会继续干活；
- pipeline 接线：on_error → 页面回退；TASK_RESTART_NODE 的入口和重来节点都存在。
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
    """按预设序列返回页面（None = 认不出）。"""

    def __init__(self, pages):
        self._pages = list(pages)
        self.calls = 0

    def recognize(self, frame):
        from agent.vision.pages import PageHit, PageResult

        self.calls += 1
        page = self._pages.pop(0) if self._pages else None
        if page is None:
            return PageResult()
        hit = PageHit(page=page, template="t.png", score=1.0, box=(0, 0, 1, 1), threshold=0.9)
        return PageResult(page=page, hit=hit, hits=(hit,), kind="page")


class TestCheckPage(unittest.TestCase):
    def _sleep_clock(self):
        state = {"now": 0.0}

        def clock():
            return state["now"]

        def sleep(s):
            state["now"] += s

        return clock, sleep, state

    def test_pass_when_expected(self):
        from agent.flow.page_gate import EXPECT_DAILY, check_page

        frames = [object()]
        dec = check_page(
            lambda: frames.pop(0),
            _FakeRecognizer(["daily"]),
            EXPECT_DAILY,
            sleep=lambda _s: None,
            clock=lambda: 0.0,
        )
        self.assertTrue(dec.ok)
        self.assertEqual(dec.outcome, "pass")
        self.assertEqual(dec.page, "daily")

    def test_recover_when_other_known_page(self):
        from agent.flow.page_gate import EXPECT_DAILY, check_page

        dec = check_page(
            lambda: object(),
            _FakeRecognizer(["home"]),
            EXPECT_DAILY,
            sleep=lambda _s: None,
            clock=lambda: 0.0,
        )
        self.assertFalse(dec.ok)
        self.assertEqual(dec.outcome, "recover")
        self.assertEqual(dec.page, "home")
        self.assertIn("home", dec.describe())
        self.assertIn("daily", dec.describe())

    def test_blocked_when_static_and_unrecognized(self):
        from agent.flow.page_gate import EXPECT_DAILY, check_page

        import numpy as np

        frame = np.zeros((8, 8, 3), dtype="uint8")
        rec = _FakeRecognizer([None, None, None])
        dec = check_page(
            lambda: frame,
            rec,
            EXPECT_DAILY,
            sleep=lambda _s: None,
            clock=lambda: 0.0,
        )
        self.assertFalse(dec.ok)
        self.assertEqual(dec.outcome, "blocked")
        self.assertIsNone(dec.page)
        self.assertEqual(rec.calls, 2, "连续两帧静止认不出就停，不空等")

    def test_transition_waits_then_passes(self):
        """画面在动（转场/加载）认不出时继续等；等到了期望页面就 pass。"""
        from agent.flow.page_gate import EXPECT_DAILY, check_page

        import numpy as np

        a = np.zeros((8, 8, 3), dtype="uint8")
        b = np.full((8, 8, 3), 200, dtype="uint8")
        frames = [a, b, a]
        clock, sleep, _state = self._sleep_clock()
        dec = check_page(
            lambda: frames.pop(0) if frames else a,
            _FakeRecognizer([None, None, "daily"]),
            EXPECT_DAILY,
            sleep=sleep,
            clock=clock,
            wait_s=5.0,
            poll_s=0.8,
        )
        self.assertTrue(dec.ok, dec.describe())
        self.assertEqual(dec.outcome, "pass")
        self.assertEqual(dec.page, "daily")
        self.assertTrue(any("画面在动" in line for line in dec.trace), dec.trace)

    def test_transition_times_out_to_blocked(self):
        from agent.flow.page_gate import EXPECT_DAILY, check_page

        import numpy as np

        toggles = [np.zeros((8, 8, 3), dtype="uint8"), np.full((8, 8, 3), 200, dtype="uint8")]
        state = {"i": 0}

        def screencap():
            frame = toggles[state["i"] % 2]
            state["i"] += 1
            return frame

        clock, sleep, st = self._sleep_clock()
        dec = check_page(
            screencap,
            _FakeRecognizer([None] * 50),
            EXPECT_DAILY,
            sleep=sleep,
            clock=clock,
            wait_s=2.0,
            poll_s=0.8,
        )
        self.assertFalse(dec.ok)
        self.assertEqual(dec.outcome, "blocked")
        self.assertGreaterEqual(st["now"], 2.0)

    def test_screenshot_failure_blocked(self):
        from agent.flow.page_gate import EXPECT_DAILY, check_page

        dec = check_page(
            lambda: None,
            _FakeRecognizer(["daily"]),
            EXPECT_DAILY,
            sleep=lambda _s: None,
            clock=lambda: 0.0,
        )
        self.assertFalse(dec.ok)
        self.assertEqual(dec.outcome, "blocked")
        self.assertIn("截图失败", dec.reason)


class TestEnterPageGlue(unittest.TestCase):
    def setUp(self):
        from agent.custom import context

        context.clear_page_gate()
        context.clear_page_recover()

    def tearDown(self):
        from agent.custom import context

        context.clear_page_gate()
        context.clear_page_recover()

    def _call(self, pages, expect=("daily",)):
        from agent.custom import context
        from agent.custom.page_gate import enter_page

        import numpy as np

        frame = np.zeros((8, 8, 3), dtype="uint8")
        rec = _FakeRecognizer(pages)
        with (
            mock.patch.object(context, "controller_adapters", return_value=(lambda: frame, lambda x, y: True)),
            mock.patch.object(context, "get_pages", return_value=rec),
            mock.patch("time.sleep", lambda _s: None),
        ):
            return enter_page(object(), SimpleNamespace(), set(expect), logger=None)

    def test_pass_returns_none(self):
        self.assertIsNone(self._call(["daily"]))
        from agent.custom import context

        self.assertIsNone(context.take_page_gate())

    def test_recover_sets_flag_and_fails(self):
        from agent.custom import context

        self.assertIs(self._call(["home"]), False)
        flag = context.take_page_gate()
        self.assertEqual(flag, {"kind": "recover", "detail": "home"})
        self.assertIsNone(context.take_page_gate(), "take 一次即清")

    def test_blocked_sets_flag(self):
        from agent.custom import context

        self.assertIs(self._call([None, None, None]), False)
        flag = context.take_page_gate()
        self.assertIsNotNone(flag)
        assert flag is not None
        self.assertEqual(flag["kind"], "blocked")


class TestPageRecoverAction(unittest.TestCase):
    def setUp(self):
        from agent.custom import context

        context.clear_page_gate()
        context.clear_page_recover()

    def tearDown(self):
        from agent.custom import context

        context.clear_page_gate()
        context.clear_page_recover()

    def _run(self, entry="量子本-调度", param=None, node="页面回退", override_ok=True):
        from agent.custom.page_recover import PageRecoverAction

        overrides = []

        class _Ctx:
            def override_next(self, name, nxt):
                overrides.append((name, list(nxt)))
                return override_ok

        argv = SimpleNamespace(
            node_name=node,
            task_detail=SimpleNamespace(entry=entry),
            custom_action_param=param,
        )
        result = PageRecoverAction().run(_Ctx(), argv)
        return result, overrides

    def test_recover_redirects_to_restart_node(self):
        result, overrides = self._run()
        self.assertTrue(result)
        self.assertEqual(overrides, [("页面回退", ["量子本-归位"])])

    def test_main_flow_restarts_from_ensure_main(self):
        result, overrides = self._run(entry="主线调度")
        self.assertTrue(result)
        self.assertEqual(overrides, [("页面回退", ["主线-确保主界面"])])

    def test_blocked_flag_does_not_recover(self):
        from agent.custom import context

        context.set_page_gate("blocked", "画面认不出")
        result, overrides = self._run()
        self.assertFalse(result)
        self.assertEqual(overrides, [])
        self.assertIsNone(context.take_page_gate(), "blocked 标记应被消费")

    def test_recover_counter_limit(self):
        results = [self._run()[0] for _ in range(3)]
        self.assertEqual(results, [True, True, False], "默认最多自动回退 2 次")

    def test_recover_counter_per_task(self):
        self.assertTrue(self._run(entry="主线调度")[0])
        self.assertTrue(self._run(entry="主线调度")[0])
        # 另一个任务有自己的额度
        self.assertTrue(self._run(entry="量子本-调度")[0])

    def test_unknown_entry_fails(self):
        result, overrides = self._run(entry="未知任务")
        self.assertFalse(result)
        self.assertEqual(overrides, [])

    def test_override_failure_fails(self):
        result, overrides = self._run(override_ok=False)
        self.assertFalse(result)
        self.assertEqual(len(overrides), 1)

    def test_custom_max_recover(self):
        results = [self._run(param={"max_recover": 0})[0] for _ in range(1)]
        self.assertEqual(results, [False], "max_recover=0 → 一次都不回退")


class TestActionsBlockedByGate(unittest.TestCase):
    """enter_page 返回 False 时，三个导航动作直接失败，不会进入原逻辑。"""

    def test_select_daily_blocked(self):
        from agent.custom import context
        from agent.custom.select_daily import SelectDailyQuestAction

        with mock.patch("agent.custom.page_gate.enter_page", return_value=False):
            ok = SelectDailyQuestAction().run(
                SimpleNamespace(), SimpleNamespace(custom_action_param=None)
            )
        self.assertFalse(ok)
        context.clear_task_support_candidates()

    def test_select_fixed_quest_blocked(self):
        from agent.custom.select_fixed_quest import SelectFixedQuestAction

        with mock.patch("agent.custom.page_gate.enter_page", return_value=False):
            ok = SelectFixedQuestAction().run(
                SimpleNamespace(), SimpleNamespace(custom_action_param=None)
            )
        self.assertFalse(ok)

    def test_select_support_blocked(self):
        from agent.custom.select_support import SelectSupportAction

        with mock.patch("agent.custom.page_gate.enter_page", return_value=False):
            ok = SelectSupportAction().run(
                SimpleNamespace(), SimpleNamespace(custom_action_param=None)
            )
        self.assertFalse(ok)


class TestPipelineWiring(unittest.TestCase):
    def test_recover_node_exists(self):
        nodes = _load_nodes()
        node = nodes["页面回退"]
        self.assertEqual(node["action"]["param"]["custom_action"], "page_recover")
        self.assertEqual(node.get("next"), [], "next 留空，运行时由 override_next 指向重来起点")

    def test_nav_nodes_route_on_error_to_recover(self):
        nodes = _load_nodes()
        for name in ("日常-选择可用难度", "量子本-选关卡", "助战-选择"):
            on_error = nodes[name].get("on_error")
            self.assertEqual(on_error, ["页面回退"], f"{name} 的 on_error 应指向 页面回退")

    def test_restart_nodes_exist_and_entries_registered(self):
        from agent.flow.page_gate import TASK_RESTART_NODE

        nodes = _load_nodes()
        for entry, restart in TASK_RESTART_NODE.items():
            self.assertIn(entry, nodes, f"入口节点不存在: {entry}")
            self.assertIn(restart, nodes, f"重来节点不存在: {restart}")

    def test_interface_entries_covered(self):
        from agent.flow.page_gate import TASK_RESTART_NODE

        data = json.loads((ROOT / "interface.json").read_text(encoding="utf-8"))
        entries = {t["entry"] for t in data["task"]}
        # 「回主界面」是连通性自检任务，不走页面校验门
        missing = entries - {"回主界面"} - set(TASK_RESTART_NODE)
        self.assertEqual(missing, set(), f"interface 任务入口缺回退映射: {missing}")

    def test_page_recover_action_registered(self):
        from agent.custom import register_all

        class _Res:
            def __init__(self):
                self.names = []

            def register_custom_action(self, name, action):
                self.names.append(name)

        res = _Res()
        register_all(res)
        self.assertIn("page_recover", res.names)


if __name__ == "__main__":
    unittest.main()