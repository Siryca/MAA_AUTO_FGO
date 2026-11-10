"""点击链路实测：截图 → 点击 → 截图 → 像素差验证。

为什么需要它：
    `post_click` 返回 succeeded 只代表**命令下发成功**，不代表游戏真的响应了。
    坐标算错（逻辑分辨率 vs 设备真实分辨率）、输入方式没生效、点到不可点区域，
    这几种情况下 post_click 一样返回成功。唯一可靠的证据是前后两帧有像素差。

用法：
    # 先空跑看坐标落在哪，不点击
    python tools/tap_probe.py --x 640 --y 620 --dry-run

    # 实测一次点击
    python tools/tap_probe.py --x 640 --y 620

    # 连点一串坐标（按顺序执行，每个点各自验证）
    python tools/tap_probe.py --x 640 --y 620 --x 640 --y 400

    # 测滑动
    python tools/tap_probe.py --swipe 1100,600,300,600

输出：captures/tap-<时间戳>/ 下有 before.png / after.png / diff.png + result.json
退出码：0=检测到变化  3=无变化（点击未生效）  6=设备不可用  2=参数错误

注意：这会真实操作游戏。只在安全界面（标题页/主界面）用，别对着会消耗资源的
按钮跑——本工具不做业务级安全判断，坐标由你负责。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 变化判定的阈值：diff 像素占比超过这个值才算「画面真的变了」。
# 0.2% 是实测出来的：低于它的多是渐变/粒子动画的轻微抖动（如标题页光效），
# 高于它的基本是真实的界面切换。设太高会漏判，太低会把动画噪声当成功。
CHANGE_RATIO = 0.002
# 单像素差超过这个值才计入变化，压掉压缩噪声与 1~2 级的亮度抖动。
PIXEL_DELTA = 24


def _decode(frame) -> "object":
    """MaaDevice.screencap 返回 BGR ndarray，统一成 ndarray。"""
    return frame


def _diff_stats(before, after) -> dict:
    """算两帧差异。形状不一致直接视为「全变」（很可能分辨率变了）。"""
    import cv2
    import numpy as np

    if before.shape != after.shape:
        return {
            "shape_changed": True,
            "changed_pixels": int(before.size),
            "total_pixels": int(before.size),
            "changed_ratio": 1.0,
            "max_delta": 255,
            "mean_delta": 255.0,
        }

    diff = cv2.absdiff(before, after)
    if diff.ndim == 3:
        diff = diff.max(axis=2)
    mask = diff > PIXEL_DELTA
    changed = int(np.count_nonzero(mask))
    total = int(mask.size)
    return {
        "shape_changed": False,
        "changed_pixels": changed,
        "total_pixels": total,
        "changed_ratio": changed / total if total else 0.0,
        "max_delta": int(diff.max()) if diff.size else 0,
        "mean_delta": float(diff.mean()) if diff.size else 0.0,
        "_mask": mask,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="点击/滑动链路实测")
    parser.add_argument("--x", type=int, action="append", default=[], help="点击 x 坐标（可重复，与 --y 配对）")
    parser.add_argument("--y", type=int, action="append", default=[], help="点击 y 坐标（可重复）")
    parser.add_argument("--swipe", action="append", default=[], help="滑动 x1,y1,x2,y2（可重复）")
    parser.add_argument("--wait", type=float, default=1.0, help="动作后等待秒数（默认 1.0）")
    parser.add_argument("--dry-run", action="store_true", help="只截图并画坐标，不点击")
    parser.add_argument("--out", help="输出目录（默认 captures/tap-<时间戳>）")
    args = parser.parse_args(argv)

    if len(args.x) != len(args.y):
        print(f"--x 与 --y 数量不匹配：{len(args.x)} vs {len(args.y)}")
        return 2
    if not args.x and not args.swipe:
        print("至少给一组 --x/--y 或 --swipe")
        return 2

    import cv2

    from agent.device.controller import MaaDevice
    from agent.device.probe import probe_default_device

    info = probe_default_device()
    if info is None:
        print("未发现可用设备。请启动模拟器实例。")
        return 6

    device = MaaDevice(info)
    device.connect()
    width, height = device.image_size()
    print(f"设备：{info.label}  {info.address}")
    print(f"画面：{width}x{height}（点按坐标按此逻辑分辨率给）")

    out_dir = Path(args.out) if args.out else ROOT / "captures" / time.strftime("tap-%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict] = []

    def snapshot(tag: str):
        frame = _decode(device.screencap())
        cv2.imwrite(str(out_dir / f"{tag}.png"), frame)
        return frame

    def check_coord(x: int, y: int) -> bool:
        if 0 <= x < width and 0 <= y < height:
            return True
        print(f"  [错误] 坐标 ({x},{y}) 超出画面 {width}x{height}")
        return False

    # ---- 空跑：只画坐标 ----
    if args.dry_run:
        frame = snapshot("dryrun")
        for i, (x, y) in enumerate(zip(args.x, args.y), start=1):
            if not check_coord(x, y):
                continue
            marked = frame.copy()
            cv2.drawMarker(marked, (x, y), (0, 0, 255), cv2.MARKER_CROSS, 40, 2)
            cv2.putText(marked, f"#{i} ({x},{y})", (min(x + 12, width - 200), max(y - 12, 20)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        cv2.imwrite(str(out_dir / "marked.png"), marked)
        print(f"\n空跑完成，坐标已标注：{out_dir / 'marked.png'}")
        return 0

    # ---- 逐动作执行 ----
    before = snapshot("before")
    actions: list[dict] = [{"type": "tap", "x": x, "y": y} for x, y in zip(args.x, args.y)]
    for spec in args.swipe:
        parts = [p.strip() for p in spec.split(",")]
        if len(parts) != 4:
            print(f"--swipe 格式应为 x1,y1,x2,y2：{spec}")
            return 2
        x1, y1, x2, y2 = (int(p) for p in parts)
        actions.append({"type": "swipe", "x1": x1, "y1": y1, "x2": x2, "y2": y2})

    overall_ok = True
    for index, act in enumerate(actions, start=1):
        label = act["type"] if act["type"] == "swipe" else f"tap({act['x']},{act['y']})"
        if act["type"] == "tap":
            if not check_coord(act["x"], act["y"]):
                overall_ok = False
                continue
            ok = device.click(act["x"], act["y"])
        else:
            ok = device.swipe(act["x1"], act["y1"], act["x2"], act["y2"])

        time.sleep(args.wait)
        after = snapshot(f"after{index}")
        stats = _diff_stats(before, after)

        changed = stats["changed_ratio"] >= CHANGE_RATIO
        mark = "画面有变化 → 点击生效" if changed else "画面无变化 → 点击未生效"
        print(
            f"[{index}/{len(actions)}] {label}  post_click={ok}  "
            f"diff={stats['changed_ratio'] * 100:.2f}%  {mark}"
        )

        diff_vis = None
        if "_mask" in stats:
            mask = stats.pop("_mask")
            diff_vis = cv2.cvtColor(
                (mask.astype("uint8") * 255), cv2.COLOR_GRAY2BGR
            )
            cv2.imwrite(str(out_dir / f"diff{index}.png"), diff_vis)

        results.append({"action": act, "post_ok": ok, **stats, "changed": changed})
        overall_ok = overall_ok and changed
        before = after  # 下一次对比的基准

    (out_dir / "result.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("=" * 60)
    print(f"输出目录：{out_dir}")
    print(f"结论：{'点击链路可用（画面确实响应了）' if overall_ok else '有动作未引起画面变化，需排查'}")
    return 0 if overall_ok else 3


if __name__ == "__main__":
    raise SystemExit(main())
