"""模板验证：按「模板清单」判定，而不是拿模板去所有截图上盲试。

判定模型（这是本工具的核心）：
    一个模板只有在「它该出现的那一页」上才有可判定性。
    模板不在某张截图里 → 那是截图的缺口，标 SKIP，不是模板的缺陷。

    hit          = 在 host 页面上的最高分
    noise_floor  = 在非 host 页面上的最高分（误命中风险）
    threshold    = 该模板的独立阈值，来自清单（= noise_floor + 裕度）

    PASS    hit >= threshold 且 noise_floor < threshold
    FAIL    hit < threshold（模板坏了 / 页面状态不对）
    RISK    noise_floor >= threshold（阈值不够，会在别的页面误命中）
    SKIP    host 页面尚未采集，无从判定
    REJECT  已知不可用（如整屏模板），保留为反例

用法：
    python tools/validate_templates.py                    # 按清单全量验证
    python tools/validate_templates.py --only 菜单.png back.png
    python tools/validate_templates.py --update           # 把实测值写回清单
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MANIFEST = ROOT / "assets" / "resource" / "base" / "templates.json"
IMAGE_ROOT = ROOT / "assets" / "resource"
_DATED = re.compile(r"^\d{8}-\d{6}$")


def latest_captures() -> Path | None:
    """取最新的采集目录。

    只认 `YYYYMMDD-HHMMSS` 这种命名的目录：`captures/verify` 之类的工作目录
    会在每次运行时被写入，mtime 永远最新，但它不是一套完整的页面采集。
    """
    base = ROOT / "captures"
    if not base.is_dir():
        return None
    dated = [
        d for d in base.iterdir()
        if d.is_dir() and _DATED.match(d.name)
    ]
    if not dated:
        return None
    return max(dated, key=lambda d: d.name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--captures", help="截图目录，默认取 captures 下最新")
    parser.add_argument("--manifest", default=str(MANIFEST))
    parser.add_argument("--only", nargs="*", default=[], help="只验证这些模板名")
    parser.add_argument("--update", action="store_true", help="把实测值写回清单")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    import cv2
    import numpy as np

    from agent.infra.imaging import load_image

    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        print(f"清单不存在: {manifest_path}")
        return 2
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    cap_dir = Path(args.captures) if args.captures else latest_captures()
    if cap_dir is None or not cap_dir.is_dir():
        print("找不到截图目录。先跑 tools/capture_screens.py")
        return 2

    screens = {}
    for path in sorted(cap_dir.glob("*.png")):
        try:
            screens[path.stem] = load_image(str(path))
        except Exception as exc:  # noqa: BLE001
            print(f"  跳过 {path.name}: {exc}")

    def green_mask_of(tpl):
        b, g, r = tpl[:, :, 0].astype(int), tpl[:, :, 1].astype(int), tpl[:, :, 2].astype(int)
        green = (g > 180) & (r < 120) & (b < 120)
        if float(green.mean()) < 0.15:
            return None
        return np.where(green, 0, 255).astype(np.uint8)

    def score(screen, tpl):
        if tpl.shape[0] > screen.shape[0] or tpl.shape[1] > screen.shape[1]:
            return 0.0
        mask = green_mask_of(tpl)
        if mask is not None:
            try:
                return float(cv2.matchTemplate(screen, tpl, cv2.TM_CCORR_NORMED, mask=mask).max())
            except cv2.error:
                pass
        return float(cv2.matchTemplate(screen, tpl, cv2.TM_CCOEFF_NORMED).max())

    entries = manifest["templates"]
    picked = {k: v for k, v in entries.items() if not args.only or k in args.only}
    if not picked:
        print("没有匹配的模板")
        return 2

    print(f"截图目录: {cap_dir}   已采集页面: {', '.join(sorted(screens))}")
    print(f"{'模板':<40}{'状态':<8}{'hit':<8}{'noise':<8}{'阈值':<7}说明")
    print("-" * 104)

    failures: list[str] = []
    skips: list[str] = []

    for name, meta in picked.items():
        layer = meta.get("layer", "base")
        path = IMAGE_ROOT / layer / "image" / name
        if not path.is_file():
            path = IMAGE_ROOT / "base" / "image" / name

        status = meta.get("status", "unverified")
        host = meta.get("host", [])
        threshold = meta.get("threshold")

        if status == "rejected":
            print(f"{name:<40}{'REJECT':<8}{'-':<8}{'-':<8}{'-':<7}{meta.get('note', '')[:40]}")
            continue

        if not path.is_file():
            print(f"{name:<40}{'MISSING':<8}{'-':<8}{'-':<8}{'-':<7}文件不存在: {path}")
            failures.append(f"{name}: 文件不存在")
            continue

        try:
            tpl = load_image(str(path))
        except Exception as exc:  # noqa: BLE001
            print(f"{name:<40}{'BROKEN':<8}{'-':<8}{'-':<8}{'-':<7}{exc}")
            failures.append(f"{name}: 无法解码")
            continue

        captured_host = [p for p in host if p in screens]
        all_scores = {p: score(screens[p], tpl) for p in screens}
        hit = max((all_scores[p] for p in captured_host), default=0.0)
        noise = max((v for p, v in all_scores.items() if p not in host), default=0.0)

        # 未验证项一律不判：它们的宿主页面要么没采，要么采到的状态不对。
        # 但如果声明的 host 已经采了却又命中不了，说明 host 声明本身有问题，值得报出来。
        if status != "verified":
            if captured_host and hit >= 0.90:
                note = f"在 {host} 命中 {hit:.4f}，可提升为 verified"
            elif captured_host:
                note = f"host {','.join(captured_host)} 已采集但仅 {hit:.4f}，状态不符或 host 声明有误"
            else:
                note = f"host 未采集: {','.join(host)}"
            print(f"{name:<40}{'SKIP':<8}{hit:<8.4f}{noise:<8.4f}{str(threshold or '-'):<7}{note}")
            skips.append(name)
            continue

        if not captured_host:
            print(f"{name:<40}{'SKIP':<8}{'-':<8}{'-':<8}{str(threshold or '-'):<7}"
                  f"标注为 verified 但 host 未采集: {','.join(host)}")
            skips.append(name)
            continue

        if threshold is None:
            print(f"{name:<40}{'NO-THR':<8}{hit:<8.4f}{noise:<8.4f}{'-':<7}缺阈值，无法判定")
            failures.append(f"{name}: 缺阈值")
            continue

        if hit < threshold:
            verdict, note = "FAIL", f"hit {hit:.4f} < {threshold}"
            failures.append(f"{name}: {note}")
        elif noise >= threshold:
            verdict, note = "RISK", f"噪声底 {noise:.4f} >= 阈值 {threshold}"
            failures.append(f"{name}: {note}")
        else:
            verdict = "PASS"
            note = f"裕度 {hit - max(noise, 0):.4f}"

        if args.update:
            meta.setdefault("measured", {})
            meta["measured"]["hit"] = round(hit, 4)
            meta["measured"]["noise_floor"] = round(noise, 4)

        print(f"{name:<40}{verdict:<8}{hit:<8.4f}{noise:<8.4f}{threshold:<7}{note}")

    if args.update:
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"\n实测值已写回 {manifest_path.name}")

    print()
    if failures:
        print(f"失败 {len(failures)} 项：")
        for item in failures:
            print(f"  - {item}")
    if skips:
        print(f"跳过 {len(skips)} 项（对应页面尚未采集，不算失败）")
        pend = manifest.get("pending_captures", [])
        if pend:
            print("  待补采集：")
            for item in pend:
                print(f"    · {item['page']}: {item['why']}")
    if not failures:
        print("已验证的模板全部通过。")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
