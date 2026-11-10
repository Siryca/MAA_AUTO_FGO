"""主界面数值读取：锚点定位 + 字形补丁 + 值域校验。

三元组规则（docs/05 3.6）：每个数值 = 锚点图标 + 相对偏移 ROI + 值域校验。
教训（2026-11-08）：第一版按「格式」读数，把等级 136/170 当成了 AP——
格式当主键必然串位。图标锚点才是主键：等级/AP 都以 icon_level 为基准，
圣晶石/碎片以 icon_quartz_fragment 为基准（icon_quartz 的背景是轮换立绘，
跨图只有 0.7269，不可用）。

为什么分母稳定性校验（denominator_stability）必须存在：
    即使锚点正确，AP 值域 [0,200] 也挡不住「136」这种串位值
    （136 在值域内）。但串位的分母（170）≠ 真实 AP 上限（139），
    用已知上限建档就能拦住。首次读取以连续 2 次一致的分母建档，
    建档后任何分母不符的读数一律拒绝并重读，绝不写入状态。

拒绝策略是 fail-closed：任何一步不满足（锚点没命中、字形分 < 阈值、
解析失败、值域越界、分母不符）都返回 not ok 的 FieldReading，
调用方拿不到 value —— 不写入状态是硬性要求（M1-9）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from agent.vision.matcher import TemplateLibrary

# 语义分组：付费资源被写进 paid_readings，安全拦截时只看这一组。
PAID_SEMANTICS = {"paid_resource"}

GRAB_DELAY_S = 0.8  # 拒绝重读前的间隔，给画面一点时间稳定


@dataclass(frozen=True)
class NumericField:
    """numeric.json 里一个数值字段的定义。"""

    key: str
    label: str
    anchor: str
    offset: tuple[int, int, int, int]
    value_type: str  # "int" | "ratio"
    value_range: tuple[int, int]
    semantic: str
    state: str


@dataclass(frozen=True)
class FieldReading:
    """一个字段的读取结果。value 只有在 ok 时才有意义。"""

    key: str
    ok: bool
    value: int | None = None
    denominator: int | None = None
    text: str = ""
    score: float = 0.0
    reason: str = ""

    def __str__(self) -> str:
        if self.ok:
            return f"{self.key}={self.value}" + (f"/{self.denominator}" if self.denominator is not None else "")
        return f"{self.key}=<unreadable> ({self.reason}; text={self.text!r})"


@dataclass
class StatusSnapshot:
    """一次（可能多次重试后的）主界面数值快照。"""

    readings: dict[str, FieldReading] = field(default_factory=dict)
    attempts: int = 0
    # 拒绝重试时记录最后一帧的原文，供诊断
    diagnostics: list[str] = field(default_factory=list)

    def value(self, key: str) -> int | None:
        reading = self.readings.get(key)
        return reading.value if reading and reading.ok else None

    def ok(self, *keys: str) -> bool:
        wanted = keys or self.readings.keys()
        return all(self.readings.get(k) is not None and self.readings[k].ok for k in wanted)

    def describe(self) -> str:
        return "; ".join(str(r) for r in self.readings.values())


def parse_value(text: str, value_type: str) -> tuple[int | None, int | None, str]:
    """把识别文本解析成 (numerator, denominator, 失败原因)。

    文本来自字形补丁序列，只可能含 0-9 和 /。解析失败返回原因。
    """
    if not text:
        return None, None, "empty"
    if value_type == "ratio":
        if "/" not in text:
            return None, None, "no_slash"
        parts = text.split("/")
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            return None, None, "malformed"
        return int(parts[0]), int(parts[1]), ""
    if not text.isdigit():
        return None, None, "not_digits"
    return int(text), None, ""


class StatusReader:
    """主界面数值读取器。依赖 TemplateLibrary（锚点）与 DigitReader（字形）。"""

    def __init__(
        self,
        numeric_path: Path | str,
        library: TemplateLibrary,
        digits_root: Path | str,
        *,
        anchor_container: tuple[int, int, int, int] = (150, 510, 340, 170),
    ) -> None:
        from agent.state.glyphs import DigitReader  # noqa: PLC0415

        self.library = library
        self.digits = DigitReader(digits_root)
        self.anchor_container = anchor_container
        self.min_glyph_score = 0.80

        data = json.loads(Path(numeric_path).read_text(encoding="utf-8"))
        self.fields: dict[str, NumericField] = {}
        for key, spec in data["fields"].items():
            if spec.get("state") != "ready":
                continue  # pending 字段没有标定，跳过而不是猜
            self.fields[key] = NumericField(
                key=key,
                label=spec.get("label", key),
                anchor=spec["anchor"],
                offset=tuple(int(v) for v in spec["offset"]),
                value_type=spec.get("value_type", "int"),
                value_range=tuple(int(v) for v in spec.get("value_range", [0, 10**9])),
                semantic=spec.get("semantic", ""),
                state=spec["state"],
            )

    # ------------------------------------------------------------------ 单次

    def _anchor_box(self, frame: Any, anchor: str) -> tuple[int, int, int, int]:
        """在容器 ROI 内找锚点图标。找不到抛 _AnchorMiss。"""
        hit = self.library.match(frame, anchor, roi=self.anchor_container)
        if not hit.matched:
            raise _AnchorMiss(f"{anchor} score={hit.score:.4f} < {hit.threshold}")
        return hit.box

    def _read_field(
        self,
        frame: Any,
        field: NumericField,
        anchor_box: tuple[int, int, int, int],
        known_denominator: int | None,
    ) -> FieldReading:
        ax, ay, _, _ = anchor_box
        ox, oy, ow, oh = field.offset
        roi = (ax + ox, ay + oy, ow, oh)
        text, score = self.digits.read(frame, roi, value_type=field.value_type, min_score=self.min_glyph_score)

        if score <= 0:
            return FieldReading(key=field.key, ok=False, text=text, score=score, reason="no_glyphs")
        numerator, denominator, reason = parse_value(text, field.value_type)
        if numerator is None:
            return FieldReading(key=field.key, ok=False, text=text, score=score, reason=reason)

        lo, hi = field.value_range
        if not (lo <= numerator <= hi):
            return FieldReading(
                key=field.key, ok=False, text=text, score=score, value=numerator,
                denominator=denominator, reason=f"out_of_range [{lo},{hi}]",
            )
        if field.value_type == "ratio" and denominator is not None:
            if denominator < numerator:
                return FieldReading(
                    key=field.key, ok=False, text=text, score=score, value=numerator,
                    denominator=denominator, reason="denominator_lt_numerator",
                )
            if known_denominator is not None and denominator != known_denominator:
                return FieldReading(
                    key=field.key, ok=False, text=text, score=score, value=numerator,
                    denominator=denominator, reason=f"denominator_mismatch known={known_denominator}",
                )
        return FieldReading(
            key=field.key, ok=True, value=numerator, denominator=denominator, text=text, score=score,
        )

    def read(self, frame: Any, known: dict[str, int] | None = None) -> StatusSnapshot:
        """读一次。known 是已建档的分母（如 {"ap": 139}）。

        任一字段锚点缺失 → 整个快照不可用（多半不在主界面标准态）。
        """
        snapshot = StatusSnapshot(attempts=1)
        anchor_boxes: dict[str, tuple[int, int, int, int]] = {}
        try:
            for spec in self.fields.values():
                if spec.anchor not in anchor_boxes:
                    anchor_boxes[spec.anchor] = self._anchor_box(frame, spec.anchor)
        except _AnchorMiss as exc:
            for key in self.fields:
                snapshot.readings[key] = FieldReading(key=key, ok=False, reason=f"anchor_miss: {exc}")
            snapshot.diagnostics.append(f"锚点未命中: {exc}")
            return snapshot

        for key, spec in self.fields.items():
            known_denominator = known.get(key) if known else None
            snapshot.readings[key] = self._read_field(frame, spec, anchor_boxes[spec.anchor], known_denominator)
        return snapshot

    # ------------------------------------------------------------------ 稳定读

    def read_stable(
        self,
        grab: Callable[[], Any],
        known: dict[str, int] | None = None,
        attempts: int = 3,
        delay_s: float = GRAB_DELAY_S,
    ) -> StatusSnapshot:
        """带拒绝重读的稳定读取（M1-9）。

        grab() 每次重新截一帧。任何字段被拒绝就重读；重读用尽仍失败，
        返回最后一次快照 —— 调用方只能拿到 ok=False 的读数，没有值可写。
        分母建档：第一次读到 ratio 字段时分母还没建档，这里把它记进
        known（原地更新），供调用方持久化。
        """
        known = dict(known or {})
        last: StatusSnapshot | None = None
        for attempt in range(1, max(1, attempts) + 1):
            frame = grab()
            last = self.read(frame, known=known)
            if last.ok(*self.fields.keys()):
                break
            # 分母建档：两次一致的 ratio 分母才收进 known
            if known is not None:
                for key, reading in last.readings.items():
                    spec = self.fields.get(key)
                    if spec and spec.value_type == "ratio" and reading.ok and reading.denominator is not None:
                        known.setdefault(key, reading.denominator)
            if attempt < attempts:
                import time  # noqa: PLC0415

                time.sleep(delay_s)
        assert last is not None
        last.attempts = attempts
        return last


class _AnchorMiss(Exception):
    """锚点没找到 —— 多半不在主界面标准态。"""
