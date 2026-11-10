"""渲染 GUI 设计稿：5 个页面 + 1 张总览，输出 PNG。

做法：用 HTML/CSS 精确绘制（中文用系统微软雅黑），再由本机 Chrome/Edge
无头截图。比 AI 文生图更适合 UI 布局图——文字清晰、控件尺寸可控。

生成的 .html 也可以直接用浏览器打开查看：视口小于设计稿时会自动等比缩小
（一次看全），同时保留滚动条兜底；放大窗口或 1:1 时与 PNG 完全一致。
注意 body 不能写 overflow:hidden，它会传播到视口、把浏览器滚动禁掉。

用法：
    python tools/render_ui_mockups.py
    python tools/render_ui_mockups.py --out docs/ui-mockups   # 指定输出目录
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CHROME_CANDIDATES = (
    Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
)

TABS = ("连接", "任务", "运行", "战斗配置", "调试")
TAB_FILES = (
    "01_connection",
    "02_tasks",
    "03_runtime",
    "04_battle_config",
    "05_debug",
)

CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
/* 注意：不要给 body 加 overflow:hidden —— 它会传播到视口，
   导致在普通浏览器里窗口小于设计稿时既不能滚动又看不到底部。
   背景放在 html 上，缩放/滚动时视口剩余区域不会露白。 */
html { overflow: auto; min-height: 100%;
       background: radial-gradient(circle at 20% 0%, #1b2a44 0%, #0b1018 62%); }
body { width: 1280px; height: 800px;
       font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
       color: #e6edf7; }
.canvas { width: 1280px; height: 800px; display: flex; align-items: center;
          justify-content: center; }
.window { width: 1232px; height: 752px; display: flex; flex-direction: column;
          background: #131a26; border: 1px solid #34435c; border-radius: 12px;
          box-shadow: 0 24px 70px rgba(0,0,0,.55); overflow: hidden; }
.titlebar { height: 40px; flex: none; display: flex; align-items: center;
            gap: 10px; padding: 0 16px; background: #0e1420;
            border-bottom: 1px solid #2a3648; font-size: 13px; }
.logo { color: #4aa3ff; font-size: 16px; }
.title-sub { color: #7f92ae; font-size: 12px; }
.traffic { margin-left: auto; display: flex; gap: 6px; }
.traffic i { width: 10px; height: 10px; border-radius: 50%; display: block; }
.tabs { height: 46px; flex: none; display: flex; align-items: stretch;
        background: #111927; border-bottom: 1px solid #2a3648; padding: 0 12px; }
.tab { min-width: 110px; display: flex; align-items: center; justify-content: center;
       font-size: 13px; color: #899cb8; border-bottom: 2px solid transparent; }
.tab.active { color: #dce9ff; border-bottom-color: #4aa3ff;
              background: linear-gradient(180deg, rgba(74,163,255,.12), transparent); }
.tab.active b { color: #4aa3ff; }
.content { flex: 1; display: flex; gap: 14px; padding: 16px; min-height: 0; }
.main { flex: 1; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.legend { width: 252px; flex: none; background: #18212f; border: 1px solid #2a3648;
          border-radius: 10px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
.legend h3 { font-size: 13px; color: #cfe0fa; padding-bottom: 8px;
             border-bottom: 1px solid #2a3648; }
.leg { display: flex; gap: 9px; align-items: flex-start; font-size: 11.5px;
       line-height: 1.55; color: #a9bbd3; }
.leg b { color: #e6edf7; font-weight: 600; }
.tag { flex: none; width: 19px; height: 19px; border-radius: 50%; background: #2566b8;
       color: #fff; font-size: 11px; display: flex; align-items: center;
       justify-content: center; font-weight: 700; margin-top: 1px; }
.tag.dim { background: #4a5568; }
.card { background: #18212f; border: 1px solid #2a3648; border-radius: 10px;
        padding: 13px 15px; }
.card h3 { font-size: 13px; color: #cfe0fa; margin-bottom: 11px;
           display: flex; align-items: center; gap: 8px; }
.card h3 .hint { margin-left: auto; font-size: 11px; color: #7f92ae; font-weight: 400; }
.cols { display: flex; gap: 12px; }
.col { flex: 1; min-width: 0; }
.row { display: flex; align-items: center; gap: 9px; margin: 8px 0; font-size: 12px; }
.row .label { width: 96px; flex: none; color: #93a6c1; }
.control { flex: 1; height: 30px; background: #0f1622; border: 1px solid #33425a;
           border-radius: 6px; display: flex; align-items: center; padding: 0 10px;
           font-size: 12px; color: #dbe7f8; justify-content: space-between; }
.control .caret { color: #6f83a0; }
.control.muted { color: #6f83a0; }
.btn { height: 32px; padding: 0 16px; border-radius: 6px; border: 1px solid #3a72c8;
       background: #235aa8; color: #fff; font-size: 12px; display: inline-flex;
       align-items: center; justify-content: center; gap: 6px; white-space: nowrap; }
.btn.ghost { background: #1a2434; border-color: #3a4962; color: #b9c9e0; }
.btn.danger { background: #7a2530; border-color: #b6424e; }
.btn.amber { background: #6b4a12; border-color: #a8791f; }
.btn.small { height: 26px; padding: 0 11px; font-size: 11px; }
.note { font-size: 11px; color: #7f92ae; line-height: 1.6; }
.ok { color: #43d39b; } .warn { color: #f0b429; } .err { color: #f07373; }
.pill { display: inline-flex; align-items: center; gap: 5px; border-radius: 20px;
        padding: 3px 9px; font-size: 11px; background: #1d3a30; color: #58d5a3; }
.pill.off { background: #3a2a2a; color: #e79b9b; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: #43d39b; display: inline-block; }
.dot.red { background: #ef5d5d; }
.list { display: flex; flex-direction: column; gap: 6px; }
.item { height: 34px; background: #0f1622; border: 1px solid #2a3648; border-radius: 6px;
        display: flex; align-items: center; gap: 10px; padding: 0 11px; font-size: 12px; }
.item.sel { background: #1b3355; border-color: #4aa3ff; }
.item .right { margin-left: auto; color: #7f92ae; font-size: 11px; }
.chk { width: 14px; height: 14px; border-radius: 3px; border: 1px solid #5a6d8a;
       flex: none; display: flex; align-items: center; justify-content: center;
       font-size: 10px; color: #fff; }
.chk.on { background: #2f7bd8; border-color: #2f7bd8; }
.bar { height: 7px; border-radius: 4px; background: #0f1622; overflow: hidden; }
.bar i { display: block; height: 100%; background: #4aa3ff; }
.bar.amber i { background: #f0b429; }
.screen { height: 218px; background: linear-gradient(180deg, #17233a, #0d1524 70%);
          border: 1px solid #34435c; border-radius: 8px; position: relative;
          overflow: hidden; }
.screen .enemies { display: flex; gap: 26px; padding: 14px 22px; }
.enemy { width: 96px; }
.enemy .hp { height: 6px; background: #3a2530; border-radius: 3px; margin-top: 6px; }
.enemy .hp i { display: block; height: 100%; width: 72%; background: #d05b6c; border-radius: 3px; }
.screen .labelbar { position: absolute; top: 10px; right: 12px; font-size: 10px;
                    color: #7f92ae; }
.cards5 { position: absolute; left: 0; right: 0; bottom: 14px; display: flex;
          justify-content: center; gap: 20px; }
.cardc { width: 86px; height: 88px; border-radius: 8px; border: 2px solid rgba(255,255,255,.12);
         display: flex; align-items: flex-end; justify-content: center; padding-bottom: 8px;
         font-size: 11px; color: #fff; }
.cardc.r { background: linear-gradient(160deg, #8e2230, #3d1420); }
.cardc.b { background: linear-gradient(160deg, #1c4f9e, #102641); }
.cardc.g { background: linear-gradient(160deg, #1d7250, #0e3327); }
.matchbox { position: absolute; left: 26px; top: 74px; width: 122px; height: 52px;
            border: 1.5px dashed #4aa3ff; border-radius: 4px; }
.matchbox span { position: absolute; top: -17px; left: -1px; font-size: 10px;
                 color: #0b1018; background: #4aa3ff; padding: 1px 5px; border-radius: 3px; }
table { width: 100%; border-collapse: collapse; font-size: 11px; }
th { text-align: left; color: #7f92ae; font-weight: 500; padding: 5px 6px;
     border-bottom: 1px solid #2a3648; }
td { padding: 5px 6px; border-bottom: 1px solid #202b3b; color: #b9c9e0; }
.dashed { border: 1px dashed #4a5b76; background: rgba(74,163,255,.04); }
.statusbar { height: 28px; flex: none; background: #0e1420; border-top: 1px solid #2a3648;
             display: flex; align-items: center; gap: 14px; padding: 0 16px;
             font-size: 10.5px; color: #7f92ae; }
.statusbar .right { margin-left: auto; }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.grid3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px; }
.kv { display: flex; justify-content: space-between; font-size: 11.5px; padding: 5px 0; }
.kv span { color: #93a6c1; } .kv b { color: #dbe7f8; font-weight: 600; }
.smallcard { background: #0f1622; border: 1px solid #2a3648; border-radius: 8px; padding: 10px; }
.smallcard h4 { font-size: 11.5px; color: #cfe0fa; margin-bottom: 8px; }
"""


