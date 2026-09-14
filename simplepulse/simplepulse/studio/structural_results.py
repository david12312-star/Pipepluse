"""Element stress and support reaction phasor inspection and CSV export."""
import csv
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QComboBox,
                              QLabel, QPushButton, QFileDialog)
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from ..postprocessing import STRESS_LABELS
from ..model import DOFS


class StructuralResultsDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window, self.result = window, window.result
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle('支撑反力与普通管梁应力')
        self.resize(900, 650)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.kind, self.location, self.component, self.display = (QComboBox() for _ in range(4))
        self.kind.addItems(['管梁应力分量', '固定支撑反力', '弹簧支撑反力'])
        self.display.addItems(['峰值幅值', '相位 / °'])
        for label, widget in [('结果',self.kind),('位置',self.location),('分量',self.component),('显示',self.display)]:
            form.addRow(label, widget)
        layout.addLayout(form)
        note = QLabel('应力：单元中点复分量，弯曲/扭转取外半径，环向取内壁，剪力项为截面平均；非等效应力，不含局部应力集中及静压均值。反力方向：支撑作用于管道，设备承受的载荷方向相反。')
        note.setWordWrap(True); layout.addWidget(note)
        self.summary = QLabel(); self.summary.setWordWrap(True); layout.addWidget(self.summary)
        self.figure = Figure(layout='constrained')
        self.canvas = FigureCanvasQTAgg(self.figure)
        layout.addWidget(NavigationToolbar2QT(self.canvas,self)); layout.addWidget(self.canvas,1)
        save = QPushButton('导出当前复响应 CSV'); save.clicked.connect(self.export)
        layout.addWidget(save)
        self.kind.currentIndexChanged.connect(self.populate)
        for combo in (self.location,self.component,self.display):
            combo.currentIndexChanged.connect(self.plot)
        self.populate()

    def populate(self):
        self.location.blockSignals(True); self.component.blockSignals(True)
        self.location.clear(); self.component.clear()
        if self.kind.currentIndex() == 0:
            for i, nodes in enumerate(self.result.element_nodes):
                if self.result.stress_valid[i]:
                    self.location.addItem(f'E{i+1} · N{nodes[0]}—N{nodes[1]}', i)
            self.component.addItems(STRESS_LABELS)
        else:
            supports = self.window.model.constraints if self.kind.currentIndex() == 1 else self.window.model.springs
            for node in sorted({n for n,d in supports}):
                self.location.addItem(f'N{node}', self.result.node_ids.index(node))
            self.component.addItems(['Fx', 'Fy', 'Fz', 'Mx', 'My', 'Mz'])
        self.location.blockSignals(False); self.component.blockSignals(False)
        self.plot()

    def series(self):
        if self.window.result is not self.result or self.location.currentData() is None:
            return None, ''
        i, d = self.location.currentData(), self.component.currentIndex()
        if self.kind.currentIndex() == 0:
            return self.result.stresses[i,d]/1e6, 'MPa'
        values = self.result.reactions if self.kind.currentIndex() == 1 else self.result.spring_reactions
        return values[i,d], 'N' if d < 3 else 'Nm'

    def plot(self):
        self.figure.clear(); ax = self.figure.add_subplot(111)
        z, unit = self.series()
        if z is None:
            self.summary.setText('没有适用结果，或工程已经改变；请重新计算后打开。')
        else:
            values = abs(z) if self.display.currentIndex() == 0 else np.where(abs(z)>1e-30,np.angle(z,deg=True),np.nan)
            ax.plot(self.result.frequencies_hz, values)
            j = int(np.argmax(abs(z)))
            self.summary.setText(f'{self.location.currentText()} · {self.component.currentText()} · 峰值 {abs(z[j]):.6g} {unit} @ {self.result.frequencies_hz[j]:.6g} Hz')
        ax.set(xlabel='Frequency [Hz]',ylabel='Phase [deg]' if self.display.currentIndex() else f'Peak [{unit}]')
        ax.grid(alpha=.25); self.canvas.draw_idle()

    def export(self):
        z, unit = self.series()
        if z is None: return
        path, _ = QFileDialog.getSaveFileName(self, '导出复响应', 'structural_response.csv', 'CSV (*.csv)')
        if not path: return
        with open(path,'w',newline='',encoding='utf-8-sig') as stream:
            writer = csv.writer(stream)
            writer.writerow(['frequency_hz','result','location','component','unit','real','imag','peak','phase_deg'])
            for f, value in zip(self.result.frequencies_hz,z):
                writer.writerow([f,self.kind.currentText(),self.location.currentText(),self.component.currentText(),unit,value.real,value.imag,abs(value),np.angle(value,deg=True)])
