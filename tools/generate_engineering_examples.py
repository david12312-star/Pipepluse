"""Generate and verify representative engineering scenarios, not field datasets.

Run from the simplepulse directory: python tools/generate_engineering_examples.py
"""
from pathlib import Path
import sys
import json
import csv
from copy import deepcopy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from simplepulse.project import Project
from simplepulse.materials import get_record
from simplepulse.coupled import solve_coupled, vector_peak
from simplepulse.solver import solve_modes
from simplepulse.acoustic import effective_sound_speed

DEST = ROOT/'examples'/'engineering'


def base(name, fluid='water_20', material='carbon_steel', diameter=.1143, thickness=.00602, maximum=150):
    p = Project()
    solid, medium = get_record('solid',material), get_record('fluid',fluid)
    p.data.update(name=name, material=deepcopy(solid['properties']),
        fluid_density=medium['properties']['density'],
        material_selections=dict(solid=solid,fluid=medium))
    p.data['section'].update(outer_diameter=diameter,thickness=thickness)
    p.data['acoustic']=dict(speed_of_sound=medium['properties']['speed_of_sound'],boundaries=[],
        analysis=dict(kind='coupled',fmin=5.,fmax=float(maximum),points=151,
                      wave_method='fetm',wall_compliance=True,acoustic_loss_factor=.02,
                      loss_factor=.03,rayleigh_alpha=0.,rayleigh_beta=0.,damping_scope='elements',capped=True))
    return p


def line(p,start,delta,**kw):
    return p.append_component('pipe',start,delta,mesh_size=.12,**kw)['end']


def bend(p,start,tangent,normal,radius=.3):
    return p.append_component('elbow',start,tangent,normal=normal,radius=radius,angle=90,
                              bending_flexibility=1.,mesh_size=.08)['end']


def bounds(p,source,end,pressure=5000.):
    p.data['acoustic']['boundaries']=[dict(node=source,type='pressure',real=pressure,imag=0.),dict(node=end,type='matched')]


