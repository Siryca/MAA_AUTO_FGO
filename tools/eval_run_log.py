"""评估战斗 run log 的 §3.2 过程判据。

用法：
    python tools/eval_run_log.py --log .probe/battle-run.jsonl
    python tools/eval_run_log.py --log x.jsonl --max-turns 40 --budget-ms 250
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", required=True)
    parser.add_argument("--max-turns", type=int, default=40)
    parser.add_argument("--budget-ms", type=float, default=250.0)
    args = parser.parse_args()

    from agent.qa.metrics import evaluate, load_events

    events, errors = load_events(Path(args.log))
    report = evaluate(events, max_turns=args.max_turns, budget_ms=args.budget_ms)
    report.parse_errors = errors

    print(f"=== §3.2 过程判据（{len(events)} 事件）===")
    for v in report.verdicts:
        print(f"  {'PASS' if v.passed else 'FAIL'}  {v.name:20} 实际={v.actual}  阈值={v.threshold}")
    for e in errors:
        print(f"  解析错误: {e}")
    print(report.describe())
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
