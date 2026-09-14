"""Compare to the user's local OpenPulse implementation without loading its GUI.

Only the two pure matrix methods and quadrature helpers are compiled from AST.
The original source is read, never modified. Skipped if the sibling repo is absent.
"""

import ast
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from numpy.testing import assert_allclose

from simplepulse import Material, PipeSection
from simplepulse.element import local_matrices


def source_functions(path, names):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    nodes = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name in names]
    return ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[]))


@pytest.mark.parametrize("length, fluid_density, shear_factor", [(0.1, 0, 0.5), (2.3, 1000, 0.53), (10, 2.5, 0.6)])
def test_local_matrices_match_openpulse(length, fluid_density, shear_factor):
    root = Path(__file__).resolve().parents[2] / "OpenPulse/pulse/model/elements"
    if not (root / "pipe_structural_element.py").exists():
        pytest.skip("sibling OpenPulse source is unavailable")
    class Fluid:
        def __init__(self, density):
            self.density = density
    namespace = dict(np=np, DOF_PER_ELEMENT=12, DOF_PER_NODE_STRUCTURAL=6, Fluid=Fluid,
                     MatricesForStressesRecover=lambda *args: None)
    exec(compile(source_functions(root / "structural_element.py", {"gauss_quadrature", "shape_function"}), str(root), "exec"), namespace)
    exec(compile(source_functions(root / "pipe_structural_element.py", {"stiffness_matrix_pipes", "mass_matrix_pipes"}), str(root), "exec"), namespace)
    section, material = PipeSection(shear_factor=shear_factor), Material()
    reference_section = SimpleNamespace(area=section.area, second_moment_area_y=section.inertia,
        second_moment_area_z=section.inertia, polar_moment_area=section.polar_inertia,
        res_y=1/shear_factor, res_z=1/shear_factor, principal_axis=np.eye(12),
        area_insulation=0, insulation_density=0, area_fluid=section.fluid_area)
    reference = SimpleNamespace(length=length, material=SimpleNamespace(elasticity_modulus=material.young_modulus,
        mu_parameter=material.shear_modulus, density=material.density), cross_section=reference_section,
        structural_element_type="pipe_1", fluid=Fluid(fluid_density),
        element_attributes=SimpleNamespace(static_analysis_evaluated=False, adding_mass_effect=True))
    expected_k = namespace["stiffness_matrix_pipes"](reference)
    expected_m = namespace["mass_matrix_pipes"](reference)
    actual_k, actual_m = local_matrices(length, material, section, fluid_density)
    assert_allclose(actual_k, expected_k, rtol=1e-13, atol=1e-10)
    assert_allclose(actual_m, expected_m, rtol=1e-13, atol=1e-13)
