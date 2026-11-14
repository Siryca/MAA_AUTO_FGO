"""流程导航的「滚动找入口」行为（2026-11-14 用户指出后补）。

**背景**

迦勒底之门列表顶部会按活动期插入数量不定的活动关卡入口，所以「每日任务」
的 y 位置会浮动。2026-11-14 实测：活动关掉之后少了一行，入口从 y≈215 变成
要下滚 4 屏才出现在 y≈562。用户明确说「以后有活动还会在迦勒底之门上方开入口，
你要适应」。

所以定位不能是「固定 ROI 里找」或「固定行号点」，必须是：

1. 上滑归顶（起点一致，不受上次跑崩位置影响）；
2. 整列 ROI 里找；
3. 找不到就下滚一屏再找，滚到底（帧不再变化）才认输。

这些用例用假帧 + 假滚动验证状态机，不需要设备。
"""

from __future__ import annotations

import unittest

import numpy as np

from agent.flow import enter_quest as eq


class _Hit:
    def __init__(self, matched: bool, center: tuple[int, int] = (600, 400)):
        self.matched = matched
        self.score = 1.0 if matched else 0.0
        self.center = center
        self.box = (center[0] - 20, center[1] - 10, 40, 20)


class _FakeFrame:
    """带页面标记的假帧。

    `value` 决定像素内容——滚动前后 value 相同就等于「列表没动」（到顶/到底）。
    实现 `__array__` 让 `np.asarray` 能拿到真实数组，这样帧差判定是真的在算。

    ⚠ value 之间要拉开（≥40）：真实滚动一屏的灰度平均差是几十，
    只差 1 会被 `_SAME_FRAME_DIFF=2.0` 判成「没动」。
    """

    def __init__(
        self,
        value: int = 0,
        *,
        gate: bool = False,
        daily: bool = False,
        daily_list: bool = False,
        mid: bool = False,
        support: bool = False,
        main: bool = False,
        gate_tab: bool = False,
    ) -> None:
        self.value = value
        self.gate = gate
        self.daily = daily
        self.daily_list = daily_list
        self.mid = mid
        self.support = support
        self.main = main
        self.gate_tab = gate_tab
        self._arr = np.full((72, 128, 3), value, dtype=np.uint8)

    def __array__(self, dtype=None, copy=None):  # noqa: ARG002
        return self._arr if dtype is None else self._arr.astype(dtype)


class _FakeLibrary:
    """按帧上的标记决定命中，不碰真模板。"""

    def match(self, frame, name, *, roi=None, seq=0, ts=0.0):  # noqa: ARG002
        table = {
            eq.TPL_SUPPORT_MARK: frame.support,
            eq.TPL_START: False,
            eq.TPL_DAILY_TITLE: frame.daily_list,
            eq.TPL_DIFF_MID: frame.mid,
            eq.TPL_GATE_TITLE: frame.gate,
            eq.TPL_DAILY_ENTRY: frame.daily,
            eq.TPL_MAIN_UI: frame.main,
            eq.TPL_GATE_TAB: frame.gate_tab,
        }
        return _Hit(bool(table.get(name, False)))


class _Script:
    """按顺序发帧；用完就重复最后一帧（模拟「停在最后一屏」）。"""

    def __init__(self, frames: list[_FakeFrame]) -> None:
        self.frames = frames
        self.i = 0

    def __call__(self) -> _FakeFrame:
        frame = self.frames[min(self.i, len(self.frames) - 1)]
        self.i += 1
        return frame


def _nav(frames, *, scroll_down=True, scroll_up=True):
    """构造导航器；`scroll_*` 为 False 时表示调用方没注入滚动能力。"""
    clicks: list[tuple[int, int]] = []
    seen = {"down": 0, "up": 0}

    def down():
        seen["down"] += 1
        return True

    def up():
        seen["up"] += 1
        return True

    nav = eq.EnterDailyQuest(
        _Script(frames),
        lambda x, y: clicks.append((x, y)) or True,
        _FakeLibrary(),
        sleep=lambda _s: None,
        scroll_down=down if scroll_down else None,
        scroll_up=up if scroll_up else None,
        step_wait_s=0,
        scroll_wait_s=0,
    )
    return nav, clicks, seen


def _count(trace, word: str) -> int:
    return sum(1 for line in trace if line.startswith("[") and f"] {word}" in line)


