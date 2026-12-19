# MAA_AUTO_FGO

基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 的 FGO 自动助手（实验性）。当前已打通一条完整闭环：主界面 → 迦勒底之门 → 每日任务 → **按任务页右侧栏「每日任务设置」选择副本类别（经验本/材料本/量子本）、副本（按类别筛选的副本名）与难度（初级…极级），遍历整个每日任务列表逐屏 OCR 识别关卡名称定位**（AP 不足时按指定果实——黄金 / 白银 / 青铜 / 赤铜果实——自动补到够用，可设置运行次数 1~99）→ **可指定助战（从者/礼装/好友；每日任务与刷量子本均可在任务页右侧栏单独指定，留空走全局「助战选择」）** → **编队 6 格从者/礼装识别** → 3T 战斗 → 结算 → 回主界面。桌面客户端（PySide6）已可用，并完成**窄窗口自适应布局**；**资源/数据热更（stable/canary 双通道 + rollout 灰度）**、**GitHub Actions 自动发布**、**职阶+从者名下拉选择**与**基于 chaldea 的数据资源图鉴（含礼装效果）**已落地，主线章节推进尚未完成。

> 当前状态：**M2 战斗闭环 + 桌面客户端（实验性）**，3T 实测 3 回合通关；M2 验收语料仍未达标（verified 11/40、battle 5/25）。任务入口为「启动游戏（冷启动到终端）」「回主界面」「每日任务」「刷量子本（宝库之门 极级 · 固定流程）」「体力合成」（0.14.0 起「刷每日任务」改名「每日任务」）；任务页支持多选、拖动排序和顺序队列执行。0.14.0 起每日任务设置在任务页右侧栏（副本类别 / 副本选择 / 难度 / 运行次数 1~99 / 指定果实 / 可留空的指定助战），设置页原「每日任务」页已删除，设置页保留「常规」「助战选择」「战斗配置」。2026-12-12 实机已从主界面完整跑通「每日任务 → 选关 → 助战 → 编队 → 战斗 → 好友申请/结算 → 回主界面」，退出码 0。设置页另有「战后好友申请：自动拒绝/自动申请（默认拒绝）」和「助战选择：职阶筛选 + 可搜索从者下拉 / 指定礼装 / 好友名 / 职阶兜底 / 来源」。体力合成已实机跑通完整成功链路：AP 169 时一次兑换 4 个（最大），AP 9 收尾。战败画面在模板标定前先用 OCR 读中央「战斗不能」标题，命中即按 `lose` 结束，不再空等到卡死超时。左侧栏新增「数据资源图鉴」，可直接浏览 chaldea 导出的从者、概念礼装、指令纹章、道具、魔术礼装与关卡；窗口缩到 820×560 时各页通过侧栏收缩、滚动兜底与图鉴上下排列保持完整可操作。M2 换人已从「未实现」推进到可执行：方案里的 `order_change` 会开御主技能面板、点换人服 3 号技能、选首发/候补并决定；坐标参考 MaaFgo，首次实机需复核落点。安全停止两档已落地：硬停（危险模板）→ 白名单页面 → 软停（未知超过时长并落截图），归位状态机与任务开跑前都接了这道门。2026-12-17 实机完整冷启动（关游戏 → 从者信息页 → 标题页 → 公告/网页活动 → 终端）26 步 44.4s 到主界面；并补上「终端居中弹窗（登录奖励 / 风暴罐上限提示等）盖住主界面时 main_ui 仍命中」的归位缺口（`login/弹窗关闭_底部.png` + `EnsureHome` 在 main_ui 之前先关它）。2026-12-19 0.9.0：选关改为遍历整个每日任务列表（周末 22+ 屏逐屏 OCR 识别关卡名，不记固定点位）；任务页「刷量子本」右侧栏新增只对该任务生效的「指定助战」（从者/礼装/好友可空，留空走设置页全局助战），实机验证全表遍历命中「打开宝物库之门 极级」并选中指定好友的达芬奇。2026-12-19 0.9.1：修复「启动游戏」卡在游戏公告页——实为登录后主界面出现约 0.5s 后公告才弹出的竞态（归位看到一帧主界面就返回、确认节点 20s 全 miss）；归位改为主界面连续复核 2 次（间隔 1.5s），并新增公告页标题锚点「游戏公告」+ 右上角 ×（不匹配天天换的公告内容），实机 27 步回主界面、退出码 0。2026-12-19 0.10.0：新增统一页面识别库 `agent/vision/pages.py`（一帧 → 当前页面）与「页面校验门」——选关 / 助战等导航步骤入口先认页，不符合就经 `on_error → 页面回退` 回主界面从任务起点重来（每任务最多 2 次），画面认不出时 fail-closed 直接失败；实机探针验证 home≠daily → 自动回退重来成功。2026-12-19 0.11.0（Phase 2）：进本导航（主界面 → 迦勒底之门 → 每日任务列表）从 18 个单一模板节点换成按统一页面识别库的页面判定逐页路由的 `goto_daily`（home 点页签 / quest_gate 找并点每日任务入口 / 其它已知页先归位 / 战斗结算页与连续 20 帧认不出 fail-closed 不点击），体力合成 10 个导航节点补 `on_error → 页面回退`；修两处页面分类（战后好友申请弹窗归 battle_result、迦勒底之门不再被「关闭」按钮误认成每日任务列表）；实机探针一次走通 + 完整「刷量子本」退出码 0。2026-12-19 0.12.0：任务页 UI 优化——可用任务列表只显示任务名；功能简述收进右侧栏「功能介绍」按钮，点击后在中央弹窗按功能要点逐条罗列（`interface.json` 每个任务新增 `features` 要点数组，缺失时按句拆兜底）；区服资源选择从任务页右侧栏移到「设置 → 常规」统一管理（`runtime.json` 新增 `region`，全任务共享）。2026-12-19 0.13.0：代码审查与清理——删掉约 2100 行过期/无效代码（旧 `enter_quest` 模板链、`SelectDailyQuest`、`agent/tasks`、`infra/{page,page_driver,timeouts,circuit_breaker}`、`battle/settle`）；帧差 / 原子写 JSON / 资源包顺序 / 助战词表等多份重复实现收敛为单份；5 个用户配置文件改为原子写；核心 16 个功能文件补齐详细 docstring 注释；查清 24 GB 体积主要来自 `dist/prev-*` 38 份历史打包（≈20.8 GB），并列出可删除清单。2026-12-19 0.14.1：修复「每日任务」选助战——先点击助战页顶部职阶筛选行（「返回」下方那排，不是左上角「敌人的职阶倾向」）切到指定从者的职阶列表，再整列扫描找指定好友的指定从者；滚动上限 12→80 屏覆盖完整长列表（狂阶实测 20 屏）；实机验证按狂阶按钮切换并完整扫描。2026-12-19 0.14.2：修复助战好友名误读成御主留言（`read_player_name` 改为取「从者」标签上方最上方一行御主名，而不是最近一行留言）；实机命中好友「炒肉师傅看见了光明」的 120 级狂阶阿尔托莉雅·卡斯特并填入助战位第 3 格。2026-12-19 0.14.3：选助战整列找不到指定助战时点「列表更新」→ 确认弹窗「是」刷新列表后从头重扫，最多刷新 3 次仍找不到才走全局助战 / 职阶 / 客将 / 任意兜底；实机验证刷新回顶且确认弹窗 OCR 校验通过。

---

## 开发进度

| 里程碑 | 状态 | 说明 |
|---|---|---|
| M0 连通骨架 | ✅ | 探测/连接/截图/打包链路验证；`dist` 已于 2026-12-19 重打 0.14.3 并通过冻结态自检 |
| M1 登录与日常 | 🟡 | 冷启动归位可用（2026-12-17 实机 force-stop → 冷启动 → 终端 26 步 44.4s，含居中弹窗多层关闭）；2026-12-18 固化为任务入口「启动游戏」（pipeline `70_launch.json`，实机 headless 一次通过）；日常三个子任务导航未标定，暂不挂任务入口 |
| M2 战斗引擎 | 🟡 | 实机 3T 通关（3 回合 / 战斗 136s）；语料验收 1/3；战败 OCR 早停已加（模板待标定）；换人动作已实现（坐标参考 MaaFgo，待首次实机复核）；安全停止两档已接线（判定器 + 白名单 + 归位 + 开跑前硬停），敌方感知未完成 |
| M2.5 资源热更 | ✅ | 客户端 + stable/canary 双通道 + rollout 灰度；GitHub Actions 每日自动发布已首次实跑通过（202612130945，stable 20% / canary 100%）；CDN/更多通道待接 |
| M3 主线推进 | 🔴 | 当前只有「每日任务」刷本链路，没有章节 NEXT / 剧情 / 关卡计数 / 灵脉石 |
| M4 数据管线 | ✅ | chaldea → `servant_index.json`（475 名 / 15 职阶 / 474 中文名）+ `atlas_index.json`（5830 条，6 类图鉴）+ `ce_face_index.npz`（2751 件礼装）；每日 Actions 自动构建/发布已首次实跑成功，并自动提交回 `main` |
| M5 GUI 与发布 | ✅ | 桌面客户端已完成：连接设备 / 选择任务 / 运行 / 停止 / 实时画面 / 节点日志 / 战斗配置 / 数据资源图鉴；窄窗口自适应（侧栏收缩、页面滚动、图鉴上下排列）；PySide6 窗口化 exe 已打包并通过冻结态自检与实机启动验证 |
| M6 稳定性与多服 | ⬜ | 未开始 |

M0 历史验收明细（2026-11-08）：

| 验收项 | 状态 | 实测 |
|---|---|---|
| M0-2 DLL 加载 | ✅ | 开发态使用 MaaFw 自带 bin |
| M0-3 资源加载 | ✅ | base → cn 按区服加载（jp 不参与，避免覆盖国服模板） |
| M0-4 interface 解析 | ✅ | 5 任务 / 0 选项（2026-12-12 新增「体力合成」，2026-12-17 新增「刷量子本」，2026-12-18 新增「启动游戏」） |
| M0-5 schema | ✅ | battle_plan.schema.json |
| M0-6 设备连接 | ✅ | MuMu 12 实例 2，127.0.0.1:16448（客户端会枚举所有实例并默认选中 ADB 就绪的那个；实例号随启动顺序变化） |
| M0-7 实时画面 | ✅ | 1280×720 横屏 16:9，**单帧 10 ms**（EmulatorExtras 已启用） |
| M0-9 headless 无 Qt | ✅ | 源码态 `sys.modules` 无 PySide6；冻结态 GUI 构建由 PyInstaller 的 PySide6 runtime hook 预加载 Qt，自检按“冻结态 GUI 构建”放行 |
| M0-10 infra 零框架 | ✅ | 全量 unittest 697 条通过（1 跳过：缺付费弹窗截图；0.14.3 新增 8 条助战列表刷新重找 / 确认弹窗 OCR 校验用例，0.14.2 新增 2 条御主名/御主留言识别用例，0.14.1 新增 15 条助战职阶筛选 / 长列表遍历 / 指定好友的指定从者匹配用例，含 0.14.0 的 21 条每日任务右侧栏设置 / 四果实补体力 / 运行次数队列用例） |
| M0-8 回主界面 | ✅ | 真机往返验证：主界面 → 迦勒底之门 → 每日任务 → 主界面，4 步全 PASS；已在主界面时 0 点击；2026-12-12 补章节地图「管理室」与终章地球地图「管理室」两个变体 |
| M0-1 打包产物 | ✅ | PyInstaller 6.22.3 onedir；2026-12-19 0.14.3 重打，`console=False`、640.6 MB，冻结态 `--headless --selftest` 6 项 OK、退出码 0 |

### 2026-12-19 选助战找不到时刷新列表重找，最多 3 次再兜底（0.14.3）

- **需求**（用户提出）：有时好友的从者确实刷不出来，整列从头到底没找到时，点「列表更新」刷新列表再找一遍；刷新 3 次仍找不到才走全局助战 / 职阶 / 客将 / 任意兜底。
- **实机确认刷新交互**：点助战页右上角「列表更新」（按钮框 (891,101,78,58)，中心 (930,130)）后**会弹确认框**「将更新「助战选择」界面的成员列表。是否确认执行？」下方「否 / 是」（「是」中心 (838,565)，帧已入夹具 `tests/fixtures/captures/support/06_refresh_confirm.png`）；点「是」后列表重新拉取并**自动回到第一屏顶部**（实机探针：滚动到第 3 屏后刷新，BEFORE 第 1 行是客将娄希/刘某大号，AFTER 回顶后第 1 行变为「炒肉师傅看见了光明」）。
- **实现**（`agent/flow/support_select.py` 新增 `SUPPORT_REFRESH_POINT` / `SUPPORT_REFRESH_CONFIRM_POINT` / `SUPPORT_REFRESH_DIALOG_ROI`；`agent/custom/select_support.py` 新增 `_refresh_support_list()` 与主循环 `_try_refresh()`）：
  - 主目标候选组（任务级指定助战 / 全局指定从者）扫到列表底部（条目开始重复、空屏、或达到滚动上限）仍未找到 → 点「列表更新」→ 先用 OCR 确认弹窗标题「列表更新」出现（fail-closed，没看到弹窗不盲点「是」）→ 点「是」→ 等列表刷新稳定 → 清空 `scrolled / exhausted / back_scrolls / seen_keys`，从第一屏重新扫；
  - `_MAX_LIST_REFRESHES = 3`：最多刷新重找 3 次；第 4 次扫到底仍没有主目标才转全局助战 / 职阶 / 客将 / 任意兜底；无主目标（primary 为空）不刷新；
  - 主循环上限 `_DEFAULT_MAX_TURNS = _MAX_SCROLLS * (1 + 3) + 16 = 336`，足够覆盖 4 遍最长列表。
- **实机验证**：用真实 OCR 调 `_refresh_support_list` 返回 True，确认弹窗 OCR 识别通过、确认后列表回顶；随后单测覆盖「刷新后目标出现直接选中（不再兜底）」和「3 次刷新都找不到才点兜底候选」。
- **测试**：`tests/test_support_class_filter.py` 新增 8 条（刷新按钮/确认按钮真实夹具落点校验、点击与确认顺序、OCR 没识别到弹窗不盲点、3 次刷新额度、主循环上限、整列没找到刷新 3 次后才兜底、刷新后命中不再刷新）；全量 **697 条通过（1 跳过）**；`tools/validate_pipeline.py --strict` 0/0；`run.py --headless --selftest` 退出码 0。
- **打包**：0.14.3 产物 640.6 MB（`interface` 5 个任务、版本 0.14.3），冻结态 `--headless --selftest` 6 项 OK、退出码 0。

### 2026-12-19 修复助战好友名误读成「御主留言」（0.14.2）

- **问题**（用户截图指出）：助战列表第 2 条御主名明明是「炒肉师傅看见了光明」，程序却识别成「我绿方块呢」，导致指定好友怎么扫都找不到。核对截图：该条御主名下方还有一行**御主留言**「我绿方块呢」，紧贴「从者」标签上方。
- **根因**（`agent/flow/support_select.py::read_player_name`）：旧逻辑在「从者」标签上方的搜索带里取「离标签最近」的一段文本；无留言的条目只有御主名一行没问题，**有留言的条目留言比御主名更靠近「从者」标签**，于是把留言当成了好友名。实测第 2 条真正御主名在第 1 条位置识别正常，只有带留言的条目被读成留言内容（如「我绿方块呢」「连续三次保底吗…」）。
- **修复**：改为取搜索带里**最上方一行**（离「从者」标签最远、仍在 `PLAYER_DIST_MIN..PLAYER_DIST_MAX` 防串行范围内）作为御主名；若同一行被 OCR 拆成多段（距离差 ≤12px）取最长一段。距离上限保持原值，避免读到上一条目的宝具行；无留言条目行为不变。
- **实机验证**（`base + cn` 资源，从主界面跑完整每日任务到选完助战即停，不消耗 AP）：日志出现「已按指定从者职阶切换助战筛选列表：Berserker（点职阶按钮 (565, 128)）」→ 第 1 屏即命中「好友 从者=阿尔托莉雅卡斯特 宝具=承继宿愿希望之剑 主人=炒肉师傅看见了光明 (y=497)（命中条件 从者=阿尔托莉雅·卡斯特+从者ID=704700+好友=炒肉师傅看见了光明）」→ 点 (375, 501) → 「助战已填入：助战位=第3格 职阶=Berserker(0.886) 标记分=1.000」→ 回到队伍确认页，截图确认第 3 格为 120 级狂阶阿尔托莉雅·卡斯特。
- **测试**：`tests/test_support_player.py` 增 2 条（带留言条目取御主名而非留言、含长留言与多条目混合；装饰符御主名 + 留言行），全量 **689 条通过（1 跳过）**；`tools/validate_pipeline.py --strict` 0/0；`run.py --headless --selftest` 退出码 0。
- **打包**：0.14.2 产物 640.6 MB（`interface` 5 个任务、版本 0.14.2），冻结态 `--headless --selftest` 6 项 OK、退出码 0。

