# 06 GUI 与 .exe 打包分发

> **2026-11-10 修订**：本文件的技术栈与分层职责已被 `docs/13-社区能力复用与架构优化.md` 修订
> （识别/节律下沉到 MaaFramework，GUI 与编辑器收缩为 ProjectInterface v2 + 社区客户端）。
> 冲突处以 13 为准。


目标：用户拿到一个压缩包，解压后双击 exe，装好模拟器就能跑。不需要 Python、不需要 BBchannel、不需要 Node.js。

---

## 1. GUI 技术选型

| 方案 | 体积 | 开发成本 | 一体化 | 结论 |
|---|---|---|---|---|
| **PySide6（Qt6）** | 约 60–90 MB | 低（与业务同语言） | 天然 | ✅ 采用 |
| MXU（Tauri 2 + React） | 约 10 MB | 中（要写前端 + 走 PI 协议） | 需要额外进程 | 备选（快速验证期可先用） |
| tkinter | 极小 | 低 | 天然 | ❌ 控件太弱，实时预览/日志表格做不好 |
| Electron | 约 150 MB | 中 | 需要 Node 运行时 | ❌ 体积失控 |

选 PySide6 的核心理由：**GUI 与 MaaFW、Custom Action 同进程**，回调直接转信号，不需要 IPC、不需要维护两套构建。

> 快速验证期（M0–M1）建议先用 MXU 跑通 `interface.json`，确认 pipeline 没问题后再做自己的 GUI。这样 GUI 开发不阻塞流程调试。

---

## 2. 页面设计

五个页，一屏可切换（连接设备 / 任务 / 运行 / 数据资源图鉴 / 设置）：

### 2.1 连接页

```
┌────────────────────────────────────────────────┐
│ 设备                                            │
│   [自动探测]  MuMu 12 实例0  127.0.0.1:16384  ● │
│   模拟器: [MuMu ▾]  实例: [0 ▾]  [手动指定…]    │
│   游戏:   [B服 ▾]  区服: [国服 ▾]               │
│   [ 连接并自检 ]                                │
│                                                 │
│ 自检结果                                        │
│   ✓ 已截图 1280×720                             │
│   ✓ 游戏在前台 com.bilibili.fatego              │
│   ✓ 输入可用                                    │
└────────────────────────────────────────────────┘
```

自检失败逐条显示原因与修复建议（见 02 第 3.3 节）。

### 2.2 任务页

由 `interface.json` **自动生成**，不硬编码表单：

- 按 `group` 分组折叠。
- 任务复选框 + 选项控件（select / input / switch）。
- 顶部「一键日常」预设 = 勾选一组常用任务。
- 底部「开始 / 停止」（停止按钮常驻，任何时候可点）。

### 2.3 运行页

```
┌──────────────────────┬─────────────────────────┐
│  实时截图             │  当前节点: 主线-地图NEXT │
│  （识别框叠加）        │  已推进: 3/10 关         │
│                      │  本场回合: T2             │
│                      │  ─────────────────────  │
│                      │  日志（可过滤 level）     │
└──────────────────────┴─────────────────────────┘
```

预览帧率限 5 fps，只用于观察，不影响识别循环（用独立低优先级截图，或直接复用识别帧）。

### 2.4 自适应布局

窗口最小尺寸 820×560；在更小的可用屏幕上按屏幕尺寸再降到约 760×520。
侧栏随窗口宽度在 208 / 190 / 174 / 156 之间收缩，品牌字号同步调整；
五个页面分别放在 `QScrollArea` 中，控件高于视口时滚动，不裁出边框。
设置页三个 tab 独立滚动；图鉴页宽度 <900 时列表/详情改上下排列，
分类标签压缩内边距；运行页预览最小 320×180。

### 2.5 调试页（高级）

- 单节点试跑：输入节点名 → 只跑识别 → 显示分值 / OCR / 点击点。
- 阈值扫描：选一张图，对当前画面输出所有节点的分值排序，用来找「误命中」。
- 方案编辑器（后期做）：编辑 battle plan JSON，可视化排回合。

---

## 3. 打包方案

### 3.1 形态选择

