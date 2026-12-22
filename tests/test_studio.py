"""Offscreen Qt/VTK workflow tests, including genuine rendered geometry."""

import json
import os
from pathlib import Path
import time

import numpy as np
import pytest

# Windows VTK requires a real HWND. Qt's offscreen platform returns a dummy
# handle, which can crash native OpenGL. Use native widgets, hidden on screen.
if os.name != "nt":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("vtk")
from PySide6.QtWidgets import QApplication, QFileDialog
from PySide6.QtCore import Qt

from simplepulse.project import Project, demo_project
from simplepulse.studio.viewer import swept_annulus
from simplepulse.studio.window import StudioWindow


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    yield application


def test_material_library_selection_and_parameter_edits(app, tmp_path):
    from simplepulse.materials import get_record
    from simplepulse.studio.material_picker import MaterialLibraryDialog
    from simplepulse.studio.forms import PropertiesDialog
    from PySide6.QtWidgets import QDialogButtonBox
    dialog = MaterialLibraryDialog('fluid')
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    dialog.show()
    dialog.search.setText('R134a')
    assert dialog.table.rowCount() == 2
    dialog.search.setText('no-such-material')
    assert dialog.record is None
    assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    dialog.search.clear()
    app.processEvents()
    assert dialog.grab().save(str(tmp_path/'material_library.png'))
    dialog.close()
    project = Project()
    project.data['acoustic'] = dict(speed_of_sound=343., boundaries=[])
    before = json.dumps(project.data, sort_keys=True)
    properties = PropertiesDialog(project)
    properties.material_picker.apply_record(get_record('solid', 'ss316l'))
    properties.fluid_picker.apply_record(get_record('fluid', 'water_20'))
    values = properties.values()
    assert values['material']['density'] == 8000
    assert values['acoustic']['speed_of_sound'] > 1400
    assert values['acoustic']['boundaries'] == []
    properties.young.setText('190e9')
    assert '已手动修改' in properties.material_picker.label.text()
    properties.fluid_picker.apply_record(get_record('fluid', 'meg30'))
    assert properties.fluid_speed.text() == ''
    with pytest.raises(ValueError, match='声速'):
        properties.values()
    properties.fluid_speed.setText('1500')
    assert properties.values()['acoustic']['speed_of_sound'] == 1500
    properties.reject()
    assert json.dumps(project.data, sort_keys=True) == before


