"""离线体检：拿已抓的截图跑一遍安全停止判定，看白名单够不够用。

为什么要这个工具：ADR-003 的软停阈值是「认不出的画面持续 25s」。白名单
少一条锚点，实机就会在正常页面上软停。白名单的正确性不能靠手数，只能拿
真实截图跑一遍看分布——这个脚本就是那把尺子。

用法：
    python tools/safety_report.py
    python tools/safety_report.py --captures tests/fixtures/captures --json

判据（人工看，不设门）：
- HARD_STOP 出现在 captures 里 → 说明这批截图里有付费/危险界面，属预期外，要查；
- UNKNOWN 比例高 → 白名单缺锚点，或这批截图是过场/加载/宝具动画（正常）。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description="安全停止判定的截图体检")
    parser.add_argument(
        "--captures",
        default=str(ROOT / "tests" / "fixtures" / "captures"),
        help="截图目录（递归）",
    )
    parser.add_argument("--json", action="store_true", help="以 JSON 输出")
    args = parser.parse_args()

    from agent.infra.imaging import load_image
    from agent.infra.paths import paths as get_paths
    from agent.safety.guard import classify, build_thresholds, build_whitelist
    from agent.vision.matcher import TemplateLibrary

    app = get_paths()
    library = TemplateLibrary(
        app.resource / "base" / "templates.json",
        app.resource,
        image_roots=(app.resource, app.hot_resource),
        overlay_manifest=app.hot_resource / "base" / "templates.json",
    )
    whitelist = build_whitelist(library)
    thresholds = build_thresholds(library)

    folder = Path(args.captures)
    files = sorted(folder.rglob("*.png"))
    if not files:
        print(f"没有找到截图：{folder}")
        return 1

    rows: list[dict[str, str]] = []
    for path in files:
        image = load_image(str(path))
        if image is None:
            rows.append({"file": str(path.relative_to(folder)), "verdict": "unreadable"})
            continue
        decision = classify(image, library, whitelist=whitelist, thresholds=thresholds)
        rows.append(
            {
                "file": str(path.relative_to(folder)),
                "verdict": decision.verdict.value,
                "page": decision.page or "",
                "template": decision.template or "",
                "score": f"{decision.score:.3f}",
            }
        )

    counts = Counter(r["verdict"] for r in rows)
    pages = Counter(r["page"] for r in rows if r["page"])
    unknown = [r["file"] for r in rows if r["verdict"] == "unknown"]

    if args.json:
        print(
            json.dumps(
                {
                    "total": len(rows),
                    "counts": dict(counts),
                    "pages": dict(pages),
                    "unknown": unknown,
                    "rows": rows,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print(f"截图 {len(rows)} 张：{dict(counts)}")
    print("识别到的页面：" + ", ".join(f"{p}={n}" for p, n in pages.most_common()))
    if unknown:
        print(f"未识别 {len(unknown)} 张：")
        for name in unknown:
            print(f"  - {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