| 形态 | 启动速度 | 杀软误报 | 结论 |
|---|---|---|---|
| **onedir（目录 + exe）** | 快（<1 s） | 少 | ✅ 主发布形态 |
| onefile | 慢（每次解压 3–5 s） | 多 | 可作便携版附加 |
| 安装包（Inno Setup 包 onedir） | 快 | 少 | ✅ 可选，方便创建快捷方式 |

「以 .exe 执行」在 onedir 下依然成立：用户双击 `Trismegistus.exe` 即可，只是它旁边有一堆依赖文件。

### 3.2 发布目录布局

```
Trismegistus/
├── Trismegistus.exe          # 入口
├── _internal/                # PyInstaller 运行时（Python + Qt）
│   ├── python312.dll
│   ├── PySide6/
│   └── ...
├── deps/                     # MaaFramework 运行时（不进 _internal，方便单独更新）
│   ├── MaaFramework.dll
│   ├── MaaAdbControlUnit.dll
│   ├── MaaToolkit.dll
│   ├── MaaUtils.dll
│   ├── opencv_world4_maa.dll
│   ├── onnxruntime_maa.dll
│   ├── fastdeploy_ppocr_maa.dll
│   ├── DirectML.dll
│   └── model/                # OCR / 检测模型
├── assets/
│   ├── interface.json
│   ├── tasks/  options/  resource/
├── data/
│   ├── index/                # 内置兜底索引
│   └── pack/                 # 热更数据（初始为空）
├── config/                   # 用户配置（首次运行生成）
└── 使用说明.txt
```

把 `deps/`、`assets/` 放在 exe 外部的原因：**可以热更**。PyInstaller 的 `_internal` 是黑盒，改不动。

### 3.3 PyInstaller spec 关键点

```python
# build.spec
a = Analysis(
    ["app/main.py"],
    binaries=[
        ("deps/MaaFramework.dll", "deps"),
        ("deps/MaaAdbControlUnit.dll", "deps"),
        ("deps/MaaToolkit.dll", "deps"),
        ("deps/MaaUtils.dll", "deps"),
        ("deps/opencv_world4_maa.dll", "deps"),
        ("deps/onnxruntime_maa.dll", "deps"),
        ("deps/fastdeploy_ppocr_maa.dll", "deps"),
        ("deps/DirectML.dll", "deps"),
    ],
    datas=[
        ("assets", "assets"),
        ("data/index", "data/index"),
        ("deps/model", "deps/model"),
    ],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "PySide6.QtWebEngineCore",
              "PySide6.Qt3D*", "PySide6.QtMultimedia*", "PySide6.QtQuick*"],
    noarchive=False,
)
```

坑点（逐条踩过再写进文档，这里先列预期）：

1. **PySide6 裁剪**：默认会带上 QtWebEngine（150 MB+）。只保留 `QtCore / QtGui / QtWidgets`，spec 里用 `excludes` 排除，能砍到 60 MB 左右。
2. **DLL 搜索路径**：MaaFW 的 dll 之间互相依赖，必须同目录；Python binding 用 `ctypes` 加载时按 `deps/` 搜索，需在 `main.py` 启动时 `os.add_dll_directory(deps)`。
3. **`maa` 包的数据文件**：binding 自带 `MaaAgentBinary`（Android 用的 agent），桌面端不需要，spec 里排除可省 20 MB。
4. **中文路径**：PyInstaller 对非 ASCII 路径偶发失败，构建机用纯英文路径。
5. **杀软**：PyInstaller 的 bootstrap 常被误报。对策：申请代码签名证书，或至少发布 SHA256 并说明。

### 3.4 体积预算

| 组件 | 估算 |
|---|---|
| Python 3.12 + 标准库 | 18 MB |
| PySide6（裁剪后） | 65 MB |
| MaaFramework + 控制单元 dll | 45 MB |
| OpenCV + onnxruntime + OCR 模型 | 90 MB |
| 模板图 + 地图资源 | 25 MB |
| 数据索引 | 3 MB |
| **合计** | **约 245 MB** |

MaaFW 生态的包都这个量级（MaaFgo 的 zip 也在 200 MB+），属于预期。若在意体积，可以把 `deps/model` 做首次运行下载（省 60 MB），但会牺牲离线可用性，**首版不做**。