# 浏览器查看用的自适应脚本：视口明显小于设计稿时整体缩小，一次看全；
# 视口够大时 zoom=1，与无头截图的 1:1 输出完全一致。
# 同时 html 允许滚动，缩小后仍可自由上下/左右滚动作兜底。
FIT_JS = """
<script>
(function () {
  // 分页（800 高）：宽高一起约束，缩到一次看全。
  // 总览（1600 高长图）：只按宽度缩放，纵向交给滚动条，否则字会小到看不清。
  var W = 1280, H = __H__, fitHeight = __FIT_H__;
  function fit() {
    var cw = document.documentElement.clientWidth;
    var ch = document.documentElement.clientHeight;
    var s = 1;
    if (cw < W - 24 || (fitHeight && ch < H - 24)) {
      s = Math.min(cw / W, 1);
      if (fitHeight) { s = Math.min(s, ch / H); }
    }
    document.body.style.zoom = s;
  }
  fit();
  window.addEventListener('resize', fit);
})();
</script>
"""


def fit_script(height: int, *, fit_height: bool = True) -> str:
    return (
        FIT_JS.replace("__H__", str(height))
        .replace("__FIT_H__", "true" if fit_height else "false")
    )


def _tab_bar(active: int) -> str:
    out = ['<div class="tabs">']
    for i, name in enumerate(TABS):
        cls = "tab active" if i == active else "tab"
        text = f"<b>◆</b> {name}" if i == active else name
        out.append(f'<div class="{cls}">{text}</div>')
    out.append("</div>")
    return "".join(out)