### 2026-12-19 修复每日任务选助战：先切指定从者职阶筛选，再找指定好友的指定从者（0.14.1）

- **问题**（用户反馈）：每日任务指定助战「阿尔托莉雅·卡斯特·Berserker（704700）+ 好友 炒肉师傅看见了光明」运行后没找到，兜底错选了骑阶欧罗巴。日志显示助战页停留在上次选的职阶列表（骑阶），旧代码从不点击顶部职阶筛选按钮，扫 13 屏后直接转兜底；且滚动上限只有 12 屏，切到狂阶后列表实际约 20 屏仍未到底。
- **职阶筛选按钮坐标**（`agent/flow/support_select.py`）：在 3 张真实助战夹具帧（`01_list.png` / `02_list.png` / `03_list.png`）上标定「返回」下方那排可选择的职阶筛选菱形按钮（**不是左上角「敌人的职阶倾向」，那是敌方职阶**）：中心 y=128，全部/剑/弓/枪/骑/术/杀/狂/EXTRA/合 依次为 x=92/160/228/295/362/430/498/565/633/700；`class_filter_point()` 把职阶名映射到点击点（额外职阶统一点 EXTRA 633,128，未知返回 None 不点）。
- **职阶推导**（`candidate_class()`）：优先用候选显式 `class_name`，其次由 `servant_ids` 查 ServantIndex（704700→Berserker / 504500→Caster，能区分同名不同职阶），只有从者名时仅唯一职阶才采信（「阿尔托莉雅·卡斯特」同名双职阶返回 None 不猜）。
- **接入选助战流程**（`agent/custom/select_support.py`）：主目标候选组确定后、开始扫列表前，先点对应职阶筛选按钮（`_apply_class_filter`，点后等 0.8s + 帧稳定 + 0.4s 刷新）；失败只告警不中止。任务级指定助战候选（从者 ID + 好友名）排在最前，切到正确职阶列表后先整列找「指定好友的指定从者」，找不到才走全局助战 / 职阶 / 客将 / 任意兜底。
- **滚动上限覆盖整列**：`_MAX_SCROLLS` 12→80、`_DEFAULT_MAX_TURNS` 同步 16+；配合「本屏条目全部见过」/空屏判到底自动提前结束。实机从主界面跑到助战页验证：日志出现「已按指定从者职阶切换助战筛选列表：Berserker（点职阶按钮 (565, 128)）」，狂阶列表完整扫描 20 屏后判到底（此前只看 12 屏就转兜底）。注：该次扫描时第 2 条的「御主留言」被误读成好友名，导致目标好友被漏掉，已由 0.14.2 修正（见上节）。
- **测试**：新增 `tests/test_support_class_filter.py` 15 条（4 条按钮坐标 + 真实夹具落点校验、5 条 `candidate_class` 含同名双职阶/每日任务候选→Berserker、3 条 `_apply_class_filter` 点击顺序/未知职阶/点击失败、1 条滚动上限、2 条指定好友的指定从者匹配与装饰符号容错）；全量 **687 条通过（1 跳过）**；`tools/validate_pipeline.py --strict` 0/0；`run.py --headless --selftest` 退出码 0。
- **打包**：0.14.1 产物 640.6 MB（`interface` 5 个任务、版本 0.14.1），冻结态 `--headless --selftest` 6 项 OK、退出码 0。

### 2026-12-19 每日任务设置移到任务页右侧栏：副本选择 / 难度 / 运行次数 / 指定果实 / 指定助战（0.14.0）

- **为什么改**（用户提出）：①「刷每日任务」改名「每日任务」；② 在「每日任务」右侧栏新增副本类别选择（经验本 / 材料本 / 量子本）、副本选择（按类别筛选副本名）、副本难度（初级 / 中级 / 上级 / 超级 / 极级）；③ 新增任务运行次数（最低 1 次、最高 99 次），体力不够时自动吃指定果实（黄金果实 / 白银果实 / 青铜果实 / 赤铜果实）；④ 新增指定助战（参考「刷量子本」右侧栏的指定助战）；⑤ 设置里的每日任务删除。
- **任务改名**（`interface.json`）：「刷每日任务（按设置选副本与难度）」→「每日任务」（entry 仍为 `主线调度`，pipeline 节点名不变）；重写任务 description / features，顶部总体描述同步；「刷量子本」描述里对旧名的引用一并更新。
- **任务页右侧栏新增「每日任务设置」+「每日任务 · 指定助战」两张卡片**（`app/window.py::TaskPage`，只在单选「每日任务」时显示，其它任务 / 多选隐藏）：
  - **副本类别**：经验本 / 材料本 / 量子本；**副本选择**随类别重建——经验本：自动（当日开放）、搜集种火<骑·剑篇> / <术·弓篇> / <暗·枪篇> / <随机篇>；材料本：自动（当日轮换）+ 剑 / 枪 / 弓 / 骑 / 术 / 杀 / 狂之修炼场；量子本：打开宝物库之门；
  - **难度**：初级 / 中级 / 上级 / 超级 / 极级；**运行次数**：QSpinBox 1~99；**AP 不足吃**：黄金果实 / 白银果实 / 青铜果实 / 赤铜果实（默认黄金果实）；
  - **指定助战**（从者 / 礼装 / 好友，均可留空）：把原先只给「刷量子本」写的三控件抽成共用 `_SupportFields`（构造 / 读值 / 回填一套逻辑），量子本与每日任务各用一份；每日任务这份存 `config/daily.json` 的 `support_*` 字段（原有字段不变），刷量子本仍存 `config/task_support.json`；
  - 修改即自动保存 `config/daily.json`（无需保存按钮）；底部状态行显示完整预览（副本名 / 匹配关键词 / AP / 运行次数 / 果实 / 材料本轮换表留空提示）。
- **删除设置页「每日任务」Tab**：`SettingsPage` 只保留 常规 / 助战选择 / 战斗配置；删除 `DailyConfigPage` 类（约 10 KB）。新增测试断言设置页不再有「每日任务」Tab。
- **配置模型扩展**（`agent/flow/daily_config.py`）：新增 `QuestOption` / `QUEST_OPTIONS` / `quest_options()` / `normalize_quest()` / `quest_label()`；`DailyQuestConfig` 新增 `quest`（副本名，按类别校验回落该类别缺省）、`runs`（`normalize_runs` 夹到 1~99，非法回落 1）、`fruit`（四种果实，非法回落黄金果实）；`quest_keywords()` 追加副本名关键词（经验本用两个职阶字，不依赖「骑·剑篇 / 剑·骑篇」的写法与顺序；材料本选具体修炼场追加职阶字，自动项沿用 `TRAINING_GROUND_ROTATION`）；`schema_version` 1→2，旧 `daily.json` 缺字段平滑回落默认值；新增 `runs_for_entry()`（仅 `主线调度` 读配置次数，其它任务恒 1）。
- **补体力支持四种果实 + 多次使用**（`agent/flow/refill_ap.py`）：不再写死黄金果实行坐标，改为在行动力回复页用 OCR 读「果实名称列」ROI `(430,110,320,460)` 找指定果实名称（当前屏没有就向下滚，最多 4 屏；2026-12-19 用真实 OCR 模型对 `tests/fixtures/stamina/recover.png` 实测可读出 圣晶石 / 黄金果实 / 白银果实 及坐标），点该行名称框中心（x 固定 640，y=OCR 框中心；黄金果实行中心仍是标定的 (640,285)）；一次没补满（白银 +50% / 青铜 / 赤铜回复量更小）会继续吃到 AP ≥ 关卡消耗，最多 10 次，仍不足则失败；回复页找不到指定果实 fail-closed 不点决定。
- **运行次数执行**：`app/client.py::expand_task_queue()` 把每日任务按 runs 展开成「每日任务（第 i/N 次）」顺序队列项（每项仍跑同一 entry = 一轮完整流程：归位 → 进本 → 选关/补体力 → 助战 → 战斗 → 回主界面）；`MainWindow._start_task` 用任务页当前 runs 展开；`TaskWorker` 同一 entry 失败后，队列里后续重复项直接跳过（不会把失败任务连跑 99 遍），其它任务照常继续；headless `app/headless.py::_run_task` 同样按 `runs_for_entry` 循环执行、任一轮失败即停止。
- **选关动作**（`agent/custom/select_daily.py`）：`custom_action_param` 可额外覆盖 `quest` / `fruit`；按配置果实构造 `RefillAp` 并注入 `swipe` / `sleep`；日志与描述带副本名、运行次数、果实。
- **测试**：全量 **672 条通过（1 跳过）**（+21 条：`tests/test_refill_ap.py` 重写扩到 11 条——黄金/白银/青铜/赤铜、滚动找行、多次补到够、到上限失败、找不到果实 fail-closed、缺确认弹窗不点决定；`tests/test_daily_config.py` 新增副本目录/按类别回落/副本名关键词/描述/次数夹取/旧配置兼容/runs_for_entry/参数覆盖 quest & fruit 等；`tests/test_window.py` 用 `TestDailyTaskPanel` 替换旧 `DailyConfigPage` 3 条并新增设置页无每日任务 Tab、右侧栏显隐与默认值、按类别筛选副本、自动保存与回填、重复项失败跳过、队列展开）；`tools/validate_pipeline.py --strict` 0 error / 0 warning；`run.py --headless --selftest` 退出码 0。
- **打包**：0.14.0 产物 640.6 MB（`interface` 5 个任务、版本 0.14.0），冻结态 `--headless --selftest` 6 项 OK、退出码 0。

### 2026-12-19 代码审查与清理：注释 / 去重 / 删过期代码 / 体积排查（0.13.0）

- **为什么做**（用户提出 5 点）：① 核心功能代码补详细注释；② 审查结构、去重，考虑可扩展 / 安全 / 性能；③ 不影响功能地删掉过期无效代码；④ 查清项目为什么 24 GB；⑤ 列出可删除内容。
- **删除的过期 / 无效代码**（生产链路从未引用，或被新实现取代）：
  - `agent/flow/enter_quest.py`（330 行，旧的模板链「主界面→迦勒底之门→每日任务→助战页」，已被 `goto_daily` + `select_fixed_quest` 取代）+ `tests/test_enter_quest_scroll.py` + `test_battle.py::TestEnterDailyQuest`（其中「助战选择界面标记」模板测试移到 `TestSupportMarkerTemplate` 保留）；
  - `agent/flow/select_daily.py` 的「按 AP 自动挑可打难度」`SelectDailyQuest` / `SelectDailyResult` / `DailyRow` / `parse_rows` 等 370 行（0.8.0 起任务不再调用）；其中仍被共用的 ROI 与 `parse_ap` 收敛到新 `agent/flow/daily_roi.py`（新增 `read_ap` 合并原先两处一样的宽/窄 ROI 兜底逻辑），`tests/test_select_daily.py` 重写为 `tests/test_daily_roi.py`；
  - `agent/tasks/`（`daily.py` 147 行 + `__init__.py`：M1 的日常编排，引用的 pipeline 入口「登录调度 / 每日一抽 / 友情十连 / 种树 / 礼物盒整理」早已不存在）+ `tests/test_tasks.py`；
  - `agent/infra/{page,page_driver,timeouts,circuit_breaker}.py`（M3 主线推进脚手架：`Page` / `PageDriver` / `Timeouts` / `CircuitBreaker`，生产代码零引用；`Page` 里的 `BattlePhase` 还与 `agent/battle/perception.py` 重复）+ `tests/fake/{page_driver,stop_token}.py` + `test_safety.py::TestPageDriverFake` + `test_infra.py` 的 Page / Timeouts 用例；
  - `agent/battle/settle.py`（画面静止等待 `FrameFreezeSettler` / `ContextFreezeSettler`，ADR-013 已撤回、未接线）+ `test_battle.py::TestFreezeSettle`。
  - 合计删 13 个文件、约 2100 行（含旧测试），`agent/infra` 模块 13 → 9。
- **去重与结构化**（行为不变）：
  - **帧差**：三份 `_mean_abs_diff`（page_gate / select_fixed_quest / enter_quest）合并为 `agent/infra/imaging.py::mean_abs_diff(a, b, roi=None)` + `FRAME_DIFF_THRESHOLD`（唯一实现，支持只比 ROI；`page_gate.mean_abs_diff` / `FRAME_DIFF_MOVING` 保留为兼容导出，`goto_daily` / `select_support` 改直连 imaging）；
  - **原子写 JSON**：三份 `_atomic_write_json`（atlas_index / servant_index / resource_update）收敛到新 `agent/infra/fileio.py::atomic_write_json`；并把 5 个用户配置写盘（`runtime.json` / `daily.json` / `support.json` / `servant_skills.json` / `task_support.json`）都改成原子写（原来 `write_text` 写一半崩溃会留下半截 JSON，轻则配置回落默认、重则丢任务级助战指定）；
  - **资源包顺序**：`app/headless.py::_ordered_packs` 是 `app/client.py::ordered_resource_packs` 的拷贝 → headless 改为直接调用 client 的那份（规则只留一处）；
  - **助战词表**：`support_select.py` 三个 `load_*_vocabulary` 相同的读 JSON 逻辑收敛到 `_load_name_vocabulary(filename, path)`；
  - `RuntimeSettingsStore` 三个 `set_*` 改走统一的 `_update(**changes)`（`dataclasses.replace`，不再各自手抄三个字段）；
  - `app/window.py` 的 `_scroll_page` / `SettingsPage._scroll_tab` 合并为 `_make_scroll_area(page, object_name)`。
  - 扩展性 / 安全 / 性能：分层（infra 零框架 → flow 纯逻辑可离线测 → custom 胶水 → app）保持；安全侧统一原子写消除配置截断风险，危险模板 / 点击拦截与 fail-closed 未动；性能侧去重后的帧差仍是一次 numpy 运算（未增加截图 / OCR），旧模块的 import 被移除。
