# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（onedir）。

三个关键点：

1. **onedir 而不是 onefile。** onefile 每次启动要把 300+ MB 解压到临时目录，
   冷启动几十秒；而且杀软对自解压行为更敏感。onedir 双击即用。
2. **maa 的 bin 必须按原结构收集。** `maa/__init__.py` 用
   `Path(__file__).parent / "bin"` 找 dll，`collect_all` 会保留这个布局；
   手工逐个拷 dll 到别处反而会让它找不到。
3. **assets 与 interface.json 要落在 exe 同级**（由 tools/build_exe.py 复制）。
   `agent/infra/paths.py` 在冻结态把 root 定为 exe 所在目录，不认 _internal。
"""

from PyInstaller.utils.hooks import collect_all

hiddenimports = [
    "cv2",
    "numpy",
    # 桌面客户端是运行时延迟导入的，显式列出避免 modulegraph 漏掉。
    "app.client",
    "app.window",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "PySide6.QtNetwork",
]
datas = []
binaries = []

for _pkg in ("maa", "MaaAgentBinary"):
    # 注意大小写：PyPI 包名是 MaaAgentBinary。写成小写时 PyInstaller 会把它
    # 当成「不是 package 的模块」，静默收集 0 个文件（2026-12-12 实测）。
    try:
        _d, _b, _h = collect_all(_pkg)
    except Exception as exc:  # 可选依赖，缺了不该阻断构建
        print(f"跳过可选包 {_pkg}: {exc}")
        continue
    datas += _d
    binaries += _b
    hiddenimports += _h

a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 不用的 Qt 模块，避免 PySide6 hook 把 WebEngine/Quick 一起收进来。
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtQuickWidgets",
        "PySide6.Qt3DCore",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PyQt5", "PyQt6", "tkinter",
        # 用不到的重型包
        "matplotlib", "pandas", "scipy", "pytest", "PIL",
        "setuptools", "pip", "wheel",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Trismegistus",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/icon/trismegistus.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Trismegistus",
)
