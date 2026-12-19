"""助战「好友名」识别与按好友锁定（2026-11-14 用户要求）。

用户要求「助战选好友[伊兰迪斯]的 120 级摩根」，而原来的 `SupportEntry` 只读
从者名和宝具名——列表里有两只摩根（一个是「心随清」挂的、一个是「伊兰迪斯」挂的），
没有好友名就分不出该选哪一条。

这些用例用假 OCR 验证读取与匹配逻辑，不需要设备。
"""

from __future__ import annotations

import unittest
from unittest import mock

from agent.flow.support_select import (
    SupportCandidate,
    SupportEntry,
    clean_player_name,
    entry_matches,
    pick_support,
    player_match,
    read_entries,
)


class _FakeOcr:
    """按 ROI 返回预设文本的假 OCR。

    用「相对 label_y 的偏移」判断问的是哪个字段，和 `_ocr_field` 的约定一致。
    """

    def __init__(self, rows):
        self.rows = rows

    def __call__(self, roi):
        x, y, _w, _h = roi
        for row in self.rows:
            ly = row["label_y"]
            if x == 195 and abs(y - (ly - 90)) <= 2:
                return row.get("player", "")
            if x == 600 and abs(y - (ly - 90)) <= 2:
                return row.get("level", "")
            if x == 200 and abs(y - (ly - 3)) <= 2:
                return "从者 " + row.get("servant", "")
            if x == 200 and abs(y - (ly + 37)) <= 2:
                return "宝具 " + row.get("treasure", "")
            if x == 600 and abs(y - (ly - 90)) <= 2:
                return row.get("level", "")
        return ""

    def items(self, roi):
        """模拟 `only_rec=False` 的多段检测：玩家名 + 右上角的等级标记。"""
        x, y, w, h = roi
        out = []
        for row in self.rows:
            ly = row["label_y"]
            if x == 195:
                player = row.get("player", "")
                name_y = ly - 90
                if player and y <= name_y <= y + h:
                    out.append((player, (236, name_y, 300, 30)))
                # 可选的御主留言行：在御主名下方、紧贴「从者」标签上方。
                comment = row.get("comment", "")
                comment_y = ly - 43
                if comment and y <= comment_y <= y + h:
                    out.append((comment, (236, comment_y, 300, 22)))
            elif x == 600:
                level = row.get("level", "")
                lv_y = ly - 92
                if level and y <= lv_y <= y + h:
                    out.append((level, (650, lv_y, 120, 28)))
        return out


def _read(rows):
    """跑 read_entries，把 find_label_rows 换掉（不需要真图）。"""
    with mock.patch(
        "agent.flow.support_select.find_label_rows",
        return_value=[r["label_y"] for r in rows],
    ):
        return read_entries(None, _FakeOcr(rows), library=None)


class TestPlayerNameParsing(unittest.TestCase):
    def test_strip_decoration(self):
        """OCR 会带 emoji 和花括号——实测 `🌙炒肉师傅看见了光明✨`。"""
        self.assertEqual(clean_player_name("🌙炒肉师傅看见了光明✨"), "炒肉师傅看见了光明")
        self.assertEqual(clean_player_name("【伊兰迪斯】"), "伊兰迪斯")
        self.assertEqual(clean_player_name("  Iron  Man "), "IronMan")
        self.assertEqual(clean_player_name(""), "")

    def test_substring_match_tolerates_noise(self):
        self.assertTrue(player_match("🌙伊兰迪斯✨", "伊兰迪斯"))
        self.assertTrue(player_match("伊兰迪斯", "伊兰迪斯"))
        # 前缀/后缀（如称号）也算命中
        self.assertTrue(player_match("高难伊兰迪斯本人", "伊兰迪斯"))

    def test_open_vocabulary_no_fuzzy(self):
        """好友名是开放词表：差一个字就是另一个人，**不允许编辑距离模糊匹配**。"""
        self.assertFalse(player_match("伊兰迪丝", "伊兰迪斯"))
        self.assertFalse(player_match("伊兰迪", "伊兰迪斯"))

    def test_empty_never_matches(self):
        self.assertFalse(player_match("", "伊兰迪斯"))
        self.assertFalse(player_match("伊兰迪斯", ""))