def scenarios():
    cases=[]
    p=base('01 泵出口双弯头管路 · 基准支撑')
    a=line(p,1,[1.5,0,0]); b=bend(p,a,[1,0,0],[0,0,1])
    c=line(p,b,[0,2.,0]); d=bend(p,c,[0,1,0],[1,0,0]); end=line(p,d,[0,0,1.5])
    p.set_support(1,['ux','uy','uz','rx','ry','rz'])
    p.set_support(end,[],{'ux':2e6,'uy':2e6,'uz':5e6})
    bounds(p,1,end)
    tags={1:'泵出口/固定接口',a:'水平段导向支撑候选点',c:'立管弯头前观察点',end:'下游弹性支撑/无反射终端'}
    cases.append(('01_pump_discharge.json',p,tags,'泵出口压力脉动引起空间双弯头管路受迫振动。','声压峰值 5 kPa 恒幅扫频；末端弹簧为假定设备接管柔度。','查看弯头附近位移、泵口反力和轴向/弯曲应力；与 02 对照。'))
    strengthened=Project(p.data); strengthened.data['name']='02 泵出口双弯头管路 · 增加导向支撑'
    strengthened.set_support(a,[],{'uy':5e6,'uz':5e6})
    cases.append(('02_pump_extra_support.json',strengthened,tags,'与 01 完全相同，仅增加水平段横向导向支撑。','新增支撑 uy、uz 刚度均为 5 MN/m，轴向自由；其他输入不变。','比较两例峰值位置和固定频率响应；支撑可能移动共振，不保证所有频点都降低。'))

    p=base('03 压缩空气总管 · 三通封闭支路',fluid='air_7bar',diameter=.0889,thickness=.00549,maximum=250)
    a=line(p,1,[2.,0,0])
    tee=p.append_component('tee',a,[.6,0,0],branch_direction=[0,1,0],branch_length=.4,
        branch_section=dict(outer_diameter=.0603,thickness=.00391),mesh_size=.10)
    end=line(p,tee['end'],[2.4,0,0])
    cap=line(p,tee['branch'],[0,1.4,0],section=dict(outer_diameter=.0603,thickness=.00391))
    p.set_support(1,['ux','uy','uz','rx','ry','rz'])
    p.set_support(end,[],{'uy':3e6,'uz':3e6})
    p.set_support(tee['center'],[],{'uz':3e6})
    p.data['acoustic']['boundaries']=[dict(node=1,type='volume_velocity',real=.001,imag=0),dict(node=end,type='matched'),dict(node=cap,type='closed')]
    cases.append(('03_air_header_dead_leg.json',p,{1:'压缩机等效流量脉动源',tee['center']:'三通中心',end:'总管无反射出口',cap:'封闭盲支路端'},
        '压缩空气总管上的封闭备用接管，观察支路声学共振。','流体库工况 20 °C、0.7 MPa 绝压；体积流量脉动峰值 0.001 m³/s，不是标况流量。',
        '查看盲支路端声压、三通附近结构响应；可将支路末端由 closed 改为 matched 对照反射影响。'))

    p=base('04 换热器循环热水接管 · 变径与阀门',fluid='water_60',material='ss304',diameter=.1683,thickness=.00711,maximum=180)
    p.data['section'].update(insulation_thickness=.04,insulation_density=120.)
    a=line(p,1,[1.5,0,0])
    small=dict(outer_diameter=.1143,thickness=.00602)
    reducer=p.append_component('reducer',a,[.45,0,0],end_section=small,mesh_size=.075)
    valve=p.append_component('valve',reducer['end'],[.3,0,0],section=small,mass=18.,inertia=[.04,.08,.08],stiffness_scale=10.,mesh_size=.1)
    b=line(p,valve['end'],[1.2,0,0],section=small)
    elbow=p.append_component('elbow',b,[1,0,0],normal=[0,0,1],radius=.3,angle=90,section=small,mesh_size=.08)
    end=line(p,elbow['end'],[0,1.5,0],section=small)
    p.set_support(1,['ux','uy','uz','rx','ry','rz'])
    p.set_support(valve['end'],[],{'uy':4e6,'uz':4e6})
    p.set_support(end,['ux','uy','uz','rx','ry','rz'])
    bounds(p,1,end,3000.)
    rho=p.data['fluid_density']; c0=p.data['acoustic']['speed_of_sound']
    p.data['acoustic']['boundaries'][-1]=dict(node=end,type='impedance',impedance_basis='specific',real=2*rho*c0,imag=.3*rho*c0)
    cases.append(('04_heat_exchanger_reducer.json',p,{1:'上游固定设备接口/压力源',a:'变径入口',valve['end']:'阀后支撑',end:'换热器固定接口/阻抗边界'},
        '带保温的热水管由大口径经变径与阀门接入换热器。','声压峰值 3 kPa；末端比声阻抗假定为 (2+0.3i)ρc0；阀门质量/惯量为演示输入，无真实设备阻抗曲线。',
        '观察变径前后声压、阀后支撑反力及普通管应力；阀体不显示管梁应力。温度只用于流体参考物性，未计算热膨胀。'))

    p=base('05 循环水泵柔性接管 · 膨胀节与锚固',maximum=120)
    a=line(p,1,[.6,0,0])
    joint=p.append_component('expansion_joint',a,[.25,0,0],mass=6.,inertia=[.012,.025,.025],
        joint_stiffness=[1.2e6,3e5,3e5,2e4,1e4,1e4],effective_area=.0105)
    anchor=line(p,joint['end'],[1.,0,0])
    b=bend(p,anchor,[1,0,0],[0,0,1]); end=line(p,b,[0,2.,0])
    p.set_support(1,['ux','uy','uz','rx','ry','rz'])
    p.set_support(anchor,['ux','uy','uz','rx','ry','rz'])
    p.set_support(end,[],{'ux':3e6,'uz':3e6})
    bounds(p,1,end,5000.)
    cases.append(('05_expansion_joint_anchors.json',p,{1:'泵接口固定点',a:'膨胀节入口',joint['end']:'膨胀节出口',anchor:'主锚固点',end:'滑动导向/声学出口'},
        '循环水泵出口设柔性接头，并配置主锚固点与下游导向。','膨胀节质量、六向刚度和 0.0105 m² 有效面积均为假定，不代表厂家产品；自由流体声速在膨胀节中不作壁柔性修正。',
        '观察膨胀节两端相对运动及主锚固反力；反力是动态增量，不含静压推力。膨胀节本体应力不适用。'))

    p=base('06 空间 U 形循环水回路 · 多支撑',diameter=.0603,thickness=.00391,maximum=160)
    a=line(p,1,[1.5,0,0]); b=bend(p,a,[1,0,0],[0,0,1],.2)
    c=line(p,b,[0,2.,0]); d=bend(p,c,[0,1,0],[0,0,1],.2)
    e=line(p,d,[-1.5,0,0]); f=bend(p,e,[-1,0,0],[0,1,0],.2)
    end=line(p,f,[0,0,1.2])
    p.set_support(1,['ux','uy','uz','rx','ry','rz'])
    p.set_support(a,[],{'uy':2e6,'uz':2e6})
    p.set_support(c,[],{'ux':2e6,'uz':2e6})
    p.set_support(end,['ux','uy','uz','rx','ry','rz'])
    bounds(p,1,end,2000.)
    p.data['acoustic']['boundaries'][-1]=dict(node=end,type='open')
    cases.append(('06_spatial_u_loop.json',p,{1:'上游固定接口/脉动源',a:'第一导向点',c:'第二导向点',end:'下游固定接口/理想压力释放端'},
        '小口径循环水管采用空间 U 形绕行，末端连接压力波动很小的大容积设备。','声压峰值 2 kPa；末端 p=0 是大容积设备的理想化动态边界，不表示静压为零。',
        '观察面内/面外位移分量、两端反力矩和三个弯头相邻直管的弯曲应力；不模拟热补偿过程。'))
    # Keep the support comparison on precisely the same discretization.
    for index in (0,1):
        filename,project,*details=cases[index]
        cases[index]=(filename,refined_project(project,project.compile()),*details)
    return cases


