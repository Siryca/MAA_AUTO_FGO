"""从已标注截图提取数字字形模板，并验证 DigitReader。

一次性工具。模板来源分两种：
    1. 顶行（圣晶石/碎片）：白色连通域干净可分，按顺序自动对应真值；
    2. 等级/行动力行：粘连与断笔并存，用手给的字符外接框逐个裁，
       只取框内**最大**连通域（避开标签残影与邻字渗入）。

真值全部来自人工确认的截图（captures/20261108-*）。

用法：
    python tools/extract_digits.py --check   # 只跑验证，不写模板
    python tools/extract_digits.py           # 提取 + 验证
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DIGITS = ROOT / "assets" / "resource" / "base" / "image" / "digits"

# 顶行自动分割样本：(截图, ROI, 真值)。要求分割出的连通域数 == 真值字符数。
AUTO_SAMPLES = [
    ("captures/20261108-143000/home.png", (250, 568, 46, 26), "633"),
    ("captures/20261108-143000/home.png", (332, 568, 42, 26), "341"),
    ("captures/20261108-161000/home_alt.png", (250, 568, 46, 26), "646"),
    ("captures/20261108-161000/home_alt.png", (332, 568, 42, 26), "354"),
    ("captures/20261108-140513/home.png", (332, 568, 42, 26), "340"),
]

# 手工外接框样本：(截图, 字符, (x,y,w,h), 字段)。
# 框只要求「恰好包含这个字符的白色像素主体」，取框内最大连通域裁齐。
MANUAL_SAMPLES = [
    # 等级行 "136/170"，captures/20261108-143000/home.png（框 = 字形 + 1~2px 深底边距）
    ("captures/20261108-143000/home.png", "1", (252, 606, 16, 35), "level"),
    ("captures/20261108-143000/home.png", "3", (267, 609, 21, 32), "level"),
    ("captures/20261108-143000/home.png", "6", (284, 609, 20, 32), "level"),
    ("captures/20261108-143000/home.png", "/", (304, 620, 15, 21), "level"),
    ("captures/20261108-143000/home.png", "1", (317, 616, 14, 25), "level"),
    ("captures/20261108-143000/home.png", "7", (330, 619, 16, 22), "level"),
    ("captures/20261108-143000/home.png", "0", (343, 621, 18, 20), "level"),
    # 行动力行 "8/139"
    ("captures/20261108-143000/home.png", "8", (231, 662, 17, 22), "ap"),
    ("captures/20261108-143000/home.png", "/", (246, 664, 11, 20), "ap"),
    ("captures/20261108-143000/home.png", "1", (255, 663, 12, 21), "ap"),
    ("captures/20261108-143000/home.png", "3", (267, 662, 14, 22), "ap"),
    ("captures/20261108-143000/home.png", "9", (280, 662, 16, 22), "ap"),
    # 行动力行 "28/139"，captures/20261108-161000/home_alt.png
    ("captures/20261108-161000/home_alt.png", "2", (229, 662, 16, 22), "ap"),
    ("captures/20261108-161000/home_alt.png", "8", (243, 662, 17, 22), "ap"),
    ("captures/20261108-161000/home_alt.png", "/", (257, 664, 12, 20), "ap"),
    ("captures/20261108-161000/home_alt.png", "1", (266, 662, 13, 22), "ap"),
    ("captures/20261108-161000/home_alt.png", "3", (278, 662, 15, 22), "ap"),
    ("captures/20261108-161000/home_alt.png", "9", (291, 662, 17, 22), "ap"),
    # 分子位数字比分母位大一号（右斜体排版），必须有独立的分子位补丁，
    # 否则分子的 3/9 会被 2 补丁蹭走。captures/20261108-140513 "3/139"。
    ("captures/20261108-140513/home.png", "3", (231, 661, 17, 24), "ap"),
    ("captures/20261108-143000/quest_list.png", "9", (231, 661, 17, 24), "ap"),
]

# 运行时数值区定义（校准自 captures/20261108-143000/home.png，锚点见 numeric.json）
RUNTIME = {
    "quartz": {"roi": (248, 566, 56, 28), "type": "int"},
    "fragment": {"roi": (330, 566, 44, 28), "type": "int"},
    "level": {"roi": (248, 604, 125, 40), "type": "ratio"},
    "ap": {"roi": (226, 661, 88, 26), "type": "ratio"},
}

VALIDATE = [
    ("captures/20261108-143000/home.png", {"quartz": "633", "fragment": "341", "level": "136/170", "ap": "8/139"}),
    ("captures/20261108-161000/home_alt.png", {"quartz": "646", "fragment": "354", "level": "136/170", "ap": "28/139"}),
    ("captures/20261108-140513/home.png", {"quartz": "633", "fragment": "340", "level": "136/170", "ap": "3/139"}),
    ("captures/20261108-154000/home.png", {"quartz": "633", "fragment": "341", "level": "136/170", "ap": "8/139"}),
    ("captures/20261108-161000/home.png", {"quartz": "633", "fragment": "341", "level": "136/170", "ap": "8/139"}),
    ("captures/20261108-143000/quest_list.png", {"ap": "9/139"}),
    ("captures/20261108-143000/quest_gate.png", {"ap": "8/139"}),
]


def _char_dir(char: str) -> str:
    """/ 不能作目录名（Path 会把 a//b 归一成 a/b），用 slash 代替。"""
    return "slash" if char == "/" else char


