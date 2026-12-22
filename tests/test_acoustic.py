"""Analytical wave solutions and conservation checks for the pressure FEM."""

import ast
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from simplepulse.acoustic import (assemble_acoustic, elementary_matrices, solve_acoustic_modes,
    solve_acoustic_harmonic, save_acoustic_results, solve_acoustic)
from simplepulse.io import load_model
from simplepulse.project import Project


def duct(boundaries=(), divisions=100, length=2.):
    project = Project()
    project.data["fluid_density"] = 1.2041
    project.data["acoustic"] = dict(speed_of_sound=343., boundaries=list(boundaries))
    project.append_component("pipe", 1, [length, 0, 0], divisions=divisions)
    return project


@pytest.mark.parametrize("ends,expected", [
    ([dict(node=1, type="open"), dict(node=2, type="open")], np.arange(1, 5)*343/4),
    ([dict(node=1, type="open")], np.arange(1, 8, 2)*343/8),
    ([], np.arange(4)*343/4),
])
def test_duct_analytical_modes(ends, expected):
    model = duct(ends).compile()
    result = solve_acoustic_modes(model, 4)
    np.testing.assert_allclose(result.frequencies_hz, expected, atol=1e-8, rtol=7e-4)
    assembly = assemble_acoustic(model)
    np.testing.assert_allclose(result.pressures.T @ assembly.mass @ result.pressures, np.eye(4), atol=1e-12)
    assert max(result.relative_residuals) < 1e-8
    for end in ends:
        assert np.all(result.pressures[result.node_ids.index(end["node"])] == 0)
    if not ends:
        assert result.zero_modes.tolist() == [True, False, False, False]
        np.testing.assert_allclose(result.pressures[:, 0], result.pressures[0, 0], rtol=1e-9)


def test_modal_density_independence_and_sound_speed_scaling():
    project = duct([dict(node=1, type="open")])
    first = solve_acoustic_modes(project.compile(), 3)
    project.data["fluid_density"] *= 800
    project.set_support(1, ["ux", "uy", "uz", "rx", "ry", "rz"], {"ux": 1e12})
    second = solve_acoustic_modes(project.compile(), 3)
    np.testing.assert_allclose(first.frequencies_hz, second.frequencies_hz, rtol=1e-9)
    project.data["acoustic"]["speed_of_sound"] *= 2
    third = solve_acoustic_modes(project.compile(), 3)
    np.testing.assert_allclose(third.frequencies_hz, 2*first.frequencies_hz, rtol=1e-9)


def test_mesh_converges_and_sparse_agrees():
    error = []
    for divisions in (10, 20, 40):
        result = solve_acoustic_modes(duct([dict(node=1, type="open")], divisions).compile(), 1)
        error.append(abs(result.frequencies_hz[0]-343/8))
    assert error[0]/error[1] > 3.9 and error[1]/error[2] > 3.9
    model = duct(divisions=650).compile()
    dense = solve_acoustic_modes(model, 5, "dense")
    sparse = solve_acoustic_modes(model, 5, "sparse")
    np.testing.assert_allclose(dense.frequencies_hz, sparse.frequencies_hz, rtol=2e-8, atol=1e-8)


@pytest.mark.parametrize("kind,value", [("pressure", 2+3j), ("volume_velocity", .001+.002j)])
def test_matched_duct_amplitude_phase_and_volume_velocity_sign(kind, value):
    project = duct([dict(node=1, type=kind, real=value.real, imag=value.imag), dict(node=2, type="matched")])
    model = project.compile()
    result = solve_acoustic_harmonic(model, [25., 75., 125.])
    z = model.elements[0].fluid_density*343/model.elements[0].section.fluid_area
    inlet = value if kind == "pressure" else value*z
    x = np.array([model.nodes[n][0] for n in result.node_ids])
    exact = inlet*np.exp(-2j*np.pi*x[:, None]*result.frequencies_hz/343)
    np.testing.assert_allclose(result.pressures, exact, rtol=.001)
    assert max(result.relative_residuals) < 1e-12


def test_complex_terminal_impedance_analytic_transfer():
    project = duct([dict(node=1, type="pressure", real=1), dict(node=2, type="impedance", real=50000, imag=20000)])
    model = project.compile()
    result = solve_acoustic_harmonic(model, [20., 40., 60.])
    zc = model.elements[0].fluid_density*343/model.elements[0].section.fluid_area
    kl = 2*np.pi*result.frequencies_hz*2/343
    exact = 1/(np.cos(kl)+1j*zc/(50000+20000j)*np.sin(kl))
    np.testing.assert_allclose(result.pressures[result.node_ids.index(2)], exact, rtol=.001)


def test_tee_pressure_continuity_flux_balance_and_shared_node():
    project = Project()
    project.data["fluid_density"] = 1.2041
    tee = project.append_component("tee", 1, [2, 0, 0], branch_length=1., mesh_size=.025)
    project.data["acoustic"] = dict(speed_of_sound=343., boundaries=[dict(node=1, type="volume_velocity", real=.001),
            dict(node=tee["end"], type="matched"), dict(node=tee["branch"], type="matched")])
    model = project.compile()
    assembly = assemble_acoustic(model)
    result = solve_acoustic_harmonic(model, [10.])
    center = result.node_ids.index(tee["center"])
    omega = 20*np.pi
    flux = (assembly.stiffness-omega**2*assembly.mass) @ result.pressures[:, 0]/(1j*omega)
    assert abs(flux[center]) < 1e-12
    np.testing.assert_allclose(result.pressures[result.node_ids.index(tee["end"])],
                               result.pressures[result.node_ids.index(tee["branch"])], rtol=1e-10)
    assert sum(tee["center"] in chain for chain in model.component_paths[tee["id"]]) == 3


