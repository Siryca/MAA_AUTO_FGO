"""PySide6 主窗口：连接页 / 任务页 / 运行页 / 战斗配置页。

战斗配置页（用户需求）是当前唯一完整实现的页：配置单一从者的技能使用顺序，
不填则默认第 1 回合全开（1→2→3）。其余页在 M5 逐步补。

本模块只在 PySide6 就绪时被 app/gui.run_gui() 导入，headless 不加载。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from agent.data.servant_index import ServantIndex, build_index
from agent.battle.skill_config import SkillConfigStore

# 开发环境 chaldea 数据目录。正式版走 M4 数据管线切片（TODO）。
_DEFAULT_CHALDEA = Path("G:/FGO_Auto/chaldea/userdata/game")


def _name_cn_path() -> Path:
    from agent.infra.paths import paths  # noqa: PLC0415

    return paths().resource / "base" / "servant_names_cn.json"


def _build_index() -> ServantIndex | None:
    """构建从者索引。chaldea 数据不可用时返回 None（页面降级为空）。"""
    if not _DEFAULT_CHALDEA.is_dir():
        return None
    try:
        return build_index(_DEFAULT_CHALDEA, _name_cn_path())
    except Exception:  # noqa: BLE001
        return None


class SkillConfigPage(QWidget):
    """战斗配置页：从者技能使用顺序。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._index = _build_index()
        self._store = SkillConfigStore()
        self._current_id: str | None = None

        layout = QVBoxLayout(self)
        title = QLabel("战斗配置 — 从者技能使用顺序")
        title.setStyleSheet("font-size:16px;font-weight:bold;")
        layout.addWidget(title)

        hint = QLabel("为单一从者配置技能释放顺序。不配置的从者默认第 1 回合全开（1→2→3），"
                      "之后每回合技能冷却完毕就按顺序释放。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#888;")
        layout.addWidget(hint)

        # 搜索行
        search_row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("搜索从者名字 / 职阶（如：阿尔托莉雅、Saber）")
        self._search.returnPressed.connect(self._do_search)
        search_btn = QPushButton("搜索")
        search_btn.clicked.connect(self._do_search)
        search_row.addWidget(self._search, 1)
        search_row.addWidget(search_btn)
        layout.addLayout(search_row)

        # 左右分栏：从者列表 + 配置面板
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._list = QListWidget()
        self._list.itemSelectionChanged.connect(self._on_select)
        splitter.addWidget(self._list)

        panel = QWidget()
        panel_layout = QVBoxLayout(panel)
        self._panel_title = QLabel("请选择从者")
        self._panel_title.setStyleSheet("font-weight:bold;")
        panel_layout.addWidget(self._panel_title)

        self._order_combos: list[QComboBox] = []
        for pos in range(1, 4):
            row = QHBoxLayout()
            row.addWidget(QLabel(f"第 {pos} 个释放："))
            combo = QComboBox()
            combo.addItems(["技能 1", "技能 2", "技能 3"])
            combo.setCurrentIndex(pos - 1)
            self._order_combos.append(combo)
            row.addWidget(combo, 1)
            panel_layout.addLayout(row)

        self._save_btn = QPushButton("保存配置")
        self._save_btn.clicked.connect(self._save)
        self._save_btn.setEnabled(False)
        panel_layout.addWidget(self._save_btn)

        self._remove_btn = QPushButton("清除配置（恢复默认全开）")
        self._remove_btn.clicked.connect(self._remove)
        self._remove_btn.setEnabled(False)
        panel_layout.addWidget(self._remove_btn)

        panel_layout.addStretch(1)
        splitter.addWidget(panel)
        splitter.setSizes([320, 420])
        layout.addWidget(splitter, 1)

        self._reload_list()

    # ---- 从者列表 ----

    def _reload_list(self) -> None:
        self._list.clear()
        if self._index is None:
            self._list.addItem("（chaldea 数据不可用）")
            return
        for entry in self._index.all_entries()[:50]:
            self._add_item(entry)

    def _add_item(self, entry) -> None:
        text = f"{entry.display_name}　{entry.class_name} {entry.rarity}★"
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, str(entry.servant_id))
        self._list.addItem(item)

    def _do_search(self) -> None:
        query = self._search.text()
        self._list.clear()
        if self._index is None:
            return
        for entry in self._index.search(query, limit=100):
            self._add_item(entry)

    # ---- 配置面板 ----

    def _on_select(self) -> None:
        items = self._list.selectedItems()
        if not items:
            return
        sid = items[0].data(Qt.ItemDataRole.UserRole)
        self._current_id = sid
        entry = self._index.get(int(sid)) if self._index else None
        name = entry.display_name if entry else sid
        self._panel_title.setText(f"{name}（{entry.class_name} {entry.rarity}★）" if entry else name)

        order = self._store.order_for(sid)
        for pos, index in enumerate(order):
            self._order_combos[pos].setCurrentIndex(index - 1)

        self._save_btn.setEnabled(True)
        self._remove_btn.setEnabled(True)

    def _current_order(self) -> tuple[int, ...]:
        return tuple(combo.currentIndex() + 1 for combo in self._order_combos)

    def _save(self) -> None:
        if self._current_id is None:
            return
        order = self._current_order()
        if len(set(order)) != 3:
            QMessageBox.warning(self, "配置无效", "技能释放顺序不能重复，请为每个位置选择不同技能。")
            return
        try:
            self._store.set_order(self._current_id, order)
            self._store.save()
        except ValueError as exc:
            QMessageBox.warning(self, "配置无效", str(exc))
            return
        QMessageBox.information(self, "已保存", f"已保存：技能顺序 {'→'.join(map(str, order))}")

    def _remove(self) -> None:
        if self._current_id is None:
            return
        self._store.remove(self._current_id)
        self._store.save()
        # 重置面板为默认顺序
        for pos, combo in enumerate(self._order_combos):
            combo.setCurrentIndex(pos)
        QMessageBox.information(self, "已清除", "已恢复默认（第 1 回合全开 1→2→3）")


class MainWindow(QMainWindow):
    """主窗口。当前只有战斗配置页，其余页后续补。"""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MAA_AUTO_FGO")
        self.resize(900, 620)
        self.setCentralWidget(SkillConfigPage(self))


def run_window() -> int:
    """GUI 入口（app/gui.py 调用）。"""
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()
