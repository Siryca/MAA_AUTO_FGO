"""流程层：跨页面的导航与收尾。

与 `agent/battle` 的分工：

- `agent/battle`：只管战斗本身（技能/出卡/宝具/目标选择），到结算页即结束；
- `agent/flow`：管页面与页面之间的挪动（结算 → 主界面、进入副本等），
  让一次运行的**起点和终点是同一个界面**。
"""

from agent.flow.enter_quest import (
    EnterDailyQuest,
    NavResult,
    build_enter_daily_quest,
    make_list_scroller,
)
from agent.flow.return_home import ReturnHome, ReturnHomeResult, build_return_home
from agent.flow.select_daily import (
    SelectDailyQuest,
    SelectDailyResult,
    build_select_daily,
)

__all__ = [
    "EnterDailyQuest",
    "NavResult",
    "ReturnHome",
    "ReturnHomeResult",
    "SelectDailyQuest",
    "SelectDailyResult",
    "build_enter_daily_quest",
    "build_return_home",
    "build_select_daily",
    "make_list_scroller",
]
