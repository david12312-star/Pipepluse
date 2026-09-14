"""Sequential acoustic pressure -> structural harmonic response, SI, exp(+iwt).

Thick-wall equivalent axial pressure loads follow the local OpenPulse
StructuralElement.force_vector_acoustic_gcs end-pressure formulation.
No structural motion feedback into the acoustic equations is included.
"""
from dataclasses import dataclass
import csv
import json
import warnings

import numpy as np
from scipy.sparse.linalg import MatrixRankWarning, spsolve

from .acoustic import AcousticResult, solve_acoustic_harmonic, save_acoustic_results
from .assembly import assemble
from .model import DOFS


def vector_peak(phasor, axis=1):
    """Exact maximum of |Re(z exp(i theta))| over a cycle (not RMS)."""
    squared = np.sum(abs(phasor)**2, axis=axis)
    rotating = abs(np.sum(phasor**2, axis=axis))
    return np.sqrt(np.maximum((squared+rotating)/2, 0.))


@dataclass
class CoupledResult(AcousticResult):
    displacements: np.ndarray  # node, six DOFs, frequency; m and rad
    loads: np.ndarray  # node, six DOFs, frequency; N and Nm
    structural_residuals: np.ndarray
    damping: dict
    reactions: np.ndarray | None = None
    spring_reactions: np.ndarray | None = None
    stresses: np.ndarray | None = None
    stress_valid: np.ndarray | None = None
    element_nodes: np.ndarray | None = None
    acoustic_settings: dict | None = None

    @property
    def velocities(self):
        return self.displacements*(2j*np.pi*self.frequencies_hz)

    @property
    def accelerations(self):
        return -self.displacements*(2*np.pi*self.frequencies_hz)**2

    def to_dict(self):
        payload = super().to_dict()
        payload.update(analysis='coupled_harmonic_one_way', damping=self.damping,
                       structural_residuals=self.structural_residuals.tolist(),
                       displacement_units=['m']*3+['rad']*3,
                       displacements_real=self.displacements.real.tolist(),
                       displacements_imag=self.displacements.imag.tolist(),
                       loads_real=self.loads.real.tolist(), loads_imag=self.loads.imag.tolist())
        from .postprocessing import STRESS_LABELS
        payload.update(stress_labels=list(STRESS_LABELS), stress_units='Pa',
                       acoustic_settings=self.acoustic_settings,
                       stress_location='element midpoint; components, not equivalent stress',
                       reaction_convention='supports on pipe; global N and Nm')
        for name in ('reactions', 'spring_reactions', 'stresses'):
            value = getattr(self, name)
            if value is not None:
                payload[name+'_real'] = value.real.tolist()
                payload[name+'_imag'] = value.imag.tolist()
        for name in ('stress_valid', 'element_nodes'):
            value = getattr(self, name)
            if value is not None:
                payload[name] = value.tolist()
        return payload


def pressure_loads(model, acoustic, capped=True):
    """Use each end's pressure, including Poisson axial contraction.

For ordinary pipe F_start = -(cap-2nu) Ai p_start t and
F_end = +(cap-2nu) Ai p_end t. Adjacent straight uniform sections cancel
at shared nodes; direction/area changes leave a resultant at bends/tees.
Special-component pressure area is approximated by its bore area, nu=0.
"""
    positions = {n: i for i, n in enumerate(acoustic.node_ids)}
    loads = np.zeros((len(positions), 6, len(acoustic.frequencies_hz)), complex)
    special_edges = set()
    effective_areas={}
    for cid, component in model.component_data.items():
        if component['type'] in ('valve', 'expansion_joint'):
            for path in model.component_paths[cid]:
                special_edges.update(zip(path[:-1], path[1:]))
                if component.get('effective_area') is not None:
                    for edge in zip(path[:-1],path[1:]): effective_areas[edge]=component['effective_area']
    for e in model.elements:
        tangent = model.nodes[e.end]-model.nodes[e.start]
        tangent = tangent/np.linalg.norm(tangent)
        nu = 0. if (e.start, e.end) in special_edges else e.material.poisson_ratio
        area_factor = (int(capped)-2*nu)*effective_areas.get((e.start,e.end),e.section.fluid_area)
        for node, sign in ((e.start, -1), (e.end, 1)):
            i = positions[node]
            loads[i, :3] += sign*area_factor*tangent[:, None]*acoustic.pressures[i]
    return loads


