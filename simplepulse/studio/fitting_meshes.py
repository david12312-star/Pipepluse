"""Perforated flange plates and detailed equipment silhouettes (display only)."""
import numpy as np
import vtk


def transform_poly(poly,origin,basis):
    matrix=vtk.vtkMatrix4x4()
    for i in range(3):
        for j in range(3): matrix.SetElement(i,j,float(basis[i,j]))
        matrix.SetElement(i,3,float(origin[i]))
    transform=vtk.vtkTransform(); transform.SetMatrix(matrix)
    f=vtk.vtkTransformPolyDataFilter(); f.SetInputData(poly); f.SetTransform(transform); f.Update()
    out=vtk.vtkPolyData(); out.DeepCopy(f.GetOutput()); return out


def perforated_plate(radius,bore,thickness,pcd=0.,hole=0.,count=0,rectangle=None):
    points,lines=vtk.vtkPoints(),vtk.vtkCellArray()
    def contour(yz):
        ids=[points.InsertNextPoint(0,float(y),float(z)) for y,z in yz]
        for i in range(len(ids)):
            lines.InsertNextCell(2); lines.InsertCellPoint(ids[i]); lines.InsertCellPoint(ids[(i+1)%len(ids)])
    def circle(center,r,reverse=False):
        theta=np.linspace(0,2*np.pi,64,endpoint=False)
        if reverse: theta=theta[::-1]
        return np.array(center)+r*np.column_stack((np.cos(theta),np.sin(theta)))
    if rectangle:
        w,h=rectangle
        contour([(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)])
    else: contour(circle((0,0),radius))
    if bore>0: contour(circle((0,0),bore,True))
    for i in range(count):
        theta=(i+.5)*2*np.pi/count
        contour(circle((pcd*np.cos(theta),pcd*np.sin(theta)),hole,True))
    poly=vtk.vtkPolyData(); poly.SetPoints(points); poly.SetLines(lines)
    tri=vtk.vtkContourTriangulator(); tri.SetInputData(poly); tri.Update()
    extrude=vtk.vtkLinearExtrusionFilter(); extrude.SetInputData(tri.GetOutput())
    extrude.SetExtrusionTypeToVectorExtrusion(); extrude.SetVector(1,0,0); extrude.SetScaleFactor(thickness)
    extrude.CappingOn(); extrude.Update()
    clean=vtk.vtkCleanPolyData(); clean.SetInputData(extrude.GetOutput()); clean.Update()
    return clean.GetOutput()


def draw_fitting(viewer,component,points,diameter,inner_diameter):
    from .viewer import swept_annulus
    profile=component.get('profile',{}); kind=component['type']; cid=component['id']
    start,end=points[0],points[-1]; axis=end-start; length=np.linalg.norm(axis); axis/=length
    ref=np.eye(3)[np.argmin(abs(axis))]; side=np.cross(axis,ref); side/=np.linalg.norm(side)
    up=np.cross(axis,side); basis=np.column_stack((axis,side,up))
    key=('component',cid)
    if kind=='flange':
        d=profile.get('flange_diameter',diameter*1.8)
        t=profile.get('flange_thickness',min(length*.35,diameter*.22))
        hub=profile.get('hub_diameter',diameter*1.2)
        hole=profile.get('bolt_diameter',diameter*.14)
        pcd=profile.get('bolt_circle',d*.8)
        count=profile.get('bolt_count',8)
        mesh=perforated_plate(d/2,inner_diameter/2,t,pcd/2,hole/2,count)
        viewer.actor(transform_poly(mesh,start,basis),'#9aa8b2',key)
        if profile.get('variant','WN')!='PL' and length>t:
            viewer.actor(swept_annulus([start+t*axis,end],[hub/2,diameter/2],[inner_diameter/2]*2,sides=48),'#8b9eac',key)
        return
    if kind=='expansion_joint':
        n=profile.get('bellows_count',8)
        radius=profile.get('bellows_diameter',diameter*1.3)/2
        fractions=np.linspace(.12,.88,max(80,n*16))
        radii=diameter/2+(radius-diameter/2)*(.5-.5*np.cos((fractions-.12)/.76*n*2*np.pi))
        chain=start+fractions[:,None]*(end-start)
        viewer.actor(swept_annulus(chain,radii,np.maximum(radii-diameter*.035,inner_diameter/2),sides=48),'#a2abb4',key)
        for a,b in [(0.,.1),(.9,1.)]:
            viewer.actor(swept_annulus([start+a*axis*length,start+b*axis*length],[diameter*.7]*2,[inner_diameter/2]*2),'#8998a4',key)
        return
    if kind=='valve':
        center=(start+end)/2
        radius=profile.get('body_diameter',diameter*1.6)/2
        viewer.sphere(center,radius,'#718e82',key)
        stem_end=center+up*radius*2
        from .viewer import line_polydata
        tube=vtk.vtkTubeFilter(); tube.SetInputData(line_polydata([[center,stem_end]])); tube.SetRadius(diameter*.07); tube.SetNumberOfSides(16); tube.Update()
        viewer.actor(tube.GetOutput(),'#bcc5cc',key)
        theta=np.linspace(0,2*np.pi,65)
        rw=profile.get('handwheel_diameter',diameter*2)/2
        ring=stem_end+rw*(np.cos(theta)[:,None]*axis+np.sin(theta)[:,None]*side)
        tube.SetInputData(line_polydata([ring,[ring[0],ring[32]],[ring[16],ring[48]]])); tube.SetRadius(diameter*.04); tube.Update()
        viewer.actor(tube.GetOutput(),'#cd6551',key)
