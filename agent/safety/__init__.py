"""运行时点击拦截器：危险模板 / 危险动作的硬否决。

M0 交付清单第 4 项要求「ClickInterceptor 注入点（危险模板否决在拦截器**之前**，
测试也无法绕过）」：

    assert_safe(template)  ← 独立的纯函数，先做否决
            ↓ 被调用
    ClickInterceptor.click  ← 只负责包装执行，不含判断逻辑

这样单测可以直接测 assert_safe，不必也不能「绕过拦截器点一下」。
真源是 assets/safety/forbidden.json，与 validate_pipeline.py 共用一份，
禁止各写一份清单。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from agent.infra.errors import SafetyStop
from agent.infra.paths import paths as _get_paths

Click = Callable[[int, int], bool]


def _forbidden_path() -> Path:
    return _get_paths().assets / "safety" / "forbidden.json"


def load_forbidden(path: Any | None = None) -> dict[str, Any]:
    data = json.loads(Path(path or _forbidden_path()).read_text(encoding="utf-8"))
    if data.get("schema_version") != 2:
        raise ValueError("forbidden.json schema_version 应为 2")
    return data


def forbidden_templates(path: Any | None = None) -> frozenset[str]:
    """所有危险模板路径（含 status=pending，pending 也要拦）。"""
    data = load_forbidden(path)
    return frozenset(str(t["path"]) for t in data.get("templates", []))


def blocked_actions(path: Any | None = None) -> frozenset[str]:
    """action_policy 中值为 forbidden 的动作名。"""
    data = load_forbidden(path)
    policy = data.get("action_policy", {})
    return frozenset(k for k, v in policy.items() if v == "forbidden")


def assert_safe(*, template: str | None = None, action: str | None = None, path: Any | None = None) -> None:
    """纯函数否决：命中危险模板或 forbidden 动作即抛 SafetyStop。

    这是「拦截器之前」的那道门。不依赖任何对象状态，无法被绕过。
    """
    if template and template in forbidden_templates(path):
        raise SafetyStop("命中危险模板，禁止点击", template=template)
    if action and action in blocked_actions(path):
        raise SafetyStop(f"动作 {action} 属于 forbidden，禁止执行", template=action)


class ClickInterceptor:
    """包装 click：每次点击前先过 assert_safe，再执行真实点击。

    识别结果由调用方在点击前用 note() 登记；没有登记时仍然会检查动作黑名单。
    """

    def __init__(self, click: Click, *, path: Any | None = None) -> None:
        self._click = click
        self._path = path
        self._last_template: str | None = None
        self._last_action: str | None = None
        self.blocked_count = 0

    def note(self, *, template: str | None = None, action: str | None = None) -> None:
        self._last_template = template
        self._last_action = action

    def click(self, x: int, y: int) -> bool:
        try:
            assert_safe(template=self._last_template, action=self._last_action, path=self._path)
        except SafetyStop:
            self.blocked_count += 1
            raise
        return self._click(int(x), int(y))
