"""运行时红线：危险模板/动作拦截与点击拦截器（M0 安全验收）。"""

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


if __name__ == "__main__":
    unittest.main()