def _legend(items: list[tuple[str, str, str, bool]]) -> str:
    out = ['<div class="legend"><h3>元素功能说明</h3>']
    for num, title, desc, dim in items:
        cls = "tag dim" if dim else "tag"
        out.append(
            f'<div class="leg"><span class="{cls}">{num}</span>'
            f"<div><b>{title}</b><br>{desc}</div></div>"
        )
    out.append("</div>")
    return "".join(out)


def page(idx: int, body: str, legend: list[tuple[str, str, str, bool]], subtitle: str) -> str:
    shell = (
        '<!doctype html><html><head><meta charset="utf-8"><style>'
        + CSS
        + "</style></head><body><div class=\"canvas\"><div class=\"window\">"
        '<div class="titlebar"><span class="logo">◆</span> MAA_AUTO_FGO'
        f'<span class="title-sub">· {subtitle}</span>'
        '<span class="traffic"><i style="background:#ef5d5d"></i>'
        '<i style="background:#f0b429"></i><i style="background:#43d39b"></i></span></div>'
        + _tab_bar(idx)
        + '<div class="content"><div class="main">'
        + body
        + "</div>"
        + _legend(legend)
        + "</div>"
        '<div class="statusbar"><span>● 设备就绪</span><span>PySide6 6.12</span>'
        '<span>逻辑坐标 1280×720</span><span>深色主题（可跟随系统）</span>'
        '<span class="right">M0–M6 里程碑 · 设计稿 v1</span></div>'
        "</div></div>" + fit_script(800) + "</body></html>"
    )
    return shell


# ---------------- 页面 1：连接 ----------------
CONNECTION_BODY = """
<div class="cols" style="flex:1">
  <div class="col" style="display:flex;flex-direction:column;gap:12px">
    <div class="card">
      <h3><span class="tag">1</span> 设备探测 <span class="hint">probe_default_device()</span></h3>
      <div class="row"><span class="label">自动探测</span>
        <div class="btn small ghost">扫描 MuMu / 雷电实例</div>
        <span class="pill"><i class="dot"></i>发现 2 个实例</span></div>
      <div class="row"><span class="tag">2</span><span class="label">目标设备</span>
        <div class="control">MuMu 12 · 实例 0 (127.0.0.1:16384)<span class="caret">▾</span></div>
        <span class="pill"><i class="dot"></i>在线</span></div>
      <div class="row"><span class="tag">3</span><span class="label">模拟器</span>
        <div class="control">MuMu<span class="caret">▾</span></div>
        <span class="label" style="width:52px">实例</span>
        <div class="control" style="max-width:92px">0<span class="caret">▾</span></div></div>
      <div class="row"><span class="label">手动指定</span>
        <div class="control muted">adb 地址，留空则用自动探测…</div></div>
    </div>
    <div class="card">
      <h3><span class="tag">4</span> 区服与渠道 <span class="hint">写入 pipeline_override</span></h3>
      <div class="row"><span class="label">区服</span>
        <div class="control">国服（resource/cn）<span class="caret">▾</span></div>
        <span class="label" style="width:52px">渠道</span>
        <div class="control">B 服<span class="caret">▾</span></div></div>
      <div class="row"><span class="label">game_package</span>
        <div class="control muted">com.bilibili.fgo.cn · 只读</div></div>
      <div class="note">区服决定加载 cn / jp 资源包；渠道决定启动哪个游戏包体，二者互不覆盖。</div>
    </div>
    <div class="card" style="display:flex;align-items:center;gap:14px">
      <span class="tag">5</span><div class="btn">连接并自检</div>
      <div class="btn ghost">断开</div>
      <div class="note">启动前跑 selftest，失败按分段退出码定位（2 DLL / 3 资源 / 4 interface / 5 schema / 7 headless / 8 infra）。</div>
    </div>
  </div>
  <div class="col" style="display:flex;flex-direction:column;gap:12px;max-width:330px">
    <div class="card" style="flex:1">
      <h3><span class="tag">6</span> 自检结果 <span class="hint">5 / 5 OK</span></h3>
      <div class="kv"><span>MaaFW DLL 加载</span><b class="ok">✓ OK</b></div>
      <div class="kv"><span>资源包加载</span><b class="ok">✓ OK</b></div>
      <div class="kv"><span>interface.json 解析</span><b class="ok">✓ OK</b></div>
      <div class="kv"><span>schema 校验</span><b class="ok">✓ OK</b></div>
      <div class="kv"><span>设备可连接</span><b class="ok">✓ OK</b></div>
      <div class="bar" style="margin-top:10px"><i style="width:100%"></i></div>
      <div class="note" style="margin-top:10px">失败项展开显示原因与修复建议，不只是一个叉。<br>例：schema 校验失败 → 指出具体字段与期望类型。</div>
    </div>
    <div class="card dashed">
      <h4 style="font-size:11.5px;color:#cfe0fa;margin-bottom:6px">设计约束</h4>
      <div class="note">设备不可用是「环境问题」，不计为程序失败（selftest 退出码 6）；连接页只做连通，不触发任何游戏内点击。</div>
    </div>
  </div>
</div>
"""
CONNECTION_LEGEND = [
    ("1", "自动探测", "扫描 MuMu / 雷电实例，回填设备下拉", False),
    ("2", "设备下拉 + 状态灯", "选中实例；绿灯在线、红灯不可达", False),
    ("3", "模拟器 / 实例 / 手动 adb", "覆盖探测结果，支持自定义地址", False),
    ("4", "区服与渠道", "决定资源包 cn/jp 与 game_package", False),
    ("5", "连接并自检", "跑 selftest，分段退出码定位失败", False),
    ("6", "自检结果卡", "5 项逐条 OK/FAIL + 修复建议", False),
    ("·", "状态", "待实现（docs/06 §2 连接页）", True),
]

