"""实机诊断：识别编队页，输出 6 格从者/礼装映射。

用法：
    python tools/identify_formation.py                  # 连设备，一次截图直接识别
    python tools/identify_formation.py --image team.png # 只读本地截图

新流程不再点进详情页：固定 6 格 + 职阶候选 + 窄立绘 ORB，一次截图完成；
队伍确认页（开始任务）和队伍编制/配置变更页（决定）都适用。

输出示例：
    slot1 = 704300 伊吹童子  CE 9402090 圣夜晚餐
    slot3 = 4000100 U-奥尔加玛丽（助战）
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IMAGE_ROOT = ROOT / "assets" / "resource" / "base" / "image"
CHALDEA = Path("G:/FGO_Auto/chaldea/userdata/game")
NAME_CN = ROOT / "assets" / "resource" / "base" / "servant_names_cn.json"


def _build():
    from agent.data.atlas_index import load_atlas
    from agent.data.servant_index import build_index, load_index
    from agent.vision.ce_face import CraftEssenceLibrary
    from agent.vision.servant_face import ServantFaceLibrary

    index = load_index()
    if index is None:
        index = build_index(CHALDEA, NAME_CN)
    faces = ServantFaceLibrary(IMAGE_ROOT)
    ces = CraftEssenceLibrary()
    return faces, ces, index, load_atlas()


def _print_slots(slots, index) -> None:
    from agent.vision.formation import candidates_for

    for s in slots:
        if s.is_empty:
            mark = "助战空位" if s.is_support else "空位"
            print(f"  [{s.slot}] {mark} box={s.box}")
            continue
        cand = candidates_for(s, index)
        mark = " 助战" if s.is_support else ""
        print(
            f"  [{s.slot}] {s.class_name}/{s.variant} "
            f"box={s.box} 候选{len(cand)}个{mark}"
        )


def _print_result(result, index, atlas) -> None:
    print("\n编队格子：")
    _print_slots(result.slots, index)
    print("\n从者 / 礼装：")
    for slot in range(1, 7):
        sid = result.servants.get(slot)
        ce_id = result.craft_essences.get(slot)
        entry = index.get(int(sid)) if sid else None
        ce = atlas.get("craft_essence", int(ce_id)) if (atlas and ce_id) else None
        name = entry.display_name if entry else "?"
        ce_name = ce.display_name if ce else ""
        if not sid and not ce_id:
            print(f"  slot{slot} = ?")
            continue
        line = f"  slot{slot} = {sid or '?'} {name}"
        if ce_id:
            line += f"  CE {ce_id} {ce_name}"
            effect = dict(ce.fields).get("技能效果", "") if ce else ""
            if effect:
                line += f"（{effect}）"
        print(line)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", help="只读本地截图，不连设备")
    parser.add_argument("--no-ce", action="store_true", help="跳过礼装识别")
    args = parser.parse_args()

    faces, ces, index, atlas = _build()

    if args.image:
        from agent.infra.imaging import load_image
        from agent.battle.formation_identify import identify_formation

        frame = load_image(args.image)
        result = identify_formation(
            lambda: frame,
            None,
            None,
            index,
            IMAGE_ROOT,
            face_library=faces,
            ce_library=None if args.no_ce else ces,
            identify_ce=not args.no_ce,
        )
        _print_result(result, index, atlas)
        return 0

    from agent.device.controller import MaaDevice
    from agent.device.probe import probe_default_device
    from agent.battle.formation_identify import identify_formation

    info = probe_default_device()
    if info is None:
        print("未发现可用设备")
        return 6
    device = MaaDevice(info)
    device.connect()
    print("请确保游戏停在编队页（开始任务/决定均可），然后开始识别……")
    try:
        result = identify_formation(
            device.screencap,
            device.click,
            None,
            index,
            IMAGE_ROOT,
            face_library=faces,
            ce_library=None if args.no_ce else ces,
            identify_ce=not args.no_ce,
        )
        _print_result(result, index, atlas)
    finally:
        device.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
