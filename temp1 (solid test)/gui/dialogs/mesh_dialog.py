from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, 
                             QLabel, QLineEdit, QPushButton, QMessageBox)
from PyQt6.QtCore import Qt

class MeshDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("网格划分设置 (Mesh Settings)")
        self.setFixedSize(300, 150)
        
        # 保存用户输入的值
        self.step_size = 0.5 

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        # 输入区域
        input_layout = QHBoxLayout()
        label = QLabel("全局网格尺寸 (Step Size) [m]:")
        self.edit_step = QLineEdit(str(self.step_size))
        input_layout.addWidget(label)
        input_layout.addWidget(self.edit_step)
        layout.addLayout(input_layout)

        # 提示文本
        hint_label = QLabel("注：较小的尺寸会提高精度，但增加计算时间。")
        hint_label.setStyleSheet("color: gray; font-size: 11px;")
        layout.addWidget(hint_label)

        # 底部按钮区域
        btn_layout = QHBoxLayout()
        self.btn_ok = QPushButton("确定")
        self.btn_cancel = QPushButton("取消")
        
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_ok)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout)

        # 信号连接
        self.btn_ok.clicked.connect(self.validate_and_accept)
        self.btn_cancel.clicked.connect(self.reject)

    def validate_and_accept(self):
        """验证输入是否为合法的数字"""
        try:
            val = float(self.edit_step.text())
            if val <= 0:
                raise ValueError("尺寸必须大于 0")
            self.step_size = val
            self.accept()  # 关闭对话框并返回 QDialog.DialogCode.Accepted
        except ValueError:
            QMessageBox.warning(self, "输入错误", "请输入有效的正实数作为网格尺寸！")