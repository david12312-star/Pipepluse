from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path

import numpy as np
import pytest
from numpy.testing import assert_allclose
from scipy.linalg import eigh

from simplepulse import Material, PipeSection, solve_modes
from simplepulse.assembly import assemble
from simplepulse.element import local_matrices
from simplepulse.geometry import arc_points
from simplepulse.io import model_from_dict
from simplepulse.model import DOFS
from simplepulse.project import Project, demo_project


def test_true_arc_radius_tangency_and_invalid_plane():
    points = arc_points([0, 0, 0], [1, 0, 0], [0, 0, 1], .4, 90, 90)
    assert_allclose(points[-1], [.4, .4, 0], atol=1e-15)
    assert_allclose(np.linalg.norm(points-[0, .4, 0], axis=1), .4, atol=1e-15)
    assert abs((points[1]-points[0])[1]/(points[1]-points[0])[0]) < .01
    with pytest.raises(ValueError, match="perpendicular"):
        arc_points([0, 0, 0], [1, 0, 0], [1, 1, 0], .4, 90, 20)


def test_tee_is_connected_and_has_six_rigid_modes():
    project = Project()
    tee = project.append_component("tee", 1, [1, 0, 0], branch_length=.5, branch_direction=[0, 1, 0])
    model = project.compile()
    paths = model.component_paths[tee["id"]]
    assert paths[0][-1] == paths[1][0] == paths[2][0] == tee["center"]
    result = solve_modes(model, 9, "sparse")
    assert result.total_rigid_modes == 6
    assert np.all(result.frequencies_hz[6:] > 0)


@pytest.mark.parametrize("kind, settings", [
    ("pipe", {}), ("elbow", {"normal": [0, 0, 1], "radius": .4, "angle": 90}),
    ("reducer", {"end_section": {"outer_diameter": .06, "thickness": .004}}),
    ("valve", {"mass": 12}), ("flange", {"mass": 3}),
    ("expansion_joint", {"mass": 5, "joint_stiffness": [1e6, 1e5, 1e5, 1e4, 1e4, 1e4]}),
])
def test_each_component_solvable_and_free_body_objective(kind, settings):
    project = Project()
    project.append_component(kind, 1, [1, 0, 0], **settings)
    model = project.compile()
    free = solve_modes(model, 9, "sparse")
    assert free.total_rigid_modes == 6
    project.set_support(1, DOFS)
    fixed = solve_modes(project.compile(), 6, "sparse")
    assert fixed.total_rigid_modes == 0
    assert np.all(fixed.frequencies_hz > 0)


def test_expansion_joint_exact_axial_frequency_and_rotation_invariance():
    stiffnesses = (1e6, 2e5, 2e5, 1e4, 3e4, 3e4)
    k, m = local_matrices(.4, Material(), PipeSection(), dry_line_mass=5/.4, joint_stiffness=stiffnesses)
    coords = np.array([[0, 0, 0], [.4, 0, 0]])
    rotation = np.array([.5, .6, .7])
    q = np.concatenate([np.r_[np.cross(rotation, xyz), rotation] for xyz in coords])
    assert_allclose(k @ q, 0, atol=1e-10)
    values = eigh(k, m, eigvals_only=True)
    assert np.count_nonzero(abs(values) < 1e-6) == 6
    project = Project()
    c = project.append_component("expansion_joint", 1, [.4, 0, 0], mass=5, joint_stiffness=list(stiffnesses))
    project.set_support(1, DOFS)
    project.set_support(c["end"], DOFS[1:])
    actual = solve_modes(project.compile(), 1).frequencies_hz[0]
    assert_allclose(actual, np.sqrt(3*stiffnesses[0]/5)/(2*np.pi))


@pytest.mark.parametrize("kind", ["valve", "flange", "expansion_joint"])
def test_special_component_mass_is_total_not_added_twice(kind):
    project = Project()
    parameters = dict(mass=13.)
    if kind == "expansion_joint":
        parameters["joint_stiffness"] = [1e6]*6
    project.append_component(kind, 1, [1.2, 0, 0], **parameters)
    assembly = assemble(project.compile())
    translation = np.tile([1, 0, 0, 0, 0, 0], len(assembly.node_ids))
    assert_allclose(translation @ assembly.mass @ translation, 13., rtol=1e-14)


def test_auto_shear_and_insulation_inertia():
    section, material = PipeSection(shear_factor="auto"), Material()
    ratio = section.inner_diameter/section.outer_diameter
    expected = 6*(1+.3)*(1+ratio**2)**2 / ((7+6*.3)*(1+ratio**2)**2+(20+12*.3)*ratio**2)
    assert_allclose(section.effective_shear_factor(.3), expected)
    project = Project()
    project.append_component("pipe", 1, [3, 0, 0])
    project.set_support(1, DOFS)
    dry = solve_modes(project.compile(), 2).frequencies_hz
    project.data["section"].update(insulation_thickness=.05, insulation_density=150)
    wet = solve_modes(project.compile(), 2).frequencies_hz
    assert np.all(wet < dry)


