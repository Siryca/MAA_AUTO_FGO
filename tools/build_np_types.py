"""从 chaldea 数据生成「从者 → 宝具范围」对照表。

**为什么需要这张表**（2026-11-14 用户纠正）

宝具的**「种类」字段不能用来判断攻击范围**：

| 从者 | 宝具 | type（种类） | effectFlags（真实范围） |
| --- | --- | --- | --- |
| 狂阶武藏 703600 | 魔剣破り、承る！ | 対人宝具 | **attackEnemyAll**（全体） |
| 剑阶武藏 101700 | 六道五輪・倶利伽羅天象 | 対人宝具 | attackEnemyOne（单体） |

同样是「对人宝具」，一个是全体一个是单体。用户明确指出
「狂阶武藏是群体宝具」——靠种类判断会判错。

真正可靠的字段是 `baseTds.json` 里每条宝具的 `effectFlags`：

- `attackEnemyAll`  → `aoe`（敌方全体伤害）
- `attackEnemyOne`  → `single`（敌方单体伤害）
- `support`         → `assist`（辅助，没有伤害）

用法：

    python tools/build_np_types.py                  # 默认读 G:/FGO_Auto/chaldea
    python tools/build_np_types.py --chaldea <dir>  # 指定数据目录
    python tools/build_np_types.py --check          # 只校验现有表是否过期

产出 `assets/resource/base/np_types.json`，随仓库分发——
运行时不依赖 chaldea 目录（那是外部数据源）。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "resource" / "base" / "np_types.json"

#: effectFlags → 内部类型
FLAG_TO_TYPE = {
    "attackEnemyAll": "aoe",
    "attackEnemyOne": "single",
    "support": "assist",
}

#: 同一个从者出现多种类型时的取值优先级。
#:
#: 实测 691 个从者里有 8 个冲突（不同灵基/宝具强化后范围变化，如玛修）。
#: 取 `aoe` 优先：只要该从者**有**全体宝具形态，就不能把它排除在 3T 编队之外，
#: 具体用哪一形态交由用户的 `np_type` 配置覆盖。
PRIORITY = ("aoe", "single", "assist")


def _classify(np_obj: dict) -> str | None:
    kinds = {FLAG_TO_TYPE[f] for f in (np_obj.get("effectFlags") or ()) if f in FLAG_TO_TYPE}
    if not kinds:
        return None
    for kind in PRIORITY:
        if kind in kinds:
            return kind
    return None


def build(chaldea_dir: Path) -> dict:
    tds_path = chaldea_dir / "baseTds.json"
    if not tds_path.is_file():
        raise SystemExit(f"找不到 {tds_path}（先指定 --chaldea 数据目录）")
    tds = json.loads(tds_path.read_text(encoding="utf-8"))

    # svtId → {kind: [宝具名...]}
    by_svt: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for np_obj in tds:
        kind = _classify(np_obj)
        if kind is None:
            continue
        name = str(np_obj.get("name") or "").strip()
        for svt in np_obj.get("npSvts") or ():
            sid = int(svt.get("svtId") or 0)
            if not sid:
                continue
            key = str(sid)
            if name and name not in by_svt[key][kind]:
                by_svt[key][kind].append(name)

    servants: dict[str, dict] = {}
    conflicts: list[str] = []
    for sid, kinds in sorted(by_svt.items()):
        ordered = [k for k in PRIORITY if k in kinds]
        chosen = ordered[0]
        entry = {"np": chosen}
        names = kinds.get(chosen) or []
        if names:
            entry["name"] = names[0]
        if len(ordered) > 1:
            entry["ambiguous"] = ordered
            conflicts.append(sid)
        servants[sid] = entry

    return {
        "schema_version": 1,
        "source": "chaldea/userdata/game/baseTds.json → effectFlags",
        "note": (
            "宝具的攻击范围来自 effectFlags，不是「种类」字段。"
            "attackEnemyAll=aoe / attackEnemyOne=single / support=assist。"
            "同一从者有多种形态时取 aoe > single > assist，并标 ambiguous。"
        ),
        "counts": dict(Counter(v["np"] for v in servants.values())),
        "conflict_ids": conflicts,
        "servants": servants,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chaldea", default="G:/FGO_Auto/chaldea/userdata/game")
    ap.add_argument("--check", action="store_true", help="只校验现有表与数据源是否一致")
    args = ap.parse_args()

    data = build(Path(args.chaldea))

    if args.check:
        if not OUT.is_file():
            print(f"缺少 {OUT}")
            return 1
        old = json.loads(OUT.read_text(encoding="utf-8"))
        old_map = {k: v.get("np") for k, v in (old.get("servants") or {}).items()}
        new_map = {k: v.get("np") for k, v in data["servants"].items()}
        diff = {k: (old_map.get(k), new_map.get(k)) for k in set(old_map) | set(new_map)
                if old_map.get(k) != new_map.get(k)}
        if diff:
            print(f"表已过期：{len(diff)} 处差异")
            for k, (a, b) in list(diff.items())[:10]:
                print(f"   {k}: {a} → {b}")
            return 1
        print(f"表是最新的（{len(new_map)} 个从者）")
        return 0

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"写入 {OUT}")
    print(f"从者数 {len(data['servants'])}  分布 {data['counts']}")
    if data["conflict_ids"]:
        print(f"多形态从者 {len(data['conflict_ids'])} 个（已按 aoe>single>assist 取值）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
