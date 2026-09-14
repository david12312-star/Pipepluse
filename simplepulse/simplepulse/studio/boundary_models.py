"""Procedural boundary symbols, oriented at the current pipe endpoint.

These are display geometry, never additional solver components.
"""
from pathlib import Path
import numpy as np
import vtk
from ..acoustic import BOUNDARIES


def draw_boundary(viewer, node, kind, point, tangent, diameter, default=False, preview=False, scale=1., rotation=0.):
    tangent = np.asarray(tangent, float)
    tangent /= np.linalg.norm(tangent)
    helper = np.array([0., 0., 1.]) if abs(tangent[2]) < .9 else np.array([0., 1., 0.])
    side = np.cross(helper, tangent)
    side /= np.linalg.norm(side)
    up = np.cross(tangent, side)
    angle=np.deg2rad(rotation)
    side,up=np.cos(angle)*side+np.sin(angle)*up,-np.sin(angle)*side+np.cos(angle)*up
    basis = np.column_stack((tangent, side, up))
    d = diameter*(1. if kind=='closed' else scale)
    port=diameter/d
    key = ('acoustic', node)
    color = {'closed':'#647587', 'open':'#258bc6', 'pressure':'#e26447', 'volume_velocity':'#9d60bf', 'matched':'#229778', 'impedance':'#505b68'}[kind]
    opacity = .32 if default else (.5 if preview else 1.)

    def xyz(local):
        return point + basis @ (np.asarray(local)*d)

    def box(center, lengths, tint=color, alpha=1.):
        source = vtk.vtkCubeSource()
        source.SetCenter(*(np.asarray(center)*d))
        source.SetXLength(lengths[0]*d)
        source.SetYLength(lengths[1]*d)
        source.SetZLength(lengths[2]*d)
        source.Update()
        matrix = vtk.vtkMatrix4x4()
        for i in range(3):
            for j in range(3):
                matrix.SetElement(i,j,basis[i,j])
            matrix.SetElement(i,3,point[i])
        transform = vtk.vtkTransform()
        transform.SetMatrix(matrix)
        filter_ = vtk.vtkTransformPolyDataFilter()
        filter_.SetTransform(transform)
        filter_.SetInputData(source.GetOutput())
        filter_.Update()
        return viewer.actor(filter_.GetOutput(), tint, key, alpha*opacity)

    def cylinder(a, b, radius, tint=color, alpha=1.):
        line = vtk.vtkLineSource()
        line.SetPoint1(*xyz(a)); line.SetPoint2(*xyz(b)); line.Update()
        tube = vtk.vtkTubeFilter()
        tube.SetInputData(line.GetOutput())
        tube.SetRadius(radius*d)
        tube.SetNumberOfSides(32)
        tube.CappingOn(); tube.Update()
        return viewer.actor(tube.GetOutput(), tint, key, alpha*opacity)

    from .viewer import swept_annulus, line_polydata
    from .fitting_meshes import perforated_plate,transform_poly
    def flange(x,r=.68):
        mesh=perforated_plate(r*d,.43*diameter,.13*d,r*d*.79,.065*d,8)
        viewer.actor(transform_poly(mesh,xyz((x,0,0)),basis),'#a0adb5',key,opacity)
        for angle in np.linspace(0,2*np.pi,8,endpoint=False):
            y,z=r*.79*np.cos(angle+np.pi/8),r*.79*np.sin(angle+np.pi/8)
            cylinder((x-.03,y,z),(x+.16,y,z),.043,'#566775')
    def annulus(a,b,outer,inner,tint=color):
        viewer.actor(swept_annulus([xyz(a),xyz(b)],[outer*d]*2,[inner*d]*2,sides=48),tint,key,opacity)
    if kind == 'closed':
        flange(0.,.65)
        x=np.linspace(.13,.56,25)
        radii=.5*np.sqrt(np.maximum(1-((x-.13)/.43)**2,.0001))
        viewer.actor(swept_annulus([xyz((v,0,0)) for v in x],d*radii,d*np.maximum(radii-.05,0.),sides=64),'#8a9eac',key,opacity)
    elif kind == 'matched':
        points=[xyz((f,0,0)) for f in np.linspace(0,4.,80)]
        poly=swept_annulus(points,[diameter*.5]*80,[diameter*.43]*80,sides=48)
        from vtk.util.numpy_support import vtk_to_numpy,numpy_to_vtk
        coordinates=vtk_to_numpy(poly.GetPoints().GetData())
        fraction=np.clip(((coordinates-point)@tangent)/(4*d),0,1)
        colors=np.empty((len(coordinates),4),dtype=np.uint8)
        colors[:,:3]=[34,151,120]; colors[:,3]=np.round(180*(1-fraction)**1.5*opacity)
        poly.GetPointData().SetScalars(numpy_to_vtk(colors,deep=True,array_type=vtk.VTK_UNSIGNED_CHAR))
        actor=viewer.actor(poly,color,key)
        actor.GetMapper().SetColorModeToDirectScalars(); actor.GetMapper().ScalarVisibilityOn()
    else:
        annulus((0,0,0),(.9,0,0),.5*port,.43*port,'#8194a3')
        flange(.3)
        if kind == 'open':
            box((2,0,-.7),(2.5,2,.1),'#819aaa')
            for center,lengths in [((3.2,0,.6),(.1,2,2.6)),((2,-1,.6),(2.5,.1,2.6)),((2,1,.6),(2.5,.1,2.6))]:
                box(center,lengths,'#b8c8d1',.27)
            wall=perforated_plate(0,.5*diameter,.1*d,rectangle=(2*d,1.4*d))
            viewer.actor(transform_poly(wall,xyz((.75,0,0)),basis),'#b8c8d1',key,opacity*.27)
            box((.8,0,1.3),(.1,2.,1.2),'#b8c8d1',.27)
            box((2,0,.1),(2.3,1.8,1.45),'#318fb8',.37)
            box((2,0,.84),(2.3,1.8,.025),'#66c6e6',.8)
            for x in (1.1,2.9):
                for y in (-.7,.7): box((x,y,-1.),(.14,.14,.6),'#667d8c')
            box((2,0,-1.35),(2.7,2.2,.1),'#8596a0')
        elif kind == 'pressure':
            # End-suction centrifugal pump: axial suction, scroll casing,
            # tangential discharge, coupling and a separate finned motor.
            cylinder((.85,0,0),(1.5,0,0),.6)
            cylinder((1.5,0,0),(2.15,0,0),.95)
            theta=np.linspace(0,1.8*np.pi,64)
            scroll=np.array([xyz((1.78,.72*np.cos(t),.72*np.sin(t))) for t in theta])
            radius=d*np.linspace(.12,.3,len(theta))
            viewer.actor(swept_annulus(scroll,radius,radius*.5,sides=24),color,key,opacity)
            cylinder((1.78,-.3,.7),(1.78,-.3,1.65),.29)
            cylinder((1.78,-.3,1.65),(1.78,-.3,1.79),.43,'#a0adb5')
            cylinder((2.15,0,0),(2.75,0,0),.16,'#b6c1ca')
            cylinder((2.38,0,0),(2.58,0,0),.3,'#d5b765')
            cylinder((2.8,0,0),(4.4,0,0),.63,'#536f84')
            for x in np.linspace(2.9,4.15,9): cylinder((x,0,0),(x+.04,0,0),.7,'#405c72')
            cylinder((4.4,0,0),(4.65,0,0),.65,'#405465')
            box((3.5,0,.78),(.55,.5,.28),'#617b8e')
            box((2.7,0,-1.15),(4.2,2.,.2),'#526777')
            for x in (1.6,3.4): box((x,0,-.85),(.5,1.2,.5),'#526777')
        elif kind == 'volume_velocity':
            box((1.2,0,0),(.8,2.1,1.4),'#b18b58')
            for y in (-.65,0,.65):
                cylinder((1.6,y,0),(2.8,y,0),.26,'#9a829e')
                cylinder((2.8,y,0),(3.65,y,0),.12,'#c1cbd3')
                cylinder((1.2,y,.7),(1.2,y,.95),.17,'#b18b58')
            box((4.05,0,0),(.8,2.2,1.5),'#657d92')
            cylinder((4.05,-1.4,0),(4.05,-1.12,0),.65,'#8a6fa0')
            box((2.75,0,-1.),(4.4,2.5,.22),'#526777')
        else:
            box((2.1,0,0),(2.5,2.,2.),'#303b49')
            box((2.1,-1.015,.1),(1.8,.03,1.45),'#697c8e')
            box((2.68,-1.045,.15),(.045,.055,.4),'#c4cdd3')
            for x in np.linspace(1.35,2.6,6): box((x,-1.04,-.5),(.07,.025,.18),'#263240')
            for x in (1.25,2.95):
                for y in (-.75,.75): box((x,y,-1.25),(.16,.16,.5),'#566775')
    if viewer.show_boundary_labels:
        text = vtk.vtkBillboardTextActor3D()
        text.SetInput(f'N{node} · '+('默认 ' if default else '')+BOUNDARIES[kind])
        text.SetPosition(*xyz((1.4,0,2.25 if kind == 'open' else 1.6)))
        prop = text.GetTextProperty()
        font = Path('C:/Windows/Fonts/msyh.ttc')
        if font.exists():
            prop.SetFontFamily(vtk.VTK_FONT_FILE)
            prop.SetFontFile(str(font))
        prop.SetFontSize(13)
        prop.SetColor(.2,.3,.4)
        text.PickableOff()
        viewer.renderer.AddActor(text)