# ---------------- 页面 2：任务 ----------------
TASKS_BODY = """
<div class="cols" style="flex:1">
  <div class="col" style="display:flex;flex-direction:column;gap:12px">
    <div class="card" style="display:flex;align-items:center;gap:12px">
      <span class="tag">1</span>
      <div><b style="font-size:12.5px">一键日常</b><div class="note">勾选登录 / 友情十连 / 种树 / 礼物盒预设组合</div></div>
      <div class="btn small" style="margin-left:auto">一键勾选</div>
      <div class="btn small ghost">清空</div>
    </div>
    <div class="card" style="flex:1">
      <h3><span class="tag">2</span> 任务列表 <span class="hint">由 interface.json 的 group 反射生成</span></h3>
      <div class="note" style="margin-bottom:6px">▼ 基础</div>
      <div class="list">
        <div class="item"><span class="chk on">✓</span><span class="tag">3</span>登录与公告处理<span class="right">M1</span></div>
        <div class="item"><span class="chk on">✓</span>回主界面<span class="right">M0</span></div>
      </div>
      <div class="note" style="margin:10px 0 6px">▼ 日常</div>
      <div class="list">
        <div class="item"><span class="chk on">✓</span>友情点十连<span class="right">M1</span></div>
        <div class="item"><span class="chk on">✓</span>礼物盒整理<span class="right">M1</span></div>
        <div class="item"><span class="chk on">✓</span>种树 / 苹果兑换<span class="right">M1</span></div>
        <div class="item"><span class="chk"></span>每日一抽（1 圣晶石）<span class="right warn">需授权</span></div>
      </div>
      <div class="note" style="margin:10px 0 6px">▼ 主线</div>
      <div class="list">
        <div class="item"><span class="chk"></span>自动推主线<span class="right">M3 · 未挂载</span></div>
      </div>
    </div>
  </div>
  <div class="col" style="display:flex;flex-direction:column;gap:12px;max-width:340px">
    <div class="card" style="flex:1">
      <h3><span class="tag">4</span> 任务选项 <span class="hint">option 反射生成</span></h3>
      <div class="row"><span class="label">战斗方式</span><div class="control">启发式自动战斗<span class="caret">▾</span></div></div>
      <div class="row"><span class="label">推进上限</span><div class="control">10 关<span class="caret">▾</span></div></div>
      <div class="row"><span class="label">体力策略</span><div class="control">不足则停止，不自动吃苹果<span class="caret">▾</span></div></div>
      <div class="row"><span class="label">助战筛选</span><div class="control">默认<span class="caret">▾</span></div></div>
      <div class="note" style="margin-top:10px">选项值写进 <b>pipeline_override</b>；新增任务或选项只改 interface.json，GUI 代码不用动。</div>
    </div>
    <div class="card" style="border-color:#7a5a1d">
      <h3 class="warn"><span class="tag amber" style="background:#a8791f">5</span> 授权门 · 每日一抽</h3>
      <div class="row"><span class="chk"></span><span style="font-size:11.5px">我已知晓本次会消耗 1 圣晶石</span></div>
      <div class="note">默认不勾选 → 任务默认跳过；开启后消耗流水写入 logs/quartz-consume.log（M1-7）。</div>
    </div>
  </div>
</div>
<div class="card" style="display:flex;align-items:center;gap:12px;flex:none">
  <span class="tag">6</span><div class="btn">开始运行</div>
  <div class="btn danger">停止</div>
  <div class="note">停止按钮常驻、任何阶段可中断（≤1s）；任务失败互相隔离，不阻塞后续子任务。</div>
  <div class="pill" style="margin-left:auto">已选 5 项</div>
</div>
"""
TASKS_LEGEND = [
    ("1", "一键日常", "勾选登录 / 友情十连 / 种树 / 礼物盒", False),
    ("2", "分组折叠", "由 interface.json 的 group 反射生成", False),
    ("3", "任务复选框", "选择本次要跑的任务，各自独立", False),
    ("4", "选项控件", "下拉 / 数字 / 开关反射生成，写 override", False),
    ("5", "授权门", "每日一抽需显式同意，默认跳过", False),
    ("6", "开始 / 停止", "常驻停止，失败隔离不阻塞", False),
    ("·", "状态", "待实现 · 依赖 M1 导航截图标定", True),
]

