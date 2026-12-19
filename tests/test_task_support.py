"""任务级「指定助战」：刷量子本在任务页右侧栏单独配的从者 / 礼装 / 好友。

- 三项均可留空 → 走「设置 → 助战选择」的全局助战；
- 填了只对该任务生效：`select_fixed_quest` 选关时写入任务级提示，
  `select_support` 取走后插到候选链最前。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


G = {"group": "指定助战"}


class TestTaskSupportConfig(unittest.TestCase):
    def test_empty_by_default(self):
        from agent.flow.task_support import TaskSupportConfig

        cfg = TaskSupportConfig()
        self.assertFalse(cfg.has_support())
        self.assertEqual(cfg.candidates(), [])
        self.assertIn("未单独指定", cfg.describe())

    def test_single_fields_allowed(self):
        from agent.flow.task_support import TaskSupportConfig

        self.assertEqual(
            TaskSupportConfig(servant="摩根").candidates(),
            [{"servant": "摩根", **G}],
        )
        self.assertEqual(
            TaskSupportConfig(friend="伊兰迪斯").candidates(),
            [{"player": "伊兰迪斯", **G}],
        )
        self.assertEqual(
            TaskSupportConfig(ce="万华镜").candidates(),
            [{"ce": "万华镜", **G}],
        )

    def test_full_fields_with_ce_fallback(self):
        from agent.flow.task_support import TaskSupportConfig

        cfg = TaskSupportConfig(
            servant="摩根",
            servant_ids=("1000600",),
            ce="万华镜",
            ce_ids=("9400340",),
            friend="伊兰迪斯",
        )
        self.assertEqual(
            cfg.candidates(),
            [
                {
                    "servant": "摩根",
                    "servant_ids": ["1000600"],
                    "player": "伊兰迪斯",
                    "ce": "万华镜",
                    "ce_ids": ["9400340"],
                    **G,
                },
                {
                    "servant": "摩根",
                    "servant_ids": ["1000600"],
                    "player": "伊兰迪斯",
                    **G,
                },
            ],
        )
        # 同组标记：select_support 会把「带礼装」和「去礼装」一起当主目标扫全表
        self.assertEqual(cfg.candidates()[0]["group"], cfg.candidates()[1]["group"])
        self.assertIn("从者=摩根", cfg.describe())
        self.assertIn("礼装=万华镜", cfg.describe())
        self.assertIn("好友=伊兰迪斯", cfg.describe())

    def test_normalized_strips_and_filters(self):
        from agent.flow.task_support import TaskSupportConfig

        cfg = TaskSupportConfig(
            servant=" 摩根 ", servant_ids=("abc", " 100 "), ce=" ", ce_ids=(" 9400340 ",), friend=" 玩家 "
        ).normalized()
        self.assertEqual(cfg.servant, "摩根")
        self.assertEqual(cfg.servant_ids, ("100",))
        self.assertEqual(cfg.ce, "")
        self.assertEqual(cfg.ce_ids, ("9400340",))
        self.assertEqual(cfg.friend, "玩家")


class TestTaskSupportStore(unittest.TestCase):
    def test_roundtrip_per_task_and_clear(self):
        from agent.flow.task_support import TaskSupportConfig, TaskSupportStore

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "task_support.json"
            store = TaskSupportStore(path)
            self.assertFalse(store.load("量子本-调度").has_support())

            store.set(
                "量子本-调度",
                TaskSupportConfig(
                    servant="摩根",
                    servant_ids=("1000600",),
                    ce="万华镜",
                    ce_ids=("9400340",),
                    friend="伊兰迪斯",
                ),
            )
            store.set("另一个任务", TaskSupportConfig(friend="别人"))
            cfg = TaskSupportStore(path).load("量子本-调度")
            self.assertEqual(cfg.servant, "摩根")
            self.assertEqual(cfg.servant_ids, ("1000600",))
            self.assertEqual(cfg.ce, "万华镜")
            self.assertEqual(cfg.ce_ids, ("9400340",))
            self.assertEqual(cfg.friend, "伊兰迪斯")
            # 别的任务不受影响
            self.assertEqual(TaskSupportStore(path).load("另一个任务").friend, "别人")

            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["tasks"]["量子本-调度"]["friend"], "伊兰迪斯")

            # 全空保存 = 删除该任务的单独设置
            store.set("量子本-调度", TaskSupportConfig())
            self.assertFalse(TaskSupportStore(path).load("量子本-调度").has_support())
            self.assertEqual(TaskSupportStore(path).load("另一个任务").friend, "别人")

    def test_corrupt_file_falls_back_to_empty(self):
        from agent.flow.task_support import TaskSupportStore

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "task_support.json"
            path.write_text("{not json", encoding="utf-8")
            self.assertFalse(TaskSupportStore(path).load("量子本-调度").has_support())


class TestSelectFixedQuestActionSupport(unittest.TestCase):
    def setUp(self):
        from agent.custom import context

        context.clear_task_support_candidates()

    def tearDown(self):
        from agent.custom import context

        context.clear_task_support_candidates()

    def _run(self, param, stored_cfg):
        from agent.custom import context
        from agent.custom.select_fixed_quest import SelectFixedQuestAction

        captured: dict = {}

        class _FakeNav:
            def run(self):
                return SimpleNamespace(
                    ok=True, trace=[], point=(900, 200), ap=100, reason="ok"
                )

        def fake_build(screencap, click, library, ocr, **kwargs):
            captured.update(kwargs)
            return _FakeNav()

        fake_ctx = SimpleNamespace(tasker=SimpleNamespace(controller=object()))
        with (
            mock.patch("agent.custom.page_gate.enter_page", return_value=None),
            mock.patch.object(
                context,
                "controller_adapters",
                return_value=(lambda: None, lambda x, y: True),
            ),
            mock.patch.object(context, "get_templates", return_value=object()),
            mock.patch.object(
                context, "swipe_adapter", return_value=lambda *a, **k: True
            ),
            mock.patch(
                "agent.flow.refill_ap.build_refill_ap",
                return_value=SimpleNamespace(run=lambda n: True),
            ),
            mock.patch(
                "agent.flow.select_fixed_quest.build_select_fixed_quest",
                side_effect=fake_build,
            ),
            mock.patch(
                "agent.flow.task_support.TaskSupportStore.load",
                return_value=stored_cfg,
            ) as mocked_load,
        ):
            ok = SelectFixedQuestAction().run(
                fake_ctx, SimpleNamespace(custom_action_param=param)
            )
        return ok, captured, mocked_load

    def test_task_key_loads_task_support_and_passes_sleep(self):
        from agent.custom import context
        from agent.flow.task_support import TaskSupportConfig

        stored = TaskSupportConfig(
            servant="摩根", servant_ids=("1000600",), friend="伊兰迪斯"
        )
        ok, captured, mocked_load = self._run(
            {"keywords": ["宝物库", "极级"], "ap_cost": 40, "task_key": "量子本-调度"},
            stored,
        )
        self.assertTrue(ok)
        mocked_load.assert_called_once_with("量子本-调度")
        self.assertEqual(captured["keywords"], ("宝物库", "极级"))
        self.assertEqual(captured["ap_cost"], 40)
        self.assertIsNotNone(captured.get("sleep"))
        self.assertEqual(
            context.take_task_support_candidates(), stored.candidates()
        )
        self.assertEqual(context.take_task_support_candidates(), [])

    def test_empty_task_support_falls_back_to_global(self):
        from agent.custom import context
        from agent.flow.task_support import TaskSupportConfig

        ok, _captured, mocked_load = self._run(
            {"task_key": "量子本-调度"}, TaskSupportConfig()
        )
        self.assertTrue(ok)
        mocked_load.assert_called_once_with("量子本-调度")
        self.assertEqual(context.take_task_support_candidates(), [])

    def test_no_task_key_leaves_hint_empty(self):
        from agent.custom import context
        from agent.flow.task_support import TaskSupportConfig

        ok, _captured, mocked_load = self._run(
            {"keywords": ["宝物库", "极级"]}, TaskSupportConfig(servant="摩根")
        )
        self.assertTrue(ok)
        mocked_load.assert_not_called()
        self.assertEqual(context.take_task_support_candidates(), [])


class TestPipelineWiring(unittest.TestCase):
    def _nodes(self):
        nodes = {}
        for path in (ROOT / "assets/resource/base/pipeline").glob("*.json"):
            nodes.update(json.loads(path.read_text(encoding="utf-8")))
        return nodes

    def test_qp_selector_binds_task_key_for_support(self):
        nodes = self._nodes()
        param = nodes["量子本-选关卡"]["action"]["param"]
        self.assertEqual(param["custom_action"], "select_fixed_quest")
        self.assertEqual(param["custom_action_param"].get("task_key"), "量子本-调度")
        self.assertEqual(param["custom_action_param"].get("keywords"), ["宝物库", "极级"])


if __name__ == "__main__":
    unittest.main()