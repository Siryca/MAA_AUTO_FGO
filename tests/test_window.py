"""GUI 战斗配置页测试（offscreen，不弹窗）。"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _has_pyside() -> bool:
    try:
        import PySide6  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


needs_pyside = unittest.skipUnless(_has_pyside(), "需要 PySide6")


@needs_pyside
class TestSkillConfigPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # 每个测试独立 page，避免共享状态污染
        from app.window import SkillConfigPage

        self.page = SkillConfigPage()

    def test_list_loaded_with_chinese_names(self):
        page = self.page
        self.assertGreater(page._list.count(), 0)
        first = page._list.item(0).text()
        self.assertIn("★", first)

    def test_list_is_not_truncated_to_50(self):
        page = self.page
        if page._index is None:
            self.skipTest("没有从者索引")
        expected = len(page._index.all_entries())
        self.assertGreaterEqual(expected, 100)
        self.assertEqual(page._list.count(), expected)
        page._search.clear()
        page._do_search()
        self.assertEqual(page._list.count(), expected)

    def test_search_by_chinese_name(self):
        page = self.page
        page._search.setText("阿尔托莉雅")
        page._do_search()
        self.assertGreater(page._list.count(), 0)
        self.assertIn("阿尔托莉雅", page._list.item(0).text())

    def test_select_shows_config_panel(self):
        page = self.page
        page._list.setCurrentRow(0)
        self.assertIsNotNone(page._current_id)
        self.assertTrue(page._save_btn.isEnabled())

    def test_order_default_is_1_2_3(self):
        page = self.page
        page._list.setCurrentRow(0)
        self.assertEqual(page._current_order(), (1, 2, 3))

    def test_change_order_reflects(self):
        page = self.page
        page._list.setCurrentRow(0)
        page._order_combos[0].setCurrentIndex(2)  # 第 1 个释放 = 技能 3
        page._order_combos[2].setCurrentIndex(0)  # 第 3 个释放 = 技能 1
        self.assertEqual(page._current_order(), (3, 2, 1))


@needs_pyside
class TestTaskPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtWidgets import QAbstractItemView

        from app.client import TaskSpec
        from app.window import TaskPage

        self.TaskSpec = TaskSpec
        self.QAbstractItemView = QAbstractItemView
        self.page = TaskPage()
        self.tasks = [
            TaskSpec(name="A", label="任务 A", entry="A"),
            TaskSpec(name="B", label="任务 B", entry="B"),
            TaskSpec(name="C", label="任务 C", entry="C"),
        ]
        self.page.load(self.tasks)
        self.page.set_device_connected(True)

    def test_selection_mode_and_drag_mode(self):
        self.assertEqual(
            self.page.list.selectionMode(),
            self.QAbstractItemView.SelectionMode.ExtendedSelection,
        )
        self.assertEqual(
            self.page.list.dragDropMode(),
            self.QAbstractItemView.DragDropMode.InternalMove,
        )

    def test_multi_select_returns_list_order(self):
        self.page.list.item(2).setSelected(True)
        names = [task.name for task in self.page.selected_tasks()]
        self.assertEqual(names, ["A", "C"])
        self.assertEqual(self.page.selected_label.text(), "已选 2 个")
        self.assertIn("按列表顺序", self.page.detail_desc.text())

    def test_start_emits_all_selected_tasks(self):
        emitted = []
        self.page.start_requested.connect(lambda tasks: emitted.append(tasks))
        self.page.list.item(1).setSelected(True)
        self.page._emit_start()
        self.assertEqual(len(emitted), 1)
        self.assertEqual([task.name for task in emitted[0]], ["A", "B"])

    def test_order_changed_updates_internal_tasks(self):
        item = self.page.list.takeItem(2)
        self.page.list.insertItem(0, item)
        self.page._on_order_changed()
        self.assertEqual([task.name for task in self.page._tasks], ["C", "A", "B"])

    def test_task_items_show_name_only(self):
        """可用任务列表只显示任务名，不再附带功能简述。"""
        from app.client import TaskSpec
        from app.window import TaskPage

        long_desc = "这是一段很长的功能简述，不应该出现在任务列表里。" * 3
        page = TaskPage()
        page.load(
            [
                TaskSpec(
                    name="A",
                    label="任务 A（带说明）",
                    entry="A",
                    description=long_desc,
                    features=("要点一", "要点二"),
                )
            ]
        )
        item = page.list.item(0)
        self.assertEqual(item.text(), "任务 A（带说明）")
        self.assertNotIn("\n", item.text())
        self.assertNotIn("功能简述", item.text())
        # 右侧栏也不再铺功能简述（单任务时提示行为空且隐藏）
        self.assertNotIn("功能简述", page.detail_desc.text())
        self.assertTrue(page.detail_desc.isHidden())

    def test_features_button_visibility(self):
        """功能介绍按钮：只在选中任务时出现。"""
        page = self.page
        self.assertFalse(page.features_btn.isHidden())
        page.list.clearSelection()
        self.assertTrue(page.features_btn.isHidden())
        page.list.item(0).setSelected(True)
        self.assertFalse(page.features_btn.isHidden())

    def test_features_dialog_lists_points_one_by_one(self):
        """功能介绍弹窗按功能要点逐条罗列（每条一个 • 行 + 可换行文本），不是一整段文字。"""
        from PySide6.QtWidgets import QLabel

        from app.client import TaskSpec
        from app.window import TaskFeaturesDialog, TaskPage

        page = TaskPage()
        task = TaskSpec(
            name="A",
            label="任务 A",
            entry="A",
            description="第一句。第二句；第三句",
            features=("要点一", "要点二", "要点三"),
        )
        page.load([task])
        blocks = page._feature_blocks()
        self.assertEqual(blocks, [("任务 A", ["要点一", "要点二", "要点三"])])
        dialog = TaskFeaturesDialog(blocks)
        self.assertEqual(dialog.points(), ["要点一", "要点二", "要点三"])
        labels = [label.text() for label in dialog.findChildren(QLabel)]
        self.assertEqual(labels.count("•"), 3)
        self.assertIn("要点一", labels)
        self.assertNotIn("第一句。第二句；第三句", labels)
        self.assertTrue(all(label.wordWrap() for label in dialog._point_labels))

    def test_features_fallback_splits_description(self):
        """interface.json 没写 features 时，把 description 按句拆成要点兜底。"""
        from app.window import TaskPage

        page = self.page
        page.list.clearSelection()
        page.load(
            [
                self.TaskSpec(
                    name="A", label="任务 A", entry="A", description="第一句。第二句；第三句"
                )
            ]
        )
        self.assertEqual(page._feature_blocks(), [("任务 A", ["第一句", "第二句", "第三句"])])

    def test_features_blocks_follow_queue_order_for_multi_select(self):
        page = self.page
        page.list.item(2).setSelected(True)
        blocks = page._feature_blocks()
        self.assertEqual([title for title, _ in blocks], ["任务 A", "任务 C"])
        # 无功能要点 → 空列表（弹窗里显示占位，不会崩）
        self.assertEqual(blocks[0][1], [])

    def test_region_selector_removed_from_task_page(self):
        """区服资源选择已移到设置页统一管理，任务页不再有区服控件。"""
        from PySide6.QtWidgets import QComboBox

        self.assertFalse(hasattr(self.page, "region"))
        combo_texts = [
            combo.itemText(i)
            for combo in self.page.findChildren(QComboBox)
            for i in range(combo.count())
        ]
        self.assertNotIn("国服（base + cn）", combo_texts)


@needs_pyside
class TestTaskWorkerQueue(unittest.TestCase):
    """队列执行：资源只 prepare 一次、失败继续、停止不启动。"""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_prepare_once_and_continue_after_failure(self):
        from unittest.mock import patch

        import app.window as window

        calls = []

        class FakeRunner:
            def __init__(self, device, region="cn", on_node=None):
                self.stopping = False

            def prepare(self):
                calls.append("prepare")
                return True, "ok"

            def run(self, entry):
                calls.append(entry)
                return entry != "B", ("ok" if entry != "B" else "bad")

            def stop(self):
                pass

        started, finished, final = [], [], []
        with patch.object(window, "AutomationRunner", FakeRunner):
            worker = window.TaskWorker(
                None, [("A", "A"), ("B", "B"), ("C", "C")], "cn"
            )
            worker.task_started.connect(
                lambda index, total, label: started.append((index, total, label))
            )
            worker.task_finished.connect(
                lambda index, ok, msg: finished.append((index, ok, msg))
            )
            worker.finished_ok.connect(lambda ok, msg: final.append((ok, msg)))
            worker.run()

        self.assertEqual(calls, ["prepare", "A", "B", "C"])
        self.assertEqual(started, [(1, 3, "A"), (2, 3, "B"), (3, 3, "C")])
        self.assertEqual([item[1] for item in finished], [True, False, True])
        self.assertFalse(final[0][0])
        self.assertIn("失败 1 个", final[0][1])

    def test_soft_stop_pauses_queue_and_emits_info(self):
        """软停要停掉整条队列，并把「继续」需要的信息发出去。"""
        from unittest.mock import patch

        import app.window as window

        calls = []

        class FakeRunner:
            def __init__(self, device, region="cn", on_node=None):
                self.stopping = False
                self.last_stop = None
                self.region = region

            def prepare(self):
                calls.append("prepare")
                return True, "ok"

            def run(self, entry):
                calls.append(entry)
                if entry == "A":
                    self.last_stop = {
                        "kind": "soft",
                        "reason": "画面连续 41s 未识别",
                        "screenshot": "logs/safety/x.png",
                    }
                    return False, "失败"
                return True, "成功"

            def stop(self):
                pass

        stops, final = [], []
        with patch.object(window, "AutomationRunner", FakeRunner):
            worker = window.TaskWorker(
                None, [("任务A", "A"), ("任务B", "B"), ("任务C", "C")], "cn"
            )
            worker.safety_stop.connect(
                lambda kind, index, label, entry, reason, shot: stops.append(
                    (kind, index, label, entry, reason, shot)
                )
            )
            worker.finished_ok.connect(lambda ok, msg: final.append((ok, msg)))
            worker.run()

        self.assertEqual(calls, ["prepare", "A"], "软停后不能继续跑后面的任务")
        self.assertEqual(
            stops,
            [("soft", 1, "任务A", "A", "画面连续 41s 未识别", "logs/safety/x.png")],
        )
        self.assertFalse(final[0][0])
        self.assertIn("软停", final[0][1])
        self.assertIn("继续", final[0][1])
        self.assertEqual(worker.remaining_after(1), [("任务B", "B"), ("任务C", "C")])

    def test_stop_before_run_does_not_prepare(self):
        from unittest.mock import patch

        import app.window as window

        class FakeRunner:
            def __init__(self, device, region="cn", on_node=None):
                self.stopping = False

            def prepare(self):
                raise AssertionError("停止后不应加载资源")

            def run(self, entry):
                raise AssertionError("停止后不应执行任务")

            def stop(self):
                pass

        final = []
        with patch.object(window, "AutomationRunner", FakeRunner):
            worker = window.TaskWorker(None, [("A", "A")], "cn")
            worker.finished_ok.connect(lambda ok, msg: final.append((ok, msg)))
            worker.stop()
            worker.run()

        self.assertEqual(final, [(False, "已停止")])


@needs_pyside
class TestRunPageQueue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_queue_progress_and_final_state(self):
        from app.window import RunPage

        page = RunPage()
        page.begin(["任务 A", "任务 B"], "cn")
        self.assertEqual(page.progress_label.text(), "0/2")
        self.assertEqual(page.stop_btn.text(), "停止全部任务")
        page.task_started(1, 2, "任务 A")
        self.assertIn("第 1/2 个", page.task_title.text())
        page.task_finished(1, True, "成功")
        self.assertEqual(page.progress_label.text(), "1/2")
        page.task_finished(2, False, "失败")
        page.finish(False, "完成 2/2 个任务，失败 1 个：任务 B：失败")
        self.assertEqual(page.progress_label.text(), "2/2")
        self.assertEqual(page.state.text(), "失败")

    def test_soft_stop_shows_resume_and_state_is_paused(self):
        from app.window import RunPage

        page = RunPage()
        page.begin(["任务 A", "任务 B"], "cn")
        self.assertTrue(page.resume_btn.isHidden())

        page.show_safety_stop("soft", "画面未识别", "logs/safety/x.png")
        self.assertFalse(page.safety_banner.isHidden())
        self.assertFalse(page.resume_btn.isHidden())
        self.assertTrue(page.resume_btn.isEnabled())
        self.assertIn("继续", page.safety_banner.text())

        page.finish(False, "软停：画面未识别（已暂停队列，处理后点「继续」）")
        self.assertEqual(page.state.text(), "已暂停")

        triggered = []
        page.resume_requested.connect(lambda: triggered.append(True))
        page.resume_btn.click()
        self.assertEqual(triggered, [True])

    def test_hard_stop_has_no_resume_button(self):
        from app.window import RunPage

        page = RunPage()
        page.begin(["任务 A"], "cn")
        page.show_safety_stop("hard", "检测到购买圣晶石", "logs/safety/h.png")
        self.assertFalse(page.safety_banner.isHidden())
        self.assertTrue(page.resume_btn.isHidden())
        page.finish(False, "硬停：检测到购买圣晶石")
        self.assertEqual(page.state.text(), "已硬停")



if __name__ == "__main__":
    unittest.main()

@needs_pyside
class TestSupportConfigPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_class_filter_and_specific_servant_save(self):
        import tempfile
        from unittest.mock import patch

        from PySide6.QtWidgets import QMessageBox

        from agent.battle.support_config import SupportConfigStore
        from app.window import SupportConfigPage

        with tempfile.TemporaryDirectory() as tmp:
            page = SupportConfigPage()
            page._store = SupportConfigStore(Path(tmp) / "support.json")
            self.assertGreater(page._servant.count(), 100)
            page._class_filter.setCurrentIndex(page._class_filter.findData("Caster"))
            target = -1
            for i in range(page._servant.count()):
                if "阿尔托莉雅·卡斯特" in page._servant.itemText(i):
                    target = i
                    break
            self.assertGreater(target, 0)
            page._servant.setCurrentIndex(target)
            with patch.object(QMessageBox, "information", return_value=None):
                page._save()
            cfg = SupportConfigStore(Path(tmp) / "support.json").load()
            self.assertEqual(cfg.servant, "阿尔托莉雅·卡斯特")
            self.assertEqual(cfg.servant_ids, ("504500",))
            self.assertEqual(cfg.class_name, "Caster")

    def test_ce_picker_save_and_default_empty(self):
        import tempfile
        from unittest.mock import patch

        from PySide6.QtWidgets import QMessageBox

        from agent.battle.support_config import SupportConfigStore
        from app.window import SupportConfigPage

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "support.json"
            page = SupportConfigPage()
            page._store = SupportConfigStore(path)
            page._load()
            self.assertGreater(page._ce.count(), 1000)
            self.assertEqual(page._ce.currentIndex(), 0)
            self.assertIsNone(page._ce.currentData())
            with patch.object(QMessageBox, "information", return_value=None):
                page._save()
            cfg = SupportConfigStore(path).load()
            self.assertEqual(cfg.ce, "")
            self.assertEqual(cfg.ce_ids, ())

            page2 = SupportConfigPage()
            page2._store = SupportConfigStore(path)
            page2._load()
            target = -1
            for i in range(page2._ce.count()):
                if "万华镜" in page2._ce.itemText(i):
                    target = i
                    break
            self.assertGreater(target, 0)
            page2._ce.setCurrentIndex(target)
            with patch.object(QMessageBox, "information", return_value=None):
                page2._save()
            cfg = SupportConfigStore(path).load()
            self.assertEqual(cfg.ce, "万华镜")
            self.assertEqual(cfg.ce_ids, ("9400340",))

            # 重新打开页面应回填到同一礼装
            page3 = SupportConfigPage()
            page3._store = SupportConfigStore(path)
            page3._load()
            self.assertEqual(page3._ce.currentData(), 9400340)


@needs_pyside
class TestAtlasPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _atlas(self):
        from agent.data.atlas_index import AtlasEntry, AtlasIndex

        return AtlasIndex(
            {
                "servant": [
                    AtlasEntry(
                        kind="servant",
                        entry_id=100100,
                        no=2,
                        name="アルトリア",
                        name_cn="阿尔托莉雅",
                        subtitle="Saber · ★5",
                        rarity=5,
                        tags=("Saber", "★5"),
                        fields=(("职阶", "Saber"), ("ATK", "11,221")),
                    )
                ],
                "craft_essence": [
                    AtlasEntry(
                        kind="craft_essence",
                        entry_id=9400010,
                        no=1,
                        name="頑強",
                        name_cn="顽强",
                        subtitle="概念礼装 · ★5",
                        rarity=5,
                        tags=("★5",),
                    )
                ],
            }
        )

    def test_set_atlas_and_search(self):
        from app.window import AtlasPage

        page = AtlasPage(image_enabled=False)
        page.set_atlas(self._atlas())
        self.assertEqual(page._tabs.count(), 6)
        self.assertEqual(page._list.count(), 1)
        self.assertEqual(page._detail_title.text(), "阿尔托莉雅")
        self.assertIn("Saber", page._detail_tags.text())

        page._search.setText("顽强")
        page._apply_filters()
        self.assertEqual(page._list.count(), 0)
        page._tabs.setCurrentIndex(1)
        self.assertEqual(page._list.count(), 1)
        self.assertEqual(page._detail_title.text(), "顽强")
        self.assertIn("1 / 1", page._count.text())

    def test_facet_filter(self):
        from app.window import AtlasPage

        page = AtlasPage(image_enabled=False)
        page.set_atlas(self._atlas())
        self.assertEqual(page._facet.count(), 2)
        page._facet.setCurrentIndex(1)
        self.assertEqual(page._facet.currentData(), "Saber")
        self.assertEqual(page._list.count(), 1)


@needs_pyside
class TestResponsiveLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_pages_use_scroll_fallback(self):
        from PySide6.QtWidgets import QScrollArea

        from app.window import MainWindow

        window = MainWindow()
        window.resize(820, 560)
        self.app.processEvents()
        self.assertLessEqual(window.minimumWidth(), 820)
        self.assertEqual(window._sidebar.width(), 156)
        for index in range(window._stack.count()):
            area = window._stack.widget(index)
            self.assertIsInstance(area, QScrollArea)
            self.assertTrue(area.widgetResizable())
        window.close()
        window.deleteLater()

    def test_atlas_splitter_switches_orientation(self):
        from PySide6.QtCore import Qt

        from app.window import AtlasPage

        page = AtlasPage(image_enabled=False)
        page.resize(700, 600)
        page._apply_responsive_layout()
        self.assertEqual(page._split.orientation(), Qt.Orientation.Vertical)
        page.resize(1100, 600)
        page._apply_responsive_layout()
        self.assertEqual(page._split.orientation(), Qt.Orientation.Horizontal)


@needs_pyside
class TestDailyConfigPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_defaults_and_save(self):
        import tempfile
        from unittest.mock import patch

        from PySide6.QtWidgets import QMessageBox

        from agent.flow.daily_config import DailyQuestConfigStore
        from app.window import DailyConfigPage

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "daily.json"
            page = DailyConfigPage()
            page._store = DailyQuestConfigStore(path)
            page._load()
            self.assertEqual(page._category.currentData(), "exp")
            self.assertEqual(page._difficulty.currentData(), "中级")
            self.assertEqual(
                [page._difficulty.itemText(i) for i in range(page._difficulty.count())],
                ["初级", "中级", "上级", "超级", "极级"],
            )
            self.assertEqual(
                [page._category.itemData(i) for i in range(page._category.count())],
                ["exp", "class", "qp"],
            )
            self.assertIn("留空", page._rotation.text())

            page._category.setCurrentIndex(page._category.findData("class"))
            page._difficulty.setCurrentIndex(page._difficulty.findData("极级"))
            self.assertIn("材料本", page._preview.text())
            self.assertIn("极级", page._preview.text())
            with patch.object(QMessageBox, "information", return_value=None):
                page._save()
            cfg = DailyQuestConfigStore(path).load()
            self.assertEqual(cfg.category, "class")
            self.assertEqual(cfg.difficulty, "极级")

            page2 = DailyConfigPage()
            page2._store = DailyQuestConfigStore(path)
            page2._load()
            self.assertEqual(page2._category.currentData(), "class")
            self.assertEqual(page2._difficulty.currentData(), "极级")

    def test_settings_page_has_daily_tab(self):
        from PySide6.QtWidgets import QTabWidget

        from app.window import SettingsPage

        page = SettingsPage()
        tabs = page.findChild(QTabWidget)
        self.assertIsNotNone(tabs)
        names = [tabs.tabText(i) for i in range(tabs.count())]
        self.assertIn("每日任务", names)

    def test_support_fields_can_be_empty_and_saved(self):
        import tempfile
        from unittest.mock import patch

        from PySide6.QtWidgets import QMessageBox

        from agent.flow.daily_config import DailyQuestConfigStore
        from app.window import DailyConfigPage

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "daily.json"
            page = DailyConfigPage()
            page._store = DailyQuestConfigStore(path)
            page._load()
            # 三项默认都为空
            self.assertEqual(page._servant.currentData(), None)
            self.assertEqual(page._ce.currentData(), None)
            self.assertEqual(page._friend.text(), "")
            with patch.object(QMessageBox, "information", return_value=None):
                page._save()
            cfg = DailyQuestConfigStore(path).load()
            self.assertFalse(cfg.has_support())
            self.assertEqual(cfg.support_candidates(), [])

            page._category.setCurrentIndex(page._category.findData("qp"))
            target = -1
            for i in range(page._servant.count()):
                if "阿尔托莉雅·卡斯特" in page._servant.itemText(i):
                    target = i
                    break
            self.assertGreater(target, 0)
            page._servant.setCurrentIndex(target)
            ce_target = -1
            for i in range(page._ce.count()):
                if "万华镜" in page._ce.itemText(i):
                    ce_target = i
                    break
            self.assertGreater(ce_target, 0)
            page._ce.setCurrentIndex(ce_target)
            page._friend.setText("伊兰迪斯")
            self.assertIn("从者=阿尔托莉雅·卡斯特", page._preview.text())
            with patch.object(QMessageBox, "information", return_value=None):
                page._save()
            cfg = DailyQuestConfigStore(path).load()
            self.assertEqual(cfg.category, "qp")
            self.assertEqual(cfg.support_servant, "阿尔托莉雅·卡斯特")
            self.assertEqual(cfg.support_servant_ids, ("504500",))
            self.assertEqual(cfg.support_ce, "万华镜")
            self.assertEqual(cfg.support_ce_ids, ("9400340",))
            self.assertEqual(cfg.support_friend, "伊兰迪斯")

            page2 = DailyConfigPage()
            page2._store = DailyQuestConfigStore(path)
            page2._load()
            self.assertEqual(page2._servant.currentData(), 504500)
            self.assertEqual(page2._ce.currentData(), 9400340)
            self.assertEqual(page2._friend.text(), "伊兰迪斯")

            # 清空三项再保存 → 回到「都不指定」
            page2._servant.setCurrentIndex(0)
            page2._ce.setCurrentIndex(0)
            page2._friend.setText("")
            with patch.object(QMessageBox, "information", return_value=None):
                page2._save()
            self.assertFalse(DailyQuestConfigStore(path).load().has_support())


@needs_pyside
class TestTaskSupportBox(unittest.TestCase):
    """任务页右侧栏：刷量子本的单独指定助战框。"""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_box_only_for_qp_task_and_saves_per_task(self):
        import tempfile

        from agent.flow.task_support import TASK_QP_ENTRY, TaskSupportStore
        from app.client import TaskSpec
        from app.window import TaskPage

        with tempfile.TemporaryDirectory() as tmp:
            store = TaskSupportStore(Path(tmp) / "task_support.json")
            page = TaskPage()
            page._support_store = store
            page.load(
                [
                    TaskSpec(name="回主界面", label="回主界面", entry="回主界面"),
                    TaskSpec(name="刷量子本", label="刷量子本", entry=TASK_QP_ENTRY),
                ]
            )
            # 默认选中第一个（回主界面）→ 框隐藏
            self.assertTrue(page._support_box.isHidden())

            # 选中「刷量子本」→ 框显示，默认三项都为空
            page.list.clearSelection()
            page.list.item(1).setSelected(True)
            self.assertFalse(page._support_box.isHidden())
            self.assertIsNone(page._support_servant.currentData())
            self.assertIsNone(page._support_ce.currentData())
            self.assertEqual(page._support_friend.text(), "")
            self.assertFalse(store.load(TASK_QP_ENTRY).has_support())

            # 填三项 → 自动保存（仅刷量子本）
            target = -1
            for i in range(page._support_servant.count()):
                if "阿尔托莉雅·卡斯特" in page._support_servant.itemText(i):
                    target = i
                    break
            self.assertGreater(target, 0)
            page._support_servant.setCurrentIndex(target)
            ce_target = -1
            for i in range(page._support_ce.count()):
                if "万华镜" in page._support_ce.itemText(i):
                    ce_target = i
                    break
            self.assertGreater(ce_target, 0)
            page._support_ce.setCurrentIndex(ce_target)
            page._support_friend.setText("伊兰迪斯")
            page._on_task_support_changed()
            cfg = store.load(TASK_QP_ENTRY)
            self.assertEqual(cfg.servant, "阿尔托莉雅·卡斯特")
            self.assertEqual(cfg.servant_ids, ("504500",))
            self.assertEqual(cfg.ce, "万华镜")
            self.assertEqual(cfg.ce_ids, ("9400340",))
            self.assertEqual(cfg.friend, "伊兰迪斯")

            # 切到别的任务 → 隐藏；切回 → 回填
            page.list.clearSelection()
            page.list.item(0).setSelected(True)
            self.assertTrue(page._support_box.isHidden())
            page.list.clearSelection()
            page.list.item(1).setSelected(True)
            self.assertFalse(page._support_box.isHidden())
            self.assertEqual(page._support_servant.currentData(), 504500)
            self.assertEqual(page._support_ce.currentData(), 9400340)
            self.assertEqual(page._support_friend.text(), "伊兰迪斯")

            # 清空三项 → 保存为「未单独指定」
            page._support_servant.setCurrentIndex(0)
            page._support_ce.setCurrentIndex(0)
            page._support_friend.setText("")
            page._on_task_support_changed()
            self.assertFalse(store.load(TASK_QP_ENTRY).has_support())


@needs_pyside
class TestSettingsRegion(unittest.TestCase):
    """区服资源选择已从任务页右侧栏移到「设置 → 常规」统一管理。"""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_region_persists_in_runtime_settings(self):
        import tempfile

        from agent.infra.runtime_settings import RuntimeSettingsStore
        from app.window import SettingsPage

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.json"
            store = RuntimeSettingsStore(path)
            page = SettingsPage()
            page._runtime_store = store
            page.region.setCurrentIndex(page.region.findData("cn"))
            self.assertEqual(page.current_region(), "cn")
            self.assertEqual(store.load().region, "cn")

            jp_index = page.region.findData("jp")
            self.assertGreaterEqual(jp_index, 0)
            page.region.setCurrentIndex(jp_index)
            self.assertEqual(page.current_region(), "jp")
            saved = RuntimeSettingsStore(path).load()
            self.assertEqual(saved.region, "jp")
            # 其它设置不被区服切换覆盖
            self.assertEqual(saved.friend_request, "reject")
            self.assertEqual(saved.update_channel, "stable")

            emitted = []
            page.region_changed.connect(emitted.append)
            base_index = page.region.findData("base")
            page.region.setCurrentIndex(base_index)
            self.assertEqual(emitted, ["base"])
            self.assertEqual(RuntimeSettingsStore(path).load().region, "base")