class TestScrollToFindDailyEntry(unittest.TestCase):
    """入口被活动关卡挤下去时，要能滚出来。"""

    def test_entry_found_after_scroll_when_pushed_down(self):
        """首屏看不到 → 下滚一屏后出现 → 点它（用户 11-14 的实际情形）。"""
        frames = [
            _FakeFrame(10, gate=True),                    # #1 首屏：无「每日任务」
            _FakeFrame(10, gate=True),                    # #2 归顶：没动（已在顶部）
            _FakeFrame(90, gate=True),                    # #3 下滚前：仍然没有
            _FakeFrame(130, gate=True, daily=True),       # #4 下滚后（滚动确认帧）
            _FakeFrame(170, gate=True, daily=True),       # #5 看到入口 → 点击
            _FakeFrame(200, daily_list=True, mid=True),   # #6 点完 → 每日任务列表
            _FakeFrame(240, support=True),                # #7 点完中级 → 助战页
        ]
        nav, clicks, seen = _nav(frames)
        result = nav.run()
        self.assertTrue(result.ok, f"{result.reason} / {result.trace}")
        self.assertEqual(_count(result.trace, "daily_entry"), 1, f"「每日任务」只该点一次 / {result.trace}")
        self.assertEqual(_count(result.trace, "pick_mid"), 1, f"「中级」只该点一次 / {result.trace}")
        self.assertEqual(len(clicks), 2, f"应点 2 次（每日任务 + 中级），实际 {clicks}")
        self.assertEqual(seen["up"], 1, "应该先上滑归顶一次")
        self.assertEqual(seen["down"], 1, "应该下滚一次")
        self.assertTrue(any("下滑找入口" in t for t in result.trace), result.trace)

    def test_already_visible_does_not_scroll(self):
        """入口就在首屏 → 不用滚，直接点。"""
        frames = [
            _FakeFrame(10, gate=True, daily=True),        # 首屏就能看到
            _FakeFrame(140, daily_list=True, mid=True),
            _FakeFrame(200, support=True),
        ]
        nav, clicks, seen = _nav(frames)
        result = nav.run()
        self.assertTrue(result.ok, f"{result.reason} / {result.trace}")
        self.assertEqual(_count(result.trace, "daily_entry"), 1)
        self.assertEqual(seen["down"], 0, "能直接看到就不该滚")
        self.assertEqual(seen["up"], 0, "能直接看到就不该滚")

    def test_seek_top_scrolls_until_no_change(self):
        """起始停在列表中部 → 先上滑到顶（帧不再变化），再开始找。"""
        frames = [
            _FakeFrame(10, gate=True),                    # #1 停在中部
            _FakeFrame(90, gate=True),                    # #2 上滑后变了
            _FakeFrame(170, gate=True),                   # #3 再上滑又变了
            _FakeFrame(170, gate=True),                   # #4 到顶，不再变化
            _FakeFrame(200, gate=True),                   # #5 开始下滚：还没有
            _FakeFrame(240, gate=True, daily=True),       # #6 下滚后出现（确认帧）
            _FakeFrame(60, gate=True, daily=True),        # #7 看到入口 → 点击
            _FakeFrame(100, daily_list=True, mid=True),   # #8 点中级
            _FakeFrame(140, support=True),                # #9 助战页
        ]
        nav, clicks, seen = _nav(frames)
        result = nav.run()
        self.assertTrue(result.ok, f"{result.reason} / {result.trace}")
        self.assertEqual(len(clicks), 2, f"{clicks}")
        self.assertGreaterEqual(seen["up"], 2, "应该多次上滑归顶")
        self.assertTrue(any("到顶" in t for t in result.trace), result.trace)


class TestScrollFailClosed(unittest.TestCase):
    """滚不动就认输，绝不乱点。"""

    def test_scroll_to_bottom_still_missing_fails(self):
        """整列滚到底都没有「每日任务」→ 失败且一次都不点。"""
        frames = [_FakeFrame(10, gate=True)]  # 一直是同一帧 = 滚不动
        nav, clicks, _ = _nav(frames)
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertEqual(clicks, [], "找不到入口时不能点任何地方")
        self.assertTrue(any("滚到底" in t for t in result.trace), result.trace)

    def test_no_scroll_capability_fails_without_clicking(self):
        """没注入滚动能力、首屏又看不到 → 立即失败（fail-closed）。"""
        frames = [_FakeFrame(10, gate=True)]
        nav, clicks, _ = _nav(frames, scroll_down=False, scroll_up=False)
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertEqual(clicks, [])
        self.assertTrue(any("未提供滚动能力" in t for t in result.trace), result.trace)

    def test_scroll_cap_prevents_infinite_loop(self):
        """每帧都在变（有动画）也不会无限滚——次数上限兜底。"""
        frames = [_FakeFrame((i * 40) % 256, gate=True) for i in range(60)]
        nav, clicks, seen = _nav(frames)
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertEqual(clicks, [])
        self.assertLessEqual(seen["down"], 12, "下滚次数应有上限")


class TestListScroller(unittest.TestCase):
    """`make_list_scroller`：手指方向不能反。"""

    def test_down_swipe_moves_content_up(self):
        calls = []
        scroll = eq.make_list_scroller(lambda *a: calls.append(a) or True, down=True)
        scroll()
        x1, y1, x2, y2, _dur = calls[0]
        self.assertEqual(x1, x2, "竖直滑动，x 不能变")
        self.assertGreater(y1, y2, "向下翻页 = 手指往上滑（起点 y 大于终点）")

    def test_up_swipe_moves_content_down(self):
        calls = []
        scroll = eq.make_list_scroller(lambda *a: calls.append(a) or True, down=False)
        scroll()
        _x1, y1, _x2, y2, _dur = calls[0]
        self.assertLess(y1, y2, "回到更早条目 = 手指往下滑")


if __name__ == "__main__":
    unittest.main()
