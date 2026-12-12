"""体力合成：模板判别力与流水线/interface 挂载回归（不连设备）。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPTURES = ROOT / "tests" / "fixtures" / "stamina"
PIPELINE = ROOT / "assets" / "resource" / "base" / "pipeline" / "50_stamina.json"
MANIFEST = ROOT / "assets" / "resource" / "base" / "templates.json"


def _has_cv2() -> bool:
    try:
        import cv2  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


needs_cv2 = unittest.skipUnless(_has_cv2(), "需要 OpenCV")


class TestStaminaPipelineStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.nodes = json.loads(PIPELINE.read_text(encoding="utf-8"))

    def test_entry_chain_is_complete(self) -> None:
        expected = [
            "体力合成",
            "体力合成-归位",
            "体力合成-确认主界面",
            "体力合成-打开行动力回复",
            "体力合成-确认回复页",
            "体力合成-点击兑换树苗",
            "体力合成-确认兑换页",
            "体力合成-拖到最大",
            "体力合成-点击交换",
            "体力合成-确认完成",
            "体力合成-关闭完成",
            "体力合成-关闭回复页",
            "体力合成-收尾归位",
        ]
        for name in expected:
            self.assertIn(name, self.nodes)

    def test_all_next_targets_exist(self) -> None:
        for name, node in self.nodes.items():
            nxt = node.get("next") or []
            if isinstance(nxt, str):
                nxt = [nxt]
            for target in nxt:
                self.assertIn(target, self.nodes, f"{name} 的 next 指向不存在的 {target}")

    def test_entry_is_wired_into_interface(self) -> None:
        data = json.loads((ROOT / "interface.json").read_text(encoding="utf-8"))
        tasks = {item.get("name"): item for item in data.get("task", [])}
        self.assertIn("体力合成", tasks)
        self.assertEqual(tasks["体力合成"].get("entry"), "体力合成")

    def test_templates_are_registered_with_thresholds(self) -> None:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))["templates"]
        for node in self.nodes.values():
            recognition = node.get("recognition") or {}
            param = recognition.get("param") or {}
            template = param.get("template")
            if not template:
                continue
            self.assertIn(template, manifest, f"{template} 未登记到 templates.json")
            self.assertIsNotNone(manifest[template].get("threshold"))


@needs_cv2
class TestStaminaTemplates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from agent.infra.imaging import load_image
        from agent.vision.matcher import TemplateLibrary

        cls.lib = TemplateLibrary(MANIFEST, ROOT / "assets" / "resource")
        cls.frames = {
            name: load_image(str(CAPTURES / f"{name}.png"))
            for name in ("home", "recover", "exchange", "done", "after_close")
        }

    def _assert_hit(self, template: str, frame: str) -> None:
        hit = self.lib.match(self.frames[frame], template)
        self.assertTrue(hit.matched, f"{template} 在 {frame} 未命中，score={hit.score:.4f}")

    def _assert_miss(self, template: str, frame: str) -> None:
        hit = self.lib.match(self.frames[frame], template)
        self.assertFalse(hit.matched, f"{template} 在 {frame} 误命中，score={hit.score:.4f}")

    def test_home_plus(self) -> None:
        self._assert_hit("stamina/plus_zh.png", "home")

    def test_recover_page_anchor_and_button(self) -> None:
        self._assert_hit("stamina/recover_title_zh.png", "recover")
        self._assert_hit("stamina/exchange_tree_btn_zh.png", "recover")
        self._assert_hit("stamina/close_recover_btn_zh.png", "recover")
        self._assert_miss("stamina/tree_title_zh.png", "recover")
        self._assert_miss("stamina/done_title_zh.png", "recover")

    def test_exchange_page_anchor_and_buttons(self) -> None:
        self._assert_hit("stamina/tree_title_zh.png", "exchange")
        self._assert_hit("stamina/max_plus_zh.png", "exchange")
        self._assert_hit("stamina/exchange_btn_zh.png", "exchange")
        self._assert_hit("stamina/cancel_btn_zh.png", "exchange")
        self._assert_miss("stamina/recover_title_zh.png", "exchange")
        self._assert_miss("stamina/close_btn_zh.png", "exchange")

    def test_done_dialog(self) -> None:
        self._assert_hit("stamina/done_title_zh.png", "done")
        self._assert_hit("stamina/close_btn_zh.png", "done")
        self._assert_miss("stamina/close_btn_zh.png", "recover")

    def test_after_close_returns_to_recover(self) -> None:
        self._assert_hit("stamina/close_recover_btn_zh.png", "after_close")
        self._assert_miss("stamina/done_title_zh.png", "after_close")


if __name__ == "__main__":
    unittest.main()
