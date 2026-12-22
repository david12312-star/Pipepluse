"""VTK swept annular surfaces and graph picking, inspired by temp1's viewer.

Surfaces are for visualization. The shared centerline remains the FE geometry;
intersecting tee arms are not advertised as a boolean-unioned CAD solid.
"""

import numpy as np
import vtk
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QImage
from vtk.util.numpy_support import vtk_to_numpy, numpy_to_vtk
from PySide6.QtWidgets import QVBoxLayout, QWidget
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor


COLORS = {"pipe": "#6d91ac", "elbow": "#498fbc", "tee": "#218e92", "reducer": "#8274b5",
          "valve": "#db9954", "flange": "#8191a2", "expansion_joint": "#ba7e98"}


def rgb(hex_color):
    return tuple(int(hex_color[i:i+2], 16)/255 for i in (1, 3, 5))


def swept_annulus(path, outer_radii, inner_radii, sides=24, scalars=None):
    """Parallel-transport ring frames, inner/outer walls and annular end faces."""
    path = np.asarray(path, dtype=float)
    count = len(path)
    if count < 2:
        raise ValueError("sweep requires at least two points")
    tangents = np.empty_like(path)
    tangents[0], tangents[-1] = path[1]-path[0], path[-1]-path[-2]
    tangents[1:-1] = path[2:]-path[:-2]
    tangents /= np.linalg.norm(tangents, axis=1)[:, None]
    points, cells = vtk.vtkPoints(), vtk.vtkCellArray()
    previous = np.eye(3)[np.argmin(abs(tangents[0]))]
    angles = 2*np.pi*np.arange(sides)/sides
    for center, tangent, outer, inner in zip(path, tangents, outer_radii, inner_radii):
        y = previous - tangent*np.dot(previous, tangent)
        if np.linalg.norm(y) < 1e-8:
            axis = np.eye(3)[np.argmin(abs(tangent))]
            y = axis-tangent*np.dot(axis, tangent)
        y /= np.linalg.norm(y)
        z, previous = np.cross(tangent, y), y
        directions = np.cos(angles)[:, None]*y+np.sin(angles)[:, None]*z
        for radius in (outer, inner):
            for point in center + radius*directions:
                points.InsertNextPoint(*point)

    def face(indices):
        cells.InsertNextCell(len(indices))
        for index in indices:
            cells.InsertCellPoint(index)

    for ring in range(count-1):
        for side in range(sides):
            nxt = (side+1) % sides
            a, b = 2*sides*ring, 2*sides*(ring+1)
            face([a+side, a+nxt, b+nxt, b+side])
            face([a+sides+side, b+sides+side, b+sides+nxt, a+sides+nxt])
    for side in range(sides):
        nxt, last = (side+1) % sides, 2*sides*(count-1)
        face([side, sides+side, sides+nxt, nxt])
        face([last+side, last+nxt, last+sides+nxt, last+sides+side])
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetPolys(cells)
    if scalars is not None:
        values = numpy_to_vtk(np.repeat(np.asarray(scalars, dtype=float), 2*sides), deep=True)
        values.SetName("pressure")
        poly.GetPointData().SetScalars(values)
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputData(poly)
    normals.SetFeatureAngle(60)
    normals.ConsistencyOn()
    normals.Update()
    output = vtk.vtkPolyData()
    output.DeepCopy(normals.GetOutput())
    return output


def line_polydata(paths):
    points, cells = vtk.vtkPoints(), vtk.vtkCellArray()
    for path in paths:
        ids = [points.InsertNextPoint(*point) for point in path]
        cells.InsertNextCell(len(ids))
        for index in ids:
            cells.InsertCellPoint(index)
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(cells)
    return poly


def spring_path(ground, attachment, radius, turns=5):
    """A helical spring with straight leads and exact, independently moving ends."""
    ground, attachment = np.asarray(ground, dtype=float), np.asarray(attachment, dtype=float)
    delta = attachment-ground
    length = np.linalg.norm(delta)
    if length < 1e-10:
        return np.array([ground, attachment])
    axis = delta/length
    reference = np.eye(3)[np.argmin(abs(axis))]
    y = np.cross(axis, reference)
    y /= np.linalg.norm(y)
    z = np.cross(axis, y)
    fractions = np.linspace(0, 1, 101)
    t = np.clip((fractions-.15)/.7, 0, 1)
    envelope = np.minimum(1, np.minimum(t*8, (1-t)*8))
    phase = 2*np.pi*turns*t
    offsets = radius*envelope[:, None]*(np.cos(phase)[:, None]*y+np.sin(phase)[:, None]*z)
    points = ground+fractions[:, None]*delta+offsets
    points[0], points[-1] = ground, attachment
    return points


