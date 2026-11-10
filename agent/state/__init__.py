"""状态层：从画面读取游戏数值（只读，不决策）。"""

from agent.state.status import (
    FieldReading,
    NumericField,
    StatusReader,
    StatusSnapshot,
    parse_value,
)

__all__ = [
    "FieldReading",
    "NumericField",
    "StatusReader",
    "StatusSnapshot",
    "parse_value",
]
