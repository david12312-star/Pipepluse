"""Exercise actual VTK picking through to the plotted complex response."""
import numpy as np
import pytest
from PySide6.QtCore import Qt, QPoint, QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog
from simplepulse.project import Project
from simplepulse.coupled import solve_coupled, vector_peak
from simplepulse.probes import node_probe, locate_probe, sample_probe
from simplepulse.studio.window import StudioWindow


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    project = Project()
    project.append_component('pipe', 1, [2., 0, 0], divisions=8)
    project.set_support(1, ['ux','uy','uz','rx','ry','rz'])
    project.data['fluid_density'] = 998.2
    project.data['acoustic'] = dict(speed_of_sound=1482., boundaries=[
        dict(node=1,type='pressure',real=1000,imag=300),dict(node=2,type='matched')],
        analysis=dict(kind='coupled',loss_factor=.02))
    w = StudioWindow(project=project)
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    w.show(); app.processEvents()
    w.solved(w.model, solve_coupled(w.model, [10.,30.,60.]))
    app.processEvents()
    try:
        yield w, app
    finally:
        dialog = getattr(w,'acoustic_plot_dialog',None)
        if dialog:
            try: dialog.close()
            except RuntimeError: pass
        w.properties_panel.cancel()
        w.dirty = False
        w.close(); app.processEvents()


def test_vtk_internal_node_click_opens_correct_curve_and_exports(window, monkeypatch, tmp_path):
    w, app = window
    w.tabs.setCurrentIndex(5)
    original_view = w.view_mode.currentIndex()
    w.acoustic.coupled_pick.click(); app.processEvents()
    assert w.viewer.probe_pick_enabled and w.viewer.mode == 'mesh'
    nodes = w.model.component_paths[1][0]
    n = nodes[len(nodes)//2]
    assert n not in {item['id'] for item in w.project.data['nodes']}
    assert ('mesh_node', n) in w.viewer.actors
    point = w.viewer.display_positions[n]
    renderer = w.viewer.renderer
    renderer.SetWorldPoint(*point, 1.); renderer.WorldToDisplay()
    x,y,_ = renderer.GetDisplayPoint()
    ratio = w.viewer.widget._getPixelRatio()
    position = QPoint(round(x/ratio), round(w.viewer.widget.height()-1-y/ratio))
    QTest.mouseClick(w.viewer.widget, Qt.MouseButton.LeftButton, pos=position)
    app.processEvents()
    assert w.acoustic.coupled_observation.currentData() == n
    assert not w.viewer.probe_pick_enabled
    assert w.view_mode.currentIndex() == original_view
    dialog = w.acoustic_plot_dialog
    assert dialog.isVisible() and not dialog.isModal()
    assert not hasattr(dialog,'pick')
    assert locate_probe(w.model,dialog.current_probe())[0] == n
    expected = abs(w.result.displacements[w.result.node_ids.index(n),0])*1000
    np.testing.assert_allclose(dialog.figure.axes[0].lines[0].get_ydata(),expected)
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *args: (str(tmp_path/'node.csv'),'CSV'))
    dialog.export()
    table=np.loadtxt(tmp_path/'node.csv',delimiter=',',skiprows=1,encoding='utf-8-sig')
    np.testing.assert_allclose(table[:,1],expected)
    assert not hasattr(dialog, 'component')
    assert not hasattr(dialog, 'fraction')
    assert not hasattr(dialog, 'add')


def test_cloud_values_units_stresses_and_pick_cancellation(window, tmp_path):
    w, app = window
    for field, values, scale in [(2,w.result.displacements[:,:3],1000),
                                (3,w.result.velocities[:,:3],1000),
                                (4,w.result.accelerations[:,:3],1000),
                                (6,w.result.displacements[:,3:],1000),
                                (7,(w.result.reactions+w.result.spring_reactions)[:,:3],1)]:
        w.acoustic.coupled_display.setCurrentIndex(field)
        expected=vector_peak(values[:,:,w.mode_index])*scale
        np.testing.assert_allclose([w.viewer.pressure_values[n] for n in w.result.node_ids],expected)
        assert w.viewer.scalar_bar is not None
    w.acoustic.coupled_display.setCurrentIndex(5)
    w.acoustic.stress_component.setCurrentIndex(3)
    assert 'Hoop inner' in w.viewer.scalar_bar.GetTitle()
    assert w.result_peak is not None
    w.viewer.save_image(tmp_path/'stress.png')
    assert (tmp_path/'stress.png').stat().st_size > 3000
    w.acoustic.coupled_pick.click()
    w.viewer.probe_cancelled.emit()
    assert not w.viewer.probe_pick_enabled
    assert not getattr(w,'acoustic_plot_dialog',None)


def test_node_probe_every_subdivision_and_complex_interpolation(window):
    w, _ = window
    for n in w.result.node_ids:
        probe=node_probe(w.model,n)
        assert locate_probe(w.model,probe)[0] == n
        np.testing.assert_allclose(sample_probe(w.model,w.result,probe),
                                   w.result.pressures[w.result.node_ids.index(n)])


def test_last_project_saved_only_on_accepted_close(window, tmp_path, monkeypatch):
    import json
    from simplepulse.studio.window import restore_last_project
    w, app = window
    settings = QSettings(str(tmp_path/'session.ini'), QSettings.Format.IniFormat)
    w.session_settings = settings
    path = tmp_path/'last.json'
    path.write_text(json.dumps(w.project.data),encoding='utf-8')
    w.path = path
    monkeypatch.setattr(w,'maybe_save',lambda: False)
    assert not w.close()
    assert settings.value('last_project') is None
    monkeypatch.setattr(w,'maybe_save',lambda: True)
    assert w.close()
    assert restore_last_project(settings) == (path,None)
    path.write_text('invalid',encoding='utf-8')
    assert restore_last_project(settings)[0] is None
    assert restore_last_project(settings)[1]
