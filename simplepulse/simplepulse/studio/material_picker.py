"""Searchable library browser shared by global, component and acoustic forms."""

from copy import deepcopy
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, QComboBox,
    QLabel, QTableWidget, QTableWidgetItem, QHeaderView, QDialogButtonBox, QPushButton)

from ..materials import catalog, matches, reference_text, validate_record


class MaterialLibraryDialog(QDialog):
    def __init__(self, kind, parent=None, selected_id=None):
        super().__init__(parent)
        self.kind = kind
        self.record = None
        self.setWindowTitle("管材选择库" if kind == "solid" else "流体选择库")
        self.resize(980, 650)
        self.setMinimumSize(720, 480)
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索中文、英文或牌号，例如：316L、PE100、氮气、R134a")
        self.category = QComboBox()
        self.category.addItem("全部类别", None)
        self.entries = catalog(kind)
        for category in dict.fromkeys(r["category"] for r in self.entries):
            self.category.addItem(category, category)
        row.addWidget(self.search, 1)
        row.addWidget(self.category)
        layout.addLayout(row)
        self.count = QLabel()
        layout.addWidget(self.count)
        self.table = QTableWidget(0, 6)
        headers = ["材料", "类别", "密度 / kg·m⁻³", "E / GPa", "泊松比", "参考温度"] if kind == "solid" else [
            "流体", "类别", "密度 / kg·m⁻³", "声速 / m·s⁻¹", "相态", "参考温度 / 绝压"]
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table, 1)
        self.details = QLabel("选择一个条目以查看数据来源与适用条件。")
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.RichText)
        self.details.setOpenExternalLinks(True)
        self.details.setMinimumHeight(110)
        layout.addWidget(self.details)
        hint = QLabel("选中后填入参考数值，可继续手动修改。检索关键词不表示不同标准牌号可以互相替代。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("使用此材料")
        self.buttons.accepted.connect(self.accept_selected)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.table.itemSelectionChanged.connect(self.show_details)
        self.table.itemDoubleClicked.connect(lambda *_: self.accept_selected())
        self.search.textChanged.connect(self.populate)
        self.category.currentIndexChanged.connect(self.populate)
        self.populate()
        if selected_id:
            for row in range(self.table.rowCount()):
                if self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)["id"] == selected_id:
                    self.table.selectRow(row)
                    self.table.scrollToItem(self.table.item(row, 0))
                    break

    def populate(self):
        rows = catalog(self.kind, self.search.text(), self.category.currentData())
        self.record = None
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        for row, record in enumerate(rows):
            props = record["properties"]
            if self.kind == "solid":
                values = [record["name"], record["category"], f"{props['density']:.6g}",
                          f"{props['young_modulus']/1e9:.6g}", f"{props['poisson_ratio']:.5g}", f"{record['temperature_c']:g} °C"]
            else:
                speed = props["speed_of_sound"]
                values = [record["name"], record["category"], f"{props['density']:.6g}",
                          "需补填声速" if speed is None else f"{speed:.6g}", record["phase"], reference_text(record)]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, record)
                self.table.setItem(row, column, item)
        self.table.blockSignals(False)
        self.count.setText(f"显示 {len(rows)} / {len(self.entries)} 个条目 · SI 单位 · 离线材料库")
        if rows:
            self.table.selectRow(0)
        self.show_details()

    def show_details(self):
        row = self.table.currentRow()
        self.record = deepcopy(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)) if row >= 0 and self.table.item(row, 0) else None
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.record is not None)
        if self.record is None:
            self.details.setText("未找到匹配条目，可更换关键词或类别。")
            return
        r = self.record
        source = r["source"]
        self.details.setText(f"<b>{escape(r['name'])}</b> · {escape(reference_text(r))}<br>"
            f"{escape(r['notes'])}<br>来源：<a href='{escape(source['url'], quote=True)}'>{escape(source['title'])}</a><br>"
            f"数据依据：{escape(source['basis'])}")

    def accept_selected(self):
        if self.record is not None:
            self.accept()


class MaterialPicker(QWidget):
    selected = Signal(object)

    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind, self.record = kind, None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.button = QPushButton("选择管材…" if kind == "solid" else "选择流体…")
        self.button.clicked.connect(self.browse)
        self.label = QLabel("自定义参数 / 尚未选择库条目")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setObjectName("muted")
        layout.addWidget(self.button)
        layout.addWidget(self.label)

    def browse(self):
        dialog = MaterialLibraryDialog(self.kind, self, self.record["id"] if self.record else None)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_record(dialog.record)

    def apply_record(self, record):
        validate_record(record, self.kind)
        self.set_record(record)
        self.selected.emit(deepcopy(record))

    def set_record(self, record):
        if record is not None:
            validate_record(record, self.kind)
        self.record = deepcopy(record)
        self.update_status(None)

    def update_status(self, actual):
        if self.record is None:
            self.label.setText("自定义参数 / 尚未选择库条目")
            self.label.setToolTip("")
            return
        modified = actual is not None and not matches(self.record, actual)
        suffix = "（已手动修改）" if modified else ""
        self.label.setText(f"{self.record['name']}{suffix}\n参考：{reference_text(self.record)}")
        self.label.setToolTip(self.record["notes"]+"\n"+self.record["source"]["title"])
