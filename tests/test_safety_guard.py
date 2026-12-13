"""ADR-003 安全停止两档：判定顺序、软停计时、归位收敛、开跑前硬停。

这里分两类用例：
- **合成桩**（_StubLibrary）：验证判定顺序与状态机，不依赖任何真实图片；
- **真实截图**（tests/fixtures/captures）：验证白名单在实机画面上真的认得出。
  没有第二类，白名单就是「手抄的猜测」，一上实机就软停。
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CAPTURES = ROOT / "tests" / "fixtures" / "captures"


class _StubHit:
    def __init__(self, name: str, score: float) -> None:
        self.name = name
        self.score = score
        self.matched = False


class _StubLibrary:
    """只认预先登记的分数：模板名 → 分数。"""

    def __init__(self, scores: dict[str, float]) -> None:
        self._scores = dict(scores)

    def __contains__(self, name: str) -> bool:
        return name in self._scores

    def names(self) -> list[str]:
        return list(self._scores)

    def spec(self, name: str):
        class _Spec:
            role = "click_target"
            host = ()
            threshold = 0.9
            roi = None

        return _Spec()

    def match(self, frame, name, *, roi=None, **kwargs):  # noqa: ANN001
        return _StubHit(name, self._scores.get(name, 0.0))


def _real_library():
    from agent.infra.paths import paths as get_paths
    from agent.vision.matcher import TemplateLibrary

    app = get_paths()
    return TemplateLibrary(
        app.resource / "base" / "templates.json",
        app.resource,
        image_roots=(app.resource, app.hot_resource),
        overlay_manifest=app.hot_resource / "base" / "templates.json",
    )


def _frame(rel: str):
    from agent.infra.imaging import load_image

    return load_image(str(CAPTURES / rel))


class TestClassifyOrder(unittest.TestCase):
    def test_hard_stop_wins_over_page_anchor(self):
        """付费弹窗盖在主界面上：左上「通知」仍可见，必须先判硬停。"""
        from agent.infra.errors import SafetyStop
        from agent.safety.guard import SafetyGuard, Verdict

        library = _StubLibrary({"石头不足.png": 0.97, "main_ui.png": 0.99})
        guard = SafetyGuard(
            library,
            whitelist={"home": ("main_ui.png",)},
            thresholds={"main_ui.png": 0.90, "石头不足.png": 0.90},
            forbidden=[{"path": "石头不足.png", "content": "购买圣晶石"}],
            unknown_timeout_s=None,
        )
        with self.assertRaises(SafetyStop) as ctx:
            guard.observe(object())
        self.assertEqual(ctx.exception.template, "石头不足.png")

    def test_page_anchor_below_threshold_is_unknown(self):
        from agent.safety.guard import classify, Verdict

        library = _StubLibrary({"main_ui.png": 0.89})
        decision = classify(
            object(), library, whitelist={"home": ("main_ui.png",)}, thresholds={"main_ui.png": 0.90}
        )
        self.assertIs(decision.verdict, Verdict.UNKNOWN)

    def test_forbidden_entry_missing_from_library_is_skipped(self):
        """危险模板图还没采集（pending）时不能因为「不在库里」就崩。"""
        from agent.safety.guard import classify, Verdict

        library = _StubLibrary({"main_ui.png": 1.0})
        decision = classify(
            object(),
            library,
            whitelist={"home": ("main_ui.png",)},
            thresholds={"main_ui.png": 0.9},
            forbidden=[{"path": "safety/quartz_continue.png", "content": "圣晶石续关"}],
        )
        self.assertIs(decision.verdict, Verdict.OK)
        self.assertEqual(decision.page, "home")


class TestSoftStop(unittest.TestCase):
    def test_unknown_dwell_turns_into_soft_stop_with_screenshot(self):
        from agent.infra.errors import SoftStop
        from agent.safety.guard import SafetyGuard

        now = [0.0]
        library = _StubLibrary({})
        with tempfile.TemporaryDirectory() as tmp:
            guard = SafetyGuard(
                library,
                whitelist={},
                thresholds={},
                forbidden=[],
                unknown_timeout_s=3.0,
                clock=lambda: now[0],
                snapshot_dir=tmp,
            )
            frame = __import__("numpy").zeros((24, 32, 3), dtype="uint8")
            for t in (0.0, 1.0, 2.0):
                now[0] = t
                guard.observe(frame)
            now[0] = 3.0
            with self.assertRaises(SoftStop) as ctx:
                guard.observe(frame)
            shot = ctx.exception.screenshot
            self.assertTrue(shot and Path(shot).is_file(), shot)
            self.assertEqual(guard.unknown_frames, 0)  # 抛停后计数已清

    def test_resume_restarts_dwell_and_resets_verdict(self):
        from agent.safety.guard import SafetyGuard

        now = [10.0]
        guard = SafetyGuard(
            _StubLibrary({}),
            whitelist={},
            thresholds={},
            forbidden=[],
            unknown_timeout_s=2.0,
            clock=lambda: now[0],
        )
        frame = __import__("numpy").zeros((8, 8, 3), dtype="uint8")
        guard.observe(frame)
        now[0] = 12.0
        with self.assertRaises(Exception):
            guard.observe(frame)

        guard.resume()
        self.assertIsNone(guard.last)
        self.assertEqual(guard.unknown_frames, 0)
        guard.observe(frame)  # 计时已重开，这一次不该抛
        now[0] = 13.0
        guard.observe(frame)


class TestRealCaptures(unittest.TestCase):
    """白名单要能在真实截图上认出来，否则实机必然误软停。"""

    @classmethod
    def setUpClass(cls):
        from agent.infra.imaging import load_image
        from agent.infra.paths import paths as get_paths

        app = get_paths()
        if not app.resource.is_dir() or not CAPTURES.is_dir():
            raise unittest.SkipTest("资源或截图目录缺失")
        load_image  # 提前暴露 cv2/PIL 缺失
        cls.library = _real_library()

    def test_known_pages_are_recognised(self):
        from agent.safety.guard import build_thresholds, build_whitelist, classify, Verdict

        whitelist = build_whitelist(self.library)
        thresholds = build_thresholds(self.library)
        cases = {
            "20261108-161000/home.png": "home",
            "20261108-161000/battle_skill.png": "battle_skill",
            "20261108-161000/battle_card.png": "battle_card",
            "support/01_list.png": "support_select",
            "support/04_formation.png": "formation",
            "formation/08_empty_support.png": "formation_edit",
            "return-home/03_loot.png": "battle_loot",
            "return-home/08_ordeal_call_map.png": "main_story_map",
            "return-home/07_chapter_map.png": "main_story_map",
        }
        missing = [rel for rel in cases if not (CAPTURES / rel).is_file()]
        if missing:
            self.skipTest("缺截图 " + ", ".join(missing))
        for rel, page in cases.items():
            decision = classify(_frame(rel), self.library, whitelist=whitelist, thresholds=thresholds)
            self.assertIs(decision.verdict, Verdict.OK, f"{rel} 被判成 {decision.verdict}")
            self.assertEqual(decision.page, page, f"{rel} 认成了 {decision.page}")

    def test_purchase_popup_is_hard_stop(self):
        """付费按钮截图必须判硬停——这是两档的全部意义。"""
        from agent.safety.guard import classify, Verdict

        path = CAPTURES / "dialog" / "purchase_quartz.png"
        if not path.is_file():
            self.skipTest("缺付费弹窗截图")
        decision = classify(_frame("dialog/purchase_quartz.png"), self.library)
        self.assertIs(decision.verdict, Verdict.HARD_STOP)


class TestWhitelistIntegrity(unittest.TestCase):
    def test_every_whitelist_template_exists_in_manifest(self):
        """白名单里写错一个路径 → 那页永远认不出。清单是唯一真源。"""
        import json

        from agent.infra.paths import paths as get_paths
        from agent.safety.guard import load_whitelist

        app = get_paths()
        manifest = json.loads(
            (app.resource / "base" / "templates.json").read_text(encoding="utf-8")
        )["templates"]
        for item in load_whitelist(app.assets / "safety" / "whitelist.json")["pages"]:
            for tpl in item["templates"]:
                self.assertIn(tpl, manifest, f"{item['page']} 引用了不存在的模板 {tpl}")

    def test_build_whitelist_pulls_page_anchors_from_manifest(self):
        """page_anchor 的 host 自动并入，不用在白名单里手抄第二份。"""
        library = _real_library()
        from agent.safety.guard import build_whitelist

        pages = build_whitelist(library)
        self.assertIn("home", pages)
        self.assertIn("main_ui.png", pages["home"])
        self.assertIn("formation_edit", pages)


class TestEnsureHomeGuard(unittest.TestCase):
    def test_hard_stop_returns_result_instead_of_raising(self):
        from agent.flow.ensure_home import EnsureHome
        from agent.safety.guard import SafetyGuard

        library = _StubLibrary({"石头不足.png": 0.99, "main_ui.png": 0.0})
        guard = SafetyGuard(
            library,
            whitelist={"home": ("main_ui.png",)},
            thresholds={"main_ui.png": 0.9},
            forbidden=[{"path": "石头不足.png", "content": "购买圣晶石"}],
            unknown_timeout_s=None,
        )
        clicks: list[tuple[int, int]] = []
        nav = EnsureHome(
            screencap=lambda: object(),
            click=lambda x, y: clicks.append((x, y)) or True,
            library=library,
            max_steps=3,
            guard=guard,
        )
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertIn("硬停", result.reason)
        self.assertEqual(result.stop_kind, "hard")
        self.assertEqual(clicks, [], "硬停时不能点任何东西")

    def test_soft_stop_carries_kind_and_screenshot(self):
        from agent.flow.ensure_home import EnsureHome
        from agent.safety.guard import SafetyGuard
        import numpy as np

        library = _StubLibrary({})
        guard = SafetyGuard(
            library,
            whitelist={},
            thresholds={},
            forbidden=[],
            unknown_timeout_s=0.0,
            clock=lambda: 1.0,
        )
        clicks: list[tuple[int, int]] = []
        nav = EnsureHome(
            screencap=lambda: np.zeros((8, 8, 3), dtype="uint8"),
            click=lambda x, y: clicks.append((x, y)) or True,
            library=library,
            max_steps=3,
            guard=guard,
        )
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertEqual(result.stop_kind, "soft")
        self.assertIn("软停", result.reason)
        self.assertEqual(clicks, [])

    def test_guard_sees_page_but_navigator_has_no_action(self):
        """守卫认得页面、导航没动作：要记成「导航缺口」，而不是「认不出」。"""
        from agent.flow.ensure_home import EnsureHome
        from agent.safety.guard import SafetyGuard

        library = _StubLibrary({"formation/title_team_zh.png": 1.0})
        guard = SafetyGuard(
            library,
            whitelist={"formation_edit": ("formation/title_team_zh.png",)},
            thresholds={"formation/title_team_zh.png": 0.9},
            forbidden=[],
            unknown_timeout_s=None,
        )
        nav = EnsureHome(
            screencap=lambda: object(),
            click=lambda x, y: True,
            library=library,
            max_steps=2,
            guard=guard,
        )
        result = nav.run()
        self.assertFalse(result.ok)
        self.assertTrue(any("navigation" in line or "没有对应导航" in line for line in result.trace), result.trace)


class TestPreflight(unittest.TestCase):
    def test_preflight_blocks_only_hard_stop(self):
        from agent.safety.guard import Verdict, hard_stop_check, preflight

        library = _StubLibrary({"石头不足.png": 0.96, "main_ui.png": 1.0})
        frame = __import__("numpy").zeros((16, 16, 3), dtype="uint8")
        blocked = preflight(
            frame,
            library,
            snapshot_dir=tempfile.gettempdir(),
        )
        self.assertIs(blocked.verdict, Verdict.HARD_STOP)
        self.assertIn("石头不足", str(blocked.template))

        clean = hard_stop_check(frame, _StubLibrary({"main_ui.png": 1.0}))
        self.assertIs(clean.verdict, Verdict.OK)


class TestStopInfo(unittest.TestCase):
    """Custom Action 只能返回 True/False，两档信息必须走进程级单例带出去。"""

    def test_set_get_clear(self):
        from agent.custom import context

        context.clear_stop_info()
        self.assertIsNone(context.get_stop_info())
        context.set_stop_info("soft", "画面未识别", "logs/safety/x.png")
        info = context.get_stop_info()
        self.assertEqual(info["kind"], "soft")
        self.assertEqual(info["reason"], "画面未识别")
        self.assertEqual(info["screenshot"], "logs/safety/x.png")
        context.clear_stop_info()
        self.assertIsNone(context.get_stop_info())


class TestTemplateOverlay(unittest.TestCase):
    """热更清单必须叠加而不是整体替换：否则新版随包新增的模板对老用户不可见。"""

    def test_overlay_adds_and_overrides(self):
        import json

        from agent.vision.matcher import TemplateLibrary

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_dir = root / "base" / "image"
            base_dir.mkdir(parents=True)
            hot_dir = root / "hot" / "base" / "image"
            hot_dir.mkdir(parents=True)
            from agent.infra.imaging import save_image
            import numpy as np

            save_image(str(base_dir / "a.png"), np.zeros((10, 10, 3), dtype="uint8"))
            save_image(str(hot_dir / "b.png"), np.zeros((10, 10, 3), dtype="uint8"))

            base_manifest = root / "base_manifest.json"
            base_manifest.write_text(
                json.dumps({"templates": {"a.png": {"threshold": 0.9, "role": "click_target"}}}),
                encoding="utf-8",
            )
            hot_manifest = root / "hot_manifest.json"
            hot_manifest.write_text(
                json.dumps(
                    {
                        "templates": {
                            "a.png": {"threshold": 0.75},
                            "b.png": {"threshold": 0.95, "role": "page_anchor"},
                        }
                    }
                ),
                encoding="utf-8",
            )

            library = TemplateLibrary(
                base_manifest,
                root,
                image_roots=(root, root / "hot"),
                overlay_manifest=hot_manifest,
            )
            self.assertIn("a.png", library)
            self.assertIn("b.png", library)
            self.assertAlmostEqual(library.spec("a.png").threshold, 0.75)
            self.assertEqual(library.spec("b.png").role, "page_anchor")


if __name__ == "__main__":
    unittest.main()
