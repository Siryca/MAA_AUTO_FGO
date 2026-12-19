"""项目图标资产：特里斯墨吉斯忒斯方图标（PNG + 多尺寸 ICO）。"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICON_DIR = ROOT / "assets" / "icon"


class TestProjectIcon(unittest.TestCase):
    def test_icon_files_exist(self):
        png = ICON_DIR / "trismegistus_icon.png"
        png256 = ICON_DIR / "trismegistus_icon_256.png"
        ico = ICON_DIR / "trismegistus.ico"
        self.assertTrue(png.is_file(), "缺少方形 PNG 图标")
        self.assertTrue(png256.is_file(), "缺少 README/侧栏用 256px 图标")
        self.assertTrue(ico.is_file(), "缺少 Windows ICO 图标")
        self.assertGreater(png.stat().st_size, 10_000)
        self.assertGreater(ico.stat().st_size, 10_000)

    def test_256_icon_size(self):
        from PIL import Image

        with Image.open(ICON_DIR / "trismegistus_icon_256.png") as im:
            self.assertEqual(im.size, (256, 256))
            self.assertEqual(im.mode, "RGBA")

    def test_sidebar_logo_wired(self):
        code = (ROOT / "app" / "window.py").read_text(encoding="utf-8")
        self.assertIn('setObjectName("brandLogo")', code)
        self.assertIn('"trismegistus_icon_256.png"', code)

    def test_readme_header_icon(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("assets/icon/trismegistus_icon_256.png", readme)
        self.assertIn('<h1 align="center">Trismegistus</h1>', readme)

    def test_png_is_square_with_transparent_corners(self):
        from PIL import Image

        with Image.open(ICON_DIR / "trismegistus_icon.png") as im:
            self.assertEqual(im.size, (1024, 1024))
            self.assertEqual(im.mode, "RGBA")
            self.assertEqual(im.getpixel((0, 0))[3], 0, "圆角外沿应为透明")
            self.assertEqual(im.getpixel((512, 512))[3], 255, "中心应不透明")

    def test_ico_contains_required_sizes(self):
        from PIL import Image

        with Image.open(ICON_DIR / "trismegistus.ico") as im:
            sizes = set(im.info.get("sizes") or {im.size})
        for need in ((16, 16), (32, 32), (48, 48), (256, 256)):
            self.assertIn(need, sizes, f"ICO 缺少 {need[0]}px 尺寸")

    def test_spec_embeds_icon(self):
        spec = (ROOT / "Trismegistus.spec").read_text(encoding="utf-8")
        self.assertIn('icon="assets/icon/trismegistus.ico"', spec)

    def test_window_sets_icon(self):
        code = (ROOT / "app" / "window.py").read_text(encoding="utf-8")
        self.assertIn("_apply_window_icon(app)", code)


if __name__ == "__main__":
    unittest.main()