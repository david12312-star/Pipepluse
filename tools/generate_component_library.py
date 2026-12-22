"""Small sourced fitting dimension presets, plus explicitly illustrative equipment templates."""
import json
from pathlib import Path
records=[]
def add(kind,name,source,values,geometry,notes):
    records.append(dict(id=f'{kind}_{len(records)}',kind=kind,name=name,source=source,values=values,geometry=geometry,notes=notes))
flange='https://tecnicatubal.com/wp-content/uploads/2018/08/WN-150.pdf'
# NPS, outer disk, disk thickness, hub root, pipe OD, bore, length, PCD, holes, hole diameter, mass.
for n,d,t,hub,od,bore,l,pcd,count,hole,mass in [
    ('1',107.9,14.3,49.2,33.5,26.7,55.6,79.4,4,15.9,1.1),
    ('1 1/2',127.,17.5,65.1,48.3,40.9,61.9,98.4,4,15.9,1.8),
    ('2',152.4,19.,77.8,60.3,52.6,63.5,120.6,4,19.,2.7),
    ('3',190.5,23.8,107.9,88.9,78.,69.8,152.4,4,19.,5.2),
    ('4',228.6,23.8,134.9,114.3,102.4,76.2,190.5,8,19.,7.5),
    ('6',279.4,25.4,192.1,168.4,154.2,88.9,241.3,8,22.2,11.)]:
    profile=dict(variant='WN',flange_diameter=d/1000,flange_thickness=t/1000,hub_diameter=hub/1000,bolt_circle=pcd/1000,bolt_count=count,bolt_diameter=hole/1000)
    add('flange',f'WN Class 150 · NPS {n}',flange,dict(section=dict(outer_diameter=od/1000,thickness=(od-bore)/2000),profile=profile,mass=mass),dict(length=l/1000),'厂家 B16.5 尺寸表；孔径为表列值，内孔 J 对应 STD。质量采用表列参考值；法兰盘/孔为外观，计算仍为等效梁。')
fittings='https://files.engineering.com/files/cbce8d77-24c9-42f7-b96d-41651c7296f7/ASME-B16.9-2018.pdf'
for size,od,radius,center in [('2',60.3,76.,64.),('3',88.9,114.,86.),('4',114.3,152.,105.),('6',168.3,229.,143.)]:
    add('elbow',f'B16.9 2018 · NPS {size} · 90° LR',fittings,dict(section=dict(outer_diameter=od/1000)),dict(radius=radius/1000,angle=90.),'表 6.1-1，90°长半径；壁厚保留当前设置，须另行核对。')
    add('tee',f'B16.9 2018 · NPS {size} · 等径三通',fittings,dict(section=dict(outer_diameter=od/1000),branch_section=dict(outer_diameter=od/1000)),dict(left=center/1000,right=center/1000,branch=center/1000),'表 6.1-7；壁厚保留当前设置。')
reducer='https://semetalgroup.com/wp-content/uploads/ASME-B16.9-2024-Buttwelding-Reducer-Dimension.pdf'
for name,large,small,length in [('4 × 3',114.3,88.9,102.),('4 × 2',114.3,60.3,102.),('6 × 4',168.3,114.3,140.),('8 × 6',219.1,168.3,152.)]:
    for variant,label in [('concentric','同心'),('eccentric','偏心')]:
        add('reducer',f'B16.9 2024 · NPS {name} · {label}',reducer,
            dict(section=dict(outer_diameter=large/1000),end_section=dict(outer_diameter=small/1000),profile=dict(variant=variant,offset_angle=0.)),dict(length=length/1000),'轴向长度来自尺寸表；壁厚保留当前设置。偏心型默认外壁齐平，中心线偏置参与计算。')
for kind,label in [('valve','闸阀'),('expansion_joint','波纹膨胀节')]:
    for dn,od in [(50,.0603),(100,.1143),(150,.1683)]:
        profile=dict(variant='gate',body_diameter=od*1.6,handwheel_diameter=od*2) if kind=='valve' else dict(variant='bellows',bellows_diameter=od*1.3,bellows_count=8)
        add(kind,f'用户起步模板 · DN{dn} {label}（非标准尺寸）','user-template',dict(section=dict(outer_diameter=od),profile=profile),dict(length=od*2),
            '仅为可编辑几何起步模板；不填入通用厂家质量、惯量、刚度或额定压力。求解前按实际设备资料核对，支持另存用户模板。')
path=Path(__file__).resolve().parents[1]/'simplepulse/data/components.json'
path.write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
print(len(records),'component presets')
