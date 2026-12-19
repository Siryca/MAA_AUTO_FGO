"""登录/弹窗模板的判别力回归测试（ADR-017）。

**为什么要有这一组**

2026-11-10 实机踩到一次很难查的坑：归位模块在助战页反复点「点击屏幕」，
把助战位的从者点掉了。根因有两层：

1. 继承来的 `login/点击屏幕.png` **根本不是文字，是一块蓝色竖条纹背景**——
   所以在任何蓝底页面（助战页 0.9994 / 主界面 0.92）都命中；
2. 就算换成真的白字模板，`white_mask=true` + `method` 没设成 `ccoeff` 时，
   CCORR_NORMED 会被画面里的**其它白块**拉满，负样本照样 0.9994。

教训：**偶然的高分比低分更危险**。只看正样本命中是不够的，
每个模板都必须有一组负样本钉住上限。

这组测试就是那些负样本。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MANIFEST = ROOT / "assets" / "resource" / "base" / "templates.json"
IMAGE_ROOT = ROOT / "assets" / "resource"
CAPTURES = ROOT / "tests" / "fixtures" / "captures"


def _has_cv2() -> bool:
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


needs_cv2 = unittest.skipUnless(_has_cv2(), "需要 cv2 / numpy")


@needs_cv2
class TestLoginTemplates(unittest.TestCase):
    """登录链路的模板：正样本要命中，负样本必须够低。"""

    @classmethod
    def setUpClass(cls):
        from agent.vision.matcher import TemplateLibrary

        cls.lib = TemplateLibrary(MANIFEST, IMAGE_ROOT)

    def _frame(self, *parts):
        from agent.infra.imaging import load_image

        return load_image(str(CAPTURES.joinpath(*parts)))

    def _score(self, tpl, frame, roi):
        return self.lib.match(frame, tpl, roi=roi).score

    # ---- 「点击屏幕」（标题页）----

    def test_tap_screen_hits_title(self):
        """标题页要命中（两版主题实测 1.0001 / 0.9187）。"""
        for name in ("login/02_title.png", "20261108-195814/title.png",
                     "20261108-223440/title.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("login/点击屏幕.png", frame, (480, 555, 320, 100))
            self.assertGreaterEqual(score, 0.9, f"{name} 应命中标题页「点击屏幕」（实测 {score:.4f}）")

    def test_tap_screen_does_not_hit_white_panels(self):
        """负样本：助战页/主界面/公告页/结算页都要够低。

        这条正是出事的地方——旧的 CCORR 掩码路径下助战页能到 0.9994。
        """
        cases = [
            ("support/01_list.png", "助战选择页（白色面板）"),
            ("support/04_formation.png", "编队页"),
            ("enter-quest/04_home.png", "主界面"),
            ("login/01_announcement.png", "公告弹窗"),
            ("return-home/02_exp.png", "结算页"),
        ]
        for name, label in cases:
            frame = self._frame(*name.split("/"))
            score = self._score("login/点击屏幕.png", frame, (480, 555, 320, 100))
            self.assertLess(score, 0.6, f"{label} 不该命中「点击屏幕」（实测 {score:.4f}）")

    # ---- 「清除缓存」（标题页）----

    def test_clear_cache_hits_title(self):
        """标题页永久锚点，两版主题都要命中。"""
        for name in ("login/02_title.png", "20261108-195814/title.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("login/清除缓存.png", frame, (0, 540, 240, 90))
            self.assertGreaterEqual(score, 0.9, f"{name} 应命中「清除缓存」（实测 {score:.4f}）")

    def test_clear_cache_negative_samples(self):
        """负样本：编队页/结算页/战斗画面要够低。"""
        for name in ("support/04_formation.png", "return-home/03_loot.png",
                     "20261108-200224/battle_skill.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("login/清除缓存.png", frame, (0, 540, 240, 90))
            self.assertLess(score, 0.6, f"{name} 不该命中「清除缓存」（实测 {score:.4f}）")

    # ---- 「请点击游戏界面」（蓝色从者信息页）----

    def test_splash_prompt_hits_splash_page(self):
        """冷启动蓝色从者信息页要命中（实测 0.9979）。"""
        frame = self._frame("login/03_splash.png")
        score = self._score("login/请点击游戏界面.png", frame, (300, 520, 680, 190))
        self.assertGreaterEqual(score, 0.9, f"实测 {score:.4f}")

    def test_splash_prompt_negative_samples(self):
        """负样本：助战页/主界面/编队页要够低。"""
        for name in ("support/01_list.png", "enter-quest/04_home.png",
                     "support/04_formation.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("login/请点击游戏界面.png", frame, (300, 520, 680, 190))
            self.assertLess(score, 0.8, f"{name} 不该命中「请点击游戏界面」（实测 {score:.4f}）")

    # ---- 「×」关闭按钮（公告弹窗）----

    def test_close_button_hits_announcement(self):
        """公告弹窗右上角的「×」要命中。"""
        frame = self._frame("login/01_announcement.png")
        score = self._score("login/公告关闭.png", frame, (1180, 0, 100, 80))
        self.assertGreaterEqual(score, 0.9, f"实测 {score:.4f}")

    def test_close_button_negative_samples(self):
        """负样本：战斗画面/结算页/助战页不能误命中（否则会在任意页面点右上角）。"""
        for name in ("20261108-200224/battle_skill.png", "return-home/02_exp.png",
                     "support/02_list.png", "enter-quest/04_home.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("login/公告关闭.png", frame, (1180, 0, 100, 80))
            self.assertLess(score, 0.7, f"{name} 不该命中「×」关闭按钮（实测 {score:.4f}）")

    # ---- 公告页顶部标题「游戏公告」+ 关闭按钮（2026-12-19）----

    def test_announcement_title_hits_old_and_new_content(self):
        """公告内容天天换（11-07「1亿下载」→ 12-18「终章开幕」），标题+× 固定 UI 都要命中。"""
        for name in ("login/01_announcement.png", "login/07_announcement_20261219.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("login/公告标题.png", frame, (480, 0, 320, 70))
            self.assertGreaterEqual(score, 0.95, f"{name} 应命中「游戏公告」标题（实测 {score:.4f}）")
            close = self._score("login/公告关闭.png", frame, (1180, 0, 100, 80))
            self.assertGreaterEqual(close, 0.95, f"{name} 应命中公告「×」（实测 {close:.4f}）")

    def test_announcement_title_negative_samples(self):
        """其它页面不能命中「游戏公告」标题（否则会在普通页面误判成公告页）。"""
        for name in ("enter-quest/04_home.png", "support/02_list.png",
                     "return-home/02_exp.png", "login/05_login_bonus.png",
                     "login/04_web_popup.png", "20261108-200224/battle_skill.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("login/公告标题.png", frame, (480, 0, 320, 70))
            self.assertLess(score, 0.6, f"{name} 不该命中「游戏公告」标题（实测 {score:.4f}）")

    def test_main_ui_does_not_match_announcement_page(self):
        """公告页上 main_ui 必须不命中：否则「主界面出现后延迟弹公告」会误判已归位。

        2026-12-19 14:51 实机：公告页 main_ui 只有 0.31（MaaFW 实测 0.3065）。
        """
        for name in ("login/01_announcement.png", "login/07_announcement_20261219.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("main_ui.png", frame, (40, 0, 140, 90))
            self.assertLess(score, 0.6, f"{name} 不该命中主界面锚点（实测 {score:.4f}）")

    # ---- 终端居中弹窗底部「关闭」（登录奖励 / 风暴罐上限提示……）----

    def test_center_popup_close_hits_bonus_popups(self):
        """两个登录奖励弹窗变体都要命中（2026-12-17 实机冷启动抓帧）。"""
        for name in ("login/05_login_bonus.png", "login/06_login_bonus_event.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("login/弹窗关闭_底部.png", frame, (470, 510, 340, 120))
            self.assertGreaterEqual(score, 0.95, f"{name} 应命中居中弹窗「关闭」（实测 {score:.4f}）")

    def test_center_popup_close_negative_samples(self):
        """负样本：主界面 / 助战页 / 结算页 / 公告页不能误命中。"""
        for name in ("enter-quest/04_home.png", "support/02_list.png",
                     "return-home/02_exp.png", "login/01_announcement.png"):
            frame = self._frame(*name.split("/"))
            score = self._score("login/弹窗关闭_底部.png", frame, (470, 510, 340, 120))
            self.assertLess(score, 0.6, f"{name} 不该命中居中弹窗「关闭」（实测 {score:.4f}）")

    def test_main_ui_still_matches_behind_center_popup(self):
        """前提锁定：弹窗盖在终端上时 main_ui 仍命中 → 所以必须按顺序先关弹窗。

        实机（2026-12-17）：连续登录奖励弹窗打开时 main_ui 得分 0.993（≥0.95），
        旧版 EnsureHome 因此直接返回「已在主界面」。
        """
        frame = self._frame("login", "05_login_bonus.png")
        score = self._score("main_ui.png", frame, (40, 0, 140, 90))
        self.assertGreaterEqual(score, 0.95, f"main_ui 在弹窗后面仍应命中（实测 {score:.4f}）")

    # ---- 模板来源约束 ----

    def test_chinese_templates_live_in_cn_pack(self):
        """中文模板必须放 cn 资源包（base 里的同名文件是继承来的日服/无效素材）。"""
        import json

        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for name in ("login/点击屏幕.png", "login/清除缓存.png",
                     "login/请点击游戏界面.png", "login/公告关闭.png",
                     "login/公告标题.png",
                     "login/弹窗关闭_底部.png", "back_zh.png"):
            spec = manifest["templates"][name]
            self.assertEqual(spec.get("layer"), "cn", f"{name} 必须走 cn 资源包")
            self.assertTrue(
                (IMAGE_ROOT / "cn" / "image" / name).is_file(),
                f"cn 包里缺 {name}",
            )

    def test_white_mask_templates_use_ccoeff(self):
        """白字掩码模板必须显式 method=ccoeff。

        CCORR_NORMED（auto 在有掩码时的默认）会被画面里的其它白块拉满，
        实测负样本 0.9994。validate_pipeline 也有同款规则兜着。
        """
        import json

        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for name, spec in manifest["templates"].items():
            if not spec.get("white_mask"):
                continue
            self.assertIn(
                spec.get("method"),
                ("ccoeff", "sqdiff"),
                f"{name} 是白字掩码模板，method 必须是 ccoeff/sqdiff",
            )


if __name__ == "__main__":
    unittest.main()


@needs_cv2
class TestPopupCloseVariants(unittest.TestCase):
    """「×」按钮的两个视觉变体各有一个模板（2026-11-10 实机踩到）。

    公告弹窗的 × 模板在网页活动弹窗上只有 0.8527（< 0.9）→ 归位卡死。
    正确做法是**补第二个变体的模板**，不是调低阈值。
    """

    @classmethod
    def setUpClass(cls):
        from agent.vision.matcher import TemplateLibrary

        cls.lib = TemplateLibrary(MANIFEST, IMAGE_ROOT)

    def _frame(self, *parts):
        from agent.infra.imaging import load_image

        return load_image(str(CAPTURES.joinpath(*parts)))

    def test_both_variants_hit_their_own_popup(self):
        cases = [
            ("login/公告关闭.png", ("login/01_announcement.png",)),
            ("login/弹窗关闭_网页.png", ("login/04_web_popup.png",)),
        ]
        for tpl, (frame_name,) in cases:
            frame = self._frame(*frame_name.split("/"))
            score = self.lib.match(frame, tpl, roi=(1180, 0, 100, 80)).score
            self.assertGreaterEqual(score, 0.9, f"{tpl} 应命中 {frame_name}（实测 {score:.4f}）")

    def test_variants_do_not_cross_hit(self):
        """两个变体互不命中——说明它们确实是两个模板，不是同一个。"""
        ann = self._frame("login", "01_announcement.png")
        web = self._frame("login", "04_web_popup.png")
        a = self.lib.match(web, "login/公告关闭.png", roi=(1180, 0, 100, 80)).score
        w = self.lib.match(ann, "login/弹窗关闭_网页.png", roi=(1180, 0, 100, 80)).score
        self.assertLess(a, 0.9, f"公告 × 模板不该命中网页弹窗（实测 {a:.4f}）")
        self.assertLess(w, 0.9, f"网页 × 模板不该命中公告弹窗（实测 {w:.4f}）")

    def test_web_variant_negative_samples(self):
        for name in ("enter-quest/04_home.png", "support/04_formation.png",
                     "return-home/02_exp.png", "20261108-200224/battle_skill.png"):
            frame = self._frame(*name.split("/"))
            score = self.lib.match(frame, "login/弹窗关闭_网页.png", roi=(1180, 0, 100, 80)).score
            self.assertLess(score, 0.7, f"{name} 不该命中网页 × 模板（实测 {score:.4f}）")
