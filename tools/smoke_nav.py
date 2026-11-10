"""导航链路冒烟：主界面 → 迦勒底之门 → 每日任务 → 回主界面。

每一步都落一张截图到 `captures/verify/<时间戳>/`，并用 Vision 层判别状态。
这是 M0-8 的实机验收脚本，不消耗任何游戏资源（不点进本、不点抽取）。

用法：
    G:/FGO_Auto/MaaFGO/python/python.exe tools/smoke_nav.py
    ... --skip-navigate     只验证「回主界面」这一条
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 页面判定候选由 TemplateLibrary.page_candidates() 给出：
# 自动排除 shared_element（菜单/返回），避免把「菜单」当成页面名。



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-navigate", action="store_true", help="只测回主界面")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    from maa.resource import Resource
    from maa.tasker import Tasker

    from agent.device.controller import MaaDevice
    from agent.device.frame_source import DeviceFrameSource
    from agent.device.probe import probe_default_device
    from agent.infra.imaging import save_image
    from agent.infra.paths import paths as get_paths
    from agent.vision import TemplateLibrary, snapshot

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out) if args.out else ROOT / "captures" / "verify" / stamp
    out_dir.mkdir(parents=True, exist_ok=True)

    lib = TemplateLibrary(ROOT / "assets/resource/base/templates.json", ROOT / "assets/resource")
    info = probe_default_device()
    if info is None:
        print("未发现设备")
        return 6
    device = MaaDevice(info)
    device.connect()
    source = DeviceFrameSource(device)

    print(f"设备: {info.label}  {info.address}")
    print(f"输出: {out_dir}\n")

    anchors = lib.page_candidates()
    print(f"页面锚点候选 {len(anchors)} 个: {', '.join(anchors)}\n")

    def checkpoint(tag: str, note: str = "") -> str:
        snap = snapshot(source, lib, anchors, timeout=2.0, static_grace=0.5)
        frame = source.latest(max_age=1.0)
        if frame.image is not None:
            save_image(str(out_dir / f"{tag}.png"), frame.image)
        line = f"[{tag}] {snap.state:<12} {snap.describe()}"
        if note:
            line += f"  ({note})"
        print(line)
        return snap.state

    # 资源只加载 base + cn，顺序即覆盖优先级
    app = get_paths()
    resource = Resource()
    for pack in (app.resource / "base", app.resource / "cn"):
        if pack.is_dir():
            job = resource.post_bundle(str(pack)).wait()
            if not getattr(job.status, "succeeded", False):
                print(f"资源加载失败: {pack.name}")
                return 3

    tasker = Tasker()
    tasker.bind(resource, device.controller)

    def run(task: str) -> bool:
        print(f"  → 任务 {task}")
        job = tasker.post_task(task).wait()
        ok = bool(getattr(job.status, "succeeded", False))
        print(f"    {'成功' if ok else '失败'}")
        return ok

    results: list[tuple[str, bool]] = []

    checkpoint("00_start", "初始状态")

    ok = run("回主界面")
    results.append(("回主界面（已在主界面时应 0 点击）", ok))
    checkpoint("01_home", "回主界面之后")

    # 任一环节失败就中止：继续跑后续步骤会在错误页面上执行滑动，
    # 把游戏状态搅乱，后面所有观察都不再可信。
    if ok and not args.skip_navigate:
        ok = run("进入迦勒底之门")
        results.append(("进入迦勒底之门", ok))
        checkpoint("02_gate", "点击入口之后")

        if ok:
            ok = run("日常-进入每日任务")
            results.append(("日常-进入每日任务（含滚动查找）", ok))
            checkpoint("03_daily", "进入每日任务列表之后")

        # 无论前面成败，都尝试把游戏带回主界面，避免留下脏状态
        ok_back = run("回主界面")
        results.append(("回主界面（从子页面返回）", ok_back))
        checkpoint("04_back", "返回之后")

    print("\n== 结果 ==")
    for name, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    print(f"\n截图: {out_dir}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