def test_disconnected_closed_regions_have_separate_constant_modes():
    project = duct(divisions=10)
    node = project.add_point([0, 2, 0])
    project.append_component("pipe", node, [3, 0, 0], divisions=15)
    result = solve_acoustic_modes(project.compile(), 4)
    assert result.zero_modes.tolist() == [True, True, False, False]
    assert result.frequencies_hz[2] == pytest.approx(343/6, rel=.002)


@pytest.mark.parametrize("boundary", [dict(node=1, type="bad"), dict(node=1, type="impedance", real=-1),
    dict(node=1, type="impedance", real=0), dict(node=1, type="pressure", real=float("nan")),
    dict(node=999, type="open"), dict(node=1, type="closed", real=1)])
def test_invalid_acoustic_inputs_rejected(boundary):
    with pytest.raises(ValueError):
        duct([boundary]).compile()


def test_invalid_analysis_and_boundaries_are_not_silently_ignored():
    with pytest.raises(ValueError, match="多个"):
        duct([dict(node=1, type="open"), dict(node=1, type="pressure")]).compile()
    with pytest.raises(ValueError, match="阻抗"):
        solve_acoustic_modes(duct([dict(node=1, type="matched")]).compile())
    with pytest.raises(ValueError, match="非零"):
        solve_acoustic_harmonic(duct().compile(), [10.])
    project = duct()
    project.data["fluid_density"] = 0
    with pytest.raises(ValueError, match="密度"):
        solve_acoustic_modes(project.compile())
    with pytest.raises(ValueError):
        solve_acoustic(duct().compile(), modes=0)
    for frequencies in ([0.], [10., 5.], [10., 10.], [float("nan")]):
        with pytest.raises(ValueError):
            solve_acoustic_harmonic(duct().compile(), frequencies)
    project = duct()
    mid = project.split_pipe(1)
    project.data["acoustic"]["boundaries"] = [dict(node=mid, type="closed")]
    with pytest.raises(ValueError, match="末端"):
        solve_acoustic_modes(project.compile())


def test_persistence_deletion_and_complex_export(tmp_path):
    project = duct([dict(node=1, type="pressure", real=1, imag=2), dict(node=2, type="matched")])
    data = deepcopy(project.data)
    path = tmp_path/"project.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    model, _ = load_model(path)
    assert model.acoustic == data["acoustic"]
    result = solve_acoustic_harmonic(model, [20., 40.])
    save_acoustic_results(model, result, tmp_path)
    exported = json.loads((tmp_path/"acoustic_results.json").read_text(encoding="utf-8"))
    np.testing.assert_allclose(np.array(exported["pressures_real"])+1j*np.array(exported["pressures_imag"]), result.pressures)
    with np.load(tmp_path/"acoustic_results.npz") as loaded:
        np.testing.assert_array_equal(loaded["pressures"], result.pressures)
    project.delete_component(1)
    assert all(b["node"] in [n["id"] for n in project.data["nodes"]] for b in project.data["acoustic"]["boundaries"])
    project.compile()


def test_element_matrices_against_actual_openpulse_source():
    source = Path(__file__).resolve().parents[2]/"OpenPulse/pulse/model/elements/acoustic/fem_acoustic_element.py"
    if not source.exists():
        pytest.skip("adjacent OpenPulse reference source unavailable")
    tree = ast.parse(source.read_text(encoding="utf-8"))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "FEMAcousticElement")
    function = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "fem_elementary_matrices")
    context = dict(np=np, PerforatedPlateData=type("PerforatedPlateData", (), {}))
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"), context)
    for length, area, rho, c in ((.1, .008, 1.2041, 343.), (.025, .001, 1000., 1480.), (2., .2, 25., 420.)):
        mock = SimpleNamespace(length=length, area_fluid=area, fluid=SimpleNamespace(density=rho),
                               speed_of_sound_corrected=lambda: c,
                               element_attributes=SimpleNamespace(perforated_plate_data=None))
        expected = context["fem_elementary_matrices"](mock)
        actual = elementary_matrices(length, area, rho, c)
        for a, b in zip(actual, expected):
            np.testing.assert_allclose(a, b, rtol=1e-14)


@pytest.mark.parametrize("filename,kind", [("acoustic_open_closed.json", "modal"),
    ("acoustic_tee_harmonic.json", "harmonic"), ("acoustic_network_modal.json", "modal")])
def test_acoustic_examples_cli_and_plot(tmp_path, filename, kind):
    from simplepulse.cli import main
    path = Path(__file__).resolve().parents[1]/"examples"/filename
    assert main([str(path), "--analysis", f"acoustic-{kind}", "--plot", "1", "--output", str(tmp_path)]) == 0
    assert (tmp_path/"acoustic_plot.png").stat().st_size > 5000
    assert (tmp_path/"acoustic_pressures.csv").stat().st_size > 1000


def test_legacy_json_can_add_acoustic_settings_and_cli_rejects_bad_plot(tmp_path):
    from simplepulse.cli import main
    project = duct([dict(node=1, type="open")], divisions=10)
    data = deepcopy(project.data)
    data.pop("version")
    data["pipes"] = [dict(start=1, end=2, divisions=10)]
    data.pop("components")
    path = tmp_path/"legacy_acoustic.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    model, _ = load_model(path)
    assert solve_acoustic_modes(model, 1).frequencies_hz[0] == pytest.approx(343/8, rel=.002)
    for args in (["--plot", "0"], ["--modes", "0"]):
        with pytest.raises(SystemExit) as exc:
            main([str(path), "--analysis", "acoustic-modal", *args, "--output", str(tmp_path)])
        assert exc.value.code == 2
