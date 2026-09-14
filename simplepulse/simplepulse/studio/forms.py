"""Small editable parameter forms. Values are SI throughout the application."""

from copy import deepcopy
from dataclasses import asdict

import numpy as np
from PySide6.QtCore import Signal, QTimer, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget, QScrollArea, QTabWidget)

from ..model import DOFS, Material, PipeSection, positive
from ..project import KINDS
from .material_picker import MaterialPicker


def vector(text):
    values = [float(value.strip()) for value in text.replace("，", ",").split(",")]
    if len(values) != 3 or not np.all(np.isfinite(values)):
        raise ValueError("请输入三个有限数，用逗号分隔，例如 1, 0, 0")
    return values


def numbers(text, count):
    values = [float(v.strip()) for v in text.replace("，", ",").split(",")]
    if len(values) != count or not np.all(np.isfinite(values)):
        raise ValueError(f"请输入 {count} 个有限数，用逗号分隔")
    return values


def edit(form, label, value):
    widget = QLineEdit(str(value))
    form.addRow(label, widget)
    return widget


class RoutingPanel(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        title = QLabel("从节点延伸管路")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        note = QLabel("点选三维节点，或选择起点。端点重合时自动连接。")
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)
        self.form = QFormLayout()
        layout.addLayout(self.form)
        self.kind = QComboBox()
        for key, label in KINDS.items():
            self.kind.addItem(label, key)
        self.form.addRow("组件", self.kind)
        self.start = QComboBox()
        self.form.addRow("起点节点", self.start)
        self.connection = QComboBox()
        self.connection.addItems(["从起点延伸", "连接已有节点"])
        self.form.addRow("添加方式", self.connection)
        self.end = QComboBox()
        self.form.addRow("目标节点", self.end)
        self.delta = edit(self.form, "长度 Δx, Δy, Δz / m", "1, 0, 0")
        self.normal = edit(self.form, "弯曲平面法向量", "0, 0, 1")
        self.radius = edit(self.form, "弯曲半径 / m", ".3")
        self.angle = edit(self.form, "转弯角度 / °", "90")
        self.branch_direction = edit(self.form, "支管方向", "0, 1, 0")
        self.branch_length = edit(self.form, "支管长度 / m", ".5")
        self.branch_diameter = edit(self.form, "支管外径 / m", ".0889")
        self.branch_thickness = edit(self.form, "支管壁厚 / m", ".005")
        self.diameter = edit(self.form, "入口外径 / m", ".1143")
        self.thickness = edit(self.form, "入口壁厚 / m", ".006")
        self.end_diameter = edit(self.form, "出口外径 / m", ".0603")
        self.end_thickness = edit(self.form, "出口壁厚 / m", ".004")
        self.mesh_size = edit(self.form, "目标单元长度 / m", ".1")
        self.flexibility = edit(self.form, "弯曲柔度系数 ≥ 1", "1")
        self.mass = edit(self.form, "组件总干质量 / kg", "10")
        self.body_inertia = edit(self.form, "局部 Jx, Jy, Jz / kg·m²", "")
        self.body_inertia.setPlaceholderText("留空：按截面估计")
        self.stiffness = edit(self.form, "刚度放大系数", "10")
        self.joint = edit(self.form, "膨胀节六方向刚度", "1e6, 1e5, 1e5, 1e4, 1e4, 1e4")
        self.joint.setToolTip("局部 ux uy uz rx ry rz；前三项 N/m，后三项 N·m/rad；均须大于 0。")
        self.preview_label = QLabel("修改参数即可预览，确认后才加入工程。")
        self.preview_label.setWordWrap(True)
        self.preview_label.setObjectName("muted")
        layout.addWidget(self.preview_label)
        self.add = QPushButton("✓ 确认添加组件")
        self.add.setObjectName("primary")
        layout.addWidget(self.add)
        self.cancel_preview = QPushButton("取消预览")
        layout.addWidget(self.cancel_preview)
        split_group = QGroupBox("在直管内部添加支撑 / 支路")
        split_layout = QFormLayout(split_group)
        self.fraction = edit(split_layout, "分割位置 0～1", ".5")
        self.split = QPushButton("在选中直管上插入节点")
        split_layout.addRow(self.split)
        layout.addWidget(split_group)
        layout.addStretch()
        self.kind.currentIndexChanged.connect(self.update_fields)
        self.connection.currentIndexChanged.connect(self.update_fields)
        self.update_fields()

    def update_fields(self):
        kind = self.kind.currentData()
        self.connection.setEnabled(kind != "elbow")
        connect = kind != "elbow" and self.connection.currentIndex() == 1
        self.form.setRowVisible(self.end, connect)
        self.form.setRowVisible(self.delta, not connect)
        for field in (self.normal, self.radius, self.angle):
            self.form.setRowVisible(field, kind == "elbow")
        for field in (self.branch_direction, self.branch_length, self.branch_diameter, self.branch_thickness):
            self.form.setRowVisible(field, kind == "tee")
        for field in (self.end_diameter, self.end_thickness):
            self.form.setRowVisible(field, kind == "reducer")
        self.form.setRowVisible(self.mass, kind in ("valve", "flange", "expansion_joint"))
        self.form.setRowVisible(self.body_inertia, kind in ("valve", "flange", "expansion_joint"))
        self.form.setRowVisible(self.stiffness, kind in ("valve", "flange"))
        self.form.setRowVisible(self.joint, kind == "expansion_joint")
        self.form.setRowVisible(self.mesh_size, kind != "expansion_joint")
        self.form.setRowVisible(self.flexibility, kind != "expansion_joint")
        self.form.labelForField(self.delta).setText("入口切向量" if kind == "elbow" else "长度 Δx, Δy, Δz / m")

    def parameters(self):
        kind = self.kind.currentData()
        settings = dict(section={"outer_diameter": float(self.diameter.text()), "thickness": float(self.thickness.text())},
                        mesh_size=float(self.mesh_size.text()), bending_flexibility=float(self.flexibility.text()))
        if kind == "elbow":
            settings.update(normal=vector(self.normal.text()), radius=float(self.radius.text()), angle=float(self.angle.text()))
        if kind == "tee":
            settings.update(branch_direction=vector(self.branch_direction.text()), branch_length=float(self.branch_length.text()),
                            branch_section={"outer_diameter": float(self.branch_diameter.text()), "thickness": float(self.branch_thickness.text())})
        if kind == "reducer":
            settings["end_section"] = {"outer_diameter": float(self.end_diameter.text()), "thickness": float(self.end_thickness.text())}
        if kind in ("valve", "flange", "expansion_joint"):
            settings["mass"] = float(self.mass.text())
            if self.body_inertia.text().strip():
                settings["inertia"] = vector(self.body_inertia.text())
        if kind in ("valve", "flange"):
            settings["stiffness_scale"] = float(self.stiffness.text())
        if kind == "expansion_joint":
            settings["joint_stiffness"] = numbers(self.joint.text(), 6)
        delta = [1, 0, 0] if kind != "elbow" and self.connection.currentIndex() == 1 else vector(self.delta.text())
        return kind, self.start.currentData(), delta, settings


