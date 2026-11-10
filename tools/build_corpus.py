"""从 captures/ 生成验收语料 manifest 初稿（不需要新截图）。

生成的断言是**当前识别行为的快照基线**，用于回归保护，不是专家标注的真值。
只有 MEASURED_FRAMES 白名单里的帧标 verified=True（此前做过像素级实测复核），
其余一律 verified=False —— 这样 §3.1 的「verified ≥40」计数不会虚报。

用法：
    python tools/build_corpus.py                 # 全量重建（会覆盖人工标注！）
    python tools/build_corpus.py --merge         # 保留已有标注，只追加新截图（推荐）
    python tools/build_corpus.py --out x.json    # 指定输出

晚上补截图后用 --merge：已有帧的 verified / origin / 断言值一律保留
（人工复核成果不会被覆盖），只把新增截图追加为 auto_baseline 待复核帧。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 此前做过像素级实测复核的帧（路径片段匹配）。
# 这些帧的断言值来自实测，不是自动快照。
MEASURED_FRAMES = (
    "20261108-161000/battle_card.png",
    "20261108-161000/battle_skill.png",
    "20261108-161000/formation.png",
    "20261108-200041/battle.png",
    "20261108-200041/home.png",
    "20261108-195814/title.png",
    "20261108-223440/title.png",
    "20261108-200224/battle_skill.png",
)

# 文件名前缀 → 域
_DOMAIN_BY_STEM = {
    "home": "home",
    "title": "login",
    "announcement": "login",
    "battle": "battle",
    "formation": "formation",
    "quest_gate": "quest",
    "quest_list": "quest",
    "map": "quest",
    "result": "result",
    "gacha": "daily",
    "gift_box": "daily",
    "support": "daily",
    "friend_pool": "daily",
    "apple_tree": "daily",
    "daily": "daily",
}

# verify/ 序列（00_start / 01_home / 02_gate / 03_daily / 04_back）
_VERIFY_DOMAIN = {
    "00_start": "other",
    "01_home": "home",
    "02_gate": "quest",
    "03_daily": "quest",
    "04_back": "home",
}

# 各域「不该命中」的锚点，用作负样本（防误检）。
_NEGATIVE_ANCHOR = {
    "home": "battle/scene_main_battle.png",
    "login": "main_ui.png",
    "formation": "battle/scene_command_selection.png",
    "quest": "battle/scene_main_battle.png",
    "result": "battle/scene_command_selection.png",
    "daily": "battle/scene_main_battle.png",
    "other": "battle/scene_main_battle.png",
}

# battle 域按阶段取「互补指示灯」做负样本：两个指示灯实测互斥
# （skill 阶段命中 scene_main_battle、card 阶段命中 scene_command_selection），
# 拿对方阶段那个当负样本，正好验证「阶段不会判反」。
_BATTLE_NEGATIVE_BY_PHASE = {
    "card": "battle/scene_main_battle.png",
    "skill": "battle/scene_command_selection.png",
}


def _domain_of(path: Path) -> str:
    stem = path.stem
    if path.parent.parent.name == "verify" or "verify" in path.parts:
        for prefix, domain in _VERIFY_DOMAIN.items():
            if stem.startswith(prefix[:2]):
                return domain
    base = stem.split("_")[0]
    for key, domain in _DOMAIN_BY_STEM.items():
        if base.startswith(key) or stem.startswith(key):
            return domain
    return "other"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "assets" / "qa" / "corpus.json"))
    parser.add_argument("--merge", action="store_true", help="保留已有人工标注，只追加新帧")
    args = parser.parse_args()

    from agent.infra.imaging import load_image
    from agent.qa.corpus import Assertion, AssertionRunner, Corpus, CorpusFrame, load_corpus, save_corpus

    out = Path(args.out)
    existing: dict[str, CorpusFrame] = {}
    if args.merge and out.exists():
        existing = {f.path: f for f in load_corpus(out).frames}

    image_root = ROOT / "assets" / "resource" / "base" / "image"
    templates_json = ROOT / "assets" / "resource" / "base" / "templates.json"
    resource_root = ROOT / "assets" / "resource"
    runner = AssertionRunner(image_root, templates_json, resource_root)

    known_paths = set(existing)
    frames: list[CorpusFrame] = list(existing.values())
    added = 0
    for path in sorted((ROOT / "captures").rglob("*.png")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in known_paths:
            continue  # 人工标注优先，绝不覆盖
        domain = _domain_of(path)
        try:
            img = load_image(str(path))
        except Exception as exc:  # noqa: BLE001
            print(f"跳过（无法解码）{rel}: {exc}")
            continue

        assertions: list[Assertion] = []
        # 主断言：阶段
        phase = runner.actual(img, Assertion(kind="phase", expect=None))
        assertions.append(Assertion(kind="phase", expect=phase))
        # battle 域补手牌 / 技能 CD 断言
        if domain == "battle":
            if phase == "card":
                assertions.append(Assertion(kind="hand", expect=runner.actual(img, Assertion(kind="hand", expect=None))))
            elif phase == "skill":
                assertions.append(Assertion(kind="skills", expect=runner.actual(img, Assertion(kind="skills", expect=None))))
        # formation 域补职阶图标数
        if domain == "formation":
            assertions.append(Assertion(kind="class_icons", expect=runner.actual(img, Assertion(kind="class_icons", expect=None))))
        # home 域补数值读取
        if domain == "home":
            assertions.append(Assertion(kind="numeric", expect=runner.actual(img, Assertion(kind="numeric", expect=None))))
        # 负样本：该域不该命中的锚点（battle 域用互补阶段指示灯）
        anchor = _BATTLE_NEGATIVE_BY_PHASE.get(phase) if domain == "battle" else _NEGATIVE_ANCHOR.get(domain)
        if anchor:
            assertions.append(Assertion(kind="template", target=anchor, expect=True, negative=True))

        measured = any(rel.endswith(m) for m in MEASURED_FRAMES)
        frames.append(
            CorpusFrame(
                path=rel,
                domain=domain,
                assertions=tuple(assertions),
                verified=measured,
                origin="measured" if measured else "auto_baseline",
                note="实测复核" if measured else "当前行为快照（回归基线，非专家真值）",
            )
        )
        added += 1

    corpus = Corpus(frames=frames)
    save_corpus(corpus, out)
    print(f"已生成 {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")
    if args.merge:
        print(f"  merge 模式：保留 {len(existing)} 帧已有标注，新增 {added} 帧待复核")
    print(f"  帧 {len(frames)}  verified {corpus.stats()['verified_frames']}  "
          f"battle(verified) {corpus.stats()['battle_frames']}  "
          f"负样本占比 {corpus.stats()['negative_ratio']:.0%}")
    print(f"  计数门: {corpus.gate()}")
    print("  提示：verified 帧不足 40 / battle 不足 25 属预期——需人工复核升级 + 补采 battle 帧。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