@pytest.mark.parametrize("kind", ["valve", "flange", "expansion_joint"])
def test_measured_component_rotational_inertia_overrides_estimate(kind):
    project = Project()
    settings = dict(mass=10, inertia=[.1, .3, .3])
    if kind == "expansion_joint":
        settings["joint_stiffness"] = [1e6]*6
    project.append_component(kind, 1, [.5, 0, 0], **settings)
    model = project.compile()
    assembly = assemble(model)
    for dof, exact in zip((3, 4, 5), (.1, .3, .3)):
        q = np.zeros(6*len(model.nodes))
        q[dof::6] = 1
        assert_allclose(q @ assembly.mass @ q, exact, rtol=1e-14)


def test_reducer_mass_midpoint_converges_to_exact_volume():
    # Constant wall thickness: annular area is linear in outside diameter.
    project = Project()
    project.data["section"].update(outer_diameter=.12, thickness=.004)
    project.append_component("reducer", 1, [1, 0, 0], end_section={"outer_diameter": .06, "thickness": .004})
    model = project.compile()
    masses = assemble(model).mass
    q = np.tile([1, 0, 0, 0, 0, 0], len(model.nodes))
    expected = Material().density*np.pi*.004*((.12+.06)/2-.004)
    assert_allclose(q @ masses @ q, expected, rtol=1e-14)
    diameters = [element.section.outer_diameter for element in model.elements]
    assert np.all(np.diff(diameters) < 0)


def test_flexibility_reduces_bending_frequency():
    project = Project()
    c = project.append_component("elbow", 1, [1, 0, 0], normal=[0, 0, 1], radius=.5, angle=90)
    project.set_support(1, DOFS)
    stiff = solve_modes(project.compile(), 2).frequencies_hz
    c["bending_flexibility"] = 4
    flexible = solve_modes(project.compile(), 2).frequencies_hz
    assert np.all(flexible < stiff)


def test_split_support_position_survives_refinement_and_roundtrip():
    project = Project()
    pipe = project.append_component("pipe", 1, [2, 0, 0])
    node = project.split_pipe(pipe["id"], .37)
    project.set_support(node, ["uz"], {"uy": 2e5})
    assert_allclose(project.point(node), [.74, 0, 0])
    loaded = Project.from_dict(json.loads(json.dumps(project.data)))
    for c in loaded.data["components"]:
        c["mesh_size"] = .025
    model = loaded.compile()
    assert_allclose(model.nodes[node], [.74, 0, 0])
    assert (node, 2) in model.constraints
    assert model.springs[node, 1] == 2e5
    assert solve_modes(model, 10).total_rigid_modes == 4


def test_legacy_conversion_preserves_frequencies():
    path = Path(__file__).resolve().parents[1]/"examples/spatial_pipe.json"
    data = json.loads(path.read_text())
    original, settings = model_from_dict(data)
    new = Project.from_dict(data).compile()
    assert_allclose(solve_modes(new, **settings).frequencies_hz, solve_modes(original, **settings).frequencies_hz, rtol=1e-7)


def test_complex_demo_roundtrip_and_refinement():
    project = demo_project()
    model, settings = model_from_dict(project.data)
    result = solve_modes(model, **settings)
    assert result.total_rigid_modes == 0
    first = result.frequencies_hz[:6]
    for c in project.data["components"]:
        c["mesh_size"] = .05
        if c["type"] == "elbow":
            c["divisions"] = 36
    refined = solve_modes(project.compile(), 6).frequencies_hz
    assert_allclose(refined, first, rtol=.01)


def test_invalid_components_and_failed_compile_do_not_touch_source():
    project = demo_project()
    snapshot = deepcopy(project.data)
    bad = Project(project.data)
    bad.data["components"][0]["typo"] = 3
    with pytest.raises(ValueError, match="unknown fields"):
        bad.compile()
    assert project.data == snapshot
    bad = Project(project.data)
    bad.data["components"][3]["radius"] = .1
    with pytest.raises(ValueError, match="endpoint"):
        bad.compile()
    bad = Project()
    bad.append_component("expansion_joint", 1, [.2, 0, 0], mass=5, joint_stiffness=[0]*6)
    with pytest.raises(ValueError, match="positive"):
        bad.compile()


def test_routing_tangent_endpoint_snap_and_duplicate_guard():
    project = Project()
    elbow = project.append_component("elbow", 1, [1, 0, 0], normal=[0, 0, 1], radius=.4, angle=90)
    assert_allclose(project.port_tangent(elbow["end"]), [0, 1, 0], atol=1e-15)
    target = project.add_point([.4, 1.4, 0])
    component = project.append_component("pipe", elbow["end"], [0, 1, 0])
    assert component["end"] == target
    with pytest.raises(ValueError, match="已有组件"):
        project.append_component("valve", elbow["end"], [0, 1, 0], mass=5)
    assert len(project.data["components"]) == 2
