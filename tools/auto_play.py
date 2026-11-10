"""把当前这场战斗自动打完（只点攻击/出卡，不放技能）。

用途：实机联调时验证「感知 → 决策 → 执行」闭环能真的推进战斗，
同时避免 runtime 在 skill 阶段一次点 9 个技能的节奏问题。

判定结束：连续多步画面几乎不变（卡死/结算）即退出，打印最后阶段。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402

from agent.battle import coords  # noqa: E402
from agent.battle.decider import decide  # noqa: E402
from agent.battle.executor import Executor, execute  # noqa: E402
from agent.battle.perception import BattlePhase, perceive  # noqa: E402
from agent.device.controller import MaaDevice  # noqa: E402
from agent.device.probe import probe_default_device  # noqa: E402
from agent.vision.matcher import TemplateLibrary  # noqa: E402

MAX_STEPS = 90
STUCK_LIMIT = 15


def _signature(frame) -> float:
    return float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean())


def main() -> int:
    info = probe_default_device()
    if info is None:
        print("未发现设备")
        return 6
    dev = MaaDevice(info)
    dev.connect()
    lib = TemplateLibrary(
        ROOT / "assets/resource/base/templates.json", ROOT / "assets/resource"
    )
    ex = Executor(dev.click, time.sleep)

    out = ROOT / "captures" / "auto"
    out.mkdir(parents=True, exist_ok=True)

    last_phase = None
    prev_sig = None
    stuck = 0
    tried: set[int] = set()

    for step in range(1, MAX_STEPS + 1):
        frame = dev.screencap()
        st = perceive(frame, lib)
        sig = _signature(frame)
        cv2.imwrite(str(out / f"step{step:02d}-{st.phase.value}.png"), frame)

        if prev_sig is not None and abs(sig - prev_sig) < 0.3:
            stuck += 1
        else:
            stuck = 0
        prev_sig = sig

        print(f"[{step:02d}] phase={st.phase.value} sig={sig:.1f} stuck={stuck}", end="")

        if st.phase == BattlePhase.CARD:
            # 一次只点一张：FGO 选满 3 张会自动开打，同回合重复点会误触。
            # 已点过的位置记进 tried，避免重复决策同一张。
            plan = decide(st)
            target = next(
                (
                    a
                    for a in plan.actions
                    if a.kind == "card" and a.slot is not None and a.slot not in tried
                ),
                None,
            )
            if target is None:
                print("  -> 无可选卡，等待")
                time.sleep(2.0)
            else:
                execute(ex, type(plan)(actions=(target,)))
                tried.add(target.slot)
                print(f"  -> 选卡 slot{target.slot}（已选 {len(tried)}）")
                time.sleep(1.6)
        elif st.phase == BattlePhase.SKILL:
            tried.clear()
            print("  -> attack")
            dev.click(*coords.ATTACK_BTN)
            time.sleep(2.5)
        else:
            print("  -> wait")
            time.sleep(2.0)

        last_phase = st.phase
        if stuck >= STUCK_LIMIT:
            print(f"画面连续 {stuck} 步无明显变化，退出（最后阶段 {st.phase.value}）")
            return _finish(dev, lib)

    print(f"达到 {MAX_STEPS} 步上限，退出")
    return _finish(dev, lib)


def _finish(dev, lib) -> int:
    """收尾：把界面送回主界面，让这次运行的起点和终点一致。

    结算不是一屏——「战斗结果 → 获得经验值 → 获得的战利品 → 关卡列表 →
    迦勒底之门 → 主界面」，每段要点的地方不同（见 agent/flow/return_home.py）。
    """
    from agent.flow.return_home import build_return_home

    rh = build_return_home(dev.screencap, dev.click, lib, sleep=time.sleep)
    result = rh.run()
    for line in result.trace:
        print("  " + line)
    print("收尾结果:", "已回到主界面" if result.ok else f"未完成（{result.reason}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
