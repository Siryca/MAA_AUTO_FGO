"""Custom Action 参数的统一解析。

**为什么要单独一个模块**（2026-11-10 实机踩到）

MaaFW 的 `custom_action_param` 在 pipeline JSON 里**必须是 JSON 对象**：

```json
"param": {
  "custom_action": "auto_battle",
  "custom_action_param": { "max_turns": 40 }      ← 对象
}
```

如果写成 JSON **字符串**（`"{\"max_turns\": 40}"`），框架会把这个字符串再编码一次，
Python 侧 `json.loads` 拿到的是**字符串**而不是字典：

```
AttributeError: 'str' object has no attribute 'get'
```

后果很隐蔽——`select_support` 只是「读不到候选，退回任意一条」，
`auto_battle` 直接抛异常整条任务失败，`identify_formation` 悄悄退回默认 3 格。
三种表现，同一个根因。

所以这里做两层：

1. pipeline 里一律写**对象**（见各 action 的 docstring 示例）；
2. 解析时**两种都容忍**——万一换了 MaaFW 版本、或者别人写成了字符串，也不会崩。
"""

from __future__ import annotations

import json
from typing import Any

__all__ = ["parse_param"]


def parse_param(raw: Any) -> dict[str, Any]:
    """把 `custom_action_param` 归一成 dict。

    容忍：None / 空串 / 已是 dict / JSON 字符串（含被双重编码的）。
    解析不出来一律返回空 dict —— 调用方按「没传参数」处理，不抛异常。
    """
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return {}
    text = raw.strip()
    if not text:
        return {}
    for _ in range(2):  # 最多剥两层引号：框架可能把字符串再编码一次
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, TypeError, ValueError):
            return {}
        if isinstance(data, dict):
            return data
        if isinstance(data, str):
            text = data
            continue
        return {}
    return {}
