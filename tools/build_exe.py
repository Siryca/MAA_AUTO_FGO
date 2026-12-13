"""打包脚本：PyInstaller 构建 + 把 assets/interface.json 放到 exe 同级 + 冒烟。

为什么需要这个脚本而不是直接敲 pyinstaller：
    `agent/infra/paths.py` 在冻结态把 root 定为 exe 所在目录，而 PyInstaller
    的 `--add-data` 只会放进 `_internal/`。所以 assets 与 interface.json 必须
    在构建后复制到 dist 根目录，否则程序一启动就报"资源不存在"。

用法：
    python tools/build_exe.py
    python tools/build_exe.py --skip-smoke
"""

from __future__ import annotations

import argparse
import ast
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "MAA_AUTO_FGO"
BUILD = ROOT / "build"

# 从者卡面与立绘库。**必需**，不是可裁项。
# 战斗系统的编队身份识别依赖它：进本前在编队页对 6 格做卡面/立绘模板匹配，
# 得到「这一格是谁」。没有这批图就没法知道编队里是谁，技能/宝具的语义全部无从谈起。
# 仅在明确不需要身份识别的最小构建里，才可以用 --trim-servant-art 裁掉。
SERVANT_ART_DIRS = (
    "ServantStatus",
    "CommandCards",
    "servant_face",
    "NarrowFigures",
    "EquipFaces",
)


# 随包的 VC++ 运行库必须与系统同源且足够新。
# 实测踩坑：PyInstaller 从不同依赖包里收来了混搭版本（MSVCP140 14.36 + VCRUNTIME140 14.44），
# MaaFramework.dll 静态初始化失败，LoadLibrary 返回 1114（ERROR_DLL_INIT_FAILED）。
# 这个错误既不提"版本"，也不提"缺文件"，只报初始化失败，极难定位。
VC_RUNTIME_FILES = (
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
    "msvcp140_atomic_wait.dll",
    "msvcp140_codecvt_ids.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll",
    "concrt140.dll",
)


def _sync_vc_runtime(internal: Path) -> None:
    """用系统里最新的 VC 运行库覆盖 _internal 中的同名文件。"""
    system32 = Path(os.environ.get("SystemRoot", r"C://Windows")) / "System32"
    if not system32.is_dir():
        print("  跳过 VC 运行库同步（找不到 System32）")
        return

    copied, skipped = [], []
    for name in VC_RUNTIME_FILES:
        src = system32 / name
        dst = internal / name
        if not src.is_file():
            skipped.append(name)
            continue
        shutil.copy2(src, dst)
        copied.append(name)
    if copied:
        print(f"  VC 运行库已同步 {len(copied)} 个: {', '.join(copied)}")
    if skipped:
        print(f"  系统缺失（未同步）: {', '.join(skipped)}")


def _dir_size(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1048576


def _check_infra_purity() -> bool:
    """构建前校验 agent/infra 顶层没有重框架（M0-10）。

    打包产物里只有字节码、没有 .py 源码，`app/selftest` 的同一项检查在冻结态
    只能跳过；所以在源码树可用的构建期强制跑一遍，避免「0 个模块」空过。
    """
    banned = {"maa", "PySide6", "onnx", "onnxruntime"}
    infra_dir = ROOT / "agent" / "infra"
    files = sorted(infra_dir.glob("*.py"))
    if not files:
        print(f"  infra 纯净性：找不到源码目录 {infra_dir}")
        return False

    offenders: list[str] = []
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError) as exc:
            offenders.append(f"{path.name}: 解析失败 {exc}")
            continue
        for node in tree.body:
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name in banned:
                    offenders.append(f"{path.name}: {name}")

    if offenders:
        print(f"  infra 纯净性：混入重框架 {offenders[:5]}")
        return False
    print(f"  infra 纯净性：{len(files)} 个模块通过")
    return True