# ---------------- 页面 3：运行 ----------------
RUNTIME_BODY = """
<div class="cols" style="flex:1;min-height:0">
  <div class="col" style="display:flex;flex-direction:column;gap:12px;flex:1.35">
    <div class="card" style="flex:1;display:flex;flex-direction:column">
      <h3><span class="tag">1</span> 实时画面 <span class="hint">5 fps · 独立低优先级截图</span></h3>
      <div class="screen">
        <div class="labelbar">1280 × 720 · 帧 #142</div>
        <div class="enemies">
          <div class="enemy"><div style="font-size:10px;color:#b9c9e0">Rider · Lv.62</div><div class="hp"><i></i></div></div>
          <div class="enemy"><div style="font-size:10px;color:#b9c9e0">Rider · Lv.60</div><div class="hp"><i style="width:45%"></i></div></div>
          <div class="enemy"><div style="font-size:10px;color:#b9c9e0">Saber · Lv.65</div><div class="hp"><i style="width:88%"></i></div></div>
        </div>
        <div class="matchbox"><span>scene_command_selection · 0.9998</span></div>
        <div class="cards5">
          <div class="cardc r">Buster</div><div class="cardc b">Arts</div>
          <div class="cardc b">Arts</div><div class="cardc r">Buster</div><div class="cardc b">Arts</div>
        </div>
      </div>
      <div class="row" style="margin-top:10px"><span class="tag">2</span>
        <span class="chk on">✓</span><span style="font-size:11.5px">显示识别框</span>
        <span class="chk"></span><span style="font-size:11.5px">冻结画面</span>
        <div class="btn small ghost" style="margin-left:auto">保存当前帧到 captures/</div></div>
    </div>
    <div class="card" style="flex:none">
      <h3><span class="tag">4</span> 运行日志 <span class="hint">可按等级过滤</span></h3>
      <table><tr><th>时间</th><th>等级</th><th>节点</th><th>消息</th></tr>
      <tr><td>14:08:22.104</td><td class="ok">INFO</td><td>战斗-进入战斗</td><td>阶段=card 手牌 RBBRB</td></tr>
      <tr><td>14:08:22.371</td><td class="ok">INFO</td><td>auto_battle</td><td>Arts Chain：选中 3 张技击</td></tr>
      <tr><td>14:08:23.002</td><td class="warn">WARN</td><td>skill_config</td><td>slot2 从者未配置，使用默认顺序</td></tr>
      <tr><td>14:08:25.660</td><td class="ok">INFO</td><td>perceive</td><td>回合 3 / 40 · 感知 42 ms</td></tr></table>
    </div>
  </div>
  <div class="col" style="display:flex;flex-direction:column;gap:12px;max-width:300px">
    <div class="card">
      <h3><span class="tag">3</span> 运行状态</h3>
      <div class="kv"><span>当前节点</span><b>auto_battle</b></div>
      <div class="kv"><span>主线推进</span><b>3 / 10 关</b></div>
      <div class="kv"><span>本场回合</span><b>3 / 40</b></div>
      <div class="kv"><span>当前阶段</span><b class="ok">CARD 出卡</b></div>
      <div class="kv"><span>出战从者</span><b class="ok">3 / 3 已识别</b></div>
      <div class="kv"><span>单帧感知</span><b>42 ms</b></div>
      <div class="bar" style="margin-top:8px"><i style="width:30%"></i></div>
    </div>
    <div class="card" style="flex:1">
      <h3>出战从者映射</h3>
      <div class="list">
        <div class="item"><span class="pill">slot 1</span>奥尔加玛丽<span class="right">3→1→2</span></div>
        <div class="item"><span class="pill">slot 2</span>摩根<span class="right">默认</span></div>
        <div class="item"><span class="pill">slot 3</span>阿尔托莉雅<span class="right">默认</span></div>
      </div>
      <div class="note" style="margin-top:9px">由编队页自动识别（职阶+星数候选约束），技能顺序读自 config/servant_skills.json。</div>
    </div>
    <div class="card" style="flex:none;display:flex;gap:10px;align-items:center">
      <span class="tag">5</span><div class="btn danger" style="flex:1">停止运行</div>
      <div class="note">≤1s 生效</div>
    </div>
  </div>
</div>
"""
RUNTIME_LEGEND = [
    ("1", "实时截图", "5 fps 低优先级，不影响识别循环", False),
    ("2", "叠加开关", "显示识别框 / 冻结画面 / 存帧", False),
    ("3", "状态卡", "节点 / 推进 / 回合 / 阶段 / 从者识别", False),
    ("4", "日志表格", "时间戳 · 等级 · 节点 · 消息，可过滤", False),
    ("5", "停止按钮", "任意阶段常驻可中断", False),
    ("·", "从者映射", "编队自动识别 → 技能配置驱动", False),
    ("·", "状态", "待实现（运行页属 M5 正式 GUI）", True),
]

