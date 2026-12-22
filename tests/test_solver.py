import json
from pathlib import Path

import numpy as np
import pytest
from numpy.testing import assert_allclose
from scipy.linalg import eigh
from scipy.sparse.linalg import spsolve

from simplepulse import Material, Model, PipeSection, solve_modes
from simplepulse.assembly import assemble
from simplepulse.element import local_matrices, rotation_matrix
from simplepulse.io import load_model, model_from_dict, save_results


def straight(length=3.0, divisions=40, end=None, fluid=0):
    model = Model()
    model.add_node(10, [0, 0, 0])
    model.add_node(20, [length, 0, 0] if end is None else end)
    model.add_pipe(10, 20, divisions=divisions, fluid_density=fluid)
    return model


def test_cantilever_against_euler_bernoulli_slender_limit():
    model = straight(length=10, divisions=80)
    model.fix(10)
    result = solve_modes(model, modes=6)
    section, material = PipeSection(), Material()
    roots = np.array([1.8751040687, 4.6940911330, 7.8547574382])
    exact = roots**2/(2*np.pi*10**2)*np.sqrt(material.young_modulus*section.inertia/(material.density*section.area))
    assert_allclose(result.frequencies_hz, np.repeat(exact, 2), rtol=0.006)


def test_simply_supported_against_exact_timoshenko_dispersion():
    # Short beam: shear and rotary inertia matter. Restrict to one bending plane.
    length = 0.8
    model = straight(length=length, divisions=100)
    for node in model.nodes:
        model.fix(node, ["ux", "uz", "rx", "ry"])
    model.fix(10, "uy")
    model.fix(20, "uy")
    result = solve_modes(model, 3)
    section, material = PipeSection(), Material()
    shear = section.shear_factor*material.shear_modulus*section.area
    exact = []
    for mode in range(1, 4):
        q = mode*np.pi/length
        stiffness = np.array([[shear*q*q, -shear*q], [-shear*q, shear+material.young_modulus*section.inertia*q*q]])
        mass = np.diag([material.density*section.area, material.density*section.inertia])
        exact.append(np.sqrt(eigh(stiffness, mass, eigvals_only=True)[0])/(2*np.pi))
    assert_allclose(result.frequencies_hz, exact, rtol=0.001)


@pytest.mark.parametrize("dof, speed", [("ux", np.sqrt(2.1e11/7850)), ("rx", np.sqrt(2.1e11/2.6/7850))])
def test_axial_and_torsional_analytical_frequencies(dof, speed):
    model = straight(divisions=80)
    for node in model.nodes:
        model.fix(node, [name for name in ("ux", "uy", "uz", "rx", "ry", "rz") if name != dof])
    model.fix(10, dof)
    expected = np.array([1, 3, 5])*speed/(4*3)
    assert_allclose(solve_modes(model, 3).frequencies_hz, expected, rtol=0.0005)


def test_tip_compliance_converges_to_timoshenko_static_solution():
    material, section = Material(), PipeSection()
    exact = 3**3/(3*material.young_modulus*section.inertia) + 3/(section.shear_factor*material.shear_modulus*section.area)
    errors = []
    for divisions in (4, 8, 16):
        model = straight(divisions=divisions)
        model.fix(10)
        assembly = assemble(model)
        tip = 6*assembly.node_ids.index(20)+1
        tip_free = np.where(assembly.free_dofs == tip)[0][0]
        force = np.zeros(len(assembly.free_dofs))
        force[tip_free] = 1
        solution = spsolve(assembly.stiffness, force)
        errors.append(abs(solution[tip_free]/exact-1))
    assert errors[2] < errors[1] < errors[0]
    assert errors[-1] < 0.001


def test_coordinate_rotation_invariance_and_vertical_pipe():
    frequencies = []
    for endpoint in ([3, 0, 0], [0, 0, 3], [1, 2, 2], [1e-10, 0, 3]):
        model = straight(end=endpoint)
        model.fix(10)
        frequencies.append(solve_modes(model, 10).frequencies_hz)
    for frequency in frequencies[1:]:
        assert_allclose(frequency, frequencies[0], rtol=1e-7)
    rotation = rotation_matrix([0, 0, 0], [1, 2, 2])
    assert_allclose(rotation @ rotation.T, np.eye(12), atol=1e-15)


def test_local_matrices_have_six_rigid_modes_and_positive_mass():
    stiffness, mass = local_matrices(1.7, Material(), PipeSection())
    assert_allclose(stiffness, stiffness.T)
    assert_allclose(mass, mass.T)
    assert np.linalg.eigvalsh(mass).min() > 0
    eigenvalues = eigh(stiffness, mass, eigvals_only=True)
    assert np.count_nonzero(abs(eigenvalues) < 1e-5) == 6
    assert np.all(eigenvalues[6:] > 0)


def test_free_free_rigid_modes_and_mass_orthogonality():
    model = straight()
    result = solve_modes(model, 12)
    assert result.total_rigid_modes == 6
    assert_allclose(result.frequencies_hz[:6], 0, atol=0)
    assert np.all(result.frequencies_hz[6:] > 0)
    assembly = assemble(model)
    modes = result.mode_shapes.reshape(-1, 12)[assembly.free_dofs]
    assert_allclose(modes.T @ assembly.mass @ modes, np.eye(12), atol=1e-10)
    assert max(result.relative_residuals) < 1e-7


def test_partial_restraints_and_disconnected_components():
    model = straight(divisions=3)
    model.fix(10, ["ux", "uy", "uz"])
    assert solve_modes(model, 8).total_rigid_modes == 3
    model.add_node(100, [0, 4, 0])
    model.add_node(101, [3, 4, 0])
    model.add_pipe(100, 101, divisions=3)
    result = solve_modes(model, 12)
    assert result.total_rigid_modes == 9
    assert any("disconnected" in message for message in result.warnings)


