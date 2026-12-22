"""Qt model tree, 3D routing, boundary conditions and asynchronous analysis."""

from copy import deepcopy
import json
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QTimer, Signal, QSettings
from PySide6.QtGui import QAction, QKeySequence, QPainter
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QMainWindow, QSizePolicy, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSlider, QSpinBox, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem, QLineEdit,
    QToolBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..io import save_results
from ..model import DOFS
from ..project import KINDS, Project, demo_project
from ..solver import solve_modes
from ..acoustic import AcousticResult, BOUNDARIES, solve_acoustic, save_acoustic_results, plot_acoustic
from ..coupled import CoupledResult
from .acoustic_panel import AcousticPanel
from .acoustic_workflow import AcousticWorkflow
from .forms import PropertiesDialog, RoutingPanel, SupportPanel, vector
from .viewer import PipeViewer


STYLE = """
QMainWindow, QDialog { background: #eef3f8; }
QWidget { color: #233b52; font-family: 'Microsoft YaHei UI', 'Segoe UI'; font-size: 12px; }
QFrame#header { background: #162c43; border-radius: 10px; }
QLabel#brand { color: #f5f9ff; font-size: 23px; font-weight: 700; }
QLabel#tagline { color: #a9c4d9; }
QLabel#badge { color: #9cdbec; background: #254159; padding: 8px 14px; border-radius: 14px; }
QLabel#sectionTitle { font-size: 15px; font-weight: 650; margin: 6px 0px; }
QLabel#muted { color: #6b8194; font-size: 11px; }
QLabel#selection { background: #e3eef8; color: #326086; padding: 8px; border-radius: 5px; }
QToolBar { background: transparent; border: none; spacing: 8px; padding: 4px; }
QToolButton, QPushButton { background: #fff; border: 1px solid #d4e0e9; border-radius: 5px; padding: 7px 11px; }
QToolButton:hover, QPushButton:hover { background: #e4f2fb; border-color: #79b2d8; }
QPushButton#primary { background: #1672b8; color: white; border: none; padding: 10px; font-weight: 600; }
QPushButton#primary:hover { background: #2089d2; }
QPushButton:disabled, QToolButton:disabled { background: #e7edf2; color: #96a6b5; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { background: white; border: 1px solid #cddae5; padding: 5px; border-radius: 4px; selection-background-color: #b4dbf5; }
QLineEdit:focus, QComboBox:focus { border: 1px solid #298ac7; }
QTreeWidget, QTableWidget { background: #fff; border: 1px solid #dde6ee; border-radius: 6px; alternate-background-color: #f5f8fb; }
QTreeWidget::item { padding: 5px 2px; }
QTreeWidget::item:selected, QTableWidget::item:selected { background: #d9ecfa; color: #164a70; }
QHeaderView::section { background: #edf3f8; border: none; padding: 7px; font-weight: 600; }
QTabWidget::pane { background: #f8fafc; border: 1px solid #d9e4ed; border-radius: 6px; }
QTabBar::tab { background: #e6edf4; padding: 8px 12px; margin-right: 3px; border-top-left-radius: 5px; border-top-right-radius: 5px; }
QTabBar::tab:selected { background: #f8fafc; color: #176fac; font-weight: 650; }
QGroupBox { border: 1px solid #d7e2eb; border-radius: 6px; margin-top: 15px; padding: 12px 5px 5px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; color: #536f86; }
QScrollArea { border: none; background: transparent; }
QSplitter::handle { background: #eef3f8; }
QStatusBar { background: #e5edf4; color: #47617a; }
"""


class SolveWorker(QThread):
    solved = Signal(object, object)
    failed = Signal(str)

    def __init__(self, model, settings, parent=None, acoustic=False):
        super().__init__(parent)
        self.model, self.settings = model, settings
        self.acoustic = acoustic

    def run(self):
        try:
            result = solve_acoustic(self.model) if self.acoustic else solve_modes(self.model, **self.settings)
            self.solved.emit(self.model, result)
        except Exception as exc:
            self.failed.emit(str(exc))


