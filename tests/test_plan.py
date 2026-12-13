"""战斗方案数据模型测试（docs/05 §4.1）。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _sample() -> dict:
    return {
        "schema_version": 1,
        "name": "种火 3T 速刷",
        "formation": {
            "servants": [
                {"slot": 1, "id": 4000100, "name": "奥尔加玛丽"},
                {"slot": 2, "id": 2, "name": "阿尔托莉雅"},
            ],
            "mystic_code": "200",
        },
        "turns": [
            {
                "turn": 1,
                "actions": [
                    {"type": "skill", "slot": 1, "index": 1, "target": "self"},
                    {"type": "np", "slot": 1},
                    {"type": "cards", "slot": 1, "cards": ["busters", "busters", "busters"]},
                ],
            },
            {
                "turn": 2,
                "actions": [
                    {"type": "cards", "cards": ["arts", "arts", "arts"]},
                ],
            },
        ],
        "policy": {"max_turns": 3, "card_fill": "damage"},
    }


def _wave_sample() -> dict:
    return {
        "schema_version": 1,
        "name": "种火 3T 速刷（波次）",
        "formation": {
            "servants": [{"slot": 1, "id": 4000100, "name": "奥尔加玛丽"}],
            "mystic_code": "200",
        },
        "waves": [
            {"wave": 1, "actions": [{"type": "np", "slot": 1}]},
            {"wave": 2, "actions": [{"type": "np", "slot": 2}], "fallback": "cards"},
            {"wave": 3, "actions": [{"type": "np", "slot": 3}]},
        ],
        "policy": {"max_turns": 3},
    }


class TestPlanLoad(unittest.TestCase):
    def test_load_valid_plan(self):
        from agent.battle.plan import load

        plan = load(_sample())
        self.assertEqual(plan.name, "种火 3T 速刷")
        self.assertEqual(len(plan.formation.servants), 2)
        self.assertEqual(len(plan.turns), 2)
        self.assertEqual(plan.policy.max_turns, 3)

    def test_reject_bad_schema_version(self):
        from agent.battle.plan import load

        bad = _sample()
        bad["schema_version"] = 99
        with self.assertRaises(ValueError):
            load(bad)

    def test_reject_empty_name(self):
        from agent.battle.plan import load

        bad = _sample()
        bad["name"] = ""
        with self.assertRaises(ValueError):
            load(bad)

    def test_reject_invalid_order_change_slots(self):
        """换人只允许首发 1~3 ↔ 候补 4~6，非法方案在加载期就报错。"""
        from agent.battle.plan import load

        for from_slot, to_slot in ((0, 5), (4, 5), (2, 2), (2, 7), (None, 5), (2, None)):
            bad = _sample()
            bad["formation"]["mystic_code"] = "battle_suit"
            bad["turns"][1]["actions"] = [
                {"type": "order_change", "from": from_slot, "to": to_slot}
            ]
            with self.assertRaises(ValueError, msg=f"{from_slot}->{to_slot} 应被拒绝"):
                load(bad)

    def test_accept_order_change(self):
        from agent.battle.plan import load

        data = _sample()
        data["formation"]["mystic_code"] = "battle_suit"
        data["turns"][1]["actions"] = [{"type": "order_change", "from": 2, "to": 5}]
        plan = load(data)
        action = plan.turns[1].actions[0]
        self.assertEqual((action.from_, action.to_), (2, 5))

    def test_reject_order_change_without_battle_suit(self):
        """非换人服不能含换人动作：否则 3 号技能是别的效果，后续点击会落空。"""
        from agent.battle.plan import load

        data = _sample()
        data["formation"]["mystic_code"] = "200"
        data["turns"][1]["actions"] = [{"type": "order_change", "from": 2, "to": 5}]
        with self.assertRaises(ValueError):
            load(data)


class TestPlanQuery(unittest.TestCase):
    def test_action_for_turn(self):
        from agent.battle.plan import load

        plan = load(_sample())
        tp = plan.action_for_turn(1)
        self.assertIsNotNone(tp)
        self.assertEqual(len(tp.actions), 3)
        self.assertIsNone(plan.action_for_turn(99), "未定义回合返回 None")

    def test_to_decider_actions_expands_cards(self):
        from agent.battle.plan import load

        plan = load(_sample())
        actions = plan.to_decider_actions(1)
        # skill + np + 3 张 buster 卡 = 5 个 decider Action
        self.assertEqual(len(actions), 5)
        kinds = [a.kind for a in actions]
        self.assertEqual(kinds, ["skill", "np", "card", "card", "card"])
        # 复数 "busters" → 单数 "buster"
        self.assertEqual(actions[2].card_type, "buster")

    def test_to_decider_actions_undefined_turn_empty(self):
        from agent.battle.plan import load

        plan = load(_sample())
        self.assertEqual(plan.to_decider_actions(99), [])


class TestWavePlan(unittest.TestCase):
    def test_load_wave_plan(self):
        from agent.battle.plan import load

        plan = load(_wave_sample())
        self.assertTrue(plan.uses_waves())
        self.assertEqual(plan.turns, [])
        self.assertEqual(len(plan.waves), 3)

    def test_to_decider_actions_for_wave(self):
        from agent.battle.plan import load

        plan = load(_wave_sample())
        actions = plan.to_decider_actions_for_wave(1)
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].kind, "np")
        self.assertEqual(actions[0].slot, 1)
        self.assertEqual(plan.to_decider_actions_for_wave(99), [])

    def test_fallback_defaults_to_cards(self):
        from agent.battle.plan import load

        plan = load(_wave_sample())
        self.assertEqual(plan.fallback_for_wave(1), "cards")  # 未显式声明 → cards
        self.assertEqual(plan.fallback_for_wave(2), "cards")

    def test_reject_turns_and_waves_together(self):
        from agent.battle.plan import load

        bad = _wave_sample()
        bad["turns"] = [{"turn": 1, "actions": [{"type": "np", "slot": 1}]}]
        with self.assertRaises(ValueError):
            load(bad)


if __name__ == "__main__":
    unittest.main()
