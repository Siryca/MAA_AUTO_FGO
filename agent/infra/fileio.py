"""文件写入工具：原子写 JSON。

**为什么需要**
``Path.write_text`` 是「先截断、再写」：如果写一半时进程被杀 / 断电 / 磁盘满，
磁盘上只会留下一个半截的 JSON。索引、热更状态、运行期设置（``runtime.json``）
这些文件读坏后虽然都有兜底，但「热更已安装状态」读坏会导致已安装的版本被当成
没装过、再次下载覆盖运行中的文件。

**怎么保证原子**
同目录建临时文件（同分区才能 ``os.replace``）→ 写完全部内容 → ``flush`` +
``fsync`` 落盘 → ``os.replace`` 一次性替换目标文件。任何一步抛异常都会删掉
临时文件再把异常抛回去，目标文件保持原样（旧版本或不存在）。
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def atomic_write_json(path: Path | str, data: Any) -> None:
    """把 ``data`` 以 UTF-8 JSON（indent=2、中文不转义、结尾换行）原子写入 ``path``。

    - 父目录不存在会自动创建；
    - 临时文件带目标文件名前缀（``.<name>.*.tmp``），异常时清理，不留在目录里；
    - Windows 上 ``os.replace`` 在目标已存在时也能原子替换（同卷）。
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


__all__ = ["atomic_write_json"]