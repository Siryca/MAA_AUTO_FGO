"""§3.2 战斗过程判据：从 run log 自动统计并判定。

docs/qa/acceptance-criteria.md §3.2 的 7 项指标：
    阶段误判 0 / 重试耗尽 0 / 单场回合 ≤ max_turns / 结束态不落 unknown /
    非法动作 0 / 单帧感知 P95 ≤ budget_ms / 单场 3T 总时长 55-80s

日志格式：JSONL，每行一个事件 {"type": ..., "value": ..., "turn": ...}。
事件由 BattleRuntime 的可选 event_sink 产生（不影响原有行为），也可以由
回放/fake 合成，便于单测。本模块只做统计与判定，不碰设备。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# 事件类型
EVT_PHASE = "phase"                      # value: (expected, perceived)
EVT_RETRY_EXHAUSTED = "retry_exhausted"  # value: 次数
EVT_TURN = "turn"                        # value: 回合号
EVT_END = "end"                          # value: win/lose/timeout/aborted/unknown
EVT_ILLEGAL_ACTION = "illegal_action"    # value: 动作描述
EVT_PERCEPTION_MS = "perception_ms"      # value: 单帧耗时
EVT_BATTLE_DURATION = "battle_duration"  # value: 秒

VALID_END_STATES = ("win", "lose", "timeout", "aborted")
DURATION_MIN_S = 55.0
DURATION_MAX_S = 80.0


@dataclass(frozen=True)
class BattleEvent:
    type: str
    value: Any = None
    turn: int = 0


@dataclass(frozen=True)
class MetricVerdict:
    name: str
    actual: Any
    threshold: str
    passed: bool


@dataclass
class MetricsReport:
    verdicts: list[MetricVerdict] = field(default_factory=list)
    event_count: int = 0
    parse_errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.parse_errors and all(v.passed for v in self.verdicts)

    @property
    def failures(self) -> list[MetricVerdict]:
        return [v for v in self.verdicts if not v.passed]

    def describe(self) -> str:
        return f"§3.2 过程判据 {len(self.verdicts) - len(self.failures)}/{len(self.verdicts)} → {'PASS' if self.ok else 'FAIL'}"


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = max(0, int(len(s) * 0.95) - 1)
    return s[min(idx, len(s) - 1)]


def evaluate(events: list[BattleEvent], *, max_turns: int, budget_ms: float) -> MetricsReport:
    """统计一批事件，返回逐项判定。缺数据的指标按「不达标」处理（防漏报）。"""
    report = MetricsReport(event_count=len(events))
    by_type: dict[str, list[Any]] = {}
    for e in events:
        by_type.setdefault(e.type, []).append(e.value)

    # 1. 阶段误判次数
    mismatches = 0
    for v in by_type.get(EVT_PHASE, []):
        if isinstance(v, (list, tuple)) and len(v) == 2 and v[0] and v[0] != v[1]:
            mismatches += 1
    report.verdicts.append(MetricVerdict("阶段误判次数", mismatches, "= 0", mismatches == 0))

    # 2. 重试耗尽次数
    retries = sum(int(v) for v in by_type.get(EVT_RETRY_EXHAUSTED, []) if isinstance(v, (int, float)))
    report.verdicts.append(MetricVerdict("重试耗尽次数", retries, "= 0", retries == 0))

    # 3. 单场回合数
    turns = [int(v) for v in by_type.get(EVT_TURN, []) if isinstance(v, (int, float))]
    max_turn = max(turns) if turns else 0
    report.verdicts.append(
        MetricVerdict("单场回合数", max_turn, f"≤ {max_turns} 且 > 0", 0 < max_turn <= max_turns)
    )

    # 4. 结束态识别
    ends = by_type.get(EVT_END, [])
    end_state = ends[-1] if ends else "unknown"
    report.verdicts.append(
        MetricVerdict("结束态识别", end_state, "win/lose/timeout/aborted 之一", end_state in VALID_END_STATES)
    )

    # 5. 非法动作
    illegal = len(by_type.get(EVT_ILLEGAL_ACTION, []))
    report.verdicts.append(MetricVerdict("非法动作", illegal, "= 0", illegal == 0))

    # 6. 单帧感知耗时 P95
    percs = [float(v) for v in by_type.get(EVT_PERCEPTION_MS, []) if isinstance(v, (int, float))]
    p95 = _p95(percs)
    report.verdicts.append(
        MetricVerdict("单帧感知 P95(ms)", round(p95, 1), f"≤ {budget_ms} 且有采样", bool(percs) and p95 <= budget_ms)
    )

    # 7. 单场 3T 总时长
    durs = [float(v) for v in by_type.get(EVT_BATTLE_DURATION, []) if isinstance(v, (int, float))]
    duration = durs[-1] if durs else 0.0
    report.verdicts.append(
        MetricVerdict("3T 单场时长(s)", round(duration, 1), "55–80", DURATION_MIN_S <= duration <= DURATION_MAX_S)
    )
    return report


def load_events(path: Any) -> tuple[list[BattleEvent], list[str]]:
    """从 JSONL 文件读事件。坏行记入 errors 但不中断。"""
    events: list[BattleEvent] = []
    errors: list[str] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
            events.append(BattleEvent(type=str(d["type"]), value=d.get("value"), turn=int(d.get("turn", 0))))
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            errors.append(f"第 {lineno} 行: {exc}")
    return events, errors
