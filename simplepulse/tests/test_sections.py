import json
import numpy as np
import pytest
from simplepulse.sections import section_catalog, validate_section_record
from simplepulse.project import Project
from simplepulse.coupled import vector_peak


def test_library_dimensions_and_sources():
    records = section_catalog()
    assert len(records) == 885
    assert {r['family'] for r in records} == {'碳钢管', '不锈钢管', '铜管', '塑料管'}
    for record in records:
        validate_section_record(record)
        assert record['outer_diameter'] > 2*record['thickness'] > 0
    steel = next(r for r in section_catalog(family='碳钢管', nominal='DN 50 / NPS 2') if r['series'] == 'Sch 40 STD')
    assert steel['outer_diameter'] == pytest.approx(2.375*.0254)
    assert steel['thickness'] == pytest.approx(.154*.0254)
    copper = next(r for r in records if r['id'] == 'copper_L_1_2')
    assert copper['outer_diameter'] == pytest.approx(.625*.0254)
    plastic = next(r for r in records if r['id'] == 'pe100_sdr11_32')
    assert plastic['thickness'] == .003
    records[0]['thickness'] = 0
    assert section_catalog()[0]['thickness'] > 0


def test_section_snapshot_preserves_custom_dimensions():
    p = Project()
    record = section_catalog(family='不锈钢管')[0]
    p.data['section_selection'] = record
    p.data['section'].update(outer_diameter=record['outer_diameter'], thickness=record['thickness']*.9)
    p.append_component('pipe', 1, [1,0,0])
    p.data['components'][0]['section_selection'] = record
    reopened = Project.from_dict(json.loads(json.dumps(p.data)))
    model = reopened.compile()
    assert model.elements[0].section.thickness == pytest.approx(record['thickness']*.9)
    assert reopened.data['section_selection'] == record
    p.data['section_selection'] = dict(record, thickness=-1)
    with pytest.raises(ValueError):
        p.compile()


def test_true_vector_peak_with_out_of_phase_components():
    # Circular motion has constant radius 1, not sqrt(2).
    assert vector_peak(np.array([[1,1j,0]]))[0] == pytest.approx(1)
    assert vector_peak(np.array([[1,1,0]]))[0] == pytest.approx(np.sqrt(2))
    rng = np.random.default_rng(123)
    z = rng.normal(size=(10,3))+1j*rng.normal(size=(10,3))
    theta = np.linspace(0,2*np.pi,10001)
    sampled = np.max(np.linalg.norm(np.real(z[:,:,None]*np.exp(1j*theta)), axis=1),axis=1)
    np.testing.assert_allclose(vector_peak(z),sampled,rtol=1e-6)
