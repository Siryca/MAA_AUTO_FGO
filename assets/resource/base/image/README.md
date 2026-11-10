# 模板图目录约定

本文件规定 `assets/resource/base/image/` 下的组织方式。命名参考了 MaaFgo 的分类实践（分类与命名属方法论，不涉及其代码或图片），但**所有模板图均需从本项目自己的截图裁剪**。

## 一、目录结构

```
image/
├── home/            主界面
├── gate/            迦勒底之门
├── daily/           每日任务列表
├── formation/       编队确认
├── battle/          战斗
│   ├── digits/      数字字形 0-9（读数值用）
│   └── class/       职阶图标
├── summon/          召唤（每日一抽）
├── gift/            礼物盒
└── safety/          危险模板（硬停判定，与 forbidden.json 对应）
```

## 二、命名规则

| 前缀 | 含义 | 例 |
|---|---|---|
| `scene_` | **页面锚点**，用于判定"当前在哪一页" | `scene_home.png`、`scene_cards.png` |
| `btn_` | 可点击按钮 | `btn_menu.png`、`btn_start.png` |
| `entry_` | 列表里的入口项 | `entry_ember.png`、`entry_qp.png` |
| `icon_` | 图标（数值锚点、职阶、状态） | `icon_quartz.png` |
| `item_` | 列表行 | `item_beginner.png` |
| `slot_` | 位置槽 | `slot_1.png` |

**为什么区分 `scene_` 和 `btn_`**：`scene_` 用于页面判定，必须**唯一**（不能在其他页面也命中）；`btn_` 只用于点击，允许在多个页面出现。混用会导致"看到按钮就以为在那一页"的错误。

## 三、各目录需要的文件

### home/ 主界面

| 文件 | 用途 | 状态 |
|---|---|---|
| `icon_quartz.png` | 圣晶石数值锚点 | ✅ 已有 33×38 |
| `icon_quartz_fragment.png` | 碎片数值锚点 | ✅ 已有 21×22 |
| `icon_level.png` | 等级数值锚点（AP 也用它） | ✅ 已有 34×36 |
| `scene_home.png` | 主界面判定（Lostbelt 横幅 + 菜单按钮组合） | ⬜ 待裁 |
| `btn_menu.png` | 右下角「菜单」 | ⬜ 待裁 |
| `banner_lostbelt.png` | 底部章节横幅特征 | ⬜ 待裁 |

### gate/ 迦勒底之门

| 文件 | 用途 | 状态 |
|---|---|---|
| `scene_gate.png` | 页面判定（标题「迦勒底之门」） | ⬜ 待裁 |
| `tab_daily.png` | 滑动后的「每日任务」入口 | ⬜ 待裁 |
| `entry_ember.png` | 种火收集入口（备用路径） | ⬜ 待裁 |
| `btn_close.png` | 左上角「关闭」 | ⬜ 待裁 |

### daily/ 每日任务列表

| 文件 | 用途 | 状态 |
|---|---|---|
| `scene_daily.png` | 页面判定（标题「每日任务 / Daily Quest」） | ⬜ 待裁 |
| `item_beginner.png` | 初级行（AP 5） | ⬜ 待裁 |
| `item_intermediate.png` | 中级行（AP 10） | ⬜ 待裁 |
| `item_advanced.png` | 上级行（AP 15） | ⬜ 待裁 |

### formation/ 编队确认

| 文件 | 用途 | 状态 |
|---|---|---|
| `scene_formation.png` | 页面判定（六格 + 开始任务并存） | ⬜ 待裁 |
| `btn_start.png` | 右下角「开始任务」 | ⬜ 待裁 |
| `slot_1.png` ~ `slot_6.png` | 六个位置框（编队校验） | ⬜ 待裁 |

### battle/ 战斗

| 文件 | 用途 | 状态 |
|---|---|---|
| `scene_cards.png` | 出卡阶段判定 | ⬜ 待裁 |
| `scene_main.png` | 战斗主界面（技能未展开） | ⬜ 待裁 |
| `scene_defeat.png` | 战败弹窗 → **硬停** | ⬜ 待裁 |
| `scene_result.png` | 结算页 | ⬜ 待裁 |
| `btn_attack.png` | 右下角「攻击」 | ⬜ 待裁 |
| `digits/0.png` ~ `9.png` | 数字字形（读 AP/NP/回合数） | ⬜ 待裁 |

### safety/ 危险模板

与 `assets/safety/forbidden.json` 一一对应。**这张清单是单一源**，静态校验和运行时都读它。

| 文件 | 触发 |
|---|---|
| `btn_retreat.png` | 撤退 → 硬停 |
| `dlg_quartz_continue.png` | 圣晶石续关 → 硬停 |
| `dlg_quartz_refill.png` | 圣晶石回 AP → 硬停 |
| `btn_spell.png` | 令咒 → 硬停（默认） |
| `dlg_revive_stone.png` | 灵脉石续关 → 受 `revive_limit` 控制 |

## 四、裁剪三条铁律

1. **不框进会变的东西**：数字、日期、回合数、人数。圣晶石 633→634 会让模板立刻失效。
2. **原始像素，不放大**。输出必须 1:1，大小落在 1280×720 空间。
3. **宁可多留固定背景**（框线、渐变），也别框进动态内容。

## 五、验证

```bat
MaaFGO\python\python.exe tools\validate_templates.py --expect home/scene_home=home gate/scene_gate=quest_gate
```

输出模板 × 页面 的分值矩阵，自动标出两类问题：

- 期望页面上 < 0.85 → 裁坏了或页面状态不对
- 多个页面同时 ≥ 0.90 → 不是唯一特征，`scene_` 类模板必须重裁

## 六、许可说明

MaaFgo 采用 AGPL-3.0，其**代码与图片资源均不得直接复制**到本项目。本文件仅借鉴其目录分类与命名思路（方法论层面）。

游戏画面版权归 TYPE-MOON / FGO PROJECT 所有，本项目模板图仅用于个人自动化识别，不随程序对外分发游戏素材。
