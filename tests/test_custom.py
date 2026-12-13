"""Custom Action 层测试：进程级单例 + 参数解析。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestBattleContext(unittest.TestCase):
    def test_servant_map_roundtrip(self):
        from agent.custom import context

        context.set_servant_map({1: "4000100", 2: "2500100"})
        self.assertEqual(context.get_servant_map(), {1: "4000100", 2: "2500100"})

    def test_servant_map_copy_isolation(self):
        from agent.custom import context

        context.set_servant_map({1: "4000100"})
        got = context.get_servant_map()
        got[1] = "999999"  # 改副本不应影响单例
        self.assertEqual(context.get_servant_map()[1], "4000100")

    def test_clear_servant_map(self):
        from agent.custom import context

        context.set_servant_map({1: "4000100"})
        context.clear_servant_map()
        self.assertEqual(context.get_servant_map(), {})


class TestAutoBattleParam(unittest.TestCase):
    def test_parse_max_turns(self):
        from agent.custom.auto_battle import _parse_max_turns

        self.assertEqual(_parse_max_turns('{"max_turns": 20}'), 20)
        self.assertEqual(_parse_max_turns(""), 40)
        self.assertEqual(_parse_max_turns("not-json"), 40)
        self.assertEqual(_parse_max_turns(None), 40)


if __name__ == "__main__":
    unittest.main()


class TestAutoBattleResult(unittest.TestCase):
    """结束态语义：只有打赢/进结算算成功。

    2026-12-12 审查修正：ABORTED 之前被算成功，用户点停止会得到
    「任务成功」并继续跑收尾，和「停止」的语义相反。
    """

    def test_only_win_and_result_are_success(self):
        from agent.battle.runtime import BattleResult
        from agent.custom.auto_battle import is_success_result

        self.assertTrue(is_success_result(BattleResult.WIN))
        self.assertTrue(is_success_result(BattleResult.RESULT))
        for result in (BattleResult.LOSE, BattleResult.TIMEOUT, BattleResult.ABORTED):
            self.assertFalse(
                is_success_result(result), f"{result.value} 不应被算成功"
            )


class TestLibraryAccessors(unittest.TestCase):
    """两个库不能混用（2026-11-10 实机踩到的生产级 bug）。

    `get_library()` 是**立绘库**（ServantLibrary），没有 `match()`；
    `get_templates()` 才是模板库（TemplateLibrary）。
    之前 ensure_home / select_support / auto_battle 全拿 get_library() 当模板库用，
    一上实机就 AttributeError —— 这条 pipeline 从来没真正跑通过。
    """

    def test_templates_has_match(self):
        from agent.custom import context

        lib = context.get_templates()
        self.assertTrue(hasattr(lib, "match"), "get_templates() 必须返回模板库")
        self.assertTrue(hasattr(lib, "match_all"), "模板库要有 match_all（一屏多命中）")

    def test_library_is_not_template_library(self):
        """立绘库不该被当成模板库用——它没有 match。"""
        from agent.custom import context
        from agent.vision.servant import ServantLibrary

        lib = context.get_library()
        self.assertIsInstance(lib, ServantLibrary)
        self.assertFalse(hasattr(lib, "match"), "ServantLibrary 不该有 match，否则本测试失去意义")

    def test_template_matching_actions_use_get_templates(self):
        """静态守卫：做模板匹配的 Custom Action 必须调 get_templates()。"""
        import re

        root = ROOT / "agent" / "custom"
        # 这三个动作用模板库（页面识别/按钮定位/OCR 行定位）
        for name in ("ensure_home.py", "select_support.py", "auto_battle.py"):
            src = (root / name).read_text(encoding="utf-8")
            self.assertIn("context.get_templates()", src, f"{name} 应使用 get_templates()")
            self.assertNotIn(
                "context.get_library()", src,
                f"{name} 不该用 get_library()（那是立绘库，没有 match）",
            )

    def test_identify_formation_uses_face_library(self):
        """编队识别要的是**卡面头像**库，不是模板库，也不是详情页立绘库。"""
        src = (ROOT / "agent" / "custom" / "identify_formation.py").read_text(encoding="utf-8")
        self.assertIn("context.get_face_library()", src)
        self.assertIn("context.get_ce_library()", src)
        self.assertNotIn("context.get_library()", src)
        self.assertNotIn("context.get_templates()", src)


class TestCustomParamParsing(unittest.TestCase):
    """`custom_action_param` 必须是 JSON 对象（2026-11-10 实机踩到）。

    写成 JSON 字符串时框架会再编码一次 → Python 侧 `json.loads` 拿到字符串，
    于是 auto_battle 崩 `'str' object has no attribute 'get'`、
    select_support 静默退回「任意一条」、identify_formation 退回默认 6 格。
    """

    def test_none_and_empty(self):
        from agent.custom.params import parse_param

        self.assertEqual(parse_param(None), {})
        self.assertEqual(parse_param(""), {})
        self.assertEqual(parse_param("   "), {})

    def test_dict_passthrough(self):
        from agent.custom.params import parse_param

        self.assertEqual(parse_param({"max_turns": 40}), {"max_turns": 40})

    def test_json_string_is_tolerated(self):
        """别人写成字符串也不能崩——兼容一次。"""
        from agent.custom.params import parse_param

        self.assertEqual(parse_param('{"max_turns": 40}'), {"max_turns": 40})

    def test_double_encoded_string_is_tolerated(self):
        """框架双重编码的形态（字符串里套字符串）。"""
        import json

        from agent.custom.params import parse_param

        double = json.dumps('{"max_turns": 40}')  # '"{\"max_turns\": 40}"'
        self.assertEqual(parse_param(double), {"max_turns": 40})

    def test_garbage_returns_empty(self):
        from agent.custom.params import parse_param

        self.assertEqual(parse_param("not json"), {})
        self.assertEqual(parse_param("[1,2,3]"), {})
        self.assertEqual(parse_param(123), {})

    def test_max_turns_and_slots(self):
        from agent.custom.auto_battle import _parse_max_turns
        from agent.custom.identify_formation import _parse_slots

        self.assertEqual(_parse_max_turns({"max_turns": 12}), 12)
        self.assertEqual(_parse_max_turns('{"max_turns": 12}'), 12)
        self.assertEqual(_parse_max_turns(None), 40)  # 默认
        self.assertEqual(_parse_slots({"slots": [1, 2, 3, 4, 5, 6]}), (1, 2, 3, 4, 5, 6))
        self.assertEqual(_parse_slots('{"slots": [4,5]}'), (4, 5))
        self.assertEqual(_parse_slots(None), (1, 2, 3, 4, 5, 6))  # 默认全部 6 格
        self.assertEqual(_parse_slots({"slots": [0, 7, 2]}), (2,))  # 越界忽略