class TestReadEntriesPlayer(unittest.TestCase):
    """好友名与「客将/好友」判定。"""

    def test_reads_player_and_level(self):
        entries = _read([
            {"label_y": 285, "player": "客将从者", "level": "。..",
             "servant": "梅林", "treasure": "永世隔绝的理想乡"},
            {"label_y": 497, "player": "🌙炒肉师傅看见了光明✨", "level": "等级18",
             "servant": "阿尔托莉雅·卡斯特", "treasure": "承继宿愿希望之剑"},
        ])
        self.assertEqual(len(entries), 2)
        self.assertTrue(entries[0].is_guest, "客将条目没有等级 → 判客将")
        self.assertEqual(entries[0].player_name, "", "客将不该有好友名")
        self.assertFalse(entries[1].is_guest)
        self.assertEqual(entries[1].player_name, "炒肉师傅看见了光明")

    def test_level_mark_overrides_position(self):
        """好友条目滚到顶部（y<320）时，靠「等级」仍能认出是好友。

        旧逻辑只看 `label_y < 320`，列表一滚动就会把好友当成客将。
        """
        entries = _read([
            {"label_y": 240, "player": "伊兰迪斯", "level": "等级18",
             "servant": "摩根", "treasure": "业已无法抵达的理想乡"},
        ])
        self.assertFalse(entries[0].is_guest, "读到等级就必须判好友")
        self.assertEqual(entries[0].player_name, "伊兰迪斯")

    def test_guest_with_junk_player_text(self):
        """客将那行 OCR 出乱码（实测 `技山老：。`）时，也要判成客将且不留下名字。"""
        entries = _read([
            {"label_y": 285, "player": "技山老：。", "level": "。..",
             "servant": "梅林", "treasure": "永世隔绝的理想乡"},
        ])
        self.assertTrue(entries[0].is_guest)
        self.assertEqual(entries[0].player_name, "")

    def test_comment_line_not_taken_as_player_name(self):
        """御主名下方有一行「御主留言」紧贴「从者」标签：必须取最上方御主名。

        2026-12-19 实机截图第 2 条：御主名「炒肉师傅看见了光明」，
        留言「我绿方块呢」；旧逻辑取离标签最近的留言，误认成好友「我绿方块呢」，
        导致指定好友怎么扫都找不到。
        """
        entries = _read([
            {"label_y": 283, "player": "三岁", "level": "等级165",
             "servant": "阿尔托莉雅·卡斯特", "treasure": "承继宿愿希望之剑"},
            {"label_y": 497, "player": "炒肉师傅看见了光明", "comment": "我绿方块呢",
             "level": "等级190", "servant": "阿尔托莉雅·卡斯特",
             "treasure": "承继宿愿希望之剑"},
            {"label_y": 702, "player": "伽蓝之心",
             "comment": "你们都去迎所长，我终于能把政哥哥请回来了",
             "level": "等级159", "servant": "赫拉克勒斯", "treasure": "射杀百头"},
        ])
        self.assertEqual(entries[0].player_name, "三岁")
        self.assertEqual(entries[1].player_name, "炒肉师傅看见了光明")
        self.assertEqual(entries[2].player_name, "伽蓝之心", "长留言也不能被当成好友名")

    def test_comment_line_with_decorated_player_name(self):
        """御主名带装饰符号 + 留言行：还原成纯文字御主名。"""
        entries = _read([
            {"label_y": 497, "player": "🌙炒肉师傅看见了光明✨", "comment": "我绿方块呢",
             "level": "等级190", "servant": "阿尔托莉雅·卡斯特",
             "treasure": "承继宿愿希望之剑"},
        ])
        self.assertEqual(entries[0].player_name, "炒肉师傅看见了光明")


class TestMatchByPlayer(unittest.TestCase):
    """两只同名从者时，靠好友名选出正确的那条（用户的实际场景）。"""

    ENTRIES = [
        SupportEntry(row_y=319, servant_name="摩根", treasure_name="业已无法抵达的理想乡",
                     player_name="心随清", is_guest=False),
        SupportEntry(row_y=519, servant_name="摩根", treasure_name="业已无法抵达的理想乡",
                     player_name="伊兰迪斯", is_guest=False),
        SupportEntry(row_y=285, servant_name="梅林", treasure_name="永世隔绝的理想乡",
                     is_guest=True),
    ]

    def test_pick_by_player_name(self):
        cand = SupportCandidate(player="伊兰迪斯", servant="摩根", source="friend")
        hit = pick_support(self.ENTRIES, [cand])
        self.assertIsNotNone(hit, "应该能按好友名选中摩根")
        entry, matched = hit
        self.assertEqual(entry.player_name, "伊兰迪斯")
        self.assertEqual(entry.row_y, 519, "必须是伊兰迪斯那一条，不能是心随清那条")
        self.assertIs(matched, cand)

    def test_player_filter_rejects_other_friend(self):
        """只给好友名不给从者名也能锁定（好友名前缀带装饰也要命中）。"""
        cand = SupportCandidate(player="🌙伊兰迪斯✨")
        hit = pick_support(self.ENTRIES, [cand])
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0].player_name, "伊兰迪斯")

    def test_missing_player_does_not_match(self):
        cand = SupportCandidate(player="不存在的好友")
        self.assertIsNone(pick_support(self.ENTRIES, [cand]))

    def test_guest_has_no_player(self):
        """客将条目的 player_name 为空，带 player 条件时不会被误选。"""
        cand = SupportCandidate(player="伊兰迪斯", source="any")
        hit = pick_support(self.ENTRIES, [cand])
        self.assertEqual(hit[0].servant_name, "摩根")

    def test_candidate_chain_order_still_wins(self):
        """候选链仍是「先严格后宽松」：严格条件命中就不走兜底。"""
        chain = [
            SupportCandidate(player="伊兰迪斯", servant="摩根", source="friend"),
            SupportCandidate(servant="摩根", source="friend"),
            SupportCandidate(source="any"),
        ]
        entry, cand = pick_support(self.ENTRIES, chain)
        self.assertEqual(entry.player_name, "伊兰迪斯")
        self.assertEqual(cand.player, "伊兰迪斯")

    def test_entry_without_player_skipped_when_player_required(self):
        e = SupportEntry(row_y=100, servant_name="摩根", player_name="")
        self.assertFalse(entry_matches(e, SupportCandidate(player="伊兰迪斯", servant="摩根")))


if __name__ == "__main__":
    unittest.main()