- **详细注释**：给 16 个核心功能文件补齐缺失的类 / 函数 docstring 与关键行内注释（`agent/custom/{goto_daily,page_recover,ensure_home,select_daily,select_fixed_quest,identify_formation,auto_battle}.py`、`agent/flow/{goto_daily,launch_game,refill_ap,task_support}.py`、`agent/device/{frame_source,controller}.py`、`app/{client,preview,gui}.py` 等，约 70 处 docstring）；新模块 `daily_roi.py` / `fileio.py` 自带完整说明；同步修掉 `00_common.json` 里 `日常-选择可用难度` 过时的 doc（还写着「各最多 8 屏」「agent/flow/select_daily.py」）。
- **存储体积排查（为什么 24 GB）**：实测 `G:\FGO_Auto\MAA_AUTO_FGO` 24.0 GB / 51 万文件，其中 **`dist/` 21.45 GB（占 ~90%，49 万文件）**——`dist/MAA_AUTO_FGO`（当前 0.63 GB）+ **38 份历史打包 `dist/prev-1 … prev-38`（≈20.8 GB，每份 ≈0.6 GB，其中 `prev-13` / `prev-18` 是当年残缺旧包）**；其次 `captures/` 1.41 GB（实机截图 / 探针，gitignored）、`.git/` 0.42 GB（资产历史 pack）、`.probe/` 0.37 GB（早期探针脚本 + 截图，gitignored）、`assets/` 0.22 GB（模板图片，需保留）、`tests/` 0.08 GB（夹具帧）、`build/` 0.02 GB（PyInstaller 缓存）、`data/` + `update/` 0.05 GB、空目录 `dist_063` / `dist_063b`。
- **清理执行结果（2026-12-19 追加，按清单已删）**：删除 `dist/prev-1 … prev-38`（38 份旧包 ≈20.8 GB，现 `dist/` 只保留当前 `dist/MAA_AUTO_FGO` 0.13.0）、`captures/`（1.41 GB，实机截图 / 探针采集）、`.probe/`（0.37 GB，早期探针脚本 + 截图）、`build/`（PyInstaller 缓存 15.7 MB）、空目录 `dist_063` / `dist_063b`；执行 `git gc --aggressive --prune=now` 把 `.git` 从 426.1 MB 压到 330.4 MB。项目总大小 **24.0 GB → 1.30 GB**（51 万 → 2.74 万文件；现构成：`dist` 640.4 MB、`.git` 330.4 MB、`assets` 221.4 MB、`tests` 81.4 MB、`data` 41.6 MB、`update` 14.1 MB）。保留未动：`assets/`、`data/`、`update/`、`tests/fixtures/`、`.git/`，以及可选模板 `chaldea_gate/daily_completed_zh.png`（仅几 KB，且热更快照 `update/` 里仍有引用，删它要同步改两份 templates.json 与快照清单，留着无影响）。
- **清理后暴露的测试依赖修复**：删掉 `captures/` 与 `.probe/` 后全量单测从 651 条变 645 条 + 20 条 ERROR——此前「测试只读 `tests/fixtures`」的判断有误，`tests/test_vision.py` 与 `tests/test_formation.py` 里有 20 条用例直接读工作目录被 gitignore 的 `captures/20261108-161000/{home,formation,daily,battle_card,battle_skill,quest_gate_scrolled}.png` 与 `.probe/detail_1280.png`。这两个目录不入库、删除不可恢复，处理方式：① `home` / `battle_card` / `battle_skill` 改用入库的 `tests/fixtures/captures/20261108-161000/` 同名帧；② `formation` / `daily` / `quest_gate_scrolled` 换用入库真实夹具帧（`formation/06_user_team.png`、`daily/01_mid_done.png`、`enter-quest/01_gate_page.png`），`test_known_scores_match_manifest` 的 `(模板, 帧, 阈值)` 表同步指向夹具相对路径并补 `chaldea_gate/scene_gate_title.png` 一条，`test_formation.py` 的 6 格职阶期望改为该帧实测的 `FORMATION_CLASSES`；③ 详情页立绘帧新增 `tests/fake/servant_frame.py::synthetic_detail_canvas()`，用立绘库 `ServantStatus/4000100/status_servant_1.png` 按实测几何（200×200 贴在 (525,255)，底色 28）合成 1280×720 画面，供 `test_margin_is_meaningful` 与 `TestCandidateConstraint` 使用，断言与阈值（score ≥0.85、margin ≥0.30、margin 约束后 0.66→0.77）保持不变。全量恢复 **651 条通过（1 跳过）**。
- **测试**：全量 **651 条通过（1 跳过）**（旧 685 − 删除的 44 条旧流程 / 旧脚手架用例 + 新增 10 条：`test_fileio.py` 5 条原子写 JSON & 帧差 ROI，`test_daily_roi.py` 5 条 parse_ap / read_ap / 选关接线）；`validate_pipeline.py --strict` 0 error / 0 warning；`run.py --headless --selftest` 6 项 OK；清理后重跑打包产物 `dist/MAA_AUTO_FGO/MAA_AUTO_FGO.exe --headless --selftest` 退出码 0。
- **打包**：0.13.0 产物 640.4 MB（`interface` 5 个任务，pipeline 9 个文件，`interface.json` / `agent/version.py` 版本 0.13.0），冻结态 `--headless --selftest` 6 项 OK、退出码 0；所有历史 `dist/prev-*` 旧包已随本次清理删除（当前 `dist/` 仅保留 0.13.0）。

### 2026-12-19 任务页 UI 优化：任务名列表 / 功能介绍弹窗 / 区服移到设置（0.12.0）

- **为什么改**（用户提出 4 点）：① 可用任务列表每一项都挂着几百字的功能简述，列表又长又难扫；② ③ 功能简述应放到任务右侧栏的一个「功能介绍」按钮里、点击后在中央弹窗显示，并按功能要点逐条罗列而不是一整段文字；④ 右侧栏的「区服资源」选择不该按任务区分，挪到设置里统一管理。
- **可用任务列表只显示任务名**（`app/window.py::TaskPage.load`）：`item.setText(task.label)`，去掉原来的 `\n{description}`，列表项行高 112 → 44；右侧栏不再铺 `description`——单任务时提示行隐藏，只有「未选择」（操作提示）和「多选」（`将按列表顺序依次执行：1. … 2. …`）时显示。
- **右侧栏「功能介绍」按钮 + 中央弹窗**（`TaskPage._feature_blocks` / `_open_features`，新 `TaskFeaturesDialog`）：标题行右侧一个 `flat` 样式按钮（只在选中 ≥1 个任务时显示），点击后弹 `TaskFeaturesDialog`（模态、按父窗口居中 `popup()`）：每条功能要点一行「• + 可换行文本」（文本可选中），要点多时弹窗内滚动（最高 430px）；多选时按队列顺序分块列出 `1. 任务名` / `2. 任务名` 小标题，底部「关闭」按钮。QSS 增 `#featureTitle` / `#featureBullet` / `#featurePoint`。
- **功能要点数据**（`interface.json` 每个 task 新增 `features: [...]`；`app/client.py::TaskSpec.features` + `task_feature_points(task)`）：5 个任务共写 29 条要点（启动游戏 7、回主界面 2、刷每日任务 9、刷量子本 7、体力合成 4），按流程顺序排列，从原 description 提炼（含 0.11.0 的 goto_daily 路由、材料本轮换表留空、任务级指定助战优先 / 留空走全局等）；`load_tasks` 读 `features` 数组（去空项）；没有 `features` 的旧数据由 `task_feature_points` 按 `。；;换行` 拆句兜底，永远按条给、不会退回整段长文。
- **区服资源移到「设置 → 常规」**（`agent/infra/runtime_settings.py` 新 `region` 字段 + `set_region`、`SettingsPage` 新增「区服资源」卡片、`MainWindow._start_task` 改从 `SettingsPage.current_region()` 取）：`config/runtime.json` 新字段 `region`（`cn` 默认 / `jp` / `base`，非法值回落 `cn`），和好友申请、热更通道一样全任务共享；切换即存盘并 `region_changed` 信号；`TaskPage` 删除右侧栏区服下拉，`start_requested` 信号由 `(tasks, region)` 改为 `(tasks)`，运行页仍显示本次所用区服；任务页副标题注明「区服资源在『设置 → 常规』里统一选择」。
- **测试**：全量 **685 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。新增 12 条：`tests/test_window.py`（任务项只显示任务名且不含描述、功能按钮随选中显隐、功能介绍弹窗逐条 • 要点 + 可换行、多选按队列顺序分块、无 features 时按句拆分兜底、任务页无区服控件、设置页区服下拉保存 `runtime.json` 且不覆盖其它设置并触发信号）；`tests/test_client.py`（`features` 读取去空、`task_feature_points` 兜底、随包 interface.json 每个任务都有 ≥2 条要点）；`tests/test_runtime_settings.py`（region 默认 cn / 持久化不覆盖别的字段 / 非法值回落）。原 `TestTaskPage` 的 `start_requested` 断言改为单参数。
- **离屏 UI 截图**（`captures/daily-task-20261218/`，gitignored）：`ui_task_page_default.png`、`ui_task_page_qp.png`（任务列表 5 个单行任务项；右栏标题 + 功能介绍按钮、无区服下拉；刷量子本显示指定助战框）、`ui_features_single.png`（功能介绍弹窗 7 条要点逐条 • 罗列）、`ui_features_multi.png`（多选两块 + 滚动条）、`ui_settings_general.png`（设置 → 常规新增「区服资源」卡片）。
- **打包**：0.12.0 产物 640.4 MB（`interface` 5 个任务，pipeline 9 个文件，`interface.json` / `agent/version.py` 版本 0.12.0），冻结态 `--headless --selftest` 6 项 OK、退出码 0；上一版 0.11.0 旧包在 `dist/prev-37`（`dist/prev-36`=0.10.0，`dist/prev-35`=0.9.1）。

### 2026-12-19 进本导航 goto_daily：按页面识别结果路由 + 页面分类修正（0.11.0）

- **为什么做（Phase 2）**：0.10.0 的统一页面识别库先把「选关 / 助战 / 页面回退」接好了，但进本导航（主界面 → 迦勒底之门 → 每日任务列表）仍是只认单一模板的 MaaFW 节点链（`00_common` 一套 + `60_qp_quest` 复制一套，共 18 个节点）——中间被弹窗盖住、被点走一步或加载慢就只能等 20s 超时失败。Phase 2 换成一个「按页面识别结果路由」的 Custom Action：`goto_daily`（新 `agent/flow/goto_daily.py::GotoDaily` + `agent/custom/goto_daily.py::GotoDailyAction`，`agent/custom/ensure_home.py` 抽模块级 `run_ensure_home` 供复用，注册进 `agent/custom/__init__.py`）。每轮先 `PageRecognizer.recognize(frame)` 判当前页再决定下一步：`daily` 完成；`home` 点「迦勒底之门」页签（找不到就列表上滑归顶 ≤10 次）；`quest_gate` 找并点「每日任务」绿色横幅（本屏没有就下滚 ≤8 屏）；公告 / 居中弹窗 / 登录页 / 编队 / 助战等其它已知页 → 调 `ensure_home` 回主界面再路由；`battle_skill` / `battle_card` / `battle_result` / `battle_loot` → fail-closed 不碰；认不出 → 先等（全程不点击），连续 `max_unknown`=20 帧（约 25s；实机见过点开每日任务后十几秒的慢加载静止帧）仍认不出 → fail-closed 失败。点击目标模板 / ROI / 滑动参数与原模板节点一致。
- **pipeline 改造**：`00_common.json` 删 10 个旧节点（进入迦勒底之门 / 点击 / 回顶部 / 已到达、日常-进入每日任务 / 就绪、日常-查找每日任务、日常-点击每日任务、日常-向下滚动、日常-每日任务-已进入）；`05_main.json` 变 3 节点：`主线-确保主界面 → 主线-进入每日任务`（Custom goto_daily，post_delay 800，on_error 页面回退）`→ 日常-选择可用难度`；`60_qp_quest.json` 删 8 个旧节点，变 `量子本-归位 → 量子本-确认主界面 → 量子本-进入每日任务`（goto_daily，on_error 页面回退）`→ 量子本-选关卡`，`量子本-归位` 也补 `on_error`；`50_stamina.json` 给 10 个导航节点（归位 / 确认主界面 / 打开行动力回复 / 确认回复页 / 点击兑换树苗 / 确认兑换页 / 拖到最大 / 点击交换 / 关闭完成 / 关闭回复页）补 `on_error: ["页面回退"]`（「确认完成」与「收尾归位」不加：AP 不足 / 树苗为 0 属正常快失败）。
- **页面分类两处修正**：
  - `battle_result`（55）/ `battle_loot`（56）排到 `support_select`（65）之前（`agent/vision/pages.py`）：战后「是否向提供支援的玩家发送好友申请？」弹窗一帧同时命中 `battle/friend_request_zh.png` 1.000 与 `support/label_servant.png` 0.998，旧优先级把它归成助战页；`return-home/07_friend_request.png` 现归 battle_result，真正助战页不命中 battle_result；`return-home/04_quest_list.png` 归 daily（本就是每日任务列表标题 + 主菜单条，非模糊）。
  - `daily_quest_list` 白名单去掉 `chaldea_gate/daily_close_zh.png`（`assets/safety/whitelist.json`）：左上角带菱形图标的「关闭」在「迦勒底之门」页是同一个按钮——2026-12-19 16:22 实机探针里，迦勒底之门一帧同中 quest_gate 与 daily，daily 分数略高抢到判定，goto_daily 把迦勒底之门当成了每日任务列表提前收工。daily 的锚点改回正式 page_anchor `chaldea_gate/scene_daily_title.png`（右上「每日任务」标题）+ 难度行「中级」。
- **测试**：全量 **673 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。新增 `tests/test_goto_daily.py` 18 条（home→页签→quest_gate→入口→daily 主路径；已在 daily 0 点击；页签缺失上滑归顶、入口缺失下滚；下滚到上限 / 步数耗尽 / 归位失败；四个战斗结算页 fail-closed 不点击；静止认不出先等满预算再 fail-closed；在动认不出等待后继续；Custom Action 胶水成功 / 失败 / 异常；pipeline 接线两处 goto_daily + 18 个旧节点已删 + 10 个体力节点 on_error + 注册）；`tests/test_pages.py` 10 → 12 条（好友申请弹窗优先于「从者」标签且前提成立、助战页不命中 battle_result、迦勒底之门不命中 daily、去掉关闭按钮锚点后三张 daily 夹具仍归 daily）；`tests/test_main_chain.py` / `tests/test_select_daily.py` 改看 `主线-进入每日任务`。
- **实机（2026-12-19 16:22–16:37，MuMu 12 实例 2）**：① 16:22 探针 `captures/daily-task-20261218/probe_goto_daily.py`（override `量子本-调度.next=[量子本-进入每日任务]`、`量子本-进入每日任务.next=[]`，到每日任务列表即收工不耗 AP）第一次 3 步就到「daily」——实为 `daily_close_zh.png` 在迦勒底之门页抢判定的 bug（见上）；修 whitelist 后 16:25 复测：`quest_gate → 点「每日任务」入口 @ (1007,230) → 已到每日任务列表（chaldea_gate/scene_daily_title.png）`（probe_goto_daily2.log）。② 16:25–16:27 三次从主界面跑：先是「认不出静止即 fail」在转场里提前退出（靠 `页面回退 1/2` → `ensure_home` → 重走成功，probe_goto_daily3.log），随后又遇到点开每日任务后 ~13s 的慢加载静止帧把 10 帧预算耗光（probe_goto_daily4.log / probe_goto_daily5.log）→ 策略改为「认不出先等（不点击），预算 20 帧」，16:32 探针一次走通：home → 页签 @ (832,226) → 入口 @ (1007,237) → 13 帧 unknown → `[16] 已到每日任务列表` → `PROBE_GOTO_DAILY_OK`（probe_goto_daily6.log）。③ 16:33:15–16:37:15 完整 `run.py --headless --task 量子本-调度` 退出码 0（约 240s）：归位 `daily_close ×2` → goto_daily 3 步到每日任务列表 → `页面校验通过：页面符合预期（daily ∈ daily）` → 选中「打开宝物库之门极级」@ (865,220)（AP=74；任务级指定助战=摩根 本次未在助战列表找到，兜底选 Caster 达芬奇（凯峰））→ `support_select` 校验通过 → 编队 → 4 回合 157.5s → 结算回主界面，`任务 量子本-调度: 成功`（run_qp_0110.log）。
- **打包**：0.11.0 产物 640.4 MB（`interface` 5 个任务，pipeline 9 个文件，`interface.json` / `agent/version.py` 版本 0.11.0），冻结态 `--headless --selftest` 6 项 OK、退出码 0；上一版 0.10.0 旧包在 `dist/prev-36`（`dist/prev-35`=0.9.1，`dist/prev-34`=0.9.0）。

### 2026-12-19 统一页面识别库与页面校验自动回退（0.10.0）