def test_coupled_gui_solve_animate_export(app, tmp_path, monkeypatch):
    from simplepulse.coupled import CoupledResult
    project = Project()
    project.data['fluid_density'] = 1000.
    project.append_component('pipe', 1, [1, 0, 0], divisions=10)
    project.append_component('pipe', 2, [0, 1, 0], divisions=10)
    project.set_support(1, ['ux', 'uy', 'uz', 'rx', 'ry', 'rz'])
    project.data['acoustic'] = dict(speed_of_sound=1480., boundaries=[dict(node=1, type='pressure', real=1000), dict(node=3, type='matched')])
    window = StudioWindow(project=project)
    errors = []
    monkeypatch.setattr(window, 'error', lambda exc: errors.append(str(exc)))
    try:
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        window.show()
        app.processEvents()
        window.tabs.setCurrentIndex(5)
        assert window.acoustic.loss_factor.isEnabled()
        window.acoustic.coupled_fmin.setText('5')
        window.acoustic.coupled_fmax.setText('50')
        window.acoustic.coupled_points.setValue(10)
        window.acoustic.wave_method.setCurrentIndex(1)
        window.acoustic.wall_compliance.setChecked(True)
        window.acoustic.acoustic_loss.setText('0.02')
        window.acoustic.coupled_solve.click()
        deadline = time.monotonic()+20
        while window.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        assert not window.busy and not errors
        assert window.worker.wait(2000)
        assert isinstance(window.result, CoupledResult)
        from simplepulse.coupled import vector_peak
        assert window.table.columnCount() == 5
        assert 'mm/s' in window.table.horizontalHeaderItem(3).text()
        expected = np.max(vector_peak(window.result.velocities[:, :3, 0]))*1000
        assert float(window.table.item(0,3).text()) == pytest.approx(expected, rel=1e-4)
        assert window.amplitude.isEnabled()
        assert window.viewer.pressure_values is not None
        assert any(np.linalg.norm(v) > 0 for v in window.last_displacements.values())
        window.amplitude.setValue(0.)
        assert all(np.linalg.norm(v) == 0 for v in window.last_displacements.values())
        window.amplitude.setValue(1.)
        window.animate_button.setChecked(True)
        window.animate()
        window.animate_button.setChecked(False)
        window.phase = np.pi/2
        window.deformation_mode.setCurrentIndex(1)
        for i,n in enumerate(window.result.node_ids):
            np.testing.assert_allclose(window.last_displacements[n], window.result.displacements[i,:3,0].real)
        window.deformation_mode.setCurrentIndex(2)
        window.amplitude.setValue(1000.)
        assert window.amplitude.value() == 1000.
        for i,n in enumerate(window.result.node_ids):
            np.testing.assert_allclose(window.last_displacements[n],1000*window.result.displacements[i,:3,0].real)
        for selected in (2,3,4):
            window.acoustic.coupled_display.setCurrentIndex(selected)
            assert window.viewer.scalar_bar is not None
            quantity=(window.result.displacements,window.result.velocities,window.result.accelerations)[selected-2]
            np.testing.assert_allclose(list(window.viewer.pressure_values.values()),vector_peak(quantity[:,:3,0])*1000)
        window.acoustic.coupled_display.setCurrentIndex(5)
        window.acoustic.locate_peak.click()
        assert len(window.viewer.peak_actors) == 2
        assert '实际最大位移' in window.stats.text()
        window.open_structural_postprocessing()
        dialog=window.structural_results_dialog
        assert dialog.series()[1] == 'MPa'
        dialog.kind.setCurrentIndex(1)
        assert dialog.series()[1] == 'N'
        dialog.component.setCurrentIndex(3)
        assert dialog.series()[1] == 'Nm'
        dialog.close()
        window.deformation_mode.setCurrentIndex(0)
        window.amplitude.setValue(1.)
        window.plot_acoustic_response()
        app.processEvents()
        window.acoustic_plot_dialog.close()
        monkeypatch.setattr(QFileDialog, 'getExistingDirectory', lambda *args: str(tmp_path))
        window.export_results()
        assert (tmp_path/'coupled_results.npz').exists()
        assert (tmp_path/'pipe_stresses.csv').exists()
        assert (tmp_path/'support_reactions.csv').exists()
        assert (tmp_path/'coupled_response.png').stat().st_size > 5000
        saved = Project.from_dict(json.loads((tmp_path/'project.json').read_text(encoding='utf-8')))
        assert saved.data['acoustic']['analysis']['kind'] == 'coupled'
        window.save_preview(tmp_path/'coupled_studio.png')
        assert not errors
    finally:
        if window.worker and window.worker.isRunning():
            window.worker.wait(20000)
        window.dirty = False
        window.close()
        app.processEvents()


def test_annular_surface_has_no_open_boundary():
    import vtk
    mesh = swept_annulus([[0, 0, 0], [1, 0, 0]], [.1, .05], [.09, .04])
    clean = vtk.vtkCleanPolyData()
    clean.SetInputData(mesh)
    edges = vtk.vtkFeatureEdges()
    edges.SetInputConnection(clean.GetOutputPort())
    edges.BoundaryEdgesOn()
    edges.NonManifoldEdgesOn()
    edges.FeatureEdgesOff()
    edges.ManifoldEdgesOff()
    edges.Update()
    assert edges.GetOutput().GetNumberOfCells() == 0
    assert mesh.GetNumberOfPoints() >= 96