class SupportPanel(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        title = QLabel("节点约束与附加质量")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        note = QLabel("约束按全局轴施加。绿色为弹性支撑，红色为位移约束。")
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)
        form = QFormLayout()
        self.node, self.preset = QComboBox(), QComboBox()
        form.addRow("目标节点", self.node)
        self.preset.addItems(["自定义", "固定端（六自由度）", "铰支（限制三向平移）", "X 向导向（限制 Y/Z）", "Y 向导向（限制 X/Z）", "Z 向导向（限制 X/Y）", "竖向弹性支撑"])
        form.addRow("支撑预设", self.preset)
        layout.addLayout(form)
        grid = QFormLayout()
        self.fixed, self.springs = {}, {}
        for dof in DOFS:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            check, spring = QCheckBox("锁定"), QLineEdit("0")
            spring.setPlaceholderText("弹簧刚度")
            spring.setToolTip("N/m" if dof.startswith("u") else "N·m/rad")
            check.toggled.connect(lambda checked, widget=spring: widget.setEnabled(not checked))
            row_layout.addWidget(check)
            row_layout.addWidget(spring)
            grid.addRow(dof, row)
            self.fixed[dof], self.springs[dof] = check, spring
        layout.addLayout(grid)
        self.apply, self.remove = QPushButton("应用约束 / 弹簧"), QPushButton("移除此节点约束")
        self.apply.setObjectName("primary")
        layout.addWidget(self.apply)
        layout.addWidget(self.remove)
        mass_group = QGroupBox("集中质量与转动惯量")
        mass_form = QFormLayout(mass_group)
        self.mass = edit(mass_form, "mx, my, mz / kg", "0, 0, 0")
        self.inertia = edit(mass_form, "Jx, Jy, Jz / kg·m²", "0, 0, 0")
        self.apply_mass = QPushButton("应用集中质量（替换此节点）")
        mass_form.addRow(self.apply_mass)
        layout.addWidget(mass_group)
        tip = QLabel("弹簧按双向线性支撑计算。锁定的方向不再叠加弹簧；全零质量表示移除。")
        tip.setWordWrap(True)
        tip.setObjectName("muted")
        layout.addWidget(tip)
        layout.addStretch()
        self.preset.currentIndexChanged.connect(self.set_preset)

    def set_preset(self, index):
        dofs = {1: DOFS, 2: DOFS[:3], 3: ("uy", "uz"), 4: ("ux", "uz"), 5: ("ux", "uy")}.get(index, ())
        if index == 0:
            return
        for dof in DOFS:
            self.fixed[dof].setChecked(dof in dofs)
            self.springs[dof].setText("200000" if index == 6 and dof == "uz" else "0")

    def load_node(self, project, node):
        self.preset.setCurrentIndex(0)
        supports = [s for s in project.data.get("supports", []) if s["node"] == node]
        fixed, springs = set(), {dof: 0. for dof in DOFS}
        for support in supports:
            fixed.update(DOFS if support.get("fixed") == "all" else support.get("fixed", []))
            for dof, value in support.get("springs", {}).items():
                springs[dof] += value
        for dof in DOFS:
            self.fixed[dof].setChecked(dof in fixed)
            self.springs[dof].setText(f"{springs[dof]:g}")
        mass = {dof: 0. for dof in DOFS}
        for item in project.data.get("masses", []):
            if item["node"] == node:
                for dof in DOFS:
                    mass[dof] += item.get(dof, 0)
        self.mass.setText(", ".join(f"{mass[dof]:g}" for dof in DOFS[:3]))
        self.inertia.setText(", ".join(f"{mass[dof]:g}" for dof in DOFS[3:]))


