"""从者名闭合词表：OCR 左侧图标噪声下的名字解析。"""

from __future__ import annotations

import unittest

from agent.flow.support_select import NameVocabulary


class TestNameVocabularyNoise(unittest.TestCase):
    def setUp(self) -> None:
        self.vocab = NameVocabulary(
            {
                "1": "阿尔托莉雅·卡斯特",
                "2": "阿尔托莉雅",
                "3": "梅林",
                "4": "伊吹童子",
                "5": "摩根",
            }
        )

    def test_exact(self):
        self.assertEqual(self.vocab.resolve_name("阿尔托莉雅·卡斯特"), "阿尔托莉雅卡斯特")

    def test_leading_icon_noise_keeps_longest_name(self):
        """2026-12-12 实机详情页 OCR：『電蘭阿尔托莉雅·卡斯特』。"""
        self.assertEqual(
            self.vocab.resolve_name("電蘭阿尔托莉雅·卡斯特"),
            "阿尔托莉雅卡斯特",
        )

    def test_suffix_noise_still_prefix_matches(self):
        self.assertEqual(self.vocab.resolve_name("伊吹童子等级5福"), "伊吹童子")


if __name__ == "__main__":
    unittest.main()