- **为什么做**（用户提出）：以前没有一个地方统一回答「现在在哪一页」——`ensure_home` / `select_daily_quest` / `select_fixed_quest` / `select_support` / `auto_battle` 各自只匹配自己关心的模板、默认自己就停在预期页面上；用户手动点走一步、游戏卡顿一下或延迟弹个弹窗，那一步就只能等超时失败、任务中断。现在把页面识别收成一个库，导航步骤入口「先认页 → 页面对得上就继续，对不上就回主界面从任务起点重来」。
- **统一页面识别库**（新 `agent/vision/pages.py`：`PageRecognizer` / `PageResult` / `PageHit`）：页面 → 锚点模板映射**只有一份来源**——`templates.json` 里 role ∈ {page_anchor, page_indicator, phase_indicator} 的 `host` + `assets/safety/whitelist.json` 的补页（复用 `guard.build_whitelist`），别名合并成规范页名（`home_alt`→`home`、`daily_quest_list`→`daily`、`chaldea_gate` / `quest_gate_scrolled`→`quest_gate`、`login_announcement`→`announcement`）。`recognize(frame)` 返回最可能的页面 + 命中模板 / 分数 / 框 + 全部候选；多页同时命中按 `PAGE_PRIORITY` 取（**盖在别的页面上的弹窗优先**：体力弹窗 > 居中弹窗 > 公告 / 网页弹窗 > 登录页 > 主界面 > 导航页 > 战斗 / 结算）。阈值用模板自己标定的值（未标定的模板不参与），另加一条判定覆盖 `login/请点击游戏界面.png` → 0.95（结算页也有它的 0.92~0.93 第二次命中；实测蓝色从者信息页 0.99+ → login_splash，结算页由 `battle/scene_result.png` 认作 battle_result）。全量 54 张夹具实测：主界面 / 新旧两版公告 / 迦勒底之门 / 每日任务 / 助战 / 编队 / 战斗 / 结算 / 居中弹窗 / 标题页 / 从者信息页 均正确（`test_pages.py` 锁了其中 24 帧）；已知模糊：战后「关卡列表」与「好友申请」页会落到 daily / support_select（无专属锚点）。`context.get_pages()` 单例（热更清缓存）。
- **页面校验门**（新 `agent/flow/page_gate.py` + `agent/custom/page_gate.py::enter_page`）：`check_page` 三种结论——命中预期页 `pass`；命中别的已知页 `recover`；认不出时画面在动（转场 / 加载）→ 等（默认最多 6s），静止还认不出 → `blocked`（fail-closed，不点也不回退）。预期集合：选关（`select_daily_quest` / `select_fixed_quest`）= `daily`；`select_support` = `support_select`；另备 `EXPECT_FORMATION`。`enter_page(...)` 在 `pass` 时返回 None 继续原逻辑；否则写标记（`context.set_page_gate`）并返回 False。
- **自动回退重来**（新 `agent/custom/page_recover.py::PageRecoverAction` + `00_common.json` 节点「页面回退」）：三个导航节点（`日常-选择可用难度` / `量子本-选关卡` / `助战-选择`）加 `on_error: ["页面回退"]`——动作失败、或它的 next 等到超时，引擎就进「页面回退」：按任务入口查 `TASK_RESTART_NODE`（主线调度→主线-确保主界面、量子本-调度→量子本-归位、日常调度→日常-归位、体力合成→体力合成-归位、启动游戏→启动游戏-归位），用 `context.override_next("页面回退", [重来节点])` 动态改道 → `ensure_home` 回主界面 → 重新走一遍任务流程。同一任务一次运行最多自动回退 2 次（`context.bump_page_recover`；`app/headless.py` 与 `app/client.py` 每场任务开跑前 `clear_page_recover` / `clear_page_gate` 清零）；`blocked` 标记在时不回退（直接失败交人工）；override 失败也直接失败，不会空转。
- **测试**：全量 **651 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。新增 33 条：`tests/test_pages.py` 8 条（规范页名 / 别名、24 张真实夹具的页面分类、结算页不误认成 login_splash、弹窗优先于主界面、命中证据、空白帧→unknown）；`tests/test_page_gate.py` 25 条（`check_page` 的 pass / recover / 静止 blocked / 转场等待后 pass / 转场超时 blocked / 截图失败；`enter_page` 胶水的 pass / recover / blocked 标记；`PageRecoverAction` 的 override_next 指向重来节点、主线映射、blocked 不回退、次数上限、分任务计数、未登记入口、override 失败、`max_recover` 参数；三个导航动作被拦下时直接失败；pipeline 接线：页面回退节点 / 三处 on_error / 入口与重来节点存在 / interface 入口全覆盖 / custom_action 注册）。原 SelectDailyQuestAction / SelectFixedQuestAction 用例补 mock `enter_page`。
- **实机（2026-12-19 15:49，MuMu 12 实例 2）**：① 页面回退探针 `captures/daily-task-20261218/probe_page_recover.py`（override：`量子本-调度.next=[量子本-选关卡]` 让选关在主界面这一页直接跑、`量子本-确认主界面.next=[]` 走到确认主界面就收工不耗 AP）：日志 `页面校验未通过：当前页面 home 不在预期 daily` → `页面回退：任务 量子本-调度 第 1/2 次回主界面重新走流程（从「量子本-归位」重新开始）` → ensure_home `[1] 看到主界面，1.5s 后复核` `[2] 已在主界面` → 确认主界面 main_ui 命中 → 任务成功，`PROBE_PAGE_RECOVER_OK`（`probe_page_recover.log`）。② 正常链路全流程 `run.py --headless --task 量子本-调度` 退出码 0（15:49:46–15:54:03，约 257s）：`页面校验通过：页面符合预期（daily ∈ daily）`（select_fixed_quest）→ 选关「打开宝物库之门极级」@ (866,221)（AP 105，任务级指定助战=摩根 生效）→ `页面校验通过：页面符合预期（support_select ∈ support_select）`（select_support）→ 助战选到 Caster 达芬奇 → 编队识别 → 3 回合 149.5s → 结算回主界面，`任务 量子本-调度: 成功`（`run_qp_0100.log`）。
- **收尾说明**：上一轮 0.9.1 打包时因旧客户端占用留下的残缺 `dist/MAA_AUTO_FGO` 与 `dist_next/` 已清理（0.9.0 完整包在 `dist/prev-34`，0.9.1 在 `dist/prev-35`）。
- **打包**：0.10.0 产物 640.4 MB（`interface` 5 个任务，pipeline 9 个文件），冻结态 `--headless --selftest` 6 项 OK、退出码 0；上一版 0.9.1 旧包在 `dist/prev-35`。

### 2026-12-19 启动游戏：公告延迟弹出竞态修复与公告页标题锚点（0.9.1）

- **现场（2026-12-19 14:51 用户 GUI 跑「启动游戏」失败，卡在游戏公告页）**：根因**不是**认不出新公告内容——右上角「×」模板 `login/公告关闭.png` 在 12-18「终章开幕」公告页实测 0.9995（与 11-07「1亿下载」同布局，正文/轮播图不参与匹配）。实机日志（`logs/app-2026-12-19.log` + MaaFW 日志）显示：`EnsureHome` step 26 看到主界面就返回「已在主界面」（14:51:35.156），**约 0.5s 后游戏才把「游戏公告」弹出来**；pipeline 下一个节点「启动游戏-确认主界面」只认 `main_ui.png`（ROI 40,0,140,90，阈值 0.95），公告页上该模板只有 0.3065 → 连续 20s 全部 miss →「启动游戏-归位 next 未命中」超时，任务失败并停在公告页。
- **归位「主界面稳定确认」**（`agent/flow/ensure_home.py`）：看到主界面不再立刻收工——`confirm_main_frames=2` / `confirm_main_wait_s=1.5`，先记一行「看到主界面，1.5s 后复核（防登录后公告延迟弹出）」，隔 1.5s 再抓一帧；仍是主界面才返回成功，期间若弹出公告/弹窗（或任何非主界面画面）就继续按状态机处理（点 × 关闭等），之后重新确认；中途任何 click/unknown 都把计数清零。`build_ensure_home` 同步暴露这两个参数（默认 2 / 1.5s）。
- **公告页只认顶部「游戏公告」标题 + 关闭按钮**（按用户 2026-12-19 要求）：新增模板 `login/公告标题.png`（cn 包，184×44，取自 11-07 夹具 `login/01_announcement.png` 的标题文字紧裁；清单 role=`page_anchor`、host=`announcement`、ROI 480,0,320,70、阈值 0.9）。实测：11-07 夹具 1.0000、12-18 实机新公告 0.9992（命中框与 anchor 完全一致）；负样本 52 张夹具 ROI 内最高 0.1710（support/04_formation.png）、全帧最高 0.2858。`EnsureHome._decide` 标题命中 → 只在公告页找右上角关闭按钮（`login/公告关闭.png` / `login/弹窗关闭_网页.png`）点击；标题在但找不到 × → fail-closed 返回 unknown 不乱点；无标题的其他弹窗仍走原通用 × 分支。进 guard 白名单后 `announcement` 也成了已知页面（`build_whitelist` 自动并入）。
- **测试**：全量 **618 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning，`validate_templates.py` 已验证模板全部通过（`login/公告标题.png` 的 `announcement` 宿主页尚未进采集集，按规则 SKIP）。新增 6 条：`tests/test_main_chain.py` 3 条（主界面→公告延迟弹出→点 ×→复核通过 的竞态回归；只有标题没有 × 时 fail-closed 不点；真实帧回归 主界面→`login/07_announcement_20261219.png`→点 × @ (1241,32)→复核）；`tests/test_login_templates.py` 3 条（标题模板在新旧两版公告上 ≥0.95 且 × 同样命中；标题模板负样本 <0.6；公告页上 main_ui <0.6）。原 EnsureHome 用例适配复核语义（`_nav` 末帧重复返回，trace 步号 +1）。新夹具 `tests/fixtures/captures/login/07_announcement_20261219.png`（12-18 实机公告帧）。
- **实机（2026-12-19 15:05–15:06，MuMu 12 实例 2）**：`run.py --headless --task 启动游戏` 退出码 0（约 61s）：强杀 → 启动 → 归位 27 步：白加载未识别 ×13 → 从者信息页 splash → 标题页 ×5 → 黑加载 ×4 → `close_popup @ (1241,32)`（游戏公告页，标题+× 路径）→ `close_web_popup @ (1241,32)` → `[26] 看到主界面，1.5s 后复核` → `[27] 已在主界面` →「启动游戏-确认主界面」`main_ui.png` 0.9928 命中 → 任务成功（日志 `captures/daily-task-20261218/run_launch_20261219.log`）。结束后主界面复核 0.993。本次冷启动公告在到主界面之前就弹出、未复现「主界面后才弹」的时序，该竞态路径由单测（假帧 + 真实帧）覆盖。
- **打包**：0.9.1 产物 640.4 MB，冻结态 `--headless --selftest` 6 项 OK、退出码 0。⚠ 本次构建时用户仍开着 0.9.0 客户端（`dist\MAA_AUTO_FGO\MAA_AUTO_FGO.exe` 占用旧目录），脚本把旧目录挪去 `dist\prev-34` 时一半文件被锁、留在 `dist\MAA_AUTO_FGO` 的残缺副本不能直接用；0.9.0 完整旧包在 `dist\prev-34`，**0.9.1 产物在备用目录 `dist_next\MAA_AUTO_FGO`**。关掉客户端后可把 `dist_next\MAA_AUTO_FGO` 移回 `dist\MAA_AUTO_FGO`（并删掉残缺目录）。

### 2026-12-19 每日任务全列表遍历与刷量子本任务级指定助战（0.9.0）

- **为什么修**：2026-12-19 00:25 用户 GUI 运行「刷量子本」失败：周末每日任务列表同时开放多篇「每日替换 搜集种火」（`<骑·剑篇><术·弓篇><暗·枪篇><随机篇>` 等）+ 7 职阶修炼场（每个 5 档）+ 宝物库 5 档，共 22+ 屏；旧的 `SelectFixedQuest` 只下滚 1..8 屏（步长 280px，且 Custom Action 调用时没传 `sleep`，内部 `sleep` 是空函数、每滚一屏不等画面稳定）就报「当前列表没有找到关卡行：宝物库/极级」。
- **全列表遍历**（`agent/flow/select_fixed_quest.py`）：`DEFAULT_MAX_SCROLLS` 8 → 40；滑动改为 `SWIPE_DOWN=((1000,600),(1000,200))` / 反向 `SWIPE_UP=((1000,200),(1000,600))`（约 400px/次）；新增 `_list_diff(a, b, roi)` 只比较右侧列表 ROI 的帧差（帧太小回退整帧）判「到底 / 到顶」；Custom Action `agent/custom/select_fixed_quest.py` 给 builder 传 `sleep=time.sleep`（`select_daily` 早已传），每屏之间真的等画面稳定。仍然是逐屏 OCR 读关卡名称匹配关键词，不记固定点位——活动/额外开放关卡只会改变滚动位置。
- **刷量子本 · 任务级指定助战**：任务页「刷量子本」右侧详情栏新增「刷量子本 · 指定助战」框（从者下拉 / 礼装下拉 / 好友文本框，三项均可留空），只对「刷量子本（`量子本-调度`）」生效，存 `config/task_support.json`（新模块 `agent/flow/task_support.py`：`TaskSupportConfig` / `TaskSupportStore`，结构 `{"schema_version":1,"tasks":{"量子本-调度":{...}}}`，三项全空保存即删除该任务条目）。未指定时 `select_fixed_quest` 不写任务级提示 → 走设置页「助战选择」的全局助战；「刷每日任务」的任务级助战仍在设置页「每日任务」页（`config/daily.json`），两者互不覆盖（`agent/custom/context.py` 的提示函数更名为 `set_task_support_candidates` / `take_task_support_candidates` / `clear_task_support_candidates`，`select_fixed_quest` 开头先清残留、`select_support` 取走即清）。
- **同组候选一起主目标扫描**：`build_support_candidates` 生成 `指定从者+好友 带礼装 → 去掉礼装的同一条` 两条候选并都带 `"group": "指定助战"`；`SupportCandidate` 新增 `group` 字段，`agent/custom/select_support.py` 把与首选同组的严格候选合进 `primary_group` 一起滚完整列匹配（兜底仍逐级回退）。修的是 00:46 实机踩到的坑：礼装图像识别 fail-closed，带礼装的候选扫完 12 屏没命中后旧逻辑只在最后一屏找兜底，结果落到默认 Caster 条件选了别人挂的达芬奇；修复后带礼装认不出也能在任意一屏命中「去掉礼装」的降级条件（从者+好友）。全局 `SupportConfig.candidate_dicts` 的带礼装/去礼装对也加了同样的同组标记。
- **测试**：新增/更新 —— `tests/test_task_support.py`（新，10 条：空配置/单项/全项候选链与 `group` 标记、归一化、store 多任务往返/清空/坏文件、`SelectFixedQuestAction` 读 `task_key` + 传 `sleep` + 提示 set/空/无 `task_key`、pipeline `task_key` 接线）；`tests/test_select_fixed_quest.py`（滑动坐标断言 + 13 屏长列表 12 次下滚命中的遍历测试）；`tests/test_window.py::TestTaskSupportBox`（仅刷量子本显示、保存/回填/清空）；`tests/test_daily_config.py`（候选 dict 期望加 `group`）。全量 **612 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.9.0。
- **实机（2026-12-19 00:46–01:0x，MuMu 12 实例 2）**：① `run.py --headless --task 量子本-调度`（临时写 `config/task_support.json` = 从者 莱昂纳多·达·芬奇 / 礼装 万华镜 / 好友 我绿方块呢）退出码 0、285.1s：日志「任务 量子本-调度 单独指定助战：…」→ 下滚 1..22 屏命中「打开宝物库之门极级」@ (866,554)（AP 107）→ 3 回合 149.3s → 回主界面（`captures/daily-task-20261218/run_qp2.log`）；这一轮暴露了上面「带礼装候选没命中后只在最后一屏兜底」选错人的问题，随后以同组扫描修复。② 修复后探针 `captures/daily-task-20261218/probe_qp_support.py`（`post_task("量子本-调度", {"助战-选择": {"next": []}})`，选完助战即停、不点「开始任务」不耗 AP）输出 `PROBE_SUPPORT_OK`；队伍确认页第 3 格为助战 骑兵 90 级 莱昂纳多·达·芬奇（`_slot3_crop.png`），返回后助战选择页高亮条目为「炒肉师傅看见了光明 / 我绿方块呢 / 从者 莱昂纳多·达·芬奇 / 宝具 超越边界的存在」（`99_formation_after_probe.png`、`_after_back.png`），确认命中任务级指定的好友与从者。探针未开启应用日志、未留下「选定助战…命中条件」行（以截图为准）。测试用 `config/task_support.json` 已删除，刷量子本当前走全局「助战选择」（摩根 · Berserker）；`config/daily.json` 保留 量子本 · 极级。
- **打包**：0.9.0 产物 640.4 MB（`interface` 5 个任务，pipeline 9 个文件），冻结态 `--headless --selftest` 6 项 OK、退出码 0；上一版 0.8.0 旧包在 `dist/prev-33`。

### 2026-12-18 每日任务副本类型/难度设置与指定助战（0.8.0）

- **每日任务设置**（设置页新增「每日任务」页；存 `config/daily.json`，`agent/flow/daily_config.py`）：副本类型 经验本（每日替换 搜集种火）/ 材料本（每日替换 修炼场）/ 量子本（打开宝物库之门）+ 难度 初级 / 中级 / 上级 / 超级 / 极级（AP 10/20/30/40/40）。默认 经验本 · 中级。另有三项可留空的「指定助战」：从者 / 礼装 / 好友名——留空走「助战选择」页全局设置；填了会插到候选链最前（`select_daily_quest` 选关成功后写入进程级提示，`select_support` 取走即清空，找不到仍逐级回退「去掉礼装 → 全局设置 → 客将 → 任意」；`select_fixed_quest` 开头也会清掉残留提示，避免串到量子本任务）。
- **按关卡名称识别，不记固定点位**：`日常-选择可用难度`（Custom `select_daily_quest`）改用 `SelectFixedQuest` 的 OCR 扫描引擎：按（副本关键字 + 难度；材料本填了轮换表时再加职阶字）匹配标题——经验本 `搜集种火`、材料本 `修炼场`、量子本 `宝物库`；当前屏没有就下滚、到底再回滚找（各最多 8 屏），命中后按 OCR 框算点击点；AP 不足先吃一次黄金果实（`RefillAp`）。活动/额外开放关卡只会改变列表滚动位置，不影响识别。旧的「按 AP 自动挑可打难度」`SelectDailyQuest` 保留但不再被任务调用。
- **材料本每日轮换表（暂时留空）**：`agent/flow/daily_config.py::TRAINING_GROUND_ROTATION` 是 `weekday(0=周一…6=周日) → 职阶字` 的字典，目前 `{}`（用户 2026-12-18：具体周几开启哪个职阶还需要记录，暂时留空）。留空时材料本只按「修炼场」+ 难度匹配当天开放的修炼场（当天列表只出现该职阶的 5 档）；逐日记录后填表即可追加职阶关键字校验：

