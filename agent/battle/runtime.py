"""战斗运行时：回合循环（docs/05 §5.3）。

把感知、决策、执行串起来，跑完整场战斗。核心是一个 while 循环：

    每帧截图 → 判阶段 → 可决策阶段则 decide + execute → 等待 → 下一帧

纪律：runtime 负责**节奏**（等待间隔、停止检查、超时保护），不做「选哪张卡」
的判断——那是 decider 的事。executor 也不判断成败，runtime 用 `expect_phase`
在下一帧校验「点了没反应」的静默失败。

设备/依赖全部通过可注入的函数传入，便于单测（mock 截图 + mock 点击）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from agent.battle.decider import ActionPlan, decide
from agent.battle.executor import Executor, execute
from agent.battle.perception import BattlePhase, perceive
from agent.vision.matcher import TemplateLibrary

# 等待下一帧的默认间隔（秒）。动画/过场阶段用长间隔，避免高频截图。
_WAIT_ANIMATION = 0.5
_WAIT_IDLE = 0.2


class BattleResult(str, Enum):
    """一场战斗的结束原因。"""

    WIN = "win"
    LOSE = "lose"
    ABORTED = "aborted"  # 收到停止信号
    TIMEOUT = "timeout"  # 超过 max_turns
    RESULT = "result"  # 进入结算页（胜负未判，由 pipeline 继续处理）


@dataclass
class BattleOutcome:
    result: BattleResult
    turns: int
    note: str = ""

    def describe(self) -> str:
        return f"{self.result.value}（{self.turns} 回合）{self.note or ''}"


# 依赖注入类型：截图 () -> frame，点击 (x,y) -> bool，停止探测 () -> bool，
# 等待 (秒) -> None（测试注入 no-op）。
Screencap = Callable[[], Any]
Click = Callable[[int, int], bool]
StopProbe = Callable[[], bool]
Sleeper = Callable[[float], None]
# 波次探测：读一帧画面 -> BattleHud（战斗场次/剩余敌人/回合数），读不到返回 None。
#
# ⚠ 2026-11-14 起改成「传 frame」而不是「传 state」：HUD 要用 OCR 读右上角，
# 而 BattleState 里没有原始画面。实现见 agent/battle/hud.py。
WaveProbe = Callable[[Any], "object | None"]


def _noop_sleep(_s: float) -> None:
    return None


@dataclass
class BattleTracker:
    """波次状态机：跨帧维护「当前波次」与「本波是否已放宝具」。

    由 runtime 持有并驱动；decider 通过 BattleContext 读取（保持无状态）。

    波次来源是右上角 HUD 的「战斗场次 X/3」与「敌方单位 还剩 N 名」，
    由 `agent/battle/hud.py` 解析、`WaveTracker` 判「这一帧算不算换波」。
    读不到就停在当前波次（fail-closed，不倒退、不猜）。
    """

    wave: int = 1
    np_fired: set[int] = field(default_factory=set)
    #: 上一帧的剩余敌人数（「变大 = 换波」的兜底判据）
    prev_enemies: int | None = None
    max_wave: int = 3

    def advance_to(self, wave: int) -> None:
        """推进到更大波次（只增不减；跃迁不合法时忽略）。"""
        if wave > self.wave:
            self.wave = min(self.max_wave, wave)

    def observe_hud(self, hud: object | None) -> None:
        """喂一帧 HUD，推进波次（HUD 优先，剩余敌人数兜底）。"""
        from agent.battle.hud import WaveTracker  # noqa: PLC0415

        tracker = WaveTracker(wave=self.wave, max_wave=self.max_wave,
                              prev_enemies=self.prev_enemies)
        self.wave = tracker.observe(hud)  # type: ignore[arg-type]
        self.max_wave = tracker.max_wave
        self.prev_enemies = tracker.prev_enemies

    def mark_np_fired(self) -> None:
        """标记当前波次的宝具已放。"""
        self.np_fired.add(self.wave)

    def context(self, done_skills: int = 0, done_cards: int = 0) -> "BattleContext":
        from agent.battle.decider import BattleContext  # noqa: PLC0415

        return BattleContext(
            wave=self.wave,
            wave_np_fired=frozenset(self.np_fired),
            done_skills=done_skills,
            done_cards=done_cards,
        )


class BattleRuntime:
    """回合循环。构造时注入设备能力，`run()` 驱动完整一场。"""

    def __init__(
        self,
        screencap: Screencap,
        click: Click,
        library: TemplateLibrary,
        *,
        max_turns: int = 40,
        stop_probe: StopProbe | None = None,
        sleep: Sleeper = _noop_sleep,
        plan: object | None = None,
        servant_map: dict[int, str] | None = None,
        skill_config: object | None = None,
        event_sink: Callable[[object], None] | None = None,
        wave_probe: WaveProbe | None = None,
        settle: Callable[[], bool] | None = None,
        return_home: object | None = None,
    ) -> None:
        self._screencap = screencap
        self._executor = Executor(click, sleep, settle)
        # 收尾器：战斗结束后把界面送回主界面（见 agent/flow/return_home.py）。
        # 传 None 表示不收尾（保持旧行为）。
        self._return_home = return_home
        self._library = library
        self._max_turns = max_turns
        self._stop_probe = stop_probe or (lambda: False)
        self._sleep = sleep
        self._plan = plan
        self._servant_map = servant_map
        self._skill_config = skill_config
        self._event_sink = event_sink
        self._wave_probe = wave_probe
        # 最近一次施放技能的从者槽位：技能弹「请选择对象」时用来点对应立绘。
        self._last_caster: int = 1

    def _emit(self, type_: str, value: object = None, turn: int = 0) -> None:
        """发一个 §3.2 事件。无 sink 时零开销。"""
        if self._event_sink is None:
            return
        from agent.qa.metrics import BattleEvent  # noqa: PLC0415

        self._event_sink(BattleEvent(type=type_, value=value, turn=turn))

    def _do_return_home(self, turn: int) -> None:
        """战斗结束后把界面送回主界面（闭环）。

        没有传收尾器就什么都不做——保持旧行为（pipeline 侧接管收尾）。
        收尾失败也不影响战斗结果：战斗已经打完，收尾只是把界面还原。
        """
        if self._return_home is None:
            return
        try:
            result = self._return_home.run()  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - 收尾失败不该影响战斗结果
            self._emit("return_home_error", str(exc), turn)
            return
        ok = bool(getattr(result, "ok", False))
        self._emit("return_home", ok, turn)
        for line in getattr(result, "trace", []) or []:
            self._emit("return_home_step", line, turn)

    def _finish(self, outcome: BattleOutcome, started: float) -> BattleOutcome:
        import time  # noqa: PLC0415

        self._emit("end", outcome.result.value, outcome.turns)
        self._emit("battle_duration", time.perf_counter() - started, outcome.turns)
        return outcome

    def run(self) -> BattleOutcome:
        import time  # noqa: PLC0415

        started = time.perf_counter()
        turn = 1
        # 本回合内已执行的技能/出卡动作数（方案逐条下发用）。
        done_skills = 0
        done_cards = 0
        prev_phase: BattlePhase | None = None
        tracker = BattleTracker()
        # 步数保护：回合号现在按「出卡→技能」的阶段转移推进，若画面一直停在
        # 同一阶段（例如识别恒为出卡），回合号不会涨、循环会变成死循环。
        steps = 0
        max_steps = max(self._max_turns * 30, 60)
        while turn <= self._max_turns:
            steps += 1
            if steps > max_steps:
                return self._finish(
                    BattleOutcome(
                        BattleResult.TIMEOUT, turn,
                        f"超过 {self._max_turns} 回合（步数保护 {max_steps}）",
                    ),
                    started,
                )
            if self._stop_probe():
                return self._finish(BattleOutcome(BattleResult.ABORTED, turn, "收到停止信号"), started)

            frame = self._screencap()
            if frame is None:
                self._sleep(_WAIT_IDLE)
                continue

            t0 = time.perf_counter()
            state = perceive(frame, self._library)
            self._emit("perception_ms", (time.perf_counter() - t0) * 1000, turn + 1)
            self._emit("phase", (None, state.phase.value), turn + 1)

            if state.phase == BattlePhase.RESULT:
                self._do_return_home(turn)
                return self._finish(
                    BattleOutcome(
                        BattleResult.RESULT, turn,
                        "进入结算页" + ("" if self._return_home is None else "，已收尾回主界面"),
                    ),
                    started,
                )
            if state.phase == BattlePhase.DEFEAT:
                return self._finish(BattleOutcome(BattleResult.LOSE, turn, "战败"), started)

            # 波次推进：读右上角 HUD（战斗场次 / 剩余敌人），攒成「当前第几波」。
            # 未注入 wave_probe 或读不到 → 停在当前波次（fail-closed）。
            if self._wave_probe is not None:
                tracker.observe_hud(self._wave_probe(frame))

            if state.phase == BattlePhase.TARGET_SELECT:
                # 技能弹出了「请选择对象」：点回施法者自己的立绘。
                # 没有这一步，遮罩会被当成 other，循环一直空等到超时。
                self._executor.select_servant_target(self._last_caster)
                self._emit("target_select", self._last_caster, turn + 1)
                self._sleep(_WAIT_IDLE)
                continue

            # 回合推进：出卡阶段结束、回到技能阶段 = 一个回合打完（攻击已演出）。
            # 不能再按「执行了多少个动作」计回合——方案现在一次只下发一个动作。
            if prev_phase == BattlePhase.CARD and state.phase == BattlePhase.SKILL:
                turn += 1
                done_skills = 0
                done_cards = 0
                self._emit("turn", turn, turn)
            prev_phase = state.phase

            if state.phase in (BattlePhase.SKILL, BattlePhase.CARD):
                plan = decide(
                    state, self._plan, turn, self._servant_map,
                    self._skill_config, tracker.context(done_skills, done_cards),
                )
                self._sleep(_WAIT_IDLE)  # 点击间隔，避免叠点
                for _a in plan.actions:
                    if getattr(_a, "kind", "") == "skill" and getattr(_a, "slot", None):
                        self._last_caster = int(_a.slot)
                self._apply(plan, state.phase)
                if plan.actions:
                    if state.phase == BattlePhase.SKILL:
                        done_skills += len(plan.actions)
                    elif state.phase == BattlePhase.CARD:
                        done_cards += len(plan.actions)
                        if any(a.kind == "np" for a in plan.actions):
                            tracker.mark_np_fired()
            else:
                self._sleep(_WAIT_ANIMATION)  # 动画/过场，等待

        return self._finish(
            BattleOutcome(BattleResult.TIMEOUT, turn, f"超过 {self._max_turns} 回合"), started
        )

    def _apply(self, plan: ActionPlan, phase: BattlePhase) -> None:
        """执行决策。runtime 不判断成败，只记录并等待下一帧校验。"""
        execute(self._executor, plan)
