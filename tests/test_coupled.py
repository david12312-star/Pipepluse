import ast
from pathlib import Path
from types import SimpleNamespace
import json

import numpy as np
import pytest

from simplepulse.project import Project
from simplepulse.coupled import solve_coupled, pressure_loads, save_coupled_results
from simplepulse.acoustic import solve_acoustic
from simplepulse.assembly import assemble


def pipe():
    p = Project()
    p.data['fluid_density'] = 1000.
    p.append_component('pipe', 1, [1., 0, 0], divisions=1)
    p.set_support(1, ['ux', 'uy', 'uz', 'rx', 'ry', 'rz'])
    p.set_support(2, ['uy', 'uz', 'rx', 'ry', 'rz'])
    p.data['acoustic'] = dict(speed_of_sound=1480., boundaries=[
        dict(node=1, type='pressure', real=1000., imag=500.),
        dict(node=2, type='pressure', real=1000., imag=500.)],
        analysis=dict(kind='coupled', loss_factor=.02, rayleigh_alpha=.3, rayleigh_beta=1e-5))
    return p


def test_coupled_exact_single_dof_dynamic_response_and_export(tmp_path):
    model = pipe().compile()
    result = solve_coupled(model, [1., 10., 100.])
    e = model.elements[0]
    k = e.material.young_modulus*e.section.area
    mass = (e.material.density*e.section.area+e.fluid_density*e.section.fluid_area)/3
    force = (1-2*e.material.poisson_ratio)*e.section.fluid_area*(1000+500j)
    w = 2*np.pi*result.frequencies_hz
    expected = force/(k*(1+.02j+1j*w*1e-5)+mass*(-w*w+1j*w*.3))
    np.testing.assert_allclose(result.displacements[1,0], expected, rtol=1e-12)
    assert np.count_nonzero(result.displacements[0]) == 0
    np.testing.assert_allclose(result.velocities, result.displacements*(1j*w))
    np.testing.assert_allclose(result.accelerations, -result.displacements*w*w)
    assert max(result.structural_residuals) < 1e-12
    save_coupled_results(model, result, tmp_path)
    data = np.load(tmp_path/'coupled_results.npz')
    np.testing.assert_array_equal(data['displacements'], result.displacements)
    assert json.loads((tmp_path/'coupled_results.json').read_text(encoding='utf-8'))['analysis'] == 'coupled_harmonic_one_way'
    assert (tmp_path/'coupled_response.csv').stat().st_size > 100


def test_low_frequency_limit_and_pressure_linearity():
    project = pipe()
    project.data['acoustic']['analysis'].update(loss_factor=0, rayleigh_alpha=0, rayleigh_beta=0)
    model = project.compile()
    first = solve_coupled(model, [.001])
    e = model.elements[0]
    expected = .4*e.section.fluid_area*(1000+500j)/(e.material.young_modulus*e.section.area)
    np.testing.assert_allclose(first.displacements[1,0,0], expected, rtol=1e-10)
    for boundary in project.data['acoustic']['boundaries']:
        boundary['real'] *= 3
        boundary['imag'] *= 3
    second = solve_coupled(project.compile(), [.001])
    np.testing.assert_allclose(second.displacements, 3*first.displacements, rtol=1e-12)
    project.data['acoustic']['analysis']['capped'] = False
    uncapped = solve_coupled(project.compile(), [.001])
    np.testing.assert_allclose(uncapped.displacements, -1.5*second.displacements, rtol=1e-12)


def test_pressure_load_matches_local_openpulse():
    path = Path(__file__).resolve().parents[2]/'OpenPulse/pulse/model/elements/structural_element.py'
    if not path.exists():
        pytest.skip('sibling OpenPulse unavailable')
    tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'force_vector_acoustic_gcs')
    namespace = dict(np=np, DOF_PER_ELEMENT=12)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), str(path), 'exec'), namespace)
    model = pipe().compile()
    acoustic = solve_acoustic(model, kind='harmonic', frequencies=[1., 2.])
    acoustic.pressures[1] *= (2+1j)
    e = model.elements[0]
    ref = SimpleNamespace(material=e.material, structural_element_type='pipe_1', element_rotation_matrix=np.eye(12),
        cross_section=SimpleNamespace(area=e.section.area, outer_diameter=e.section.outer_diameter, inner_diameter=e.section.inner_diameter, principal_axis=np.eye(12)),
        element_attributes=SimpleNamespace(capped_end=True, wall_formulation='thick_wall', force_offset=False))
    expected = namespace['force_vector_acoustic_gcs'](ref, acoustic.frequencies_hz, acoustic.pressures, 0.)
    np.testing.assert_allclose(pressure_loads(model, acoustic).reshape(12,2), expected, rtol=1e-12)


def test_bend_response_and_one_way_pressure_invariance():
    p = pipe()
    p.data['supports'] = p.data['supports'][:1]
    p.append_component('pipe', 2, [0., 1., 0.], divisions=8)
    p.data['acoustic']['boundaries'] = [dict(node=1, type='pressure', real=1000), dict(node=3, type='matched')]
    first = solve_coupled(p.compile(), [5., 10., 20.])
    assert np.max(abs(first.displacements[:,1])) > 0
    p.data['acoustic']['analysis']['loss_factor'] = .2
    second = solve_coupled(p.compile(), [5., 10., 20.])
    np.testing.assert_array_equal(first.pressures, second.pressures)
    assert np.max(abs(first.displacements-second.displacements)) > 0
    assert max(second.structural_residuals) < 1e-8


@pytest.mark.parametrize('key,value', [('loss_factor', -1), ('rayleigh_alpha', float('nan')), ('rayleigh_beta', -2), ('capped', 1)])
def test_invalid_coupling_settings(key, value):
    p = pipe()
    p.data['acoustic']['analysis'][key] = value
    with pytest.raises(ValueError):
        solve_coupled(p.compile(), [1.])