### 3.5 构建脚本

```powershell
# tools/build.ps1
param([string]$Version = "0.1.0")
$ErrorActionPreference = "Stop"

python -m pytest tests/ -q
python tools/validate_pipeline.py --strict
python tools/build_index.py --offline      # 用本地 raw 构建兜底索引

pyinstaller --clean --noconfirm build.spec

Copy-Item "deps"      "dist/Trismegistus/deps"      -Recurse -Force
Copy-Item "assets"    "dist/Trismegistus/assets"    -Recurse -Force
Copy-Item "data/index" "dist/Trismegistus/data/index" -Recurse -Force
Copy-Item "使用说明.txt" "dist/Trismegistus/"        -Force

Compress-Archive "dist/Trismegistus/*" "dist/Trismegistus-$Version-win64.zip" -Force
Get-FileHash "dist/Trismegistus-$Version-win64.zip" -Algorithm SHA256 |
    Out-File "dist/SHA256SUMS.txt"
```

CI 上跑同样脚本，产物挂 Release。

---

## 4. 首次运行引导

首次启动检测 `config/settings.json` 是否存在：

```
欢迎
 1. 检测到 MuMu 12（D:/MuMu）—— 使用它？  [是] [手动选择]
 2. 检测到实例 0 正在运行，端口 16384 —— [连接并自检]
 3. 请把模拟器分辨率设为 1280×720（当前 1600×900）  [帮我改] [我自己改]
 4. 请启动游戏并保持在主界面  [我已就绪]
 5. 完成，进入任务页
```

每一步都可跳过，跳过则走默认值。

---

## 5. 自动更新

### 5.1 两层独立更新

| 层 | 内容 | 频率 | 方式 |
|---|---|---|---|
| 程序 | exe + dll | 每周 | 全量 zip（差量后期再做） |
| 资源 | `assets/resource` + `data/index` | 每次游戏更新 | 单文件按 hash 下载 |

资源层走单文件 hash 比对（`03` 的 manifest 机制），程序层走全量包 —— 因为程序更新涉及 dll，做差量收益不大、风险高。

### 5.2 manifest

资源/数据清单由 `tools/build_update_manifest.py` 生成，按通道放在 `update`
分支：

```json
{
  "schema_version": 1,
  "channel": "stable",
  "resource_version": 202612131700,
  "min_app_version": "0.6.4",
  "rollout": 20,
  "rollout_salt": "maa-fgo",
  "files": {
    "resource/base/templates.json": {"sha256": "...", "size": 56966},
    "data/index/servant_index.json": {"sha256": "...", "size": 175047},
    "data/index/atlas_index.json": {"sha256": "...", "size": 6482990}
  }
}
```

- stable：`update/stable/manifest.json`，`rollout` 控制灰度比例；
- canary：`update/canary/manifest.json`，固定 100%；
- 客户端优先远端 raw / jsDelivr，失败才回退本地清单；
- 检查时机：设置页手动检查；任务运行中不替换文件。

### 5.3 灰度分桶

`agent/update/resource_update.py` 用 `install_id`（首次启动生成，保存在
`userdata/hot/install_id`）计算：

```
bucket = SHA256(f"{rollout_salt}:{install_id}")[:8] % 100
```

`bucket < rollout` 才安装 stable。未命中时保持旧资源，不会出现半更新。
canary 通道不受 rollout 限制。

### 5.4 不做的

- 不做静默强制更新（用户可能正在跑任务）。
- 不在任务运行中替换文件。

---

## 6. 日志与诊断

```
logs/
├── app-2026-11-08.log        程序日志（INFO）
├── run-2026-11-08-1203.log   任务日志（每节点一行，含耗时分值）
└── crash/                    异常截图 + 最后 20 条节点
```

「一键导出诊断包」：把 `logs/` 最近两个文件 + `config/settings.json`（脱敏路径）+ 崩溃截图打成一个 zip，用户可直接发出来。这是降低维护成本最有效的一步——FGO-MuMu-Auto 的「runs 截图」思路就是这么来的，但要做成自动收集。