def draw_boundaries(viewer, project, model, positions, preview=False):
    if not viewer.show_boundaries:
        return
    links = {n: [] for n in model.nodes}
    for e in model.elements:
        links[e.start].append((e.end,e.section.outer_diameter))
        links[e.end].append((e.start,e.section.outer_diameter))
    boundaries = {b['node']: b for b in project.data.get('acoustic', {}).get('boundaries', [])}
    if project.data.get('acoustic'):
        for node, neighbours in links.items():
            if len(neighbours) == 1 and node not in boundaries:
                boundaries[node] = dict(node=node, type='closed', default=True)
    viewer.boundary_positions = {}
    for node, boundary in boundaries.items():
        point = np.asarray(positions.get(node, project.point(node)))
        neighbours = links.get(node, [])
        if len(neighbours) == 1:
            other, diameter = neighbours[0]
            tangent = point-positions.get(other, model.nodes[other])
        else:
            # Sources at internal junctions are drawn as a side connection.
            tangent = np.array([0.,0.,1.])
            diameter = neighbours[0][1] if neighbours else project.port_section(node)['outer_diameter']
        if np.linalg.norm(tangent) < 1e-12:
            tangent = np.array([1.,0.,0.])
        viewer.boundary_positions[node] = point.copy()
        draw_boundary(viewer, node, boundary['type'], point, tangent, diameter, boundary.get('default',False), preview, boundary.get('display_scale',1.), boundary.get('display_rotation',0.))