def extract_auto() -> list[str]:
    """顶行：用白色连通域**定位**字形，保存的是彩色补丁（字形 + 1px 深底）。"""
    import cv2
    import numpy as np

    from agent.infra.imaging import load_image, save_image

    errors: list[str] = []

    def white(region):
        b = region[:, :, 0].astype(int)
        g = region[:, :, 1].astype(int)
        r = region[:, :, 2].astype(int)
        return ((b > 150) & (g > 150) & (r > 150)).astype(np.uint8)

    for image_path, roi, expect in AUTO_SAMPLES:
        frame = load_image(str(ROOT / image_path))
        x, y, w, h = roi
        binary = white(frame[y : y + h, x : x + w])
        n, _lab, stats, _cent = cv2.connectedComponentsWithStats(binary, connectivity=8)
        boxes = []
        for i in range(1, n):
            sx, sy, sw, sh, area = (int(v) for v in stats[i])
            if area < 8 or sh < 6:
                continue
            boxes.append((sx, sy, sw, sh))
        boxes.sort(key=lambda b: b[0])
        chars = list(expect)
        if len(boxes) != len(chars):
            errors.append(f"{image_path} {expect}: {len(boxes)} 个连通域 vs {len(chars)} 个字符 {boxes}")
            continue
        tag = image_path.split("/")[-2]
        for (sx, sy, sw, sh), char in zip(boxes, chars):
            # 补丁带 1px 深底边距，NCC 需要一点背景做对比
            px0, py0 = x + sx - 1, y + sy - 1
            pw, ph = sw + 2, sh + 2
            patch = frame[py0 : py0 + ph, px0 : px0 + pw]
            out = DIGITS / _char_dir(char) / f"top_{tag}_{x + sx}.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            save_image(str(out), patch)
            print(f"  auto {tag} '{char}' @({px0},{py0}) {pw}x{ph}")
    return errors


def extract_manual() -> list[str]:
    """等级/行动力行：手工框直接裁彩色补丁。

    框已经过网格图校准（字形 + 1~2px 深底边距），白字渐变、描边、
    标签残影全部保留在补丁里 —— 它们在截图间是不变的，正是 NCC 的区分度。
    """
    from agent.infra.imaging import load_image, save_image

    errors: list[str] = []
    for image_path, char, (x, y, w, h), field in MANUAL_SAMPLES:
        frame = load_image(str(ROOT / image_path))
        patch = frame[y : y + h, x : x + w]
        if patch.size == 0:
            errors.append(f"{image_path} [{field}] '{char}' 框越界")
            continue
        out = DIGITS / _char_dir(char) / f"{field}_{image_path.split('/')[-2]}_{x}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        save_image(str(out), patch)
        print(f"  manual {image_path.split('/')[-2]} '{char}' @({x},{y}) {w}x{h}")
    return errors


def validate() -> bool:
    from agent.infra.imaging import load_image
    from agent.state.glyphs import DigitReader

    reader = DigitReader(DIGITS)
    ok = True
    cache: dict[str, Any] = {}
    for image_path, expects in VALIDATE:
        if image_path not in cache:
            cache[image_path] = load_image(str(ROOT / image_path))
        frame = cache[image_path]
        for field, expect in expects.items():
            cfg = RUNTIME[field]
            text, cov = reader.read(frame, cfg["roi"], value_type=cfg["type"])
            mark = "OK " if text == expect else "FAIL"
            if text != expect:
                ok = False
            print(f"  [{mark}] {image_path.split('/')[-2]:8} {field:8} 期望 {expect:8} 读到 {text!r} cov={cov:.3f}")
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="只跑验证，不写模板")
    args = parser.parse_args()

    if args.check:
        passed = validate()
        print("\n验证" + ("通过" if passed else "失败"))
        raise SystemExit(0 if passed else 1)

    print("== 顶行自动分割 ==")
    errors = extract_auto()
    print("\n== 手工框提取 ==")
    errors += extract_manual()
    if errors:
        print("\n提取告警：")
        for e in errors:
            print(f"  {e}")

    print("\n== 验证 ==")
    passed = validate()
    print("\n验证" + ("通过" if passed else "失败"))
    raise SystemExit(0 if passed and not errors else 1)
