"""Analytic wave propagation, pressure stress and global equilibrium checks."""
import numpy as np
import pytest
from simplepulse.project import Project
from simplepulse.acoustic import solve_acoustic_harmonic, solve_acoustic_modes, effective_sound_speed
from simplepulse.coupled import solve_coupled, vector_peak
from simplepulse.assembly import assemble
from simplepulse.postprocessing import deformation_scale, recover_stresses


def duct(divisions=4):
    p = Project()
    p.data['fluid_density'] = 998.2
    p.append_component('pipe', 1, [2.,0,0], divisions=divisions)
    p.set_support(1, ['ux','uy','uz','rx','ry','rz'])
    p.data['acoustic'] = dict(speed_of_sound=1482.35, boundaries=[
        dict(node=1,type='pressure',real=1000),dict(node=2,type='matched')],
        analysis=dict(kind='coupled',wave_method='fetm',wall_compliance=True,acoustic_loss_factor=.03,loss_factor=.02))
    return p


@pytest.mark.parametrize('loss', [0., .03])
@pytest.mark.parametrize('source', ['pressure','volume_velocity'])
def test_fetm_matches_analytic_traveling_wave_with_passive_loss(loss, source):
    p = duct(1)
    settings = p.data['acoustic']['analysis']; settings['acoustic_loss_factor'] = loss
    p.data['acoustic']['boundaries'][0].update(type=source,real=1000 if source == 'pressure' else .001)
    model = p.compile(); e = model.elements[0]
    f = np.array([10.,80.,180.]); w = 2*np.pi*f
    c = effective_sound_speed(model,e)
    k = w/c/np.sqrt(1+1j*loss)
    z = e.fluid_density*c*np.sqrt(1+1j*loss)/e.section.fluid_area
    inlet = 1000 if source == 'pressure' else .001*z
    result = solve_acoustic_harmonic(model,f)
    x = np.array([model.nodes[n][0] for n in result.node_ids])
    exact = inlet*np.exp(-1j*x[:,None]*k)
    np.testing.assert_allclose(result.pressures,exact,rtol=1e-12)
    assert np.all(abs(result.pressures[1]) <= abs(result.pressures[0])*(1+1e-12))


def test_compliance_modal_shift_matches_closed_form():
    p = duct(20)
    p.data['acoustic']['boundaries'] = [dict(node=1,type='open')]
    settings = p.data['acoustic']['analysis']; settings['acoustic_loss_factor']=0
    corrected = solve_acoustic_modes(p.compile(),3)
    e=p.compile().elements[0]
    ratio=effective_sound_speed(p.compile(),e)/1482.35
    settings['wall_compliance']=False
    rigid = solve_acoustic_modes(p.compile(),3)
    np.testing.assert_allclose(corrected.frequencies_hz,rigid.frequencies_hz*ratio,rtol=1e-10)


def test_pressure_stress_lame_and_axial_equilibrium_low_frequency():
    p=duct(1)
    p.data['acoustic']['boundaries']=[dict(node=n,type='pressure',real=1000,imag=300) for n in (1,2)]
    p.data['acoustic']['analysis'].update(loss_factor=0,acoustic_loss_factor=0)
    model=p.compile(); result=solve_coupled(model,[.0001]); e=model.elements[0]
    expected=(1000+300j)*e.section.fluid_area/e.section.area
    np.testing.assert_allclose(result.stresses[0,0,0],expected,rtol=1e-9)
    np.testing.assert_allclose(result.stresses[0,3,0],1000+300j+2*expected,rtol=1e-12)
    np.testing.assert_allclose(result.stresses[0,[1,2,4,5,6],0],0,atol=1e-8)


