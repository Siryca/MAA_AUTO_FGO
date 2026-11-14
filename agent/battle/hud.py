"""战斗 HUD 读取：**战斗场次 / 剩余敌人 / 回合数**。

**位置是右上角，不是左上角**（用户 2026-11-14 口述为左上角，实机核实为右上角）：

```
                                    战斗场次   2/3
                                    敌方单位   还剩3名
                                    回合数     2回合
```

三行都在 x≈768~975、y≈4~112 这一块，左边是标签、右边是数值。
（左上角是敌方单位的血条，别去那里找。）

**为什么需要它**

3T 速刷的 `waves` 编排（`plan.py`）要靠「当前第几波」决定这一步该放哪张宝具。
这个能力一直缺，`runtime.BattleTracker` 只能恒为 1（fail-closed），
所以 3T 速刷实际上跑不起来。

**实测判别力（PP-OCR，5 张真实战斗帧）**

| 字段 | OCR 结果 | 结论 |
| --- | --- | --- |
| 敌方单位行 | `敌方单位还剩3名` / `敌方单位还剩2名` / `敌方单位还剩1名` | **5/5 全对** |
| 战斗场次行 | `战斗场次213` / `战斗场次3/3` / `二战斗场次3/3` / `战斗场次1/3` | 数字对，**斜杠常被读成 1** |
| 回合数行 | `回合数2回合` / `回合数7回合` / `回合数3回合` | 基本可读 |

所以：

- **主判据用「还剩 N 名」**——它最稳，且天然对应「这一波还剩几个」；
- **「战斗场次」用来交叉验证**——分母固定 3，从文本里逐字符取第一个数字即可
  （`213` → 2、`313` → 3、`1/3` → 1），不需要正确识别斜杠。

**两路互补，不能只用一路**

- 只用「战斗场次」：斜杠被读错时要靠分母固定 3 来猜，读不出来就瞎；
- 只用「剩余敌人数」：一波被 AOE 一次清空、下一波立刻刷新时，
  N 可能从 3 直接回到 3（**没变大**），会漏判换波。

`WaveTracker` 的规则：**HUD 明确给出了更大波次就以它为准；HUD 缺失时才用「N 变大」兜底**。
两路同帧只取一次推进，避免 +2。

**fail-closed**

读不出来就返回 None，不猜。波次停在当前值（不倒退）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

# ---------------------------------------------------------------- ROI（实测）

#: 三行的精确 ROI（x, y, w, h）。整块 220×116 一次读也行，但**按行读准得多**
#: （整块读出来是 `故斗 还第3名`，按行读是 `敌方单位还剩3名`）。
ROI_WAVE = (768, 4, 205, 32)
ROI_ENEMY = (768, 42, 205, 30)
ROI_TURN = (768, 80, 205, 32)

#: FGO 常规副本都是 3 波；HUD 里「战斗场次 X/3」的分母也印证这一点。
DEFAULT_WAVE_TOTAL = 3

_Ocr = Callable[[tuple[int, int, int, int]], str]


# ---------------------------------------------------------------- 数据结构


@dataclass(frozen=True)
class BattleHud:
    """一帧 HUD 读出来的三个数（读不到的字段为 None）。"""

    wave: int | None = None
    wave_total: int | None = None
    enemies_left: int | None = None
    turn: int | None = None
    #: 原始 OCR 文本，排查用
    raw: tuple[str, str, str] = ("", "", "")

    def describe(self) -> str:
        w = f"{self.wave}/{self.wave_total}" if self.wave is not None else "?"
        e = str(self.enemies_left) if self.enemies_left is not None else "?"
        t = str(self.turn) if self.turn is not None else "?"
        return f"波次={w} 剩余敌人={e} 回合={t}"


@dataclass
class WaveTracker:
    """把逐帧的 HUD 读数攒成「当前第几波」。

    `BattleTracker` 只关心「波次推进」，这里负责判断「这一帧算不算换波」。
    """

    wave: int = 1
    max_wave: int = DEFAULT_WAVE_TOTAL
    prev_enemies: int | None = None
    history: list[int] = field(default_factory=list)

    def observe(self, hud: BattleHud | None) -> int:
        """喂一帧 HUD，返回当前波次（只增不减）。"""
        if hud is None:
            return self.wave

        if hud.wave_total is not None and hud.wave_total > 1:
            self.max_wave = hud.wave_total

        # 主判据：HUD 直接给出了更大的波次
        if hud.wave is not None and hud.wave > self.wave:
            self.wave = min(self.max_wave, hud.wave)
            self.prev_enemies = hud.enemies_left
            self.history.append(self.wave)
            return self.wave

        # 辅判据：剩余敌人数变大 = 换了一波（只在 HUD 波次读不出时用）
        if hud.wave is None and hud.enemies_left is not None:
            if self.prev_enemies is not None and hud.enemies_left > self.prev_enemies:
                self.wave = min(self.max_wave, self.wave + 1)
                self.history.append(self.wave)

        if hud.enemies_left is not None:
            self.prev_enemies = hud.enemies_left
        return self.wave

    def reset(self) -> None:
        self.wave = 1
        self.prev_enemies = None
        self.history.clear()


# ---------------------------------------------------------------- 解析


_DIGIT = re.compile(r"\d")
_ENEMY = re.compile(r"还剩\s*(\d+)\s*名")
_ENEMY_LOOSE = re.compile(r"(\d+)")
_TURN = re.compile(r"(\d+)\s*回合")


def parse_wave(text: str) -> tuple[int | None, int | None]:
    """从「战斗场次 2/3」的 OCR 文本里提 (分子, 分母)。

    **逐字符取数字**再判断，不依赖斜杠：`213` / `313` / `1/3` 都能解。
    规则：
    - 单个数字 → 那就是分子；
    - 多个数字 → 第一个是分子；若第一个是 3 且后面还有 3，分母也是 3；
    - 分母只在能确定时给出。
    """
    if not text:
        return None, None
    digits = _DIGIT.findall(text)
    if not digits:
        return None, None
    wave = int(digits[0])
    if not 1 <= wave <= DEFAULT_WAVE_TOTAL:
        return None, None
    total = None
    if len(digits) >= 2:
        candidates = [int(d) for d in digits[1:]]
        # 分母只可能是 2..9，且不小于分子
        plausible = [c for c in candidates if 2 <= c <= 9 and c >= wave]
        if plausible:
            total = plausible[-1]
    if total is None and wave <= DEFAULT_WAVE_TOTAL:
        total = DEFAULT_WAVE_TOTAL
    return wave, total


def parse_enemies(text: str) -> int | None:
    """从「敌方单位 还剩3名」里提剩余敌人数量。"""
    if not text:
        return None
    m = _ENEMY.search(text)
    if m:
        return int(m.group(1))
    # 兜底：文本里只有一个数字时也认（OCR 偶尔丢掉「还」）
    nums = _ENEMY_LOOSE.findall(text)
    if len(nums) == 1 and int(nums[0]) <= 9:
        return int(nums[0])
    return None


def parse_turn(text: str) -> int | None:
    """从「回合数 2回合」里提累计回合数。"""
    if not text:
        return None
    m = _TURN.search(text)
    if m:
        return int(m.group(1))
    digits = "".join(_DIGIT.findall(text))
    if 1 <= len(digits) <= 2:
        return int(digits)
    return None


def parse_hud(wave_text: str, enemy_text: str, turn_text: str) -> BattleHud:
    """把三行 OCR 文本解析成 `BattleHud`。"""
    wave, total = parse_wave(wave_text)
    return BattleHud(
        wave=wave,
        wave_total=total,
        enemies_left=parse_enemies(enemy_text),
        turn=parse_turn(turn_text),
        raw=(wave_text or "", enemy_text or "", turn_text or ""),
    )


def read_hud(ocr: _Ocr, frame: Any = None) -> BattleHud:
    """用给定的 OCR 函数读一帧的 HUD（三次窄 ROI 调用）。

    `ocr` 与 `agent/vision/ocr.py` 的 `Ocr` 协议一致：给 ROI，返回文本。
    OCR 抛异常按「读不到」处理（fail-closed）。

    ⚠ `frame` **必须传**（生产路径）：`MaaFWOcr` 不接受 `image=None`，
    不绑帧会抛异常 → 被这里吞掉 → HUD 恒为空 → 波次永远停在 1。
    """
    if frame is not None:
        binder = getattr(ocr, "with_frame", None)
        if callable(binder):
            ocr = binder(frame)
    texts: list[str] = []
    for roi in (ROI_WAVE, ROI_ENEMY, ROI_TURN):
        try:
            texts.append((ocr(roi) or "").strip())
        except Exception:  # noqa: BLE001 - OCR 失败按读不到处理
            texts.append("")
    return parse_hud(*texts)


def read_hud_from_frame(frame: Any, tasker: Any) -> BattleHud:
    """离线/诊断用：直接从一张帧读 HUD（需要已 bind 的 Tasker）。"""
    from maa.pipeline import JOCR, JRecognitionType  # noqa: PLC0415

    def _ocr(roi: tuple[int, int, int, int]) -> str:
        td = (
            tasker.post_recognition(JRecognitionType.OCR, JOCR(roi=roi, only_rec=True), frame)
            .wait()
            .get()
        )
        if td is None or not td.nodes:
            return ""
        reco = getattr(td.nodes[0], "recognition", None)
        if reco is None:
            return ""
        return "".join(str(r.text) for r in reco.all_results)

    return read_hud(_ocr)


__all__ = [
    "BattleHud",
    "DEFAULT_WAVE_TOTAL",
    "ROI_ENEMY",
    "ROI_TURN",
    "ROI_WAVE",
    "WaveTracker",
    "parse_enemies",
    "parse_hud",
    "parse_turn",
    "parse_wave",
    "read_hud",
    "read_hud_from_frame",
]
