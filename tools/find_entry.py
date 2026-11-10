"""在主界面列表里找到指定入口（默认迦勒底之门），可选直接点击。

用途有二：
    1. 把被滑乱的主界面列表恢复到一个已知状态；
    2. 验证 scan_list 的边界检测是否可靠。

用法：
    G:/FGO_Auto/MaaFGO/python/python.exe tools/find_entry.py
    ... --click
    ... --template "chaldea_gate/日常副本.png"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LIST_X = 950
TOP_Y = 220
BOTTOM_Y = 560


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--template", default="chaldea_gate/主界面页签-迦勒底之门.png")
    parser.add_argument("--click", action="store_true")
    parser.add_argument("--max-steps", type=int, default=10)
    args = parser.parse_args(argv)

    from agent.device.controller import MaaDevice
    from agent.device.frame_source import DeviceFrameSource
    from agent.device.probe import probe_default_device
    from agent.infra.imaging import save_image
    from agent.vision import TemplateLibrary, scan_list

    lib = TemplateLibrary(ROOT / "assets/resource/base/templates.json", ROOT / "assets/resource")
    info = probe_default_device()
    if info is None:
        print("未发现设备")
        return 6
    device = MaaDevice(info)
    device.connect()
    source = DeviceFrameSource(device)

    def swipe_back() -> None:
        """手指向下 → 列表回到更早条目。"""
        device.swipe(LIST_X, TOP_Y, LIST_X, BOTTOM_Y, 400)

    def swipe_forward() -> None:
        """手指向上 → 列表走向更晚条目。"""
        device.swipe(LIST_X, BOTTOM_Y, LIST_X, TOP_Y, 400)

    out = ROOT / "captures" / "verify" / "scan"
    out.mkdir(parents=True, exist_ok=True)

    print(f"目标: {args.template}")
    result = scan_list(
        source, lib, args.template,
        swipe_back=swipe_back, swipe_forward=swipe_forward,
        max_steps=args.max_steps,
    )
    print(f"结果: {result.describe()}  耗时 {result.elapsed:.1f}s")

    frame = source.latest(max_age=1.0)
    if frame.image is not None:
        save_image(str(out / "after_scan.png"), frame.image)

    if result.found and args.click:
        cx, cy = result.hit.center
        ok = device.click(cx, cy)
        print(f"点击 ({cx},{cy}): {'成功' if ok else '失败'}")
        return 0 if ok else 1

    return 0 if result.found else 1


if __name__ == "__main__":
    sys.exit(main())
