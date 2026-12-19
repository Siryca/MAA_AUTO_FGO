"""项目品牌与改名回归：Trismegistus 显示名、致敬文案、打包产物名、sion 入口与仓库 URL。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from agent.version import APP_VERSION

ROOT = Path(__file__).resolve().parents[1]


class TestBranding(unittest.TestCase):
    def test_readme_branding(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn('<h1 align="center">Trismegistus</h1>', readme)
        self.assertIn("Spiritron Calculation Engine: Trismegistus", readme)
        self.assertIn("致敬紫苑与特里斯墨吉斯忒斯Ⅱ", readme)
        self.assertIn("dist/Trismegistus/Trismegistus.exe", readme)
        self.assertIn("Trismegistus.spec", readme)
        self.assertIn("sion.py", readme)

    def test_window_branding(self):
        code = (ROOT / "app" / "window.py").read_text(encoding="utf-8")
        self.assertIn('self.setWindowTitle("Trismegistus · FGO 自动化控制台")', code)
        self.assertIn('QLabel(f"Trismegistus  v{APP_VERSION}")', code)
        self.assertIn("Spiritron Calculation Engine: Trismegistus", code)
        self.assertIn("致敬紫苑与特里斯墨吉斯忒斯Ⅱ", code)
        self.assertIn('app.setApplicationName("Trismegistus")', code)
        self.assertNotIn('setApplicationName("MAA_AUTO_FGO")', code)

    def test_interface_name_and_version(self):
        interface = json.loads((ROOT / "interface.json").read_text(encoding="utf-8"))
        self.assertEqual(interface["name"], "Trismegistus")
        self.assertEqual(interface["version"], APP_VERSION)
        self.assertIn("Spiritron Calculation Engine: Trismegistus", interface["description"])

    def test_packaging_uses_new_exe_name(self):
        spec = (ROOT / "Trismegistus.spec").read_text(encoding="utf-8")
        self.assertEqual(spec.count('name="Trismegistus"'), 2)
        self.assertNotIn('name="MAA_AUTO_FGO"', spec)
        build = (ROOT / "tools" / "build_exe.py").read_text(encoding="utf-8")
        self.assertIn('DIST = ROOT / "dist" / "Trismegistus"', build)
        self.assertIn('"Trismegistus.spec"', build)
        self.assertIn('DIST / "Trismegistus.exe"', build)
        self.assertNotIn("MAA_AUTO_FGO", build)

    def test_sion_cli_alias_exists(self):
        wrapper = ROOT / "sion.py"
        self.assertTrue(wrapper.is_file(), "缺少内部 CLI 别名 sion.py")
        code = wrapper.read_text(encoding="utf-8")
        self.assertIn("from app.main import main", code)
        self.assertIn("raise SystemExit(main())", code)

    def test_update_urls_point_to_renamed_repo(self):
        code = (ROOT / "agent" / "update" / "resource_update.py").read_text(encoding="utf-8")
        self.assertNotIn("Siryca/MAA_AUTO_FGO", code)
        self.assertIn("raw.githubusercontent.com/Siryca/Trismegistus/update", code)
        self.assertIn("cdn.jsdelivr.net/gh/Siryca/Trismegistus@update", code)


if __name__ == "__main__":
    unittest.main()