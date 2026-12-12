"""黄金果实补体力：点击序列与失败保护。"""

from __future__ import annotations

import unittest

from agent.flow.refill_ap import (
    AP_PLUS,
    CONFIRM_OK,
    CONFIRM_ROI,
    GOLD_ROW,
    RECOVER_CLOSE,
    RefillAp,
)
from agent.flow.select_daily import ROI_AP


class _Hit:
    def __init__(self, matched: bool) -> None:
        self.matched = matched


class _Library:
    def __contains__(self, name):
        return True

    def match(self, frame, name, roi=None):
        return _Hit(True)


class _Sequence:
    def __init__(self, frames):
        self.frames = list(frames)

    def __call__(self):
        if len(self.frames) > 1:
            return self.frames.pop(0)
        return self.frames[0]


class TestRefillAp(unittest.TestCase):
    def _run(self, ap_after=176, confirm=True):
        main = object()
        recover = object()
        dialog = object()
        done = object()
        frames = [main, recover, dialog, done]
        clicks = []

        def ocr(frame, roi):
            if roi == ROI_AP:
                value = ap_after if frame is done else 35
                return [(f"{value}/140", (236, 661, 74, 20))]
            if roi == CONFIRM_ROI:
                return [("是否执行？", (540, 272, 180, 43))] if confirm and frame is dialog else []
            return []

        refill = RefillAp(
            _Sequence(frames),
            lambda x, y: clicks.append((x, y)) or True,
            _Library(),
            ocr,
            sleep=lambda _s: None,
        )
        return refill.refill(40), clicks

    def test_refills_gold_and_closes_recover(self):
        result, clicks = self._run()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.ap_before, 35)
        self.assertEqual(result.ap_after, 176)
        self.assertEqual(clicks[:4], [AP_PLUS, GOLD_ROW, CONFIRM_OK, RECOVER_CLOSE])

    def test_refill_is_skipped_when_ap_already_enough(self):
        # 第一帧就读到 176，直接成功，不点任何按钮。
        main = object()

        def ocr(frame, roi):
            return [("176/140", (236, 661, 74, 20))]

        refill = RefillAp(lambda: main, lambda x, y: False, _Library(), ocr)
        result = refill.refill(40)
        self.assertTrue(result.ok)
        self.assertIn("已够", result.reason)

    def test_missing_confirm_dialog_does_not_click_decide(self):
        result, clicks = self._run(confirm=False)
        self.assertFalse(result.ok)
        self.assertIn("确认弹窗", result.reason)
        self.assertNotIn(CONFIRM_OK, clicks)
        self.assertNotIn(RECOVER_CLOSE, clicks)


if __name__ == "__main__":
    unittest.main()
