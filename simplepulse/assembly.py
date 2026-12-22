"""Sparse COO assembly, nodal additions and exact elimination of fixed DOFs."""

from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix

from .element import global_matrices
from .model import Model


@dataclass
class Assembly:
    stiffness: csr_matrix
    mass: csr_matrix
    free_dofs: np.ndarray
    node_ids: tuple[int, ...]


def assemble(model: Model, reduced=True):
    if not model.nodes or not model.elements:
        raise ValueError("model must contain nodes and pipe elements")
    node_ids = tuple(sorted(model.nodes))
    positions = {node: i for i, node in enumerate(node_ids)}
    used = {n for element in model.elements for n in (element.start, element.end)}
    if used != set(node_ids):
        raise ValueError("model contains isolated nodes or elements with unknown endpoints")
    total = 6 * len(node_ids)
    row_parts, col_parts, stiffness_parts, mass_parts = [], [], [], []
    for element in model.elements:
        k, m = global_matrices(model.nodes[element.start], model.nodes[element.end],
                               element.material, element.section, element.fluid_density,
                               stiffness_scale=element.stiffness_scale, bending_flexibility=element.bending_flexibility,
                               dry_line_mass=element.dry_line_mass, joint_stiffness=element.joint_stiffness,
                               dry_rotary_inertia=element.dry_rotary_inertia)
        dofs = np.concatenate([6*positions[n] + np.arange(6) for n in (element.start, element.end)])
        row_parts.append(np.repeat(dofs, 12))
        col_parts.append(np.tile(dofs, 12))
        stiffness_parts.append(k.ravel())
        mass_parts.append(m.ravel())
    rows, cols = np.concatenate(row_parts), np.concatenate(col_parts)
    k = coo_matrix((np.concatenate(stiffness_parts), (rows, cols)), shape=(total, total)).tocsr()
    m = coo_matrix((np.concatenate(mass_parts), (rows, cols)), shape=(total, total)).tocsr()
    for matrix, additions in ((k, model.springs), (m, model.masses)):
        diagonal = np.zeros(total)
        for (node, dof), value in additions.items():
            diagonal[6*positions[node] + dof] += value
        matrix.setdiag(matrix.diagonal() + diagonal)
    fixed = [6*positions[node] + dof for node, dof in model.constraints]
    free = np.setdiff1d(np.arange(total), fixed)
    if free.size == 0 and reduced:
        raise ValueError("all degrees of freedom are constrained")
    if not reduced:
        return Assembly(k, m, free, node_ids)
    return Assembly(k[free][:, free].tocsr(), m[free][:, free].tocsr(), free, node_ids)


def rigid_mode_count(model: Model):
    """Count admissible rigid motions per connected component, using restraints.

    This avoids treating a physically soft elastic mode as rigid just because
    its frequency is below an arbitrary cutoff. All joints here are rigid.
    """
    neighbours = {n: set() for n in model.nodes}
    for element in model.elements:
        neighbours[element.start].add(element.end)
        neighbours[element.end].add(element.start)
    remaining = set(neighbours)
    count, components = 0, 0
    restraints = model.constraints | {key for key, value in model.springs.items() if value > 0}
    while remaining:
        pending = [remaining.pop()]
        nodes = []
        while pending:
            node = pending.pop()
            nodes.append(node)
            for other in neighbours[node] & remaining:
                remaining.remove(other)
                pending.append(other)
        center = np.mean([model.nodes[n] for n in nodes], axis=0)
        scale = max(np.linalg.norm(model.nodes[n] - center) for n in nodes)
        rows = []
        for node in nodes:
            x, y, z = (model.nodes[node] - center) / scale
            # u = translation + rotation cross radius.
            basis = np.block([[np.eye(3), np.array([[0, z, -y], [-z, 0, x], [y, -x, 0]])],
                              [np.zeros((3, 3)), np.eye(3)]])
            rows.extend(basis[dof] for dof in range(6) if (node, dof) in restraints)
        rank = int(np.linalg.matrix_rank(np.array(rows))) if rows else 0
        count += 6 - rank
        components += 1
    return count, components