def test_pipepulse_pages_sections_and_boundary_models(app, tmp_path):
    from simplepulse.sections import section_catalog
    from simplepulse.studio.section_picker import SectionLibraryDialog
    from simplepulse.studio.forms import PropertiesDialog
    p = Project()
    p.data['fluid_density'] = 998.2
    p.data['acoustic'] = dict(speed_of_sound=1482., boundaries=[])
    for index, kind in enumerate(('closed', 'open', 'pressure', 'volume_velocity', 'impedance', 'matched')):
        if index == 0:
            node = 1
        else:
            node = max(n['id'] for n in p.data['nodes'])+1
            p.data['nodes'].append(dict(id=node, xyz=[0,index*.7,0]))
        c = p.append_component('pipe', node, [1.4,0,0], divisions=3)
        boundary = dict(node=c['end'], type=kind)
        if kind in ('pressure','volume_velocity','impedance'):
            boundary['real'] = 1.
        p.data['acoustic']['boundaries'].append(boundary)
    window = StudioWindow(project=p)
    try:
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        window.show()
        app.processEvents()
        assert [window.tabs.tabText(i) for i in range(6)] == ['建模','属性','边界与约束','固体','声学','声固耦合']
        assert 'PipePulse' in window.windowTitle()
        assert not hasattr(window.acoustic, 'density')
        assert not hasattr(window.acoustic, 'fluid_picker')
        assert window.acoustic.analysis.findData('coupled') == -1
        assert len(window.viewer.boundary_positions) == 12  # Explicit and default caps.
        for boundary in p.data['acoustic']['boundaries']:
            # A matched termination is one fading tube, not two separate parts.
            actors = window.viewer.actors['acoustic',boundary['node']]
            assert actors and all(a.GetMapper().GetInput().GetNumberOfPoints() > 0 for a in actors)
        moved = {n: np.array([.01,.02,.03]) for n in window.model.nodes}
        window.viewer.set_scene(p,window.model,displacements=moved,acoustic=True)
        for node, point in window.viewer.boundary_positions.items():
            np.testing.assert_allclose(point, window.model.nodes[node]+moved[node])
        window.boundaries_button.setChecked(False)
        assert not any(key[0]=='acoustic' for key in window.viewer.actors)
        window.boundaries_button.setChecked(True)
        window.tabs.setCurrentIndex(2)
        window.boundary_tabs.setCurrentIndex(1)
        window.viewer.view_axis('z')
        window.viewer.home()
        window.save_preview(tmp_path/'pipepulse_boundaries.png')
        # Independent values can be restored without changing geometry or topology.
        cid = p.data['components'][0]['id']
        candidate = Project(p.data)
        candidate.data['components'][0]['fluid_density'] = 1.2
        window.commit(candidate, ('component',cid))
        assert '组件独立值' in window.properties_panel.local_summary.text()
        window.properties_panel.reset_group.setCurrentIndex(window.properties_panel.reset_group.findData('fluid'))
        window.properties_panel.restore()
        assert 'fluid_density' not in window.project.data['components'][0]
        assert window.model.elements[0].fluid_density == 998.2
        library = SectionLibraryDialog(parent=window)
        library.family.setCurrentIndex(library.family.findData('铜管'))
        assert library.table.rowCount() == 6
        library.search.setText('no_such_section')
        assert library.record is None
        library.search.clear()
        library.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        library.show()
        app.processEvents()
        assert library.grab().save(str(tmp_path/'section_library.png'))
        library.close()
        form = PropertiesDialog(window.project, window.project.data['components'][0])
        assert 'fluid_density' not in form.values()  # Confirming retains inheritance.
        record = section_catalog(family='铜管')[0]
        form.section_selection = record
        form.diameter.setText(str(record['outer_diameter']))
        form.thickness.setText(str(record['thickness']))
        assert form.values()['section_selection'] == record
        form.thickness.setText(str(record['thickness']*.9))
        assert '自定义修改' in form.section_status.text()
        form.reject()
    finally:
        window.dirty = False
        window.close()
        app.processEvents()


