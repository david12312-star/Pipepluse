import json
import os
from PyQt6.QtWidgets import (QMainWindow, QWidget, QStatusBar, QProgressBar, 
                             QMessageBox, QFileDialog, QApplication)
from PyQt6.QtCore import Qt

from gui.widgets.tree_dock import ModelTreeDock
from gui.widgets.prop_panel import PropertyPanelDock
from gui.widgets.vtk_viewer import VTKViewer
from gui.dialogs.cross_section_dialog import CrossSectionDialog
from gui.threads.solver_thread import SolverThread

from core.geometry.pipe_builder import PipePathBuilder
from core.geometry.cad_io import ProjectIO
from core.meshing.gmsh_engine import MeshEngine 
from core.meshing.mesh_io import MeshIO

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PipeFEM Studio - 三维输流管道流固耦合分析")
        self.resize(1200, 800)
        self.pipe_builder = PipePathBuilder()
        self.fem_nodes = None
        self._init_ui()

    def _init_ui(self):
        # ==========================================
        # 菜单栏
        # ==========================================
        menubar = self.menuBar()
        file_menu = menubar.addMenu("文件 (&F)")
        
        file_menu.addAction("新建工程", self.new_project)
        file_menu.addSeparator()
        
        file_menu.addAction("打开算例 (Import JSON)...", self.import_project)
        file_menu.addAction("保存算例 (Export JSON)...", self.export_project)
        file_menu.addSeparator()
        
        file_menu.addAction("导入几何/网格 (Import Mesh/STL)...", self.import_mesh)
        file_menu.addAction("导出为 3D 几何 (Export STL)...", self.export_stl)
        file_menu.addAction("导出计算网格 (Export Mesh)...", self.export_mesh)
        file_menu.addSeparator()
        
        file_menu.addAction("退出", self.close)

        solve_menu = menubar.addMenu("求解 (&S)")
        solve_menu.addAction("执行频响分析", self.start_solving)

        # ==========================================
        # 核心部件
        # ==========================================
        self.vtk_viewer = VTKViewer(self)
        self.setCentralWidget(self.vtk_viewer)

        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)
        self.statusBar.showMessage("系统就绪")
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(200)
        self.progress_bar.hide()
        self.statusBar.addPermanentWidget(self.progress_bar)

        self.tree_dock = ModelTreeDock("模型导航树", self)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tree_dock)

        self.prop_dock = PropertyPanelDock("属性配置", self)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.prop_dock)

        # ==========================================
        # 信号与槽连接
        # ==========================================
        self.tree_dock.tree_widget.itemClicked.connect(self.on_tree_node_clicked)
        self.prop_dock.btn_add_segment.clicked.connect(self.handle_add_segment)
        self.prop_dock.btn_delete_last.clicked.connect(self.handle_delete_last)
        self.prop_dock.btn_config_cross.clicked.connect(self.show_cross_section_dialog)

        # 边界条件交互：绑定鼠标拾取按钮
        self.prop_dock.btn_pick_fixed.clicked.connect(lambda: self.activate_picking('fixed'))
        self.prop_dock.btn_pick_force.clicked.connect(lambda: self.activate_picking('force'))

        self.prop_dock.btn_del_fixed.clicked.connect(lambda: self.delete_bc('fixed'))
        self.prop_dock.btn_del_force.clicked.connect(lambda: self.delete_bc('force'))
        
        self.prop_dock.chk_show_fixed.stateChanged.connect(lambda state: self.vtk_viewer.set_bc_visibility('fixed', state == Qt.CheckState.Checked.value))
        self.prop_dock.chk_show_force.stateChanged.connect(lambda state: self.vtk_viewer.set_bc_visibility('force', state == Qt.CheckState.Checked.value))
        
        self.vtk_viewer.bc_picked_signal.connect(self.on_bc_picked)
        
        # 用于存放所有边界条件数据的全局字典
        self.boundary_conditions = {'fixed': {}, 'force': {}}

    # ==========================================
    # 文件导入/导出
    # ==========================================
    def export_project(self):
        filepath, _ = QFileDialog.getSaveFileName(self, "保存工程文件", "", "JSON (*.json);;All (*)")
        if filepath:
            try:
                try: radius = float(self.prop_dock.edit_bending_radius.text())
                except: radius = 1.0
                ProjectIO.export_to_json(filepath, self.pipe_builder.nodes, self.pipe_builder.cross_data, radius)
                self.statusBar.showMessage(f"工程已保存: {filepath}", 5000)
            except Exception as e:
                QMessageBox.critical(self, "保存失败", str(e))

    def import_project(self):
        filepath, _ = QFileDialog.getOpenFileName(self, "打开工程文件", "", "JSON (*.json);;All (*)")
        if filepath:
            try:
                nodes, cross, r = ProjectIO.import_from_json(filepath)
                self.pipe_builder.nodes = nodes
                self.pipe_builder.update_cross_section(cross)
                self.prop_dock.edit_bending_radius.setText(str(r))
                self._update_3d_view()
                self.statusBar.showMessage(f"成功导入工程: {filepath}", 5000)
            except Exception as e:
                QMessageBox.critical(self, "读取失败", f"文件格式损坏或不匹配:\n{str(e)}")

    def export_stl(self):
        filepath, _ = QFileDialog.getSaveFileName(self, "导出 STL", "", "STL (*.stl);;All (*)")
        if filepath:
            try:
                try: r = float(self.prop_dock.edit_bending_radius.text())
                except: r = 1.0
                outer, inner = self.pipe_builder.generate_meshes(r)
                ProjectIO.export_to_stl(filepath, outer, inner)
                self.statusBar.showMessage(f"STL 模型已导出: {filepath}", 5000)
            except Exception as e:
                QMessageBox.critical(self, "导出失败", str(e))

    def export_mesh(self):
        """将生成的 3D 有限元网格导出为标准 CAE 文件"""
        fem_grid = self.vtk_viewer.fem_grid
        
        if fem_grid is None:
            QMessageBox.warning(self, "无法导出", "当前没有生成有限元网格，请先执行网格划分！")
            return
            
        filepath, selected_filter = QFileDialog.getSaveFileName(
            self, 
            "导出有限元计算网格", 
            "", 
            "Gmsh Files (*.msh);;VTU Files (*.vtu);;Abaqus INP Files (*.inp);;All Files (*)"
        )
        
        if filepath:
            try:
                if filepath.endswith('.inp') or 'INP' in selected_filter:
                    MeshIO.export_inp(filepath, fem_grid)
                    fmt_name = "Abaqus INP"
                elif filepath.endswith('.msh') or 'Gmsh' in selected_filter:
                    MeshIO.export_msh(filepath, fem_grid)
                    fmt_name = "Gmsh MSH"
                else:
                    MeshIO.export_vtu(filepath, fem_grid)
                    fmt_name = "VTK VTU"
                    
                self.statusBar.showMessage(f"网格已成功导出为 {fmt_name} 格式: {filepath}", 8000)
                QMessageBox.information(self, "导出成功", f"3D 网格已成功导出！\n文件路径: {filepath}")
                
            except Exception as e:
                QMessageBox.critical(self, "导出失败", f"网格导出过程中发生错误:\n{str(e)}")

    def import_mesh(self):
        """导入外部独立网格文件 (.msh, .inp, .vtu 等)"""
        filepath, _ = QFileDialog.getOpenFileName(
            self, 
            "导入计算网格", 
            "", 
            "Mesh Files (*.msh *.vtu *.inp);;Gmsh Files (*.msh);;VTU Files (*.vtu);;Abaqus INP Files (*.inp);;All Files (*)"
        )
        if filepath:
            self.statusBar.showMessage(f"正在读取网格文件: {filepath}...")
            # 防止 UI 卡死
            from PyQt6.QtWidgets import QApplication
            QApplication.processEvents()
            
            try:
                # 调用 MeshIO 读取外部网格
                fem_grid, nodes, cells, cell_types = MeshIO.import_mesh(filepath)
                
                # 1. 挂载到内存池
                self.fem_nodes = nodes
                
                # 2. 推送到 3D 视图渲染
                self.vtk_viewer.update_fem_mesh(nodes, cells, cell_types)
                
                # 清除掉之前的几何模型和约束 (因为外来网格不一定匹配现有管道几何)
                self.pipe_builder.nodes = [] 
                self.boundary_conditions = {'fixed': {}, 'force': {}}
                self.prop_dock.list_fixed.clear()
                self.prop_dock.list_force.clear()
                
                num_nodes = len(nodes)
                num_elems = len(cell_types)
                self.statusBar.showMessage(f"成功导入网格 (节点: {num_nodes}, 单元: {num_elems})", 5000)
                QMessageBox.information(self, "导入成功", f"成功导入 3D 网格！\n\n节点总数: {num_nodes}\n实体单元数: {num_elems}")
                
            except Exception as e:
                QMessageBox.critical(self, "导入失败", f"网格读取失败，格式不支持或文件已损坏:\n{str(e)}")

    # ==========================================
    # 交互与网格生成
    # ==========================================
    def on_tree_node_clicked(self, item, column):
        node_name = item.text(column)
        self.statusBar.showMessage(f"当前选中: {node_name}")
        self.prop_dock.switch_panel_by_name(node_name)

        if node_name == "生成网格 (Generate Mesh)":
            self.generate_mesh_action()

        

    def generate_mesh_action(self):
        """核心：提取物理尺寸，调用动态挤出引擎生成结构化六面体网格"""
        try:
            size_max = float(self.prop_dock.edit_size_max.text())
            size_min = float(self.prop_dock.edit_size_min.text())
            longitudinal_size = float(self.prop_dock.edit_longitudinal_size.text())
            if size_max <= 0 or size_min <= 0 or longitudinal_size <= 0:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, "参数错误", "请输入有效的正实数作为网格尺寸！")
            return
            
        nodes = self.pipe_builder.nodes
        if len(nodes) < 2:
            QMessageBox.warning(self, "几何缺失", "当前没有几何模型！")
            return

        # 唤醒界面底部的进度条
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.statusBar.showMessage("准备初始化 Gmsh...")
        
        try:
            try: 
                radius = float(self.prop_dock.edit_bending_radius.text())
            except ValueError: 
                radius = 1.0
            
            # 计算截面尺寸
            cross = self.pipe_builder.cross_data
            r_out = cross['d_out'] / 2.0
            r_in = r_out - cross['t']
            if r_in < 0: r_in = 0.0

            # 组装传给底层的配置字典
            mesh_config = {
                'size_max': size_max,
                'size_min': size_min,
                'longitudinal_size': longitudinal_size
            }

            # 定义实时回调函数，用于更新主界面的进度条
            def update_mesh_progress(val, msg):
                self.progress_bar.setValue(val)
                self.statusBar.showMessage(msg)
                # 强制刷新 Qt 事件循环，防止 UI 在生成大网格时假死
                QApplication.processEvents()

            # 调用全新的挤出网格引擎
            node_coords, cells, cell_types = MeshEngine.generate_3d_mesh(
                path_points=nodes, 
                r_out=r_out, 
                r_in=r_in, 
                mesh_config=mesh_config, 
                bend_radius=radius,
                progress_callback=update_mesh_progress
            )
            
            self.fem_nodes = node_coords
            self.vtk_viewer.update_fem_mesh(node_coords, cells, cell_types)
            
            # 结束进度条
            self.progress_bar.setValue(100)
            self.progress_bar.hide()
            
            num_nodes = len(node_coords)
            num_elems = len(cell_types)
            QMessageBox.information(
                self, "3D 网格划分成功", 
                f"成功生成完美结构化六面体网格！\n\n节点总数: {num_nodes}\n实体单元数: {num_elems}"
            )
            self.statusBar.showMessage(f"网格划分完成 (节点: {num_nodes}, 单元: {num_elems})")
            
        except Exception as e:
            self.progress_bar.hide()
            QMessageBox.critical(self, "网格划分失败", f"Gmsh 挤出引擎出错:\n{str(e)}")

    def show_cross_section_dialog(self):
        dialog = CrossSectionDialog(self.pipe_builder.cross_data, self)
        if dialog.exec():
            new_data = dialog.get_data()
            if new_data['t'] >= new_data['d_out'] / 2:
                QMessageBox.warning(self, "错误", "壁厚过大，内径不能小于0！")
                return
            self.pipe_builder.update_cross_section(new_data)
            self.statusBar.showMessage(f"截面已确认: 外径={new_data['d_out']}m")
            if len(self.pipe_builder.nodes) > 1:
                self._update_3d_view()

    def _update_3d_view(self):
        if len(self.pipe_builder.nodes) < 2: return
        try: r = float(self.prop_dock.edit_bending_radius.text())
        except: r = 1.0
        outer, inner = self.pipe_builder.generate_meshes(bending_radius=r)
        
        path_points = self.pipe_builder._create_filleted_path(self.pipe_builder.nodes, r)
        step_size = float(self.prop_dock.edit_longitudinal_size.text()) if hasattr(self.prop_dock, 'edit_longitudinal_size') else 0.2
        r_out = self.pipe_builder.cross_data['d_out'] / 2.0
        
        self.vtk_viewer.update_pipe_meshes(outer, inner, path_points, step_size, r_out)

    def handle_add_segment(self):
        try:
            dx = float(self.prop_dock.edit_dx.text())
            dy = float(self.prop_dock.edit_dy.text())
            dz = float(self.prop_dock.edit_dz.text())
            self.pipe_builder.add_segment(dx, dy, dz)
            self._update_3d_view()
            self.statusBar.showMessage(f"已添加管段: dx={dx}, dy={dy}, dz={dz}")
        except ValueError:
            QMessageBox.warning(self, "输入错误", "请输入有效的数字增量！")

    def handle_delete_last(self):
        self.pipe_builder.delete_last()
        self._update_3d_view()
        self.statusBar.showMessage("已撤销最后一个管段")

    def new_project(self):
        self.pipe_builder = PipePathBuilder()
        self.vtk_viewer.update_pipe_meshes(None, None)
        self.fem_nodes = None
        self.statusBar.showMessage("已新建工程", 3000)

    # ==========================================
    # 求解器预留接口
    # ==========================================
    

    def update_progress(self, percent, message):
        self.progress_bar.setValue(percent)
        self.statusBar.showMessage(message)

    def on_solve_finished(self, success, message):
        self.progress_bar.hide()
        self.statusBar.showMessage(message, 5000)
        QMessageBox.information(self, "求解完成", "频响分析计算完毕！请在后处理模块查看结果。")

    def on_solve_error(self, error_msg):
        self.progress_bar.hide()
        self.statusBar.showMessage("求解意外终止")
        QMessageBox.critical(self, "求解错误", f"发生错误：\n{error_msg}")


    def on_nodes_picked(self, node_indices, mode):
        count = len(node_indices)
        if mode == 'fixed':
            self.bc_fixed_nodes = node_indices
            self.prop_dock.lbl_fixed_status.setText(f"状态: 已选中 {count} 个约束节点")
            self.prop_dock.lbl_fixed_status.setStyleSheet("color: green;")
            self.statusBar.showMessage(f"成功设置管夹固定约束，共包含 {count} 个节点")
        else:
            self.bc_force_nodes = node_indices
            self.prop_dock.lbl_force_status.setText(f"状态: 已选中 {count} 个受力节点")
            self.prop_dock.lbl_force_status.setStyleSheet("color: green;")
            self.statusBar.showMessage(f"成功设置外部载荷作用圈，共包含 {count} 个节点")

    # 追加以下业务函数
    def activate_picking(self, mode):
        if self.fem_nodes is None:
            QMessageBox.warning(self, "尚未划分网格", "请先生成 3D 网格！")
            return
        # 强制切到网格视图才能拾取
        self.vtk_viewer.view_combo.setCurrentIndex(2)
        self.vtk_viewer.enable_picking(mode)
        self.statusBar.showMessage("正在拾取模式，鼠标悬停可预览单元，点击鼠标左键确认...")

    def on_bc_picked(self, uid, mode, data):
        count = len(data['nodes'])
        
        if mode == 'fixed':
            # 提取 6个 DOF 的勾选状态并存储
            bcs = {
                'ux': self.prop_dock.chk_ux.isChecked(),
                'uy': self.prop_dock.chk_uy.isChecked(),
                'uz': self.prop_dock.chk_uz.isChecked(),
                'rx': self.prop_dock.chk_rx.isChecked(),
                'ry': self.prop_dock.chk_ry.isChecked(),
                'rz': self.prop_dock.chk_rz.isChecked()
            }
            data['dof'] = bcs
            
            # 显示简要摘要
            active_dofs = [k.upper() for k, v in bcs.items() if v]
            item_text = f"[{uid}] 约束 {count}点 | 锁定: {','.join(active_dofs) if active_dofs else '无'}"
            self.prop_dock.list_fixed.addItem(item_text)
            
        else:
            # 提取 6个方向的力/力矩数值并存储
            forces = {
                'fx': float(self.prop_dock.edit_fx.text()),
                'fy': float(self.prop_dock.edit_fy.text()),
                'fz': float(self.prop_dock.edit_fz.text()),
                'mx': float(self.prop_dock.edit_mx.text()),
                'my': float(self.prop_dock.edit_my.text()),
                'mz': float(self.prop_dock.edit_mz.text())
            }
            data['force_vector'] = forces
            
            item_text = f"[{uid}] 载荷 | F=({forces['fx']},{forces['fy']},{forces['fz']})"
            self.prop_dock.list_force.addItem(item_text)
            
        # 永久保存到核心变量中，用于后续的矩阵求解
        self.boundary_conditions[mode][uid] = data
        self.statusBar.showMessage(f"边界条件已成功保存至内存池！")

    def delete_bc(self, mode):
        list_widget = self.prop_dock.list_fixed if mode == 'fixed' else self.prop_dock.list_force
        selected_items = list_widget.selectedItems()
        if not selected_items: return
        
        for item in selected_items:
            # 解析出 [UID] 里的字符
            uid = item.text().split(']')[0][1:]
            # 从数据字典删除
            if uid in self.boundary_conditions[mode]:
                del self.boundary_conditions[mode][uid]
            # 从 3D 视图移除
            self.vtk_viewer.remove_bc_actor(mode, uid)
            # 从 UI 列表移除
            list_widget.takeItem(list_widget.row(item))
    

    def start_solving(self):
        if self.fem_nodes is None:
            QMessageBox.warning(self, "尚未划分网格", "请先在左侧模型树点击「生成网格」完成三维剖分！")
            return
            
        # ==========================================
        # 核心新增：提取物理与求解参数，并生成配置文件
        # ==========================================
        try:
            # 动态判断用户选的是“个数模式”还是“频率范围模式”
            mode_type = "num_modes" if self.prop_dock.radio_num_modes.isChecked() else "freq_range"
            
            # 安全读取文本框内容
            num_modes_text = self.prop_dock.edit_num_modes.text()
            min_freq_text = self.prop_dock.edit_min_freq.text()
            max_freq_text = self.prop_dock.edit_max_freq.text()
            
            num_modes = int(num_modes_text) if num_modes_text.strip() else 6
            min_freq = float(min_freq_text) if min_freq_text.strip() else 0.0
            max_freq = float(max_freq_text) if max_freq_text.strip() else 100.0

            config_data = {
                "project_info": {
                    "mesh_path": "temp_mesh.msh"
                },
                "material": {
                    "youngs_modulus_E": float(self.prop_dock.edit_E.text()),
                    "poisson_ratio_nu": float(self.prop_dock.edit_v.text()),
                    # 【修正】：直接读取你原本材料面板里的密度参数
                    "density": float(self.prop_dock.edit_rho.text()) 
                },
                "cross_section": {
                    "d_out": float(self.pipe_builder.cross_data['d_out']),
                    "t": float(self.pipe_builder.cross_data['t'])
                },
                "solver_settings": {
                    "analysis_type": "modal",
                    "algorithm": self.prop_dock.combo_algorithm.currentText(),
                    "extraction_mode": mode_type,
                    "num_modes": num_modes,
                    "freq_range": [min_freq, max_freq]
                },
                "boundary_conditions": self.boundary_conditions
            }
            
            # 生成 JSON 文件到当前工作目录
            config_path = os.path.join(os.getcwd(), "solver_config.json")
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=4, ensure_ascii=False)
                
            self.statusBar.showMessage(f"求解配置文件已生成: {config_path}")

        except ValueError:
            QMessageBox.warning(self, "参数错误", "请输入有效的数字格式！")
            return
        except Exception as e:
            QMessageBox.critical(self, "配置生成失败", f"无法生成求解器配置:\\n{str(e)}")
            return

        # 启动进度条与后台求解线程
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        
        # 将生成的配置文件路径传给求解线程，方便它调用 FEniCSx 脚本
        self.solver_thread = SolverThread(config_path, self)
        self.solver_thread.progress_updated.connect(self.update_progress)
        self.solver_thread.computation_finished.connect(self.on_solve_finished)
        self.solver_thread.error_occurred.connect(self.on_solve_error)
        self.solver_thread.start()