"""Frequency response for the node selected in the main three-dimensional view."""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QComboBox,
    QPushButton, QFileDialog)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from ..probes import locate_probe, sample_probe, node_probe
from ..coupled import CoupledResult, vector_peak


class ProbeDialog(QDialog):
    def __init__(self, window, initial_probe=None):
        super().__init__(window)
        self.window, self.model, self.result = window, window.model, window.result
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.resize(1000, 820)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.probe = initial_probe or node_probe(self.model, self.result.node_ids[0])
        self.setWindowTitle(f'N{locate_probe(self.model, self.probe)[0]} · 节点频响')
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.quantity, self.component_axis, self.display = QComboBox(), QComboBox(), QComboBox()
        self.quantity.addItem('声压 / Pa','pressure')
        if isinstance(self.result,CoupledResult):
            for name,key in [('位移 / mm','displacement'),('速度 / mm/s','velocity'),('加速度 / mm/s²','acceleration')]:
                self.quantity.addItem(name,key)
            self.quantity.setCurrentIndex(1)
        self.component_axis.addItems(['X','Y','Z','合量周期峰值'])
        self.display.addItems(['幅值','相位 / °'])
        for widget in (self.quantity,self.component_axis,self.display): row.addWidget(widget)
        save = QPushButton('导出测点 CSV'); row.addWidget(save); save.clicked.connect(self.export)
        layout.addLayout(row)
        self.figure = Figure(figsize=(9,4),layout='constrained')
        self.canvas = FigureCanvasQTAgg(self.figure)
        layout.addWidget(NavigationToolbar2QT(self.canvas,self)); layout.addWidget(self.canvas,1)
        for widget in (self.quantity,self.component_axis,self.display): widget.currentIndexChanged.connect(self.plot)
        self.plot()

    def current_probe(self):
        return self.probe

    def series(self):
        quantity=self.quantity.currentData(); phase=self.display.currentIndex()==1
        for p in [self.current_probe()]:
            try:
                value=sample_probe(self.model,self.result,p,quantity)
            except ValueError:
                continue
            if quantity=='pressure': z=value
            elif self.component_axis.currentIndex()==3:
                yield p, vector_peak(value[:3],axis=0)*1000
                continue
            else: z=value[self.component_axis.currentIndex()]*1000
            yield p, np.where(abs(z)>1e-30,np.angle(z,deg=True),np.nan) if phase else abs(z)

    def probe_label(self, probe):
        a,b,t,*_ = locate_probe(self.model,probe)
        location = f'N{a}' if a == b else f'N{a}-N{b} xi={t:.4f}'
        return f'C{probe.component}/P{probe.path+1}/{location}'

    def plot(self):
        if self.window.result is not self.result:
            self.setWindowTitle('结果已失效，请重新计算')
            self.figure.clear()
            self.canvas.draw_idle()
            return
        pressure=self.quantity.currentData()=='pressure'
        self.component_axis.setEnabled(not pressure)
        aggregate=not pressure and self.component_axis.currentIndex()==3
        self.display.setEnabled(not aggregate)
        if aggregate and self.display.currentIndex()!=0:
            self.display.setCurrentIndex(0); return
        self.figure.clear(); ax=self.figure.add_subplot(111)
        for p,values in self.series():
            ax.plot(self.result.frequencies_hz,values,label=self.probe_label(p))
        units={'pressure':'Pa','displacement':'mm','velocity':'mm/s','acceleration':'mm/s^2'}
        ax.set(xlabel='Frequency [Hz]',ylabel='Phase [deg]' if self.display.currentIndex() else f'Peak [{units[self.quantity.currentData()]}]')
        ax.grid(alpha=.25)
        if ax.lines: ax.legend()
        self.canvas.draw_idle()

    def export(self):
        if self.window.result is not self.result: return
        filename,_=QFileDialog.getSaveFileName(self,'导出测点响应','probe_response.csv','CSV (*.csv)')
        if filename:
            import csv
            with open(filename,'w',newline='',encoding='utf-8-sig') as stream:
                writer=csv.writer(stream); rows=list(self.series())
                unit = 'deg' if self.display.currentIndex() else self.quantity.currentText().split(' / ')[-1]
                axis = '' if self.quantity.currentData() == 'pressure' else self.component_axis.currentText()
                writer.writerow(['frequency_hz']+[f'{self.probe_label(p)}/{self.quantity.currentData()}/{axis}/{self.display.currentText()} [{unit}]' for p,_ in rows])
                for j,f in enumerate(self.result.frequencies_hz): writer.writerow([f]+[v[j] for _,v in rows])

