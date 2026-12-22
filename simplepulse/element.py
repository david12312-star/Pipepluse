"""Centered circular Timoshenko element: one-point K, consistent two-point M.

The strain-energy and inertia formulation follows OpenPulse's pipe_1 approach;
offsets, section warping and prestress are intentionally outside this model.
"""

import numpy as np

from .model import Material, PipeSection, positive


def local_matrices(length: float, material: Material, section: PipeSection, fluid_density=0.0,
                   stiffness_scale=1.0, bending_flexibility=1.0, dry_line_mass=None, joint_stiffness=None,
                   dry_rotary_inertia=None):
    positive(length, "element length")
    positive(fluid_density, "fluid_density", True)
    positive(stiffness_scale, "stiffness_scale")
    positive(bending_flexibility, "bending_flexibility")
    e, g = material.young_modulus, material.shear_modulus
    a, i, j = section.area, section.inertia, section.polar_inertia
    # Strain order: axial, torsion, curvature_y, curvature_z, shear_xy, shear_xz.
    # gamma_xy = v' - rz, gamma_xz = w' + ry (right-hand rotations).
    strain = np.zeros((6, 12))
    for offset, derivative in ((0, -1 / length), (6, 1 / length)):
        for row, dof in enumerate((0, 3, 4, 5, 1, 2)):
            strain[row, offset + dof] = derivative
        strain[4, offset + 5] = -0.5
        strain[5, offset + 4] = 0.5
    shear = section.effective_shear_factor(material.poisson_ratio)
    constitutive = np.array([e*a, g*j, e*i/bending_flexibility, e*i/bending_flexibility, g*a*shear, g*a*shear])
    stiffness = stiffness_scale * length * (strain.T * constitutive) @ strain
    if joint_stiffness is not None:
        if len(joint_stiffness) != 6:
            raise ValueError("joint_stiffness needs six positive local stiffnesses")
        for value in joint_stiffness:
            positive(value, "joint stiffness")
        # Relative endpoint motion evaluated at the common midpoint. The shear
        # coupling makes a finite-length connector invariant to rigid rotation.
        relative = length * strain[[0, 4, 5, 1, 2, 3]]
        stiffness = (relative.T * np.asarray(joint_stiffness)) @ relative

    if dry_line_mass is not None:
        positive(dry_line_mass, "dry_line_mass")
    dry_mass = material.density*a if dry_line_mass is None else dry_line_mass
    line_mass = dry_mass + fluid_density * section.fluid_area + section.insulation_line_mass
    # Fluid contributes translational inertia only, as in OpenPulse adding_mass_effect.
    rotary = [dry_mass*j/a, dry_mass*i/a, dry_mass*i/a]
    if dry_rotary_inertia is not None:
        if len(dry_rotary_inertia) != 3:
            raise ValueError("dry_rotary_inertia requires three local inertias per unit length")
        for value in dry_rotary_inertia:
            positive(value, "rotational inertia per unit length")
        rotary = list(dry_rotary_inertia)
    inertia = np.diag([line_mass] * 3 + rotary)
    mass = length / 6 * np.block([[2*inertia, inertia], [inertia, 2*inertia]])
    return stiffness, mass


def rotation_matrix(start, end):
    delta = np.asarray(end, dtype=float) - np.asarray(start, dtype=float)
    length = np.linalg.norm(delta)
    positive(length, "element length")
    x = delta / length
    # Choose the least parallel axis, including vertical and nearly vertical pipes.
    reference = np.eye(3)[np.argmin(np.abs(x))]
    z = np.cross(x, reference)
    z /= np.linalg.norm(z)
    y = np.cross(z, x)
    return np.kron(np.eye(4), np.vstack([x, y, z]))


def global_matrices(start, end, material, section, fluid_density=0.0, **options):
    length = np.linalg.norm(np.asarray(end) - np.asarray(start))
    stiffness, mass = local_matrices(length, material, section, fluid_density, **options)
    rotation = rotation_matrix(start, end)
    return rotation.T @ stiffness @ rotation, rotation.T @ mass @ rotation
