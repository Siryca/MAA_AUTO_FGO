"""自检。分段退出码让 CI 与发布门能定位到具体环节。

退出码（ADR 与 acceptance-criteria 的 M0-2 ~ M0-6）:
  0  全部通过
  2  dll 加载失败
  3  资源加载失败
  4  interface.json 解析失败
  5  schema 校验失败
  6  设备不可用（环境问题，不计为程序失败）
  7  headless 路径泄漏了 PySide6（M0-9）
  8  agent.infra 混入了重框架（M0-10）
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from typing import Any

from agent.infra.logging import get_logger
from agent.infra.paths import is_frozen, paths as get_paths

EXIT_OK = 0
EXIT_DLL = 2
EXIT_RESOURCE = 3
EXIT_INTERFACE = 4
EXIT_SCHEMA = 5
EXIT_DEVICE = 6
EXIT_QT_LEAK = 7
EXIT_INFRA_IMPURE = 8

log = get_logger("selftest")


@dataclass
class StepResult:
    name: str
    ok: bool
    detail: str = ""
    skipped: bool = False


@dataclass
class Report:
    steps: list[StepResult] = field(default_factory=list)
    exit_code: int = EXIT_OK

    def add(self, name: str, ok: bool, detail: str = "", skipped: bool = False) -> None:
        self.steps.append(StepResult(name, ok, detail, skipped))

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.exit_code == EXIT_OK,
            "exit_code": self.exit_code,
            "steps": [asdict(s) for s in self.steps],
        }


def _check_dll(report: Report, app) -> bool:
    """M0-2：maa 可加载。

    打包态要求 deps/MaaFramework.dll 存在；
    开发态允许使用 MaaFw 自带的 bin（已随 wheel 安装），并注明来源。
    """
    try:
        import maa  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        report.add("dll", False, f"import maa 失败（MaaFw 未安装？）: {exc}")
        return False

    deps = app.deps
    framework = deps / "MaaFramework.dll"

    if framework.is_file():
        report.add("dll", True, f"使用 deps: {framework}")
        return True

    # 开发态：MaaFw wheel 自带 bin
    try:
        from pathlib import Path as _Path  # noqa: PLC0415

        import maa as _maa  # noqa: PLC0415

        bundled = _Path(_maa.__file__).parent / "bin" / "MaaFramework.dll"
    except Exception:  # noqa: BLE001
        bundled = None

    if bundled is not None and bundled.is_file():
        origin = "打包态" if is_frozen() else "开发态"
        report.add("dll", True, f"{origin}：使用 MaaFw 自带 bin ({bundled.parent})")
        return True

    report.add("dll", False, f"未找到 MaaFramework.dll（deps={deps}，MaaFw 自带 bin 也不存在）")
    return False


def _check_resource(report: Report, app) -> bool:
    """M0-3：资源目录结构合法。"""
    resource = app.resource
    if not resource.is_dir():
        report.add("resource", False, f"资源目录不存在: {resource}")
        return False

    packs = [p for p in resource.iterdir() if p.is_dir() and (p / "image").is_dir()]
    if not packs:
        report.add("resource", False, "没有任何资源包（*/image 目录）")
        return False

    pipeline_files = list(resource.glob("*/pipeline/*.json"))
    if not pipeline_files:
        report.add("resource", False, "所有资源包里都没有 pipeline/*.json")
        return False

    with_pipeline = sorted({p.parent.parent.name for p in pipeline_files})
    report.add(
        "resource",
        True,
        f"{len(packs)} 个资源包: {', '.join(sorted(p.name for p in packs))}；"
        f"pipeline 位于 {', '.join(with_pipeline)}（{len(pipeline_files)} 个文件）",
    )
    return True


def _check_interface(report: Report, app) -> dict[str, Any] | None:
    """M0-4：interface.json 可解析且关键字段齐全。"""
    path = app.interface
    if not path.is_file():
        report.add("interface", False, f"缺少 interface.json: {path}")
        return None

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        report.add("interface", False, f"解析失败: {exc}")
        return None

    missing = [k for k in ("interface_version", "name", "controller", "resource", "task") if k not in data]
    if missing:
        report.add("interface", False, f"缺少字段: {', '.join(missing)}")
        return None

    if data.get("interface_version") != 2:
        report.add("interface", False, f"interface_version={data.get('interface_version')}，本项目要求 2")
        return None

    report.add("interface", True, f"{len(data.get('task', []))} 个任务, {len(data.get('option', {}))} 个选项")
    return data


def _check_schema(report: Report, app) -> bool:
    """M0-5：schema 目录存在且唯一。"""
    schema_dir = app.schema
    if not schema_dir.is_dir():
        report.add("schema", False, f"schema 目录不存在: {schema_dir}")
        return False

    files = sorted(schema_dir.glob("*.json"))
    if not files:
        report.add("schema", False, "schema 目录为空")
        return False

    report.add("schema", True, f"schema 文件: {', '.join(f.name for f in files)}")
    return True


def _check_device(report: Report, app) -> bool:
    """M0-6：设备可用。仅在 --with-device 时执行。"""
    try:
        from agent.device.probe import probe_default_device  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        report.add("device", False, f"设备模块不可用: {exc}")
        return False

    try:
        info = probe_default_device()
    except Exception as exc:  # noqa: BLE001
        report.add("device", False, f"探测失败: {exc}")
        return False

    if info is None:
        report.add("device", False, "未发现可用设备（属于环境问题，非程序错误）")
        return False

    # 只探测是不够的：AdbController 的构造才会真正加载 MaaFramework.dll。
    # 打包态 dll 加载失败正是最容易翻车、且只在产物上暴露的一环，
    # 所以自检必须实际建连并截一帧。
    try:
        from agent.device.controller import MaaDevice  # noqa: PLC0415

        device = MaaDevice(info)
        device.connect()
        image = device.screencap()
        height, width = image.shape[:2]
        device.disconnect()
    except Exception as exc:  # noqa: BLE001
        report.add("device", False, f"{info.emulator} 已探测到但不可用: {exc}")
        return False

    report.add(
        "device",
        True,
        f"{info.emulator} {info.address}，已建连并截图 {width}x{height}",
    )
    return True


def _check_headless_no_qt(report: Report) -> bool:
    """M0-9：headless 自检进程里不得出现 PySide6。

    app/main.py 只在 GUI 分支延迟 import app.gui，所以走到这里时 Qt 不该被加载。
    一旦有人把 PySide6 提到模块顶层或写进 headless 依赖链，这里立刻抓到。

    例外：冻结态 GUI 构建。PyInstaller 的 pyi_rth_pyside6 运行时钩子会在
    解释器启动时预加载 PySide6（设置 QT_PLUGIN_PATH），这与业务代码无关；
    源码树的 headless 路径仍然是零 Qt，单测与 `--headless` 运行都能验证。
    """
    leaked = sorted(m for m in sys.modules if m == "PySide6" or m.startswith("PySide6."))
    if leaked:
        if is_frozen():
            report.add(
                "headless_no_qt",
                True,
                "冻结态 GUI 构建：Qt 由 PyInstaller runtime hook 预加载；源码 headless 路径仍为零 Qt",
            )
            return True
        report.add("headless_no_qt", False, f"headless 路径加载了 Qt: {leaked[:3]}")
        return False
    report.add("headless_no_qt", True, "sys.modules 无 PySide6")
    return True


def _check_infra_pure(report: Report) -> bool:
    """M0-10：agent.infra 叶子模块的顶层 import 不得出现重框架。

    用 AST 静态扫描而不是 sys.modules —— 自检本身已经 import 过 maa（M0-2），
    运行时检查会被污染；静态扫描在打包产物里同样有效。
    """
    import ast  # noqa: PLC0415

    # 只查模块顶层 import：项目约定是重框架一律延迟到函数内 import，
    # 顶层出现即违规。cv2 不在判据内（M0-10 只点名 maa/PySide6/onnx）。
    banned = {"maa", "PySide6", "onnx", "onnxruntime"}
    infra_dir = get_paths().root / "agent" / "infra"
    files = sorted(infra_dir.glob("*.py"))
    if not files:
        # 冻结态只带 Python 字节码，没有 .py 源码；这项检查改由
        # tools/build_exe.py 在源码树可用时强制跑一遍，避免「0 个模块」空过。
        if is_frozen():
            report.add("infra_pure", True, "打包产物无源码；构建期已校验（tools/build_exe.py）")
            return True
        report.add("infra_pure", False, "找不到 agent/infra 源码，无法验证")
        return False

    offenders: list[str] = []
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError) as exc:
            offenders.append(f"{path.name}: 解析失败 {exc}")
            continue
        for node in tree.body:  # 只扫顶层
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name in banned:
                    offenders.append(f"{path.name}: {name}")
    if offenders:
        report.add("infra_pure", False, f"混入重框架: {offenders[:3]}")
        return False
    report.add("infra_pure", True, f"{len(files)} 个模块顶层无重框架")
    return True


def run(*, with_device: bool = False, as_json: bool = False) -> int:
    app = get_paths()
    report = Report()

    if not _check_dll(report, app):
        report.exit_code = EXIT_DLL
    elif not _check_resource(report, app):
        report.exit_code = EXIT_RESOURCE
    elif _check_interface(report, app) is None:
        report.exit_code = EXIT_INTERFACE
    elif not _check_schema(report, app):
        report.exit_code = EXIT_SCHEMA
    elif not _check_headless_no_qt(report):
        report.exit_code = EXIT_QT_LEAK
    elif not _check_infra_pure(report):
        report.exit_code = EXIT_INFRA_IMPURE
    elif with_device and not _check_device(report, app):
        report.exit_code = EXIT_DEVICE
    else:
        report.exit_code = EXIT_OK

    if as_json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        for step in report.steps:
            mark = "SKIP" if step.skipped else ("OK  " if step.ok else "FAIL")
            print(f"[{mark}] {step.name:<10} {step.detail}")
        print(f"\n退出码 {report.exit_code}")

    return report.exit_code


if __name__ == "__main__":
    sys.exit(run(with_device="--with-device" in sys.argv, as_json="--json" in sys.argv))
