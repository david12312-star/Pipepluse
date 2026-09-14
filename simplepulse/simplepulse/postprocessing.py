"""Complex harmonic reactions and ordinary pipe section stress recovery (SI).

Stress order follows OpenPulse's seven section components. These are signed
phasors at the element midpoint, not a von Mises stress or a fatigue assessment.
Shear components are section averages; hoop is the inner-wall Lame stress.
"""
import numpy as np
from scipy.sparse import diags
from .element import rotation_matrix

STRESS_LABELS = ('轴向正应力', '弯曲应力 My', '弯曲应力 Mz', '内壁环向应力',
                 '外壁扭转剪应力', '平均剪应力 Fy', '平均剪应力 Fz')


def damping_matrices(model, assembly, scope='elements'):
    k, m = assembly.stiffness, assembly.mass
    if scope == 'total':
        return k, m
    positions = {n:i for i,n in enumerate(assembly.node_ids)}
    matrices = []
    for matrix, additions in ((k, model.springs), (m, model.masses)):
        diagonal = np.zeros(matrix.shape[0])
        for (node, dof), value in additions.items():
            diagonal[6*positions[node]+dof] += value
        matrices.append(matrix-diags(diagonal))
    return tuple(matrices)


def dynamic_stiffness(assembly, damping_k, damping_m, omega, eta, alpha, beta):
    return (assembly.stiffness-omega**2*assembly.mass+
            1j*((eta+omega*beta)*damping_k+omega*alpha*damping_m)).tocsc()


def recover_stresses(model, result):
    count = len(model.elements)
    stresses = np.zeros((count, 7, len(result.frequencies_hz)), complex)
    valid = np.ones(count, bool)
    positions = {n:i for i,n in enumerate(result.node_ids)}
    special = set()
    for cid, component in model.component_data.items():
        if component['type'] in ('valve', 'expansion_joint', 'flange'):
            for path in model.component_paths[cid]:
                special.update(zip(path[:-1], path[1:]))
    for index, e in enumerate(model.elements):
        if (e.start, e.end) in special or e.joint_stiffness is not None:
            valid[index] = False
            continue
        a, b = positions[e.start], positions[e.end]
        length = np.linalg.norm(model.nodes[e.end]-model.nodes[e.start])
        u = rotation_matrix(model.nodes[e.start], model.nodes[e.end]) @ np.vstack(
            (result.displacements[a], result.displacements[b]))
        strain = (u[6:]-u[:6])/length
        s, material = e.section, e.material
        young, shear = material.young_modulus, material.shear_modulus
        pm = (result.pressures[a]+result.pressures[b])/2
        axial_pressure = pm*s.fluid_area/s.area
        stresses[index, 0] = young*strain[0]*e.stiffness_scale+2*material.poisson_ratio*axial_pressure
        stresses[index, 1:3] = young*s.outer_diameter/2*strain[4:6]*e.stiffness_scale/e.bending_flexibility
        # Lame inner-wall hoop stress for zero external dynamic pressure:
        # p*(ro^2+ri^2)/(ro^2-ri^2). 2*p*Ai/A alone is the OUTER wall.
        stresses[index, 3] = pm+2*axial_pressure
        stresses[index, 4] = shear*s.outer_diameter/2*strain[3]*e.stiffness_scale
        correction = shear*s.effective_shear_factor(material.poisson_ratio)*e.stiffness_scale
        stresses[index, 5] = correction*(strain[1]-(u[5]+u[11])/2)
        stresses[index, 6] = correction*(strain[2]+(u[4]+u[10])/2)
    return stresses, valid


def recover_response(model, result, assembly, damping_k, damping_m):
    """Reactions are forces exerted by supports ON the pipe, global axes."""
    u = result.displacements.reshape(-1, len(result.frequencies_hz))
    force = result.loads.reshape(u.shape)
    reaction = np.zeros_like(u)
    positions = {n:i for i,n in enumerate(result.node_ids)}
    fixed = [6*positions[n]+d for n,d in model.constraints]
    d = result.damping
    for j, f in enumerate(result.frequencies_hz):
        dynamic = dynamic_stiffness(assembly, damping_k, damping_m, 2*np.pi*f,
                                   d['loss_factor'], d['rayleigh_alpha'], d['rayleigh_beta'])
        imbalance = dynamic @ u[:,j]-force[:,j]
        reaction[fixed,j] = imbalance[fixed]
    result.reactions = reaction.reshape(result.displacements.shape)
    result.spring_reactions = np.zeros_like(result.reactions)
    for (node, dof), stiffness in model.springs.items():
        factor = np.ones(len(result.frequencies_hz), complex)
        if d['damping_scope'] == 'total':
            factor += 1j*(d['loss_factor']+2*np.pi*result.frequencies_hz*d['rayleigh_beta'])
        result.spring_reactions[positions[node],dof] = -stiffness*result.displacements[positions[node],dof]*factor
    result.stresses, result.stress_valid = recover_stresses(model, result)
    result.element_nodes = np.array([(e.start,e.end) for e in model.elements], dtype=int)


def deformation_scale(mode, factor, span, peak):
    if mode == 'actual':
        return 1.
    if mode == 'fixed':
        return factor
    return factor*.1*span/peak if peak > 0 else 0.
