"""助战位定位测试（ADR-017）。

**背景**：用户纠正过一次——「助战位不是固定的第 N 格，1~6 格都可以是助战位，
在从者职阶图标右侧有标记『助战』两字的是助战位」。我一度以为第 4 格是助战位，
实际那是普通从者位（盾兵 80 级）。

所以这里守两件事：

1. **判定得靠「职阶徽章右侧紧邻的『+助战』按钮」**，不能写死格位；
2. **pipeline 的搜索 ROI 必须覆盖整行 6 格**——旧版只写 x470~650，
   助战位一旦不在第 3 格就永远点不到（这正是本轮修掉的 bug）。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MANIFEST = ROOT / "assets" / "resource" / "base" / "templates.json"
IMAGE_ROOT = ROOT / "assets" / "resource"
SUPPORT_DIR = ROOT / "tests/fixtures/captures/support"
PIPELINE = ROOT / "assets/resource/base/pipeline/20_battle.json"


def _has_cv2() -> bool:
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


needs_cv2 = unittest.skipUnless(_has_cv2(), "需要 cv2 / numpy")


@needs_cv2
class TestSupportSlot(unittest.TestCase):
    """「哪一格是助战位」的判定。"""

    @classmethod
    def setUpClass(cls):
        from agent.vision.matcher import TemplateLibrary

        cls.lib = TemplateLibrary(MANIFEST, IMAGE_ROOT)

    def _frame(self, name):
        from agent.infra.imaging import load_image

        return load_image(str(SUPPORT_DIR / name))

    # ---- 定位 ----

    def test_support_slot_is_third_in_real_frames(self):
        """两张真实编队页帧里，助战位都是第 3 格（0-based=2）。"""
        from agent.vision.support_slot import find_support_slot

        for name in ("04_formation.png", "05_guest_filled.png"):
            slot = find_support_slot(self._frame(name), self.lib)
            self.assertIsNotNone(slot, f"{name} 应能认出助战位")
            self.assertEqual(slot.slot_index, 2, f"{name} 助战位应是第 3 格")
            self.assertEqual(slot.mark_box, (500, 182, 106, 30), f"{name} 标记位置")

    def test_no_support_slot_on_support_list(self):
        """助战列表页没有「+助战」按钮 → 认不出助战位（fail-closed）。"""
        from agent.vision.support_slot import find_support_slot

        for name in ("01_list.png", "02_list.png", "03_list.png"):
            self.assertIsNone(
                find_support_slot(self._frame(name), self.lib),
                f"{name} 不该有助战位",
            )

    def test_no_support_slot_on_other_pages(self):
        """其它页面也不能误判出助战位。"""
        from agent.infra.imaging import load_image
        from agent.vision.support_slot import find_support_slot

        for name in ("01_gate_page.png", "02_daily_list.png", "04_home.png"):
            frame = load_image(str(ROOT / "tests/fixtures/captures/enter-quest" / name))
            self.assertIsNone(
                find_support_slot(frame, self.lib), f"{name} 不该有助战位"
            )

    def test_mark_template_discrimination(self):
        """「+助战」模板判别力：编队页 ~1.0，助战列表页 ≤0.36。"""
        from agent.vision.support_slot import SUPPORT_MARK_TEMPLATE

        hit = self.lib.match(
            self._frame("04_formation.png"), SUPPORT_MARK_TEMPLATE, roi=(0, 150, 1280, 80)
        )
        self.assertGreaterEqual(hit.score, 0.9, "编队页必须命中")

        miss = self.lib.match(
            self._frame("01_list.png"), SUPPORT_MARK_TEMPLATE, roi=(0, 150, 1280, 80)
        )
        self.assertLess(miss.score, 0.5, "助战列表页不能命中")

    # ---- 格位映射 ----

    def test_slot_index_mapping(self):
        """按钮 x → 槽位序号。按钮紧贴徽章右侧，所以取左边最近的徽章。"""
        from agent.vision.support_slot import SLOT_BADGE_X, slot_index_of

        for i, badge_x in enumerate(SLOT_BADGE_X):
            # 按钮左沿 = 徽章右沿 + 11px（实测）
            mark_x = badge_x + 27
            self.assertEqual(slot_index_of(mark_x), i, f"第 {i + 1} 格")

    def test_slot_index_of_unknown_x(self):
        """比第一个徽章还靠左 → 认不出格位（返回 -1，不硬套）。"""
        from agent.vision.support_slot import slot_index_of

        self.assertEqual(slot_index_of(10), -1)

    # ---- 编队页判定 ----

    def test_formation_page_detection(self):
        """「开始任务」按钮只在编队页命中。"""
        from agent.vision.support_slot import is_formation_page

        self.assertTrue(is_formation_page(self._frame("04_formation.png"), self.lib))
        self.assertTrue(is_formation_page(self._frame("05_guest_filled.png"), self.lib))
        self.assertFalse(is_formation_page(self._frame("01_list.png"), self.lib))

    def test_class_confidence_gate(self):
        """低置信度的职阶读数**不得**用来否定「选对了」。"""
        from agent.custom.select_support import _class_mismatch
        from agent.flow.support_select import SupportEntry
        from agent.vision.support_slot import SupportSlot

        entry = SupportEntry(row_y=285, class_name="Caster")
        # 置信度不够 → 不判不符（04_formation.png 的徽章只有 0.886）
        low = SupportSlot(
            slot_index=2,
            mark_box=(500, 182, 106, 30),
            class_name="Berserker",
            class_score=0.886,
        )
        self.assertFalse(_class_mismatch(entry, low))
        # 置信度够但职阶确实不同 → 判不符
        high = SupportSlot(
            slot_index=2,
            mark_box=(500, 182, 106, 30),
            class_name="Berserker",
            class_score=0.998,
        )
        self.assertTrue(_class_mismatch(entry, high))
        # 一致 → 不判不符
        same = SupportSlot(
            slot_index=2,
            mark_box=(500, 182, 106, 30),
            class_name="Caster",
            class_score=0.998,
        )
        self.assertFalse(_class_mismatch(entry, same))

    def test_explicit_servant_beats_badge(self):
        """指定了从者名时，编队页徽章读错不能否决（2026-12-12 实机）。"""
        from agent.custom.select_support import _class_mismatch
        from agent.flow.support_select import SupportCandidate, SupportEntry
        from agent.vision.support_slot import SupportSlot

        entry = SupportEntry(row_y=285, class_name="Caster")
        slot = SupportSlot(
            slot_index=2,
            mark_box=(500, 182, 106, 30),
            class_name="Berserker",
            class_score=0.998,
        )
        self.assertFalse(
            _class_mismatch(
                entry, slot, SupportCandidate(servant="阿尔托莉雅·卡斯特")
            )
        )

    def test_support_hint_overrides_slot_class(self):
        """助战格位提示用真实职阶纠正滞后徽章，避免同名版本选错 ID。"""
        from agent.custom import context
        from agent.custom.identify_formation import _classes_with_support_hint

        context.clear_support_hint()
        try:
            context.set_support_hint(3, "Caster", ("504500",))
            classes = [None, None, "Berserker", None, None, None]
            self.assertEqual(
                _classes_with_support_hint(classes)[2],
                "Caster",
            )
        finally:
            context.clear_support_hint()


class TestSupportPipelineRoi(unittest.TestCase):
    """pipeline 的搜索 ROI 必须覆盖整行 6 格（不需要 cv2）。"""

    def _node(self):
        data = json.loads(PIPELINE.read_text(encoding="utf-8"))
        return data["编队-点加助战"]["recognition"]["param"]

    def test_roi_covers_all_six_slots(self):
        """旧版 ROI 只到 x650，助战位在第 5/6 格时永远点不到。"""
        param = self._node()
        x, y, w, h = param["roi"]
        self.assertEqual(x, 0, "ROI 必须从屏幕左边缘起")
        self.assertGreaterEqual(x + w, 1280, "ROI 必须覆盖到屏幕右边缘")
        self.assertLessEqual(y, 182, "ROI 上沿必须覆盖「+助战」按钮的顶边 182")
        self.assertGreaterEqual(y + h, 212, "ROI 下沿必须覆盖按钮底边 212")

    def test_threshold_matches_manifest(self):
        """pipeline 与 templates.json 的阈值必须一致（validate_pipeline 也守这条）。"""
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        spec = data["templates"]["support/btn_add_support.png"]
        self.assertEqual(self._node()["threshold"], spec["threshold"])


if __name__ == "__main__":
    unittest.main()
