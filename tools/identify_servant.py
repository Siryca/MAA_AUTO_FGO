"""识别截图中的从者身份。

用法：
    # 详情页立绘（默认几何，自动小范围搜索）
    python tools/identify_servant.py --image shot.png

    # 指定裁切块
    python tools/identify_servant.py --image shot.png --crop 525,255,200

    # 只看 top N
    python tools/identify_servant.py --image shot.png --top 5

    # 不用缓存，强制重建索引
    python tools/identify_servant.py --image shot.png --rebuild
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--crop", help="x,y,size；不给则按详情页几何搜索")
    parser.add_argument("--top", type=int, default=3)
    parser.add_argument("--image-root", default=str(ROOT / "assets" / "resource" / "base" / "image"))
    parser.add_argument("--cache-dir", default=str(ROOT / "data" / "index"))
    parser.add_argument("--rebuild", action="store_true", help="忽略缓存")
    args = parser.parse_args()

    from agent.infra.imaging import load_image
    from agent.vision.servant import MIN_MARGIN, MIN_SCORE, ServantLibrary

    frame = load_image(args.image)
    print(f"图片 {frame.shape[1]}x{frame.shape[0]}")

    cache_dir = None if args.rebuild else args.cache_dir
    started = time.perf_counter()
    library = ServantLibrary(args.image_root, cache_dir=cache_dir)
    cost = (time.perf_counter() - started) * 1000
    source = "重建索引" if library.build_ms >= 0 else "命中缓存"
    print(
        f"立绘库 {len(library)} 张 / {len(library.servant_ids())} 个从者，"
        f"{source} {cost:.0f} ms（构建 {library.build_ms:.0f} ms）"
    )

    if args.crop:
        x, y, size = (int(v) for v in args.crop.split(","))
        started = time.perf_counter()
        ranked = library.rank(frame[y : y + size, x : x + size], top=args.top)
        cost = (time.perf_counter() - started) * 1000
        print(f"\n裁切 ({x},{y},{size}) 单次打分 {cost:.0f} ms")
        for sid, variant, s in ranked:
            print(f"  {sid:<10}{s:.4f}  {variant}")
        if not ranked:
            print("未识别到")
            return 1
        best = ranked[0][2] - (ranked[1][2] if len(ranked) > 1 else 0.0)
        ok = ranked[0][2] >= MIN_SCORE and best >= MIN_MARGIN
        print(f"\n差值 {best:.4f}  阈值 {MIN_SCORE}/{MIN_MARGIN} → {'采信' if ok else 'unknown'}")
        return 0 if ok else 1

    started = time.perf_counter()
    hit = library.identify_detail_panel(frame)
    cost = (time.perf_counter() - started) * 1000
    if hit is None:
        print("未识别到")
        return 1
    print(f"\n搜索耗时 {cost:.0f} ms  搜索窗口 {hit.grid}")
    print(f"  {hit.describe()}")
    return 0 if hit.accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
