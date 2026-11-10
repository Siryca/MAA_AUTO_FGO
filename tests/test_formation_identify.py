"""编队→servant_id 自动识别测试（mock 设备，状态机模拟点击跳转）。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FORMATION = ROOT / "captures" / "20261108-161000" / "formation.png"
DETAIL = ROOT / ".probe" / "detail_1280.png"
IMAGE_ROOT = ROOT / "assets" / "resource" / "base" / "image"
CHALDEA = Path("G:/FGO_Auto/chaldea/userdata/game")
NAME_CN = ROOT / "assets" / "resource" / "base" / "servant_names_cn.json"


def _has_cv2() -> bool:
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


needs_cv2 = unittest.skipUnless(_has_cv2(), "需要 cv2/numpy")
needs_data = unittest.skipUnless(CHALDEA.is_dir() and DETAIL.exists(), "需要 chaldea + 详情页截图")


def _make_stateful_mock():
    """状态机 mock：点格子进详情页，点关闭回编队页。"""
    from agent.infra.imaging import load_image

    from agent.battle.formation_identify import DETAIL_CLOSE

    formation = load_image(str(FORMATION))
    detail = load_image(str(DETAIL))
    state: dict[str, object] = {"on_detail": False, "clicks": []}

    def screencap():
        return detail if state["on_detail"] else formation

    def click(x, y):
        state["clicks"].append((x, y))  # type: ignore[union-attr]
        state["on_detail"] = (x, y) != DETAIL_CLOSE

    return screencap, click, state


def _build_lib_index():
    from agent.vision.servant import ServantLibrary
    from agent.data.servant_index import build_index

    library = ServantLibrary(IMAGE_ROOT, cache_dir=ROOT / "data" / "index")
    index = build_index(CHALDEA, NAME_CN)
    return library, index


@needs_cv2
@needs_data
class TestIdentifyFormation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library, cls.index = _build_lib_index()

    def test_identify_single_slot(self):
        from agent.battle.formation_identify import identify_formation

        screencap, click, state = _make_stateful_mock()
        result = identify_formation(
            screencap, click, self.library, self.index, IMAGE_ROOT,
            slots_to_identify=(1,),
        )
        # slot1 = Beast 5星，detail_1280.png = 4000100（奥尔加玛丽）
        self.assertEqual(result.servants.get(1), "4000100")
        # 点击了格子 + 关闭按钮
        self.assertIn((73, 301), state["clicks"])  # 格子中心
        self.assertIn((15, 36), state["clicks"])  # 关闭按钮

    def test_identify_three_slots_returns_mapping(self):
        from agent.battle.formation_identify import identify_formation

        screencap, click, state = _make_stateful_mock()
        result = identify_formation(
            screencap, click, self.library, self.index, IMAGE_ROOT,
            slots_to_identify=(1, 2, 3),
        )
        # mock 详情帧固定为 4000100（Beast 5星）：
        # slot1（Beast）候选匹配 → 识别成功；slot2/3（Berserker）候选不匹配 → fail-closed。
        self.assertEqual(result.servants[1], "4000100")
        self.assertNotIn(2, result.servants, "slot2 候选 Berserker 不含 Beast，应 fail-closed")
        self.assertNotIn(3, result.servants, "slot3 同理")
        # 但三个格子都走完了「进详情 + 关闭」流程
        self.assertEqual(state["clicks"].count((15, 36)), 3)

    def test_missing_slot_returns_none(self):
        from agent.battle.formation_identify import identify_formation

        screencap, click, _ = _make_stateful_mock()
        # 只识别 1 个格子，slot2/3 不在结果里
        result = identify_formation(
            screencap, click, self.library, self.index, IMAGE_ROOT,
            slots_to_identify=(1,),
        )
        self.assertNotIn(2, result.servants)
        self.assertNotIn(3, result.servants)


if __name__ == "__main__":
    unittest.main()
