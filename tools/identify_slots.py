"""编队页识别诊断：定位格子 → 读职阶 + 星数 → 候选约束。

用法：
    python tools/identify_slots.py --image x.png           # 读单张编队截图
    python tools/identify_slots.py --image x.png --index   # 附加候选集大小
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CHALDEA_DIR = Path("G:/FGO_Auto/chaldea/userdata/game")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--index", action="store_true", help="显示每个格子的候选从者数")
    parser.add_argument("--chaldea", default=str(CHALDEA_DIR))
    args = parser.parse_args()

    from agent.infra.imaging import load_image
    from agent.vision.formation import candidates_for, read_slots

    frame = load_image(args.image)
    slots = read_slots(frame, ROOT / "assets" / "resource" / "base" / "image")
    print(f"检出 {len(slots)} 个格子：")
    for slot in slots:
        print(f"  {slot.describe()}")

    if args.index:
        from agent.data.servant_index import build_index

        index = build_index(args.chaldea)
        print("\n候选集约束（472 → 几十）：")
        for slot in slots:
            if slot.rarity is None:
                print(f"  [{slot.index}] {slot.class_name} (无星行，跳过稀有度约束)")
                continue
            ids = candidates_for(slot, index)
            print(
                f"  [{slot.index}] {slot.class_name} {slot.rarity}星 "
                f"→ 候选 {len(ids)} 个（原 472）"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
