"""Component-specific geometry edits with connectivity-preserving translations."""
from copy import deepcopy
import numpy as np
from .model import positive, integer
from .geometry import unit, arc_points


PROFILE_FIELDS = {
    'pipe': {},
    'reducer': {'offset_angle': ('偏心方向角 / °',0.)},
    'flange': {'flange_diameter': ('法兰外径 / m',.23), 'flange_thickness': ('法兰盘厚 / m',.024),
               'hub_diameter': ('轮毂根部外径 / m',.135), 'bolt_circle': ('螺栓孔中心圆 / m',.19),
               'bolt_diameter': ('螺栓孔径 / m',.019), 'bolt_count': ('螺栓孔数量',8)},
    'valve': {'body_diameter': ('阀体外径 / m',.19), 'handwheel_diameter': ('手轮直径 / m',.24)},
    'expansion_joint': {'bellows_diameter': ('波纹外径 / m',.15), 'bellows_count': ('波纹数量',8)},
    'elbow': {}, 'tee': {}}


def validate_profile(kind, profile):
    from .io import fields
    allowed = tuple(PROFILE_FIELDS[kind]) + ('variant','offset_vector')
    fields(profile,allowed,context='component profile')
    for key,value in profile.items():
        if key=='variant':
            variants={'reducer':('concentric','eccentric'),'flange':('WN','SO','PL'),
                      'valve':('gate','ball','butterfly'),'expansion_joint':('bellows',)}
            if value not in variants.get(kind,()): raise ValueError('未知构件型式')
        elif key=='offset_vector':
            if kind!='reducer' or np.shape(value)!=(3,) or not np.all(np.isfinite(value)): raise ValueError('偏心向量无效')
        elif key=='offset_angle':
            if not np.isfinite(value): raise ValueError('偏心方向角须为有限值')
        elif key.endswith('_count'):
            integer(value,key)
            if value>128: raise ValueError('孔数或波纹数最多 128')
        else: positive(value,key)
    if kind=='flange' and all(k in profile for k in ('flange_diameter','hub_diameter','bolt_circle','bolt_diameter')):
        p=profile
        if p['hub_diameter']>=p['flange_diameter'] or p['bolt_circle']+p['bolt_diameter']>=p['flange_diameter'] or p['bolt_circle']-p['bolt_diameter']<=p['hub_diameter']:
            raise ValueError('法兰孔必须位于轮毂和外缘之间，请检查外径、轮毂与孔距')


def apply_property_values(project, component_id, values):
    """Mutate only a private candidate; callers compile before committing it."""
    values=deepcopy(values)
    geometry=values.pop('_geometry',{})
    inherit=values.pop('_inherit',[])
    if component_id is None:
        project.data.update(values)
        return
    target=next(c for c in project.data['components'] if c['id']==component_id)
    old=deepcopy(target)
    target.update(values)
    if 'divisions' not in values: target.pop('divisions',None)
    for kind in inherit:
        for key in {'solid':('material',),'fluid':('fluid_density','fluid_speed_of_sound')}[kind]: target.pop(key,None)
        target.get('material_selections',{}).pop(kind,None)
    if not geometry: return
    start=project.point(old['start']); end=project.point(old['end'])
    original_offset=np.asarray(old.get('profile',{}).get('offset_vector',[0.,0.,0.]))
    axis=unit(end-start-original_offset)
    kind=target['type']
    updates={}
    if kind=='elbow':
        radius,angle=geometry['radius'],geometry['angle']
        positive(radius,'bend radius'); positive(angle,'bend angle')
        target.update(radius=radius,angle=angle)
        updates[target['end']]=arc_points(start,target['tangent'],target['normal'],radius,angle,10)[-1]
    elif kind=='tee':
        for key in ('left','right','branch'): positive(geometry[key],key)
        branch_axis=unit(project.point(old['branch'])-project.point(old['center']))
        center=start+geometry['left']*axis
        updates.update({target['center']:center,target['end']:center+geometry['right']*axis,
                        target['branch']:center+geometry['branch']*branch_axis})
    else:
        length=geometry['length']; positive(length,'component length')
        offset=np.zeros(3)
        if kind=='reducer':
            section=project.data.get('section',{})|target.get('section',{})
            end_section=section|target['end_section']
            profile=target.setdefault('profile',{})
            if profile.get('variant','concentric')=='eccentric':
                helper=np.array([0.,0.,1.]) if abs(axis[2])<.9 else np.array([0.,1.,0.])
                v=unit(helper-axis*np.dot(helper,axis)); w=np.cross(axis,v)
                angle=np.deg2rad(profile.get('offset_angle',0.))
                offset=(section['outer_diameter']-end_section['outer_diameter'])/2*(np.cos(angle)*v+np.sin(angle)*w)
            profile['offset_vector']=offset.tolist()
        updates[target['end']]=start+length*axis+offset
    # Translate each attached downstream connected region. A closed loop or
    # conflicting branch moves needs an explicit topology edit, not distortion.
    neighbours={n['id']:set() for n in project.data['nodes']}
    for c in project.data['components']:
        if c['id']==component_id: continue
        ids=[c[k] for k in ('start','end','center','branch') if k in c]
        for n in ids: neighbours[n].update(set(ids)-{n})
    shifts={}
    for node,point in updates.items():
        delta=point-project.point(node)
        if np.linalg.norm(delta)<1e-10: continue
        pending=[node]; region=set()
        while pending:
            n=pending.pop()
            if n in region: continue
            region.add(n); pending.extend(neighbours[n]-region)
        if target['start'] in region: raise ValueError('尺寸修改涉及闭环，请先调整连接；未修改工程')
        for n in region:
            if n in shifts and not np.allclose(shifts[n],delta,atol=1e-9): raise ValueError('支路连接要求不同位移，请先调整拓扑')
            shifts[n]=delta
    for node in project.data['nodes']:
        if node['id'] in shifts: node['xyz']=(np.array(node['xyz'])+shifts[node['id']]).tolist()


def component_library(kind):
    import json
    from importlib.resources import files
    return [r for r in json.loads(files('simplepulse').joinpath('data','components.json').read_text(encoding='utf-8')) if r['kind']==kind]
