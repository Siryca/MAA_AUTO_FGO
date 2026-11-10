"""页面与战斗阶段的枚举。

两个不同概念，不要混用：

- Page     主线导航的五态，用于 PageDriver 与 assert_never 穷尽性检查。
- BattlePhase 战斗内的阶段，用于感知与决策。

见 docs/qa/acceptance-criteria.md 的 PD-2。
"""

from __future__ import annotations

from enum import Enum


class Page(str, Enum):
    """主线导航页面。新增成员时 match 分支会由 assert_never 报错。"""

    MAP = "map"
    QUEST_LIST = "quest_list"
    FORMATION = "formation"
    BATTLE = "battle"
    RESULT = "result"


class BattlePhase(str, Enum):
    """战斗内阶段。defeat_dialog 必须单独存在，否则战败弹窗会落进 UNKNOWN 被通用兜底处理。"""

    SKILL = "skill"
    NP = "np"
    CARDS = "cards"
    TARGET_SELECT = "target_select"
    ORDER_CHANGE_SELECT = "order_change_select"
    ANIMATION = "animation"
    LOADING = "loading"
    RESULT = "result"
    DEFEAT_DIALOG = "defeat_dialog"
    UNKNOWN = "unknown"


class BattleResult(str, Enum):
    """一场战斗的终态。四值必须都能被上层区分（PD-15）。"""

    WIN = "win"
    LOSE = "lose"
    TIMEOUT = "timeout"
    ABORTED = "aborted"
