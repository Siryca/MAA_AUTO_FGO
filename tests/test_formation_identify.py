"""编队六槽位 / 头像匹配 / 礼装识别回归测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIXTURES = ROOT / "tests" / "fixtures" / "captures" / "formation"
USER_TEAM = FIXTURES / "06_user_team.png"
SUPPORT_SLOT5 = FIXTURES / "07_support_slot5.png"
EMPTY_SUPPORT = FIXTURES / "08_empty_support.png"
IMAGE_ROOT = ROOT / "assets" / "resource" / "base" / "image"
CHALDEA = Path("G:/FGO_Auto/chaldea/userdata/game")
CE_INDEX = ROOT / "data" / "index" / "ce_face_index.npz"


def _has_cv2() -> bool:
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


needs_cv2 = unittest.skipUnless(_has_cv2(), "需要 cv2/numpy")
needs_data = unittest.skipUnless(
    CHALDEA.is_dir() and USER_TEAM.is_file() and CE_INDEX.is_file(),
    "需要 chaldea、编队截图和 ce_face_index.npz",
)


def _frame(path: Path):
    import cv2  # noqa: PLC0415

    image = cv2.imread(str(path))
    if image is None:
        raise AssertionError(f"读不到截图: {path}")
    if image.shape[1] != 1280 or image.shape[0] != 720:
        image = cv2.resize(image, (1280, 720), interpolation=cv2.INTER_AREA)
    return image


@needs_cv2
@needs_data
class TestFormationIdentify(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from agent.data.servant_index import build_index
        from agent.vision.ce_face import CraftEssenceLibrary
        from agent.vision.servant_face import ServantFaceLibrary

        cls.index = build_index(CHALDEA, ROOT / "assets" / "resource" / "base" / "servant_names_cn.json")
        cls.faces = ServantFaceLibrary(IMAGE_ROOT)
        cls.ces = CraftEssenceLibrary()

    def test_six_fixed_slots_and_support_marker(self):
        from agent.vision.formation import read_slots

        slots = read_slots(_frame(USER_TEAM), IMAGE_ROOT)
        self.assertEqual(len(slots), 6)
        self.assertEqual([s.slot for s in slots], [1, 2, 3, 4, 5, 6])
        self.assertTrue(slots[2].is_support, "槽 3 应识别为助战位")
        self.assertEqual(slots[2].class_name, "UnBeast")
        self.assertEqual(
            [s.class_name for s in slots],
            ["Berserker", "Beast", "UnBeast", "Shielder", "Caster", "Rider"],
        )

    def test_identify_all_six_servants_and_ce(self):
        from agent.battle.formation_identify import identify_formation

        result = identify_formation(
            lambda: _frame(USER_TEAM),
            None,
            None,
            self.index,
            IMAGE_ROOT,
            face_library=self.faces,
            ce_library=self.ces,
        )
        self.assertEqual(
            result.servants,
            {
                1: "704300",
                2: "3300200",
                3: "4000100",
                4: "800100",
                5: "504400",
                6: "404300",
            },
        )
        self.assertEqual(
            result.craft_essences,
            {1: "9402090", 2: "9402830", 3: "9407480"},
        )

    def test_support_moved_to_slot_five(self):
        from agent.vision.formation import read_slots
        from agent.battle.formation_identify import identify_formation

        frame = _frame(SUPPORT_SLOT5)
        slots = read_slots(frame, IMAGE_ROOT)
        self.assertTrue(slots[4].is_support, "拖动后槽 5 应识别为助战位")
        self.assertFalse(slots[2].is_support)
        result = identify_formation(
            lambda: frame,
            None,
            None,
            self.index,
            IMAGE_ROOT,
            face_library=self.faces,
            ce_library=self.ces,
        )
        self.assertEqual(result.servants.get(5), "4000100")
        self.assertEqual(result.servants.get(3), "504400")
        self.assertEqual(result.craft_essences.get(5), "9405510")

    def test_empty_support_slot_keeps_placeholder(self):
        from agent.vision.formation import read_slots

        slots = read_slots(_frame(EMPTY_SUPPORT), IMAGE_ROOT)
        self.assertEqual(len(slots), 6)
        self.assertTrue(slots[2].is_empty)
        self.assertTrue(slots[2].is_support, "空助战位应通过淡蓝卡背识别为支援位")
        self.assertEqual(slots[2].class_name, "")

    def test_missing_ce_index_is_fail_closed(self):
        from agent.vision.ce_face import CraftEssenceLibrary

        with self.assertRaises(FileNotFoundError):
            CraftEssenceLibrary(ROOT / "data" / "index" / "missing.npz")


if __name__ == "__main__":
    unittest.main()
