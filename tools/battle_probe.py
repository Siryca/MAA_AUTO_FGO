"""战斗引擎诊断：截一帧，走完「感知 → 决策 → 执行」全链路并打印。

默认只读不点（安全）。加 --run 才会真的点屏幕（执行启发式/方案决策）。

用法：
    python tools/battle_probe.py                     # 连设备截一帧，诊断
    python tools/battle_probe.py --image x.png       # 读已有截图诊断
    python tools/battle_probe.py --run               # 连设备，单回合执行（危险）
    python tools/battle_probe.py --plan p.json       # 加载战斗方案驱动
    python tools/battle_probe.py --loop 5            # 连拍 5 帧，看阶段/手牌变化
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


def _screencap_once(save_dir: Path) -> object:
    from agent.device.controller import MaaDevice
    from agent.device.probe import probe_default_device

    info = probe_default_device()
    if info is None:
        print("未发现可用设备")
        raise SystemExit(6)
    device = MaaDevice(info)
    device.connect()
    frame = device.screencap()
    save = save_dir / f"battle-{time.strftime('%H%M%S')}.png"
    import cv2  # noqa: PLC0415

    cv2.imwrite(str(save), frame)
    print(f"截图已保存: {save}")
    return frame


def _diagnose(frame: object, library, plan) -> None:
    from agent.battle.perception import perceive
    from agent.battle.decider import decide

    state = perceive(frame, library)
    print(state.describe())
    if state.phase.value in ("card", "skill"):
        decision = decide(state, plan, turn=1)
        print("决策:", decision.describe())


def _run_once(frame: object, library, plan, executor) -> None:
    from agent.battle.perception import perceive
    from agent.battle.decider import decide
    from agent.battle.executor import execute

    state = perceive(frame, library)
    if state.phase.value not in ("card", "skill"):
        print("非可决策阶段，不执行")
        return
    decision = decide(state, plan, turn=1)
    if not decision.actions:
        print("无可执行动作")
        return
    trace = execute(executor, decision)
    print("已执行:", ", ".join(trace))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", help="读这张图，不连设备")
    parser.add_argument("--plan", help="战斗方案 JSON 路径（方案驱动）")
    parser.add_argument("--run", action="store_true", help="实际执行点击（默认只诊断）")
    parser.add_argument("--loop", type=int, default=1, help="连拍 N 帧诊断")
    parser.add_argument("--save-dir", default=str(ROOT / ".probe"))
    parser.add_argument(
        "--return-home",
        action="store_true",
        help="跑完把界面送回主界面（闭环：起点和终点是同一个界面）",
    )
    args = parser.parse_args()

    from agent.vision.matcher import TemplateLibrary
    from agent.infra.imaging import load_image

    library = TemplateLibrary(
        ROOT / "assets" / "resource" / "base" / "templates.json",
        ROOT / "assets" / "resource",
    )

    plan = None
    if args.plan:
        from agent.battle.plan import load

        plan = load(json.loads(Path(args.plan).read_text(encoding="utf-8")))
        print(f"方案: {plan.name}（{len(plan.turns)} 回合定义）")

    for i in range(max(1, args.loop)):
        frame = (
            load_image(args.image)
            if args.image
            else _screencap_once(Path(args.save_dir))
        )
        print(f"--- 第 {i + 1} 帧 ---")
        if args.run:
            from agent.battle.executor import Executor

            device_click = _make_device_click()
            _run_once(frame, library, plan, Executor(device_click, time.sleep))
        else:
            _diagnose(frame, library, plan)

    if args.return_home:
        _return_home(library)
    return 0


def _return_home(library) -> None:
    """把界面送回主界面（闭环收尾）。

    实测踩过的坑：结算不是一屏，而是「战斗结果 → 获得经验值 → 获得的战利品 →
    关卡列表 → 迦勒底之门 → 主界面」连续好几段，每段要点的地方不同。
    """
    import time as _time

    from agent.device.controller import MaaDevice
    from agent.device.probe import probe_default_device
    from agent.flow.return_home import build_return_home

    info = probe_default_device()
    if info is None:
        print("收尾失败：未发现设备")
        return
    dev = MaaDevice(info)
    dev.connect()
    rh = build_return_home(dev.screencap, dev.click, library, sleep=_time.sleep)
    result = rh.run()
    for line in result.trace:
        print("  " + line)
    print("收尾结果:", "已回到主界面" if result.ok else f"未完成（{result.reason}）")


def _make_device_click():
    """返回绑定到设备的 click 函数。延迟连接，避免无设备时也报错。"""
    from agent.device.controller import MaaDevice
    from agent.device.probe import probe_default_device

    info = probe_default_device()
    if info is None:
        raise SystemExit(6)
    device = MaaDevice(info)
    device.connect()
    return device.click


if __name__ == "__main__":
    raise SystemExit(main())