def refined_project(p, model):
    fine=Project(p.data)
    for component in fine.data['components']:
        if component['type']=='expansion_joint': continue
        paths=model.component_paths[component['id']]
        if component['type']=='elbow': component['divisions']=2*(len(paths[0])-1)
        else: component['mesh_size']=component.get('mesh_size',.1)/2
    return fine


def checked_case(p):
    for attempt in range(5):
        model=p.compile()
        result=solve_coupled(model)
        peak=vector_peak(result.displacements[:,:3]); i,j=np.unravel_index(np.argmax(peak),peak.shape)
        fine=refined_project(p,model)
        fine_result=solve_coupled(fine.compile(),[result.frequencies_hz[j]])
        nodes=[n['id'] for n in p.data['nodes']]
        coarse_values=result.displacements[[result.node_ids.index(n) for n in nodes],:3,j]
        fine_values=fine_result.displacements[[fine_result.node_ids.index(n) for n in nodes],:3,0]
        difference=float(np.linalg.norm(coarse_values-fine_values)/max(np.linalg.norm(fine_values),1e-30))
        if difference <= .05:
            return p,model,result,peak,i,j,difference
        print(f'Refining {p.data["name"]}: {difference:.2%}',flush=True)
        p=fine
    raise RuntimeError('Peak-frequency displacement field did not converge within five refinements')