def test_studio_build_support_solve_export_undo(app, tmp_path, monkeypatch):
    window = StudioWindow(project=Project())
    errors = []
    monkeypatch.setattr(window, "error", lambda error: errors.append(str(error)))
    try:
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        window.show()
        app.processEvents()
        # Build an actual T component through the same form used by the user.
        window.routing.kind.setCurrentIndex(window.routing.kind.findData("tee"))
        window.add_component()
        assert not errors
        assert len(window.project.data["components"]) == 1
        tee = window.project.data["components"][0]
        window.pick_selected("node", 1)
        assert window.support.node.currentData() == 1
        window.support.preset.setCurrentIndex(1)
        window.apply_support()
        assert len(window.model.constraints) == 6
        window.pick_selected("node", tee["branch"])
        window.support.mass.setText("2, 2, 2")
        window.apply_mass()
        assert len(window.model.masses) == 6
        window.path = tmp_path/"model.json"
        assert window.save_project()
        assert "components" in json.loads(window.path.read_text(encoding="utf-8"))
        window.modes.setValue(6)
        window.solve()
        deadline = time.monotonic()+20
        while window.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        assert not errors
        assert not window.busy
        assert window.result is not None
        assert window.table.rowCount() == 6
        window.table.selectRow(2)
        assert window.mode_index == 2
        window.animate_button.setChecked(True)
        window.animate()
        window.animate_button.setChecked(False)
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
        window.export_results()
        assert not errors
        assert (tmp_path/"selected_mode_3d.png").stat().st_size > 1000
        assert (tmp_path/"selected_mode_rotations.png").exists()
        window.refine_mesh()
        assert window.result is None
        assert window.table.rowCount() == 0
        window.undo()
        window.redo()
        window.viewer.save_image(tmp_path/"geometry.png")
        assert window.viewer.pick_map
    finally:
        if window.worker is not None:
            window.worker.wait(10000)
        window.dirty = False
        window.close()
        app.processEvents()


def test_studio_demo_preview_and_invalid_transaction(app, tmp_path, monkeypatch):
    window = StudioWindow(project=demo_project())
    try:
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        window.show()
        app.processEvents()
        snapshot = json.dumps(window.project.data, sort_keys=True)
        candidate = Project(window.project.data)
        candidate.data["components"][0]["section"] = {"thickness": 1}
        with pytest.raises(ValueError):
            window.commit(candidate)
        assert json.dumps(window.project.data, sort_keys=True) == snapshot
        for view in (1, 2, 0):
            window.view_mode.setCurrentIndex(view)
            app.processEvents()
        window.save_preview(tmp_path/"studio.png")
        window.viewer.save_image(tmp_path/"scene.png")
        from PIL import Image
        pixels = np.array(Image.open(tmp_path/"scene.png").convert("RGB"))
        assert pixels.std() > 10
        print(f"Studio screenshot: {tmp_path / 'studio.png'}")
    finally:
        window.dirty = False
        window.close()
        app.processEvents()