# ---------------- 页面 4：战斗配置（已实现） ----------------
CONFIG_BODY = """
<div class="card" style="flex:none;display:flex;align-items:center;gap:12px;border-color:#2f5f9e">
  <span class="tag">1</span>
  <div style="font-size:11.5px;line-height:1.6"><b>技能释放策略</b>　不配置 = 默认第 1 回合技能全开；
  之后每次技能阶段按配置顺序释放「CD 已好」的技能；同一回合内顺序生效。</div>
  <div class="pill" style="margin-left:auto">已实现</div>
</div>
<div class="cols" style="flex:1;min-height:0">
  <div class="col" style="display:flex;flex-direction:column;gap:12px">
    <div class="card" style="flex:1;display:flex;flex-direction:column">
      <h3><span class="tag">2</span> 从者检索 <span class="hint">ServantIndex.search() · 481 从者</span></h3>
      <div class="row" style="margin:0 0 10px 0">
        <div class="control">输入中文名 / 日文名 / 职阶 / ID…</div>
        <div class="btn small">搜索</div></div>
      <div class="row" style="margin-bottom:7px"><span class="tag">3</span>
        <span class="note">搜索结果（示例：阿尔托莉雅）</span></div>
      <div class="list">
        <div class="item sel"><span class="chk on">✓</span>阿尔托莉雅·潘德拉贡<span class="right">Saber · 5★ · #2</span></div>
        <div class="item">阿尔托莉雅〔Alter〕<span class="right">Saber · 4★</span></div>
        <div class="item">阿尔托莉雅·卡斯特<span class="right">Caster · 5★</span></div>
        <div class="item">阿尔托莉雅〔Lancer〕<span class="right">Lancer · 5★</span></div>
        <div class="item">谜之女主角 X<span class="right">Assassin · 5★</span></div>
        <div class="item">奥尔加玛丽<span class="right">Beast · 5★</span></div>
      </div>
      <div class="note" style="margin-top:auto;padding-top:9px">中文名来自 servant_names_cn.json；缺失时回退日文原名。</div>
    </div>
  </div>
  <div class="col" style="display:flex;flex-direction:column;gap:12px;max-width:340px">
    <div class="card" style="flex:1">
      <h3>当前从者：<b style="color:#4aa3ff">阿尔托莉雅·潘德拉贡</b></h3>
      <div class="note" style="margin-bottom:12px">设置 3 个技能的释放先后（不能有重复）</div>
      <div class="row"><span class="tag">4</span><span class="label">第 1 个释放</span>
        <div class="control">技能 2<span class="caret">▾</span></div></div>
      <div class="row"><span class="label">第 2 个释放</span>
        <div class="control">技能 1<span class="caret">▾</span></div></div>
      <div class="row"><span class="label">第 3 个释放</span>
        <div class="control">技能 3<span class="caret">▾</span></div></div>
      <div class="note" style="margin-top:12px;border-left:2px solid #4aa3ff;padding-left:9px">
        当前顺序 <b class="ok">2 → 1 → 3</b>；保存时校验不重复，运行时过滤 CD 中技能。</div>
      <div class="row" style="margin-top:16px"><span class="tag">5</span>
        <div class="btn small">保存配置</div><div class="btn small ghost">清除配置</div></div>
      <div class="note" style="margin-top:9px">写入 config/servant_skills.json；清除后恢复默认 (1,2,3)。</div>
    </div>
    <div class="card dashed">
      <h4 style="font-size:11.5px;color:#8fa0b8;margin-bottom:8px"><span class="tag dim">6</span> 二期规划（虚线 = 未实现）</h4>
      <div class="note">编队六宫格 · 御主礼装选择 · 助战筛选 · 回合动作表 · 保存前 schema 校验<br>
      <span class="warn">技术选型偏离：</span>docs/08 原计划 pywebview+Vue 独立窗口，现合并进 PySide6 主窗口。</div>
    </div>
  </div>
</div>
"""
CONFIG_LEGEND = [
    ("1", "策略说明卡", "默认第 1 回合全开，之后按序放 CD 好的", False),
    ("2", "搜索框", "中文名 / 日文名 / 职阶 / ID", False),
    ("3", "从者列表", "中文名 + 职阶 + 星数，选中载入配置", False),
    ("4", "顺序下拉 ×3", "技能释放先后，保存时校验不重复", False),
    ("5", "保存 / 清除", "写 config/servant_skills.json / 恢复默认", False),
    ("6", "二期规划", "编队六宫格 / 回合表（未实现）", True),
    ("·", "唯一已实现", "app/window.py · 其余 4 页为设计稿", False),
]

