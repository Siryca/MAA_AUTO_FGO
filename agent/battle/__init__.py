"""战斗引擎：感知 + 决策 + 执行 + 回合循环（docs/05）。

三层纪律：perception 不点击，decider 不点击，executor 不做判断。
"""

from agent.battle.perception import BattlePhase, BattleState, perceive, perceive_phase

from agent.battle.decider import Action, ActionPlan, decide

from agent.battle.hand import Card, CardColor, HandState, read_hand

from agent.battle.executor import Executor, execute

from agent.battle.runtime import BattleOutcome, BattleResult, BattleRuntime

from agent.battle.plan import BattlePlan, Formation, Policy, ServantRef, TurnAction, TurnPlan, load

from agent.battle.skill_config import DEFAULT_SKILL_ORDER, ServantSkillConfig, SkillConfigStore

from agent.battle.skills import SkillState, available_skills, read_skills

from agent.battle.formation_identify import FormationServants, identify_formation

__all__ = [
    "Action",
    "ActionPlan",
    "BattleOutcome",
    "BattlePhase",
    "BattlePlan",
    "BattleResult",
    "BattleRuntime",
    "BattleState",
    "Card",
    "CardColor",
    "DEFAULT_SKILL_ORDER",
    "Executor",
    "Formation",
    "FormationServants",
    "HandState",
    "Policy",
    "ServantRef",
    "ServantSkillConfig",
    "SkillConfigStore",
    "SkillState",
    "TurnAction",
    "TurnPlan",
    "available_skills",
    "decide",
    "execute",
    "identify_formation",
    "load",
    "perceive",
    "perceive_phase",
    "read_hand",
    "read_skills",
]
