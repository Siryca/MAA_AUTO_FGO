"""实机诊断：识别编队页，输出出战从者映射（slot → servant_id）。

用法：
    python tools/identify_formation.py          # 连设备，自动识别编队
    python tools/identify_formation.py --image formation.png  # 只读格子（不点详情页）

实机模式下，会逐个点开前 3 个出战位进详情页识别，再返回。请确保游戏停在
「编队确认页」（能看到 6 个格子）。

输出示例：
    [0] Beast 5星 → 4000100 奥尔加玛丽
    出战映射: slot1=4000100 slot2=? slot3=?
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IMAGE_ROOT = ROOT / "assets" / "resource" / "base" / "image"
CHALDEA = Path("G:/FGO_Auto/chaldea/userdata/game")
NAME_CN = ROOT / "assets" / "resource" / "base" / "servant_names_cn.json"


def _build():
    from agent.data.servant_index import build_index
    from agent.vision.servant import ServantLibrary

    library = ServantLibrary(IMAGE_ROOT, cache_dir=ROOT / "data" / "index")
    index = build_index(CHALDEA, NAME_CN)
    return library, index


def _print_slots(slots, index) -> None:
    from agent.vision.formation import candidates_for

    for s in slots:
        r = f"{s.rarity}星" if s.rarity else "无星行"
        cand = candidates_for(s, index)
        print(f"  [{s.index}] {s.class_name}/{s.variant} {r} box={s.box} 候选{len(cand)}个")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", help="只读格子（不点详情页），传编队页截图")
    args = parser.parse_args()

    library, index = _build()

    if args.image:
        from agent.infra.imaging import load_image
        from agent.vision.formation import read_slots

        frame = load_image(args.image)
        slots = read_slots(frame, IMAGE_ROOT)
        _print_slots(slots, index)
        return 0

    from agent.device.controller import MaaDevice
    from agent.device.probe import probe_default_device

    info = probe_default_device()
    if info is None:
        print("未发现可用设备")
        return 6
    device = MaaDevice(info)
    device.connect()

    print("请确保游戏停在「编队确认页」，然后开始识别……")
    time.sleep(0.5)

    from agent.battle.formation_identify import identify_formation

    result = identify_formation(
        device.screencap, device.click, library, index, IMAGE_ROOT,
        sleep=time.sleep,
        slots_to_identify=(1, 2, 3),
    )
    print("\n编队格子：")
    _print_slots(result.slots, index)
    print("\n出战从者映射（识别不到记 ?）：")
    for slot in (1, 2, 3):
        sid = result.servants.get(slot)
        entry = index.get(int(sid)) if sid else None
        name = entry.display_name if entry else "?"
        print(f"  slot{slot} = {sid or '?'}  {name}")
    device.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
