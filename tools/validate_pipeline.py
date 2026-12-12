"""Pipeline 静态校验。不依赖设备，也不依赖 MaaFW。

检查项见 docs/adr/ADR-004-静态检查分档.md：
  1. JSON 可解析
  2. next / on_error 引用完整（无悬空）
  3. 覆盖链：cn/jp 里的节点名必须在 base 中存在
  4. sub_name 全局唯一
  5. 单文件节点数上限
  6. 自环按节点类型分档
  7. custom_action / custom_recognition 名字必须在 AST 扫描出的注册集内
  8. 危险模板不得被 Click 节点引用
  9. 模板文件存在（可解码检查需 cv2，缺失时降级为仅存在性）

用法：
    python tools/validate_pipeline.py --strict
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_NODES_PER_FILE = 30

# 动作类型 -> 是否允许自环
SELF_LOOP_ALLOWED = {"DoNothing"}
SELF_LOOP_FORBIDDEN = {"Click", "Swipe", "Custom", "Key", "Text", "StartApp", "StopApp"}


@dataclass
class Issue:
    level: str  # error / warn
    where: str
    message: str

    def __str__(self) -> str:
        return f"[{self.level.upper():5}] {self.where}: {self.message}"


def _iter_pipeline_files(resource_root: Path) -> list[Path]:
    return sorted(resource_root.glob("*/pipeline/*.json"))


def _load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None if exc else None


def _action_type(node: dict) -> str:
    action = node.get("action")
    if action is None:
        return "DoNothing"
    if isinstance(action, str):
        return action
    if isinstance(action, dict):
        return str(action.get("type", "DoNothing"))
    return "DoNothing"


def _recognition_type(node: dict) -> str:
    reco = node.get("recognition")
    if reco is None:
        return "DirectHit"
    if isinstance(reco, str):
        return reco
    if isinstance(reco, dict):
        return str(reco.get("type", "DirectHit"))
    return "DirectHit"


def _collect_sub_names(recognition: object, out: list[str], where: str, issues: list[Issue]) -> None:
    if not isinstance(recognition, dict):
        return
    param = recognition.get("param") or {}
    for key in ("all_of", "any_of"):
        items = param.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            sub = item.get("sub_name")
            if not sub:
                issues.append(Issue("error", where, f"{key} 的子项缺少 sub_name"))
            else:
                out.append(sub)
            _collect_sub_names(item.get("recognition"), out, where, issues)


def _collect_templates(recognition: object) -> list[str]:
    templates: list[str] = []
    if not isinstance(recognition, dict):
        return templates
    param = recognition.get("param") or {}
    value = param.get("template")
    if isinstance(value, str):
        templates.append(value)
    elif isinstance(value, list):
        templates.extend(str(v) for v in value)
    for key in ("all_of", "any_of"):
        for item in param.get(key) or []:
            if isinstance(item, dict):
                templates.extend(_collect_templates(item.get("recognition")))
    return templates


def _iter_params(recognition: object) -> "list[dict]":
    params: list[dict] = []
    if not isinstance(recognition, dict):
        return params
    param = recognition.get("param")
    if isinstance(param, dict):
        params.append(param)
        for key in ("all_of", "any_of"):
            for item in param.get(key) or []:
                if isinstance(item, dict):
                    params.extend(_iter_params(item.get("recognition")))
    return params


def _has_green_mask(recognition: object, template: str) -> bool:
    for param in _iter_params(recognition):
        value = param.get("template")
        names = [value] if isinstance(value, str) else list(value or [])
        if template in names:
            return bool(param.get("green_mask"))
    return False


def _template_exists(resource_root: Path, pack_dir: Path, template: str) -> bool:
    """模板可能只存在于覆盖层（例如中文标题只在 cn/image 里）。

    所以不能只查当前 pack，要查所有已加载 pack 的 image 目录。
    """
    if (pack_dir / "image" / template).is_file():
        return True
    for other in resource_root.iterdir():
        if other.is_dir() and (other / "image" / template).is_file():
            return True
    return False


def _green_templates(path: Path | None) -> dict[str, float]:
    """从 templates.json 读出所有需要绿幕掩码的模板。"""
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    out: dict[str, float] = {}
    for name, meta in (data.get("templates") or {}).items():
        if isinstance(meta, dict) and meta.get("green_mask"):
            out[name] = float(meta.get("green_ratio") or 0.0)
    return out


def _forbidden_templates(path: Path | None) -> set[str]:
    """forbidden.json 的 templates 既可能是字符串数组，也可能是带 path 的对象数组。"""
    if path is None or not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    out: set[str] = set()
    for item in data.get("templates") or []:
        if isinstance(item, str):
            out.add(item)
        elif isinstance(item, dict) and item.get("path"):
            out.add(str(item["path"]))
    return out


def _template_thresholds(path: Path | None) -> dict[str, float | None]:
    """读出模板清单里每个模板的阈值（None = 未标定）。"""
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    out: dict[str, float | None] = {}
    for name, meta in (data.get("templates") or {}).items():
        if isinstance(meta, dict):
            out[name] = meta.get("threshold")
    return out


def _uncalibrated_templates(path: Path | None) -> dict[str, str]:
    """读出所有「已登记但阈值未标定」的模板。

    `threshold` 为 null 的模板**永远不会命中**（matcher 里 score >= threshold 恒为假）。
    这类模板最危险：不报错、只是不工作，很容易被当成「识别能力不足」去查错方向。
    """
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    out: dict[str, str] = {}
    for name, meta in (data.get("templates") or {}).items():
        if not isinstance(meta, dict):
            continue
        if meta.get("threshold") is None:
            out[name] = str(meta.get("status", "unknown"))
    return out


def scan_registered_actions(custom_dir: Path) -> tuple[set[str], set[str]]:
    """AST 扫描装饰器注册名，不 import 任何模块。

    支持：
        @custom_action("name")
        @custom_recognition("name")
        resource.register_custom_action("name", ...)
    """
    actions: set[str] = set()
    recognitions: set[str] = set()

    if not custom_dir.is_dir():
        return actions, recognitions

    for path in custom_dir.rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = ""
                if isinstance(func, ast.Attribute):
                    name = func.attr
                elif isinstance(func, ast.Name):
                    name = func.id
                if name in ("custom_action", "register_custom_action") and node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        actions.add(arg.value)
                elif name in ("custom_recognition", "register_custom_recognition") and node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        recognitions.add(arg.value)
    return actions, recognitions


def _option_override_targets(interface: dict) -> list[tuple[str, str]]:
    """收集 option 的 pipeline_override 目标节点名。

    返回 `[(选项名/分支名, 目标节点), ...]`。`pipeline_override` 的 key 是
    **节点名**，不是任意字符串——写成不存在的节点时 MaaFW 不会报错，只是
    静默不生效。实测 interface.json 的 6 个选项全部踩了这个坑。
    """
    out: list[tuple[str, str]] = []
    for name, option in (interface.get("option") or {}).items():
        if not isinstance(option, dict):
            continue
        for case in option.get("cases") or []:
            if not isinstance(case, dict):
                continue
            for target in case.get("pipeline_override") or {}:
                out.append((f"{name}/{case.get('name', '-')}", str(target)))
        for target in option.get("pipeline_override") or {}:
            out.append((f"{name}(input)", str(target)))
    return out


def validate(
    resource_root: Path,
    *,
    strict: bool = False,
    custom_dir: Path | None = None,
    safety_file: Path | None = None,
    templates_file: Path | None = None,
    interface_file: Path | None = None,
) -> list[Issue]:
    issues: list[Issue] = []
    files = _iter_pipeline_files(resource_root)
    if not files:
        issues.append(Issue("error", str(resource_root), "没有任何 */pipeline/*.json"))
        return issues

    # 按资源包分组：base 与 cn/jp
    by_pack: dict[str, dict[str, dict]] = {}
    for path in files:
        pack = path.parents[1].name
        path.read_text(encoding="utf-8")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            issues.append(Issue("error", str(path), f"JSON 解析失败: {exc}"))
            continue
        if not isinstance(data, dict):
            issues.append(Issue("error", str(path), "顶层必须是对象"))
            continue
        if len(data) > MAX_NODES_PER_FILE:
            issues.append(
                Issue("warn", str(path), f"节点数 {len(data)} 超过建议上限 {MAX_NODES_PER_FILE}")
            )
        by_pack.setdefault(pack, {}).update(data)

    base_nodes = by_pack.get("base", {})
    all_names = {name for nodes in by_pack.values() for name in nodes}

    # 覆盖链：cn/jp 的节点名必须在 base 中存在
    for pack, nodes in by_pack.items():
        if pack == "base":
            continue
        for name in nodes:
            if name not in base_nodes:
                issues.append(
                    Issue("error", pack, f"节点 {name!r} 在 base 中不存在，覆盖会静默失效")
                )

    # interface.json 的任务入口必须在 pipeline 里存在。
    #
    # 实测踩过：interface.json 里写 entry="主线调度" / "日常调度"，
    # 但 pipeline 里根本没有这两个节点——点任务直接报 entry not found，
    # 而 validate_pipeline 全绿（它当时只管「节点之间引用的完整性」，管不到入口）。
    # 入口缺失是**运行时才炸**的洞，静态校验必须兜住。
    interface_file = interface_file or ROOT / "interface.json"
    if interface_file.is_file():
        try:
            interface = json.loads(interface_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            issues.append(Issue("error", str(interface_file), f"JSON 解析失败: {exc}"))
            interface = {}
        for task in interface.get("task", []) or []:
            if not isinstance(task, dict):
                continue
            entry = task.get("entry")
            if not entry:
                continue
            if entry not in all_names:
                issues.append(
                    Issue(
                        "error",
                        str(interface_file),
                        f"任务 {task.get('name')!r} 的 entry {entry!r} 在 pipeline 里不存在"
                        f"——点这个任务会直接报 entry not found。",
                    )
                )

        # 任务的 option 引用必须存在；否则选中这个任务的配置项会静默消失。
        option_names = set((interface.get("option") or {}).keys())
        for task in interface.get("task", []) or []:
            if not isinstance(task, dict):
                continue
            for option_name in task.get("option") or []:
                if option_name not in option_names:
                    issues.append(
                        Issue(
                            "error",
                            str(interface_file),
                            f"任务 {task.get('name')!r} 引用了不存在的选项 {option_name!r}。",
                        )
                    )

        # option 的 pipeline_override 目标必须存在；否则选中后完全不生效。
        for label, target in _option_override_targets(interface):
            if target not in all_names:
                issues.append(
                    Issue(
                        "error",
                        str(interface_file),
                        f"选项 {label!r} 的 pipeline_override 指向不存在的节点 {target!r}"
                        f"——MaaFW 不会报错，但这个选项选中后不会生效。",
                    )
                )

    actions, recognitions = scan_registered_actions(custom_dir or ROOT / "agent" / "custom")

    forbidden: set[str] = set()
    if safety_file and safety_file.is_file():
        forbidden = _forbidden_templates(safety_file)
    green_required = _green_templates(
        templates_file or resource_root / "base" / "templates.json"
    )

    sub_names: dict[str, str] = {}

    # 被 pipeline 引用、但阈值未标定的模板 → error（永远不命中，且不报错）
    uncalibrated = _uncalibrated_templates(
        templates_file or resource_root / "base" / "templates.json"
    )
    if uncalibrated:
        referenced: set[str] = set()
        for nodes in by_pack.values():
            for node in nodes.values():
                if not isinstance(node, dict):
                    continue
                for template in _collect_templates(node.get("recognition")):
                    referenced.add(template)
        for template in sorted(referenced & set(uncalibrated)):
            issues.append(
                Issue(
                    "error",
                    str(templates_file or resource_root / "base" / "templates.json"),
                    f"模板 {template!r} 被 pipeline 引用但 threshold 未标定"
                    f"（status={uncalibrated[template]}），运行时永远不会命中。"
                    f"请补测判别力并标定阈值，或从 pipeline 中移除引用。",
                )
            )

    # pipeline 里的 threshold 参数与 templates.json 不一致 → error
    # 两条执行路径（MaaFW C++ 与本项目 Python matcher）取阈值的来源不同：
    # pipeline 用 recognition.param.threshold，Python matcher 只认清单里的 threshold。
    # 两处不一致会导致「同一个节点在两边行为不同」，很难查。
    thresholds = _template_thresholds(
        templates_file or resource_root / "base" / "templates.json"
    )
    for pack, nodes in by_pack.items():
        for name, node in nodes.items():
            if not isinstance(node, dict):
                continue
            for param in _iter_params(node.get("recognition")):
                tpl_name = param.get("template")
                if not isinstance(tpl_name, str) or tpl_name not in thresholds:
                    continue
                pipe_th = param.get("threshold")
                spec_th = thresholds[tpl_name]
                if spec_th is None:
                    continue
                if isinstance(pipe_th, (int, float)) and abs(float(pipe_th) - float(spec_th)) > 1e-6:
                    issues.append(
                        Issue(
                            "error",
                            f"{pack}/{name}",
                            f"模板 {tpl_name!r} 的阈值两处不一致："
                            f"pipeline recognition.param.threshold={pipe_th}，"
                            f"templates.json threshold={spec_th}。"
                            f"Python matcher 只认清单里的值，两条路径会表现不同。",
                        )
                    )

    # 白字掩码模板必须显式指定 method。
    #
    # 实机踩过（2026-11-10）：白字模板（white_mask=true）如果 method 走默认的 auto，
    # 会落到 CCORR_NORMED——它被画面里的**其它白块**拉满，负样本也能到 0.9994，
    # 等于完全没有判别力。后果是实机在助战页反复点「点击屏幕」，把助战位的从者点掉了。
    #
    # matcher 的注释里本来就写着「白字模板要换成 CCOEFF_NORMED」，是清单漏了。
    # 这里把它钉死：白字模板只允许 ccoeff / sqdiff。
    manifest_path = templates_file or resource_root / "base" / "templates.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8")).get("templates", {})
        except json.JSONDecodeError:
            manifest = {}
        for name, meta in manifest.items():
            if not isinstance(meta, dict) or not meta.get("white_mask"):
                continue
            method = str(meta.get("method") or "auto")
            if method in ("ccoeff", "sqdiff"):
                continue
            issues.append(
                Issue(
                    "error",
                    str(manifest_path),
                    f"模板 {name!r} 是白字掩码（white_mask=true）但 method={method!r}。"
                    f"白字掩码必须显式写 method=ccoeff（先减均值再算相关）——"
                    f"默认的 auto 在有掩码时走 CCORR_NORMED，会被画面里的其它白块拉满，"
                    f"实测负样本也能到 0.9994，等于没有判别力。",
                )
            )

    for pack, nodes in by_pack.items():
        for name, node in nodes.items():
            where = f"{pack}/{name}"
            if not isinstance(node, dict):
                issues.append(Issue("error", where, "节点必须是对象"))
                continue

            action_type = _action_type(node)
            reco_type = _recognition_type(node)

            # 引用完整性
            for field in ("next", "on_error"):
                targets = node.get(field)
                if targets is None:
                    continue
                if isinstance(targets, str):
                    targets = [targets]
                if not isinstance(targets, list):
                    issues.append(Issue("error", where, f"{field} 必须是数组或字符串"))
                    continue
                for target in targets:
                    if target and target not in all_names:
                        issues.append(Issue("error", where, f"{field} 指向不存在的节点 {target!r}"))

            # 自环分档
            next_list = node.get("next")
            if isinstance(next_list, str):
                next_list = [next_list]
            if isinstance(next_list, list) and name in next_list:
                if action_type in SELF_LOOP_FORBIDDEN:
                    issues.append(Issue("error", where, f"{action_type} 节点禁止自环"))
                elif action_type in SELF_LOOP_ALLOWED:
                    if not node.get("rate_limit") or node.get("times") is None:
                        issues.append(
                            Issue("error", where, "DoNothing 自环必须同时有 rate_limit 与有限的 times")
                        )

            # custom 注册名
            action = node.get("action")
            if isinstance(action, dict) and action.get("type") == "Custom":
                param = action.get("param") or {}
                custom_action = param.get("custom_action")
                if custom_action and custom_action not in actions:
                    issues.append(
                        Issue("error", where, f"custom_action {custom_action!r} 未在 agent/custom 中注册")
                    )
                # custom_action_param 必须是 JSON 对象，不能是字符串。
                #
                # 实机踩过（2026-11-10）：写成 JSON 字符串时框架会再编码一次，
                # Python 侧 json.loads 拿到的是**字符串**而不是字典 ——
                # auto_battle 崩 'str' object has no attribute 'get'，
                # select_support 静默退回「任意一条」，identify_formation 退回默认 3 格。
                # 三种表现同一个根因，只能靠静态校验兜住。
                raw_param = param.get("custom_action_param")
                if isinstance(raw_param, str):
                    issues.append(
                        Issue(
                            "error",
                            where,
                            f"custom_action_param 写成了字符串（{raw_param[:40]!r}...）。"
                            f"必须是 **JSON 对象**，例如 "
                            f'{{"custom_action_param": {{"max_turns": 40}}}}。'
                            f"写成字符串会被框架双重编码，Python 侧 json.loads 拿到字符串。",
                        )
                    )

            recognition = node.get("recognition")
            if isinstance(recognition, dict) and recognition.get("type") == "Custom":
                param = recognition.get("param") or {}
                custom_reco = param.get("custom_recognition")
                if custom_reco and custom_reco not in recognitions:
                    issues.append(
                        Issue("error", where, f"custom_recognition {custom_reco!r} 未在 agent/custom 中注册")
                    )

            # sub_name 唯一
            found: list[str] = []
            _collect_sub_names(recognition, found, where, issues)
            for sub in found:
                if sub in sub_names:
                    issues.append(
                        Issue("error", where, f"sub_name {sub!r} 与 {sub_names[sub]} 重复")
                    )
                else:
                    sub_names[sub] = where

            # 危险模板
            if action_type == "Click":
                for template in _collect_templates(recognition):
                    if template in forbidden:
                        issues.append(
                            Issue("error", where, f"Click 引用了危险模板 {template!r}")
                        )

            # 模板文件存在性 + 绿幕掩码一致性
            pack_dir = resource_root / pack
            for template in _collect_templates(recognition):
                if not _template_exists(resource_root, pack_dir, template):
                    level = "error" if strict else "warn"
                    issues.append(Issue(level, where, f"模板文件不存在: {template}"))
                    continue

                # 绿幕模板必须显式声明 green_mask。漏写的后果是分值从 0.99 掉到 0.42，
                # 表现是「永远识别不到」，不报任何错——只能靠这条静态检查兜住。
                if template in green_required and not _has_green_mask(recognition, template):
                    issues.append(
                        Issue(
                            "error",
                            where,
                            f"模板 {template!r} 是绿幕抠图（{green_required[template]:.0%}），"
                            f"但 recognition 未设置 green_mask=true，运行时会永远匹配不上",
                        )
                    )

    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--resource", default=str(ROOT / "assets" / "resource"))
    parser.add_argument("--custom", default=str(ROOT / "agent" / "custom"))
    parser.add_argument("--safety", default=str(ROOT / "assets" / "safety" / "forbidden.json"))
    parser.add_argument("--interface", default=str(ROOT / "interface.json"))
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)

    issues = validate(
        Path(args.resource),
        strict=args.strict,
        custom_dir=Path(args.custom),
        safety_file=Path(args.safety),
        interface_file=Path(args.interface),
    )

    errors = [i for i in issues if i.level == "error"]
    for issue in issues:
        print(issue)
    print(f"\n{len(errors)} error(s), {len(issues) - len(errors)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
