# MAA_AUTO_FGO

基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 的 FGO 全自动助手：自动推主线、自动清日常，Windows 单 exe 直连 MuMu / 雷电模拟器。

> 当前状态：**开发中**。M0a 核心链路已跑通（探测 → 连接 → 截图），M0b 打包与 M1 尚未开始。进度见下方「开发进度」。

---

## 开发进度

| 验收项 | 状态 | 实测 |
|---|---|---|
| M0-2 DLL 加载 | ✅ | 开发态使用 MaaFw 自带 bin |
| M0-3 资源加载 | ✅ | base → cn 按区服加载（jp 不参与，避免覆盖国服模板） |
| M0-4 interface 解析 | ✅ | 3 任务 / 6 选项 |
| M0-5 schema | ✅ | battle_plan.schema.json |
| M0-6 设备连接 | ✅ | MuMu 12 实例 2，127.0.0.1:16448 |
| M0-7 实时画面 | ✅ | 1280×720 横屏 16:9，**单帧 10 ms**（EmulatorExtras 已启用） |
| M0-9 headless 无 Qt | ✅ | `sys.modules` 无 PySide6 |
| M0-10 infra 零框架 | ✅ | 38 个 unittest 全过（无 cv2 时自动跳过 16 个） |
| M0-8 回主界面 | ✅ | 真机往返验证：主界面 → 迦勒底之门 → 每日任务 → 主界面，4 步全 PASS；已在主界面时 0 点击 |
| M0-1 打包产物 | ✅ | PyInstaller 6.22 onedir，`--selftest --with-device` 退出码 0，`--task 回主界面` 成功 |

### 打包

```bash
python tools/build_exe.py                 # 构建 + 资源复制 + 自检
python tools/build_exe.py --with-device    # 额外验证设备与截图
python tools/build_exe.py --trim-servant-art  # 裁掉从者素材（失去编队身份识别）
```

产物在 `dist/MAA_AUTO_FGO/`，约 480 MB（含从者卡面/立绘 156 MB，编队身份识别必需）。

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

### 运行

```bash
# 自检（无设备部分）
python run.py --headless --selftest

# 设备冒烟：探测 → 连接 → 截图 → 诊断
python run.py --headless

# 预览（无 PySide6 时走浏览器）
python run.py

# 静态校验（含绿幕掩码守卫）
python tools/validate_pipeline.py --strict

# 模板验证：按清单判 PASS/FAIL/RISK/SKIP/REJECT
G:/FGO_Auto/MaaFGO/python/python.exe tools/validate_templates.py

# 实测「截图+识别」循环速度
G:/FGO_Auto/MaaFGO/python/python.exe tools/bench_recognition.py

# 测试
python -m unittest discover -s tests
```

### 已知环境差异

- **EmulatorExtras 需要显式配置**：MaaFramework 不会自动探测 MuMu 路径，必须在 `AdbController` 的 `config` 里给 `extras.mumu.enable / path / index`。缺这项时上层会回退到普通 ADB，功能正常但截图慢 30 倍以上（实测 328 ms vs 10 ms）。已在 `agent/device/controller.py::build_extras_config` 处理。
- **PySide6 未安装**：`run.py` 会退回浏览器预览（`app/preview.py`，标准库 HTTP 服务）。PySide6 就绪后 `run_gui()` 自动切换到正式窗口。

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

## 目标能力

| 能力 | 说明 |
|---|---|
| 自动推主线 | 从章节地图自动找 NEXT，进本 → 助战 → 编队 → 战斗 → 跳剧情 → 结算 → 下一关，支持推进上限与灵脉石续关 |
| 清日常 | 登录、每日一抽、友情十连、种树、礼物盒整理、QP / 种火 / 修炼场循环刷取 |
| 战斗自动化 | 优先执行方案（Chaldea / 本地编辑器），无方案时走启发式策略 |
| 模拟器直连 | MuMu 12 / 雷电 9 / 夜神 / 真机，自动探测端口，掉线重连 |
| 单 exe 分发 | 解压双击即用，不要求 Python / Node / BBchannel |
| 资源热更 | 游戏更新后无需重新发版，模板图与知识库独立更新 |

---

## 三条核心设计决策

1. **控制层不自己写。** 直接用 MaaFramework 的 Adb 控制器 —— 这是 MAA 的同款实现，MuMu 12 / 雷电 9 的 `EmulatorExtras` 加速路径也已内置。

2. **编排分两套引擎。** 页面级跳转用 Pipeline JSON（可视化、可热更、可单步调试），战斗内连续决策用 Python（需要循环与状态）。两者只通过 Custom Action / Custom Recognition 交界。

3. **数据外置。** 识别用模板图（resource pack）与游戏知识（data pack）分离，都能脱离 exe 更新。识别本身不依赖知识库 —— 知识库只服务助战筛选、编队还原、关卡下拉框。

---

## 目录结构

```
MAA_AUTO_FGO/
├── interface.json      ProjectInterface V2 入口（草案，见文件内 TODO）
├── app/                L5 Shell：PySide6 主窗口
├── agent/              L2 业务：Custom Action、战斗引擎、数据访问
├── assets/             L3/L4：pipeline、任务、选项、模板图
├── data/               runtime：索引与 data pack
├── config/             用户配置
├── deps/               MaaFramework 运行时 dll
├── docs/               设计文档
├── tools/              数据构建、模板裁剪、pipeline 校验
└── tests/              静态校验与无设备组件测试
```

---

## 技术栈

`MaaFramework`（控制 + 识别）· `Python 3.12`（业务）· `PySide6`（GUI）· `PyInstaller`（打包）· `chaldea-data`（知识库数据源）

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
