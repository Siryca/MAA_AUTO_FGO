"""日志。只用标准库，避免为了写日志引入依赖。

两个去向：
- 控制台（人类可读）
- 文件（userdata/logs/app-YYYY-MM-DD.log，按天切分）

任务日志另见 run log（每个节点一行，由 Tasker 回调写入）。
"""

from __future__ import annotations

import logging
import sys
from datetime import date
from pathlib import Path

_CONFIGURED = False
_FORMAT = "%(asctime)s %(levelname)-5s [%(name)s] %(message)s"
_DATEFMT = "%H:%M:%S"


def setup(log_dir: Path | None = None, level: int = logging.INFO) -> None:
    """初始化根 logger。重复调用无副作用。"""
    global _CONFIGURED
    if _CONFIGURED:
        return

    root = logging.getLogger("maafgo")
    root.setLevel(level)
    root.propagate = False

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(logging.Formatter(_FORMAT, _DATEFMT))
    root.addHandler(console)

    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(
                log_dir / f"app-{date.today():%Y-%m-%d}.log", encoding="utf-8"
            )
            file_handler.setFormatter(logging.Formatter(_FORMAT, _DATEFMT))
            root.addHandler(file_handler)
        except OSError:
            # 日志目录不可写不应阻断启动，控制台照常输出
            root.warning("日志目录不可写，仅输出到控制台: %s", log_dir)

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"maafgo.{name}")
