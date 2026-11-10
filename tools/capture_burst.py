"""战斗帧连拍：用于波次/敌方/回合数感知的标定与语料采集。

只截图，不点击游戏。界面切换全由人手动完成（或让游戏自动战斗）。

用法：
    python tools/capture_burst.py                          # 连拍 120 秒，间隔 0.5 秒
    python tools/capture_burst.py --seconds 60 --interval 0.3
    python tools/capture_burst.py --out captures/burst-x
    python tools/capture_burst.py --max 400 --interval 0.4

按 Ctrl+C 提前结束。输出 frame-0001.png ...（1280×720，与生产同链路）。

为什么需要连拍而不是单张：波次跃迁（敌人全灭 → 新敌人出现）只有 1~2 秒，
单张容易错过；连拍才能看清「敌人数量/站位/血条」在时间轴上的变化，
用来标定 wave_probe（ADR-005）。
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="战斗帧连拍（波次/敌方感知标定用）")
    parser.add_argument("--seconds", type=float, default=120.0, help="连拍时长（秒）")
    parser.add_argument("--interval", type=float, default=0.5, help="截图间隔（秒）")
    parser.add_argument("--out", help="输出目录（默认 captures/burst-<时间戳>）")
    parser.add_argument("--max", type=int, default=400, help="最大帧数上限")
    args = parser.parse_args(argv)

    out_dir = (
        Path(args.out)
        if args.out
        else ROOT / "captures" / f"burst-{time.strftime('%Y%m%d-%H%M%S')}"
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    from agent.device.controller import MaaDevice
    from agent.device.probe import probe_default_device

    info = probe_default_device()
    if info is None:
        print("未发现可用设备。请启动 MuMu 12 / 雷电 9 并进入游戏。")
        return 6

    device = MaaDevice(info)
    device.connect()
    print(f"设备：{info.label}  {info.address}")
    print(f"输出：{out_dir}")
    print(f"时长 {args.seconds}s  间隔 {args.interval}s  上限 {args.max} 帧")
    print("Ctrl+C 提前结束。\n")

    import cv2  # noqa: PLC0415

    start = time.perf_counter()
    count = 0
    try:
        while time.perf_counter() - start < args.seconds and count < args.max:
            t0 = time.perf_counter()
            frame = device.screencap()
            if frame is not None:
                count += 1
                cv2.imwrite(str(out_dir / f"frame-{count:04d}.png"), frame)
                if count % 10 == 0:
                    print(f"  {count} 帧  {time.perf_counter() - start:.1f}s")
            dt = args.interval - (time.perf_counter() - t0)
            if dt > 0:
                time.sleep(dt)
    except KeyboardInterrupt:
        print("\n已中断。")

    print(f"\n完成 {count} 帧 → {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
