"""战斗 HUD 解析与波次推断测试（ADR-018）。

数值来自 2026-11-14 对 5 张真实战斗帧的 PP-OCR 实测结果：

| 帧 | 场次行 | 剩余行 | 回合行 |
| --- | --- | --- | --- |
| v3-wave2-skill | `战斗场次213` | `敌方单位还剩3名` | `回合数2回合` |
| 20261108-154000 | `二战斗场次3/3` | `敌方单位还剩2名` | `回合数7回合` |
| v3-t3-all-cd | `战斗场次313` | `敌方单位还剩1名` | `回合数3回合` |
| v3-now | `战斗场次1/3` | `敌方单位还剩3名` | `回哈数何合`（读错） |

要点：**斜杠会被读成 1**，所以不能按 `X/Y` 切分，要逐字符取数字。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestParseWave(unittest.TestCase):
    def test_slash_read_as_one(self):
        """`2/3` 被 OCR 读成 `213` —— 仍要解出 2。"""
        from agent.battle.hud import parse_wave

        self.assertEqual(parse_wave("战斗场次213"), (2, 3))
        self.assertEqual(parse_wave("战斗场次313"), (3, 3))

    def test_clean_text(self):
        from agent.battle.hud import parse_wave

        self.assertEqual(parse_wave("战斗场次1/3"), (1, 3))
        self.assertEqual(parse_wave("战斗场次3/3"), (3, 3))

    def test_noise_prefix(self):
        """`二战斗场次3/3`：前面有噪声字也不影响。"""
        from agent.battle.hud import parse_wave

        self.assertEqual(parse_wave("二战斗场次3/3"), (3, 3))

    def test_unreadable(self):
        from agent.battle.hud import parse_wave

        self.assertEqual(parse_wave(""), (None, None))
        self.assertEqual(parse_wave("战斗场次"), (None, None))
        # 越界的数字不采信（HUD 只有 1~3 波）
        self.assertEqual(parse_wave("战斗场次9"), (None, None))


class TestParseEnemies(unittest.TestCase):
    def test_real_texts(self):
        from agent.battle.hud import parse_enemies

        for text, expect in (
            ("敌方单位还剩3名", 3),
            ("敌方单位还剩2名", 2),
            ("敌方单位还剩1名", 1),
            ("还第3名", 3),  # 「剩」被读成「第」
            ("还剩3名", 3),
        ):
            self.assertEqual(parse_enemies(text), expect, text)

    def test_unreadable(self):
        from agent.battle.hud import parse_enemies

        self.assertIsNone(parse_enemies(""))
        self.assertIsNone(parse_enemies("敌方单位"))

    def test_loose_single_number(self):
        """OCR 掉了「还」「剩」时，单个数字也认。"""
        from agent.battle.hud import parse_enemies

        self.assertEqual(parse_enemies("敌方单位3名"), 3)


class TestParseTurn(unittest.TestCase):
    def test_real_texts(self):
        from agent.battle.hud import parse_turn

        self.assertEqual(parse_turn("回合数2回合"), 2)
        self.assertEqual(parse_turn("回合数7回合"), 7)
        self.assertEqual(parse_turn("回合数3回合"), 3)

    def test_unreadable(self):
        from agent.battle.hud import parse_turn

        self.assertIsNone(parse_turn("回哈数何合"))


class TestWaveTracker(unittest.TestCase):
    """波次推断：HUD 优先，剩余敌人数兜底，同帧只推进一次。"""

    def test_hud_advances(self):
        from agent.battle.hud import BattleHud, WaveTracker

        t = WaveTracker()
        self.assertEqual(t.observe(BattleHud(wave=1, wave_total=3, enemies_left=3)), 1)
        self.assertEqual(t.observe(BattleHud(wave=2, wave_total=3, enemies_left=3)), 2)
        self.assertEqual(t.observe(BattleHud(wave=3, wave_total=3, enemies_left=2)), 3)
        self.assertEqual(t.history, [2, 3])

    def test_hud_never_goes_backwards(self):
        from agent.battle.hud import BattleHud, WaveTracker

        t = WaveTracker()
        t.observe(BattleHud(wave=3, wave_total=3))
        self.assertEqual(t.observe(BattleHud(wave=2, wave_total=3)), 3)

    def test_no_double_advance_on_same_frame(self):
        """HUD 说 2、剩余数也变大 → 只能推进到 2，不能到 3。"""
        from agent.battle.hud import BattleHud, WaveTracker

        t = WaveTracker()
        t.observe(BattleHud(wave=1, wave_total=3, enemies_left=1))
        self.assertEqual(t.observe(BattleHud(wave=2, wave_total=3, enemies_left=3)), 2)

    def test_enemies_rise_fallback(self):
        """HUD 波次读不出时，用「剩余敌人变大」兜底。"""
        from agent.battle.hud import BattleHud, WaveTracker

        t = WaveTracker()
        self.assertEqual(t.observe(BattleHud(wave=None, enemies_left=1)), 1)
        # 1 → 3 变大 = 换了一波
        self.assertEqual(t.observe(BattleHud(wave=None, enemies_left=3)), 2)
        # 3 → 2 变小 = 同一波，不动
        self.assertEqual(t.observe(BattleHud(wave=None, enemies_left=2)), 2)
        # 2 → 3 又变大 = 再换一波
        self.assertEqual(t.observe(BattleHud(wave=None, enemies_left=3)), 3)
        # 封顶 3
        self.assertEqual(t.observe(BattleHud(wave=None, enemies_left=3)), 3)

    def test_unreadable_frame_keeps_wave(self):
        from agent.battle.hud import BattleHud, WaveTracker

        t = WaveTracker()
        t.observe(BattleHud(wave=2, wave_total=3))
        self.assertEqual(t.observe(None), 2)
        self.assertEqual(t.observe(BattleHud()), 2)

    def test_wave_total_read_from_hud(self):
        from agent.battle.hud import BattleHud, WaveTracker

        t = WaveTracker()
        t.observe(BattleHud(wave=1, wave_total=4))
        self.assertEqual(t.max_wave, 4)


class TestReadHud(unittest.TestCase):
    """`read_hud` 接 OCR 函数，按三个窄 ROI 调用。"""

    def test_uses_three_rows(self):
        from agent.battle.hud import ROI_ENEMY, ROI_TURN, ROI_WAVE, read_hud

        calls = []

        def fake(roi):
            calls.append(roi)
            return {
                ROI_WAVE: "战斗场次2/3",
                ROI_ENEMY: "敌方单位还剩3名",
                ROI_TURN: "回合数2回合",
            }[roi]

        hud = read_hud(fake)
        self.assertEqual(calls, [ROI_WAVE, ROI_ENEMY, ROI_TURN])
        self.assertEqual((hud.wave, hud.wave_total, hud.enemies_left, hud.turn), (2, 3, 3, 2))

    def test_ocr_exception_is_tolerated(self):
        from agent.battle.hud import read_hud

        def boom(_roi):
            raise RuntimeError("ocr down")

        hud = read_hud(boom)
        self.assertIsNone(hud.wave)
        self.assertIsNone(hud.enemies_left)
        self.assertIsNone(hud.turn)


if __name__ == "__main__":
    unittest.main()


class TestBattleTrackerBridge(unittest.TestCase):
    """`BattleTracker.observe_hud` 桥接（防止有人改坏 runtime 与 HUD 的接线）。"""

    def test_observe_advances_wave(self):
        from agent.battle.hud import BattleHud
        from agent.battle.runtime import BattleTracker

        t = BattleTracker()
        t.observe_hud(BattleHud(wave=1, wave_total=3, enemies_left=3))
        self.assertEqual(t.wave, 1)
        t.observe_hud(BattleHud(wave=2, wave_total=3, enemies_left=3))
        self.assertEqual(t.wave, 2)
        t.observe_hud(BattleHud(wave=3, wave_total=3, enemies_left=1))
        self.assertEqual(t.wave, 3)

    def test_observe_none_keeps_wave(self):
        from agent.battle.runtime import BattleTracker

        t = BattleTracker(wave=2)
        t.observe_hud(None)
        self.assertEqual(t.wave, 2)

    def test_context_reflects_wave(self):
        from agent.battle.hud import BattleHud
        from agent.battle.runtime import BattleTracker

        t = BattleTracker()
        t.observe_hud(BattleHud(wave=2, wave_total=3))
        ctx = t.context()
        self.assertEqual(ctx.wave, 2)
