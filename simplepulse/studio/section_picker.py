"""Offline pipe-size selection with a true-ratio section preview."""
from copy import deepcopy
from html import escape
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QComboBox, QLineEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QLabel, QDialogButtonBox, QWidget)
from ..sections import section_catalog
from ..model import PipeSection


class SectionPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.section = None
        self.setMinimumSize(150, 150)

    def paintEvent(self, event):
        if self.section is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = min(self.width(), self.height())-22
        x, y = (self.width()-d)/2, (self.height()-d)/2
        painter.setPen(QPen(QColor('#326787'), 2))
        painter.setBrush(QColor('#81afca'))
        painter.drawEllipse(QRectF(x, y, d, d))
        inner = d*self.section.inner_diameter/self.section.outer_diameter
        painter.setBrush(QColor('#f8fafc'))
        painter.drawEllipse(QRectF((self.width()-inner)/2, (self.height()-inner)/2, inner, inner))


class SectionLibraryDialog(QDialog):
    def __init__(self, density=7850., parent=None):
        super().__init__(parent)
        self.setWindowTitle('管道截面库')
        self.resize(980, 680)
        self.record, self.density = None, density
        layout = QVBoxLayout(self)
        filters = QHBoxLayout()
        self.family, self.standard, self.nominal = QComboBox(), QComboBox(), QComboBox()
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索 DN、NPS、Sch、SDR…')
        for widget in (self.family, self.standard, self.nominal, self.search):
            filters.addWidget(widget)
        layout.addLayout(filters)
        self.family.addItem('全部管道系列', None)
        for value in dict.fromkeys(r['family'] for r in section_catalog()):
            self.family.addItem(value, value)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(['标准 / 系列', '公称尺寸', '壁厚系列', '外径 / mm', '壁厚 / mm', '内径 / mm'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)
        bottom = QHBoxLayout()
        self.preview = SectionPreview()
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setOpenExternalLinks(True)
        bottom.addWidget(self.preview, 1)
        bottom.addWidget(self.details, 4)
        layout.addLayout(bottom)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText('使用此截面')
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('取消')
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.family.currentIndexChanged.connect(self.reset_standards)
        self.standard.currentIndexChanged.connect(self.reset_sizes)
        self.nominal.currentIndexChanged.connect(self.populate)
        self.search.textChanged.connect(self.populate)
        self.table.itemSelectionChanged.connect(self.describe)
        self.table.itemDoubleClicked.connect(lambda *_: self.accept() if self.record else None)
        self.reset_standards()

    def reset_standards(self):
        self.standard.blockSignals(True)
        self.standard.clear()
        self.standard.addItem('全部标准', None)
        for value in dict.fromkeys(r['standard'] for r in section_catalog(family=self.family.currentData())):
            self.standard.addItem(value, value)
        self.standard.blockSignals(False)
        self.reset_sizes()

    def reset_sizes(self):
        self.nominal.blockSignals(True)
        self.nominal.clear()
        self.nominal.addItem('全部公称尺寸', None)
        for value in dict.fromkeys(r['nominal'] for r in section_catalog(family=self.family.currentData(), standard=self.standard.currentData())):
            self.nominal.addItem(value, value)
        self.nominal.blockSignals(False)
        self.populate()

    def populate(self):
        records = section_catalog(self.search.text(), self.family.currentData(), self.standard.currentData(), self.nominal.currentData())
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(records))
        for row, record in enumerate(records):
            od, t = record['outer_diameter']*1000, record['thickness']*1000
            for col, value in enumerate((record['standard'], record['nominal'], record['series'], f'{od:.4g}', f'{t:.4g}', f'{od-2*t:.4g}')):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.ItemDataRole.UserRole, record)
                self.table.setItem(row, col, cell)
        self.table.blockSignals(False)
        if records:
            self.table.selectRow(0)
        self.describe()

    def describe(self):
        row = self.table.currentRow()
        self.record = deepcopy(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)) if row >= 0 and self.table.item(row, 0) else None
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.record is not None)
        if self.record is None:
            self.details.setText('没有匹配截面')
            self.preview.section = None
        else:
            r = self.record
            s = PipeSection(outer_diameter=r['outer_diameter'], thickness=r['thickness'])
            self.preview.section = s
            self.details.setText(f"<b>{escape(r['standard'])} · {escape(r['nominal'])} · {escape(r['series'])}</b><br>"
                f'管壁面积 {s.area*1e6:.3f} mm² · 流通面积 {s.fluid_area*1e6:.3f} mm²<br>'
                f'弯曲惯性矩 {s.inertia*1e12:.5g} mm⁴ · 按当前材料密度计算 {s.area*self.density:.5g} kg/m<br>'
                f"{escape(r['basis'])}<br><a href=\"{escape(r['source'], quote=True)}\">查看尺寸来源</a> · 公称尺寸不等于实际外径")
        self.preview.update()