def main(argv: list[str] | None = None) -> int:
    global DIST
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-smoke", action="store_true")
    parser.add_argument("--clean", action="store_true", help="先删除 build 与 dist")
    parser.add_argument("--dist", help="产物目录（默认 dist/MAA_AUTO_FGO；可指向备用目录避免覆盖运行中的 exe）")
    parser.add_argument("--with-device", action="store_true",
                        help="冒烟时连接模拟器（验证冻结态的 dll/adb 链路）")
    parser.add_argument("--trim-servant-art", action="store_true",
                        help="裁掉从者卡面/立绘（省约 156 MB，但会失去编队身份识别）")
    args = parser.parse_args(argv)
    if args.dist:
        DIST = Path(args.dist).resolve()

    if args.clean and BUILD.is_dir():
        # 只清构建缓存。dist 不动：删除上万个文件会触发环境的批量删除保护，
        # 而且 assets 里的大目录用"移动"处理更省事。
        shutil.rmtree(BUILD, ignore_errors=True)
        print("已清理 build/")

    print("== 构建前检查 ==")
    if not _check_infra_purity():
        print("构建前检查失败，已中止")
        return 1

    # 1) 把已有产物挪开。
    # PyInstaller 的 COLLECT 会 rmtree 目标目录，而删除上万个文件会触发
    # 环境的批量删除保护（threshold=50），导致构建失败。重命名是瞬时操作。
    if DIST.exists() and any(DIST.iterdir()):
        for i in range(1, 100):
            candidate = DIST.parent / f"prev-{i}"
            if not candidate.exists():
                shutil.move(str(DIST), str(candidate))
                print(f"旧产物已重命名为 dist/{candidate.name}（可手动删除）")
                break

    # 2) 构建
    print("== PyInstaller 构建 ==")
    start = time.perf_counter()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--distpath",
            str(DIST.parent),
            str(ROOT / "MAA_AUTO_FGO.spec"),
        ],
        cwd=str(ROOT),
    )
    if result.returncode != 0:
        print(f"构建失败，退出码 {result.returncode}")
        return result.returncode
    print(f"构建完成，用时 {time.perf_counter() - start:.0f}s")

    if not DIST.is_dir():
        print(f"未找到产物目录: {DIST}")
        return 1

    # 2) 资源落到 exe 同级
    print("\n== 复制资源 ==")
    assets_src = ROOT / "assets"
    assets_dst = DIST / "assets"

    ignore = None
    if args.trim_servant_art:
        base_image = assets_src / "resource" / "base" / "image"
        dropped = [d for d in SERVANT_ART_DIRS if (base_image / d).is_dir()]
        if dropped:
            saved = sum(_dir_size(base_image / d) for d in dropped)

            def ignore(dirpath, names, _dropped=set(dropped)):  # noqa: ANN001
                if Path(dirpath).name == "image" and Path(dirpath).parent.name == "base":
                    return [n for n in names if n in _dropped]
                return []

            print(f"  裁掉从者卡面/立绘 {len(dropped)} 个目录，省 {saved:.0f} MB：")
            print(f"    {', '.join(dropped)}")
            print("    （警告：编队身份识别将不可用）")

    # 覆盖写入，不先删除——删上万个文件会触发环境的批量删除保护
    shutil.copytree(assets_src, assets_dst, ignore=ignore, dirs_exist_ok=True)

    # 上一轮如果带了完整素材，这里用移动把它们移出 dist（移动是重命名，不是删除）
    trimmed = DIST / "_trimmed_art"
    for name in (SERVANT_ART_DIRS if args.trim_servant_art else ()):
        leftover = assets_dst / "resource" / "base" / "image" / name
        if leftover.is_dir():
            trimmed.mkdir(parents=True, exist_ok=True)
            target = trimmed / name
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            shutil.move(str(leftover), str(target))
            print(f"  移出 dist: {name}")

    print(f"  assets/ -> {assets_dst.relative_to(ROOT)}  ({_dir_size(assets_dst):.1f} MB)")

    interface = ROOT / "interface.json"
    if interface.is_file():
        shutil.copy2(interface, DIST / "interface.json")
        print("  interface.json -> dist 根目录")

    # 数据索引随包发布，保证首次运行/断网也能打开助战选择页与图鉴。
    data_index_dir = ROOT / "data" / "index"
    if data_index_dir.is_dir():
        target_dir = DIST / "data" / "index"
        target_dir.mkdir(parents=True, exist_ok=True)
        for source in sorted(data_index_dir.glob("*_index.json")):
            shutil.copy2(source, target_dir / source.name)
            print(f"  data/index/{source.name} -> dist/data/index")
        for source in sorted(data_index_dir.glob("*.npz")):
            shutil.copy2(source, target_dir / source.name)
            print(f"  data/index/{source.name} -> dist/data/index")

    # 离线热更基线：没有网络时“检查更新”至少能识别本地包，不会报无清单。
    update_dir = ROOT / "update"
    if update_dir.is_dir():
        shutil.copytree(update_dir, DIST / "update", dirs_exist_ok=True)
        print("  update/ -> dist/update")

    internal = DIST / "_internal"
    if internal.is_dir():
        _sync_vc_runtime(internal)

    exe = DIST / "MAA_AUTO_FGO.exe"
    if not exe.is_file():
        print(f"未找到 exe: {exe}")
        return 1

    print(f"\n产物: {DIST}")
    print(f"总体积: {_dir_size(DIST):.1f} MB")

    if args.skip_smoke:
        return 0

    # 3) 冒烟：exe 内部自检
    print("\n== 冒烟（exe --headless --selftest）==")
    cmd = [str(exe), "--headless", "--selftest"]
    if args.with_device:
        cmd.append("--with-device")
    smoke = subprocess.run(
        cmd,
        cwd=str(DIST),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    for line in (smoke.stdout or "").splitlines():
        print(f"  {line}")
    if smoke.returncode != 0:
        tail = (smoke.stderr or "")[-800:]
        print(f"自检失败，退出码 {smoke.returncode}")
        if tail:
            print(tail)
    else:
        print("自检通过（退出码 0）")
    return smoke.returncode


if __name__ == "__main__":
    sys.exit(main())
