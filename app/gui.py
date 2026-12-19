"""GUI 入口。

优先 PySide6 完整桌面客户端；当前环境没有 PySide6 时退回浏览器预览
（标准库 HTTP 服务），保证「能看到实时画面」这条验收在任何环境都能走通。
"""

from __future__ import annotations

import webbrowser

from agent.device.controller import MaaDevice
from agent.device.probe import probe_default_device
from agent.infra import paths as paths_mod
from agent.infra.logging import get_logger

log = get_logger("gui")


def _has_pyside() -> bool:
    """当前环境是否装有 PySide6（决定走完整桌面客户端还是浏览器预览兜底）。"""
    try:
        import PySide6  # noqa: F401, PLC0415

        return True
    except Exception:  # noqa: BLE001
        return False


def _run_preview_fallback() -> int:
    """无 Qt 时的过渡方案：起本地预览服务并打开浏览器。"""
    from app.preview import PreviewServer, encode_jpeg, wait_until_interrupted

    info = probe_default_device()
    if info is None:
        print("未发现可用设备。请启动 MuMu 12 或雷电 9 后重试。")
        return 6

    device = MaaDevice(info)
    try:
        device.connect()
    except Exception as exc:  # noqa: BLE001
        print(f"连接失败: {exc}")
        return 6

    last: dict[str, object] = {"jpeg": None}

    def framer() -> bytes | None:
        """预览服务每帧回调：截图失败时沿用上一帧 JPEG，避免页面显示「取帧失败」闪断。"""
        try:
            image = device.screencap()
        except Exception:  # noqa: BLE001
            return last["jpeg"]  # type: ignore[return-value]
        data = encode_jpeg(image)
        if data:
            last["jpeg"] = data
        return data

    server = PreviewServer(framer)
    url = server.start()
    print(f"预览已启动：{url}")
    print("浏览器未自动打开时，手动访问上面的地址。Ctrl+C 退出。")
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass

    try:
        wait_until_interrupted()
    finally:
        server.stop()
        device.disconnect()
    return 0


def run_gui() -> int:
    """GUI 入口：有 PySide6 走完整窗口，否则退回浏览器预览并打印提示。"""
    if _has_pyside():
        from app.window import run_window  # noqa: PLC0415

        return run_window()

    log.warning("未检测到 PySide6，退回浏览器预览模式")
    print("提示：当前为过渡模式（浏览器预览）。安装 PySide6 后即启用完整窗口。")
    return _run_preview_fallback()
