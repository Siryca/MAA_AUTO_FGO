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
