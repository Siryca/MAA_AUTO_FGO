"""每日任务列表：选一个**当前可打**的难度，而不是固定点「中级」。

**为什么改**

2026-12-12 实机：`日常-选中级关卡-点中级` 连续 20s 识别失败。抓帧后看到
每日任务列表里「中级」「上级」都已经打完，行尾挂着「-完成-」丝带；
只有「初级」是可打的。旧节点固定匹配 `difficulty_mid_zh.png`，在灰显的
完成行上匹配不到，于是整条每日任务链路卡死。

固定点某一档还有一个结构性问题：每日任务的完成状态每天都会变，
活动期列表顶部还可能插入活动入口/「上次执行」横幅，把四档的 y 整体推走。
所以这里不再假设「中级一定在第 2 行」，而是：

1. 用 OCR 读右侧列表，拿到每一档难度标题的**真实 y**；
2. 在该行下方用 `daily_completed_zh.png` 判断有没有「-完成-」丝带；
3. 按偏好顺序（默认 中级 → 初级 → 上级 → 超级）点第一个未完成的。

**fail-closed**

- OCR 一档都没读出来 → 不点，直接失败（不在列表上乱点）；
- 四档都带完成丝带 → 不点，报「今日已全部完成」；
- 丝带模板缺失 → 不点，报配置错误。

pipeline 用法：
    "action": {
      "type": "Custom",
      "param": {"custom_action": "select_daily_quest"}
    }

可选参数（`custom_action_param`，JSON 对象）：
    {"preference": ["中级", "初级", "上级", "超级"]}
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, Sequence

from agent.vision.matcher import TemplateLibrary

#: 完成丝带模板（浅蓝白底 + 蓝字「-完成-」，每日任务行左下角）
TPL_COMPLETED = "chaldea_gate/daily_completed_zh.png"

#: OCR 区域：右侧整列（x=640 起，避开左侧立绘；y=100~700 覆盖四档）
ROI_DAILY_LIST = (640, 100, 640, 600)

#: 难度词。顺序只用于从 OCR 文本里提取，不代表优先级。
DIFFICULTIES = ("初级", "中级", "上级", "超级")

#: 默认偏好：先打中级（火种收益高）；中级已完成就退而求其次打初级（AP 最低），
#: 再不行才上级、超级。
DEFAULT_PREFERENCE = ("中级", "初级", "上级", "超级")

#: 行标题关键字：用来把「难度行」和顶部活动横幅里的同名文字区分开。
_TITLE_HINTS = ("每日替换", "搜集种火", "Daily Quest", "D a i l y")

#: 点行标题中心后往下多少像素仍在同一行（实测行高约 165）
_CLICK_Y_OFFSET = 25

#: 完成丝带的搜索带：相对点击点的下方偏移与高度（实测丝带在行底 +50~+110）
_RIBBON_DY = 50
_RIBBON_H = 80
_RIBBON_X = 635
_RIBBON_W = 245


class Screencap(Protocol):
    def __call__(self) -> Any | None: ...


class Click(Protocol):
    def __call__(self, x: int, y: int) -> bool: ...


class Ocr(Protocol):
    """读一个 ROI，返回 [(text, (x, y, w, h)), ...]，box 是整帧坐标。"""

    def __call__(
        self, frame: Any, roi: tuple[int, int, int, int]
    ) -> list[tuple[str, tuple[int, int, int, int]]]: ...


@dataclass(frozen=True)
class DailyRow:
    difficulty: str
    box: tuple[int, int, int, int]
    completed: bool = False

    @property
    def click_point(self) -> tuple[int, int]:
        x, y, w, h = self.box
        # 点标题中心偏下一点：避开行尾的「-完成-」/信息按钮，仍落在整行可点区
        return (min(max(x + w // 2, 700), 1000), y + h + _CLICK_Y_OFFSET)


@dataclass
class SelectDailyResult:
    ok: bool
    difficulty: str = ""
    point: tuple[int, int] | None = None
    reason: str = ""
    rows: list[DailyRow] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)


def _pick_difficulty(text: str) -> str | None:
    """从一段 OCR 文本里取难度词。多个同时出现时取最长的（避免「超级」被「级」误伤）。"""
    hits = [d for d in DIFFICULTIES if d in text]
    if not hits:
        return None
    return max(hits, key=len)


def _has_title_hint(text: str) -> bool:
    compact = text.replace(" ", "")
    return any(h.replace(" ", "") in compact for h in _TITLE_HINTS)


def parse_rows(
    items: Sequence[tuple[str, tuple[int, int, int, int]]],
) -> list[DailyRow]:
    """把 OCR 结果收敛成难度行。

    OCR 可能把整行读成一段（「每日替换 搜集种火<剑·骑篇>中级」），也可能只读到
    行尾的「中级」。两种都接受，但**优先带标题关键字的整行**：活动横幅里也可能
    出现「初级」二字，只靠两个字定位会点错。
    """
    titled: dict[str, DailyRow] = {}
    bare: dict[str, DailyRow] = {}
    for text, box in items:
        difficulty = _pick_difficulty(text)
        if difficulty is None:
            continue
        row = DailyRow(difficulty, box)
        if _has_title_hint(text):
            # 同一档出现多次时保留最靠上的那行（列表从上往下是 初级→超级）
            old = titled.get(difficulty)
            if old is None or box[1] < old.box[1]:
                titled[difficulty] = row
        else:
            old = bare.get(difficulty)
            if old is None or box[1] < old.box[1]:
                bare[difficulty] = row

    merged = dict(bare)
    merged.update(titled)
    return sorted(merged.values(), key=lambda r: r.box[1])


class SelectDailyQuest:
    """在每日任务列表里选一个未完成的难度并点击。"""

    def __init__(
        self,
        screencap: Screencap,
        click: Click,
        library: TemplateLibrary,
        ocr: Ocr,
        preference: Sequence[str] = DEFAULT_PREFERENCE,
        ribbon_template: str = TPL_COMPLETED,
        ocr_roi: tuple[int, int, int, int] = ROI_DAILY_LIST,
    ) -> None:
        self._screencap = screencap
        self._click = click
        self._library = library
        self._ocr = ocr
        self._preference = tuple(preference)
        self._ribbon_template = ribbon_template
        self._ocr_roi = ocr_roi

    def _ribbon_roi(
        self, row: DailyRow, frame: Any
    ) -> tuple[int, int, int, int] | None:
        _, y, _, h = row.box
        top = y + h + _CLICK_Y_OFFSET + _RIBBON_DY
        # 最后一行（超级）的丝带可能在屏幕外。ROI 越界时 opencv 会抛
        # 「image smaller than template」；返回 None 表示**无法判断**，
        # 按未完成处理，由调用方点它——若其实完成了，游戏会弹「已完成」，
        # 不会消耗 AP。
        if top + _RIBBON_H > frame.shape[0]:
            return None
        return (_RIBBON_X, top, _RIBBON_W, _RIBBON_H)

    def _mark_completed(self, frame: Any, rows: list[DailyRow]) -> list[DailyRow]:
        if self._ribbon_template not in self._library:
            raise RuntimeError(
                f"完成丝带模板 {self._ribbon_template!r} 未在 templates.json 注册"
            )
        out: list[DailyRow] = []
        for row in rows:
            roi = self._ribbon_roi(row, frame)
            if roi is None:
                out.append(DailyRow(row.difficulty, row.box, completed=False))
                continue
            hit = self._library.match(frame, self._ribbon_template, roi=roi)
            out.append(DailyRow(row.difficulty, row.box, completed=hit.matched))
        return out

    def run(self) -> SelectDailyResult:
        frame = self._screencap()
        if frame is None:
            return SelectDailyResult(False, reason="截图失败（设备可能断开）")

        try:
            items = self._ocr(frame, self._ocr_roi)
        except Exception as exc:  # noqa: BLE001
            return SelectDailyResult(False, reason=f"OCR 失败：{exc}")

        rows = parse_rows(items)
        if not rows:
            return SelectDailyResult(False, reason="未读到任何难度行（OCR 为空）")

        rows = self._mark_completed(frame, rows)
        trace = [
            f"{r.difficulty} y={r.box[1]} {'已完成' if r.completed else '可打'}"
            for r in rows
        ]

        by_name = {r.difficulty: r for r in rows}
        for difficulty in self._preference:
            row = by_name.get(difficulty)
            if row is None or row.completed:
                continue
            point = row.click_point
            if not self._click(*point):
                return SelectDailyResult(
                    False,
                    difficulty=difficulty,
                    point=point,
                    reason=f"点击 {difficulty} 失败",
                    rows=rows,
                    trace=trace,
                )
            return SelectDailyResult(
                True,
                difficulty=difficulty,
                point=point,
                reason=f"已选 {difficulty}",
                rows=rows,
                trace=trace,
            )

        done = "/".join(r.difficulty for r in rows if r.completed)
        return SelectDailyResult(
            False,
            reason=f"没有可打难度（已完成：{done or '无'}）",
            rows=rows,
            trace=trace,
        )


def build_select_daily(
    screencap: Screencap,
    click: Click,
    library: TemplateLibrary,
    ocr: Ocr,
    preference: Sequence[str] = DEFAULT_PREFERENCE,
) -> SelectDailyQuest:
    return SelectDailyQuest(screencap, click, library, ocr, preference=preference)


__all__ = [
    "DEFAULT_PREFERENCE",
    "DIFFICULTIES",
    "DailyRow",
    "ROI_DAILY_LIST",
    "SelectDailyQuest",
    "SelectDailyResult",
    "TPL_COMPLETED",
    "build_select_daily",
    "parse_rows",
]
