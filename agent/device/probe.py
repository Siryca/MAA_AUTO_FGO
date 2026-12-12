"""模拟器探测。纯标准库实现，不依赖 MaaFW，便于单测与自检。

探测顺序（找到即停）：
1. 上次成功连接（调用方传入）
2. MuMu 12：MuMuManager.exe info -v <idx> 解析 adb_port，
   并对每个「已启动」实例做 connect + shell 验证，跳过 ADB 没开的实例
3. 雷电 9：ldconsole.exe list2 解析实例，端口 5555 + 2*index

系统 adb devices 不参与自动选择：真机分辨率不一定是 1280x720，
误选会让后续识别全部错位；需要时用 `--serial` 显式指定。

原则：端口一律探测获得，不硬编码。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from agent.infra.errors import DeviceError
from agent.infra.logging import get_logger

log = get_logger("device")

_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

MUMU_CANDIDATES = (
    "MuMu/nx_main/MuMuManager.exe",
    "MuMu/nx_device/12.0/shell/MuMuManager.exe",
    "Program Files/Netease/MuMu Player 12/shell/MuMuManager.exe",
    "Program Files/Netease/MuMuPlayerGlobal-12.0/shell/MuMuManager.exe",
    "Program Files/Netease/MuMu/nx_main/MuMuManager.exe",
)

LD_CANDIDATES = (
    "LDPlayer/LDPlayer9/ldconsole.exe",
    "LDPlayer9/ldconsole.exe",
    "leidian/LDPlayer9/ldconsole.exe",
)

_DRIVES = ("C:", "D:", "E:", "F:", "G:")


@dataclass(frozen=True)
class DeviceInfo:
    emulator: str  # mumu / ldplayer / adb
    adb_path: Path
    address: str
    instance: int = 0
    manager: Path | None = None
    running: bool = True
    """实例是否已启动。未启动时需要先 start_emulator()，否则 connect 必然失败。"""
    name: str = ""
    """模拟器实例名（MuMu 的 name 字段），用于多开时区分实例。"""
    adb_ready: bool = True
    """ADB 端口是否真的可用（connect + shell 成功）。

    `running=True` 只说明模拟器进程/Android 起来了，不代表 ADB 调试已开。
    2026-12-12 实测：MuMu 实例 0 进程在跑，但 16384 端口拒绝连接；
    旧逻辑直接返回实例 0，MaaFW 报 `adb shell settings` 失败，很难定位。
    """

    @property
    def label(self) -> str:
        if self.emulator == "mumu":
            if not self.running:
                state = "（未启动）"
            elif not self.adb_ready:
                state = "（ADB 未就绪）"
            else:
                state = ""
            name = f" · {self.name}" if self.name else ""
            return f"MuMu 12 实例 {self.instance}{name}{state}"
        if self.emulator == "ldplayer":
            state = "" if self.running else "（未启动）"
            return f"雷电 9 实例 {self.instance}{state}"
        return f"ADB {self.address}"


def _run(args: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    # 不要把本进程的 Qt 环境泄漏给模拟器管理器：MuMuManager 自己也是 Qt 应用，
    # 如果继承了 QT_QPA_PLATFORM=offscreen 会弹「no Qt platform plugin」错误框，
    # 探测就永远等不到结果。ADB 不受影响。
    env = os.environ.copy()
    for key in (
        "QT_QPA_PLATFORM",
        "QT_QPA_PLATFORM_PLUGIN_PATH",
        "QT_PLUGIN_PATH",
        "QML2_IMPORT_PATH",
    ):
        env.pop(key, None)
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=_NO_WINDOW,
        check=False,
        env=env,
    )


def _find(candidates: tuple[str, ...]) -> Path | None:
    for drive in _DRIVES:
        for rel in candidates:
            path = Path(drive) / rel
            if path.is_file():
                return path.resolve()
    return None


def find_mumu_manager() -> Path | None:
    env = os.environ.get("MUMU_MANAGER")
    if env:
        path = Path(env).expanduser()
        if path.is_file():
            return path.resolve()
    return _find(MUMU_CANDIDATES)


def find_ld_console() -> Path | None:
    env = os.environ.get("LDPLAYER_PATH")
    if env:
        base = Path(env).expanduser()
        for name in ("ldconsole.exe", "LDPlayer9/ldconsole.exe"):
            path = base / name
            if path.is_file():
                return path.resolve()
    return _find(LD_CANDIDATES)


def _mumu_info(manager: Path, index: int) -> dict | None:
    """读单个实例信息。实例不存在时 MuMu 返回全 null，视为 None。"""
    try:
        result = _run([str(manager), "info", "-v", str(index)])
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.debug("MuMu info(%s) 调用失败: %s", index, exc)
        return None

    if result.returncode != 0:
        return None

    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict) or data.get("index") is None:
        return None
    return data


def _adb_ready(adb: Path, address: str) -> bool:
    """ADB 端口是否真的能用：connect 成功 + shell echo 回 ok。

    只看 `MuMuManager info` 的 `is_android_started` 不够：实例进程在跑，
    但 ADB 调试可能没开/端口没监听，MaaFW 会在 `adb shell settings` 处
    报一句 `child return error`，看不出是 ADB 没开。
    """
    try:
        connected = _run([str(adb), "connect", address], timeout=5.0)
        output = f"{connected.stdout or ''}{connected.stderr or ''}".lower()
        if "cannot connect" in output or "failed" in output:
            return False
        result = _run([str(adb), "-s", address, "shell", "echo", "ok"], timeout=5.0)
        return result.returncode == 0 and "ok" in (result.stdout or "").lower()
    except (OSError, subprocess.TimeoutExpired):
        return False


def probe_mumu(
    instance: int | None = None,
    manager: Path | None = None,
    max_index: int = 16,
) -> DeviceInfo | None:
    """探测 MuMu 实例。

    instance=None 时扫描 0..max_index-1：优先返回**运行中且 ADB 真的可用**的实例；
    没有则返回第一个存在的实例（running=False，调用方需要先启动）；
    有进程但 ADB 未就绪的实例也会返回（adb_ready=False），让上层给出明确提示，
    而不是让 MaaFW 报一句看不懂的 `adb shell` 失败。
    """
    manager = manager or find_mumu_manager()
    if manager is None:
        return None

    adb = manager.with_name("adb.exe")
    if not adb.is_file():
        log.warning("MuMu 目录下未找到 adb.exe: %s", manager)
        return None

    indexes = [instance] if instance is not None else range(max_index)
    fallback: DeviceInfo | None = None
    unready: DeviceInfo | None = None

    for idx in indexes:
        data = _mumu_info(manager, idx)
        if data is None:
            continue

        port = data.get("adb_port")
        started = bool(data.get("is_process_started")) and bool(data.get("is_android_started"))

        if started and port:
            address = f"127.0.0.1:{int(port)}"
            info = DeviceInfo(
                emulator="mumu",
                adb_path=adb.resolve(),
                address=address,
                instance=idx,
                manager=manager,
                running=True,
                adb_ready=False,
            )
            if _adb_ready(adb, address):
                return DeviceInfo(
                    emulator="mumu",
                    adb_path=adb.resolve(),
                    address=address,
                    instance=idx,
                    manager=manager,
                    running=True,
                    adb_ready=True,
                )
            if unready is None:
                unready = info
            log.warning("MuMu 实例 %s 已启动，但 ADB %s 不可用", idx, address)
            continue

        if fallback is None:
            # 实例存在但没启动：记下备用，端口用官方推导规则 16384 + 32*index
            fallback = DeviceInfo(
                emulator="mumu",
                adb_path=adb.resolve(),
                address=f"127.0.0.1:{16384 + 32 * idx}",
                instance=idx,
                manager=manager,
                running=False,
                adb_ready=False,
            )

    return unready or fallback


def probe_mumu_all(
    manager: Path | None = None,
    max_index: int = 64,
) -> list[DeviceInfo]:
    """枚举 MuMu 所有已创建的实例，而不是找到第一个就返回。

    用 `MuMuManager info -v all` 一次拿全量，避免多开时逐个实例起进程。
    运行中的实例会逐个做 ADB 就绪检查；未启动/ADB 未就绪的实例也保留，
    交给客户端展示状态，由用户决定连接哪一个。
    """
    manager = manager or find_mumu_manager()
    if manager is None:
        return []

    adb = manager.with_name("adb.exe")
    if not adb.is_file():
        log.warning("MuMu 目录下未找到 adb.exe: %s", manager)
        return []

    try:
        result = _run([str(manager), "info", "-v", "all"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.debug("MuMu info(-v all) 调用失败: %s", exc)
        return []
    if result.returncode != 0:
        return []

    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []

    devices: list[DeviceInfo] = []
    for key, item in data.items():
        if not isinstance(item, dict):
            continue
        try:
            idx = int(item.get("index", key))
        except (TypeError, ValueError):
            continue
        if idx < 0 or idx >= max_index:
            continue

        port = item.get("adb_port")
        try:
            port_num = int(port) if port else 0
        except (TypeError, ValueError):
            port_num = 0
        address = f"127.0.0.1:{port_num or 16384 + 32 * idx}"
        started = bool(item.get("is_process_started")) and bool(item.get("is_android_started"))
        devices.append(
            DeviceInfo(
                emulator="mumu",
                adb_path=adb.resolve(),
                address=address,
                instance=idx,
                manager=manager,
                running=started,
                name=str(item.get("name") or "").strip(),
                adb_ready=_adb_ready(adb, address) if started and port_num else False,
            )
        )

    devices.sort(key=lambda d: d.instance)
    return devices


def probe_ldplayer_all(console: Path | None = None) -> list[DeviceInfo]:
    """枚举雷电所有已创建的实例，保留未启动实例供客户端展示。"""
    console = console or find_ld_console()
    if console is None:
        return []

    adb = console.with_name("adb.exe")
    if not adb.is_file():
        log.warning("雷电目录下未找到 adb.exe: %s", console)
        return []

    try:
        result = _run([str(console), "list2"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("ldconsole 调用失败: %s", exc)
        return []

    devices: list[DeviceInfo] = []
    for line in (result.stdout or "").splitlines():
        parts = line.split(",")
        if len(parts) < 6:
            continue
        try:
            index = int(parts[0])
            started = parts[4].strip() == "1"
        except ValueError:
            continue
        address = f"127.0.0.1:{5555 + index * 2}"
        name = parts[1].strip() if len(parts) > 1 else ""
        devices.append(
            DeviceInfo(
                emulator="ldplayer",
                adb_path=adb.resolve(),
                address=address,
                instance=index,
                manager=console,
                running=started,
                name=name,
                adb_ready=_adb_ready(adb, address) if started else False,
            )
        )

    devices.sort(key=lambda d: d.instance)
    return devices


def list_devices() -> list[DeviceInfo]:
    """返回所有可展示的模拟器实例：MuMu 优先，雷电随后。

    单个模拟器探测失败不影响另一个；结果可能包含未启动/ADB 未就绪的实例。
    """
    devices: list[DeviceInfo] = []
    for fn in (probe_mumu_all, probe_ldplayer_all):
        try:
            devices.extend(fn())
        except Exception as exc:  # noqa: BLE001 探测失败不应阻塞另一家模拟器
            log.warning("%s 探测异常: %s", getattr(fn, "__name__", "probe"), exc)
    return devices


def pick_default_device(devices: list[DeviceInfo]) -> DeviceInfo | None:
    """在实例列表里挑默认选中项：ADB 就绪优先，其次运行中，最后第一个。"""
    for info in devices:
        if info.running and info.adb_ready:
            return info
    for info in devices:
        if info.running:
            return info
    return devices[0] if devices else None


def probe_ldplayer(instance: int = 0, console: Path | None = None) -> DeviceInfo | None:
    console = console or find_ld_console()
    if console is None:
        return None

    adb = console.with_name("adb.exe")
    if not adb.is_file():
        log.warning("雷电目录下未找到 adb.exe: %s", console)
        return None

    try:
        result = _run([str(console), "list2"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("ldconsole 调用失败: %s", exc)
        return None

    for line in (result.stdout or "").splitlines():
        parts = line.split(",")
        if len(parts) < 6:
            continue
        try:
            index = int(parts[0])
            started = parts[4].strip() == "1"
        except ValueError:
            continue
        if index != instance or not started:
            continue
        # 雷电默认 5555 起，多开步长 2
        address = f"127.0.0.1:{5555 + index * 2}"
        return DeviceInfo(
            emulator="ldplayer",
            adb_path=adb.resolve(),
            address=address,
            instance=index,
            manager=console,
            running=True,
            adb_ready=_adb_ready(adb, address),
        )

    return None


def probe_adb_devices(adb: Path | None = None) -> list[str]:
    binary = adb or shutil.which("adb")
    if not binary:
        return []
    try:
        result = _run([str(binary), "devices"])
    except (OSError, subprocess.TimeoutExpired):
        return []
    serials = []
    for line in (result.stdout or "").splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            serials.append(parts[0])
    return serials


def probe_default_device() -> DeviceInfo | None:
    """按优先级找第一个可用设备。找不到返回 None（是环境问题，不是异常）。

    优先返回 `adb_ready=True` 的实例；如果 MuMu 有进程但 ADB 没开，
    会继续试雷电，最后才退回那个未就绪的实例，让上层给出明确提示。
    """
    fallback: DeviceInfo | None = None
    for probe in (probe_mumu, probe_ldplayer):
        try:
            info = probe()
        except Exception as exc:  # noqa: BLE001 探测不应因单个模拟器异常而中断
            log.warning("%s 探测异常: %s", getattr(probe, "__name__", "probe"), exc)
            continue
        if info is None:
            continue
        if info.adb_ready:
            return info
        if fallback is None:
            fallback = info
    return fallback


def connect_adb(info: DeviceInfo, timeout: float = 20.0) -> None:
    """确保设备在线。失败抛 DeviceError。"""
    try:
        result = _run([str(info.adb_path), "connect", info.address], timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DeviceError(f"adb connect 失败: {exc}") from exc

    output = f"{result.stdout or ''}{result.stderr or ''}"
    if "cannot connect" in output or "failed" in output.lower():
        raise DeviceError(f"无法连接到 {info.address}: {output.strip()[:200]}")


def start_emulator(info: DeviceInfo, timeout: float = 90.0) -> None:
    """启动模拟器实例。MaaFramework 不负责拉起进程，必须自己补。"""
    if info.manager is None:
        raise DeviceError("没有模拟器管理器路径，无法启动")

    if info.emulator == "mumu":
        args = [str(info.manager), "control", "-v", str(info.instance), "launch"]
    elif info.emulator == "ldplayer":
        args = [str(info.manager), "launch", "--index", str(info.instance)]
    else:
        raise DeviceError(f"不支持启动 {info.emulator}")

    result = _run(args, timeout=timeout)
    if result.returncode != 0:
        raise DeviceError(f"启动模拟器失败: {(result.stderr or '').strip()[:200]}")
