"""零容忍回放：逐帧执行语料断言，输出 §3.1 门判定。

任一 verified 帧断言失败即 FAIL（零容忍）；计数门（verified ≥40 / battle ≥25 /
负样本 ≥30%）单独判定，避免「删帧通过」。

用法：
    python tools/replay_corpus.py
    python tools/replay_corpus.py --report-json .probe/replay.json
    python tools/replay_corpus.py --show-failures 20
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", default=str(ROOT / "assets" / "qa" / "corpus.json"))
    parser.add_argument("--report-json", help="把报告写成 JSON")
    parser.add_argument("--show-failures", type=int, default=10)
    args = parser.parse_args()

    from agent.infra.imaging import load_image
    from agent.qa.corpus import AssertionRunner, load_corpus, replay

    image_root = ROOT / "assets" / "resource" / "base" / "image"
    templates_json = ROOT / "assets" / "resource" / "base" / "templates.json"
    resource_root = ROOT / "assets" / "resource"

    corpus = load_corpus(Path(args.corpus))
    runner = AssertionRunner(image_root, templates_json, resource_root)
    report = replay(corpus, runner, load_image, ROOT)

    print("=== 语料回放 ===")
    print(report.describe())
    for name, passed in report.gate.items():
        print(f"  {'PASS' if passed else 'FAIL'}  计数门 {name}")
    if report.missing_frames:
        print(f"  缺失帧 {len(report.missing_frames)}: {report.missing_frames[:3]}")
    if report.failures:
        print(f"\n失败断言（最多显示 {args.show_failures} 条）:")
        for r in report.failures[: args.show_failures]:
            print(f"  {r.frame}  {r.assertion.describe()}")
            print(f"      实际={r.actual}  {r.error}")

    if args.report_json:
        out = Path(args.report_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "ok": report.ok,
            "stats": report.stats,
            "gate": report.gate,
            "failures": [
                {
                    "frame": r.frame,
                    "kind": r.assertion.kind,
                    "target": r.assertion.target,
                    "expect": r.assertion.expect,
                    "negative": r.assertion.negative,
                    "actual": r.actual,
                    "error": r.error,
                }
                for r in report.failures
            ],
            "missing_frames": report.missing_frames,
        }
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n报告已写入 {out}")

    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
