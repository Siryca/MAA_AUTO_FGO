"""静态校验器测试：绿幕掩码守卫。

这条守卫防的是最隐蔽的一类静默失败：pipeline 里用了绿幕抠图模板却没写
green_mask，运行时分值从 0.99 掉到 0.42，表现为「这个节点永远不进」，
不报错、不崩溃，只能靠人盯着日志怀疑人生。
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.validate_pipeline import validate  # noqa: E402

REAL_IMAGE = ROOT / "assets" / "resource" / "cn" / "image" / "菜单.png"


class TestGreenMaskGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="maafgo_val_"))
        base = self.tmp / "base"
        (base / "pipeline").mkdir(parents=True)
        (base / "image").mkdir(parents=True)
        shutil.copy(REAL_IMAGE, base / "image" / "菜单.png")

        # 只声明这一个绿幕模板，避免依赖完整清单
        (base / "templates.json").write_text(
            json.dumps(
                {
                    "templates": {
                        "菜单.png": {
                            "layer": "base",
                            "threshold": 0.99,
                            "green_mask": True,
                            "green_ratio": 0.35,
                        }
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_pipeline(self, node: dict) -> None:
        (self.tmp / "base" / "pipeline" / "t.json").write_text(
            json.dumps({"节点": node}, ensure_ascii=False), encoding="utf-8"
        )

    def _issues(self):
        return validate(
            self.tmp,
            strict=True,
            custom_dir=self.tmp / "nocustom",
            templates_file=self.tmp / "base" / "templates.json",
        )

    def test_missing_green_mask_is_error(self):
        self._write_pipeline(
            {
                "recognition": {
                    "type": "TemplateMatch",
                    "param": {"template": "菜单.png", "threshold": 0.99},
                },
                "action": {"type": "Click"},
            }
        )
        issues = self._issues()
        msgs = [i.message for i in issues]
        self.assertTrue(
            any("green_mask" in m for m in msgs),
            f"应当报出 green_mask 缺失，实际 issues={msgs}",
        )

    def test_with_green_mask_passes(self):
        self._write_pipeline(
            {
                "recognition": {
                    "type": "TemplateMatch",
                    "param": {"template": "菜单.png", "threshold": 0.99, "green_mask": True},
                },
                "action": {"type": "Click"},
            }
        )
        msgs = [i.message for i in self._issues()]
        self.assertFalse([m for m in msgs if "green_mask" in m], f"不该报错，实际 {msgs}")


class TestUncalibratedTemplateGuard(unittest.TestCase):
    """阈值未标定的模板被引用 → 必须报错。

    这类模板**永远不会命中**（matcher 里 `score >= threshold > 0`，threshold 为 null
    时恒为假），而且不报错、不崩溃——实测「助战选择界面标记.png」就是这样，
    导航走到助战页后状态机不认终点，连点 22 次「画面未识别」。
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="maafgo_val2_"))
        base = self.tmp / "base"
        (base / "pipeline").mkdir(parents=True)
        (base / "image").mkdir(parents=True)
        shutil.copy(REAL_IMAGE, base / "image" / "菜单.png")
        (base / "templates.json").write_text(
            json.dumps(
                {
                    "templates": {
                        "菜单.png": {
                            "layer": "base",
                            "threshold": 0.99,
                            "green_mask": True,
                            "green_ratio": 0.35,
                        },
                        "死模板.png": {"layer": "cn", "status": "unverified"},
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_pipeline(self, node: dict) -> None:
        (self.tmp / "base" / "pipeline" / "t.json").write_text(
            json.dumps({"节点": node}, ensure_ascii=False), encoding="utf-8"
        )

    def _issues(self):
        return validate(self.tmp, strict=True, templates_file=self.tmp / "base" / "templates.json")

    def test_uncalibrated_template_reported(self):
        self._write_pipeline(
            {
                "recognition": {"type": "TemplateMatch", "param": {"template": "死模板.png"}},
                "action": {"type": "Click"},
            }
        )
        msgs = [i.message for i in self._issues()]
        self.assertTrue(
            any("未标定" in m for m in msgs),
            f"应当报出阈值未标定，实际 issues={msgs}",
        )

    def test_threshold_mismatch_reported(self):
        """pipeline 里的 threshold 与清单不一致 → 必须报错（两条路径行为会不同）。"""
        self._write_pipeline(
            {
                "recognition": {
                    "type": "TemplateMatch",
                    "param": {"template": "菜单.png", "threshold": 0.5},
                },
                "action": {"type": "Click"},
            }
        )
        msgs = [i.message for i in self._issues()]
        self.assertTrue(
            any("阈值两处不一致" in m for m in msgs),
            f"应当报出阈值不一致，实际 issues={msgs}",
        )

    def test_consistent_threshold_passes(self):
        self._write_pipeline(
            {
                "recognition": {
                    "type": "TemplateMatch",
                    "param": {"template": "菜单.png", "threshold": 0.99, "green_mask": True},
                },
                "action": {"type": "Click"},
            }
        )
        msgs = [i.message for i in self._issues()]
        self.assertFalse([m for m in msgs if "未标定" in m or "阈值两处不一致" in m], f"不该报错，实际 {msgs}")


class TestInterfaceOptionGuard(unittest.TestCase):
    """interface.json 的选项必须真的能生效。

    实测踩过：6 个选项的 `pipeline_override` 全指向不存在的节点
    （`任务配置` / `主线-配置` / `日常-配置`），MaaFW 不报错，
    用户在界面上选完一切照旧。静态校验必须兜住这一类静默失效。
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="maafgo_iface_"))
        base = self.tmp / "base"
        (base / "pipeline").mkdir(parents=True)
        (base / "pipeline" / "t.json").write_text(
            json.dumps({"入口": {"next": []}}, ensure_ascii=False), encoding="utf-8"
        )
        self.interface = self.tmp / "interface.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _issues(self, interface: dict):
        self.interface.write_text(
            json.dumps(interface, ensure_ascii=False), encoding="utf-8"
        )
        return validate(self.tmp, interface_file=self.interface)

    def _base_interface(self, **extra) -> dict:
        data = {
            "interface_version": 2,
            "task": [{"name": "测试任务", "entry": "入口"}],
            "option": {},
        }
        data.update(extra)
        return data

    def test_missing_override_target_is_error(self):
        data = self._base_interface(
            option={
                "渠道": {
                    "type": "select",
                    "cases": [
                        {"name": "bili", "pipeline_override": {"不存在的节点": {"attach": {}}}}
                    ],
                }
            }
        )
        msgs = [i.message for i in self._issues(data)]
        self.assertTrue(
            any("pipeline_override" in m and "不存在的节点" in m for m in msgs),
            f"应当报出覆盖目标不存在，实际 issues={msgs}",
        )

    def test_existing_override_target_passes(self):
        data = self._base_interface(
            option={
                "渠道": {
                    "type": "select",
                    "cases": [
                        {"name": "bili", "pipeline_override": {"入口": {"pre_delay": 1}}}
                    ],
                }
            }
        )
        msgs = [i.message for i in self._issues(data)]
        self.assertFalse(
            [m for m in msgs if "pipeline_override" in m],
            f"目标存在时不该报错，实际 {msgs}",
        )

    def test_task_references_missing_option_is_error(self):
        data = self._base_interface(
            task=[{"name": "测试任务", "entry": "入口", "option": ["没定义"]}]
        )
        msgs = [i.message for i in self._issues(data)]
        self.assertTrue(
            any("不存在的选项" in m and "没定义" in m for m in msgs),
            f"应当报出选项引用不存在，实际 issues={msgs}",
        )


if __name__ == "__main__":
    unittest.main()