# ---------------- 页面 5：调试 ----------------
DEBUG_BODY = """
<div class="grid2" style="flex:1;min-height:0">
  <div class="card" style="display:flex;flex-direction:column">
    <h3><span class="tag">1</span> 单节点试跑 <span class="hint">只跑识别，不点击</span></h3>
    <div class="row"><div class="control">战斗-进入战斗</div><div class="btn small">试跑</div></div>
    <div class="smallcard" style="margin-top:10px;flex:1">
      <h4>识别结果</h4>
      <div class="kv"><span>模板</span><b>scene_command_selection</b></div>
      <div class="kv"><span>分值</span><b class="ok">0.9998</b></div>
      <div class="kv"><span>匹配框</span><b>[1102, 552, 42, 40]</b></div>
      <div class="kv"><span>点击点</span><b>(1123, 572)</b></div>
      <div class="kv"><span>OCR 文本</span><b class="note">（该节点无 OCR）</b></div>
      <div class="kv"><span>耗时</span><b>18 ms</b></div>
    </div>
  </div>
  <div class="card" style="display:flex;flex-direction:column">
    <h3><span class="tag">2</span> 阈值扫描 <span class="hint">定位误命中</span></h3>
    <table><tr><th>节点 / 模板</th><th>分值</th><th>阈值</th><th>判定</th></tr>
      <tr><td>scene_command_selection</td><td class="ok">0.9998</td><td>0.98</td><td class="ok">HIT</td></tr>
      <tr><td>scene_main_battle</td><td>0.8845</td><td>0.98</td><td>miss</td></tr>
      <tr><td>main_ui</td><td>0.5612</td><td>0.90</td><td>miss</td></tr>
      <tr><td>login/点击屏幕</td><td>0.4310</td><td>0.90</td><td>miss</td></tr>
      <tr><td>battle_attack</td><td>0.3988</td><td>0.90</td><td>miss</td></tr></table>
    <div class="note" style="margin-top:10px">按分值排序输出全部节点，用于判断「噪声底」与「真命中」的间距是否够大。</div>
  </div>
</div>
<div class="grid3" style="flex:none">
  <div class="card">
    <h3><span class="tag">3</span> 语料计数 <span class="hint">§3.1</span></h3>
    <div class="kv"><span>verified 帧</span><b class="warn">8 / 40</b></div>
    <div class="bar amber" style="margin:4px 0 9px"><i style="width:20%"></i></div>
    <div class="kv"><span>battle 域</span><b class="warn">4 / 25</b></div>
    <div class="bar amber" style="margin:4px 0 9px"><i style="width:16%"></i></div>
    <div class="kv"><span>负样本占比</span><b class="ok">100% ✓</b></div>
    <div class="note" style="margin-top:6px">计数门 1/3 → 待补 21 张 battle 帧、复核 32 帧</div>
  </div>
  <div class="card">
    <h3><span class="tag">4</span> 零容忍回放</h3>
    <div class="kv"><span>语料断言</span><b>209</b></div>
    <div class="kv"><span>失败</span><b class="ok">0</b></div>
    <div class="kv"><span>规则</span><b>任一失败即 FAIL</b></div>
    <div class="row" style="margin-top:10px"><div class="btn small">跑回放</div>
      <div class="btn small ghost">--merge 追加帧</div></div>
    <div class="note" style="margin-top:6px">tools/replay_corpus.py · 人工标注用 --merge 保留</div>
  </div>
  <div class="card">
    <h3><span class="tag">5</span> 过程判据 <span class="hint">§3.2</span></h3>
    <div class="note">阶段误判 0 · 重试耗尽 0 · 回合 ≤ max · 结束态非 unknown · 非法动作 0 · 感知 P95 ≤ 250 ms · 3T 55–80 s</div>
    <div class="row" style="margin-top:9px"><div class="btn small ghost">评估 run.jsonl</div></div>
  </div>
</div>
<div class="card" style="flex:none;display:flex;align-items:center;gap:12px">
  <span class="tag">6</span><div class="btn ghost">导出诊断包</div>
  <div class="note">日志 + 脱敏配置 + 截图（F11 / M5-5）；一键打包用于问题上报，不含账号信息。</div>
  <div class="pill off" style="margin-left:auto"><i class="dot red"></i>待实现</div>
</div>
"""
DEBUG_LEGEND = [
    ("1", "单节点试跑", "只跑识别：分值 / 框 / OCR / 点击点", False),
    ("2", "阈值扫描", "全节点分值排序，定位误命中", False),
    ("3", "语料计数", "verified 8/40 · battle 4/25 · 负样本", False),
    ("4", "零容忍回放", "任一断言失败即 FAIL（已有 CLI）", False),
    ("5", "§3.2 评估", "七项过程判据（已有 CLI）", False),
    ("6", "诊断包导出", "日志 + 脱敏配置 + 截图", True),
    ("·", "待拍板", "验收工具是否留在调试页，或独立成页", True),
]

PAGES = [
    (CONNECTION_BODY, CONNECTION_LEGEND, "设备连接"),
    (TASKS_BODY, TASKS_LEGEND, "任务编排"),
    (RUNTIME_BODY, RUNTIME_LEGEND, "运行监控"),
    (CONFIG_BODY, CONFIG_LEGEND, "战斗配置"),
    (DEBUG_BODY, DEBUG_LEGEND, "识别调试与验收"),
]