def solve_coupled(model, frequencies=None):
    settings = model.acoustic.get('analysis', {})
    from .acoustic import validate_config
    validate_config(model.acoustic, model.nodes)
    if frequencies is None:
        frequencies = np.linspace(settings.get('fmin', 1.), settings.get('fmax', 500.), settings.get('points', 201))
    acoustic = solve_acoustic_harmonic(model, frequencies)
    assembly = assemble(model, reduced=False)
    assert assembly.node_ids == acoustic.node_ids
    eta, alpha, beta = (settings.get(key, default) for key, default in
                        (('loss_factor', .02), ('rayleigh_alpha', 0.), ('rayleigh_beta', 0.)))
    loads = pressure_loads(model, acoustic, settings.get('capped', True))
    rhs = loads.reshape(-1, len(acoustic.frequencies_hz))[assembly.free_dofs]
    reduced_u = np.zeros_like(rhs)
    residuals = []
    from .postprocessing import damping_matrices, dynamic_stiffness, recover_response
    scope = settings.get('damping_scope', 'elements')
    damping_k, damping_m = damping_matrices(model, assembly, scope)
    for j, f in enumerate(acoustic.frequencies_hz):
        w = 2*np.pi*f
        dynamic = dynamic_stiffness(assembly, damping_k, damping_m, w, eta, alpha, beta)
        dynamic = dynamic[assembly.free_dofs][:, assembly.free_dofs]
        with warnings.catch_warnings():
            warnings.simplefilter('error', MatrixRankWarning)
            try:
                u = spsolve(dynamic, rhs[:, j])
            except (MatrixRankWarning, RuntimeError) as exc:
                raise ValueError(f'结构谐响应在 {f:g} Hz 求解失败；检查约束、阻尼与共振频率') from exc
        if not np.all(np.isfinite(u)):
            raise ValueError(f'结构谐响应在 {f:g} Hz 出现非有限位移')
        residual = np.linalg.norm(dynamic@u-rhs[:, j])/max(np.linalg.norm(dynamic@u)+np.linalg.norm(rhs[:, j]), np.finfo(float).tiny)
        if residual > 1e-6:
            raise ValueError(f'结构谐响应在 {f:g} Hz 残差过大')
        reduced_u[:, j] = u
        residuals.append(residual)
    full = np.zeros_like(loads).reshape(-1, len(acoustic.frequencies_hz))
    full[assembly.free_dofs] = reduced_u
    notes = [note.replace('未进行声固耦合。', '声场按刚壁独立求解。') for note in acoustic.warnings] + ['单向声固耦合：声压驱动结构，结构运动不反馈声场；位移为复峰值 m、转角为 rad。',
        '采用厚壁管轴向等效压力载荷；端盖效应是结构压力推力选项，独立于声学开口/封闭条件。',
        '弯头/三通采用中心线方向合力；未解析局部壳变形。阀门/膨胀节有效压力面积近似为流通面积。']
    result = CoupledResult('harmonic', acoustic.frequencies_hz, acoustic.pressures, acoustic.node_ids,
        acoustic.relative_residuals, acoustic.zero_modes, 'sequential '+acoustic.solver+'/structural FEM', notes,
        full.reshape(loads.shape), loads, np.asarray(residuals),
        dict(loss_factor=eta, rayleigh_alpha=alpha, rayleigh_beta=beta, capped=settings.get('capped', True), damping_scope=scope))
    recover_response(model, result, assembly, damping_k, damping_m)
    result.acoustic_settings = {key:settings.get(key, default) for key, default in
        [('wave_method','fem'),('wall_compliance',False),('acoustic_loss_factor',0.)]}
    result.warnings.append('应力为普通管梁中点的复应力分量，特殊元件不恢复；不含应力集中、局部壳变形、静压均值及疲劳评价。')
    span = max(np.max(np.ptp(np.array(list(model.nodes.values())), axis=0)), 1e-12)
    if np.max(vector_peak(result.displacements[:, :3])) > .01*span or np.max(abs(result.displacements[:,3:])) > .1:
        result.warnings.append('响应已较大：请核对激励、支撑、阻尼和共振；线性小变形假设需要复核。')
    return result