class PickingInteractor(QVTKRenderWindowInteractor):
    """Qt events remain observable even while VTK's camera style has focus."""
    pressed = Signal()
    released = Signal()
    moved = Signal()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton: self.pressed.emit()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton: self.released.emit()

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self.moved.emit()


class PipeViewer(QWidget):
    selected = Signal(str, int)
    probe_picked = Signal(int, object)
    probe_hovered = Signal(int, object)
    probe_cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.widget = PickingInteractor(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.widget)
        self.renderer = vtk.vtkRenderer()
        self.renderer.SetBackground(*rgb("#e5edf4"))
        self.renderer.SetBackground2(*rgb("#fafcfe"))
        self.renderer.GradientBackgroundOn()
        self.widget.GetRenderWindow().AddRenderer(self.renderer)
        self.widget.GetRenderWindow().SetMultiSamples(0)
        self.widget.SetInteractorStyle(vtk.vtkInteractorStyleTrackballCamera())
        self.widget.Initialize()
        self.widget.pressed.connect(lambda: self._press(None, None))
        self.widget.released.connect(lambda: self._release(None, None))
        self.widget.moved.connect(lambda: self._move(None, None))
        self.widget.AddObserver('LeaveEvent', lambda *_: self.probe_hovered.emit(-1, None) if self.probe_pick_enabled else None)
        self.widget.AddObserver('KeyPressEvent', self._key_press)
        self.widget.setMouseTracking(True)
        self.press_position = None
        self.probe_pick_enabled=False
        self.probe_spec=None
        self.probe_actor=None
        self.probe_label=None
        self.display_positions={}
        self.actors, self.pick_map, self.base_colors = {}, {}, {}
        self.model, self.project = None, None
        self.mode = "solid"
        self.show_labels = True
        self.show_boundaries = True
        self.show_boundary_labels = True
        self.boundary_positions = {}
        self.axes = vtk.vtkAxesActor()
        self.orientation = vtk.vtkOrientationMarkerWidget()
        self.orientation.SetOrientationMarker(self.axes)
        self.orientation.SetInteractor(self.widget)
        self.orientation.SetViewport(0, 0, .16, .2)
        self.orientation.SetEnabled(1)
        self.orientation.InteractiveOff()

    def _press(self, obj, event):
        self.press_position = self.widget.GetEventPosition()

    def _release(self, obj, event):
        position = self.widget.GetEventPosition()
        pressed, self.press_position = self.press_position, None
        if pressed is None or np.linalg.norm(np.array(position)-pressed) > 4:
            return
        picker = self._pick(position)
        actor = picker.GetActor()
        if actor in self.pick_map:
            key=self.pick_map[actor]
            if self.probe_pick_enabled and key[0] in ('component','mesh_node'):
                cid, point = self._probe_hit(picker)
                self.probe_picked.emit(cid, point)
            else:
                self.selected.emit(*key)

    def _pick(self, position):
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(.008)
        if self.probe_pick_enabled:
            picker.PickFromListOn()
            for actor, key in self.pick_map.items():
                if key[0] == 'mesh_node': picker.AddPickList(actor)
            if picker.Pick(*position, 0, self.renderer):
                return picker
            picker.InitializePickList()
            for actor, key in self.pick_map.items():
                if key[0] == 'component': picker.AddPickList(actor)
        picker.Pick(*position, 0, self.renderer)
        return picker

    def _probe_hit(self, picker):
        kind, identifier = self.pick_map[picker.GetActor()]
        if kind == 'mesh_node':
            from ..probes import node_probe
            probe = node_probe(self.model, identifier)
            return probe.component, self.display_positions[identifier]
        return identifier, picker.GetPickPosition()

    def _move(self, obj, event):
        if not self.probe_pick_enabled or self.press_position is not None:
            return
        picker = self._pick(self.widget.GetEventPosition())
        actor = picker.GetActor()
        key = self.pick_map.get(actor)
        self.probe_hovered.emit(*self._probe_hit(picker)) if key and key[0] in ('component','mesh_node') else self.probe_hovered.emit(-1,None)

    def _key_press(self, obj, event):
        if self.probe_pick_enabled and self.widget.GetKeySym() == 'Escape':
            self.probe_cancelled.emit()

    def set_probe_pick_enabled(self, enabled):
        self.probe_pick_enabled = enabled
        self.widget.setCursor(Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor)

    def actor(self, poly, color, key=None, opacity=1.0):
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(poly)
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(*rgb(color))
        actor.GetProperty().SetOpacity(opacity)
        actor.GetProperty().SetSpecular(.28)
        actor.GetProperty().SetSpecularPower(24)
        self.renderer.AddActor(actor)
        if key is not None:
            self.pick_map[actor] = key
            self.actors.setdefault(key, []).append(actor)
            self.base_colors[actor] = color
        else:
            actor.PickableOff()
        return actor

    def sphere(self, point, radius, color, key=None):
        source = vtk.vtkSphereSource()
        source.SetCenter(*point)
        source.SetRadius(radius)
        source.SetThetaResolution(16)
        source.SetPhiResolution(12)
        source.Update()
        return self.actor(source.GetOutput(), color, key)

    def set_scene(self, project, model, reset=False, displacements=None, rotations=None, preview_component=None,
                  pressures=None, pressure_limit=1., pressure_title="Normalized p", acoustic=False, magnitude=False, boundary_preview=False,
                  element_values=None):
        self.project, self.model = project, model
        self.renderer.RemoveAllViewProps()
        self.actors, self.pick_map, self.base_colors = {}, {}, {}
        self.support_paths = {}
        self.boundary_positions = {}
        self.pressure_values = dict(pressures) if pressures is not None else None
        self.pressure_actors = []
        self.scalar_bar = None
        acoustic = acoustic or pressures is not None
        if pressures is not None:
            pressure_limit = max(float(pressure_limit), 1e-30)
            lut = vtk.vtkColorTransferFunction()
            if magnitude:
                lut.AddRGBPoint(0., *rgb("#2858a5"))
                lut.AddRGBPoint(.5*pressure_limit, *rgb("#e8e9d5"))
            else:
                lut.AddRGBPoint(-pressure_limit, *rgb("#2858a5"))
                lut.AddRGBPoint(0., *rgb("#f4f4ef"))
            lut.AddRGBPoint(pressure_limit, *rgb("#c13f43"))
            scalar_bar = vtk.vtkScalarBarActor()
            scalar_bar.SetLookupTable(lut)
            scalar_bar.SetTitle(pressure_title)
            scalar_bar.SetNumberOfLabels(5)
            scalar_bar.SetWidth(.10)
            scalar_bar.SetHeight(.48)
            scalar_bar.SetPosition(.87, .28)
            for prop in (scalar_bar.GetTitleTextProperty(), scalar_bar.GetLabelTextProperty()):
                prop.SetColor(*rgb("#233b52"))
                prop.SetFontSize(12)
                prop.ItalicOff()
                prop.BoldOff()
                prop.ShadowOff()
            self.renderer.AddActor2D(scalar_bar)
            self.scalar_bar = scalar_bar
        section_default = project.data.get("section", {})
        positions = {n: point.copy() for n, point in model.nodes.items()}
        if displacements is not None:
            for n in positions:
                positions[n] += displacements.get(n, 0)
        self.display_positions=positions
        for cid, paths in model.component_paths.items():
            component = model.component_data[cid]
            section = section_default | component.get("section", {})
            diameter = section.get("outer_diameter", .1143)
            thickness = section.get("thickness", .006)
            color = COLORS[component["type"]]
            for index, chain in enumerate(paths):
                points = np.array([positions[n] for n in chain])
                d0, d1, t0, t1 = diameter, diameter, thickness, thickness
                if component["type"] == "tee" and index == 2:
                    branch = section | component.get("branch_section", {})
                    d0 = d1 = branch.get("outer_diameter", diameter)
                    t0 = t1 = branch.get("thickness", thickness)
                if component["type"] == "reducer":
                    end = section | component["end_section"]
                    d1, t1 = end["outer_diameter"], end["thickness"]
                outer = np.linspace(d0, d1, len(points))/2
                inner = outer-np.linspace(t0, t1, len(points))
                if element_values is not None:
                    for edge_index, edge in enumerate(zip(chain[:-1], chain[1:])):
                        value = element_values.get(edge)
                        piece = slice(edge_index, edge_index+2)
                        poly = line_polydata([points[piece]]) if self.mode == 'mesh' else swept_annulus(points[piece], outer[piece], inner[piece])
                        tint = '#a0a0a0' if value is None else lut.GetColor(value)
                        if value is not None:
                            tint = '#'+''.join(f'{round(v*255):02x}' for v in tint)
                        actor = self.actor(poly,tint,('component',cid))
                        actor.GetProperty().SetLineWidth(3)
                        if self.mode == 'wire': actor.GetProperty().SetRepresentationToWireframe()
                    continue
                if self.mode == "mesh":
                    actor = self.actor(line_polydata([points]), color, ("component", cid))
                    if pressures is not None:
                        scalars = numpy_to_vtk(np.array([pressures[n] for n in chain], dtype=float), deep=True)
                        actor.GetMapper().GetInput().GetPointData().SetScalars(scalars)
                    actor.GetProperty().SetLineWidth(3)
                    for p in points:
                        self.sphere(p, diameter*.06, "#55738b")
                else:
                    actor = self.actor(swept_annulus(points, outer, inner,
                        scalars=[pressures[n] for n in chain] if pressures is not None else None), color, ("component", cid))
                    if self.mode == "wire":
                        actor.GetProperty().SetRepresentationToWireframe()
                        actor.GetProperty().SetOpacity(.45)
                if pressures is not None:
                    actor.GetMapper().SetLookupTable(lut)
                    actor.GetMapper().SetScalarRange(0 if magnitude else -pressure_limit, pressure_limit)
                    actor.GetMapper().ScalarVisibilityOn()
                    self.pressure_actors.append(actor)
                # Component envelopes are visual symbols, not an extra mass source.
                if pressures is None and component['type'] in ('valve','flange','expansion_joint') and self.mode=='solid':
                    from .fitting_meshes import draw_fitting
                    draw_fitting(self,component,points,diameter,diameter-2*thickness)
        # Centerline ghost during modal display provides an amplitude reference.
        if displacements is not None:
            original = [[model.nodes[n] for n in chain] for paths in model.component_paths.values() for chain in paths]
            ghost = self.actor(line_polydata(original), "#9cacb9", opacity=.65)
            ghost.GetProperty().SetLineWidth(1)
        node_radius = section_default.get("outer_diameter", .1143)*.27
        boundary_nodes = {b['node'] for b in project.data.get('acoustic', {}).get('boundaries', [])}
        if project.data.get('acoustic'):
            degrees = {}
            for element in model.elements:
                for n in (element.start, element.end):
                    degrees[n] = degrees.get(n, 0)+1
            boundary_nodes.update(n for n, degree in degrees.items() if degree == 1)
        for node in project.data["nodes"]:
            point = positions.get(node["id"], np.array(node["xyz"]))
            # Lift clickable handles out of the pipe wall, including the tee
            # center; the leader shows the exact physical support location.
            handle = point + np.array([0, 0, 3.5*node_radius])
            self.actor(line_polydata([[point, handle]]), "#7d9bb0")
            self.sphere(handle, node_radius*.55, "#bdd6e7", ("node", node["id"]))
            if self.show_labels and not (self.show_boundaries and self.show_boundary_labels and node['id'] in boundary_nodes):
                text = vtk.vtkBillboardTextActor3D()
                text.SetInput(f"N{node['id']}")
                text.SetPosition(*(handle+np.array([0, 0, node_radius])))
                text.GetTextProperty().SetColor(*rgb("#324c65"))
                text.GetTextProperty().SetFontSize(13)
                text.PickableOff()
                self.renderer.AddActor(text)
        from .boundary_models import draw_boundaries
        draw_boundaries(self, project, model, positions, boundary_preview)
        for support in ([] if acoustic and displacements is None else project.data.get("supports", [])):
            node = support["node"]
            point = project.point(node)
            moving = positions.get(node, point)
            diameter = project.port_section(node)["outer_diameter"]
            if support.get("fixed"):
                source = vtk.vtkCubeSource()
                source.SetCenter(*moving)
                for setter in (source.SetXLength, source.SetYLength, source.SetZLength):
                    setter(diameter*1.15)
                source.Update()
                self.actor(source.GetOutput(), "#cd6372", ("support", node), .55)
            fixed = support.get("fixed", [])
            for dof, stiffness in support.get("springs", {}).items():
                if stiffness <= 0 or fixed == "all" or dof in fixed:
                    continue
                index = "xyz".index(dof[1])
                axis = np.eye(3)[index]
                anchor = point-3*diameter*axis
                if dof.startswith("u"):
                    path = spring_path(anchor, moving, diameter*.16)
                else:
                    # Torsional support symbol: stationary reference stem and
                    # a circular coil following the node, distinguished in UI.
                    other = np.eye(3)[(index+1)%3]
                    side = np.cross(axis, other)
                    angles = np.linspace(0, 2*np.pi*2.4, 100)
                    coil = moving+diameter*.55*(np.cos(angles)[:, None]*other+np.sin(angles)[:, None]*side)
                    path = np.vstack([anchor, coil, moving])
                self.support_paths[node, dof] = path.copy()
                tube = vtk.vtkTubeFilter()
                tube.SetInputData(line_polydata([path]))
                tube.SetRadius(diameter*.023)
                tube.SetNumberOfSides(10)
                tube.CappingOn()
                tube.Update()
                self.actor(tube.GetOutput(), "#229778", ("support", node))
                # Plate orientation and position depend only on undeformed
                # geometry, so the foundation never floats with the mode.
                plate = vtk.vtkCubeSource()
                plate.SetCenter(*anchor)
                dimensions = np.full(3, diameter*.95)
                dimensions[index] = diameter*.10
                plate.SetXLength(dimensions[0])
                plate.SetYLength(dimensions[1])
                plate.SetZLength(dimensions[2])
                plate.Update()
                self.actor(plate.GetOutput(), "#829788", ("support", node))
        for mass in ([] if acoustic else project.data.get("masses", [])):
            self.sphere(positions.get(mass["node"], project.point(mass["node"]))+[0, 0, node_radius*4], node_radius*1.4,
                        "#976db3", ("mass", mass["node"]))
        if rotations:
            for node in project.data["nodes"]:
                n = node["id"]
                if n not in rotations:
                    continue
                direction = np.asarray(rotations[n])
                magnitude = np.linalg.norm(direction)
                if magnitude < 1e-10:
                    continue
                origin = positions[n]
                end = origin+direction
                arrow = self.actor(line_polydata([[origin, end]]), "#ec973e")
                arrow.GetProperty().SetLineWidth(2)
                cone = vtk.vtkConeSource()
                cone.SetCenter(*end)
                cone.SetDirection(*(direction/magnitude))
                cone.SetHeight(node_radius*1.5)
                cone.SetRadius(node_radius*.5)
                cone.SetResolution(12)
                cone.Update()
                self.actor(cone.GetOutput(), "#ec973e")
        if preview_component is not None:
            for actor in self.actors.get(("component", preview_component), []):
                actor.GetProperty().SetColor(*rgb("#22a8cb"))
                actor.GetProperty().SetOpacity(.55)
        if self.probe_pick_enabled:
            # Render all FE nodes, including subdivisions, once per shared node.
            radii = {}
            for e in model.elements:
                for n in (e.start, e.end):
                    radii[n] = max(radii.get(n, 0.), e.section.outer_diameter*.10)
            for n, radius in radii.items():
                self.sphere(positions[n], radius, '#ed9d21', ('mesh_node', n))
        self.show_probe_marker(self.probe_spec,render=False)
        if reset:
            self.home(render=False)
        self.widget.GetRenderWindow().Render()

    def show_probe_marker(self,spec,render=True):
        if self.probe_label is not None:
            self.renderer.RemoveActor(self.probe_label)
            self.probe_label=None
        if self.probe_actor is not None:
            self.renderer.RemoveActor(self.probe_actor)
            self.probe_actor=None
        self.probe_spec=spec
        if spec is not None and self.model is not None:
            from ..probes import locate_probe
            try:
                a,b,t,_,_,_=locate_probe(self.model,spec)
                point=(1-t)*self.display_positions.get(a,self.model.nodes[a])+t*self.display_positions.get(b,self.model.nodes[b])
                radius=max(e.section.outer_diameter for e in self.model.elements if a in (e.start,e.end))*.6
                self.probe_actor=self.sphere(point,radius,'#f6bd2c')
                self.probe_actor.GetProperty().SetOpacity(.75)
                self.probe_label=vtk.vtkBillboardTextActor3D()
                self.probe_label.SetInput(f'N{a}' if a==b else f'N{a}-N{b}')
                self.probe_label.SetPosition(*(point+[0,0,radius*1.5]))
                self.probe_label.GetTextProperty().SetFontSize(14)
                self.probe_label.GetTextProperty().SetColor(*rgb('#8a5300'))
                self.probe_label.PickableOff()
                self.renderer.AddActor(self.probe_label)
            except ValueError:
                self.probe_spec=None
        if render: self.widget.GetRenderWindow().Render()

    def highlight(self, kind, identifier):
        for actor, color in self.base_colors.items():
            actor.GetProperty().SetColor(*rgb(color))
        for actor in self.actors.get((kind, identifier), []):
            actor.GetProperty().SetColor(*rgb("#38b9de"))
        self.widget.GetRenderWindow().Render()

    def home(self, render=True):
        camera = self.renderer.GetActiveCamera()
        camera.SetPosition(5, -7, 5)
        camera.SetFocalPoint(0, 0, 0)
        camera.SetViewUp(0, 0, 1)
        self.renderer.ResetCamera()
        camera.Zoom(1.15)
        if render:
            self.widget.GetRenderWindow().Render()

    def mark_result_peak(self, point, label):
        for actor in getattr(self, 'peak_actors', []):
            self.renderer.RemoveActor(actor)
        size = max(np.max(np.ptp(np.array(list(self.model.nodes.values())), axis=0))*.012, .003)
        marker = self.sphere(point, size, '#ffb000')
        text = vtk.vtkBillboardTextActor3D()
        text.SetInput(label)
        text.SetPosition(*(np.asarray(point)+[0,0,size*2]))
        text.GetTextProperty().SetColor(*rgb('#704900'))
        text.GetTextProperty().SetFontSize(15)
        text.PickableOff()
        self.renderer.AddActor(text)
        self.peak_actors = [marker, text]
        camera = self.renderer.GetActiveCamera()
        shift = np.asarray(point)-np.array(camera.GetFocalPoint())
        camera.SetPosition(*(np.array(camera.GetPosition())+shift))
        camera.SetFocalPoint(*point)
        self.renderer.ResetCameraClippingRange()
        self.widget.GetRenderWindow().Render()

    def set_result_caption(self, caption):
        actor = vtk.vtkTextActor()
        actor.SetInput(caption)
        actor.SetPosition(12, 12)
        actor.GetTextProperty().SetFontSize(14)
        actor.GetTextProperty().SetColor(*rgb('#233b52'))
        actor.PickableOff()
        self.renderer.AddActor2D(actor)
        self.widget.GetRenderWindow().Render()

    def view_axis(self, axis):
        camera = self.renderer.GetActiveCamera()
        target = np.array(camera.GetFocalPoint())
        direction = {"x": [1, 0, 0], "y": [0, -1, 0], "z": [0, 0, 1]}[axis]
        camera.SetPosition(*(target+np.array(direction)*10))
        camera.SetViewUp(*( [0, 1, 0] if axis == "z" else [0, 0, 1]))
        self.renderer.ResetCamera()
        self.widget.GetRenderWindow().Render()

    def save_image(self, path):
        capture = vtk.vtkWindowToImageFilter()
        capture.SetInput(self.widget.GetRenderWindow())
        capture.ReadFrontBufferOff()
        capture.Update()
        writer = vtk.vtkPNGWriter()
        writer.SetFileName(str(path))
        writer.SetInputConnection(capture.GetOutputPort())
        writer.Write()

    def frame_image(self):
        """Capture native OpenGL content, which QWidget.grab cannot include."""
        capture = vtk.vtkWindowToImageFilter()
        capture.SetInput(self.widget.GetRenderWindow())
        capture.SetInputBufferTypeToRGB()
        capture.ReadFrontBufferOff()
        capture.Update()
        data = capture.GetOutput()
        width, height, _ = data.GetDimensions()
        pixels = np.ascontiguousarray(vtk_to_numpy(data.GetPointData().GetScalars()).reshape(height, width, 3)[::-1])
        return QImage(pixels.data, width, height, 3*width, QImage.Format.Format_RGB888).copy()

    def shutdown(self):
        self.orientation.SetEnabled(0)
        self.widget.Finalize()
