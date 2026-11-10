"""模板导入与尺寸规范化。

解决的问题：模拟器原生 1600x900，但识别链路是 1280x720（MaaFW 的
display_short_side=720 会先缩放）。模板必须落在 1280x720 坐标系里，
否则尺寸对不上，匹配必然失败。

两种用法：

1) 你有一张 1600x900 的截图，知道框选坐标
   python tools/import_template.py --src shot.png --box 330,690,340,60 \
       --src-width 1600 --out home/home_banner

2) 你已用截图工具框选并存成小图（尺寸是 1600 空间里的）
   python tools/import_template.py --file banner_275x62.png \
       --src-width 1600 --out home/home_banner

工具会按 1280/1600=0.8 把坐标与尺寸换算到 1280x720 空间，再保存。
如果小图已经是 1280 空间的，加 --src-width 1280 或省略（默认 1280）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TARGET_WIDTH = 1280
TARGET_HEIGHT = 720
IMAGE_ROOT = ROOT / "assets" / "resource" / "base" / "image"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", help="整张截图路径（配合 --box）")
    parser.add_argument("--box", help="框选坐标 x,y,w,h（在 src 上的像素）")
    parser.add_argument("--file", help="已裁好的小图路径")
    parser.add_argument("--src-width", type=int, default=TARGET_WIDTH,
                        help="来源图宽度，1600 表示原生分辨率，1280 表示已归一化")
    parser.add_argument("--out", required=True, help="输出模板名，如 home/home_banner")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    import cv2

    if not args.src and not args.file:
        print("需要 --src + --box，或 --file")
        return 2

    scale = TARGET_WIDTH / args.src_width
    print(f"来源宽度 {args.src_width} → 目标 {TARGET_WIDTH}，缩放 {scale:.3f}")

    if args.file:
        crop = cv2.imread(args.file)
        if crop is None:
            print(f"无法读取: {args.file}")
            return 2
        source_desc = f"{args.file} {crop.shape[1]}x{crop.shape[0]}"
    else:
        if not args.box:
            print("--src 需要配合 --box")
            return 2
        try:
            x, y, w, h = (int(v) for v in args.box.split(","))
        except ValueError:
            print("--box 格式应为 x,y,w,h")
            return 2
        image = cv2.imread(args.src)
        if image is None:
            print(f"无法读取: {args.src}")
            return 2
        height, width = image.shape[:2]
        if x < 0 or y < 0 or x + w > width or y + h > height:
            print(f"框选越界：图 {width}x{height}，请求 ({x},{y},{w},{h})")
            return 2
        crop = image[y:y+h, x:x+w]
        source_desc = f"{args.src} 上的 ({x},{y},{w},{h})"

    if abs(scale - 1.0) > 1e-6:
        new_w = max(1, round(crop.shape[1] * scale))
        new_h = max(1, round(crop.shape[0] * scale))
        crop = cv2.resize(crop, (new_w, new_h), interpolation=cv2.INTER_AREA)

    out_path = IMAGE_ROOT / f"{args.out}.png"
    print(f"来源: {source_desc}")
    print(f"输出: {out_path}  {crop.shape[1]}x{crop.shape[0]}")

    if args.dry_run:
        print("（dry-run，未写入）")
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), crop)
    print("已保存。建议随后跑 tools/validate_templates.py 验证。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