class StudioWindow(AcousticWorkflow, QMainWindow):
    def __init__(self, path=None, project=None, session_settings=None):
        super().__init__()
        self.session_settings = session_settings
        self.resize(1480, 920)
        self.setMinimumSize(1100, 720)
        self.setStyleSheet(STYLE)
        self.project = project or demo_project()
        self.path = Path(path) if path else None
        if path:
            self.project = Project.from_dict(json.loads(self.path.read_text(encoding="utf-8-sig")))
        self.model = self.project.compile()
        self.result, self.worker, self.selected_key = None, None, None
        self.undo_stack, self.redo_stack = [], []
        self.dirty, self.busy = False, False
        self._refreshing, self.mode_displayed = True, False
        self.preview_project, self.preview_model, self.preview_component = None, None, None
        self.preview_source = None
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(250)
        self.preview_timer.timeout.connect(self.preview_parameters)
        self.mode_index, self.phase = 0, 0.
        self.animation = QTimer(self)
        self.animation.setInterval(100)
        self.animation.timeout.connect(self.animate)
        self._build_ui()
        self.refresh(reset=True)
        if self.project.data.get("acoustic"):
            self.tabs.setCurrentIndex(5 if self.project.data['acoustic'].get('analysis', {}).get('kind') == 'coupled' else 4)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main = QVBoxLayout(central)
        main.setContentsMargins(12, 10, 12, 8)
        header = QFrame()
        header.setObjectName("header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 5, 14, 5)
        for text, name in (("管脉 PipePulse", "brand"),):
            label = QLabel(text)
            label.setObjectName(name)
            header_layout.addWidget(label)
        header_layout.addStretch()
        badge = QLabel("管道仿真")
        badge.setObjectName("badge")
        header_layout.addWidget(badge)
        main.addWidget(header)
        toolbar = QToolBar()
        self.actions = {}
        commands = [
            ("new", "新建", self.new_project, QKeySequence.StandardKey.New),
            ("open", "打开", self.open_project, QKeySequence.StandardKey.Open),
            ("save", "保存", self.save_project, QKeySequence.StandardKey.Save),
            ("undo", "撤销", self.undo, QKeySequence.StandardKey.Undo),
            ("redo", "重做", self.redo, QKeySequence.StandardKey.Redo),
            ("delete", "删除选中", self.delete_selected, QKeySequence.StandardKey.Delete),
            ("properties", "属性", lambda: self.tabs.setCurrentIndex(1), None),
            ("json", "高级 JSON", self.edit_json, None),
            ("export", "导出结果", self.export_results, None),
            ("help", "使用说明", self.show_help, None)]
        for key, label, callback, shortcut in commands:
            action = QAction(label, self)
            action.triggered.connect(callback)
            if shortcut:
                action.setShortcut(shortcut)
            toolbar.addAction(action)
            self.actions[key] = action
        main.addWidget(toolbar)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        main.addWidget(splitter, 1)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel("工程浏览器")
        label.setObjectName("sectionTitle")
        left_layout.addWidget(label)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["模型对象"])
        self.tree.itemSelectionChanged.connect(self.tree_selected)
        self.tree.itemDoubleClicked.connect(self.tree_double_clicked)
        left_layout.addWidget(self.tree, 1)
        self.selection_label = QLabel("选择节点可添加组件或约束")
        self.selection_label.setObjectName("selection")
        self.selection_label.setWordWrap(True)
        left_layout.addWidget(self.selection_label)
        self.edit_component_button = QPushButton("编辑选中组件属性")
        self.edit_component_button.clicked.connect(self.component_properties)
        left_layout.addWidget(self.edit_component_button)
        hint = QLabel("青色：当前选中\n红色：位移约束\n绿色：弹簧支撑\n紫色：集中质量")
        hint.setObjectName("muted")
        left_layout.addWidget(hint)
        splitter.addWidget(left)
        center = QSplitter(Qt.Orientation.Vertical)
        view_frame = QWidget()
        view_layout = QVBoxLayout(view_frame)
        view_layout.setContentsMargins(0, 0, 0, 0)
        view_bar = QHBoxLayout()
        self.view_mode = QComboBox()
        for label, key in (("实体外观", "solid"), ("截面线框", "wire"), ("中心线网格", "mesh")):
            self.view_mode.addItem(label, key)
        self.view_mode.currentIndexChanged.connect(self.change_view)
        view_bar.addWidget(self.view_mode)
        for label, axis in (("等轴测", None), ("X", "x"), ("Y", "y"), ("Z", "z")):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, a=axis: self.viewer.home() if a is None else self.viewer.view_axis(a))
            view_bar.addWidget(button)
        self.labels_button = QPushButton("节点标签")
        self.labels_button.setCheckable(True)
        self.labels_button.setChecked(True)
        self.labels_button.toggled.connect(self.change_labels)
        view_bar.addWidget(self.labels_button)
        self.boundaries_button = QPushButton('边界模型')
        self.boundaries_button.setCheckable(True)
        self.boundaries_button.setChecked(True)
        self.boundaries_button.toggled.connect(lambda checked: self.change_boundary_visibility(checked, False))
        view_bar.addWidget(self.boundaries_button)
        self.boundary_labels_button = QPushButton('边界名称')
        self.boundary_labels_button.setCheckable(True)
        self.boundary_labels_button.setChecked(True)
        self.boundary_labels_button.toggled.connect(lambda checked: self.change_boundary_visibility(checked, True))
        view_bar.addWidget(self.boundary_labels_button)
        view_bar.addStretch()
        view_layout.addLayout(view_bar)
        self.viewer = PipeViewer()
        self.viewer.selected.connect(self.pick_selected)
        view_layout.addWidget(self.viewer, 1)
        self.stats = QLabel()
        self.stats.setObjectName("muted")
        view_layout.addWidget(self.stats)
        center.addWidget(view_frame)
        result_frame = QWidget()
        result_layout = QVBoxLayout(result_frame)
        result_layout.setContentsMargins(0, 4, 0, 0)
        result_bar = QHBoxLayout()
        result_title = QLabel("分析结果")
        result_title.setObjectName("sectionTitle")
        result_bar.addWidget(result_title)
        self.mode_label = QLabel("尚未计算")
        result_bar.addWidget(self.mode_label, 1)
        self.animate_button = QPushButton("播放振型")
        self.animate_button.setCheckable(True)
        self.animate_button.toggled.connect(self.toggle_animation)
        result_bar.addWidget(self.animate_button)
        original = QPushButton("返回几何")
        original.clicked.connect(self.show_geometry)
        result_bar.addWidget(original)
        result_layout.addLayout(result_bar)
        amplitude_bar = QHBoxLayout()
        self.mode_label.setMinimumWidth(65)
        self.mode_label.setMaximumWidth(180)
        self.mode_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.deformation_mode = QComboBox()
        self.deformation_mode.addItem('自动放大（示意）', 'auto')
        self.deformation_mode.addItem('真实比例（谐响应）', 'actual')
        self.deformation_mode.addItem('固定倍率（谐响应）', 'fixed')
        self.deformation_mode.currentIndexChanged.connect(self.amplitude_changed)
        amplitude_bar.addWidget(self.deformation_mode)
        amplitude_bar.addWidget(QLabel("系数 ×"))
        self.amplitude = QDoubleSpinBox()
        self.amplitude.setRange(0, 1000000)
        self.amplitude.setDecimals(1)
        self.amplitude.setSingleStep(.1)
        self.amplitude.setValue(1)
        self.amplitude.setToolTip("1 倍将最大位移显示为管路包围尺寸的 10%；不是实际响应幅值。")
        amplitude_bar.addWidget(self.amplitude)
        self.amplitude_slider = QSlider(Qt.Orientation.Horizontal)
        self.amplitude_slider.setMaximumWidth(130)
        self.amplitude_slider.setMinimumWidth(45)
        self.amplitude_slider.setRange(0, 200)
        self.amplitude_slider.setValue(10)
        self.amplitude_slider.valueChanged.connect(lambda value: self.amplitude.setValue(value/10))
        self.amplitude.valueChanged.connect(self.sync_amplitude_slider)
        self.amplitude.valueChanged.connect(self.amplitude_changed)
        amplitude_bar.addWidget(self.amplitude_slider, 1)
        self.rotation_vectors = QCheckBox("转角向量")
        self.rotation_vectors.toggled.connect(self.amplitude_changed)
        amplitude_bar.addWidget(self.rotation_vectors)
        result_layout.addLayout(amplitude_bar)
        self.table = QTableWidget(0, 4)
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["阶次", "固有频率 / Hz", "类型", "相对残差"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.itemSelectionChanged.connect(self.show_selected_mode)
        result_layout.addWidget(self.table)
        center.addWidget(result_frame)
        center.setSizes([580, 200])
        splitter.addWidget(center)
        self.tabs = QTabWidget()
        self.routing, self.support = RoutingPanel(), SupportPanel()
        from .property_panel import PropertyPanel
        self.properties_panel = PropertyPanel(self)
        self.boundary_tabs = QTabWidget()
        self.boundary_tabs.addTab(self.support, "结构约束")
        for title, panel in (("建模", self.routing), ("属性", self.properties_panel), ("边界与约束", self.boundary_tabs)):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(panel)
            self.tabs.addTab(scroll, title)
        analysis = QWidget()
        analysis_layout = QVBoxLayout(analysis)
        form = QFormLayout()
        self.modes = QSpinBox()
        self.modes.setRange(1, 500)
        self.method = QComboBox()
        self.method.addItems(["auto", "dense", "sparse"])
        form.addRow("求解阶数（含刚体）", self.modes)
        form.addRow("求解方法", self.method)
        analysis_layout.addLayout(form)
        self.mesh_scope = QComboBox()
        self.mesh_scope.addItems(["全模型", "选中组件"])
        form.addRow("网格设置范围", self.mesh_scope)
        self.mesh_target = QDoubleSpinBox()
        self.mesh_target.setRange(.001, 10)
        self.mesh_target.setDecimals(4)
        self.mesh_target.setSingleStep(.025)
        self.mesh_target.setValue(.1)
        self.mesh_target.setSuffix(" m")
        form.addRow("目标单元长度", self.mesh_target)
        self.mesh_note = QLabel("长度越小网格越密；修改后会预览网格，应用后再计算。")
        self.mesh_note.setWordWrap(True)
        self.mesh_note.setObjectName("muted")
        analysis_layout.addWidget(self.mesh_note)
        self.apply_mesh_button = QPushButton("应用网格密度")
        self.apply_mesh_button.clicked.connect(self.apply_mesh)
        analysis_layout.addWidget(self.apply_mesh_button)
        self.solve_button = QPushButton("计算固有频率")
        self.solve_button.setObjectName("primary")
        self.solve_button.clicked.connect(self.solve)
        analysis_layout.addWidget(self.solve_button)
        self.refine_button = QPushButton("全模型网格加密 ×2")
        self.refine_button.clicked.connect(self.refine_mesh)
        analysis_layout.addWidget(self.refine_button)
        note = QLabel("更改模型后结果自动失效。\n\n建议加密后比较关注的频率；特征值残差小不代表网格已经收敛。\n\n三通、弯头按中心线梁与输入柔度计算，局部壳体变形未建模。膨胀节刚度应采用设备数据。")
        note.setWordWrap(True)
        note.setObjectName("muted")
        analysis_layout.addWidget(note)
        analysis_layout.addStretch()
        self.tabs.addTab(analysis, "固体")
        self.acoustic = AcousticPanel()
        acoustic_scroll = QScrollArea()
        acoustic_scroll.setWidgetResizable(True)
        acoustic_scroll.setWidget(self.acoustic)
        self.tabs.addTab(acoustic_scroll, "声学")
        self.boundary_tabs.addTab(self.acoustic.boundary_page, "声学边界")
        self.acoustic.edit_properties.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        coupled_scroll = QScrollArea()
        coupled_scroll.setWidgetResizable(True)
        coupled_scroll.setWidget(self.acoustic.coupled_page)
        self.tabs.addTab(coupled_scroll, '声固耦合')
        self.acoustic.coupled_apply.clicked.connect(lambda: self.apply_acoustic(coupled=True))
        self.acoustic.coupled_solve.clicked.connect(lambda: self.solve_acoustic(coupled=True))
        self.acoustic.coupled_plot.clicked.connect(self.plot_acoustic_response)
        self.acoustic.coupled_display.currentIndexChanged.connect(self.acoustic_display_changed)
        self.acoustic.apply_medium.clicked.connect(lambda: self.apply_acoustic())
        self.acoustic.apply_boundary.clicked.connect(lambda: self.apply_acoustic(boundary=True))
        self.acoustic.remove_boundary.clicked.connect(self.remove_acoustic_boundary)
        self.acoustic.node.currentIndexChanged.connect(self.load_acoustic_boundary)
        self.acoustic.solve.clicked.connect(self.solve_acoustic)
        self.acoustic.plot.clicked.connect(self.plot_acoustic_response)
        self.acoustic.display.currentIndexChanged.connect(self.acoustic_display_changed)
        for field in (self.acoustic.real, self.acoustic.imag):
            field.textEdited.connect(lambda text: self.schedule_preview("acoustic"))
        self.acoustic.kind.currentIndexChanged.connect(lambda index: self.schedule_preview("acoustic"))
        self.acoustic.display_scale.valueChanged.connect(lambda value:self.schedule_preview('acoustic'))
        self.acoustic.response_axis.currentIndexChanged.connect(self.acoustic_display_changed)
        self.acoustic.stress_component.currentIndexChanged.connect(self.acoustic_display_changed)
        self.acoustic.locate_peak.clicked.connect(self.locate_result_peak)
        self.acoustic.postprocess.clicked.connect(self.open_structural_postprocessing)
        self.acoustic.coupled_pick.toggled.connect(lambda on:self.start_response_pick(on, True))
        self.acoustic.observation_pick.toggled.connect(lambda on:self.start_response_pick(on, False))
        self.acoustic.coupled_observation.currentIndexChanged.connect(lambda:self.response_node_changed(True))
        self.acoustic.observation.currentIndexChanged.connect(lambda:self.response_node_changed(False))
        self.viewer.probe_hovered.connect(self.preview_response_pick)
        self.viewer.probe_picked.connect(self.commit_response_pick)
        self.viewer.probe_cancelled.connect(self.cancel_response_pick)
        self.tabs.currentChanged.connect(self.cancel_response_pick)
        self.acoustic.display_rotation.valueChanged.connect(lambda value:self.schedule_preview('acoustic'))
        splitter.addWidget(self.tabs)
        splitter.setSizes([230, 840, 370])
        self.routing.add.clicked.connect(self.add_component)
        self.routing.start.currentIndexChanged.connect(self.update_routing_section)
        self.routing.cancel_preview.clicked.connect(self.clear_preview)
        self.routing.split.clicked.connect(self.split_pipe)
        self.support.apply.clicked.connect(self.apply_support)
        self.support.remove.clicked.connect(self.remove_support)
        self.support.apply_mass.clicked.connect(self.apply_mass)
        self.support.node.currentIndexChanged.connect(self.load_support)
        for field in self.routing.findChildren(QLineEdit):
            if field is not self.routing.fraction:
                field.textEdited.connect(lambda text: self.schedule_preview("routing"))
        for combo in (self.routing.kind, self.routing.start, self.routing.end, self.routing.connection):
            combo.currentIndexChanged.connect(lambda index: self.schedule_preview("routing"))
        for field in self.support.springs.values():
            field.textEdited.connect(lambda text: self.schedule_preview("support"))
        for field in self.support.fixed.values():
            field.toggled.connect(lambda checked: self.schedule_preview("support"))
        self.support.preset.currentIndexChanged.connect(lambda index: self.schedule_preview("support"))
        for field in (self.support.mass, self.support.inertia):
            field.textEdited.connect(lambda text: self.schedule_preview("mass"))
        self.mesh_target.valueChanged.connect(lambda value: self.schedule_preview("mesh"))
        self.mesh_scope.currentIndexChanged.connect(lambda index: self.schedule_preview("mesh"))
        self.tabs.currentChanged.connect(lambda index: self.clear_preview())
        self.statusBar().showMessage("就绪 · 左键点选，拖动旋转，中键平移，滚轮缩放")

    def error(self, exc):
        self.statusBar().showMessage(f"操作未应用：{exc}")
        QMessageBox.warning(self, "请检查输入", str(exc))

    def commit(self, candidate, selected=None):
        panel=getattr(self,'properties_panel',None)
        if panel and not panel.applying and panel.is_dirty():
            before=deepcopy(self.project.data)
            if not panel.confirm_pending(): return False
            if before!=self.project.data:
                self.statusBar().showMessage('属性已应用，请重新执行刚才的操作以使用新参数。')
                return False
        if self.busy:
            return False
        compiled = candidate.compile()
        self.clear_preview(restore=False)
        self.undo_stack.append(deepcopy(self.project.data))
        self.undo_stack = self.undo_stack[-50:]
        self.redo_stack.clear()
        self.project, self.model = candidate, compiled
        self.selected_key = selected or self.selected_key
        self.dirty = True
        self.invalidate()
        self.refresh()
        return True

    def invalidate(self):
        self.cancel_response_pick()
        for name in ('acoustic_plot_dialog', 'structural_results_dialog'):
            dialog = getattr(self, name, None)
            if dialog is not None:
                try: dialog.close()
                except RuntimeError: pass
                setattr(self, name, None)
        self.response_probe = None
        self.viewer.show_probe_marker(None, render=False)
        self.clear_preview(restore=False)
        self.mode_displayed = False
        self.animate_button.setChecked(False)
        self.result = None
        self.table.setRowCount(0)
        self.mode_label.setText("模型已更新，请重新计算")
        self.animate_button.setEnabled(False)
        self.acoustic.plot.setEnabled(False)
        self.acoustic.coupled_plot.setEnabled(False)
        self.acoustic.postprocess.setEnabled(False)
        self.acoustic.locate_peak.setEnabled(False)
        self.acoustic.warnings.setText("一维刚壁平面波模型。修改声学参数后请重新计算。")
        self.amplitude.setEnabled(True)
        self.amplitude_slider.setEnabled(True)
        self.rotation_vectors.setEnabled(True)

    def refresh(self, reset=False):
        self._refreshing = True
        self.setWindowTitle(f"{'* ' if self.dirty else ''}{self.project.data.get('name', '管路')} — 管脉 PipePulse")
        self.tree.blockSignals(True)
        self.tree.clear()
        self.tree_items = {}

        def item(parent, label, key):
            node = QTreeWidgetItem(parent, [label])
            node.setData(0, Qt.ItemDataRole.UserRole, key)
            self.tree_items[key] = node

        comp_root = QTreeWidgetItem(self.tree, [f"组件  ({len(self.project.data['components'])})"])
        for c in self.project.data["components"]:
            item(comp_root, f"C{c['id']}  {KINDS[c['type']]}  N{c['start']} → N{c['end']}", ("component", c["id"]))
        node_root = QTreeWidgetItem(self.tree, [f"几何节点  ({len(self.project.data['nodes'])})"])
        for node in self.project.data["nodes"]:
            item(node_root, f"N{node['id']}   " + ", ".join(f"{v:g}" for v in node["xyz"]), ("node", node["id"]))
        support_root = QTreeWidgetItem(self.tree, ["约束 / 弹簧"])
        for s in self.project.data.get("supports", []):
            fixed = s.get("fixed", [])
            label = "固定端" if fixed == "all" or len(fixed) == 6 else ("位移约束" if fixed else "弹性支撑")
            item(support_root, f"N{s['node']}  {label}", ("support", s["node"]))
        mass_root = QTreeWidgetItem(self.tree, ["集中质量"])
        for mass in self.project.data.get("masses", []):
            item(mass_root, f"N{mass['node']}  附加质量 / 惯量", ("mass", mass["node"]))
        acoustic_root = QTreeWidgetItem(self.tree, ["声学边界"])
        for b in self.project.data.get("acoustic", {}).get("boundaries", []):
            item(acoustic_root, f"N{b['node']}  {BOUNDARIES[b['type']]}", ("acoustic", b["node"]))
        acoustic_root.setExpanded(True)
        comp_root.setExpanded(True)
        support_root.setExpanded(True)
        if self.selected_key in self.tree_items:
            self.tree.setCurrentItem(self.tree_items[self.selected_key])
        self.tree.blockSignals(False)
        for combo in (self.routing.start, self.routing.end, self.support.node, self.acoustic.node, self.acoustic.observation, self.acoustic.coupled_observation):
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for node in self.project.data["nodes"]:
                if combo in (self.acoustic.observation, self.acoustic.coupled_observation) and self.model.elements and node["id"] not in self.model.nodes:
                    continue
                combo.addItem(f"N{node['id']}  ({', '.join(f'{v:g}' for v in node['xyz'])})", node["id"])
            combo.setCurrentIndex(max(combo.findData(current), 0))
            combo.blockSignals(False)
        self.load_support()
        self.acoustic.load(self.project)
        self.properties_panel.refresh()
        settings = self.project.data.get("analysis", {})
        self.modes.setValue(settings.get("modes", 12))
        self.method.setCurrentText(settings.get("method", "auto"))
        self.viewer.set_scene(self.project, self.model, reset=reset)
        self.stats.setText(f"{len(self.project.data['components'])} 个组件  /  {len(self.model.nodes)} 个有限元节点  /  {len(self.model.elements)} 个单元  |  彩色：特殊组件")
        self.actions["undo"].setEnabled(bool(self.undo_stack))
        self.actions["redo"].setEnabled(bool(self.redo_stack))
        self.actions["export"].setEnabled(self.result is not None)
        self.animate_button.setEnabled(self.result is not None)
        if self.selected_key in self.tree_items:
            self.tree_selected()
        self._refreshing = False

    def schedule_preview(self, source):
        if self.busy or self._refreshing:
            return
        tab = {"routing": 0, "support": 2, "mass": 2, "mesh": 3, "acoustic": 2}[source]
        if self.tabs.currentIndex() != tab:
            return
        self.preview_source = source
        self.preview_timer.start()

    def routing_candidate(self):
        kind, start, delta, settings = self.routing.parameters()
        if kind != "elbow" and self.routing.connection.currentIndex() == 1:
            delta = self.project.point(self.routing.end.currentData())-self.project.point(start)
        candidate = Project(self.project.data)
        component = candidate.append_component(kind, start, delta, **settings)
        return candidate, component

    def mesh_candidate(self):
        identifier = None
        if self.mesh_scope.currentIndex() == 1:
            if not self.selected_key or self.selected_key[0] != "component":
                raise ValueError("请先在模型树或三维视窗选择一个组件")
            identifier = self.selected_key[1]
        candidate = Project(self.project.data)
        candidate.set_mesh_size(self.mesh_target.value(), identifier)
        return candidate

    def preview_parameters(self):
        if self.busy or self._refreshing:
            return
        source = self.preview_source
        tab = {"routing": 0, "support": 2, "mass": 2, "mesh": 3, "acoustic": 2}.get(source)
        if tab is None or self.tabs.currentIndex() != tab:
            return
        component = None
        try:
            candidate = Project(self.project.data)
            if source == "routing":
                candidate, c = self.routing_candidate()
                component = c["id"]
            elif source == "mesh":
                candidate = self.mesh_candidate()
            elif source == "acoustic":
                candidate = self.acoustic_candidate(boundary=True)
            elif source == "support":
                node = self.support.node.currentData()
                fixed = [dof for dof in DOFS if self.support.fixed[dof].isChecked()]
                springs = {dof: float(self.support.springs[dof].text()) for dof in DOFS if dof not in fixed}
                candidate.set_support(node, fixed, {key: value for key, value in springs.items() if value != 0})
            else:
                node = self.support.node.currentData()
                values = vector(self.support.mass.text())+vector(self.support.inertia.text())
                candidate.data["masses"] = [m for m in candidate.data.get("masses", []) if m["node"] != node]
                if any(values):
                    candidate.data["masses"].append(dict(node=node, **dict(zip(DOFS, values))))
            self.display_preview(candidate, component, mesh=source == "mesh")
            message = f"实时预览 · {len(self.preview_model.elements)} 个单元 · 尚未应用"
            self.routing.preview_label.setText(message)
            self.mesh_note.setText(message)
            self.acoustic.preview_note.setText(message)
        except (ValueError, TypeError, KeyError) as exc:
            self.clear_preview()
            message = f"预览未更新：{exc}"
            self.routing.preview_label.setText(message)
            self.mesh_note.setText(message)
            self.acoustic.preview_note.setText(message)
            self.statusBar().showMessage(message)

    def display_preview(self, candidate, component=None, mesh=False):
        model = candidate.compile(max_elements=3000)
        self.animate_button.setChecked(False)
        self.preview_project, self.preview_model, self.preview_component = candidate, model, component
        self.viewer.mode = "mesh" if mesh else self.view_mode.currentData()
        self.viewer.set_scene(candidate, model, preview_component=component, boundary_preview=self.preview_source == "acoustic")
        self.mode_label.setText("参数预览 · 尚未应用到工程")

    def clear_preview(self, checked=False, restore=True):
        self.preview_timer.stop()
        had_preview = self.preview_project is not None
        self.preview_project, self.preview_model, self.preview_component = None, None, None
        if hasattr(self, "viewer"):
            self.viewer.mode = self.view_mode.currentData()
        if had_preview and restore:
            if self.mode_displayed and self.result is not None:
                self.render_mode(1)
            else:
                self.viewer.set_scene(self.project, self.model)
                self.mode_label.setText("显示未变形几何")
        if had_preview and hasattr(self, "mesh_note"):
            self.mesh_note.setText("预览已结束；调整目标长度可重新预览，应用后更新工程。")
        if hasattr(self, "routing"):
            self.routing.preview_label.setText("修改参数即可预览，确认后才加入工程。")
        if had_preview and hasattr(self, "acoustic"):
            self.acoustic.preview_note.setText("预览已结束；修改边界参数可重新预览，应用后保存到工程。")

    def apply_mesh(self):
        try:
            self.commit(self.mesh_candidate())
            self.view_mode.setCurrentIndex(self.view_mode.findData("mesh"))
            self.mesh_note.setText(f"网格已应用：{len(self.model.elements)} 个单元，目标长度 {self.mesh_target.value():g} m。")
            self.statusBar().showMessage(f"已应用目标单元长度 {self.mesh_target.value():g} m，共 {len(self.model.elements)} 个单元")
        except (ValueError, TypeError) as exc:
            self.error(exc)

    def pick_selected(self, kind, identifier):
        if kind == 'acoustic' and ('acoustic', identifier) not in self.tree_items:
            self.acoustic.node.setCurrentIndex(self.acoustic.node.findData(identifier))
            self.tabs.setCurrentIndex(2)
            self.boundary_tabs.setCurrentIndex(1)
            self.load_acoustic_boundary()
            return
        key = kind, identifier
        if key in self.tree_items:
            self.tree.setCurrentItem(self.tree_items[key])
            self.tree.scrollToItem(self.tree_items[key])

    def tree_selected(self):
        items = self.tree.selectedItems()
        key = items[0].data(0, Qt.ItemDataRole.UserRole) if items else None
        if key is None:
            return
        self.selected_key = tuple(key)
        self.properties_panel.refresh()
        kind, identifier = self.selected_key
        self.viewer.highlight(kind, identifier)
        if kind in ("node", "support", "mass", "acoustic"):
            self.routing.start.setCurrentIndex(self.routing.start.findData(identifier))
            self.support.node.setCurrentIndex(self.support.node.findData(identifier))
            self.acoustic.node.setCurrentIndex(self.acoustic.node.findData(identifier))
            self.acoustic.observation.setCurrentIndex(self.acoustic.observation.findData(identifier))
            self.acoustic.coupled_observation.setCurrentIndex(self.acoustic.coupled_observation.findData(identifier))
            xyz = self.project.point(identifier)
            self.selection_label.setText(f"节点 N{identifier}\nX {xyz[0]:g}  Y {xyz[1]:g}  Z {xyz[2]:g} m")
            if kind in ("support", "mass"):
                self.tabs.setCurrentIndex(2)
                self.boundary_tabs.setCurrentIndex(0)
            elif kind == "acoustic":
                self.tabs.setCurrentIndex(2)
                self.boundary_tabs.setCurrentIndex(1)
        else:
            c = next(c for c in self.project.data["components"] if c["id"] == identifier)
            self.selection_label.setText(f"C{identifier} · {KINDS[c['type']]}\n双击编辑物理属性")

    def tree_double_clicked(self, item, column):
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if key and key[0] == "component":
            self.component_properties()

    def add_component(self):
        try:
            candidate, c = self.routing_candidate()
            kind = c["type"]
            if self.commit(candidate, ("component", c["id"])):
                self.routing.start.setCurrentIndex(self.routing.start.findData(c["end"]))
                self.statusBar().showMessage(f"已添加 {KINDS[kind]} C{c['id']}；下一段从 N{c['end']} 开始")
        except (ValueError, TypeError, KeyError) as exc:
            self.error(exc)

    def split_pipe(self):
        try:
            if not self.selected_key or self.selected_key[0] != "component":
                raise ValueError("请先选择一段直管")
            candidate = Project(self.project.data)
            node = candidate.split_pipe(self.selected_key[1], float(self.routing.fraction.text()))
            self.commit(candidate, ("node", node))
        except (ValueError, TypeError, StopIteration) as exc:
            self.error(exc)

    def load_support(self):
        node = self.support.node.currentData()
        if node is not None:
            refreshing = self._refreshing
            self._refreshing = True
            self.support.load_node(self.project, node)
            self._refreshing = refreshing

    def update_routing_section(self):
        node = self.routing.start.currentData()
        if node is not None:
            section = self.project.port_section(node)
            self.routing.diameter.setText(f"{section['outer_diameter']:g}")
            self.routing.thickness.setText(f"{section['thickness']:g}")
            try:
                length = max(np.linalg.norm(vector(self.routing.delta.text())), .1)
            except ValueError:
                length = 1.
            tangent = self.project.port_tangent(node)
            delta = tangent if self.routing.kind.currentData() == "elbow" else tangent*length
            self.routing.delta.setText(", ".join(f"{v:.8g}" for v in delta))
            try:
                normal = vector(self.routing.normal.text())
            except ValueError:
                normal = [0, 0, 1]
            if abs(np.dot(tangent, normal)) > 1e-7:
                normal = np.eye(3)[np.argmin(abs(tangent))]
                self.routing.normal.setText(", ".join(f"{v:g}" for v in normal))

    def apply_support(self):
        try:
            node = self.support.node.currentData()
            fixed = [dof for dof in DOFS if self.support.fixed[dof].isChecked()]
            springs = {dof: float(self.support.springs[dof].text()) for dof in DOFS if dof not in fixed}
            springs = {key: value for key, value in springs.items() if value != 0}
            candidate = Project(self.project.data)
            candidate.set_support(node, fixed, springs)
            self.commit(candidate, ("support", node) if fixed or springs else ("node", node))
        except (ValueError, TypeError) as exc:
            self.error(exc)

    def remove_support(self):
        node = self.support.node.currentData()
        candidate = Project(self.project.data)
        candidate.set_support(node)
        self.commit(candidate, ("node", node))

    def apply_mass(self):
        try:
            node = self.support.node.currentData()
            values = vector(self.support.mass.text())+vector(self.support.inertia.text())
            candidate = Project(self.project.data)
            candidate.data["masses"] = [m for m in candidate.data.get("masses", []) if m["node"] != node]
            if any(values):
                candidate.data["masses"].append(dict(node=node, **dict(zip(DOFS, values))))
            self.commit(candidate, ("mass", node) if any(values) else ("node", node))
        except (ValueError, TypeError) as exc:
            self.error(exc)

    def global_properties(self):
        if self.properties_panel.switch(None): self.tabs.setCurrentIndex(1)

    def component_properties(self):
        if not self.selected_key or self.selected_key[0]!='component':
            self.statusBar().showMessage('请先选中组件'); return
        if self.properties_panel.switch(self.selected_key[1]): self.tabs.setCurrentIndex(1)

    def preview_properties(self, dialog, values, component_id=None):
        try:
            candidate = Project(self.project.data)
            if component_id is None:
                candidate.data.update(values)
            else:
                target = next(c for c in candidate.data["components"] if c["id"] == component_id)
                from ..component_properties import apply_property_values
                apply_property_values(candidate,component_id,values)
            self.display_preview(candidate, component_id)
            dialog.preview_note.setText(f"预览已更新：{len(self.preview_model.elements)} 个单元。确定后应用，取消后恢复。")
        except (ValueError, TypeError, KeyError) as exc:
            self.clear_preview()
            dialog.preview_note.setText(f"请检查参数：{exc}")

    def delete_selected(self):
        if not self.selected_key or self.busy:
            return
        try:
            candidate = Project(self.project.data)
            kind, identifier = self.selected_key
            if kind == "component":
                candidate.delete_component(identifier)
            elif kind in ("support", "mass"):
                key = "supports" if kind == "support" else "masses"
                candidate.data[key] = [item for item in candidate.data.get(key, []) if item["node"] != identifier]
            elif kind == "acoustic":
                config = candidate.data["acoustic"]
                config["boundaries"] = [b for b in config.get("boundaries", []) if b["node"] != identifier]
            else:
                raise ValueError("几何节点由组件连接管理；请删除相连组件，或在高级 JSON 中编辑")
            self.commit(candidate)
            self.selected_key = None
        except (ValueError, TypeError) as exc:
            self.error(exc)

    def undo(self):
        if self.undo_stack and not self.busy:
            self.redo_stack.append(deepcopy(self.project.data))
            self.project = Project(self.undo_stack.pop())
            self.model = self.project.compile()
            self.dirty = True
            self.invalidate()
            self.refresh()

    def redo(self):
        if self.redo_stack and not self.busy:
            self.undo_stack.append(deepcopy(self.project.data))
            self.project = Project(self.redo_stack.pop())
            self.model = self.project.compile()
            self.dirty = True
            self.invalidate()
            self.refresh()

    def refine_mesh(self):
        candidate = Project(self.project.data)
        for c in candidate.data["components"]:
            if c["type"] == "expansion_joint":
                continue
            if c["type"] == "elbow":
                c["divisions"] = 2*(len(self.model.component_paths[c["id"]][0])-1)
            elif "divisions" in c:
                c["divisions"] *= 2
            else:
                c["mesh_size"] = c.get("mesh_size", .1)/2
        try:
            self.commit(candidate)
            self.tabs.setCurrentIndex(3)
        except (ValueError, TypeError) as exc:
            self.error(exc)

    def _replace_project(self, project, path=None):
        model = project.compile()
        self.project, self.model, self.path = project, model, path
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.selected_key, self.dirty = None, False
        self.invalidate()
        self.refresh(reset=True)
        self.tabs.setCurrentIndex((5 if self.project.data['acoustic'].get('analysis', {}).get('kind') == 'coupled' else 4) if self.project.data.get('acoustic') else 0)

    def maybe_save(self):
        if not self.properties_panel.confirm_pending(): return False
        if not self.dirty:
            return True
        answer = QMessageBox.question(self, "保存工程", "当前工程有未保存的修改，是否先保存？",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        return self.save_project() if answer == QMessageBox.StandardButton.Save else True

    def new_project(self):
        if not self.busy and self.maybe_save():
            self._replace_project(Project())

    def open_project(self):
        if self.busy or not self.maybe_save():
            return
        path, _ = QFileDialog.getOpenFileName(self, "打开工程", str(Path.cwd()/"examples"), "JSON 工程 (*.json)")
        if path:
            try:
                project = Project.from_dict(json.loads(Path(path).read_text(encoding="utf-8-sig")))
                self._replace_project(project, Path(path))
            except (ValueError, TypeError, OSError) as exc:
                self.error(exc)

    def save_project(self):
        if self.path is None:
            path, _ = QFileDialog.getSaveFileName(self, "保存工程", "管路工程.json", "JSON 工程 (*.json)")
            if not path:
                return False
            target = Path(path)
        else:
            target = self.path
        try:
            self.project.data["analysis"] = dict(modes=self.modes.value(), method=self.method.currentText())
            target.write_text(json.dumps(self.project.data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
            self.path, self.dirty = target, False
            self.setWindowTitle(f"{self.project.data.get('name', '管路')} — 管脉 PipePulse")
            self.statusBar().showMessage(f"已保存：{target}")
            return True
        except (ValueError, OSError) as exc:
            self.error(exc)
            return False

    def edit_json(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("高级 JSON · 应用前校验完整模型")
        dialog.resize(760, 700)
        layout = QVBoxLayout(dialog)
        editor = QPlainTextEdit(json.dumps(self.project.data, ensure_ascii=False, indent=2))
        layout.addWidget(editor)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.commit(Project.from_dict(json.loads(editor.toPlainText())))
            except (ValueError, TypeError, KeyError) as exc:
                self.error(exc)

    def set_busy(self, busy):
        self.busy = busy
        self.tabs.setEnabled(not busy)
        self.edit_component_button.setEnabled(not busy)
        for action in self.actions.values():
            action.setEnabled(not busy)
        if not busy:
            self.actions["undo"].setEnabled(bool(self.undo_stack))
            self.actions["redo"].setEnabled(bool(self.redo_stack))
            self.actions["export"].setEnabled(self.result is not None)

    def solve(self):
        if not self.properties_panel.confirm_pending(): return
        if self.busy:
            return
        try:
            settings = dict(modes=self.modes.value(), method=self.method.currentText())
            self.project.data["analysis"] = settings
            self.model = self.project.compile()
            if not self.model.elements:
                raise ValueError("请先添加至少一个管路组件")
            self.invalidate()
            self.viewer.set_scene(self.project, self.model)
            self.set_busy(True)
            self.statusBar().showMessage("正在装配并求解，请稍候…")
            self.worker = SolveWorker(self.model, settings, self)
            self.worker.solved.connect(self.solved)
            self.worker.failed.connect(self.solve_failed)
            self.worker.start()
        except (ValueError, TypeError) as exc:
            self.set_busy(False)
            self.error(exc)

    def solved(self, model, result):
        self.model, self.result = model, result
        self.set_busy(False)
        if isinstance(result, AcousticResult):
            self.acoustic_solved(result)
            return
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["阶次", "固有频率 / Hz", "类型", "相对残差"])
        self.table.blockSignals(True)
        self.table.setRowCount(len(result.frequencies_hz))
        for i, frequency in enumerate(result.frequencies_hz):
            values = (str(i+1), f"{frequency:.6f}", "刚体" if result.rigid_modes[i] else "弹性", f"{result.relative_residuals[i]:.2e}")
            for j, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, j, cell)
        self.table.blockSignals(False)
        self.animate_button.setEnabled(True)
        self.table.selectRow(0)
        message = f"完成：{len(result.frequencies_hz)} 阶；最大相对残差 {max(result.relative_residuals):.2e}"
        if result.total_rigid_modes:
            message += f"；存在 {result.total_rigid_modes} 个刚体模态，请核对支撑。"
        self.statusBar().showMessage(message)
        self.mode_label.setToolTip("\n".join(result.warnings))

    def solve_failed(self, message):
        self.set_busy(False)
        self.error(message)

    def show_selected_mode(self):
        if self.result is None or self.table.currentRow() < 0:
            return
        self.mode_index = self.table.currentRow()
        if isinstance(self.result, AcousticResult):
            zero = bool(self.result.zero_modes[self.mode_index])
            if zero:
                self.animate_button.setChecked(False)
            self.animate_button.setEnabled(not zero)
        self.phase = np.pi/2
        self.render_mode(1.)

    def render_mode(self, factor):
        if self.result is None:
            return
        self.clear_preview(restore=False)
        self.mode_displayed = True
        if isinstance(self.result, AcousticResult):
            self.deformation_mode.setEnabled(isinstance(self.result, CoupledResult))
            self.render_acoustic(factor)
            return
        self.deformation_mode.setEnabled(False)
        self.deformation_mode.blockSignals(True)
        self.deformation_mode.setCurrentIndex(0)
        self.deformation_mode.blockSignals(False)
        shape = self.result.mode_shapes[:, :, self.mode_index]
        coords = np.array([self.model.nodes[n] for n in self.result.node_ids])
        span = max(float(np.max(np.ptp(coords, axis=0))), 1e-9)
        amplitude = np.max(np.linalg.norm(shape[:, :3], axis=1))
        characteristic = max(amplitude, span*np.max(np.linalg.norm(shape[:, 3:], axis=1)))
        scale = self.amplitude.value()*.1*span/amplitude if amplitude > 1e-8*characteristic else 0
        displacements = {n: factor*scale*shape[i, :3] for i, n in enumerate(self.result.node_ids)}
        self.last_displacements = displacements
        max_rotation = np.max(np.linalg.norm(shape[:, 3:], axis=1))
        rotations = {n: self.amplitude.value()*factor*.07*span*shape[i, 3:]/max_rotation for i, n in enumerate(self.result.node_ids)} if max_rotation > 0 and self.rotation_vectors.isChecked() else None
        self.viewer.set_scene(self.project, self.model, displacements=displacements, rotations=rotations)
        self.stats.setText(f"{len(self.model.nodes)} 个结构节点 / {len(self.model.elements)} 个单元 | 归一化模态振型，无实际振幅；自动放大仅用于观察形状")
        frequency = self.result.frequencies_hz[self.mode_index]
        extra = "位移接近零，可打开转角向量" if amplitude <= 1e-8*characteristic else f"振幅 ×{self.amplitude.value():g}（示意）"
        self.mode_label.setText(f"第 {self.mode_index+1} 阶 · {frequency:.5f} Hz · {extra}")

    def amplitude_changed(self, value=None):
        if self.result is not None:
            self.render_mode(np.sin(self.phase) if self.animation.isActive() else 1)

    def sync_amplitude_slider(self, value):
        self.amplitude_slider.blockSignals(True)
        self.amplitude_slider.setValue(min(200, round(value*10)))
        self.amplitude_slider.blockSignals(False)

    def toggle_animation(self, enabled):
        if enabled and self.result is not None:
            self.animation.start()
            self.animate_button.setText("暂停振型")
        else:
            self.animation.stop()
            self.animate_button.setText("播放振型")

    def animate(self):
        self.phase += .3
        self.render_mode(np.sin(self.phase))

    def show_geometry(self):
        self.clear_preview(restore=False)
        self.mode_displayed = False
        self.animate_button.setChecked(False)
        self.viewer.set_scene(self.project, self.model)
        self.mode_label.setText("显示未变形几何")
        self.stats.setText(f"{len(self.project.data['components'])} 个组件  /  {len(self.model.nodes)} 个有限元节点  /  {len(self.model.elements)} 个单元")

    def change_view(self):
        self.viewer.mode = self.view_mode.currentData()
        if self.preview_project is not None:
            self.viewer.set_scene(self.preview_project, self.preview_model, preview_component=self.preview_component)
        elif self.mode_displayed and self.result is not None:
            self.render_mode(1)
        else:
            self.show_geometry()

    def change_boundary_visibility(self, checked, labels):
        if labels:
            self.viewer.show_boundary_labels = checked
        else:
            self.viewer.show_boundaries = checked
        self.change_view()

    def change_labels(self, checked):
        self.viewer.show_labels = checked
        self.change_view()

    def export_results(self):
        if self.result is None:
            return
        directory = QFileDialog.getExistingDirectory(self, "选择结果输出目录")
        if directory:
            try:
                self.animate_button.setChecked(False)
                self.render_mode(1)
                if isinstance(self.result, AcousticResult):
                    from ..coupled import CoupledResult, save_coupled_results, plot_coupled
                    if isinstance(self.result, CoupledResult):
                        save_coupled_results(self.model, self.result, directory)
                        from matplotlib.backends.backend_agg import FigureCanvasAgg
                        coupled_figure = plot_coupled(self.result, self.acoustic.coupled_observation.currentData())
                        FigureCanvasAgg(coupled_figure)
                        coupled_figure.savefig(Path(directory)/'coupled_response.png', dpi=150)
                    else:
                        save_acoustic_results(self.model, self.result, directory)
                    Path(directory, "project.json").write_text(json.dumps(self.project.data, ensure_ascii=False, indent=2), encoding="utf-8")
                    field = self.acoustic.coupled_display.currentIndex() if isinstance(self.result, CoupledResult) else 0
                    filename = ('acoustic_pressure_3d.png' if field < 2 else
                                ('displacement_3d.png','velocity_3d.png','acceleration_3d.png','pipe_stress_3d.png','rotation_3d.png','support_force_3d.png')[field-2])
                    self.viewer.save_image(Path(directory)/filename)
                    from matplotlib.backends.backend_agg import FigureCanvasAgg
                    figure = plot_acoustic(self.model, self.result, self.mode_index, self.acoustic.observation.currentData())
                    FigureCanvasAgg(figure)
                    figure.savefig(Path(directory)/"acoustic_plot.png", dpi=150)
                    self.statusBar().showMessage(f"声学结果、工程、声压云图和曲线已导出：{directory}")
                    return
                save_results(self.model, self.result, directory)
                Path(directory, "project.json").write_text(json.dumps(self.project.data, ensure_ascii=False, indent=2), encoding="utf-8")
                self.viewer.save_image(Path(directory)/"selected_mode_3d.png")
                from ..plotting import plot_mode
                from matplotlib.backends.backend_agg import FigureCanvasAgg
                figure = plot_mode(self.model, self.result, self.mode_index+1)
                FigureCanvasAgg(figure)
                figure.savefig(Path(directory)/"selected_mode_rotations.png", dpi=150)
                self.statusBar().showMessage(f"结果、工程、三维振型及转角图已导出：{directory}")
            except (ValueError, OSError) as exc:
                self.error(exc)

    def show_help(self):
        QMessageBox.information(self, "使用步骤",
            "1. 新建工程或打开 JSON；首次启动展示三通充液管系。\n"
            "2. 点选节点，在“建模”页添加组件。\n"
            "3. 三通支管方向须与主管垂直；弯头切向与法向须垂直。\n"
            "4. 内部支撑：先选直管，按比例插入节点，再添加约束。\n"
            "5. 在“边界与约束”页选节点、预设或六自由度，设置弹簧和质量。\n"
            "6. 双击组件编辑材料、截面、质量、柔度或膨胀节刚度。\n"
            "7. “固体”页求解结构模态，点击结果行查看振型；加密后比较频率。\n"
            "8. “属性”页设置材料、标准截面、流体；“边界与约束”页设置声学边界。\n"
            "9. “声学”页计算声场；“声固耦合”页计算位移、速度与加速度响应。\n"
            "声学开口为 p=0，未指定末端默认封闭；谐响应须有非零声压或体积速度激励。\n\n"
            "长度用 m，质量用 kg，弹性模量用 Pa。膨胀节刚度用局部轴，地基支撑用全局轴。\n"
            "三维表面为管系外观，计算为中心线梁模型，不是实体/壳有限元。")

    def save_preview(self, path):
        """Faithful UI capture including the native child render window."""
        pixmap = self.grab()
        painter = QPainter(pixmap)
        position = self.viewer.widget.mapTo(self, self.viewer.widget.rect().topLeft())
        painter.drawImage(position, self.viewer.frame_image().scaled(self.viewer.widget.size()))
        painter.end()
        pixmap.save(str(path))

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            self.statusBar().showMessage("计算正在进行，请完成后关闭窗口")
            event.ignore()
            return
        if not self.maybe_save():
            event.ignore()
            return
        self.animation.stop()
        self.preview_timer.stop()
        if self.session_settings is not None:
            if self.path is not None:
                self.session_settings.setValue('last_project', str(self.path.resolve()))
            else:
                self.session_settings.remove('last_project')
            self.session_settings.sync()
        self.viewer.shutdown()
        event.accept()


def restore_last_project(settings):
    stored = settings.value('last_project', '', type=str)
    if not stored: return None, None
    try:
        target = Path(stored)
        project = Project.from_dict(json.loads(target.read_text(encoding='utf-8-sig')))
        project.compile()
        return target, None
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return None, f'上次工程无法打开，已显示默认工程：{exc}'


def launch(path=None):
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("管脉 PipePulse")
    settings = QSettings('PipePulse', 'PipePulse')
    note = None
    if path is None:
        path, note = restore_last_project(settings)
    window = StudioWindow(path, session_settings=settings)
    window.show()
    if note: window.statusBar().showMessage(note)
    return app.exec()
