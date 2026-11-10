"""交互式界面采集。只截图，不点击游戏 —— 界面切换全由人手动完成。

两种后端自动选择，不强制依赖 MaaFramework：
  MaaBackend  有 maa 时使用（与生产识别同一条截图链路）
  AdbBackend  没有 maa 时退回 adb exec-out，纯标准库即可工作

用法：
    python tools/capture_screens.py            # 核心 5 张
    python tools/capture_screens.py --all      # 全部 11 张
    python tools/capture_screens.py --only home,formation
    python tools/capture_screens.py --test     # 只截当前画面，验证链路
    python tools/capture_screens.py --list     # 列出清单不截图

每张图的交互：
    回车 = 截图    s = 跳过    r = 重截上一张    q = 退出

输出目录：<项目根>/captures/<时间戳>/
同时写 manifest.json 记录每张的尺寸、宽高比、是否 16:9、md5。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


@dataclass(frozen=True)
class Shot:
    name: str
    title: str
    hint: str
    group: str  # core / extra / login / daily


SHOTS: tuple[Shot, ...] = (
    Shot("home", "主界面", "回到标准主界面：底部是 Lostbelt 章节横幅，右下角是「菜单」（不要点开菜单）", "core"),
    Shot("quest_gate", "迦勒底之门（顶部）", "主界面点「迦勒底之门」，停在默认顶部（通常是活动区）", "core"),
    Shot("quest_gate_scrolled", "迦勒底之门（滑到底）", "在右侧列表区向下滑动，直到看见「每日任务」/种火收集入口再停", "core"),
    Shot("quest_list", "副本列表", "点「每日任务」进入，停在难度列表（初级 AP5 / 中级 AP10 / 上级 AP15）", "core"),
    Shot("formation", "编队确认", "选一个副本进入，停在编队确认页（能看到 6 个位置）", "core"),
    Shot("battle", "战斗出卡", "进入战斗，等指令卡出现（下排 5 张卡完整可见）", "core"),
    Shot("battle_skill", "技能面板", "战斗中点击任一从者，展开技能面板", "extra"),
    Shot("gacha", "召唤页", "回主界面点「召唤」，停在卡池选择页", "extra"),
    Shot("gift_box", "礼物盒", "主界面进入礼物盒，停在列表页", "extra"),
    Shot("support", "助战列表", "进入任意副本的助战选择页", "extra"),
    Shot("result_bond", "结算-羁绊", "战斗结束第一页：与从者的牵绊（好感度），点画面任意处继续", "extra"),
    Shot("result_exp", "结算-经验", "第二页：获得经验值（御主经验 + 魔术礼装经验），点画面任意处继续", "extra"),
    Shot("result_material", "结算-战利品", "第三页：获得的战利品（掉落 + QP），右下有「下一步」按钮", "extra"),
    Shot("map", "章节地图", "进入主线章节地图，能看到 NEXT 标记", "extra"),
    # ---- M1 登录 ----
    Shot("title_splash", "冷启动从者信息页", "冷启动后第一页：蓝色从者信息/立绘页（在 FGO 标题页之前的那一页）", "login"),
    Shot("title", "FGO 标题页（点击开始）", "第二页：FGO 标题画面，「点击画面开始 / Touch to Start」按钮所在页", "login"),
    Shot("announcement", "公告弹窗（提取关闭按钮）", "进游戏后第一个公告弹窗。内容会天天变，只需框到右下/底部稳定的「关闭」按钮即可", "login"),
    Shot("login_bonus", "每日登录奖励（提取确定按钮）", "每日登录奖励领取页（还没点领取），重点是底部「确定/领取」按钮的位置", "login"),
    # ---- M1 日常 ----
    Shot("friend_pool", "友情点召唤", "召唤页点进「友情点召唤」池（能看到 10 连按钮）", "daily"),
    Shot("daily_summon", "每日一抽确认", "每日 1 圣晶石召唤的确认弹窗（还没点确认）", "daily"),
    Shot("apple_tree", "种树/苹果兑换", "主界面进入「种树」功能，停在苹果兑换页", "daily"),
)


def _group_label(group: str) -> str:
    return {"core": "核心", "extra": "扩展", "login": "登录", "daily": "日常"}.get(group, group)


def png_size(data: bytes) -> tuple[int, int]:
    """从 PNG 头解析宽高，无需任何图像库。"""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("不是有效的 PNG 数据")
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    return width, height


class MaaBackend:
    """与生产识别同一条截图链路。"""

    kind = "maa"

    def __init__(self, device) -> None:
        self._device = device

    @property
    def label(self) -> str:
        return self._device.info.label

    @property
    def address(self) -> str:
        return self._device.info.address

    def capture_png(self) -> bytes:
        import cv2

        image = self._device.screencap()
        ok, buffer = cv2.imencode(".png", image)
        if not ok:
            raise RuntimeError("PNG 编码失败")
        return buffer.tobytes()


class AdbBackend:
    """无 maa 时的退路。adb exec-out 直接吐 PNG 字节。"""

    kind = "adb"

    def __init__(self, info) -> None:
        self.info = info
        self._serial = info.address

    @property
    def label(self) -> str:
        return f"{getattr(self.info, 'emulator', 'adb')} ({self._serial})"

    @property
    def address(self) -> str:
        return self._serial

    def _adb(self, tail: list[str], binary: bool = False):
        return subprocess.run(
            [str(self.info.adb_path), "-s", self._serial, *tail],
            capture_output=True,
            text=not binary,
            encoding=None if binary else "utf-8",
            errors=None if binary else "replace",
            creationflags=_NO_WINDOW,
            check=False,
        )

    def capture_png(self) -> bytes:
        result = self._adb(["exec-out", "screencap", "-p"], binary=True)
        data = result.stdout or b""
        if len(data) < 24:
            raise RuntimeError(f"adb 截图失败: {(result.stderr or b'')[:120]!r}")
        return data


def connect():
    from agent.device.probe import probe_default_device

    info = probe_default_device()
    if info is None:
        print("未发现可用设备。请启动 MuMu 12 或雷电 9，并确保实例已运行。")
        return None

    print(f"设备：{info.label}  {info.address}")

    try:
        from agent.device.controller import MaaDevice

        device = MaaDevice(info)
        device.connect()
        print("后端：MaaFramework（与生产识别同链路）\n")
        return MaaBackend(device)
    except Exception as exc:  # noqa: BLE001
        print(f"（MaaFramework 不可用：{exc}）")
        try:
            backend = AdbBackend(info)
            backend.capture_png()
        except Exception as exc2:  # noqa: BLE001
            print(f"adb 后端也不可用：{exc2}")
            return None
        print("后端：adb exec-out（标准库退路）\n")
        return backend


def save(backend, out_dir: Path, shot: Shot | None) -> dict | None:
    data = backend.capture_png()
    width, height = png_size(data)
    ratio = width / height if height else 0.0
    is_16_9 = 1.70 <= ratio <= 1.85

    name = shot.name if shot else "current"
    path = out_dir / f"{name}.png"
    path.write_bytes(data)

    meta = {
        "name": name,
        "title": shot.title if shot else "当前画面",
        "file": path.name,
        "width": width,
        "height": height,
        "aspect": round(ratio, 3),
        "is_16_9": is_16_9,
        "captured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "backend": backend.kind,
        "md5": hashlib.md5(data).hexdigest(),
    }
    flag = "" if is_16_9 else "  [警告] 非 16:9"
    print(f"  已保存 {path.name}  {width}x{height}{flag}")
    return meta


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip().lower()
    except EOFError:
        return "q"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="交互式界面采集")
    parser.add_argument("--all", action="store_true", help="采集全部界面")
    parser.add_argument("--only", help="逗号分隔的界面名")
    parser.add_argument("--group", help="按组采集：core / extra / login / daily")
    parser.add_argument("--test", action="store_true", help="只截当前画面")
    parser.add_argument("--list", action="store_true", help="列出清单")
    parser.add_argument("--out", help="输出目录（默认 captures/<时间戳>）")
    args = parser.parse_args(argv)

    if args.list:
        for shot in SHOTS:
            print(f"  {shot.name:<16} [{_group_label(shot.group)}] {shot.title}  {shot.hint}")
        return 0

    if args.only:
        wanted = {s.strip() for s in args.only.split(",") if s.strip()}
        selected = [s for s in SHOTS if s.name in wanted]
        unknown = wanted - {s.name for s in SHOTS}
        if unknown:
            print(f"未知界面名：{', '.join(sorted(unknown))}")
            return 2
    elif args.group:
        selected = [s for s in SHOTS if s.group == args.group]
    elif args.all:
        selected = list(SHOTS)
    else:
        selected = [s for s in SHOTS if s.group == "core"]

    out_dir = Path(args.out) if args.out else ROOT / "captures" / time.strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    backend = connect()
    if backend is None:
        return 6

    print(f"输出目录：{out_dir}")
    print("操作：回车=截图  s=跳过  r=重截  q=退出\n")

    manifest: list[dict] = []

    def write_manifest() -> None:
        (out_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    try:
        if args.test:
            print("== 链路测试 ==")
            meta = save(backend, out_dir, None)
            if meta:
                manifest.append(meta)
        else:
            total = len(selected)
            for index, shot in enumerate(selected, start=1):
                print(f"[{index}/{total}] {shot.title}  {shot.hint}")
                while True:
                    key = ask("  就绪后回车：")
                    if key == "q":
                        raise KeyboardInterrupt
                    if key == "s":
                        print("  已跳过")
                        break
                    if key == "r" and manifest:
                        last = manifest.pop()
                        (out_dir / last["file"]).unlink(missing_ok=True)
                        print(f"  已撤销 {last['file']}")
                        continue
                    try:
                        meta = save(backend, out_dir, shot)
                    except Exception as exc:  # noqa: BLE001
                        print(f"  截图失败：{exc}")
                        continue
                    if meta:
                        manifest.append(meta)
                        if len(manifest) >= 2 and manifest[-2].get("md5") == meta["md5"]:
                            print("  [警告] 与上一张完全相同，界面可能没切换。要重截请按 r。")
                    break
                print()

        write_manifest()

        print("=" * 60)
        print(f"完成 {len(manifest)} 张")
        print(f"目录：{out_dir}")
        for meta in manifest:
            print(f"  {meta['file']:<20} {meta['width']}x{meta['height']}  {meta['title']}")
        print("=" * 60)
        try:
            import os

            os.startfile(out_dir)  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            print("（无法自动打开目录，请手动打开上面的路径）")
        return 0

    except KeyboardInterrupt:
        print("\n已中断。")
        if manifest:
            write_manifest()
            print(f"已保存 {len(manifest)} 张到 {out_dir}")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
