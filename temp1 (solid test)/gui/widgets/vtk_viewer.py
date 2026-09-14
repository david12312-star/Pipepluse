import pyvista as pv
import numpy as np
from pyvistaqt import QtInteractor
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QComboBox, QHBoxLayout, QLabel
from PyQt6.QtCore import pyqtSignal
import vtk
import uuid

class VTKViewer(QWidget):
    bc_picked_signal = pyqtSignal(str, str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0) 
        
        toolbar_layout = QHBoxLayout()
        toolbar_layout.setContentsMargins(10, 5, 10, 5)
        toolbar_layout.addWidget(QLabel("视图模式:"))

        self.view_combo = QComboBox()
        self.view_combo.addItems(["3D 实体渲染", "3D 线框模型", "3D 有限元网格"])
        self.view_combo.currentIndexChanged.connect(self.refresh_scene)
        
        toolbar_layout.addWidget(self.view_combo)
        toolbar_layout.addStretch()
        self.layout.addLayout(toolbar_layout)

        self.plotter = QtInteractor(self)
        self.layout.addWidget(self.plotter.interactor)
        
        self.outer_mesh = self.inner_mesh = self.fem_grid = None
        self.fem_nodes = self.centerline = None
        self.step_size = 0.2
        self.pipe_r_out = 1.0 
        
        self.outer_actor = self.inner_actor = self.mesh_actor = None
        self.hover_actor = None
        self.hover_cell_id = -1
        
        self.bc_actors = {'fixed': {}, 'force': {}}
        self.picking_mode = None 
        
        self.plotter.iren.add_observer("MouseMoveEvent", self._on_mouse_move)
        self.plotter.iren.add_observer("LeftButtonPressEvent", self._on_mouse_click)
        
        self._setup_initial_scene()

    def _setup_initial_scene(self):
        self.plotter.set_background("white")
        self.plotter.add_axes(line_width=3) 
        self.plotter.reset_camera()

    def update_pipe_meshes(self, outer_mesh, inner_mesh, centerline, step_size, r_out):
        self.outer_mesh = outer_mesh
        self.inner_mesh = inner_mesh
        self.centerline = centerline
        self.step_size = step_size
        self.pipe_r_out = r_out
        if self.view_combo.currentIndex() == 2:
            self.view_combo.setCurrentIndex(0)
        else:
            self.refresh_scene()

    def update_fem_mesh(self, nodes, cells, cell_types):
        self.fem_nodes = nodes
        self.fem_grid = pv.UnstructuredGrid(cells, cell_types, nodes)
        self.view_combo.setCurrentIndex(2)

    def enable_picking(self, mode):
        self.picking_mode = mode
        self.hover_cell_id = -1

    def disable_picking(self):
        self.picking_mode = None
        self.hover_cell_id = -1
        if self.hover_actor:
            self.plotter.remove_actor(self.hover_actor)
            self.hover_actor = None
            self.plotter.render()

    def _on_mouse_move(self, obj, event):
        if self.picking_mode is None or self.fem_grid is None: return
        
        click_pos = self.plotter.iren.get_event_position()
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.005) 
        picker.Pick(click_pos[0], click_pos[1], 0, self.plotter.renderer)
        cell_id = picker.GetCellId()
        
        if cell_id != -1 and cell_id != self.hover_cell_id:
            self.hover_cell_id = cell_id
            hover_cell = self.fem_grid.extract_cells(cell_id)
            if self.hover_actor: self.plotter.remove_actor(self.hover_actor)
            # 必须加 reset_camera=False 防止视角乱跳
            self.hover_actor = self.plotter.add_mesh(hover_cell, color='red', opacity=0.8, reset_camera=False)
            self.plotter.render() 
        elif cell_id == -1:
            self.hover_cell_id = -1
            if self.hover_actor:
                self.plotter.remove_actor(self.hover_actor)
                self.hover_actor = None
                self.plotter.render()

    def _on_mouse_click(self, obj, event):
        if self.picking_mode is None or self.fem_grid is None: return
        if self.hover_cell_id != -1:
            cell = self.fem_grid.extract_cells(self.hover_cell_id)
            self._process_picked_cell(cell)
            self.disable_picking()

    def _process_picked_cell(self, cell):
        uid = str(uuid.uuid4())[:8]
        cell_center = np.array(cell.center)

        # 核心算法：点到空间多线段的完美投影算法
        min_dist = float('inf')
        p_center = cell_center
        vec = np.array([0, 0, 1])

        for i in range(len(self.centerline) - 1):
            A = self.centerline[i]
            B = self.centerline[i+1]
            AB = B - A
            AB_len_sq = np.dot(AB, AB)
            if AB_len_sq < 1e-12: continue
            
            AP = cell_center - A
            t = np.dot(AP, AB) / AB_len_sq
            t = np.clip(t, 0.0, 1.0) # 限制在线段内部
            proj = A + t * AB
            dist = np.linalg.norm(cell_center - proj)
            
            if dist < min_dist:
                min_dist = dist
                p_center = proj
                vec = AB / np.sqrt(AB_len_sq)

        # --- 模式 1: 固定约束 (管夹套圈，找圆环) ---
        if self.picking_mode == 'fixed':
            vec_to_nodes = self.fem_nodes - p_center
            proj_dist = np.abs(np.dot(vec_to_nodes, vec))
            ring_node_indices = np.where(proj_dist < (self.step_size * 0.6))[0]
            
            clamp = pv.Cylinder(center=p_center, direction=vec, radius=self.pipe_r_out * 1.05, height=self.step_size * 1.5, resolution=36)
            actor = self.plotter.add_mesh(clamp, color="silver", opacity=0.9, specular=0.5, reset_camera=False)
            self.bc_actors['fixed'][uid] = actor
            
            self.bc_picked_signal.emit(uid, 'fixed', {'nodes': ring_node_indices.tolist()})

        # --- 模式 2: 外部激励 (单单元受力，找箭头) ---
        elif self.picking_mode == 'force':
            outward_vec = cell_center - p_center
            outward_vec = outward_vec / (np.linalg.norm(outward_vec) + 1e-12)
            
            start_pt = cell_center + outward_vec * (self.pipe_r_out * 1.5)
            arrow = pv.Arrow(start=start_pt, direction=-outward_vec, scale=self.pipe_r_out * 1.5)
            actor = self.plotter.add_mesh(arrow, color="red", reset_camera=False)
            self.bc_actors['force'][uid] = actor
            
            pts = cell.points
            node_ids = []
            for p in pts:
                d = np.linalg.norm(self.fem_nodes - p, axis=1)
                node_ids.append(int(np.argmin(d)))
            
            self.bc_picked_signal.emit(uid, 'force', {'nodes': list(set(node_ids))})

    def remove_bc_actor(self, mode, uid):
        if uid in self.bc_actors[mode]:
            self.plotter.remove_actor(self.bc_actors[mode][uid])
            del self.bc_actors[mode][uid]
            self.plotter.render()

    def set_bc_visibility(self, mode, visible):
        for actor in self.bc_actors[mode].values():
            actor.SetVisibility(visible)
        self.plotter.render()

    def refresh_scene(self, index=None):
        if self.outer_actor: self.plotter.remove_actor(self.outer_actor)
        if self.inner_actor: self.plotter.remove_actor(self.inner_actor)
        if self.mesh_actor:  self.plotter.remove_actor(self.mesh_actor)
            
        self.outer_actor = self.inner_actor = self.mesh_actor = None
        mode = self.view_combo.currentIndex()

        if mode in [0, 1] and self.outer_mesh and self.inner_mesh:
            style = 'surface' if mode == 0 else 'wireframe'
            op_out, op_in = (0.75, 1.0) if mode == 0 else (0.2, 0.1)
            show_e = (mode == 1)

            self.outer_actor = self.plotter.add_mesh(self.outer_mesh, color="#5a869a", opacity=op_out, style=style, smooth_shading=True, show_edges=show_e, specular=0.3, reset_camera=False)
            self.inner_actor = self.plotter.add_mesh(self.inner_mesh, color="#757575", opacity=op_in, style=style, smooth_shading=True, show_edges=show_e, reset_camera=False)

        elif mode == 2 and self.fem_grid is not None:
            self.mesh_actor = self.plotter.add_mesh(self.fem_grid, show_edges=True, edge_color="black", color="lightblue", opacity=0.9, reset_camera=False)