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


if __name__ == "__main__":
    unittest.main()