| 周几 | 开放职阶（关卡标题里的字） |
|---|---|
| 周一 |  |
| 周二 |  |
| 周三 |  |
| 周四 |  |
| 周五 |  |
| 周六 |  |
| 周日 |  |

- **2026-12-18 实机核对（国服每日任务页 1280×720）**：列表顺序 经验本 → 材料本 → 量子本，每类 5 档共 15 行；标题：`每日替换 搜集种火<剑·骑篇> 初级…极级`（<剑·骑篇> 每日轮换）、`每日替换 术之修炼场 初级…极级`（当日只出现该职阶）、`打开宝物库之门 初级…极级`；AP 三类一致：初级 10 / 中级 20 / 上级 30 / 超级 40 / 极级 40。进入每日任务页时列表默认停在「上次执行」位置（需上下滚动找）。
- **顺手修复 `select_support` 短列表卡死**：助战列表比预期短时（实机好友只有 2 屏），首选职阶不在列表中、第 3 屏滚成空白后旧逻辑只会「重试」16 轮直到 18 轮超时，永远走不到客将/任意兜底；现在滚过首屏后读到空列表即判已穷尽并反向滑回取兜底候选。
- **测试**：新增 32 条（`test_daily_config.py` 29 条：默认值/归一化/持久化、三类关键词与 AP、轮换表留空与补全后追加职阶字、真实 OCR 行匹配、指定助战候选项（全空/单项/从者+礼装+好友降级/仅礼装）、上下文提示 set/take/clear、Custom Action 配置与覆盖、候选合并顺序、pipeline 与 interface 接线；`test_window.py` 3 条：每日任务设置页默认值/保存回填、三项空值保存与三项填写保存回填、设置页含「每日任务」标签）；全量 **600 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.8.0。
- **实机（2026-12-19 00:08）**：MuMu 12 实例 2（127.0.0.1:16448）`run.py --headless --task 主线调度`，设置 `config/daily.json` = 量子本 · 极级：退出码 0，整进程 223.6s；日志 `每日任务设置：量子本 · 极级（匹配含「宝物库」「极级」的行，AP 40）` → OCR 下滚 4 屏找到「打开宝物库之门极级」点 (865,597) → 助战滚到第 5 屏命中 Caster（好友 我绿方块呢 的 莱昂纳多·达芬奇）→ 助战填入第 3 格 → 自动战斗 3 回合（148.4s）→ 结算回主界面，`任务 主线调度: 成功`，结束 `main_ui` 0.993（日志 `captures/daily-task-20261218/run_daily_qp.log`）。此前 2026-12-18 23:58 用 材料本 · 初级 实机也正确 OCR 点中「每日替换 术之修炼场 初级」@ (887,172)（随后在助战页暴露出上面的短列表 bug 并已修）；经验本/材料本的完整战斗与「指定助战」实机命中尚未单独跑过（单测覆盖）。
- **打包**：0.8.0 产物 640.3 MB（`interface` 5 个任务，pipeline 9 个文件），冻结态 `--headless --selftest` 6 项 OK、退出码 0；上一版 0.7.0 旧包在 `dist/prev-32`。

### 2026-12-18 启动游戏任务（0.7.0）

- **新任务「启动游戏」**（`interface.json` entry → `启动游戏`，pipeline `70_launch.json` 4 个节点）：把 2026-12-17 实机验证过的冷启动流程固化成任务入口，可在 GUI 任务页选择 / 排在刷本任务前面，也可 `run.py --headless --task 启动游戏`。链路：`启动游戏` → `启动游戏-拉起`（Custom `launch_game`：先 `post_stop_app` force-stop `com.bilibili.fatego`，等 2s 再 `post_start_app`，再等 2s）→ `启动游戏-归位`（Custom `ensure_home`：白加载等待 → 从者信息页 → 标题页 → 公告/推荐弹窗/居中关闭按钮 → 终端）→ `启动游戏-确认主界面`（`main_ui.png` ROI `[40,0,140,90]` 阈值 0.95，DoNothing，终点）。
- **拉起逻辑** `agent/flow/launch_game.py`（`LaunchGame` / `LaunchGameResult` / `build_launch_game`）：`restart=True` 时先 stop 再 start（stop 失败/异常/未注入只记 trace，不阻断启动）；start 失败或异常 → 失败；包名为空 → 失败；等待走注入的 `sleep`，可离线单测。Custom Action `agent/custom/launch_game.py`（注册名 `launch_game`）通过 `agent/custom/context.py::app_control_adapters` 调 MaaFW 的 `post_start_app` / `post_stop_app`；`custom_action_param` 支持 `package`（默认 `com.bilibili.fatego`）、`restart`（pipeline 里默认 `true`；想「唤回前台」不冷启动就改成 `false`）、`wait_before_launch_s` / `wait_after_launch_s`。
- **测试**：新增 22 条（`test_launch_game.py`：启动成功/失败/异常、restart 先 stop 再 start、stop 失败/异常/无 stop_app 仍启动、空包名、零等待、参数解析、MaaFW 适配器、Custom Action 成功与失败、pipeline 4 节点接线、interface 声明、注册表、版本同步）；全量 **568 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.7.0。
- **实机（2026-12-18）**：MuMu 12 实例 2（127.0.0.1:16448）`run.py --headless --task 启动游戏` 一次通过，退出码 0，整进程 66.8s（任务本体 59.7s）：`强杀 com.bilibili.fatego：成功` → `已发送启动` → ensure_home 30 步 / 53.2s：白加载未识别 13 帧 → 从者信息页（`splash` @ (644,660)）→ 标题页 ×5（`title_center` @ (640,600)）→ 黑加载未识别 ×4 → 公告「×」→ 终端居中弹窗「关闭」×3 → 网页活动弹窗「×」→ 终端居中弹窗「关闭」→ 已在主界面；日志 `任务 启动游戏: 成功`，结束复核 `main_ui` 0.993、终端画面干净（日志归档 `captures/launch-task-20261218/run_launch_task.log`）。`restart=false` 的「唤回前台」分支只有单测覆盖，未单独实机。
- **打包**：0.7.0 产物 631.2 MB（`interface` 5 个任务，pipeline 9 个文件），冻结态 `--headless --selftest` 6 项 OK、退出码 0；上一版 0.6.9 旧包在 `dist/prev-31`。

### 2026-12-17 刷量子本固定流程与指定礼装（0.6.9）

- **新任务「刷量子本」**（`interface.json` entry → `量子本-调度`，pipeline `60_qp_quest.json`）：固定打每日任务「打开宝物库之门 极级」（AP 40、术阶敌人），不依赖自动选难度。链路：归位（`ensure_home`）→ 确认主界面 → 进迦勒底之门（列表可能已滚走，先回顶部再找，最多 8 次）→ 点每日任务 → `量子本-选关卡`（Custom `select_fixed_quest`）→ `助战-选择`（用户偏好：从者/礼装/好友名）→ `战斗-识别出战从者` → 开始任务 → 战斗 → 收尾回主界面。没有复用 00_common 的「日常-每日任务-已进入」，是因为它的 next 硬接自动选难度节点。
- **固定关卡选择器** `agent/flow/select_fixed_quest.py`（Custom Action `select_fixed_quest`，参数 `keywords` 默认 `["宝物库", "极级"]`、`ap_cost` 40）：先 OCR 读行动力（同 `select_daily` 的 ROI/解析）→ AP 不足先走 `RefillAp`（黄金果实，不碰圣晶石）→ OCR 读右侧列表找同时含全部关键词的行（整行一段，或竖直相邻 ≤40px 的两段拼接），点标题下方（落在整行可点区）；当前屏没有就下滚一屏，滚到底（帧不变）再反向滚回上方找，各最多 8 屏。读不到 AP 不补体力直接找关；OCR 异常 / 找不到关卡一律不点（fail-closed）。
- **支援位设置新增「指定礼装」**：`SupportConfig` 加 `ce` / `ce_ids`；设置页「助战选择」在「指定从者」与「好友名」之间新增可搜索礼装下拉（chaldea 图鉴 2757 件，按稀有度降序），保存时记录名字与图鉴 ID（例：万华镜 `9400340`）。候选链：从者+礼装+好友名 → 去掉礼装条件（从者/好友名）→ 职阶 → 客将 → 任意；不配礼装时链与旧版完全一致。
- **助战条目礼装识别（有则认、认不出就降级）**：`support_select.identify_support_ce` 用助战条目左侧卡片底部礼装缩略条的几何（`OFFSET_SERVANT_CE`，相对「从者」标签行 +25px）查 `CraftEssenceLibrary`。⚠ 助战页礼装条与编队页 `EquipFaces` 不是同一套素材，实测最高分只有 0.65~0.69 且互相矛盾（目视核对全是误判），因此门槛定在 `0.80 / margin 0.06`（fail-closed）：认不出来时条目 `ce_ids` 为空，带礼装条件的候选不命中，由设置页候选链里的去礼装降级级兜住，不会卡死任务。要在助战页可靠认礼装，需新素材索引或另找详情入口采素材。
- **测试**：新增 29 条（`test_select_fixed_quest.py` 21 条：单段命中 / 两段拼接 / 列表列过滤 / AP 足够直接点 / AP 不足补体力后点 / 补体力失败不点 / 读不到 AP 不补 / 下滚找到 / 到底回滚 / OCR 异常不点 + 参数解析 + pipeline 与 interface 接线；`test_support_config.py` 4 条礼装持久化与候选链；`test_battle.py` 3 条礼装匹配与门槛；`test_window.py` 1 条礼装下拉保存回填）；全量 **546 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.6.9。
- **实机（2026-12-17）**：MuMu 12 实例 2 上 `run.py --headless --task 量子本-调度` 一次通过：主界面 → 迦勒底之门 → 每日任务 → `select_fixed_quest` 读 AP=54（≥40，未补体力）点中「打开宝物库之门 极级」@ (866,221) → `select_support` 按默认配置（Caster / 不限来源）选中好友「我绿方块呢」的阿尔托莉雅·卡斯特（第 3 格助战位）→ 编队识别 → 开始任务 → 自动战斗 3 回合（167s）→ 收尾回主界面，日志 `任务 量子本-调度: 成功`；终端复核 `main_ui` 0.993，AP 54 → 15。
- **仍待实机**：AP < 40 时的黄金果实补体力分支、指定从者/指定礼装/好友名的实际命中（`config/support.json` 目前为默认值）、找不到关卡时的失败路径；手操截图里的两次「全指令」未纳入自动流程。
- **打包**：0.6.9 产物 640.5 MB（`interface` 4 个任务），冻结态 `--headless --selftest` 6 项 OK、退出码 0。

### 2026-12-17 冷启动实机验证与终端居中弹窗归位（0.6.8）

- **实机冷启动**：MuMu 12 实例 2（127.0.0.1:16448）上 `stop_app` → `start_app` `com.bilibili.fatego` → EnsureHome（带守卫）→ 终端：26 步 / 44.4s 到主界面（白加载 13 帧未识别 → 蓝色从者信息页 → 标题页 ×5 → 黑加载 ×4 → 公告「×」→ 网页活动弹窗「×」→ 已在主界面），全程无软停/硬停、无盲点。从用户已停在的从者信息页起跑的第一遍也 22.3s 到终端。
- **实机发现缺口**：第一遍到终端时弹出「连续登录奖励」盖在画面上，但左上「通知」仍露在弹窗外 → `main_ui.png` 仍命中 0.993，旧版 `EnsureHome` 直接判「已在主界面」，弹窗留给后续任务。实机连续关掉 4 层（连续登录奖励 → 开幕纪念登录奖励 → 风暴罐上限提示 → 网页活动弹窗）才干净。
- **修法**：新增模板 `login/弹窗关闭_底部.png`（cn 包，268×66，ROI `[470,510,340,120]`，阈值 0.95）只认底部中央 (639,565) 的白色胶囊「关闭」按钮；5 个弹窗变体（连续登录 / 世界 1 亿下载纪念 SP / 冠位戴冠战开幕纪念 / 特别每日替换 / 风暴罐上限提示）实测 0.9999~1.0000，fixtures 噪声 ≤0.4607（助战页「职阶相性」帮助弹窗的同款按钮 0.9348，低于阈值）。`EnsureHome._decide` 在体力弹窗之后、`main_ui` 之前判它（`center_popup_close`），关掉一层下一轮继续判；`whitelist.json` 新增 `center_popup` 页（守卫报 page=center_popup 1.000）；`10_login.json` 补 `登录-关居中弹窗` 节点并排在 `登录-已到主界面` 之前。
- **复验**：同设备从弹窗画面再跑 EnsureHome：6 步 / 9.5s（3 层居中弹窗 → 网页弹窗 → 居中弹窗 → 已在主界面），最终停在干净终端；再从 force-stop 全流程跑一次：26 步 / 44.4s 到干净终端。
- **测试**：新增 5 条（居中弹窗压过 main_ui、真实帧回归、2 个弹窗变体命中、4 个负样本、`main_ui` 在弹窗后面仍命中的前提锁定）+ 中文模板落 cn 包清单；全量 **517 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.6.8。
- **打包**：0.6.8 产物 631.2 MB，冻结态 `--headless --selftest` 6 项 OK、退出码 0；上一版 0.6.7 旧包在 `dist/prev-28`。
- **待实机**：软停/硬停路径仍未在真机上触发过；每日三个子任务导航、敌方感知等未完成项同前。

### 2026-12-13 软停继续与队列暂停（0.6.7）

- **两档停止信息能走到 GUI**：Custom Action 只能返回 True/False，`SoftStop` 穿透只会让界面看到「任务失败」。现在 `EnsureHomeResult` 带上 `stop_kind`（`hard`/`soft`）与截图路径，写进进程级 `agent.custom.context.stop_info`，`AutomationRunner` 任务结束后读成 `last_stop`。
- **软停暂停整条队列**：`TaskWorker` 收到软停立刻结束队列（不跑后面的任务——画面还停在未知页，接着跑只会更糟），把停止的任务与剩余任务一起交给界面。硬停不保留任何可继续状态。
- **运行页「继续」**：软停时显示黄色横幅（原因 + 截图路径）和「继续」按钮，状态改为「已暂停」；点继续后重跑**剩余队列**（从停下的那个任务算起），新任务仍从归位开始，等于重新感知当前画面，而不是从挂起的代码行往下跑。硬停只显示横幅、不给按钮，状态「已硬停」，必须人工处理后重新开始。
- **开跑前硬停也能显示**：预检命中危险模板时同样写 `last_stop`，界面不会再把它当普通失败。
- **测试**：新增 8 条（归位软停 `stop_kind`、停止信息单例、Runner 读取/清理与预检硬停、队列软停即停、运行页两档按钮与状态）；全量 **512 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.6.7。
- **打包**：0.6.7 产物 640.5 MB，冻结态 `--headless --selftest` 6 项 OK、退出码 0；构建前的 0.6.6 旧包备份到 `dist/prev-27`。
- **待实机**：软停路径还没在真机上触发过。验证方法：进一个未入库的活动弹窗（或手动断网点掉重连弹窗以外的页面），等 40s 看是否停在「已暂停」并落截图；处理画面后点「继续」，确认重跑的队列从停下那个任务开始。

### 2026-12-13 安全停止两档（0.6.6）