def save_coupled_results(model, result, directory):
    destination = save_acoustic_results(model, result, directory)
    (destination/'coupled_results.json').write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    np.savez_compressed(destination/'coupled_results.npz', frequencies_hz=result.frequencies_hz,
        node_ids=result.node_ids, pressures=result.pressures, displacements=result.displacements,
        velocities=result.velocities, accelerations=result.accelerations, loads=result.loads,
        structural_residuals=result.structural_residuals)
    np.savez_compressed(destination/'structural_postprocessing.npz', reactions=result.reactions,
        spring_reactions=result.spring_reactions, stresses=result.stresses,
        stress_valid=result.stress_valid, element_nodes=result.element_nodes,
        node_ids=result.node_ids, frequencies_hz=result.frequencies_hz)
    with (destination/'pipe_stresses.csv').open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.writer(stream)
        writer.writerow(['frequency_hz', 'element', 'start', 'end', 'valid', 'component', 'real_Pa', 'imag_Pa', 'peak_Pa'])
        from .postprocessing import STRESS_LABELS
        for e, nodes in enumerate(result.element_nodes):
            for j, f in enumerate(result.frequencies_hz):
                for d, label in enumerate(STRESS_LABELS):
                    z = result.stresses[e,d,j]
                    writer.writerow([f,e+1,*nodes,bool(result.stress_valid[e]),label,
                                     z.real if result.stress_valid[e] else '', z.imag if result.stress_valid[e] else '', abs(z) if result.stress_valid[e] else ''])
    with (destination/'support_reactions.csv').open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.writer(stream)
        writer.writerow(['frequency_hz','node','dof','kind','real','imag','unit','convention'])
        for kind, values, supports in [('fixed',result.reactions,model.constraints), ('spring',result.spring_reactions,model.springs)]:
            for node, d in sorted(supports):
                for j, f in enumerate(result.frequencies_hz):
                    z=values[result.node_ids.index(node),d,j]
                    writer.writerow([f,node,DOFS[d],kind,z.real,z.imag,'N' if d<3 else 'Nm','support on pipe'])
    with (destination/'coupled_response.csv').open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.writer(stream)
        writer.writerow(['frequency_hz', 'node', 'dof', 'displacement_real', 'displacement_imag',
                         'velocity_real', 'velocity_imag', 'acceleration_real', 'acceleration_imag'])
        velocity, acceleration = result.velocities, result.accelerations
        for j, f in enumerate(result.frequencies_hz):
            for i, node in enumerate(result.node_ids):
                for d, label in enumerate(DOFS):
                    u, v, a = result.displacements[i,d,j], velocity[i,d,j], acceleration[i,d,j]
                    writer.writerow([f, node, label, u.real, u.imag, v.real, v.imag, a.real, a.imag])
    return destination


def plot_coupled(result, node=None):
    from matplotlib.figure import Figure
    i = result.node_ids.index(node) if node is not None else int(np.argmax(np.max(abs(result.displacements[:, :3]), axis=(1,2))))
    figure = Figure(figsize=(9, 8), layout='constrained')
    for panel, (values, unit) in enumerate(((result.displacements, 'm'), (result.velocities, 'm/s'), (result.accelerations, 'm/s^2')), 1):
        ax = figure.add_subplot(3, 1, panel)
        for d, label in enumerate(('X', 'Y', 'Z')):
            ax.plot(result.frequencies_hz, abs(values[i,d]), label=label)
        ax.set(xlabel='Frequency [Hz]', ylabel=f'Peak [{unit}]', title=f'Node {result.node_ids[i]}')
        ax.legend(); ax.grid(alpha=.25)
    return figure
