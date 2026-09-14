"""Model data and straight-segment meshing, separate from numerical analysis."""

from dataclasses import dataclass, field
from numbers import Integral

import numpy as np

DOFS = ("ux", "uy", "uz", "rx", "ry", "rz")


def positive(value, name, allow_zero=False):
    if isinstance(value, bool) or not np.isfinite(value) or value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"{name} must be finite and {'nonnegative' if allow_zero else 'positive'}")


def integer(value, name, minimum=1):
    if isinstance(value, bool) or not isinstance(value, Integral) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


@dataclass(frozen=True)
class Material:
    young_modulus: float = 2.1e11
    density: float = 7850.0
    poisson_ratio: float = 0.3

    def __post_init__(self):
        positive(self.young_modulus, "young_modulus")
        positive(self.density, "density")
        if not np.isfinite(self.poisson_ratio) or not -1 < self.poisson_ratio < 0.5:
            raise ValueError("poisson_ratio must lie between -1 and 0.5")

    @property
    def shear_modulus(self):
        return self.young_modulus / (2 * (1 + self.poisson_ratio))


@dataclass(frozen=True)
class PipeSection:
    outer_diameter: float = 0.1143
    thickness: float = 0.006
    shear_factor: float | str = 0.5
    insulation_thickness: float = 0.0
    insulation_density: float = 0.0

    def __post_init__(self):
        positive(self.outer_diameter, "outer_diameter")
        positive(self.thickness, "thickness")
        if 2 * self.thickness >= self.outer_diameter:
            raise ValueError("thickness must be less than outer_diameter / 2")
        if self.shear_factor != "auto":
            positive(self.shear_factor, "shear_factor")
            if self.shear_factor > 1:
                raise ValueError("shear_factor must be <= 1")
        positive(self.insulation_thickness, "insulation_thickness", True)
        positive(self.insulation_density, "insulation_density", True)

    def effective_shear_factor(self, poisson):
        if self.shear_factor != "auto":
            return self.shear_factor
        # Circular annulus expression used by OpenPulse's circular beam section.
        ratio2 = (self.inner_diameter / self.outer_diameter)**2
        square = (1 + ratio2)**2
        return 6*(1 + poisson)*square / ((7 + 6*poisson)*square + (20 + 12*poisson)*ratio2)

    @property
    def insulation_line_mass(self):
        return np.pi*self.insulation_thickness*(self.outer_diameter+self.insulation_thickness)*self.insulation_density

    @property
    def inner_diameter(self):
        return self.outer_diameter - 2 * self.thickness

    @property
    def area(self):
        return np.pi * self.thickness * (self.outer_diameter - self.thickness)

    @property
    def fluid_area(self):
        return np.pi * self.inner_diameter**2 / 4

    @property
    def inertia(self):
        return self.area * (self.outer_diameter**2 + self.inner_diameter**2) / 16

    @property
    def polar_inertia(self):
        return 2 * self.inertia


@dataclass(frozen=True)
class Element:
    start: int
    end: int
    material: Material
    section: PipeSection
    fluid_density: float = 0.0
    stiffness_scale: float = 1.0
    bending_flexibility: float = 1.0
    dry_line_mass: float | None = None
    joint_stiffness: tuple | None = None
    dry_rotary_inertia: tuple | None = None  # Local Jx, Jy, Jz per unit length.
    fluid_speed_of_sound: float | None = None  # Override global acoustic speed for this element.


@dataclass
class Model:
    nodes: dict[int, np.ndarray] = field(default_factory=dict)
    elements: list[Element] = field(default_factory=list)
    constraints: set[tuple[int, int]] = field(default_factory=set)
    springs: dict[tuple[int, int], float] = field(default_factory=dict)
    masses: dict[tuple[int, int], float] = field(default_factory=dict)
    name: str = "Pipe model"
    component_paths: dict = field(default_factory=dict)
    component_data: dict = field(default_factory=dict)
    diagnostics: list[str] = field(default_factory=list)
    acoustic: dict = field(default_factory=dict)
    material_selections: dict = field(default_factory=dict)

    def add_node(self, node_id, xyz):
        integer(node_id, "node ID", 0)
        if node_id in self.nodes:
            raise ValueError(f"duplicate node ID: {node_id}")
        point = np.asarray(xyz, dtype=float)
        if point.shape != (3,) or not np.all(np.isfinite(point)):
            raise ValueError("node coordinates must be three finite numbers")
        self.nodes[node_id] = point.copy()
        return node_id

    def _node(self, node_id):
        integer(node_id, "node ID", 0)
        if node_id not in self.nodes:
            raise ValueError(f"unknown node ID: {node_id}")

    def add_pipe(self, start, end, material=None, section=None, divisions=1, fluid_density=0.0, fluid_speed_of_sound=None):
        """Subdivide a segment. Shared endpoint IDs make rigid pipe junctions."""
        self._node(start)
        self._node(end)
        integer(divisions, "divisions")
        positive(fluid_density, "fluid_density", True)
        if fluid_speed_of_sound is not None:
            positive(fluid_speed_of_sound, "fluid_speed_of_sound")
        material = material if material is not None else Material()
        section = section if section is not None else PipeSection()
        if not isinstance(material, Material) or not isinstance(section, PipeSection):
            raise ValueError("material and section must be Material and PipeSection objects")
        a, b = self.nodes[start], self.nodes[end]
        if np.linalg.norm(b - a) <= 1e-12:
            raise ValueError("pipe segment has zero or negligible length")
        chain = [start]
        next_id = max(self.nodes) + 1
        for i in range(1, divisions):
            chain.append(self.add_node(next_id, a + (b - a) * i / divisions))
            next_id += 1
        chain.append(end)
        for first, last in zip(chain[:-1], chain[1:]):
            self.elements.append(Element(first, last, material, section, fluid_density, fluid_speed_of_sound=fluid_speed_of_sound))
        return chain

    def _dof(self, node, dof):
        self._node(node)
        if dof not in DOFS:
            raise ValueError(f"unknown DOF {dof!r}; use {DOFS}")
        return node, DOFS.index(dof)

    def fix(self, node, dofs=DOFS):
        if isinstance(dofs, str):
            dofs = [dofs]
        for dof in dofs:
            self.constraints.add(self._dof(node, dof))

    def add_spring(self, node, **stiffness):
        """Ground springs in global axes; N/m or N m/rad. Calls are additive."""
        for dof, value in stiffness.items():
            key = self._dof(node, dof)
            positive(value, "spring stiffness", True)
            self.springs[key] = self.springs.get(key, 0) + value

    def add_mass(self, node, **mass):
        """Diagonal nodal masses (kg) / rotational inertias (kg m^2), additive."""
        for dof, value in mass.items():
            key = self._dof(node, dof)
            positive(value, "nodal mass/inertia", True)
            self.masses[key] = self.masses.get(key, 0) + value