- **判定器**：新增 `agent/safety/guard.py`，判定顺序写死为「硬停 → 白名单 → 软停」。硬停读 `assets/safety/forbidden.json`（危险模板 0.90 高召回，pending 也拦）；白名单命中即正常；两者都不是则累计「未识别」时长，超过阈值抛软停并落截图。顺序不能反的理由写在 ADR-003：付费弹窗盖在主界面上时，左上角「通知」仍可见，先判白名单会把付费按钮当成「页面正常」。
- **白名单不手抄第二份**：`assets/safety/whitelist.json` 只补「只有点击目标、没有页面锚点」的页面；`templates.json` 里 role 为 page_anchor / page_indicator / phase_indicator 的模板按 host 自动并入。**通用「返回」不作为页面证据**——`back_zh.png` 在助战页、终章地图、队伍确认页都是 1.000，用它当锚点会把三个页面标成同一个名字。
- **补两个页面锚点**（都是从实机帧裁的）：`formation/title_team_zh.png`（队伍编制页，可拖动支援位那一页；正 1.000 / 噪声 0.643）、`map/title_ordeal_call.png`（终章 Ordeal Call 地图；正 1.000 / 噪声 0.521）。此前这两页在守卫眼里是「未识别」，正常编队或看地图超过 40s 就会误软停。
- **归位不吞异常也不穿透**：`EnsureHome.run` 接入守卫，把两档收敛成 `EnsureHomeResult(False, reason, trace)`；trace 区分「画面未识别」和「守卫认得这一页但导航没有对应动作」，后者是导航缺口，不是识别问题。归位软停阈值单独放宽到 40s（冷启动白加载页实测 20~25s）。
- **开跑前一帧硬停预检**：`AutomationRunner.preflight()` 放在所有任务共同入口（`post_task` 之前），命中危险模板直接拒绝启动并回传明确文案；截图或模板库异常时放过，不让安全自检自身故障把用户挡在门外。
- **修掉热更清单的替换语义**：`TemplateLibrary` 新增 `overlay_manifest`，热更 `templates.json` 改成**叠加**层。原来整体替换会让随包新增的模板对老用户永久不可见（加锚点时当场踩到：库只认 55 条，新条目静默消失）。
- **白名单可体检**：新增 `tools/safety_report.py`，拿历史截图跑判定。2026-12-13 对 51 张：**50 张认作已知页面、1 张未识别**（1320×743 缩放帧，模板只认 1280×720 原尺寸）。
- **测试**：新增 `tests/test_safety_guard.py` 13 条（判定顺序、未识别计时与截图、resume 重开计时、真实截图的页面归属、白名单路径完整性、归位收敛、开跑前预检、热更清单叠加）；全量 **504 条通过（1 跳过：缺付费弹窗截图）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.6.6。
- **打包**：0.6.6 产物 640.5 MB，冻结态 `--headless --selftest` 6 项 OK、退出码 0；构建前的 0.6.5 旧包自动备份到 `dist/prev-26`。
- **未完成**：GUI 的软停「继续」按钮（当前软停直接结束任务，只回传原因与截图路径）；战败弹窗/商店页的独立硬停判据；AP 数值异常与状态循环的软停判据。

### 2026-12-13 战斗换人动作（0.6.5）

- **换人从「未实现」到可执行**：`agent/battle/executor.py` 新增 `order_change()`，完整链路为「点御主技能菜单 → 点换人服 3 号技能 → 点首发成员 → 点候补成员 → 点决定」，替换原先直接抛 `NotImplementedError` 的占位。
- **换人坐标**：`agent/battle/coords.py` 新增 `ORDER_CHANGE_MEMBER`（1~6 六格）、`ORDER_CHANGE_CONFIRM_BTN` 与 `ORDER_CHANGE_SKILL_INDEX=3`。坐标参考 MaaFgo 同分辨率标定，本机尚未逐点实机复核，首次跑换人方案时需人工看一遍落点。
- **动作节奏**：开面板 0.45s、换人界面 1.2s、选人 0.45s、决定 0.8s；已接 `settle` 的路径优先等画面静止，避免慢模拟器上点空。换人动作自带开面板，方案里不要再单独写 `master_skill index=3`。
- **方案加载校验**：`plan.py` 在加载期拒绝三类换人方案——`from` 不在首发 1~3、`to` 不在候补 4~6、`mystic_code` 不是换人服（`battle_suit`/20/210/440）。不在加载期拦住的话，非换人服会把 3 号技能放成别的效果，后续点击全落在战斗画面上。
- **测试**：新增执行层 3 条（完整点击序列、非法槽位、`execute` 记录）与方案层 3 条（非法槽位、合法换人、非换人服拒绝）；全量 **491 条通过（0 跳过）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.6.5。
- **打包**：0.6.5 产物 640.4 MB，冻结态 `--headless --selftest` 6 项 OK、退出码 0；`dist/MAA_AUTO_FGO` 已替换，构建前的 0.6.4 旧包自动备份到 `dist/prev-25`。
- **待实机**：换人界面坐标与「决定」按钮落点尚未在本项目设备上逐点验证；首次实机建议用低难度本、编队 3 首发 + 3 候补，观察日志里的 `order_change@x->y` 与游戏内换人结果是否一致。

### 2026-12-13 热更自动发布与数据管线自动化（0.6.4）

- **自动发布**：新增 `.github/workflows/publish-update.yml`，每天 04:17 UTC（北京时间 12:17）从 `chaldea-center/chaldea-data` 拉取最新 `dist`，重建从者索引、图鉴索引和礼装卡面索引，生成 `stable` / `canary` 两份 manifest，推到 `update` 分支；客户端从 `raw.githubusercontent.com/Siryca/MAA_AUTO_FGO/update/...` 和 jsDelivr 读取。`workflow_dispatch` 可手动指定 stable 灰度比例与发布说明。仓库必须保持公开，raw/jsDelivr 才能被客户端匿名拉取；当前仓库已设为 public。
- **灰度通道**：manifest 新增 `rollout` / `rollout_salt`。`canary` 固定 100%，供主动尝鲜；`stable` 默认 20%（可调 0~100）。客户端用本机 `hot/install_id` 的 SHA256 做稳定分桶，同一台机器始终落在同一桶，不会因版本号变化反复抽签。
- **客户端通道选择**：设置 → 常规新增「更新通道：稳定版 / 灰度版」。稳定版未命中灰度时明确提示「资源版本 X 正在灰度放量（N%），本机桶 M% 暂未覆盖」，不会下载一半或误报已是最新。
- **修复检查更新失效**：`manifest_sources()` 改为远端优先、本地清单兜底。旧实现把安装目录里的 `update/manifest.json` 排在远端前面，打包后永远只读到与安装包同版本的本地清单。
- **数据管线自动化**：`build_index.py` 新增 `--allow-field-changes`，自动发布允许从者名字/职阶字段变化，但数量异常、移除、未登记职阶仍会 fail-closed；`build_ce_face_index.py --skip-if-unchanged` 在礼装 ID 集合未变时跳过 2700+ 张图下载；`build_update_manifest.py` 支持 `--channel`、`--rollout`、`--rollout-salt`，双通道各自生成完整目录，避免 stable/canary 文件互相覆盖。
- **发布校验**：workflow 内跑 `test_update / test_atlas / test_servant_index`，并断言两份 manifest 的通道、rollout、文件列表；数据索引有变化时自动提交回 `main`，保证下次打包带最新数据。首次 `workflow_dispatch` 已实跑通过：Actions 重建了 `update` 分支（stable 20% / canary 100%），并把 202612130945 数据索引提交回 `main`。
- **跨平台哈希**：发布 JSON 统一转 LF 再算 SHA256，避免 Windows 构建的 CRLF 与 Linux Actions 的 LF 造成“同内容不同哈希”、客户端反复全量下载。
- **测试**：新增灰度分桶/通道 URL/rollout 解析/运行设置/发布 JSON 换行归一化等用例；全量 **485 条通过（0 跳过）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.6.4。

### 2026-12-13 编队六格与礼装识别（0.6.3）

- **固定 6 槽位**：`agent/vision/formation.py` 不再按识别到的职阶图标顺序编号，而是按固定 x 坐标落槽；助战位可出现在任意一格，由「+助战」模板判定。队伍编制页的空助战位没有「+助战」小标签，新增淡蓝「支援」卡背判断（`_looks_empty_support_card`），空位仍保留 `SlotInfo` 占位。
- **职阶候选 + 卡面头像匹配**：新增 `agent/vision/servant_face.py`。用 `NarrowFigures`（185×184，与游戏内卡面同源）做 ORB 匹配；`ServantIndex.candidates(class_name)` 只按职阶缩候选，不再用星级（星级会被羁绊礼装图标污染）。分数、第二名 margin、good matches 三项同时过线才采信，否则该格记 unknown。
- **一次截图识别全队**：`agent/battle/formation_identify.py` 改为 6 格一次截屏直接识别，不再逐格点详情页；因此队伍确认页（「开始任务」）和队伍编制/配置变更页（「决定」）都适用。默认 `slots=[1..6]`，单格约几十毫秒。
- **概念礼装识别**：新增 `agent/vision/ce_face.py` + `agent/data/ce_face_index.py`。用图鉴 `EquipFaces` 压成 64×29 灰度向量做相似度匹配；空礼装位按饱和度门槛过滤。`tools/build_ce_face_index.py` 一次性构建 `data/index/ce_face_index.npz`（2747 条，7.8 MB），运行时不联网。
- **礼装效果入库**：`build_atlas()` 读取 chaldea `craftEssences.*.json` 的 `skills` + `baseSkills.unmodifiedDetail`，用 `mappingData.*.json` 的 `skill_detail` 翻译，写入图鉴 `技能效果` / `最大解放` 字段；2747 条礼装中 2635 条有普通效果、907 条有最大解放效果。图鉴详情页直接显示。
- **实机识别结果**：用户队伍 6/6 全对：`704300` 伊吹童子、`3300200` 埃列什基伽勒、`4000100` U-奥尔加玛丽（助战槽 3）、`800100` 玛修、`504400` 陈宫、`404300` 太公望；礼装槽 1 圣夜晚餐 `9402090`、槽 2 新的起始 `9402830`、槽 3 来自 NFF 的爱 `9407480`。另一张「配置变更」截图助战拖到槽 5，也识别为 `4000100` 且礼装 `9405510`。
- **测试**：新增 `tests/test_formation_identify.py` 5 条（固定槽位、空支援占位、6 从者+3 礼装、助战拖到槽 5、缺失 CE 索引 fail-closed），补 `test_atlas.py` 礼装效果断言与 `test_custom.py` 库访问守卫；全量 **473 条通过（0 跳过）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.6.3。
- **打包**：0.6.3 产物 639.8 MB，冻结态自检 6 项 OK；0.6.4 已在此基础上重打并替换 `dist/MAA_AUTO_FGO`，旧 0.6.3 保留在 `dist/prev-23`。
- **构建命令**：`python tools/build_ce_face_index.py`（首次/礼装更新后）；`python tools/build_atlas.py --strict`（chaldea 更新后）。`build_update_manifest.py` 已把 `data/index/ce_face_index.npz` 纳入热更清单，打包脚本也会复制 `data/index/*.npz`。

### 2026-12-13 GUI 自适应布局（0.6.2）

- **侧栏收缩**：窗口宽度 ≥1100 / ≥960 / ≥840 / 其余时，侧栏宽 208 / 190 / 174 / 156，品牌字号同步 24 / 22 / 20 / 18；156px 下「FGO AUTO」与导航文字均完整显示。
- **页面滚动兜底**：五个页面分别包入 `QScrollArea`；最小窗口从 980×640 下调到 820×560，小屏按可用区域可降到 760×520。控件超出视口时出现滚动条，不再被窗口边缘裁掉。
- **设置页**：「常规 / 助战选择 / 战斗配置」三个 tab 各自滚动；低高度下优先滚内容，不压扁控件。
- **图鉴页**：宽度 <900 时列表与详情改为上下排列；详情图按 184 / 160 / 128 三档缩放；窄宽度下分类标签压缩内边距，六个分类（从者/概念礼装/指令纹章/道具/魔术礼装/关卡）全部可见。
- **运行页**：预览最小尺寸 480×270 → 320×180，820×560 下预览、右侧统计与日志仍完整显示。
- **测试**：新增 `test_main_window_pages_use_scroll_fallback` 与 `test_atlas_splitter_switches_orientation`；全量 **471 条通过（0 跳过）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.6.2。
- **打包**：0.6.2 产物 595.8 MB，冻结态自检 6 项 OK；标准路径 `dist/MAA_AUTO_FGO` 已替换，旧 0.6.1 保留在 `dist/prev-20`。

### 2026-12-13 战斗配置从者列表补全（0.6.1）

- **问题**：战斗配置页初始化时 `all_entries()[:50]`，列表只显示到 Saber，后面职阶的从者无法选择；搜索也被 `limit=100` 截断。
- **修复**：默认加载全部 475 名从者，搜索使用 `limit=0` 返回完整结果；仍按图鉴号/ID 排序，选中后保存技能顺序的逻辑不变。
- **测试**：新增 `test_list_is_not_truncated_to_50`，覆盖默认列表与空搜索均返回全部索引条目。
- **打包**：0.6.1 产物 595.8 MB，冻结态自检 6 项 OK；标准路径 `dist/MAA_AUTO_FGO` 已替换，旧 0.6.0 保留在 `dist/prev-19`。

### 2026-12-13 数据资源图鉴（0.6.0）

- **chaldea 全量图鉴索引**：新增 `tools/build_atlas.py` 与 `agent/data/atlas_index.py`，把从者、概念礼装、指令纹章、道具、魔术礼装、关卡整理成统一的 `data/index/atlas_index.json`（schema 1，5823 条、约 5.8 MB）。从者/礼装/纹章/道具/魔术礼装/关卡分别读取 `servants.*`、`craftEssences.*`、`commandCodes`、`items`、`mysticCodes`、`questPhases.*`，中文名仍从 `mappingData` / `mappingPatch` 取，缺中文时回退日文原名。
- **图鉴页**：左侧栏新增「数据资源图鉴」。页内按分类切换，支持中文名/日文名/ID/字段搜索、职阶/分类筛选、星级筛选；左侧列表选中后右侧显示详情、图标/立绘与字段。图片先读本地缓存，未命中时按需下载到 `%LOCALAPPDATA%\MAA_AUTO_FGO\cache\atlas`，不阻塞列表。
- **数据更新**：`python tools/build_atlas.py --check` 只比对；正常构建写 `atlas_index.json` 和精简的 `atlas_report.json`，`--strict` 在分类数量异常或相对上一版有移除时退出码 1。`build_update_manifest.py` 默认把 `data/index/atlas_index.json` 一并打进热更包；热更安装完成后图鉴页自动重读索引。
- **测试**：新增 `tests/test_atlas.py` 3 条与图鉴页离屏 2 条；全量 **468 条通过（0 跳过）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.6.0。
- **当前数据版本**：chaldea `2026-11-22T15:06:54`；从者 475（中文名 474）、概念礼装 2747、指令纹章 236、道具 1994、魔术礼装 28、关卡 343。
- **打包**：0.6.0 产物 595.8 MB，冻结态 `--headless --selftest` 6 项 OK、退出码 0。若构建时旧客户端仍占用 `dist/MAA_AUTO_FGO`，用 `python tools/build_exe.py --dist dist_060/MAA_AUTO_FGO` 输出到备用目录，关闭旧客户端后再替换 `dist`。

### 2026-12-12 资源热更与数据管线（0.5.0）

- **chaldea → 版本化从者索引**：新增 `tools/build_index.py`，直接读 `userdata/game/servants.*.json` + `mappingData.*.json` / `mappingPatch.json`，过滤 `collectionNo<=0` 的未实装卡与 `enemyCollectionDetail`，把 `classId` 映射成 `Saber/AlterEgo/MoonCancer…` 规范名，生成 `data/index/servant_index.json`。本次 475 名从者、474 个中文名、15 个职阶；同时重写 `assets/resource/base/servant_names_cn.json`（OCR 词表，439→475 条）。
- **chaldea 更新有明确入口**：`python tools/build_index.py --check` 只比对不落盘；正常构建会写 `data/index/chaldea_report.json`，列出相对上一版的 `added / removed / changed`。`--strict` 在「移除从者 / 数量低于 400 / 出现未登记职阶」时退出码 1，避免上游临时回滚被静默发布。新从者通常随新的 `servants.*.json` 与 `mappingData` 一起出现，两者都读，不需要改程序。
- **运行时不再硬编码 chaldea 路径**：`ServantIndex` 优先读用户数据 `data/index/servant_index.json`（热更），再读打包内置 `data/index/servant_index.json`；只有开发机索引缺失时才回退 `MAA_FGO_CHALDEA_DIR` / 本地 chaldea 原始数据。索引带 `schema_version`，过高版本直接拒绝加载，避免新数据把旧程序喂坏。
- **助战页可以从职阶+从者名选择**：设置 → 助战选择改为「职阶筛选 + 可搜索从者下拉」，下拉项显示「中文名 · 职阶 · ★稀有度」；选中后保存 `servant` 与精确 `servant_ids`，用于区分同名不同职阶（Castoria Caster `504500` / Berserker `704700`）。旧配置没有 ID 时仍按名字加载，找不到索引时保留手工输入兜底。
- **资源/数据热更客户端**：新增 `agent/update/resource_update.py` 与 `tools/build_update_manifest.py`。manifest 按文件给 `sha256 + size`，客户端先全部下载到 `%LOCALAPPDATA%\MAA_AUTO_FGO\hot\.staging-*`，全部校验通过后才 `os.replace`；任一文件失败回滚、旧版本完全不动。支持 GitHub raw / jsDelivr / 本地 `update/manifest.json` 多源 fallback，`resource/...` 落 `hot/resource/...`，`data/...` 落 `data/...`。
- **热更资源真正参与识别**：`ordered_resource_packs` 在 base → cn 之后追加 hot base → hot cn；`TemplateLibrary` 支持多 image root（热更图优先），`app/resource_file()` 让 `templates.json` / 从者词表也优先读热更。设置 → 常规新增「检查并安装更新」，安装后清 `TemplateLibrary` / `ServantIndex` 缓存并刷新助战页；**已加载进 Tasker 的资源不能热替换，需要新建任务队列**。
- **首批热更产物**：`update/manifest.json` + 14 个文件（0.47 MB，JSON 配置与从者索引；图片/模型默认不收，发布时用 `--include-all`）。打包会把 `data/index/servant_index.json` 与 `update/` 一并放进 `dist`，断网时“检查更新”至少能读本地基线。
- **测试**：新增 `tests/test_servant_index.py` 6 条、`tests/test_update.py` 7 条，补 `test_support_config.py` 3 条、`test_client.py` 热更 overlay 1 条、`test_window.py` 助战页离屏 1 条；全量 **462 条通过（0 跳过）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.5.0。

