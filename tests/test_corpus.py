"""验收层测试：语料库模型 + §3.2 过程判据。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestCorpusModel(unittest.TestCase):
    def test_stats_and_gate(self):
        from agent.qa.corpus import Assertion, Corpus, CorpusFrame

        frames = []
        for i in range(45):
            domain = "battle" if i < 26 else "home"
            frames.append(
                CorpusFrame(
                    path=f"tests/fixtures/captures/x/{i}.png",
                    domain=domain,
                    assertions=(
                        Assertion(kind="phase", expect="card"),
                        Assertion(kind="template", target="t.png", expect=True, negative=True),
                    ),
                    verified=True,
                )
            )
        corpus = Corpus(frames=frames)
        s = corpus.stats()
        self.assertEqual(s["verified_frames"], 45)
        self.assertEqual(s["battle_frames"], 26)
        self.assertEqual(s["negative_ratio"], 1.0)
        self.assertTrue(all(corpus.gate().values()))

    def test_gate_fails_below_minimum(self):
        from agent.qa.corpus import Corpus, CorpusFrame

        corpus = Corpus(frames=[CorpusFrame(path="a.png", domain="battle", verified=True)])
        gate = corpus.gate()
        self.assertFalse(gate["verified_min"])
        self.assertFalse(gate["battle_min"])
        self.assertFalse(gate["negative_ratio"])

    def test_save_load_roundtrip(self):
        from agent.qa.corpus import Assertion, Corpus, CorpusFrame, load_corpus, save_corpus

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "corpus.json"
            c = Corpus(
                frames=[
                    CorpusFrame(
                        path="tests/fixtures/captures/a.png",
                        domain="battle",
                        assertions=(Assertion(kind="hand", expect="RBBRB"),),
                        verified=True,
                        origin="measured",
                    )
                ]
            )
            save_corpus(c, p)
            loaded = load_corpus(p)
            self.assertEqual(len(loaded.frames), 1)
            self.assertEqual(loaded.frames[0].assertions[0].expect, "RBBRB")
            self.assertTrue(loaded.frames[0].verified)

    def test_reject_bad_schema_version(self):
        from agent.qa.corpus import load_corpus

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.json"
            p.write_text(json.dumps({"schema_version": 99, "frames": []}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_corpus(p)


class TestMetrics(unittest.TestCase):
    def _good_events(self):
        from agent.qa.metrics import BattleEvent as E

        return [
            E("phase", ("card", "card"), 1),
            E("phase", ("skill", "skill"), 1),
            E("turn", 1, 1),
            E("turn", 2, 2),
            E("turn", 3, 3),
            E("end", "win", 3),
            E("perception_ms", 100.0, 1),
            E("perception_ms", 120.0, 2),
            E("perception_ms", 110.0, 3),
            E("battle_duration", 65.0, 3),
        ]

    def test_all_pass(self):
        from agent.qa.metrics import evaluate

        r = evaluate(self._good_events(), max_turns=40, budget_ms=250)
        self.assertTrue(r.ok, r.describe())
        self.assertEqual(len(r.verdicts), 7)

    def test_phase_mismatch_fails(self):
        from agent.qa.metrics import BattleEvent, evaluate

        events = self._good_events()
        events.append(BattleEvent("phase", ("card", "skill"), 2))
        r = evaluate(events, max_turns=40, budget_ms=250)
        self.assertFalse(r.ok)
        self.assertIn("阶段误判次数", [v.name for v in r.failures])

    def test_unknown_end_state_fails(self):
        from agent.qa.metrics import BattleEvent, evaluate

        events = self._good_events()
        events[-2] = BattleEvent("end", "unknown", 3)
        events.insert(5, BattleEvent("end", "unknown", 3))
        r = evaluate(events, max_turns=40, budget_ms=250)
        self.assertFalse(r.ok)

    def test_p95_over_budget_fails(self):
        from agent.qa.metrics import BattleEvent, evaluate

        events = [e for e in self._good_events() if e.type != "perception_ms"]
        events += [BattleEvent("perception_ms", 900.0, i) for i in range(10)]
        r = evaluate(events, max_turns=40, budget_ms=250)
        self.assertFalse(r.ok)
        self.assertIn("单帧感知 P95(ms)", [v.name for v in r.failures])

    def test_missing_data_fails_not_silently_pass(self):
        from agent.qa.metrics import evaluate

        # 只有 phase 事件：回合数/结束态/耗时等缺数据必须判失败
        r = evaluate([self._good_events()[0]], max_turns=40, budget_ms=250)
        self.assertFalse(r.ok)
        self.assertGreaterEqual(len(r.failures), 4)

    def test_jsonl_roundtrip_and_bad_line(self):
        from agent.qa.metrics import evaluate, load_events

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "run.jsonl"
            lines = [
                json.dumps({"type": e.type, "value": e.value, "turn": e.turn})
                for e in self._good_events()
            ]
            lines.append("{broken json")
            p.write_text("\n".join(lines), encoding="utf-8")
            events, errors = load_events(p)
            self.assertEqual(len(events), 10)
            self.assertEqual(len(errors), 1)
            r = evaluate(events, max_turns=40, budget_ms=250)
            r.parse_errors = errors
            self.assertFalse(r.ok, "有坏行时整体应判失败")


if __name__ == "__main__":
    unittest.main()
