"""流程层：跨页面的导航与收尾。

与 `agent/battle` 的分工：

- `agent/battle`：只管战斗本身（技能/出卡/宝具/目标选择），到结算页即结束；
- `agent/flow`：管页面与页面之间的挪动（结算 → 主界面、进本导航、选关等），
  让一次运行的**起点和终点是同一个界面**。

各子模块（按用途）：

- `ensure_home` / `goto_daily` / `launch_game`：页面之间怎么走（归位、按页面识别
  结果路由进每日任务、冷启动登录）；
- `select_fixed_quest` / `refill_ap` / `daily_roi`：每日任务选关与行动力读数；
- `daily_config` / `task_support`：设置页「每日任务」「刷量子本 · 指定助战」的配置；
- `return_home`：战斗结束后的收尾状态机（结算 → 回主界面）。

（旧的 `enter_quest` 模板链、`select_daily` 的「按 AP 自动挑可打难度」选择器
已分别被 `goto_daily` + `select_fixed_quest` 取代，0.13.0 删除。）
"""

from agent.flow.return_home import ReturnHome, ReturnHomeResult, build_return_home

__all__ = [
    "ReturnHome",
    "ReturnHomeResult",
    "build_return_home",
]