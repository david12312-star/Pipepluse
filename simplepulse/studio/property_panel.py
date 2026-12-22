"""Single property entry point with explicit effective values and inheritance."""
import json
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QComboBox, QMessageBox
from ..project import Project


class PropertyPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window=window
        self.editor=None
        self.component_id=None
        self.applying=False
        self.project_snapshot=None
        self.layout_=QVBoxLayout(self)
        self.scope=QComboBox()
        self.scope.currentIndexChanged.connect(self.scope_changed)
        self.layout_.addWidget(self.scope)
        self.summary=QLabel(); self.summary.hide()
        self.local_summary=QLabel(); self.local_summary.setWordWrap(True)
        self.layout_.addWidget(self.local_summary)
        self.reset_group=QComboBox()
        for label,key in [('全部物理属性','all'),('管材','solid'),('截面','section'),('流体','fluid')]: self.reset_group.addItem(label,key)
        self.reset=QPushButton('恢复全局默认'); self.reset.clicked.connect(self.restore)
        self.layout_.addWidget(self.reset_group); self.layout_.addWidget(self.reset)
        self.edit_local=QPushButton(); self.edit_local.hide()

    def is_dirty(self):
        if self.editor is None: return False
        try: return json.dumps(self.editor.values(),sort_keys=True)!=self.baseline
        except (ValueError,TypeError): return True

    def confirm_pending(self):
        if not self.is_dirty(): return True
        box=QMessageBox(self)
        box.setWindowTitle('尚未应用的属性')
        box.setText('当前属性有未应用的修改，请先处理再切换对象。')
        apply=box.addButton('应用修改',QMessageBox.ButtonRole.AcceptRole)
        discard=box.addButton('丢弃修改',QMessageBox.ButtonRole.DestructiveRole)
        box.addButton('取消切换',QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is apply: return self.apply()
        if box.clickedButton() is discard:
            self.cancel(); return True
        return False

    def switch(self,cid):
        if cid==self.component_id and self.editor is not None: return True
        if not self.confirm_pending(): return False
        self.load_editor(cid); return True

    def scope_changed(self):
        cid=self.scope.currentData()
        if not self.switch(cid):
            self.scope.blockSignals(True); self.scope.setCurrentIndex(self.scope.findData(self.component_id)); self.scope.blockSignals(False)

    def load_editor(self,cid):
        from .forms import PropertiesDialog
        if self.editor is not None:
            self.editor.preview_timer.stop(); self.editor.hide(); self.layout_.removeWidget(self.editor); self.editor.deleteLater()
        self.component_id=cid
        c=next((c for c in self.window.project.data['components'] if c['id']==cid),None)
        if cid is not None and c is None: self.component_id=None
        self.editor=PropertiesDialog(self.window.project,c,self,embedded=True)
        self.editor.preview_timer.stop()
        self.layout_.insertWidget(2,self.editor,1)
        self.editor.apply_requested.connect(self.apply); self.editor.cancel_requested.connect(self.cancel)
        self.editor.preview_changed.connect(lambda values:self.preview(values))
        self.baseline=json.dumps(self.editor.values(),sort_keys=True)
        self.project_snapshot=json.dumps(self.window.project.data,sort_keys=True)
        self.scope.blockSignals(True); self.scope.setCurrentIndex(max(0,self.scope.findData(self.component_id))); self.scope.blockSignals(False)
        self.local_summary.setText('全局默认属性' if c is None else f"C{cid} · {c['type']} · "+('组件独立值' if any(k in c for k in ('material','section','fluid_density')) else '继承全局属性'))
        self.local_summary.setToolTip(self.describe(self.window.project.data,c))
        self.reset.setEnabled(c is not None); self.edit_local.setEnabled(c is not None)

    def preview(self,values):
        if self.window.tabs.currentIndex()!=1 or not self.is_dirty(): return
        self.window.preview_properties(self.editor,values,self.component_id)

    def apply(self):
        from ..component_properties import apply_property_values
        try:
            candidate=Project(self.window.project.data)
            apply_property_values(candidate,self.component_id,self.editor.values())
            candidate.compile()
            self.applying=True
            return self.window.commit(candidate,('component',self.component_id) if self.component_id is not None else None)
        except (ValueError,TypeError,KeyError) as exc:
            self.editor.preview_note.setText(str(exc)); self.window.error(exc); return False
        finally: self.applying=False

    def cancel(self):
        self.window.clear_preview()
        self.load_editor(self.component_id)

    def selected_component(self):
        selected = self.window.selected_key
        return next((c for c in self.window.project.data['components'] if selected == ('component', c['id'])), None)

    @staticmethod
    def describe(data, component=None):
        c = component or {}
        m = data.get('material', {}) | c.get('material', {})
        s = data.get('section', {}) | c.get('section', {})
        rho = c.get('fluid_density', data.get('fluid_density', 0.))
        speed = c.get('fluid_speed_of_sound') or data.get('acoustic', {}).get('speed_of_sound', '未设置')
        selections = data.get('material_selections', {}) | c.get('material_selections', {})
        solid = selections.get('solid', {}).get('name', '自定义管材')
        fluid = selections.get('fluid', {}).get('name', '自定义流体')
        status = lambda key: (' · 组件独立值' if key in c else ' · 继承全局') if component else ''
        return (f"管材：{solid}{status('material')}\nE = {m.get('young_modulus', 0)/1e9:g} GPa · ρ = {m.get('density', 0):g} kg/m³ · ν = {m.get('poisson_ratio', 0):g}\n\n"
            f"截面{status('section')}\n外径 {s.get('outer_diameter', 0)*1000:g} mm · 壁厚 {s.get('thickness', 0)*1000:g} mm\n\n"
            f"流体：{fluid}{status('fluid_density')}\nρ = {rho:g} kg/m³ · c = {speed} m/s")

    def refresh(self):
        old_scope=self.component_id
        self.scope.blockSignals(True); self.scope.clear(); self.scope.addItem('全局默认',None)
        for c in self.window.project.data['components']: self.scope.addItem(f"C{c['id']} · {c['type']}",c['id'])
        self.scope.setCurrentIndex(max(0,self.scope.findData(old_scope))); self.scope.blockSignals(False)
        c=self.selected_component()
        target=c['id'] if c is not None else old_scope
        if self.project_snapshot!=json.dumps(self.window.project.data,sort_keys=True):
            self.load_editor(target)
        elif target!=old_scope:
            if not self.switch(target):
                self.window.selected_key=('component',old_scope) if old_scope is not None else None

    def restore(self):
        component = next((c for c in self.window.project.data['components'] if c['id']==self.component_id),None)
        if component is None:
            return
        candidate = Project(self.window.project.data)
        target = next(c for c in candidate.data['components'] if c['id'] == component['id'])
        group = self.reset_group.currentData()
        groups = ('solid', 'section', 'fluid') if group == 'all' else (group,)
        for kind in groups:
            keys = {'solid': ('material',), 'section': ('section', 'section_selection'), 'fluid': ('fluid_density', 'fluid_speed_of_sound')}[kind]
            for key in keys:
                target.pop(key, None)
            target.get('material_selections', {}).pop(kind, None)
        self.window.commit(candidate)
