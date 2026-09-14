from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, 
                             QLineEdit, QPushButton, QGraphicsView, QGraphicsScene, 
                             QWidget)
from PyQt6.QtGui import QBrush, QPen, QColor
from PyQt6.QtCore import Qt

class CrossSectionDialog(QDialog):
    def __init__(self, cross_data, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configure the cross-section")
        self.setFixedSize(650, 380)
        
        # 传入的字典数据
        self.cross_data = cross_data
        
        self._init_ui()
        self._update_preview()

    def _init_ui(self):
        main_layout = QHBoxLayout(self)

        # --- 左侧：参数输入区 ---
        left_widget = QWidget()
        form_layout = QFormLayout(left_widget)
        
        self.edit_d_out = QLineEdit(str(self.cross_data.get('d_out', 1.0)))
        self.edit_t = QLineEdit(str(self.cross_data.get('t', 0.2)))
        self.edit_offset_y = QLineEdit(str(self.cross_data.get('e_y', 0.0)))
        self.edit_offset_z = QLineEdit(str(self.cross_data.get('e_z', 0.0)))
        self.edit_insul_t = QLineEdit(str(self.cross_data.get('t_i', 0.0)))
        self.edit_insul_d = QLineEdit(str(self.cross_data.get('rho_i', 0.0)))

        form_layout.addRow("Outside diameter (d_out) [m]:", self.edit_d_out)
        form_layout.addRow("Wall thickness (t) [m]:", self.edit_t)
        form_layout.addRow("Offset y (e_y) [m]:", self.edit_offset_y)
        form_layout.addRow("Offset z (e_z) [m]:", self.edit_offset_z)
        form_layout.addRow("Insulation thickness (t_i) [m]:", self.edit_insul_t)
        form_layout.addRow("Insulation density [kg/m³]:", self.edit_insul_d)
        
        # 绑定所有信号以实现实时渲染
        self.edit_d_out.textChanged.connect(self._update_preview)
        self.edit_t.textChanged.connect(self._update_preview)
        self.edit_offset_y.textChanged.connect(self._update_preview)
        self.edit_offset_z.textChanged.connect(self._update_preview)
        self.edit_insul_t.textChanged.connect(self._update_preview)

        btn_layout = QHBoxLayout()
        self.btn_exit = QPushButton("Exit")
        self.btn_confirm = QPushButton("Confirm")
        self.btn_confirm.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold;")
        
        self.btn_exit.clicked.connect(self.reject)
        self.btn_confirm.clicked.connect(self.accept)
        
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_exit)
        btn_layout.addWidget(self.btn_confirm)
        
        left_layout = QVBoxLayout()
        left_layout.addWidget(left_widget)
        left_layout.addStretch()
        left_layout.addLayout(btn_layout)
        
        # --- 右侧：截面绘图预览区 ---
        self.scene = QGraphicsScene()
        self.view = QGraphicsView(self.scene)
        self.view.setFixedSize(300, 300)
        self.view.setStyleSheet("background-color: white; border: 1px solid #ccc;")
        
        main_layout.addLayout(left_layout)
        main_layout.addWidget(self.view)

    def _update_preview(self):
        """根据所有参数实时绘制截面"""
        try:
            d_out = float(self.edit_d_out.text())
            t = float(self.edit_t.text())
            e_y = float(self.edit_offset_y.text())
            e_z = float(self.edit_offset_z.text())
            t_i = float(self.edit_insul_t.text())
        except ValueError:
            return
            
        self.scene.clear()
        
        # 确定最大直径以计算合适的缩放比例
        max_d = d_out + 2 * t_i + abs(e_y)*2 + abs(e_z)*2
        scale = 130 / (max_d if max_d > 0 else 1) 
        
        r_out_px = (d_out / 2) * scale
        r_in_px = ((d_out - 2*t) / 2) * scale
        r_insul_px = ((d_out + 2*t_i) / 2) * scale
        
        # 计算偏置在屏幕上的坐标 (图形坐标系 y向下，我们假设 ey 为横向，ez 为纵向)
        cx = e_y * scale
        cy = -e_z * scale
        
        # 1. 绘制全局中心十字虚线 (基准线)
        pen_dash = QPen(Qt.GlobalColor.gray, 1, Qt.PenStyle.DashLine)
        self.scene.addLine(-150, 0, 150, 0, pen_dash)
        self.scene.addLine(0, -150, 0, 150, pen_dash)
        
        # 2. 绘制保温层 (带透明度的橙色)
        if t_i > 0:
            pen_insul = QPen(QColor("#D9853B"), 1)
            brush_insul = QBrush(QColor(242, 177, 121, 150))
            self.scene.addEllipse(cx - r_insul_px, cy - r_insul_px, r_insul_px*2, r_insul_px*2, pen_insul, brush_insul)
        
        # 3. 绘制外圈 (蓝色填充)
        pen_border = QPen(QColor("#0055A4"), 2)
        brush_blue = QBrush(QColor("#4DA6FF"))
        self.scene.addEllipse(cx - r_out_px, cy - r_out_px, r_out_px*2, r_out_px*2, pen_border, brush_blue)
        
        # 4. 绘制内圈 (白色掏空)
        if r_in_px > 0:
            brush_white = QBrush(Qt.GlobalColor.white)
            self.scene.addEllipse(cx - r_in_px, cy - r_in_px, r_in_px*2, r_in_px*2, pen_border, brush_white)

    def get_data(self):
        return {
            'd_out': float(self.edit_d_out.text()),
            't': float(self.edit_t.text()),
            'e_y': float(self.edit_offset_y.text()),
            'e_z': float(self.edit_offset_z.text()),
            't_i': float(self.edit_insul_t.text()),
            'rho_i': float(self.edit_insul_d.text())
        }