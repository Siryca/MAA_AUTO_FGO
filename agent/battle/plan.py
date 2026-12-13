"""战斗方案（BattlePlan）数据模型 + 加载 + 校验（docs/05 §4.1）。

方案是纯数据：用户在可视化编辑器里（或从 Chaldea / BBC 导入）指定每一回合
做什么。`turns` 按**整场累计回合**匹配，不是循环；某回合没定义就退回
`policy` 的默认行为。

JSON 真源是 `assets/schema/battle_plan.schema.json`（结构如下），本模块用
dataclass 实现（项目其余部分统一用 dataclass，不用 pydantic——pydantic 声明在
requirements 但开发环境未装）。

命名注意：schema 用复数 "busters"/"arts"/"quick" 和 action type "cards"，
内部 decider 用单数 "buster"/"arts"/"quick" 和 Action.kind "card"。本模块负责
换算，不让两套命名漂移到上层。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

# schema 的 action type
ActionType = Literal["skill", "np", "cards", "order_change", "master_skill"]
# schema 的卡色（复数，与 battle_plan.schema.json 的 cards enum 对齐）
PlanCard = Literal["busters", "arts", "quick"]
# schema → decider 单数卡色
_PLAN_TO_DECIDER_COLOR = {"busters": "buster", "arts": "arts", "quick": "quick"}

SCHEMA_VERSION = 1

#: 带「换人」技能的魔术礼装。换人固定是御主技能 3 号位，但只有这些礼装
#: 的第 3 技能才是换人；其它礼装点 3 号位会放出一个完全不同的技能，
#: 随后再点换人界面的坐标就全落在战斗画面上——必须在加载方案时就拒绝。
ORDER_CHANGE_MYSTIC_CODES = frozenset({
    "battle_suit",  # 迦勒底战斗服（chaldea 数据里的常用写法）
    "20",           # 迦勒底战斗服（game 数据 mysticCodeId）
    "210",          # 换人服变体（MaaFgo ORDER_CHANGE_MYSTIC_CODE_IDS）
    "440",          # 换人服变体（MaaFgo ORDER_CHANGE_MYSTIC_CODE_IDS）
    "迦勒底战斗服",
    "换人服",
    "換人服",
})


@dataclass(frozen=True)
class TurnAction:
    """一个回合动作（schema 里的 turns[].actions[]）。"""

    type: ActionType
    slot: int | None = None
    index: int | None = None
    target: str | int | None = None
    cards: tuple[PlanCard, ...] | None = None  # type="cards" 时 3 张卡
    # type="np" 专用：宝具卡位置随「本回合几张宝具卡」重排（coords.NP_CARD_CLICK），
    # 所以一张宝具卡要同时说清「总共几张」和「自己是第几张」。
    np_charged: int | None = None
    np_index: int | None = None
    from_: int | None = None  # order_change：换下的位置
    to_: int | None = None  # order_change：换上的位置

    def describe(self) -> str:
        parts = [self.type]
        if self.slot is not None:
            parts.append(f"slot{self.slot}")
        if self.index is not None:
            parts.append(f"#{self.index}")
        if self.cards:
            parts.append("/".join(self.cards))
        if self.target is not None:
            parts.append(f"→{self.target}")
        return " ".join(parts)


@dataclass(frozen=True)
class TurnPlan:
    """某回合的动作序列（按整场累计回合匹配）。"""

    turn: int
    actions: tuple[TurnAction, ...]


@dataclass(frozen=True)
class WavePlan:
    """某波次的动作序列（按波次匹配，用于 3T 速刷类方案）。

    与 TurnPlan 的区别（ADR-005）：
    - turn 是全局累计回合数，跨波次不重置；某波敌人没死时「第 3 回合」可能
      还停在第 2 波，按 turn 放宝具会打在残留敌人上。
    - wave 直接对应「当前面对第几组敌人」，才是「该不该放宝具」的正确索引。
    - `fallback`：本波宝具已放但敌人没死（残留波次）时的兜底，`cards` = 用
      普通指令卡补伤害，`none` = 什么都不做（等回合自然推进）。
    """

    wave: int
    actions: tuple[TurnAction, ...]
    fallback: str = "cards"  # cards / none


@dataclass
class Policy:
    """未定义回合的默认行为。"""

    card_fill: str = "balanced"  # balanced / damage / np / none
    wait_for_key_cards: bool = False
    max_turns: int = 40
    auto_skill: bool = False
    np_per_turn: int = 1
    """一回合最多用几张宝具卡。

    3T 速刷的编排是「一波一张」，所以默认 1；但这不是全局铁律——
    打高难/Boss 时常常要「一回合连放 2~3 张宝具」爆掉，那种方案里显式写大。
    决策层只读这个值，不自作主张。"""


@dataclass
class ServantRef:
    """编队里的一个从者（slot + id，name 可选）。"""

    slot: int
    id: int
    name: str = ""


@dataclass
class Formation:
    """出战编队（用于进本前核对，不参与回合决策）。"""

    servants: list[ServantRef] = field(default_factory=list)
    mystic_code: str = ""
    support_by: str = ""  # first_available / chaldea_config / custom


@dataclass
class BattlePlan:
    """一份战斗方案。

    `turns` 与 `waves` 二选一（不能同时有定义）：
    - turns：按整场累计回合编排（主线高难、脚本化 buff 序列）；
    - waves：按波次编排（3T 速刷）。见 docs/adr/ADR-005。
    """

    name: str
    formation: Formation = field(default_factory=Formation)
    turns: list[TurnPlan] = field(default_factory=list)
    waves: list[WavePlan] = field(default_factory=list)
    policy: Policy = field(default_factory=Policy)

    def uses_waves(self) -> bool:
        """是否为波次编排方案。"""
        return bool(self.waves)

    def action_for_turn(self, turn: int) -> TurnPlan | None:
        """查第 turn 回合（整场累计，从 1 起）的显式定义，无则 None。"""
        for t in self.turns:
            if t.turn == turn:
                return t
        return None

    def action_for_wave(self, wave: int) -> WavePlan | None:
        """查第 wave 波（从 1 起）的显式定义，无则 None。"""
        for w in self.waves:
            if w.wave == wave:
                return w
        return None

    def fallback_for_wave(self, wave: int) -> str:
        """查某波次的残留兜底策略，无定义返回 "cards"（普通卡补伤害）。"""
        wp = self.action_for_wave(wave)
        return wp.fallback if wp else "cards"

    def to_decider_actions(self, turn: int) -> list[Any]:
        """把第 turn 回合的动作映射成 decider 的 Action 列表。

        schema 的 type="cards"（3 张卡）会展开成 3 个 decider 的 card Action；
        其余 type 一一对应。无显式定义返回空列表（调用方走启发式兜底）。
        """
        from agent.battle.decider import Action  # noqa: PLC0415

        tp = self.action_for_turn(turn)
        if tp is None:
            return []
        out: list[Any] = []
        for a in tp.actions:
            out.extend(_action_to_decider(a))
        return out

    def to_decider_actions_for_wave(self, wave: int) -> list[Any]:
        """把第 wave 波的动作映射成 decider 的 Action 列表。"""
        wp = self.action_for_wave(wave)
        if wp is None:
            return []
        out: list[Any] = []
        for a in wp.actions:
            out.extend(_action_to_decider(a))
        return out


def _action_to_decider(a: TurnAction) -> list[Any]:
    """把单个 TurnAction 映射成 decider 的 Action（cards 展开成 3 张）。"""
    from agent.battle.decider import Action  # noqa: PLC0415

    if a.type == "cards":
        return [
            Action(
                kind="card",
                slot=a.slot - 1 if a.slot else None,
                card_type=_PLAN_TO_DECIDER_COLOR.get(c, c),
            )
            for c in (a.cards or ())
        ]
    if a.type == "np":
        return [
            Action(
                kind="np",
                slot=a.slot,
                index=getattr(a, "np_index", None) or 1,
                np_charged=getattr(a, "np_charged", None) or 1,
            )
        ]
    if a.type == "skill":
        return [Action(kind="skill", slot=a.slot, index=a.index, target=a.target)]
    if a.type == "master_skill":
        return [Action(kind="master_skill", index=a.index)]
    if a.type == "order_change":
        return [Action(kind="order_change", from_=a.from_, to_=a.to_)]
    return []


def load(data: dict[str, Any]) -> BattlePlan:
    """从 dict（JSON 解析结果）加载并校验，非法则抛 ValueError。"""
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"schema_version 必须是 {SCHEMA_VERSION}，得到 {data.get('schema_version')}")

    name = data.get("name", "")
    if not name:
        raise ValueError("name 不能为空")

    formation = _load_formation(data.get("formation", {}))
    turns = _load_turns(data.get("turns", []))
    waves = _load_waves(data.get("waves", []))
    if turns and waves:
        raise ValueError("turns 与 waves 不能同时定义（二选一，见 ADR-005）")
    has_order_change = any(
        a.type == "order_change" for t in turns for a in t.actions
    ) or any(a.type == "order_change" for w in waves for a in w.actions)
    if has_order_change and formation.mystic_code not in ORDER_CHANGE_MYSTIC_CODES:
        raise ValueError(
            "方案含 order_change，但 formation.mystic_code="
            f"{formation.mystic_code!r} 不是换人服；已拒绝，避免把换人点击落到战斗画面上"
        )
    policy = _load_policy(data.get("policy", {}))
    return BattlePlan(
        name=name, formation=formation, turns=turns, waves=waves, policy=policy
    )


def _load_formation(raw: dict[str, Any]) -> Formation:
    servants = [
        ServantRef(slot=int(s["slot"]), id=int(s["id"]), name=s.get("name", ""))
        for s in raw.get("servants", [])
    ]
    support = raw.get("support", {})
    return Formation(
        servants=servants,
        mystic_code=raw.get("mystic_code", ""),
        support_by=support.get("by", ""),
    )


def _load_turns(raw: list[dict[str, Any]]) -> list[TurnPlan]:
    turns: list[TurnPlan] = []
    for t in raw:
        actions = tuple(_load_action(a) for a in t.get("actions", []))
        turns.append(TurnPlan(turn=int(t["turn"]), actions=actions))
    return turns


def _load_waves(raw: list[dict[str, Any]]) -> list[WavePlan]:
    waves: list[WavePlan] = []
    for w in raw:
        actions = tuple(_load_action(a) for a in w.get("actions", []))
        waves.append(
            WavePlan(
                wave=int(w["wave"]),
                actions=actions,
                fallback=w.get("fallback", "cards"),
            )
        )
    return waves


def _load_action(raw: dict[str, Any]) -> TurnAction:
    typ = raw["type"]
    cards = tuple(raw["cards"]) if raw.get("cards") else None
    from_slot = raw.get("from")
    to_slot = raw.get("to")
    if typ == "order_change":
        if from_slot not in (1, 2, 3):
            raise ValueError(f"order_change.from 必须是首发位 1~3，得到 {from_slot!r}")
        if to_slot not in (4, 5, 6):
            raise ValueError(f"order_change.to 必须是候补位 4~6，得到 {to_slot!r}")
    return TurnAction(
        type=typ,
        slot=raw.get("slot"),
        index=raw.get("index"),
        target=raw.get("target"),
        cards=cards,
        np_charged=raw.get("np_charged"),
        np_index=raw.get("np_index"),
        from_=from_slot,
        to_=to_slot,
    )


def _load_policy(raw: dict[str, Any]) -> Policy:
    return Policy(
        card_fill=raw.get("card_fill", "balanced"),
        wait_for_key_cards=bool(raw.get("wait_for_key_cards", False)),
        max_turns=int(raw.get("max_turns", 40)),
        auto_skill=bool(raw.get("auto_skill", False)),
        np_per_turn=int(raw.get("np_per_turn", 1)),
    )