def test_live_preview_amplitude_mesh_and_grounded_springs(app, tmp_path, monkeypatch):
    from simplepulse import solve_modes
    from simplepulse.studio.forms import PropertiesDialog
    project = demo_project()
    window = StudioWindow(project=project)
    errors = []
    monkeypatch.setattr(window, "error", lambda exc: errors.append(str(exc)))
    try:
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        window.show()
        app.processEvents()
        saved = json.dumps(window.project.data, sort_keys=True)
        # Continue the final reduced endpoint: correct diameter and direction.
        endpoint = project.data["components"][-1]["end"]
        window.pick_selected("node", endpoint)
        assert float(window.routing.diameter.text()) == .0603
        window.routing.delta.setText("0, .8, 0")
        window.routing.delta.textEdited.emit("0, .8, 0")
        deadline = time.monotonic()+2
        while window.preview_project is None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        assert window.preview_project is not None
        assert len(window.preview_project.data["components"]) == len(project.data["components"])+1
        assert json.dumps(window.project.data, sort_keys=True) == saved
        window.clear_preview()
        assert window.preview_project is None
        assert window.viewer.model is window.model
        # Editing an existing diameter previews immediately but remains cancelable.
        component = project.data["components"][0]
        dialog = PropertiesDialog(project, component, window)
        dialog.diameter.setText(".14")
        values = dialog.values()
        window.preview_properties(dialog, values, component["id"])
        assert window.preview_model.elements[0].section.outer_diameter == .14
        assert json.dumps(window.project.data, sort_keys=True) == saved
        window.clear_preview()
        dialog.deleteLater()
        # Preview mesh density on the analysis tab without overwriting results/model.
        original_count = len(window.model.elements)
        window.tabs.setCurrentIndex(3)
        window.mesh_target.setValue(.05)
        window.preview_source = "mesh"
        window.preview_parameters()
        assert len(window.preview_model.elements) > original_count
        assert window.viewer.mode == "mesh"
        assert len(window.model.elements) == original_count
        window.apply_mesh()
        assert window.preview_project is None
        assert len(window.model.elements) > original_count
        assert "已应用" in window.mesh_note.text()
        # Changing display amplitude does not require another eigensolve.
        result = solve_modes(window.model, 6)
        window.solved(window.model, result)
        window.amplitude.setValue(1)
        window.render_mode(1)
        first = {n: v.copy() for n, v in window.last_displacements.items()}
        paths1 = {key: value.copy() for key, value in window.viewer.support_paths.items()}
        window.amplitude.setValue(2)
        for node, displacement in first.items():
            np.testing.assert_allclose(window.last_displacements[node], 2*displacement)
        for key, path in window.viewer.support_paths.items():
            np.testing.assert_allclose(path[0], paths1[key][0])
            node, dof = key
            np.testing.assert_allclose(path[-1], window.project.point(node)+window.last_displacements[node])
        window.amplitude.setValue(0)
        assert all(np.linalg.norm(v) == 0 for v in window.last_displacements.values())
        window.amplitude.setValue(1.5)
        window.view_mode.setCurrentIndex(0)
        window.save_preview(tmp_path/"modal_springs.png")
        assert window.result is result
        assert not errors
        print(f"Modal spring screenshot: {tmp_path / 'modal_springs.png'}")
    finally:
        window.dirty = False
        window.close()
        app.processEvents()


def test_property_edits_preserve_explicit_mesh_until_changed(app):
    from simplepulse.studio.forms import PropertiesDialog
    project = Project()
    component = project.append_component("pipe", 1, [3, 0, 0], divisions=40)
    dialog = PropertiesDialog(project, component)
    try:
        dialog.density.setText("8000")
        assert dialog.values()["divisions"] == 40
        assert float(dialog.mesh.text()) == .075
        dialog.mesh.setText(".1")
        assert "divisions" not in dialog.values()
    finally:
        dialog.preview_timer.stop()
        dialog.deleteLater()


