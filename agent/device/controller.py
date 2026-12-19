"""MaaFramework Adb 控制器的封装。

只暴露本项目需要的动作，且把 maa 的导入延迟到真正使用时 ——
没有安装 MaaFw 时，本模块仍可被 import（便于静态检查与单测）。

截图/输入位标志见 docs/adr 与 02 文档：
    screencap = EncodeToFileAndPull | Encode | RawWithGzip | EmulatorExtras = 71
    input     = AdbShell | MinitouchAndAdbKey | Maatouch | EmulatorExtras = 15
EmulatorExtras 是唯一「极快 + 无损」的方式，但默认组合不含它，必须显式加。
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

from agent.device.probe import DeviceInfo
from agent.infra.errors import DeviceError
from agent.infra.logging import get_logger

log = get_logger("controller")

SCREENCAP_METHODS = 1 | 2 | 4 | 64  # 71
# 2026-12-12 实测：MuMu 实例 2（1600×900 / rotation=90）走 EmulatorExtras
# touch 时，MaaFW 会把 1280 空间的点击点再旋转一次，187,705 被送到 19,234，
# 结果点行动力「+」变成了点左上角。截图走 EmulatorExtras 仍然正常，所以只把
# 输入降级到 ADB / Minitouch / Maatouch，不接受 EmulatorExtras 输入。
INPUT_METHODS = 1 | 2 | 4  # 7

MUMU_EXTRAS_LIB = ("nx_main/sdk/external_renderer_ipc.dll", "shell/sdk/external_renderer_ipc.dll")


_DLL_HANDLES: list = []
_PRELOADED = False


def _preload_maa_dlls() -> None:
    """把 maa/bin 里的 dll 预先装进进程。

    为什么必须自己预加载：
        打包后 PyInstaller 会给 ctypes 打补丁，加载失败时只抛一句
        "Failed to load dynlib/dll ... when the application was frozen"，
        连 winerror 都是 None，完全看不出原因。
        实测这些 dll 用 `winmode=LOAD_WITH_ALTERED_SEARCH_PATH` 在普通进程里
        全部能加载，说明文件没问题，是冻结环境的默认搜索策略不认同目录依赖。

    做法：按依赖顺序多轮尝试，直到一轮没有任何进展为止。
        Windows 按模块基名去重，所以先装进来的依赖会被后续加载复用；
        maa 自己再 WinDLL 同名文件时直接命中已加载模块。
    """
    global _PRELOADED
    if _PRELOADED or sys.platform != "win32":
        return
    _PRELOADED = True

    import ctypes

    try:
        import maa as _maa
    except Exception:  # noqa: BLE001
        return

    bin_dir = Path(_maa.__file__).parent / "bin"
    if not bin_dir.is_dir():
        return

    if hasattr(os, "add_dll_directory"):
        try:
            _DLL_HANDLES.append(os.add_dll_directory(str(bin_dir)))
        except OSError:
            pass

    changed = True
    pending = sorted(bin_dir.glob("*.dll"))
    while pending and changed:
        changed = False
        remaining = []
        for dll in pending:
            try:
                _DLL_HANDLES.append(ctypes.WinDLL(str(dll), winmode=0x00000008))
                changed = True
            except OSError:
                remaining.append(dll)
        if len(remaining) == len(pending):
            break
        pending = remaining


def build_extras_config(info: DeviceInfo, package: str = "") -> dict | None:
    """构造 EmulatorExtras 的 config。

    MaaFramework 不会自动探测 MuMu 路径，必须显式给 extras.mumu：
      enable=true + path=MuMu 根目录 + index=实例序号

    缺这项时上层会回退到普通 ADB，功能正常但截图慢 4–10 倍。
    找不到加速库时返回 None，让上层安静回退，不产生误导性的报错。
    """
    if info.emulator != "mumu" or info.manager is None:
        return None

    root = info.manager.parent.parent  # <MuMu>/nx_main/MuMuManager.exe -> <MuMu>
    if not any((root / rel).is_file() for rel in MUMU_EXTRAS_LIB):
        log.warning("未找到 MuMu 加速库，跳过 EmulatorExtras: %s", root)
        return None

    return {
        "extras": {
            "mumu": {
                "enable": True,
                "path": str(root),
                "index": info.instance,
                "app_package": package,
            }
        }
    }


class MaaDevice:
    """一个已连接或待连接的设备。生命周期：connect() → 使用 → disconnect()。"""

    def __init__(self, info: DeviceInfo) -> None:
        """记录待连接设备信息；控制器对象在 connect() 里才创建。"""
        self.info = info
        self._controller: Any = None
        self._connected = False

    @property
    def connected(self) -> bool:
        """是否已成功 connect() 且尚未 disconnect()。"""
        return self._connected

    @property
    def controller(self) -> Any:
        """底层 MaaFW AdbController；未连接时抛 DeviceError（调用方需先 connect）。"""
        if self._controller is None:
            raise DeviceError("控制器尚未创建，请先调用 connect()")
        return self._controller

    def connect(self, timeout: float = 60.0, package: str = "") -> bool:
        """创建并连接控制器。失败抛 DeviceError。

        package 用于 EmulatorExtras 定位游戏所在的虚拟屏，留空则用主屏。
        """
        _preload_maa_dlls()

        try:
            from maa.controller import AdbController  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            raise DeviceError(f"无法导入 maa（MaaFw 未安装？）: {exc}") from exc

        if not self.info.running:
            raise DeviceError(
                f"{self.info.label} 未启动，请先启动模拟器实例后再连接"
            )
        if not getattr(self.info, "adb_ready", True):
            raise DeviceError(
                f"{self.info.label}：ADB 端口 {self.info.address} 不可用。"
                f"请在模拟器设置里开启 ADB 调试（或重启实例）后重试。"
            )

        extras = build_extras_config(self.info, package)
        if extras:
            log.info("启用 EmulatorExtras: %s 实例 %s", extras["extras"]["mumu"]["path"], self.info.instance)

        try:
            controller = AdbController(
                adb_path=str(self.info.adb_path),
                address=self.info.address,
                screencap_methods=SCREENCAP_METHODS,
                input_methods=INPUT_METHODS,
                config=extras,
            )
        except Exception as exc:  # noqa: BLE001
            winerror = getattr(exc, "winerror", None)
            detail = f"{exc}"
            if winerror is not None:
                detail += f"（winerror={winerror}）"
            raise DeviceError(f"创建 AdbController 失败: {detail}") from exc

        job = controller.post_connection().wait()
        if not getattr(job.status, "succeeded", False):
            raise DeviceError(f"连接失败: {job.status}")

        self._controller = controller
        self._connected = True
        log.info("已连接 %s (%s)", self.info.label, self.info.address)
        return True

    def screencap(self) -> Any:
        """截一帧。返回 numpy ndarray（BGR）。"""
        job = self.controller.post_screencap().wait()
        if not getattr(job.status, "succeeded", False):
            raise DeviceError(f"截图失败: {job.status}")
        image = job.get()
        if image is None:
            raise DeviceError("截图返回空")
        return image

    def click(self, x: int, y: int) -> bool:
        """在 1280×720 坐标系下点击一次；返回底层任务是否成功。"""
        job = self.controller.post_click(int(x), int(y)).wait()
        return bool(getattr(job.status, "succeeded", False))

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int = 400) -> bool:
        """一次滑动。duration 单位毫秒，太短会被识别成 fling，落点不可控。"""
        job = self.controller.post_swipe(
            int(x1), int(y1), int(x2), int(y2), int(duration)
        ).wait()
        return bool(getattr(job.status, "succeeded", False))

    def start_app(self, package: str) -> bool:
        """通过 ADB 拉起 ``package``（供「启动游戏」任务的 launch_game 动作注入）。"""
        job = self.controller.post_start_app(package).wait()
        return bool(getattr(job.status, "succeeded", False))

    def stop_app(self, package: str) -> bool:
        """force-stop ``package``（restart=true 时先杀后启，保证冷启动）。"""
        job = self.controller.post_stop_app(package).wait()
        return bool(getattr(job.status, "succeeded", False))

    def image_size(self) -> tuple[int, int]:
        """返回 (width, height)。"""
        image = self.screencap()
        height, width = image.shape[:2]
        return width, height

    def benchmark_screencap(self, rounds: int = 5) -> float:
        """实测单帧耗时（毫秒）。用于自检判断是否需要进兼容模式。"""
        self.screencap()  # 预热
        start = time.perf_counter()
        for _ in range(rounds):
            self.screencap()
        return (time.perf_counter() - start) * 1000 / rounds

    def disconnect(self) -> None:
        """释放控制器引用并标记未连接（MaaFW 控制器随对象回收关闭连接）。"""
        self._controller = None
        self._connected = False
