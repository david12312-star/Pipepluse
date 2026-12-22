"""Different editable dimensions for each fitting, with sourced and user templates."""
from copy import deepcopy
import json
import numpy as np
from PySide6.QtWidgets import (QWidget,QFormLayout,QLineEdit,QComboBox,QPushButton,QDialog,
    QVBoxLayout,QLabel,QDialogButtonBox,QFileDialog,QMessageBox)
from ..component_properties import PROFILE_FIELDS,component_library,validate_profile


class ComponentEditor(QWidget):
    def __init__(self,project,component,owner):
        super().__init__()
        self.owner,self.component=owner,component
        self.kind=component['type']; self.selection=deepcopy(component.get('template_selection'))
        form=QFormLayout(self); self.geometry_fields={}; self.profile_fields={}
        self.variant=QComboBox()
        variants={'reducer':[('同心变径','concentric'),('偏心变径','eccentric')],
                  'flange':[('带颈对焊 WN','WN'),('平焊 SO','SO'),('板式 PL','PL')],
                  'valve':[('闸阀','gate'),('球阀','ball'),('蝶阀','butterfly')],
                  'expansion_joint':[('波纹管式','bellows')]}
        for label,key in variants.get(self.kind,[]): self.variant.addItem(label,key)
        profile=component.get('profile',{})
        if self.variant.count():
            self.variant.setCurrentIndex(max(0,self.variant.findData(profile.get('variant'))))
            form.addRow('构件型式',self.variant)
        def field(label,value,collection,key):
            edit=QLineEdit(format(value,'.12g')); collection[key]=edit; form.addRow(label,edit)
        a,b=project.point(component['start']),project.point(component['end'])
        if self.kind=='elbow':
            field('中心线弯曲半径 / m',component['radius'],self.geometry_fields,'radius')
            field('弯曲角度 / °',component['angle'],self.geometry_fields,'angle')
        elif self.kind=='tee':
            center,branch=project.point(component['center']),project.point(component['branch'])
            for label,key,length in [('入口至中心 / m','left',np.linalg.norm(center-a)),('中心至主管出口 / m','right',np.linalg.norm(b-center)),('中心至支管出口 / m','branch',np.linalg.norm(branch-center))]: field(label,length,self.geometry_fields,key)
        else:
            length=np.linalg.norm(b-a-np.asarray(profile.get('offset_vector',[0,0,0])))
            field({'reducer':'轴向过渡长度 / m','flange':'法兰总长 / m','valve':'结构长度 / m','expansion_joint':'安装长度 / m'}.get(self.kind,'管段长度 / m'),length,self.geometry_fields,'length')
        for key,(label,default) in PROFILE_FIELDS[self.kind].items():
            field(label,profile.get(key,default),self.profile_fields,key)
        if self.kind=='expansion_joint':
            self.area=QLineEdit('' if component.get('effective_area') is None else str(component['effective_area']))
            self.area.setPlaceholderText('留空采用流通面积；有厂家数据时填写')
            form.addRow('有效压力面积 / m²',self.area)
        self.library=QPushButton('选择构件尺寸 / 设备模板…'); form.addRow(self.library)
        self.library.setVisible(self.kind!='pipe'); self.library.clicked.connect(self.choose)
        self.save=QPushButton('另存当前参数为用户模板'); form.addRow(self.save); self.save.clicked.connect(self.save_template)
        self.load=QPushButton('加载用户模板'); form.addRow(self.load); self.load.clicked.connect(self.load_template)
        self.status=QLabel(); self.status.setWordWrap(True); form.addRow(self.status)
        note=QLabel('长度、弯曲半径和偏心会更新计算中心线，并平移连接的下游管路。法兰孔、阀体与波纹细节为外观；质量、惯量及刚度按独立等效参数求解。')
        note.setWordWrap(True); form.addRow(note)
        self.initial_geometry=self.geometry()
        self.initial_profile=self.profile()
        self.variant.currentIndexChanged.connect(lambda:owner.preview_timer.start())
        self.variant.currentIndexChanged.connect(self.changed)
        for field in list(self.geometry_fields.values())+list(self.profile_fields.values()): field.textChanged.connect(self.changed)
        self.changed()

    def geometry(self): return {k:float(v.text()) for k,v in self.geometry_fields.items()}

    def profile(self):
        p=deepcopy(self.component.get('profile',{}))
        for key,field in self.profile_fields.items():
            value=float(field.text())
            if key.endswith('_count'):
                if not value.is_integer(): raise ValueError('孔数和波纹数必须是整数')
                value=int(value)
            p[key]=value
        if self.variant.count(): p['variant']=self.variant.currentData()
        validate_profile(self.kind,p)
        return p

    def changed(self,*_):
        try: modified=self.geometry()!=self.initial_geometry or self.profile()!=self.initial_profile
        except ValueError: modified=True
        self.status.setText((self.selection['name'] if self.selection else '自定义构件')+(' · 参数已修改' if modified else ''))

    def values(self):
        values={}
        geometry,profile=self.geometry(),self.profile()
        if profile!=self.initial_profile or 'profile' in self.component or self.selection: values['profile']=profile
        # Recompute eccentric offset when diameters or variant change as well.
        reducer=self.kind=='reducer' and (profile.get('variant')=='eccentric' or self.component.get('profile',{}).get('variant')=='eccentric')
        if geometry!=self.initial_geometry or profile!=self.initial_profile or reducer:
            values['_geometry']=geometry
        if self.selection: values['template_selection']=deepcopy(self.selection)
        if hasattr(self,'area'):
            values['effective_area']=float(self.area.text()) if self.area.text().strip() else None
        return values

    def choose(self):
        records=component_library(self.kind)
        dialog=QDialog(self); dialog.setWindowTitle('构件尺寸库'); dialog.resize(620,430)
        layout=QVBoxLayout(dialog); combo=QComboBox(); combo.setEditable(True)
        for record in records: combo.addItem(record['name'])
        layout.addWidget(combo); detail=QLabel(); detail.setWordWrap(True); layout.addWidget(detail)
        def describe():
            i=combo.currentIndex()
            if i>=0:
                r=records[i]; detail.setText(r['notes']+'\n\n'+r['source']+'\n\n'+json.dumps(r['geometry'],ensure_ascii=False))
        combo.currentIndexChanged.connect(describe); describe()
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons); buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            matching=next((r for r in records if r['name']==combo.currentText()),None)
            if matching: self.apply_template(matching)

    def apply_template(self,r):
        if r.get('kind')!=self.kind or not isinstance(r.get('values'),dict) or not isinstance(r.get('geometry'),dict): raise ValueError('用户模板类型或格式不匹配')
        # Validate on a private project before touching visible fields.
        from ..project import Project
        from ..component_properties import apply_property_values
        candidate=Project(self.owner.original_project)
        c=next(c for c in candidate.data['components'] if c['id']==self.component['id'])
        vals=deepcopy(r['values'])
        for key in ('section','branch_section','end_section'):
            if key in vals: vals[key]=c.get(key,{})|vals[key]
        apply_property_values(candidate,c['id'],vals|{'_geometry':r['geometry']})
        candidate.compile()
        mapping={'section':{'outer_diameter':'diameter','thickness':'thickness'},'end_section':{'outer_diameter':'other_d','thickness':'other_t'},'branch_section':{'outer_diameter':'other_d','thickness':'other_t'}}
        for key,fields in mapping.items():
            for prop,attr in fields.items():
                if prop in r['values'].get(key,{}) and hasattr(self.owner,attr): getattr(self.owner,attr).setText(format(r['values'][key][prop],'.12g'))
        for key,attr in [('mass','body_mass'),('stiffness_scale','scale')]:
            if key in r['values'] and hasattr(self.owner,attr): getattr(self.owner,attr).setText(str(r['values'][key]))
        if r['values'].get('inertia') is not None and hasattr(self.owner,'body_inertia'): self.owner.body_inertia.setText(', '.join(map(str,r['values']['inertia'])))
        if 'joint_stiffness' in r['values'] and hasattr(self.owner,'joint'): self.owner.joint.setText(', '.join(map(str,r['values']['joint_stiffness'])))
        if 'effective_area' in r['values'] and hasattr(self,'area'): self.area.setText(str(r['values']['effective_area'] or ''))
        for key,value in r['geometry'].items():
            if key in self.geometry_fields: self.geometry_fields[key].setText(str(value))
        p=r['values'].get('profile',{})
        if 'variant' in p: self.variant.setCurrentIndex(self.variant.findData(p['variant']))
        for key,field in self.profile_fields.items():
            if key in p: field.setText(str(p[key]))
        self.selection={k:deepcopy(r[k]) for k in ('id','kind','name','source','notes')}
        self.owner.preview_timer.start(); self.changed()

    def save_template(self):
        try:
            values=self.owner.values(); values.pop('_geometry',None); values.pop('_inherit',None)
            values.pop('template_selection',None)
            record=dict(id='user',kind=self.kind,name=f'用户 {self.kind} 模板',source='user',notes='用户输入；需按实际设备资料确认。',values=values,geometry=self.geometry())
            file,_=QFileDialog.getSaveFileName(self,'保存构件模板','component_template.json','JSON (*.json)')
            if file:
                with open(file,'w',encoding='utf-8') as stream: json.dump(record,stream,ensure_ascii=False,indent=2,allow_nan=False)
        except (ValueError,OSError) as exc: QMessageBox.warning(self,'模板错误',str(exc))

    def load_template(self):
        file,_=QFileDialog.getOpenFileName(self,'加载构件模板','','JSON (*.json)')
        if file:
            try:
                with open(file,encoding='utf-8-sig') as stream: self.apply_template(json.load(stream))
            except (ValueError,TypeError,KeyError,OSError) as exc: QMessageBox.warning(self,'模板错误',str(exc))