class PropertiesDialog(QDialog):
    """Edit physical properties without accidentally moving connected endpoints."""
    preview_changed = Signal(object)
    apply_requested = Signal()
    cancel_requested = Signal()
    def __init__(self, project, component=None, parent=None, embedded=False):
        super().__init__(parent)
        self.embedded=embedded
        self.setWindowTitle("全局材料 / 截面 / 流体" if component is None else f"组件 C{component['id']} 物理属性")
        self.setMinimumWidth(500)
        self.setMinimumHeight(520)
        self.resize(540, 790)
        if embedded:
            self.setWindowFlags(Qt.WindowType.Widget)
            self.setMinimumSize(0,0)
        self.component = deepcopy(component)
        self.original_project = deepcopy(project.data)
        self.section_selection = deepcopy((component or {}).get('section_selection', project.data.get('section_selection')))
        self.acoustic_config = deepcopy(project.data.get("acoustic", {}))
        self._fluid_library_applied = False
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(250)
        self.preview_timer.timeout.connect(self.emit_preview)
        layout = QVBoxLayout(self)
        self.property_tabs = QTabWidget()
        layout.addWidget(self.property_tabs, 1)
        def page(title):
            body = QWidget()
            form = QFormLayout(body)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(body)
            self.property_tabs.addTab(scroll, title)
            return form
        form = page('管材')
        material = asdict(Material()) | project.data.get("material", {}) | (component or {}).get("material", {})
        section = asdict(PipeSection(shear_factor="auto")) | project.data.get("section", {}) | (component or {}).get("section", {})
        self.material_picker = MaterialPicker("solid")
        self.fluid_picker = MaterialPicker("fluid")
        form.addRow("管材库", self.material_picker)
        self.young = edit(form, "弹性模量 / Pa", material["young_modulus"])
        self.density = edit(form, "管材密度 / kg/m³", material["density"])
        self.poisson = edit(form, "泊松比", material["poisson_ratio"])
        self.inherit_solid=QCheckBox('继承全局管材')
        self.inherit_solid.setChecked(component is not None and 'material' not in component)
        self.inherit_solid.setVisible(component is not None)
        form.addRow(self.inherit_solid)
        form = page('截面与保温')
        section_button = QPushButton('选择标准截面…')
        section_button.clicked.connect(self.choose_section)
        form.addRow('截面库', section_button)
        self.section_status = QLabel()
        self.section_status.setWordWrap(True)
        form.addRow(self.section_status)
        self.diameter = edit(form, "管外径 / m", section["outer_diameter"])
        self.thickness = edit(form, "壁厚 / m", section["thickness"])
        self.shear = edit(form, "剪切系数（auto 或数值）", section["shear_factor"])
        self.insulation_t = edit(form, "保温层厚度 / m", section["insulation_thickness"])
        self.insulation_rho = edit(form, "保温层密度 / kg/m³", section["insulation_density"])
        form = page('流体')
        form.addRow("流体库", self.fluid_picker)
        self.fluid = edit(form, "内部流体密度 / kg/m³", (component or {}).get("fluid_density", project.data.get("fluid_density", 0)))
        local_speed = (component or {}).get("fluid_speed_of_sound")
        speed = self.acoustic_config.get("speed_of_sound") if local_speed is None else local_speed
        self.fluid_speed = edit(form, "流体声速 / m/s", "" if speed is None else speed)
        self.fluid_speed.setPlaceholderText("留空继承全局声速" if component else "声学计算时必填")
        self.inherit_fluid=QCheckBox('继承全局流体')
        self.inherit_fluid.setChecked(component is not None and 'fluid_density' not in component and 'fluid_speed_of_sound' not in component)
        self.inherit_fluid.setVisible(component is not None)
        form.addRow(self.inherit_fluid)
        self._initial_speed = speed
        selections = project.data.get("material_selections", {}) | (component or {}).get("material_selections", {})
        self.material_picker.set_record(selections.get("solid"))
        self.fluid_picker.set_record(selections.get("fluid"))
        if self.fluid_picker.record and self.fluid_picker.record["properties"]["speed_of_sound"] is None and local_speed is None and component:
            self.fluid_speed.clear()
        self.material_picker.selected.connect(self.select_solid)
        self.fluid_picker.selected.connect(self.select_fluid)
        if component:
            form = page('组件与网格')
            mesh_size = component.get("mesh_size", .1)
            if "divisions" in component:
                a, b = project.point(component["start"]), project.point(component["end"])
                length = np.linalg.norm(b-a)
                if component["type"] == "elbow":
                    length = component["radius"]*np.deg2rad(component["angle"])
                elif component["type"] == "tee":
                    center = project.point(component["center"])
                    length = max(np.linalg.norm(a-center), np.linalg.norm(b-center), np.linalg.norm(project.point(component["branch"])-center))
                mesh_size = length/component["divisions"]
            self.initial_mesh_size = mesh_size
            self.mesh = edit(form, "目标单元长度 / m", mesh_size)
            self.flex = edit(form, "弯曲柔度系数", component.get("bending_flexibility", 1))
            if component["type"] in ("valve", "flange", "expansion_joint"):
                self.body_mass = edit(form, "组件总干质量 / kg", component["mass"])
                self.body_inertia = edit(form, "局部 Jx, Jy, Jz / kg·m²", ", ".join(map(str, component.get("inertia") or [])))
                self.body_inertia.setPlaceholderText("留空：按截面估计")
            if component["type"] in ("valve", "flange"):
                self.scale = edit(form, "刚度放大系数", component.get("stiffness_scale", 10))
            if component["type"] == "expansion_joint":
                self.joint = edit(form, "六方向刚度", ", ".join(map(str, component["joint_stiffness"])))
            if component["type"] in ("reducer", "tee"):
                key = "end_section" if component["type"] == "reducer" else "branch_section"
                other = section | component.get(key, {})
                self.other_d = edit(form, "出口 / 支管外径 / m", other["outer_diameter"])
                self.other_t = edit(form, "出口 / 支管壁厚 / m", other["thickness"])
            from .component_editor import ComponentEditor
            self.component_editor=ComponentEditor(project,component,self)
            self.property_tabs.insertTab(0,self.component_editor,'构件尺寸')
            self.property_tabs.setCurrentIndex(0)
        note = QLabel("组件属性会覆盖全局默认值；修改网格不会改变几何节点上的支撑位置。")
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.validate_accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('应用' if embedded else '确定')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('取消修改' if embedded else '取消')
        layout.addWidget(buttons)
        self.preview_note = QLabel("修改参数会实时预览；取消将恢复原模型。")
        self.preview_note.setWordWrap(True)
        layout.addWidget(self.preview_note)
        for widget in self.findChildren(QLineEdit):
            widget.textChanged.connect(lambda: self.preview_timer.start())
        for widget in (self.young, self.density, self.poisson, self.fluid, self.fluid_speed):
            widget.textChanged.connect(self.update_material_status)
        self.update_material_status()
        self.finished.connect(lambda: self.preview_timer.stop())
        self.diameter.textChanged.connect(self.update_section_status)
        self.thickness.textChanged.connect(self.update_section_status)
        self.update_section_status()
        self.inherit_solid.toggled.connect(self.update_inheritance)
        self.inherit_fluid.toggled.connect(self.update_inheritance)
        self.update_inheritance()

    def update_inheritance(self):
        for box,widgets in ((self.inherit_solid,(self.material_picker,self.young,self.density,self.poisson)),(self.inherit_fluid,(self.fluid_picker,self.fluid,self.fluid_speed))):
            for widget in widgets: widget.setEnabled(not box.isChecked())
        if self.component:
            if self.inherit_solid.isChecked():
                m=asdict(Material())|self.original_project.get('material',{})
                for key,widget in (('young_modulus',self.young),('density',self.density),('poisson_ratio',self.poisson)): widget.setText(str(m[key]))
                self.material_picker.set_record(self.original_project.get('material_selections',{}).get('solid'))
            if self.inherit_fluid.isChecked():
                self.fluid.setText(str(self.original_project.get('fluid_density',0.)))
                c=self.original_project.get('acoustic',{}).get('speed_of_sound')
                self.fluid_speed.setText('' if c is None else str(c))
                self.fluid_picker.set_record(self.original_project.get('material_selections',{}).get('fluid'))
        self.preview_timer.start()

    def choose_section(self):
        from .section_picker import SectionLibraryDialog
        try:
            density = float(self.density.text())
        except ValueError:
            density = 7850.
        dialog = SectionLibraryDialog(density, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.record:
            self.section_selection = deepcopy(dialog.record)
            self.diameter.setText(format(dialog.record['outer_diameter'], '.12g'))
            self.thickness.setText(format(dialog.record['thickness'], '.12g'))
            self.update_section_status()

    def update_section_status(self):
        r = self.section_selection
        if r is None:
            self.section_status.setText('自定义截面')
            return
        try:
            changed = not (np.isclose(float(self.diameter.text()), r['outer_diameter'], rtol=1e-10, atol=0) and np.isclose(float(self.thickness.text()), r['thickness'], rtol=1e-10, atol=0))
        except ValueError:
            changed = True
        self.section_status.setText(f"{r['standard']} · {r['nominal']} · {r['series']}" + (' · 自定义修改' if changed else ''))

    def select_solid(self, record):
        self.inherit_solid.setChecked(False)
        for field, key in ((self.young, "young_modulus"), (self.density, "density"), (self.poisson, "poisson_ratio")):
            field.setText(format(record["properties"][key], ".12g"))
        self.update_material_status()
        self.preview_timer.start()

    def select_fluid(self, record):
        self.inherit_fluid.setChecked(False)
        self._fluid_library_applied = True
        self.fluid.setText(format(record["properties"]["density"], ".12g"))
        speed = record["properties"]["speed_of_sound"]
        self.fluid_speed.setText("" if speed is None else format(speed, ".12g"))
        if speed is None:
            self.fluid_speed.setPlaceholderText("此条目未收录声速；声学计算须补填")
        self.update_material_status()
        self.preview_timer.start()

    def update_material_status(self):
        try:
            self.material_picker.update_status(dict(young_modulus=float(self.young.text()), density=float(self.density.text()), poisson_ratio=float(self.poisson.text())))
            self.fluid_picker.update_status(dict(density=float(self.fluid.text()), speed_of_sound=float(self.fluid_speed.text()) if self.fluid_speed.text().strip() else None))
        except ValueError:
            pass

    def emit_preview(self):
        try:
            self.preview_changed.emit(self.values())
        except (ValueError, TypeError):
            self.preview_note.setText("请完成当前数值输入；尚未修改工程。")

    def values(self):
        material = dict(young_modulus=float(self.young.text()), density=float(self.density.text()), poisson_ratio=float(self.poisson.text()))
        section = dict(outer_diameter=float(self.diameter.text()), thickness=float(self.thickness.text()),
                       shear_factor="auto" if self.shear.text().strip() == "auto" else float(self.shear.text()),
                       insulation_thickness=float(self.insulation_t.text()), insulation_density=float(self.insulation_rho.text()))
        Material(**material)
        PipeSection(**section)
        values = dict(material=material, section=section, fluid_density=float(self.fluid.text()))
        if self.section_selection:
            values['section_selection'] = deepcopy(self.section_selection)
        positive(values["fluid_density"], "流体密度", True)
        selections = {kind: deepcopy(picker.record) for kind, picker in (("solid", self.material_picker), ("fluid", self.fluid_picker)) if picker.record is not None}
        if selections:
            values["material_selections"] = selections
        speed_text = self.fluid_speed.text().strip()
        speed = float(speed_text) if speed_text else None
        if speed is not None:
            positive(speed, "流体声速")
        incomplete_fluid = self.fluid_picker.record and self.fluid_picker.record["properties"]["speed_of_sound"] is None
        if self.acoustic_config and speed is None and (not self.component or incomplete_fluid):
            raise ValueError("当前工程已配置声学；此流体的声速须补填，不能沿用上一种流体的声速")
        if not self.component and speed is not None:
            values["acoustic"] = self.acoustic_config | {"speed_of_sound": speed}
        if self.component:
            if self._fluid_library_applied or self.component.get("fluid_speed_of_sound") is not None or speed != self._initial_speed:
                values["fluid_speed_of_sound"] = speed
            values.update(mesh_size=float(self.mesh.text()), bending_flexibility=float(self.flex.text()))
            if "divisions" in self.component and values["mesh_size"] == self.initial_mesh_size:
                values["divisions"] = self.component["divisions"]
            if hasattr(self, "body_mass"):
                values["mass"] = float(self.body_mass.text())
                values["inertia"] = vector(self.body_inertia.text()) if self.body_inertia.text().strip() else None
            if hasattr(self, "scale"):
                values["stiffness_scale"] = float(self.scale.text())
            if hasattr(self, "joint"):
                values["joint_stiffness"] = numbers(self.joint.text(), 6)
            if hasattr(self, "other_d"):
                key = "end_section" if self.component["type"] == "reducer" else "branch_section"
                values[key] = self.component.get(key, {}) | {"outer_diameter": float(self.other_d.text()), "thickness": float(self.other_t.text())}
        if self.component:
            # Merely opening and confirming a component must not freeze inherited values.
            for key in ('material', 'section', 'fluid_density', 'section_selection'):
                if key not in self.component and values.get(key) == self.original_project.get(key):
                    values.pop(key, None)
            if 'material_selections' not in self.component and values.get('material_selections') == self.original_project.get('material_selections'):
                values.pop('material_selections', None)
            values.update(self.component_editor.values())
            inherited=[]
            for kind,box,keys in [('solid',self.inherit_solid,('material',)),('fluid',self.inherit_fluid,('fluid_density','fluid_speed_of_sound'))]:
                if box.isChecked():
                    for key in keys: values.pop(key,None)
                    values.get('material_selections',{}).pop(kind,None)
                    if any(key in self.component for key in keys): inherited.append(kind)
            if inherited: values['_inherit']=inherited
        return values

    def validate_accept(self):
        try:
            self.values()
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(self, "参数错误", str(exc))
            return
        if self.embedded: self.apply_requested.emit()
        else: self.accept()

    def reject(self):
        if self.embedded: self.cancel_requested.emit()
        else: super().reject()
