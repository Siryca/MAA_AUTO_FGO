"""内部开发用 CLI 别名（致敬紫苑 / Sion）。

与 ``run.py`` 完全等价，仅作为内部命令名：

    python sion.py
    python sion.py --headless --selftest

正式发布程序仍为 ``Trismegistus.exe``，本文件不参与 PyInstaller 打包。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())