OVERVIEW_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
html { overflow: auto; min-height: 100%;
       background: radial-gradient(circle at 20% 0%, #1b2a44 0%, #0b1018 60%); }
body { width: 1280px; min-height: 1600px;
       font-family: "Microsoft YaHei", "Segoe UI", sans-serif; color: #e6edf7; }
.wrap { padding: 28px 26px; }
h1 { font-size: 25px; letter-spacing: 1px; }
.sub { font-size: 12.5px; color: #8fa0b8; margin: 7px 0 20px; line-height: 1.7; }
.chips { display: flex; gap: 9px; margin-bottom: 20px; }
.chip { font-size: 11.5px; padding: 5px 11px; border-radius: 20px; border: 1px solid #34435c;
        background: #18212f; color: #b9c9e0; }
.chip.hi { border-color: #4aa3ff; color: #dce9ff; background: #1b3355; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
.cell { background: #131a26; border: 1px solid #34435c; border-radius: 10px; padding: 11px; }
.cell h2 { font-size: 13px; margin-bottom: 8px; color: #cfe0fa; }
.cell h2 span { color: #7f92ae; font-weight: 400; font-size: 11px; }
.cell img { width: 100%; display: block; border-radius: 6px; border: 1px solid #2a3648; }
.cell p { font-size: 11px; color: #8fa0b8; margin-top: 8px; line-height: 1.6; }
.summary { background: #18212f; border: 1px solid #2a3648; border-radius: 10px; padding: 14px 16px; }
.summary h2 { font-size: 13px; color: #cfe0fa; margin-bottom: 9px; }
.summary ul { margin-left: 18px; font-size: 11.5px; color: #a9bbd3; line-height: 1.9; }
"""


def overview_html(out_dir: Path) -> str:
    captions = [
        ("① 连接页", "设备探测 · 区服/渠道 · 自检结果", "5 项自检分段退出码；只做连通，不触发游戏内点击"),
        ("② 任务页", "任务勾选 · 反射生成选项 · 授权门", "新增任务只改 interface.json，GUI 不用动"),
        ("③ 运行页", "实时画面 · 状态卡 · 日志 · 停止", "停止按钮常驻；从者映射由编队自动识别带入"),
        ("④ 战斗配置页（已实现）", "从者检索 · 技能顺序 · 保存/清除", "唯一已实现页面 app/window.py；虚线为二期规划"),
        ("⑤ 调试页", "单节点试跑 · 语料回放 · 过程判据", "把 M2 验收门（verified/golden/回放）放进 GUI"),
    ]
    cells = []
    for (title, tagline, desc), stem in zip(captions, TAB_FILES):
        cells.append(
            '<div class="cell"><h2>' + title + ' <span>· ' + tagline + "</span></h2>"
            f'<img src="{stem}.png"><p>{desc}</p></div>'
        )
    cells.append(
        '<div class="summary"><h2>待拍板的三个设计决策</h2><ul>'
        "<li><b>页签数量</b>：docs/06 规划 4 页、docs/08 把编辑器设为独立 pywebview+Vue 窗口；本稿合并为 5 页签主窗口（同进程、无 IPC、无 Node 构建）。</li>"
        "<li><b>调试页范围</b>：语料回放 / §3.2 验收是否留在调试页，还是独立「验收」页或纯 CLI。</li>"
        "<li><b>主题</b>：本稿为深色；正式 GUI 可跟随系统主题或固定深色。</li>"
        "<li><b>实现状态</b>：仅第 4 页已实现；其余 4 页属 M5 正式 GUI，当前为设计稿。</li>"
        "</ul></div>"
    )
    return (
        '<!doctype html><html><head><meta charset="utf-8"><style>'
        + OVERVIEW_CSS
        + '</style></head><body><div class="wrap">'
        "<h1>MAA_AUTO_FGO · 主窗口 UI 布局设计稿 v1</h1>"
        '<div class="sub">PySide6 桌面窗口 · 5 个页签 · 1280×800 设计画布 · '
        "每张分页右侧「元素功能说明」逐项标注控件编号与用途<br>"
        "依据：docs/06 GUI 与打包分发 §2、docs/08 战斗方案编辑器、docs/09 F10、当前 app/window.py 实现</div>"
        '<div class="chips"><span class="chip hi">5 页签主窗口</span>'
        '<span class="chip">M0 连接自检</span><span class="chip">M1 任务编排</span>'
        '<span class="chip">M2 战斗引擎</span><span class="chip">M5 正式 GUI</span>'
        '<span class="chip">深色主题</span></div>'
        '<div class="grid">' + "".join(cells) + "</div></div>"
        + fit_script(1600, fit_height=False)
        + "</body></html>"
    )


def find_browser() -> Path:
    for p in CHROME_CANDIDATES:
        if p.is_file():
            return p
    raise RuntimeError("未找到 Chrome / Edge，无法渲染 PNG")


def shoot(browser: Path, html: Path, png: Path, height: int) -> None:
    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-first-run",
        "--disable-extensions",
        "--allow-file-access-from-files",
        "--hide-scrollbars",
        "--force-device-scale-factor=1",
        "--virtual-time-budget=2500",
        f"--window-size=1280,{height}",
        f"--screenshot={png}",
        html.as_uri(),
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=90)
    if not png.is_file():
        raise RuntimeError(f"截图失败 {html.name}: {proc.stderr.decode('utf-8', 'ignore')[-400:]}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "docs" / "ui-mockups"))
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    browser = find_browser()
    print(f"渲染器: {browser}")

    for i, (body, legend, subtitle) in enumerate(PAGES):
        stem = TAB_FILES[i]
        html = out / f"{stem}.html"
        png = out / f"{stem}.png"
        html.write_text(page(i, body, legend, subtitle), encoding="utf-8")
        shoot(browser, html, png, 800)
        print(f"  {png.name}")

    ov_html = out / "00_overview.html"
    ov_png = out / "00_overview.png"
    ov_html.write_text(overview_html(out), encoding="utf-8")
    shoot(browser, ov_html, ov_png, 1600)
    print(f"  {ov_png.name}")

    import struct  # noqa: PLC0415

    for png in sorted(out.glob("*.png")):
        head = png.read_bytes()[:24]
        w, h = struct.unpack(">II", head[16:24])
        print(f"  {png.name:24} {w}×{h}  {png.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
