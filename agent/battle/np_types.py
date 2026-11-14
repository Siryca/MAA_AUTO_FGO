"""从者宝具范围表（aoe / single / assist）。

**数据来源**：`assets/resource/base/np_types.json`，由 `tools/build_np_types.py`
从 chaldea 的 `baseTds.json` 生成。核心是 `effectFlags`，**不是「种类」字段**：

| 从者 | 宝具 | type（种类） | effectFlags |
| --- | --- | --- | --- |
| 狂阶武藏 703600 | 魔剣破り、承る！ | 対人宝具 | **attackEnemyAll**（全体） |
| 剑阶武藏 101700 | 六道五輪・倶利伽羅天象 | 対人宝具 | attackEnemyOne（单体） |

用户 2026-11-14 指出「狂阶武藏是群体宝具」——两个都写着「対人宝具」，
靠种类判断必然判错。所以本模块只认 `effectFlags`。

**用途**：3T 速刷要求三名从者都是全体伤害宝具；决策层还要避免
把辅助宝具当伤害宝具单独放（梅林那类）。

表是**可选增强**：没有这张表时所有从者按 `unknown` 处理，
决策退回「按伤害宝具对待」——宁可多放一次，也不要让该放的宝具一直不放。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

#: 宝具范围
NP_AOE = "aoe"        # 敌方全体伤害
NP_SINGLE = "single"  # 敌方单体伤害
NP_ASSIST = "assist"  # 辅助，没有伤害
NP_UNKNOWN = "unknown"

#: 旧配置里用过的 `attack`（含义模糊），统一归到 unknown
_LEGACY_ALIASES = {"attack": NP_UNKNOWN, "": NP_UNKNOWN, "none": NP_UNKNOWN}

_table: "NpTypeTable | None" = None


def _default_path() -> Path:
    from agent.infra.paths import paths  # noqa: PLC0415

    return paths().resource / "base" / "np_types.json"


class NpTypeTable:
    """从者 ID → 宝具范围的只读查询表。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or _default_path()
        self._servants: dict[str, str] = {}
        self._names: dict[str, str] = {}
        self.load()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> None:
        if not self._path.is_file():
            # 表是可选的：缺了不影响运行，只是所有从者都变 unknown
            self._servants, self._names = {}, {}
            return
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        self._servants = {
            str(sid): str(spec.get("np") or NP_UNKNOWN)
            for sid, spec in (raw.get("servants") or {}).items()
        }
        self._names = {
            str(sid): str(spec.get("name") or "")
            for sid, spec in (raw.get("servants") or {}).items()
        }

    def np_type(self, servant_id: str | int) -> str:
        """该从者的宝具范围；查不到返回 `unknown`。"""
        kind = self._servants.get(str(servant_id), NP_UNKNOWN)
        return _LEGACY_ALIASES.get(kind, kind)

    def np_name(self, servant_id: str | int) -> str:
        """宝具名（排查用）。"""
        return self._names.get(str(servant_id), "")

    def is_aoe(self, servant_id: str | int) -> bool:
        return self.np_type(servant_id) == NP_AOE

    def is_assist(self, servant_id: str | int) -> bool:
        return self.np_type(servant_id) == NP_ASSIST

    def __len__(self) -> int:
        return len(self._servants)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for kind in self._servants.values():
            out[kind] = out.get(kind, 0) + 1
        return out


def get_np_type_table() -> NpTypeTable:
    """进程级单例（表约 55KB，加载一次即可）。"""
    global _table
    if _table is None:
        _table = NpTypeTable()
    return _table


def reset_np_type_table() -> None:
    """测试用：清掉单例。"""
    global _table
    _table = None


#: 类型的中文说明，直接用在提示里
_TYPE_LABEL = {
    NP_AOE: "全体伤害",
    NP_SINGLE: "单体伤害",
    NP_ASSIST: "辅助（无伤害）",
    NP_UNKNOWN: "未知",
}


def check_3t_team(
    servant_ids: Sequence[str | int], table: "NpTypeTable | None" = None
) -> tuple[bool, list[str]]:
    """检查这队能不能打 3T。

    用户 2026-11-14 明确过：**3T 速刷要求三名从者都是群体（全体）伤害宝具**。
    只要有一个是辅助或单体，就会在某一波清不掉、T 数上去。

    返回 `(ok, problems)`；`problems` 是给用户看的说明，ok 时为空。

    `unknown` 不算问题：表里查不到就不知道，不能凭「查不到」否定一个编队
    （否则新从者/联动角色会被一律拦下）。只对**确定**是辅助/单体的告警。
    """
    tbl = table or get_np_type_table()
    problems: list[str] = []
    if len(servant_ids) != 3:
        problems.append(f"3T 需要 3 名在场从者，实际 {len(servant_ids)} 名")

    for slot, sid in enumerate(servant_ids, start=1):
        kind = tbl.np_type(sid)
        if kind == NP_AOE:
            continue
        if kind == NP_UNKNOWN:
            continue
        name = tbl.np_name(sid)
        label = _TYPE_LABEL.get(kind, kind)
        suffix = f"（{name}）" if name else ""
        if kind == NP_ASSIST:
            problems.append(f"第 {slot} 位 {sid} 是辅助宝具{suffix}，清不掉一波")
        else:
            problems.append(f"第 {slot} 位 {sid} 是单体宝具{suffix}，清不掉一波")
    return (not problems), problems


__all__ = [
    "NP_AOE",
    "NP_ASSIST",
    "NP_SINGLE",
    "NP_UNKNOWN",
    "NpTypeTable",
    "check_3t_team",
    "get_np_type_table",
    "reset_np_type_table",
]
