"""实测「截图 + 识别」循环的真实速度。

分开测三件事，否则结论会混在一起：
    1. 纯截图           —— 决定轮询上限的硬瓶颈
    2. 单模板全屏匹配   —— 匹配成本随模板数线性增长
    3. 多模板 ROI 匹配  —— 我们实际采用的配置

用法：
    G:\\FGO_Auto\\MaaFGO\\python\\python.exe tools\\bench_recognition.py
    ... --rounds 60 --page home
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=40)
    parser.add_argument("--page", default="home", help="用哪一页的 host 模板做基准")
    parser.add_argument("--manifest", default=str(ROOT / "assets" / "resource" / "base" / "templates.json"))
    parser.add_argument("--image-root", default=str(ROOT / "assets" / "resource"))
    args = parser.parse_args(argv)

    from agent.device.controller import MaaDevice
    from agent.device.frame_source import DeviceFrameSource
    from agent.device.probe import probe_default_device
    from agent.infra.imaging import load_image
    from agent.vision.matcher import TemplateLibrary

    lib = TemplateLibrary(args.manifest, args.image_root)
    names = lib.for_page(args.page)
    if not names:
        print(f"页面 {args.page} 没有绑定模板")
        return 2

    info = probe_default_device()
    if info is None:
        print("未发现可用设备")
        return 6
    device = MaaDevice(info)
    device.connect()
    source = DeviceFrameSource(device)

    print(f"设备: {info.label}  {info.address}")
    print(f"页面: {args.page}   候选模板 {len(names)} 个: {', '.join(names)}\n")

    # 1. 纯截图
    source.capture()
    screencap_ms = []
    for _ in range(args.rounds):
        t0 = time.perf_counter()
        frame = source.capture()
        screencap_ms.append((time.perf_counter() - t0) * 1000)
    if frame.image is None:
        print("截图失败，无法继续")
        return 1
    _report("纯截图", screencap_ms)

    image = frame.image

    # 2. 单模板全屏匹配（把 roi 去掉）
    spec = lib.spec(names[0])
    full_ms = []
    for _ in range(args.rounds):
        t0 = time.perf_counter()
        lib.match(image, names[0], roi=(0, 0, image.shape[1], image.shape[0]))
        full_ms.append((time.perf_counter() - t0) * 1000)
    _report(f"单模板全屏匹配（{names[0]}）", full_ms)

    # 3. 多模板 ROI 匹配（实际配置）
    roi_ms = []
    for _ in range(args.rounds):
        t0 = time.perf_counter()
        lib.match_many(image, names)
        roi_ms.append((time.perf_counter() - t0) * 1000)
    _report(f"{len(names)} 模板 ROI 匹配", roi_ms)

    # 4. 完整循环：截图 + 识别
    cycle_ms = []
    for _ in range(args.rounds):
        t0 = time.perf_counter()
        f = source.capture()
        if f.image is not None:
            lib.match_many(f.image, names, seq=f.seq, ts=f.ts)
        cycle_ms.append((time.perf_counter() - t0) * 1000)
    _report("完整循环（截图+识别）", cycle_ms)

    p50 = statistics.median(cycle_ms)
    print(f"\n等效帧率: {1000 / p50:.1f} 帧/秒（按中位数）")
    print(f"对比固定 1 秒轮询: 快 {1000 / p50:.0f} 倍")
    print(f"\n模板声明值 roi: {spec.roi}")
    return 0


def _report(label: str, samples: list[float]) -> None:
    samples = sorted(samples)
    p50 = statistics.median(samples)
    p95 = samples[int(len(samples) * 0.95) - 1]
    print(f"{label:<34} 均值 {statistics.fmean(samples):7.2f} ms   "
          f"中位 {p50:7.2f} ms   p95 {p95:7.2f} ms   最小 {samples[0]:6.2f} ms")


if __name__ == "__main__":
    sys.exit(main())