### 2026-12-12 AP 选关、好友申请与助战指定（0.4.0）

- **每日任务按行动力选关**：`agent/flow/select_daily.py` 新增宽/窄两个 AP ROI（`(180,645,240,55)` / `(235,655,100,35)`），OCR 读「行动力38/140」并 `parse_ap`（允许果实溢出 `176/140`，拒绝反向读数）。选关偏好仍是 中级 → 初级 → 上级 → 超级，但只点「未完成且 AP 足够」的档；实机 34/35/26 AP 都正确选到初级（10 AP），上级 30 AP 时选上级。
- **AP 不足时黄金果实补一次**：新增 `agent/flow/refill_ap.py`，链路为 行动力「+」→ 回复页 → 黄金果实整行 → OCR 确认「是否执行？」→ 决定 → 关闭回复页 → 复读 AP；补到 ≥ 需求才点关卡，补失败不点。点击点实测 `AP_PLUS=(165,690)`、`GOLD_ROW=(640,285)`、`CONFIRM_OK=(820,570)`、`RECOVER_CLOSE=(640,616)`。
- **战后好友申请开关**：设置页新增下拉「自动拒绝（点结束，默认）/ 自动申请（点申请好友）」，持久化到 `config/runtime.json`。`ReturnHome` 识别 `battle/friend_request_zh.png` 后按设置点 `(320,615)` 或 `(960,615)`；旧版认不出这一屏，会连点 12 次后 20s 超时。
- **每日任务列表「关闭」**：左上角是带菱形图标的「关闭」，既不是 `戻る` 也不是 `◀返回`；新增 `chaldea_gate/daily_close_zh.png`（命中 1.000，主界面通知 0.931，阈值 0.96），`EnsureHome` / `ReturnHome` 都能从每日列表回主界面。
- **助战可指定特定英灵**：设置页新增「助战选择」页（指定从者 / 好友名 / 职阶兜底 / 来源），存 `config/support.json`。`select_support` 把用户指定从者插到候选链最前，找不到再按 职阶 → 客将 → 任意 兜底；不填则维持原来的 Caster → 客将 → 任意。
- **助战选择稳定性**：① 滑动后等列表停稳再读行（旧版点到了上一屏的玩家名，看着回了编队页其实没选中）；② 指定从者/职阶命中后不再因编队页徽章不符而反复重选（实机选 Castoria 后徽章仍读成 Berserker(0.998)，旧逻辑会重试到空列表）；③ 记录助战格位与真实职阶，编队识别用它纠正滞后徽章，避免同名多版本（Castoria Caster 504500 / Berserker 704700）选错 ID。
- **编队名字噪声**：详情页 OCR 会把左侧图标读进名字（「電蘭阿尔托莉雅·卡斯特」「電玛修·基列莱特」）。`NameVocabulary.resolve_name` 新增唯一最长子串匹配，4 字以上才启用，避免「梅林」吃掉「梅林塔尔」。
- **实机**：2026-12-12 23:14–23:18 从主界面完整跑通每日任务（AP 35 → 初级 → Castoria → 编队 6 格 → 3 回合战斗 → 收尾 → 主界面），退出码 0；战斗 173s，含好友申请/结算/每日列表关闭。
- **测试**：新增 `test_refill_ap.py` 3 条、`test_support_config.py` 5 条、`test_runtime_settings.py` 4 条、`test_name_vocabulary.py` 3 条，以及选关/收尾/助战格位多条；全量 **444 条通过（0 跳过）**，`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.4.0。

### 2026-12-12 审查修复

- **语料重标**：`battle_skill` 两帧 `skills` 8→4（旧值是已证伪的饱和度判据快照，不是真值）；`result` 两帧 `other`→`result`（result 模板接入后基线未重标）。断言失败 4→0，verified 8→11、battle 4→5；计数门仍是 1/3。
- **interface 清理**：删除 6 个 `pipeline_override` 指向不存在节点的选项（渠道 / 推进上限 / 灵脉石 / 每日一抽 / 战斗模式 / 种树策略）；「自动推主线」改名「刷每日任务（中级火种）」；「清日常」暂不挂任务入口，流水线骨架保留。
- **校验器**：新增 option 覆盖目标存在性、task.option 引用存在性检查，补 3 条单测。以后「界面上选了但运行时不生效」会在静态校验阶段直接报 error。
- **自动战斗**：`ABORTED` 不再算成功（用户点停止返回失败，不继续执行收尾）；新增连续 120 步未识别保护（实机约 60s），避免战败弹窗空转到 1200 步（约 10 分钟）。
- **打包**：修正 spec 里 `maaagentbinary` 的大小写（实际包名是 `MaaAgentBinary`，旧配置会静默收集 0 个文件）；构建前新增 `agent/infra` 顶层纯净性检查；重打产物 481.6 MB，冻结态自检通过。
- **文档**：修正 `Action.np`「按张数」的过期注释、`expect_phase`「已用于校验」的失真说明，并同步本 README。

### 2026-12-12 设备探测与章节地图归位

- **MuMu 多开实例选择**：旧 `probe_mumu()` 只返回第一个「已启动」实例，实测实例 0 的 16384 端口拒绝连接，任务在 `adb shell` 处失败；新增 `_adb_ready()`（connect + `shell echo ok`）与 `probe_mumu_all()`（`MuMuManager info -v all` 一次枚举全部实例）。客户端现在显示实例数量、名称、ADB 地址与就绪状态，默认选中 ADB 就绪的实例，用户可在下拉框手动切换。实例 0 在跑其他游戏、ADB 未开时不会挡住实例 2。补 6 条探测/会话单测。
- **回主界面**：Traum 章节地图左上角是「管理室」而不是「返回」，旧版只挂 `back.png`，在此页最高 0.542，空转到 20s 超时失败。新增 `btn_myroom_zh.png`（实测命中 1.000，主界面「通知」最高 0.757）与 `回主界面-管理室` 分支；实机点击后经加载页回主界面，任务 3.3s 成功。补 3 条回归测试和实机测试帧。
- **MaaFW 日志**：headless 任务失败原来只打印一个 `Status object`，看不到真因。现在把 MaaFW 日志落到 `%LOCALAPPDATA%\MAA_AUTO_FGO\logs\maa\maafw.log`，失败时直接打印路径；本次章节地图超时就是靠它定位到 `Node.NextList.Failed`。

### 2026-12-12 每日任务难度选择

- **问题**：`日常-选中级关卡-点中级` 固定匹配 `difficulty_mid_zh.png`。当天中级/上级已经打完，行尾挂着「-完成-」丝带、整行灰显，中级模板只有 0.729，连续 20s `Node.NextList.Failed`，任务失败。固定点某一档还有结构性问题：完成状态每天变，活动入口/「上次执行」横幅会把四档的 y 整体推走。
- **实现**：新增 Custom Action `select_daily_quest`（`agent/flow/select_daily.py` + `agent/custom/select_daily.py`）。先用 MaaFW OCR 读右侧整列，拿到每档难度标题的**真实 y**；再在该行下方匹配新模板 `chaldea_gate/daily_completed_zh.png`（「-完成-」丝带，实测中级行 1.000、上级行 0.9625、未完成初级行 0.3708、其它页 ≤0.708）；按 中级 → 初级 → 上级 → 超级 的偏好点第一个未完成的。OCR 为空或四档全完成时不点，直接失败。
- **实机**：`run.py --headless --task 主线调度` 日志确认 `初级 y=132 可打 / 中级 y=320 已完成 / 上级 y=509 已完成`，随后 `已选难度 初级 @ (928,177)`。选择器本身通过。
- **回主界面补强**：终章入口地图用 `back_zh.png`（0.9999，`back.png` 0.454）；退回 Ordeal Call 地球地图后，`btn_myroom_zh.png` 只有 0.8976，低于 0.92。新增第二个变体 `btn_myroom_oc_zh.png`（地球地图 1.0000，Traum 地图 0.8976）和 `回主界面-管理室-终章` 分支，两个地图各命中一个变体，不靠降阈值迁就背景。

### 2026-12-12 体力合成与任务队列（0.3.0）

- **新任务「体力合成」**：`assets/resource/base/pipeline/50_stamina.json` 13 个节点，链路为 主界面行动力「+」→ 行动力回复页 → 兑换青铜树苗 → 兑换页「拖到最大」→「交换」→ 成功弹窗「关闭」→ 回复页「关闭」→ `ensure_home` 收尾。前置 AP ≥ 40、青铜树苗 ≥ 1；AP 不足 40 时数量只能为 1，「交换」不生效，任务会在「确认完成」明确失败，不会假装成功。一次任务只兑换一次。
- **最大数量（实机回归）**：蓝色三角加号是 +1，且命中区与滑条右端重叠。用户 148 AP 时点 `(915,309)` 把默认的 3 拖成了 2，只换到 2 个。现在改成 `Swipe` 从滑条内 `(780,285,40,30)` 拖到右端 `(850,300)`，AP 169 实机一次兑换 4 个（169 → 9），成功弹窗正常关闭；模板 `max_plus_zh` 仅保留作页面参考，不再用于点击。
- **关闭按钮点击点修正**：`close_btn_zh` 模板锚点偏按钮下沿，中心 y=599 落在描边上，实机点击不关闭成功弹窗。`体力合成-关闭完成` 改用 `target [600,535,80,50]`（中心 640,552）；`ensure_home` 对成功弹窗/回复页分别使用固定点 `(640,552)` / `(640,616)`。实机从成功弹窗启动，归位依次关闭成功弹窗、回复页并回主界面。
- **新模板 10 张**：`assets/resource/cn/image/stamina/`。`plus_zh` 只裁金色菱形加号；`max_plus_zh` 只裁滑条右侧蓝色加号，避开「最大」文字和动态数字；`exchange_tree_btn_zh` 只裁按钮文字行，不含剩余次数；`done_title_zh` 只裁「成功获得」，不含 `x2` 动态数量。`templates.json` 由 43 条增至 53 条。
- **`ensure_home` 弹窗优先**：行动力回复页、兑换页、成功弹窗都盖在主界面上，但左上角「通知」仍可见。旧顺序先判 `main_ui`，会把弹窗误判成主界面；现在先关这三类弹窗，再判主界面。实机从兑换页启动，归位依次执行 `stamina_exchange_cancel` → `stamina_recover_close` → 已在主界面。
- **点击链路修复（MuMu rotation=90）**：MaaFW 5.14.3 的 EmulatorExtras 输入会把 1280 空间的点再旋转一次，实测 `(187,705)` 被送到 `(19,234)`，点行动力加号变成点左上角，20s 超时。截图仍走 EmulatorExtras（单帧约 10 ms），输入位标志从 `15` 降为 `7`（ADB/Minitouch/Maatouch）。修复后实机点击点：加号 `(160~177,678~690)`、兑换树苗 `(918~969,597~616)`、交换 `(759~840,583~612)`；最大数量改走滑条拖动，不再点 `(915,309)`。
- **任务列表多选 + 拖动排序**：`TaskListWidget` 在 `dropEvent` 前记录选中任务名，`super().dropEvent()` 后按任务名恢复多选；`TaskPage` 用 `ExtendedSelection + InternalMove`，`selected_tasks()` 按列表行号排序。Ctrl / Shift 多选，拖动调整顺序，右侧实时显示「已选 N 个」和队列顺序。任务页截图：`docs/ui-mockups/06_tasks_0.3.0.png`。
- **顺序队列**：`TaskWorker` 接收 `list[(label, entry)]`，`AutomationRunner.prepare()` 只加载一次资源，随后按队列逐个 `runner.run(entry)`；单个任务失败继续下一个，用户停止则立即结束队列；最终汇总一次成功/失败。运行页新增「任务进度：第 N/M 个：标签」。
- **实机验证**：`run.py --headless --task 体力合成` 已在 AP 169/140 下完整跑通：加号 → 回复页 → 兑换页 → 拖到最大（4 个）→ 交换 → 成功弹窗 → 关闭回复页 → 主界面，退出码 0，AP 169→9。用户反馈的 148 AP 只换 2 个，是因为旧节点点蓝色加号（+1）且命中滑条右端，现已改为拖到最右端。AP 29 时也验证了失败路径：数量只能为 1，交换不生效，任务在「确认完成」失败，不会假成功。
- **测试**：新增 `tests/test_stamina_pipeline.py` 9 条、`tests/test_window.py` 多选/排序/队列/进度用例、`tests/test_main_chain.py` 弹窗优先回归；全量 415 条通过（0 跳过）。`tools/validate_pipeline.py --strict` 为 0 error / 0 warning。
- **打包**：0.3.0 已重打 `dist/MAA_AUTO_FGO`，583.9 MB；冻结态 `--headless --selftest` 6 项 OK、退出码 0；GUI 启动检测到 2 个实例并自动选 ADB 就绪的实例 2。

### 2026-12-12 战败 OCR 早停（0.3.1）

- **问题**：`perceive` 目前不产生 `BattlePhase.DEFEAT`（实机战败模板未标定），战败弹窗会落到 `other`；`BattleRuntime` 只能等连续 120 步未识别（约 60 秒）后返回 `timeout`，上层分不清「打输了」和「卡死」。
- **实现**：新增 `agent/battle/defeat.py`，只读屏幕中央偏上的标题区 `(320,160,640,320)`，命中「战斗不能 / 戰鬥不能 / GAME OVER」即返回 `True`。`BattleRuntime` 新增 `defeat_probe` 与 `defeat_after=4`：连续 4 步未识别后开始探测，命中返回 `lose`，OCR 异常只记事件、不误判；`auto_battle` 注入 `looks_like_defeat(ocr, frame)`。
- **边界**：命中后只结束本场，不点「撤退/复活」，也不自动收尾回主界面——战败弹窗按钮坐标未标定，不能猜。真实战败截图与模板仍待补。
- **测试**：新增 `TestDefeatProbe` 3 条（关键词命中/普通画面不命中、4 步内返回 `lose`、探测不命中仍走 `timeout`）；全量 418 条通过（0 跳过），`validate_pipeline.py --strict` 0 error / 0 warning。版本升至 0.3.1。

### 2026-12-12 桌面客户端

- **完整四页客户端**：`app/window.py` 重写为侧边栏四页——连接设备、任务、运行、设置（内置原「战斗配置」）。连接页自动探测并显示 ADB 地址/模拟器/路径/分辨率/单帧耗时；任务页读 `interface.json`，设备未连接时禁用开始；运行页显示实时画面、当前节点、完成节点数、耗时、最近事件、可滚动日志和停止按钮。
- **线程模型**：设备探测/连接、任务执行、预览截图各用一个 `QThread`。`AutomationRunner` 在任务线程内创建 `Resource`/`Tasker`，Qt 主线程只收信号；预览与任务共用同一 controller，实测 400 ms 间隔下任务运行期间仍持续出帧（14 帧/3.5s），无冲突。
- **节点事件**：`TaskerEventSink` 订阅任务级事件，`ContextEventSink` 订阅 `Node.PipelineNode.*`；GUI 只展示节点开始/成功/失败、识别未命中和任务完成，不刷屏逐识别日志。
- **停止语义**：停止按钮调用 `Tasker.post_stop()`，不阻塞 UI；MaaFW 在停止后补发的最后几个节点事件会被 `TaskWorker._emit_node` 安全丢弃，避免 `Signal source has been deleted`。
- **探测环境隔离**：`agent/device/probe.py::_run()` 启动 MuMuManager 前清掉 `QT_QPA_PLATFORM` / `QT_PLUGIN_PATH` 等变量，避免客户端自己的 Qt 环境让 MuMuManager 弹「no Qt platform plugin」错误框。
- **高 DPI 自适应**：初始窗口按 `QApplication.primaryScreen().availableGeometry()` 收缩并居中，150% 缩放的 1080p 屏幕（逻辑 1280×720）不会再顶出屏幕底部。
- **60 FPS 预览**：预览默认 16 ms/帧，设置页提供「流畅 60 / 均衡 30 / 省电 5」三档，运行页显示实际 FPS。任务运行时自动降到 33 ms（约 30 FPS），离开运行页或最小化时降到 200 ms（约 5 FPS），并丢弃主线程尚未消费的旧帧，避免预览和识别抢 controller。实测 1280×720 截图 8.4–9.5 ms/帧，客户端空闲稳定 62 FPS；120 FPS 受 MaaFW 逐帧 job 限制，实测上限约 90 FPS。
- **打包发布**：`MAA_AUTO_FGO.spec` 保留 PySide6 的 Core/Gui/Widgets，排除 WebEngine/Quick/PDF/Multimedia 等未用模块；`console=False`，双击无黑色控制台。`dist/MAA_AUTO_FGO/MAA_AUTO_FGO.exe` 为 584.7 MB（2026-12-12 0.5.0 重打，冻结态自检 6 项 OK）。
- **测试**：新增 `tests/test_client.py` 11 条、`tests/test_device_probe.py` 16 条；全量 395 条通过 / 5 条跳过。

### 已知限制（2026-12-12 实机）

- **从者数上限已解决**：用户已在游戏内腾出从者位，2026-12-12 23:14 起每日任务可正常出击；代码侧不再需要额外处理。
- **好友申请「自动申请」分支未实机验证**：默认「自动拒绝」已实机走过；`apply` 分支只做了离线模板/坐标测试，未真的向好友发申请。
- **黄金果实补 AP 未真正消耗**：只实机验证了打开确认框→取消；补 AP→选关→战斗的完整闭环尚未在 AP 不足时跑过，黄金果实仍约 869。
- **助战指定从者只验证了默认职阶兜底**：`config/support.json` 的指定从者链路已用单测覆盖，但实机仍用默认 Caster；用户填具体从者后需再回归一次。
- **热更发布仍是手动**：`tools/build_update_manifest.py` 能生成 manifest，但还没有 GitHub Actions 定时构建 / CDN 上传 / stable-beta 灰度；默认包只收 JSON、从者索引与图鉴索引，新增模板图片要用 `--include-all`。
- **热更不会替换运行中的 Tasker**：安装完成后必须新建任务队列（或重启客户端）才会加载新 Resource；这是 MaaFW 的资源生命周期限制，不是文件没写进去。
- **M2 语料验收门 1/3**：verified 11/40、battle 5/25。`captures` 仍有约 38 张 battle/skill/card 图可复核，但总数不足以凑到 25 个 battle 帧，且未被 git 跟踪。
- **战败模板未标定**：战败 OCR 只读标题关键词，命中后不点撤退/复活、不自动收尾。

### 打包

```bash
python tools/build_exe.py                 # 构建 + 资源复制 + 自检
python tools/build_exe.py --with-device    # 额外验证设备与截图
python tools/build_exe.py --trim-servant-art  # 裁掉从者素材（失去编队身份识别）
```

产物在 `dist/MAA_AUTO_FGO/`，0.6.5 约 640.4 MB（含从者卡面/立绘 156 MB 与礼装卡面索引 7.8 MB，编队身份/礼装识别必需；PySide6 6.12.1 运行时另占约 100 MB）。默认构建 `console=False` 的窗口化 exe，GUI 与 `--headless` 子命令共用同一入口。旧客户端占用 `dist` 时，`--dist` 可先输出到备用目录。

三个只在打包产物上才会暴露的坑，已修在构建脚本里：

| 现象 | 真因 | 修法 |
|---|---|---|
| 创建 Controller 报 `Failed to load dynlib/dll` | `_internal` 里 MSVCP140 是 14.36、系统是 14.51，`MaaFramework.dll` 初始化失败（GetLastError=1114） | 构建后用系统 VC 运行库覆盖 `_internal` |
| PyInstaller COLLECT 失败 | 删旧产物上万文件触发环境批量删除保护 | 构建前把旧 dist 重命名为 `prev-N` |
| 中文输出乱码 | Windows 控制台默认 GBK | 启动时 SetConsoleOutputCP(65001) + stdout 重配 UTF-8 |

### 模板资产

沿用 MaaFgo 的目录结构、分类与命名，模板图 11862 张（209 MB）。但**文件名不可信**，一律以 `assets/resource/base/templates.json` 的 `content` 字段为准。

```bash
# 按清单验证模板（PASS/FAIL/RISK/SKIP/REJECT）
G:\FGO_Auto\MaaFGO\python\python.exe tools\validate_templates.py
```

10 个已验证锚点：主界面「通知」、迦勒底之门入口、每日任务横幅、编队「开始任务」、菜单、返回、战斗「攻击」、出卡「返回」、迦勒底之门标题、每日任务标题。

### 桌面客户端

`python run.py` 启动 PySide6 客户端（未安装 PySide6 时仍回退浏览器预览）：

- **连接设备**：枚举 MuMu / 雷电的所有实例，显示实例数量、名称、ADB 地址和就绪状态；默认选中 ADB 就绪实例，可用下拉框切换；连接后显示分辨率与单帧耗时。
- **任务**：任务列表来自 `interface.json`，显示入口、分组和说明；设备未连接时开始按钮禁用。支持 Ctrl / Shift 多选、拖动排序；开始后按列表从上到下依次执行，右侧显示队列顺序，运行页显示「第 N/M 个」进度。
- **运行**：实时画面（独立截图线程，任务运行时继续刷新）、当前节点、完成节点数、耗时、最近事件与可滚动日志；多任务时停止按钮为「停止全部任务」，停止会结束整个队列。
- **设置**：预览刷新间隔、日志/数据目录、资源与数据热更（检查并安装）、战后好友申请（默认自动拒绝）、助战选择（职阶筛选 + 可搜索从者/好友名/职阶兜底/来源）、从者技能释放顺序。

任务执行复用 `app/client.py` 的 `AutomationRunner`：资源按 base → 区服 → 热更 base → 热更区服加载，注册 `agent/custom` 全部动作，`Tasker` 在工作线程中创建；`TaskerEventSink` + `ContextEventSink` 把节点事件转成 Qt 信号。停止按钮调用 `Tasker.post_stop()`，不会阻塞界面。

### 运行

```bash
# 自检（无设备部分）
python run.py --headless --selftest