def generate():
    DEST.mkdir(parents=True,exist_ok=True)
    cases=scenarios(); summaries=[]; curves=[]
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    overview=Figure(figsize=(14,10),layout='constrained'); FigureCanvasAgg(overview)
    response=Figure(figsize=(12,9),layout='constrained'); FigureCanvasAgg(response)
    texts=['# 工程场景算例集\n',
        '这 6 个 JSON 可直接在 PipePulse 中打开。它们是具有工程背景的构造算例，不是现场实测项目或规范验收算例。尺寸均明确给定，不以公称口径代替外径。材料/流体物性保存了现有离线库快照；没有重新获取或校核库中数据。\n',
        '## 打开与计算\n\n1. 软件中点击“打开”，选择本目录的 JSON。\n2. 进入“声固耦合”页，点击“计算声固耦合”。\n3. 选择频点和位移/速度/应力云图，点击“定位当前云图峰值”。\n4. 点击“支撑反力 / 管道应力频响”查看应力与设备接口动态载荷。\n5. 初始动画是自动放大；实际响应看 mm 数值。可切换“真实比例”或“固定倍率”。\n',
        '## 共同假设\n\n- 所有激励为复峰值，不是 RMS；每个频点分别施加同一幅值，不是同时包含全部频率的真实泵/压缩机频谱。\n- FETM 声学、管壁柔性声速修正、声学损耗因子 0.02、结构损耗因子 0.03；阻尼均为演示假设，不是拟合值。\n- 压力/温度只通过所选流体快照进入物性；没有平均流、静压预应力、重力挠度、热胀、双向耦合或水锤瞬态。\n- 弯头柔度系数取 1，未校核实际椭圆化柔度；应力是梁模型名义分量，无局部应力集中、疲劳或合规判定。\n- 阀门/膨胀节声学内部结构简化；端盖推力选项为整网统一假设。\n- 封闭端默认 Q=0，结构固定与声学开闭彼此独立。\n- 支撑反力方向是“支撑作用于管道”；设备承受的动态载荷符号相反。\n',
        '## 文件与用途\n\n| 文件 | 场景 |\n|---|---|']
    for filename,p,*_ in cases: texts.append(f'| [{filename}]({filename}) | {p.data["name"]} |')
    for index,(filename,p,tags,background,assumptions,observe) in enumerate(cases):
        p,model,result,peak,i,j,mesh_difference=checked_case(p)
        path=DEST/filename
        path.write_text(json.dumps(p.data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        model=Project.from_dict(json.loads(path.read_text(encoding='utf-8'))).compile()
        modes=solve_modes(model,modes=6,method='auto')
        row=dict(file=filename,nodes=len(model.nodes),elements=len(model.elements),frequency_points=len(result.frequencies_hz),
            max_displacement_mm=float(peak[i,j]*1000),peak_frequency_hz=float(result.frequencies_hz[j]),peak_node=int(result.node_ids[i]),
            max_pressure_pa=float(np.max(abs(result.pressures))),max_fixed_reaction_n=float(np.max(vector_peak(result.reactions[:,:3]))),
            acoustic_residual=float(np.max(result.relative_residuals)),structural_residual=float(np.max(result.structural_residuals)),
            refined_peak_field_difference=mesh_difference)
        summaries.append(row); curves.append(result)
        print(json.dumps(row,ensure_ascii=False),flush=True)
        ax=overview.add_subplot(2,3,index+1,projection='3d')
        for paths in model.component_paths.values():
            for chain in paths:
                xyz=np.array([model.nodes[n] for n in chain]); ax.plot(*xyz.T,color='#2475aa',linewidth=2)
        for node,label in tags.items():
            xyz=model.nodes[node]; ax.scatter(*xyz,color='#b64438',s=12); ax.text(*xyz,f'N{node}',fontsize=7)
        ax.set(title=f'Case {index+1:02d}',xlabel='X [m]',ylabel='Y [m]',zlabel='Z [m]')
        xyz=np.array(list(model.nodes.values())); ax.set_box_aspect(np.maximum(np.ptp(xyz,axis=0),.5),zoom=.8)
        ax.tick_params(labelsize=8)
        for axis in (ax.xaxis,ax.yaxis,ax.zaxis):
            from matplotlib.ticker import MaxNLocator
            axis.set_major_locator(MaxNLocator(3))
            axis.label.set_fontsize(9)
        if np.ptp(xyz[:,2]) < 1e-10:
            ax.set_zticks([0])
        ax=response.add_subplot(3,2,index+1)
        ax.plot(result.frequencies_hz,np.max(peak,axis=0)*1000)
        ax.scatter(result.frequencies_hz[j],peak[i,j]*1000,color='#b64438',s=15)
        ax.set(title=f'Case {index+1:02d} | peak {peak[i,j]*1000:.4g} mm @ {result.frequencies_hz[j]:.3g} Hz',xlabel='Frequency [Hz]',ylabel='Peak displacement [mm]'); ax.grid(alpha=.25)
        fluid=p.data['material_selections']['fluid']; solid=p.data['material_selections']['solid']; sec=p.data['section']; settings=p.data['acoustic']['analysis']
        texts.extend([f'\n## {p.data["name"]}\n',background+'\n',
            f'- 文件：`{filename}`\n- 管材：{solid["name"]}；流体：{fluid["name"]}。\n- 默认外径 × 壁厚：{sec["outer_diameter"]*1000:g} × {sec["thickness"]*1000:g} mm。\n- 扫频：{settings["fmin"]:g}–{settings["fmax"]:g} Hz，{settings["points"]} 点。\n- 输入假设：{assumptions}\n- 建议观察：{observe}\n',
            '| 节点 | 坐标 / m | 含义 |\n|---|---|---|'])
        for node,label in tags.items(): texts.append(f'| N{node} | '+', '.join(f'{v:.3f}' for v in model.nodes[node])+f' | {label} |')
        texts.extend([f'\n本次离散扫频最大位移 **{peak[i,j]*1000:.6g} mm**，位于 **N{result.node_ids[i]} / {result.frequencies_hz[j]:.6g} Hz**。最大声压 {row["max_pressure_pa"]:.6g} Pa。',
            '充液/充气结构前六阶频率（非双向耦合模态）：'+', '.join(f'{f:.4g}' for f in modes.frequencies_hz)+' Hz。',
            f'原网格峰值频点处，将单元长度约减半后，几何节点复位移场的相对差为 {mesh_difference:.2%}。此检查只覆盖一个频点，不能替代整段扫频和应力收敛。',
            '试算说明：'+'；'.join(result.warnings)])
    np.testing.assert_array_equal(curves[0].pressures,curves[1].pressures)
    texts.extend(['\n## 验证与解读\n',
        '全部文件已从磁盘重新读取、编译并完成耦合扫频和结构模态计算。01/02 声压场完全相同，验证仅修改结构支撑不会改变单向耦合声场。各项数值见 `validation.csv`；`response_overview.png` 是离散扫频包络，`geometry_overview.png` 是几何索引。',
        '网格对照仅验证原网格峰值频点的几何节点复位移；没有自动加密频率寻找连续峰值。若差值较大，应继续加密结构网格并围绕峰值细扫。算例结果不作为工程验收限值。',
        '\n命令行示例（在 simplepulse 目录执行）：\n\n```powershell\npython -m simplepulse examples/engineering/01_pump_discharge.json --analysis acoustic-coupled --plot 1 --output results/engineering/01_pump\n```'])
    (DEST/'README.md').write_text('\n'.join(texts)+'\n',encoding='utf-8')
    with (DEST/'validation.csv').open('w',newline='',encoding='utf-8-sig') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(summaries[0])); writer.writeheader(); writer.writerows(summaries)
    overview.savefig(DEST/'geometry_overview.png',dpi=160)
    response.savefig(DEST/'response_overview.png',dpi=160)
    import zipfile
    with zipfile.ZipFile(DEST.parent/'engineering_examples.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(DEST.iterdir()):
            if path.is_file(): archive.write(path,'engineering/'+path.name)


if __name__=='__main__':
    generate()
