"""运行时红线 + PageDriver fake 行为验收（M0 交付清单 / PD 项）。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestClickInterceptor(unittest.TestCase):
    def test_assert_safe_blocks_forbidden_template(self):
        from agent.infra.errors import SafetyStop
        from agent.safety import assert_safe

        with self.assertRaises(SafetyStop):
            assert_safe(template="石头不足.png")

    def test_assert_safe_blocks_pending_template_too(self):
        """status=pending 的危险模板也要拦，防止「还没标定就能点」。"""
        from agent.infra.errors import SafetyStop
        from agent.safety import assert_safe

        with self.assertRaises(SafetyStop):
            assert_safe(template="safety/retreat.png")

    def test_assert_safe_blocks_forbidden_action(self):
        from agent.infra.errors import SafetyStop
        from agent.safety import assert_safe

        with self.assertRaises(SafetyStop):
            assert_safe(action="use_spell")

    def test_requires_consent_action_is_not_auto_forbidden(self):
        """requires allow_consume 的动作不等于 forbidden，由上层授权门处理。"""
        from agent.safety import assert_safe

        assert_safe(action="use_quartz")  # 不抛

    def test_interceptor_blocks_before_click(self):
        from agent.infra.errors import SafetyStop
        from agent.safety import ClickInterceptor

        calls = []
        ic = ClickInterceptor(lambda x, y: calls.append((x, y)) or True)
        ic.note(template="石头不足.png")
        with self.assertRaises(SafetyStop):
            ic.click(100, 100)
        self.assertEqual(calls, [], "否决必须发生在点击之前")
        self.assertEqual(ic.blocked_count, 1)

    def test_interceptor_passes_safe_click(self):
        from agent.safety import ClickInterceptor

        calls = []
        ic = ClickInterceptor(lambda x, y: calls.append((x, y)) or True)
        ic.note(template="main_ui.png")
        self.assertTrue(ic.click(10, 20))
        self.assertEqual(calls, [(10, 20)])

    def test_safe_template_list_matches_manifest_schema(self):
        from agent.safety import blocked_actions, forbidden_templates, load_forbidden

        data = load_forbidden()
        self.assertEqual(data["schema_version"], 2)
        self.assertIn("石头不足.png", forbidden_templates())
        self.assertIn("retreat", blocked_actions())
        self.assertNotIn("use_quartz", blocked_actions())


class TestPageDriverFake(unittest.TestCase):
    def test_pd1_stop_is_observable_without_realtime(self):
        """PD-1：停止可测，注入令牌后循环立即退出。"""
        from tests.fake.stop_token import TimedStopToken

        token = TimedStopToken(stop_after=3)
        loops = 0
        while not token.should_stop():
            loops += 1
            if loops > 100:
                self.fail("未能及时停止")
        self.assertEqual(loops, 2)

    def test_pd14_click_sequence_golden(self):
        """PD-14：给定页面序列，断言点击序列与预期一致。"""
        from agent.infra.page import Page
        from tests.fake.page_driver import FakePageDriver

        drv = FakePageDriver(
            [
                Page.MAP,
                Page.QUEST_LIST,
                Page.FORMATION,
                Page.BATTLE,
                Page.RESULT,
            ]
        )
        self.assertEqual(drv.current(), Page.MAP)
        drv.click_next()
        self.assertEqual(drv.current(), Page.QUEST_LIST)
        drv.click_top_available()
        self.assertEqual(drv.current(), Page.FORMATION)
        drv.click_next()
        self.assertTrue(drv.wait(Page.BATTLE, 1.0))
        drv.click_next()
        self.assertEqual(drv.clicks, ["next", "top_available", "next", "next"])

    def test_fake_satisfies_protocol(self):
        from agent.infra.page import Page
        from agent.infra.page_driver import PageDriver
        from tests.fake.page_driver import FakePageDriver

        drv = FakePageDriver([Page.MAP])
        self.assertIsInstance(drv, PageDriver)

    def test_pd15_result_enum_four_outcomes(self):
        from agent.infra.page import BattleResult

        self.assertEqual({r.value for r in BattleResult}, {"win", "lose", "timeout", "aborted"})

    def test_pd13_circuit_breaker_trips_on_three_same_states(self):
        from agent.infra.circuit_breaker import CircuitBreaker

        cb = CircuitBreaker(threshold=3)
        self.assertFalse(cb.observe("skill", 1, "p1"))
        self.assertFalse(cb.observe("skill", 1, "p1"))
        self.assertTrue(cb.observe("skill", 1, "p1"), "连续第 3 次应中止")
        self.assertTrue(cb.tripped)

    def test_pd13_state_change_resets_streak(self):
        from agent.infra.circuit_breaker import CircuitBreaker

        cb = CircuitBreaker(threshold=3)
        cb.observe("skill", 1, "p1")
        cb.observe("skill", 1, "p1")
        cb.observe("card", 1, "p1")  # 状态变化，计数清零
        self.assertEqual(cb.streak, 1)
        self.assertFalse(cb.tripped)


if __name__ == "__main__":
    unittest.main()
