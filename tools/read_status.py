"""真机诊断：截一帧并读主界面数值。

用法：
    python tools/read_status.py                # 截图 + 读数
    python tools/read_status.py --image x.png  # 读已有截图
    python tools/read_status.py --repeat 5     # 连读 5 次，看耗时与稳定性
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
    parser.add_argument("--image", help="直接读这张图，不连设备")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--save-dir", default=str(ROOT / ".probe"))
    args = parser.parse_args()

    from agent.infra.imaging import load_image
    from agent.vision.matcher import TemplateLibrary
    from agent.state.status import StatusReader

    reader = StatusReader(
        ROOT / "assets" / "resource" / "base" / "numeric.json",
        TemplateLibrary(ROOT / "assets" / "resource" / "base" / "templates.json", ROOT / "assets" / "resource"),
        ROOT / "assets" / "resource" / "base" / "image" / "digits",
    )

    known: dict[str, int] = {}
    for i in range(max(1, args.repeat)):
        if args.image:
            frame = load_image(args.image)
        else:
            from agent.device.controller import MaaDevice
            from agent.device.probe import probe_default_device

            info = probe_default_device()
            if info is None:
                print("未发现可用设备")
                return 6
            device = MaaDevice(info)
            device.connect()
            frame = device.screencap()
            if i == 0:
                save = Path(args.save_dir) / f"live-{time.strftime('%H%M%S')}.png"
                import cv2  # noqa: PLC0415

                cv2.imwrite(str(save), frame)
                print(f"截图已保存: {save}")

        started = time.perf_counter()
        snapshot = reader.read(frame, known=known)
        cost = (time.perf_counter() - started) * 1000
        verdict = "OK" if snapshot.ok() else "UNREADABLE"
        print(f"[{i}] {cost:.0f} ms  {verdict}  {snapshot.describe()}")
        if not snapshot.ok():
            print("     " + " | ".join(snapshot.diagnostics))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
