"""GUI 战斗配置页测试（offscreen，不弹窗）。"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _has_pyside() -> bool:
    try:
        import PySide6  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


needs_pyside = unittest.skipUnless(_has_pyside(), "需要 PySide6")


@needs_pyside
class TestSkillConfigPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # 每个测试独立 page，避免共享状态污染
        from app.window import SkillConfigPage

        self.page = SkillConfigPage()

    def test_list_loaded_with_chinese_names(self):
        page = self.page
        self.assertGreater(page._list.count(), 0)
        first = page._list.item(0).text()
        self.assertIn("★", first)

    def test_search_by_chinese_name(self):
        page = self.page
        page._search.setText("阿尔托莉雅")
        page._do_search()
        self.assertGreater(page._list.count(), 0)
        self.assertIn("阿尔托莉雅", page._list.item(0).text())

    def test_select_shows_config_panel(self):
        page = self.page
        page._list.setCurrentRow(0)
        self.assertIsNotNone(page._current_id)
        self.assertTrue(page._save_btn.isEnabled())

    def test_order_default_is_1_2_3(self):
        page = self.page
        page._list.setCurrentRow(0)
        self.assertEqual(page._current_order(), (1, 2, 3))

    def test_change_order_reflects(self):
        page = self.page
        page._list.setCurrentRow(0)
        page._order_combos[0].setCurrentIndex(2)  # 第 1 个释放 = 技能 3
        page._order_combos[2].setCurrentIndex(0)  # 第 3 个释放 = 技能 1
        self.assertEqual(page._current_order(), (3, 2, 1))


if __name__ == "__main__":
    unittest.main()
