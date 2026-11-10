"""裁剪工具。用于从界面截图里裁模板图，支持放大预览。

用法：
    python tools/crop.py <源图> <x> <y> <w> <h> <输出> [--scale 3] [--grid 20]

--grid 会在放大图上叠加网格线并标注坐标，便于对齐。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("src")
    parser.add_argument("x", type=int)
    parser.add_argument("y", type=int)
    parser.add_argument("w", type=int)
    parser.add_argument("h", type=int)
    parser.add_argument("out")
    parser.add_argument("--scale", type=int, default=1)
    parser.add_argument("--grid", type=int, default=0, help="网格间距（原始像素）")
    args = parser.parse_args(argv)

    import cv2

    image = cv2.imread(str(args.src))
    if image is None:
        print(f"无法读取: {args.src}")
        return 1

    height, width = image.shape[:2]
    x2, y2 = args.x + args.w, args.y + args.h
    if args.x < 0 or args.y < 0 or x2 > width or y2 > height:
        print(f"裁剪区域越界: 图 {width}x{height}，请求 ({args.x},{args.y},{args.w},{args.h})")
        return 2

    crop = image[args.y:y2, args.x:x2].copy()

    if args.scale > 1:
        crop = cv2.resize(
            crop, (crop.shape[1] * args.scale, crop.shape[0] * args.scale),
            interpolation=cv2.INTER_NEAREST,
        )

    if args.grid > 0:
        step = args.grid * args.scale
        for gx in range(0, crop.shape[1], step):
            cv2.line(crop, (gx, 0), (gx, crop.shape[0]), (0, 255, 0), 1)
            cv2.putText(crop, str(args.x + gx // args.scale), (gx + 2, 12),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 255, 0), 1)
        for gy in range(0, crop.shape[0], step):
            cv2.line(crop, (0, gy), (crop.shape[1], gy), (0, 255, 0), 1)
            cv2.putText(crop, str(args.y + gy // args.scale), (2, gy + 12),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 255, 0), 1)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), crop)
    print(f"{out}  {crop.shape[1]}x{crop.shape[0]}  (源区域 {args.w}x{args.h} @ {args.x},{args.y})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