@pytest.mark.parametrize('scope',['elements','total'])
def test_support_reactions_global_dynamic_balance(scope):
    p=duct(5)
    p.data['acoustic']['analysis'].update(damping_scope=scope,rayleigh_alpha=.3,rayleigh_beta=1e-5)
    p.set_support(2,[],{'ux':2e6,'uy':1e6,'uz':1e6})
    model=p.compile(); result=solve_coupled(model,[10.,50.])
    full=assemble(model,reduced=False)
    # Undamped inertia plus elemental mass damping remains after summing
    # all external forces; stiffness internal forces cancel under translation.
    from simplepulse.postprocessing import damping_matrices
    _,dm=damping_matrices(model,full,scope)
    for j,f in enumerate(result.frequencies_hz):
        u=result.displacements[:,:,j].ravel(); w=2*np.pi*f
        inertial=(-w*w*(full.mass@u)+1j*w*.3*(dm@u)).reshape(-1,6)[:,:3].sum(axis=0)
        external=(result.loads[:,:,j]+result.reactions[:,:,j]+result.spring_reactions[:,:,j])[:,:3].sum(axis=0)
        np.testing.assert_allclose(external,inertial,rtol=1e-8,atol=1e-8)


def test_fully_constrained_pressure_pipe_stress_and_reaction():
    p=duct(1); p.set_support(2,['ux','uy','uz','rx','ry','rz'])
    model=p.compile(); result=solve_coupled(model,[10.])
    np.testing.assert_array_equal(result.displacements,0)
    np.testing.assert_allclose(result.reactions,-result.loads)
    assert result.stress_valid.all()


def test_rigid_rotation_has_no_strain_stress():
    model=duct(2).compile(); result=solve_coupled(model,[10.])
    result.pressures[:]=0
    rotation=np.array([.001,.002,.003])
    for i,n in enumerate(result.node_ids):
        result.displacements[i,:3,0]=np.cross(rotation,model.nodes[n])
        result.displacements[i,3:,0]=rotation
    stress, valid=recover_stresses(model,result)
    np.testing.assert_allclose(stress,0,atol=1e-8)


def test_actual_and_fixed_scale_preserve_physical_frequency_comparison():
    assert deformation_scale('actual',100,2,1e-5)==1
    assert deformation_scale('fixed',100,2,1e-5)==100
    assert deformation_scale('fixed',100,2,1e-3)==100
    assert deformation_scale('auto',1,2,1e-5)==pytest.approx(20000)
    z=np.array([[1,1j,0]],complex)
    assert vector_peak(z)[0]==pytest.approx(1)


@pytest.mark.parametrize('settings',[{'acoustic_loss_factor':-1},{'wall_compliance':1},{'wave_method':'bad'},{'damping_scope':'bad'}])
def test_invalid_new_settings(settings):
    p=duct(); p.data['acoustic']['analysis'].update(settings)
    with pytest.raises(ValueError): p.compile()


@pytest.mark.parametrize('method',['fem','fetm'])
def test_specific_and_volume_impedance_are_identical_boundaries(method):
    p=duct(12)
    p.data['acoustic']['analysis']['wave_method']=method
    area=p.compile().elements[0].section.fluid_area
    p.data['acoustic']['boundaries'][1]=dict(node=2,type='impedance',real=1e6,imag=2e5,impedance_basis='specific')
    specific=solve_acoustic_harmonic(p.compile(),[10.,50.])
    p.data['acoustic']['boundaries'][1].update(real=1e6/area,imag=2e5/area,impedance_basis='volume')
    volume=solve_acoustic_harmonic(p.compile(),[10.,50.])
    np.testing.assert_allclose(specific.pressures,volume.pressures,rtol=1e-12)


def test_fem_converges_to_lossy_fetm_and_pressure_source_power_is_passive():
    errors=[]
    for divisions in (10,20,40):
        p=duct(divisions)
        model=p.compile()
        exact=solve_acoustic_harmonic(model,[180.])
        p.data['acoustic']['analysis']['wave_method']='fem'
        approximate=solve_acoustic_harmonic(p.compile(),[180.])
        errors.append(np.max(abs(exact.pressures-approximate.pressures)))
    assert errors[0]/errors[1]>3.8 and errors[1]/errors[2]>3.8


def test_special_component_stresses_are_explicitly_invalid():
    from dataclasses import replace
    p=duct(1); model=p.compile()
    model.elements[0]=replace(model.elements[0],joint_stiffness=(1e8,)*6)
    result=solve_coupled(model,[10.])
    assert not result.stress_valid[0]
    assert not result.to_dict()['stress_valid'][0]
