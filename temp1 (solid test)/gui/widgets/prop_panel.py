from PyQt6.QtWidgets import (QDockWidget, QWidget, QFormLayout, QComboBox,
                             QLineEdit, QPushButton, QVBoxLayout, QCheckBox,
                             QLabel, QGroupBox, QStackedWidget, QHBoxLayout,QListWidget,QRadioButton)
from PyQt6.QtCore import Qt

class PropertyPanelDock(QDockWidget):
    def __init__(self, title="属性配置", parent=None):
        super().__init__(title, parent)
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        
        self.main_widget = QWidget()
        self.main_layout = QVBoxLayout(self.main_widget)
        self.stacked_widget = QStackedWidget()
        self.main_layout.addWidget(self.stacked_widget)
        
        # 初始化所有右侧配置页面
        self._init_blank_page()
        self._init_cross_section_page()
        self._init_routing_page()
        self._init_material_page()
        self._init_fluid_page()
        self._init_mesh_page()
        
        # 新增：边界条件页面
        self._init_bc_fixed_page()
        self._init_bc_force_page()
        
        self.btn_apply = QPushButton("应用参数 (Apply)")
        self.main_layout.addWidget(self.btn_apply)
        self.setWidget(self.main_widget)

    def _init_blank_page(self):
        self.page_blank = QWidget()
        layout = QVBoxLayout(self.page_blank)
        layout.addWidget(QLabel("请在左侧模型树中选择节点。"))
        self.stacked_widget.addWidget(self.page_blank)

    def _init_cross_section_page(self):
        self.page_cross = QWidget()
        layout = QVBoxLayout(self.page_cross)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        config_group = QGroupBox("Configurations (截面配置)")
        config_layout = QVBoxLayout()
        self.btn_config_cross = QPushButton("Configure Cross-section")
        self.btn_config_cross.setStyleSheet("background-color: #3b6094; color: white; padding: 5px;")
        config_layout.addWidget(self.btn_config_cross)
        config_group.setLayout(config_layout)
        layout.addWidget(config_group)
        self.stacked_widget.addWidget(self.page_cross)

    def _init_routing_page(self):
        self.page_routing = QWidget()
        layout = QVBoxLayout(self.page_routing)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        
        group_radius = QGroupBox("Bending Settings (弯曲设置)")
        form_radius = QFormLayout()
        self.edit_bending_radius = QLineEdit("1.0")
        form_radius.addRow("Bending radius [m]:", self.edit_bending_radius)
        group_radius.setLayout(form_radius)
        layout.addWidget(group_radius)
        
        bbox_group = QGroupBox("Bounding Box Sizes (坐标段添加)")
        form_layout = QFormLayout()
        self.edit_dx = QLineEdit("5.0")
        self.edit_dy = QLineEdit("0.0")
        self.edit_dz = QLineEdit("0.0")
        form_layout.addRow("Length Δx:", self.edit_dx)
        form_layout.addRow("Length Δy:", self.edit_dy)
        form_layout.addRow("Length Δz:", self.edit_dz)
        bbox_group.setLayout(form_layout)
        layout.addWidget(bbox_group)
        
        btn_layout = QHBoxLayout()
        self.btn_delete_last = QPushButton("Delete Last")
        self.btn_add_segment = QPushButton("Add Segment")
        btn_layout.addWidget(self.btn_delete_last)
        btn_layout.addWidget(self.btn_add_segment)
        layout.addLayout(btn_layout)
        self.stacked_widget.addWidget(self.page_routing)

    def _init_material_page(self):
        self.page_material = QWidget()
        layout = QVBoxLayout(self.page_material)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        group_box = QGroupBox("管道材料参数")
        form_layout = QFormLayout()
        self.edit_E = QLineEdit("2.1e11")
        self.edit_v = QLineEdit("0.3")
        self.edit_rho = QLineEdit("7850") # 新增固体密度
        form_layout.addRow("弹性模量 E (Pa):", self.edit_E)
        form_layout.addRow("泊松比 v:", self.edit_v)
        form_layout.addRow("密度 ρ (kg/m³):", self.edit_rho)
        group_box.setLayout(form_layout)
        layout.addWidget(group_box)
        self.stacked_widget.addWidget(self.page_material)

    def _init_fluid_page(self):
        self.page_fluid = QWidget()
        layout = QVBoxLayout(self.page_fluid)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        group_box = QGroupBox("内部流体参数")
        form_layout = QFormLayout()
        self.edit_V = QLineEdit("10.0")
        self.edit_pw = QLineEdit("1000")
        form_layout.addRow("流速 V (m/s):", self.edit_V)
        form_layout.addRow("流体密度 pw (kg/m³):", self.edit_pw)
        group_box.setLayout(form_layout)
        layout.addWidget(group_box)
        self.stacked_widget.addWidget(self.page_fluid)

    def _init_mesh_page(self):
        self.page_mesh = QWidget()
        layout = QVBoxLayout(self.page_mesh)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        
        group_box = QGroupBox("3D Hexahedral Mesh (六面体网格参数)")
        form_layout = QFormLayout()
        self.edit_size_max = QLineEdit("0.2")
        self.edit_size_min = QLineEdit("0.05")
        self.edit_longitudinal_size = QLineEdit("0.2")
        form_layout.addRow("Max Size (截面最大尺寸) [m]:", self.edit_size_max)
        form_layout.addRow("Min Size (截面最小尺寸) [m]:", self.edit_size_min)
        form_layout.addRow("Longitudinal Size (纵向步长) [m]:", self.edit_longitudinal_size)
        group_box.setLayout(form_layout)
        layout.addWidget(group_box)
        self.stacked_widget.addWidget(self.page_mesh)

    # ==========================================
    # 新增：边界条件 - 固定约束页面
    # ==========================================
    def _init_bc_fixed_page(self):
        self.page_bc_fixed = QWidget()
        layout = QVBoxLayout(self.page_bc_fixed)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        
        self.list_fixed = QListWidget()
        
        btn_layout = QHBoxLayout()
        self.btn_pick_fixed = QPushButton("+ 拾取管壁网格并固定")
        self.btn_pick_fixed.setStyleSheet("background-color: #d9534f; color: white;")
        self.btn_del_fixed = QPushButton("- 删除选中约束")
        btn_layout.addWidget(self.btn_pick_fixed)
        btn_layout.addWidget(self.btn_del_fixed)
        
        # 6 DOF 约束开关
        group_dof = QGroupBox("Degrees of Freedom (限制自由度)")
        grid_dof = QFormLayout()
        
        self.chk_ux = QCheckBox("UX (X 向位移)"); self.chk_ux.setChecked(True)
        self.chk_uy = QCheckBox("UY (Y 向位移)"); self.chk_uy.setChecked(True)
        self.chk_uz = QCheckBox("UZ (Z 向位移)"); self.chk_uz.setChecked(True)
        
        self.chk_rx = QCheckBox("ROTX (X 轴转角)")
        self.chk_ry = QCheckBox("ROTY (Y 轴转角)")
        self.chk_rz = QCheckBox("ROTZ (Z 轴转角)")
        
        grid_dof.addRow(self.chk_ux, self.chk_rx)
        grid_dof.addRow(self.chk_uy, self.chk_ry)
        grid_dof.addRow(self.chk_uz, self.chk_rz)
        group_dof.setLayout(grid_dof)
        
        self.chk_show_fixed = QCheckBox("显示 3D 管夹模型")
        self.chk_show_fixed.setChecked(True)
        
        layout.addWidget(group_dof)
        layout.addLayout(btn_layout)
        layout.addWidget(QLabel("已添加的边界条件:"))
        layout.addWidget(self.list_fixed)
        layout.addWidget(self.chk_show_fixed)
        
        self.stacked_widget.addWidget(self.page_bc_fixed)

    def _init_bc_force_page(self):
        self.page_bc_force = QWidget()
        layout = QVBoxLayout(self.page_bc_force)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        
        self.list_force = QListWidget()
        
        group_force = QGroupBox("6 DOF Excitations (6自由度外载荷)")
        form_layout = QFormLayout()
        
        # 6自由度载荷输入框
        self.edit_fx = QLineEdit("0.0"); self.edit_mx = QLineEdit("0.0")
        self.edit_fy = QLineEdit("1000.0"); self.edit_my = QLineEdit("0.0")
        self.edit_fz = QLineEdit("0.0"); self.edit_mz = QLineEdit("0.0")
        
        row1 = QHBoxLayout(); row1.addWidget(QLabel("FX:")); row1.addWidget(self.edit_fx); row1.addWidget(QLabel("MX:")); row1.addWidget(self.edit_mx)
        row2 = QHBoxLayout(); row2.addWidget(QLabel("FY:")); row2.addWidget(self.edit_fy); row2.addWidget(QLabel("MY:")); row2.addWidget(self.edit_my)
        row3 = QHBoxLayout(); row3.addWidget(QLabel("FZ:")); row3.addWidget(self.edit_fz); row3.addWidget(QLabel("MZ:")); row3.addWidget(self.edit_mz)
        
        form_layout.addRow(row1); form_layout.addRow(row2); form_layout.addRow(row3)
        group_force.setLayout(form_layout)
        
        btn_layout = QHBoxLayout()
        self.btn_pick_force = QPushButton("+ 拾取单元施加激励")
        self.btn_pick_force.setStyleSheet("background-color: #f0ad4e; color: white;")
        self.btn_del_force = QPushButton("- 删除选中激励")
        btn_layout.addWidget(self.btn_pick_force)
        btn_layout.addWidget(self.btn_del_force)
        
        self.chk_show_force = QCheckBox("显示 3D 载荷箭头")
        self.chk_show_force.setChecked(True)
        
        layout.addWidget(group_force)
        layout.addLayout(btn_layout)
        layout.addWidget(QLabel("已添加的激励:"))
        layout.addWidget(self.list_force)
        layout.addWidget(self.chk_show_force)
        
        self.stacked_widget.addWidget(self.page_bc_force)



    def _init_solver_page(self):
        self.page_solver = QWidget()
        layout = QVBoxLayout(self.page_solver)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        
        # ==========================================
        # 组1：材料附加属性 (计算质量矩阵必须)
        # ==========================================
        group_mat = QGroupBox("Material Extra (材料附加属性)")
        form_mat = QFormLayout()
        
        self.edit_rho = QLineEdit("7850.0")
        form_mat.addRow("材料密度 ρ (kg/m³):", self.edit_rho)
        
        group_mat.setLayout(form_mat)
        layout.addWidget(group_mat)
        
        # ==========================================
        # 组2：模态分析设置
        # ==========================================
        group_solver = QGroupBox("Modal Analysis (模态分析步设置)")
        form_solver = QFormLayout()
        
        # 1. 算法选择
        self.combo_algorithm = QComboBox()
        self.combo_algorithm.addItems(["Lanczos", "Subspace (子空间)", "FullGenLapack"])
        form_solver.addRow("特征值求解器:", self.combo_algorithm)
        
        # 2. 个数提取模式
        self.radio_num_modes = QRadioButton("请求的特征值个数:")
        self.radio_num_modes.setChecked(True) # 默认勾选
        self.edit_num_modes = QLineEdit("6")
        
        row_num = QHBoxLayout()
        row_num.addWidget(self.radio_num_modes)
        row_num.addWidget(self.edit_num_modes)
        form_solver.addRow(row_num)
        
        # 3. 频率范围模式
        self.radio_freq_range = QRadioButton("按频率范围提取 (Hz):")
        self.edit_min_freq = QLineEdit("0.0")
        self.edit_max_freq = QLineEdit("100.0")
        self.edit_min_freq.setEnabled(False) # 默认禁用
        self.edit_max_freq.setEnabled(False) # 默认禁用
        
        row_freq = QHBoxLayout()
        row_freq.addWidget(self.radio_freq_range)
        row_freq.addWidget(QLabel("Min:"))
        row_freq.addWidget(self.edit_min_freq)
        row_freq.addWidget(QLabel("Max:"))
        row_freq.addWidget(self.edit_max_freq)
        form_solver.addRow(row_freq)
        
        group_solver.setLayout(form_solver)
        layout.addWidget(group_solver)
        
        # 将页面加入到层叠窗口
        self.stacked_widget.addWidget(self.page_solver)
        
        # 绑定单选框切换信号
        self.radio_num_modes.toggled.connect(self._toggle_analysis_mode)
        self.radio_freq_range.toggled.connect(self._toggle_analysis_mode)

    def _toggle_analysis_mode(self):
        """交互逻辑：控制哪一组输入框可用"""
        is_num_mode = self.radio_num_modes.isChecked()
        self.edit_num_modes.setEnabled(is_num_mode)
        self.edit_min_freq.setEnabled(not is_num_mode)
        self.edit_max_freq.setEnabled(not is_num_mode)

    def _toggle_analysis_mode(self):
        """交互逻辑：控制哪一组输入框可用"""
        is_num_mode = self.radio_num_modes.isChecked()
        self.edit_num_modes.setEnabled(is_num_mode)
        # 频率范围框的状态与个数框相反
        self.edit_min_freq.setEnabled(not is_num_mode)
        self.edit_max_freq.setEnabled(not is_num_mode)

# -----------------------------------------------------------
    
    # 将其加入到你现有的面板主布局中
    # self.main_layout.addWidget(group_box)
    # ==========================================
    # 路由控制器
    # ==========================================
    def switch_panel_by_name(self, node_name):
        if node_name == "材料参数 (Material)": self.stacked_widget.setCurrentWidget(self.page_material)
        elif node_name == "流体参数 (Fluid)": self.stacked_widget.setCurrentWidget(self.page_fluid)
        elif node_name == "1. 截面定义 (Cross-Section)": self.stacked_widget.setCurrentWidget(self.page_cross)
        elif node_name == "2. 管道走向 (Routing)": self.stacked_widget.setCurrentWidget(self.page_routing)
        elif node_name == "全局网格尺寸 (Mesh Size)": self.stacked_widget.setCurrentWidget(self.page_mesh)
        elif node_name == "固定约束 (Fixed)": self.stacked_widget.setCurrentWidget(self.page_bc_fixed)  # 绑定固定约束
        elif node_name == "外部载荷 (Forces)": self.stacked_widget.setCurrentWidget(self.page_bc_force) # 绑定外部载荷
        else: self.stacked_widget.setCurrentWidget(self.page_blank)