def test_acoustic_gui_preview_modal_harmonic_and_export(app, tmp_path, monkeypatch):
    from simplepulse.acoustic import AcousticResult
    project = Project()
    tee = project.append_component("tee", 1, [2, 0, 0], branch_length=1., mesh_size=.04)
    window = StudioWindow(project=project)
    errors = []
    monkeypatch.setattr(window, "error", lambda error: errors.append(str(error)))

    def wait_for_solve():
        deadline = time.monotonic()+20
        while window.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        assert not window.busy
        assert not errors
        assert window.worker.wait(2000)
        app.processEvents()

    def boundary(node, kind, real="0", imag="0"):
        window.acoustic.node.setCurrentIndex(window.acoustic.node.findData(node))
        window.acoustic.kind.setCurrentIndex(window.acoustic.kind.findData(kind))
        window.acoustic.real.setText(real)
        window.acoustic.imag.setText(imag)
        window.apply_acoustic(boundary=True)
        assert not errors

    try:
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        window.show()
        app.processEvents()
        window.tabs.setCurrentIndex(2)
        window.boundary_tabs.setCurrentIndex(1)
        configured = Project(window.project.data)
        configured.data["fluid_density"] = 1.2041
        configured.data["acoustic"] = dict(speed_of_sound=343., boundaries=[])
        window.commit(configured)
        window.acoustic.kind.setCurrentIndex(window.acoustic.kind.findData("open"))
        before = json.dumps(window.project.data, sort_keys=True)
        window.preview_source = "acoustic"
        window.preview_parameters()
        assert window.preview_project is not None
        assert ("acoustic", 1) in window.viewer.actors
        assert json.dumps(window.project.data, sort_keys=True) == before
        window.clear_preview()
        boundary(1, "open")
        window.acoustic.modes.setValue(4)
        window.solve_acoustic()
        wait_for_solve()
        assert isinstance(window.result, AcousticResult)
        assert window.result.analysis == "modal"
        assert window.table.rowCount() == 4
        assert window.viewer.scalar_bar is not None
        assert window.viewer.pressure_values[1] == 0
        assert window.viewer.pressure_actors
        for actor in window.viewer.pressure_actors:
            assert actor.GetMapper().GetInput().GetPointData().GetScalars() is not None
        assert not window.amplitude.isEnabled()
        assert all(np.linalg.norm(v) == 0 for v in window.last_displacements.values())
        window.save_preview(tmp_path/"acoustic_modal_studio.png")
        # Replace boundary types through the public GUI actions; edits invalidate results.
        boundary(1, "volume_velocity", ".001", ".0005")
        assert window.result is None
        boundary(tee["end"], "matched")
        boundary(tee["branch"], "matched")
        window.acoustic.analysis.setCurrentIndex(1)
        window.acoustic.fmin.setText("10")
        window.acoustic.fmax.setText("200")
        window.acoustic.points.setValue(40)
        window.solve_acoustic()
        wait_for_solve()
        assert window.result.analysis == "harmonic"
        assert window.table.rowCount() == 40
        assert window.acoustic.plot.isEnabled()
        window.acoustic.display.setCurrentIndex(1)
        first = dict(window.viewer.pressure_values)
        window.animate_button.setChecked(True)
        window.phase += np.pi/2
        window.render_mode(0)
        assert any(abs(first[n]-window.viewer.pressure_values[n]) > 1e-3 for n in first)
        window.animate_button.setChecked(False)
        window.acoustic.display.setCurrentIndex(0)
        window.acoustic.observation.setCurrentIndex(window.acoustic.observation.findData(tee["branch"]))
        window.plot_acoustic_response()
        app.processEvents()
        window.acoustic_plot_dialog.close()
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
        window.export_results()
        assert (tmp_path/"acoustic_results.json").exists()
        assert (tmp_path/"acoustic_plot.png").stat().st_size > 5000
        assert (tmp_path/"acoustic_pressure_3d.png").stat().st_size > 5000
        reopened = Project.from_dict(json.loads((tmp_path/"project.json").read_text(encoding="utf-8")))
        assert reopened.data["acoustic"] == window.project.data["acoustic"]
        window.save_preview(tmp_path/"acoustic_harmonic_studio.png")
        # Return to structural analysis without passing pressure arrays to beam rendering.
        window.tabs.setCurrentIndex(3)
        window.solve()
        wait_for_solve()
        assert not isinstance(window.result, AcousticResult)
        assert window.amplitude.isEnabled()
        assert window.viewer.pressure_values is None
        assert not errors
        print(f"Acoustic GUI screenshots: {tmp_path}")
    finally:
        if window.worker and window.worker.isRunning():
            window.worker.wait(20000)
        window.dirty = False
        window.close()
        app.processEvents()
