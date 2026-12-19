"""编队页识别 + 候选约束测试（MAA「职业图标定位 + 数据表反查」思路）。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IMAGE_ROOT = ROOT / "assets" / "resource" / "base" / "image"
# 测试帧一律取自入库的 tests/fixtures/captures（不再依赖 gitignored 的 captures/）
FIXTURES = ROOT / "tests" / "fixtures" / "captures"
FORMATION = FIXTURES / "formation" / "06_user_team.png"
HOME = FIXTURES / "20261108-161000" / "home.png"
# 编队页 6 格的职阶（与 FORMATION 帧对应；第 3 格是助战位，无星行）
FORMATION_CLASSES = ["Berserker", "Beast", "UnBeast", "Shielder", "Caster", "Rider"]
CHALDEA = Path("G:/FGO_Auto/chaldea/userdata/game")


def _has_cv2() -> bool:
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


needs_cv2 = unittest.skipUnless(_has_cv2(), "需要 cv2/numpy")


@needs_cv2
class TestClassIconLibrary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from agent.vision.class_icon import ClassIconLibrary

        cls.lib = ClassIconLibrary(IMAGE_ROOT)

    def test_classes(self):
        self.assertIn("Saber", self.lib.classes())
        self.assertIn("Beast", self.lib.classes())
        self.assertEqual(len(self.lib.classes()), 16)

    def test_detects_six_slots_on_formation(self):
        from agent.infra.imaging import load_image

        hits = self.lib.detect(load_image(str(FORMATION)))
        self.assertEqual(len(hits), 6, "编队页必须是 6 个格子")
        classes = [h.class_name for h in hits]
        self.assertEqual(classes, FORMATION_CLASSES)

    def test_no_false_positive_on_home(self):
        from agent.infra.imaging import load_image

        hits = self.lib.detect(load_image(str(HOME)))
        self.assertEqual(hits, [], "主界面不应有职阶徽章")


@needs_cv2
class TestStarCount(unittest.TestCase):
    def test_counts_five_stars_and_none_on_support(self):
        from agent.infra.imaging import load_image
        from agent.vision.class_icon import ClassIconLibrary
        from agent.vision.rarity import count_stars

        frame = load_image(str(FORMATION))
        hits = ClassIconLibrary(IMAGE_ROOT).detect(frame)
        rarities = [count_stars(frame, h.box, IMAGE_ROOT) for h in hits]
        self.assertEqual(rarities[0], 5)
        self.assertIsNone(rarities[2], "助战格无星行，应返回 None 而不是误报")


@needs_cv2
class TestReadSlots(unittest.TestCase):
    def test_read_slots(self):
        from agent.infra.imaging import load_image
        from agent.vision.formation import read_slots

        slots = read_slots(load_image(str(FORMATION)), IMAGE_ROOT)
        self.assertEqual(len(slots), 6)
        self.assertEqual([s.class_name for s in slots], FORMATION_CLASSES)
        self.assertIsNone(slots[2].rarity)


class TestServantIndex(unittest.TestCase):
    def test_candidates_narrowing(self):
        from agent.data.servant_index import ServantEntry, ServantIndex

        entries = {
            1: ServantEntry(1, 1, "Saber A", "Saber", 5),
            2: ServantEntry(2, 2, "Saber B", "Saber", 4),
            3: ServantEntry(3, 3, "Berserker A", "Berserker", 5),
        }
        index = ServantIndex(entries)
        self.assertEqual(index.candidates("Saber"), [1, 2])
        self.assertEqual(index.candidates("Saber", 5), [1])
        self.assertEqual(index.candidates("Berserker", 5), [3])
        self.assertEqual(index.get(1).class_name, "Saber")

    @unittest.skipUnless(CHALDEA.is_dir(), "需要本地 chaldea 数据")
    def test_build_index_covers_servantstatus(self):
        from agent.data.servant_index import build_index

        index = build_index(CHALDEA)
        self.assertGreater(len(index), 400)
        # 玛修 = Shielder 4 星
        self.assertEqual(index.get(800100).class_name, "Shielder")
        self.assertEqual(index.get(800100).rarity, 4)

    @unittest.skipUnless(CHALDEA.is_dir(), "需要本地 chaldea 数据")
    def test_build_index_with_chinese_names(self):
        from agent.data.servant_index import build_index

        name_cn = ROOT / "assets" / "resource" / "base" / "servant_names_cn.json"
        index = build_index(CHALDEA, name_cn)
        # 中文名命中
        self.assertEqual(index.get(2500100).display_name, "阿比盖尔·威廉姆斯")
        # 无中文名映射的从者回退日文
        self.assertTrue(index.get(4000100).display_name)

    @unittest.skipUnless(CHALDEA.is_dir(), "需要本地 chaldea 数据")
    def test_search_by_chinese_name(self):
        from agent.data.servant_index import build_index

        name_cn = ROOT / "assets" / "resource" / "base" / "servant_names_cn.json"
        index = build_index(CHALDEA, name_cn)
        hits = index.search("阿尔托莉雅")
        self.assertTrue(any("阿尔托莉雅" in e.display_name for e in hits))
        # 职阶名也能搜到（display_name 之外也匹配 name/id）
        self.assertTrue(index.search("Saber"))


@needs_cv2
class TestCandidateConstraint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from agent.vision.servant import ServantLibrary

        cls.lib = ServantLibrary(IMAGE_ROOT, cache_dir=ROOT / "data" / "index")

    def _crop(self):
        """详情页左侧立绘的 200x200 裁切。

        原 `.probe/detail_1280.png` 已随临时目录清理，改用立绘库素材按实测几何
        合成的等价详情页画面（见 tests/fake/servant_frame.py），断言不变。
        """
        from tests.fake.servant_frame import (
            DETAIL_LEFT,
            DETAIL_SIZE,
            DETAIL_TOP,
            synthetic_detail_canvas,
        )

        canvas = synthetic_detail_canvas(IMAGE_ROOT)
        return canvas[DETAIL_TOP : DETAIL_TOP + DETAIL_SIZE, DETAIL_LEFT : DETAIL_LEFT + DETAIL_SIZE]

    def test_whitelist_excludes_non_candidates(self):
        """候选约束：正确白名单保持识别，错误白名单 fail-closed。"""
        hit_ok = self.lib.identify_crop(self._crop(), full=True, candidate_ids=["4000100"])
        self.assertEqual(hit_ok.servant_id, "4000100")

        hit_bad = self.lib.identify_crop(self._crop(), full=True, candidate_ids=["100100"])
        self.assertNotEqual(hit_bad.servant_id if hit_bad else None, "4000100")

    def test_constraint_widens_margin(self):
        """职阶约束把次名从异职阶换掉，margin 显著拉开。"""
        from agent.data.servant_index import build_index

        base = self.lib.identify_crop(self._crop(), full=True)
        index = build_index(CHALDEA)
        cands = [str(x) for x in index.candidates("Beast", 5)]
        constrained = self.lib.identify_crop(self._crop(), full=True, candidate_ids=cands)
        self.assertEqual(constrained.servant_id, "4000100")
        self.assertGreater(constrained.margin, base.margin, "约束后 margin 必须更宽")


if __name__ == "__main__":
    unittest.main()