def test_added_mass_lowers_and_spring_raises_first_frequency():
    model = straight()
    model.fix(10)
    dry = solve_modes(model, 2).frequencies_hz
    wet_model = straight(fluid=1000)
    wet_model.fix(10)
    assert np.all(solve_modes(wet_model, 2).frequencies_hz < dry)
    model.add_mass(20, uy=10, uz=10)
    loaded = solve_modes(model, 2).frequencies_hz
    assert np.all(loaded < dry)
    model.add_spring(20, uy=1e6, uz=1e6)
    assert np.all(solve_modes(model, 2).frequencies_hz > loaded)


def test_soft_supported_modes_not_classified_as_rigid():
    model = straight(divisions=8)
    # Six positive springs eliminate all rigid modes, even at very low frequency.
    model.add_spring(10, ux=1, uy=1, uz=1, rx=1, ry=1, rz=1)
    result = solve_modes(model, 8, method="sparse")
    assert result.total_rigid_modes == 0
    assert 0 < result.frequencies_hz[0] < 0.1
    # Independent rigid-pipe / support approximation for the six soft modes.
    assembly = assemble(model)
    basis = []
    for node in assembly.node_ids:
        x, y, z = model.nodes[node]
        basis.append(np.block([[np.eye(3), np.array([[0, z, -y], [-z, 0, x], [y, -x, 0]])],
                               [np.zeros((3, 3)), np.eye(3)]]))
    basis = np.vstack(basis)
    exact = np.sqrt(eigh(np.eye(6), basis.T @ assembly.mass @ basis, eigvals_only=True))/(2*np.pi)
    assert_allclose(result.frequencies_hz[:6], exact, rtol=1e-4)


def test_sparse_matches_dense_and_large_model_selects_sparse():
    model = straight(divisions=30)
    model.fix(10)
    assert_allclose(solve_modes(model, 12, "sparse").frequencies_hz,
                    solve_modes(model, 12, "dense").frequencies_hz, rtol=1e-7)
    large = straight(divisions=150)
    large.fix(10)
    result = solve_modes(large, 12)
    assert result.solver == "sparse"
    assert max(result.relative_residuals) < 1e-7


def test_sparse_free_free():
    result = solve_modes(straight(divisions=120), 10)
    assert result.solver == "sparse"
    assert result.total_rigid_modes == 6
    assert np.all(result.frequencies_hz[6:] > 0)


def test_constrained_dofs_reinserted_as_zero_and_small_system():
    model = straight(divisions=1)
    model.fix(10)
    model.fix(20, ["uy", "uz", "rx", "ry", "rz"])
    result = solve_modes(model, 12, "sparse")
    expected = np.sqrt(3*Material().young_modulus/Material().density)/(2*np.pi*3)
    assert_allclose(result.frequencies_hz, [expected])
    assert np.count_nonzero(result.mode_shapes) == 1
    assert result.warnings


@pytest.mark.parametrize("bad", [0, -1, 2.5, True])
def test_invalid_divisions(bad):
    with pytest.raises(ValueError):
        straight(divisions=bad)


@pytest.mark.parametrize("constructor, kwargs", [
    (Material, {"density": 0}), (Material, {"young_modulus": float("nan")}),
    (Material, {"poisson_ratio": 0.5}), (PipeSection, {"thickness": 0.1}),
    (PipeSection, {"outer_diameter": -1}), (PipeSection, {"shear_factor": 0}),
])
def test_invalid_properties(constructor, kwargs):
    with pytest.raises(ValueError):
        constructor(**kwargs)


def test_invalid_topology_and_boundary_conditions():
    model = straight(divisions=1)
    with pytest.raises(ValueError, match="duplicate"):
        model.add_node(10, [0, 0, 0])
    with pytest.raises(ValueError, match="unknown node"):
        model.fix(999)
    with pytest.raises(ValueError, match="unknown DOF"):
        model.fix(10, "x")
    with pytest.raises(ValueError):
        model.add_spring(20, uy=-1)
    with pytest.raises(ValueError, match="length"):
        model.add_pipe(10, 10)
    model.fix(10)
    model.fix(20)
    with pytest.raises(ValueError, match="all degrees"):
        solve_modes(model)
    model.add_node(999, [1, 1, 1])
    with pytest.raises(ValueError, match="isolated"):
        solve_modes(model)


def test_json_and_result_export(tmp_path):
    path = Path(__file__).resolve().parents[1] / "examples/spatial_pipe.json"
    model, settings = load_model(path)
    result = solve_modes(model, **settings)
    save_results(model, result, tmp_path)
    payload = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert payload["frequencies_hz"] == result.frequencies_hz.tolist()
    assert np.asarray(payload["mode_shapes"]).shape == (66, 6, 12)
    assert (tmp_path / "frequencies.csv").exists()
    with np.load(tmp_path / "modes.npz") as arrays:
        assert_allclose(arrays["mode_shapes"], result.mode_shapes)
    data = json.loads(path.read_text())
    data["typo"] = 1
    with pytest.raises(ValueError, match="unknown fields"):
        model_from_dict(data)


def test_headless_plot_and_cli(tmp_path):
    from simplepulse.cli import main
    path = Path(__file__).resolve().parents[1] / "examples/cantilever.json"
    assert main([str(path), "--modes", "2", "--plot", "1", "--output", str(tmp_path)]) == 0
    assert (tmp_path / "mode_01.png").stat().st_size > 1000
    with pytest.raises(SystemExit) as error:
        main([str(path), "--plot", "0"])
    assert error.value.code == 2