# 设备冒烟：探测 → 连接 → 截图 → 诊断
python run.py --headless

# 执行任务（--task 是 pipeline 入口节点名，不是界面标签）
python run.py --headless --task 启动游戏   # 界面上的「启动游戏（冷启动到终端）」
python run.py --headless --task 回主界面
python run.py --headless --task 主线调度   # 界面上的「刷每日任务（按设置选副本与难度）」
python run.py --headless --task 量子本-调度   # 界面上的「刷量子本（宝物库之门 极级 · 固定流程）」

# 桌面客户端（PySide6；未安装时回退浏览器预览）
python run.py

# chaldea 更新后重建从者索引（先 --check 看增删改）
python tools/build_index.py --check
python tools/build_index.py --strict

# 构建数据资源图鉴（从者/礼装/纹章/道具/魔术礼装/关卡，含礼装技能效果）
python tools/build_atlas.py --check
python tools/build_atlas.py --strict

# 构建编队礼装卡面索引（下载 2747 张 EquipFaces，约 4 分钟；礼装更新后重跑）
python tools/build_ce_face_index.py

# 生成资源/数据热更包（默认 JSON + 从者/图鉴索引 + 礼装卡面索引，约 14 MB）
python tools/build_update_manifest.py
python tools/build_update_manifest.py --include-all  # 连图片/模型一起收

# 静态校验（含绿幕掩码、选项覆盖目标守卫）
python tools/validate_pipeline.py --strict

# 模板验证：按清单判 PASS/FAIL/RISK/SKIP/REJECT
G:/FGO_Auto/MaaFGO/python/python.exe tools/validate_templates.py

# 语料回放（断言 + 计数门）
G:/FGO_Auto/MaaFGO/python/python.exe tools/replay_corpus.py

# 实测「截图+识别」循环速度
G:/FGO_Auto/MaaFGO/python/python.exe tools/bench_recognition.py

# 测试（嵌入式 Python 的 sys.path 不含 cwd，必须带 -t .）
python -m unittest discover -s tests -t .
```

### 已知环境差异

- **EmulatorExtras 需要显式配置**：MaaFramework 不会自动探测 MuMu 路径，必须在 `AdbController` 的 `config` 里给 `extras.mumu.enable / path / index`。缺这项时上层会回退到普通 ADB，截图慢 30 倍以上（实测 328 ms vs 10 ms）。已在 `agent/device/controller.py::build_extras_config` 处理。
- **EmulatorExtras 输入在 rotation=90 下有坐标 bug**：同一份配置只用于截图，输入位标志固定为 `1|2|4`（ADB/Minitouch/Maatouch）。实测 MaaFW 5.14.3 会把 1280 空间的点击点再旋转一次（`(187,705)` → `(19,234)`），导致点加号变成点左上角；截图不受影响。若以后换模拟器/分辨率，先验证 `Node.Action.Succeeded` 里的 `point` 和实际落点一致，再把 `8` 加回输入位标志。
- **PySide6 与 Qt 环境**：当前嵌入式 Python 已安装 PySide6 6.12.1，`run.py` 默认启动完整客户端；未安装时退回浏览器预览。探测模拟器时会清掉 `QT_QPA_PLATFORM` 等 Qt 环境变量，避免 MuMuManager 继承 offscreen 配置后弹「no Qt platform plugin」。

---

## 设计文档

> **[09 详细设计方案](docs/09-详细设计方案.md) 是权威文档**，覆盖技术栈、全部功能的实现方式与验收标准；与其它文档冲突时以它为准。

| 文档 | 内容 |
|---|---|
| [00 参考实现调研](docs/00-参考实现调研.md) | MAA 的控制层、chaldea 的数据链、MaaFgo 的编排、FGO-MuMu-Auto 的识别，以及最终选型依据 |
| [01 总体架构](docs/01-总体架构.md) | 六层架构、进程线程模型、目录结构、数据流 |
| [02 控制器与模拟器适配](docs/02-控制器与模拟器适配.md) | screencap/input 位标志、MuMu/雷电自动探测、分辨率、掉线重连、多开 |
| [03 数据与资源管线](docs/03-数据与资源管线.md) | chaldea-data 切片、索引格式、增量更新、模板资源管理 |
| [04 流水线与任务编排](docs/04-流水线与任务编排.md) | Pipeline 规范、主线状态机、日常编排、兜底节点组 |
| [05 战斗系统设计](docs/05-战斗系统设计.md) | 感知/决策/执行三层、战斗方案格式、启发式策略、三级坐标定位 |
| [06 GUI 与打包分发](docs/06-GUI与打包分发.md) | PySide6 页面、PyInstaller 打包、体积预算、自动更新 |
| [07 路线图与风险](docs/07-路线图与风险.md) | M0–M6 里程碑、开发顺序、账号与许可证风险 |
| [08 战斗方案编辑器](docs/08-战斗方案编辑器.md) | 本地 WebView 方案、三期能力、数据模型、校验与分享 |
| [09 详细设计方案](docs/09-详细设计方案.md) | **权威**：技术栈总表、F01–F11 功能设计、跨功能约定、接口与验收 |
| [10 识别层与短间隔循环](docs/10-识别层与短间隔循环.md) | 绿幕识别、逐模板阈值、ROI 三重作用、77 帧/秒的循环、三种状态判别 |

### 决策记录（ADR）

| 文档 | 内容 |
|---|---|
| [ADR-000 未验证能力不进判据](docs/adr/ADR-000-未验证能力不进判据.md) | 元规则：未实测的框架能力不得写入质量门 |
| [ADR-001 坐标体系](docs/adr/ADR-001-坐标体系.md) | 锚点相对比例 + 运行时包含性断言，禁止整屏绝对坐标 |
| [ADR-002 资源根与超时阶梯](docs/adr/ADR-002-资源根与超时阶梯.md) | 唯一 `AppPaths`；取消墙钟看门狗改主动心跳 |
| [ADR-003 安全停止两档](docs/adr/ADR-003-安全停止两档.md) | 硬停 / 软停的完整清单与判别顺序；每日一抽的能力令牌 |
| [ADR-004 静态检查分档](docs/adr/ADR-004-静态检查分档.md) | 规则表按节点类型分档，心跳节点允许有界自环 |

### 质量

| 文档 | 内容 |
|---|---|
| [测试策略](docs/qa/test-strategy.md) | 五层测试、红线五层机制、语料规范、防腐三条 |
| [可判定验收](docs/qa/acceptance-criteria.md) | M0–M6 逐条判据、PD-1~15、非功能指标 |

---

## 目标能力与当前状态

| 能力 | 当前状态 | 说明 |
|---|---|---|
| 刷每日任务 | 🟡 可用（实验性） | 迦勒底之门 → 每日任务 → 按设置页「每日任务」选副本类型（经验本/材料本/量子本）+ 难度（初级…极级）→ OCR 按名称找关卡行（滚动查找、不记固定点位）→ 可指定助战（每日任务专用从者/礼装/好友或全局设置）→ 编队识别 → 3T → 结算 → 回主界面；2026-12-19 量子本·极级实机跑通 |
| 自动推主线 | 🔴 未实现 | 计划从章节地图找 NEXT，进本 → 助战 → 编队 → 战斗 → 跳剧情 → 结算 → 下一关；推进上限与灵脉石续关都还没有 |
| 清日常 | 🔴 只有骨架 | 登录/归位可用；每日一抽、友情十连、种树、礼物盒的导航尚未标定，暂不挂任务入口 |
| 战斗自动化 | 🟡 启发式可用 | 优先执行方案（Chaldea / 本地编辑器），无方案时走启发式；战败 OCR 早停已加（模板待标定），换人、御主技能尚未完成 |
| 模拟器直连 | ✅ 可用 | MuMu 12 已验证；雷电 / 夜神 / 真机尚未实测 |
| 单 exe 分发 | ✅ 可用 | PyInstaller 6.22.3 onedir，2026-12-13 重打 640.4 MB（0.6.5），冻结态自检通过 |
| 资源热更 | 🟡 客户端可用 | 设置页「检查并安装更新」；manifest 多源、sha256、staging、回滚已实现；CI/CDN/灰度待接 |

---

## 三条核心设计决策

1. **控制层不自己写。** 直接用 MaaFramework 的 Adb 控制器 —— 这是 MAA 的同款实现，MuMu 12 / 雷电 9 的 `EmulatorExtras` 加速路径也已内置。

2. **编排分两套引擎。** 页面级跳转用 Pipeline JSON（可视化、可热更、可单步调试），战斗内连续决策用 Python（需要循环与状态）。两者只通过 Custom Action / Custom Recognition 交界。

3. **数据外置。** 识别用模板图（resource pack）与游戏知识（data pack）分离，都能脱离 exe 更新。识别本身不依赖知识库 —— 知识库服务助战筛选、编队还原、关卡下拉框与数据资源图鉴。

---

## 目录结构

```
MAA_AUTO_FGO/
├── interface.json      ProjectInterface V2 入口（当前 5 个任务，只暴露已验证链路）
├── app/                L5 Shell：PySide6 桌面客户端（client.py + window.py）
├── agent/              L2 业务：Custom Action、战斗引擎、数据访问、资源热更
├── assets/             L3/L4：pipeline、任务、选项、模板图
├── data/index/         版本化从者索引、数据资源图鉴与 chaldea 变更报告
├── update/             可直接发布的热更清单与文件副本（默认 JSON + 索引）
├── config/             用户配置
├── deps/               MaaFramework 运行时 dll
├── docs/               设计文档
├── tools/              数据构建、热更清单、模板裁剪、pipeline 校验
└── tests/              静态校验与无设备组件测试
```

---

## 技术栈

`MaaFramework`（控制 + 识别）· `Python 3.12`（业务）· `PySide6`（桌面客户端）· `PyInstaller`（打包）· `chaldea-data`（知识库数据源）

---

## 与参考项目的关系

- **MaaAssistantArknights** — 控制层实现的来源（同为 MaaFramework），本项目的分层与资源组织方式参考它。
- **chaldea** — 游戏知识的数据源与结构参考；本项目只取其数据管线的产物（`chaldea-data/dist`）做切片，不复用其代码。
- **MaaFgo / FGO-MuMu-Auto** — 架构思想与踩坑经验参考。**不复制其源码**（AGPL-3.0），坐标与阈值全部自行实测。

---

## 免责声明

本项目仅供学习与技术研究。游戏自动化可能违反游戏服务条款并带来账号处罚风险，使用后果由使用者自行承担。

本项目不修改游戏文件、不注入进程、不读写游戏内存，全部通过截图识别与模拟输入实现；不自动消耗圣晶石、令咒等付费资源。

Fate/Grand Order 版权归 TYPE-MOON / FGO PROJECT 所有，本项目与官方无关。
