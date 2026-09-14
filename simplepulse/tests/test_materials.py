from copy import deepcopy
import json

import numpy as np
import pytest

from simplepulse.materials import catalog, get_record, validate_selections
from simplepulse.project import Project
from simplepulse.acoustic import solve_acoustic_modes


def test_catalog_search_and_isolation():
    assert len(catalog('solid')) == 31
    assert len(catalog('fluid')) == 44
    assert {r['id'] for r in catalog('fluid', 'R134a')} == {'r134a_liquid', 'r134a_gas'}
    assert any(r['id'] == 'ss316l' for r in catalog('solid', '316L'))
    assert catalog('solid', 'no-such-material') == []
    first = get_record('fluid', 'water_20')
    first['properties']['density'] = 0
    assert get_record('fluid', 'water_20')['properties']['density'] > 990
    for kind in ('solid', 'fluid'):
        for record in catalog(kind):
            validate_selections({kind: record})
    assert get_record('fluid', 'meg30')['properties']['speed_of_sound'] is None
    assert get_record('fluid', 'natural_gas_example')['phase'] == '气体'


def test_material_snapshot_roundtrip_and_validation():
    project = Project()
    solid = get_record('solid', 'ss316l')
    fluid = get_record('fluid', 'water_20')
    project.data.update(material=deepcopy(solid['properties']), fluid_density=fluid['properties']['density'],
                        material_selections=dict(solid=solid, fluid=fluid))
    project.data['material']['young_modulus'] = 190e9
    project.append_component('pipe', 1, [1, 0, 0])
    reopened = Project.from_dict(json.loads(json.dumps(project.data)))
    assert reopened.data == project.data
    assert reopened.compile().material_selections['solid']['properties']['young_modulus'] == 200e9
    bad = deepcopy(solid)
    bad['source']['url'] = ''
    with pytest.raises(ValueError):
        validate_selections({'solid': bad})


def test_piecewise_sound_speed_matches_travel_time():
    project = Project()
    project.data.update(fluid_density=1.2, acoustic=dict(speed_of_sound=343., boundaries=[dict(node=1, type='open')]))
    project.append_component('pipe', 1, [1, 0, 0], divisions=80)
    project.append_component('pipe', 2, [1, 0, 0], divisions=80)
    project.data['components'][1].update(fluid_density=.6, fluid_speed_of_sound=686.)
    # Equal rho*c gives no impedance reflection at the interface.
    result = solve_acoustic_modes(project.compile(), 3)
    expected = np.array([1, 3, 5]) / (4*(1/343 + 1/686))
    np.testing.assert_allclose(result.frequencies_hz, expected, rtol=8e-4)


def test_incomplete_component_fluid_requires_sound_speed():
    project = Project()
    project.data['acoustic'] = dict(speed_of_sound=343., boundaries=[])
    project.append_component('pipe', 1, [1, 0, 0])
    record = get_record('fluid', 'meg30')
    project.data['components'][0].update(fluid_density=record['properties']['density'], material_selections=dict(fluid=record))
    with pytest.raises(ValueError, match='声速'):
        solve_acoustic_modes(project.compile(), 2)
    project.data['components'][0]['fluid_speed_of_sound'] = 1500.
    assert solve_acoustic_modes(project.compile(), 2).frequencies_hz[1] > 0
