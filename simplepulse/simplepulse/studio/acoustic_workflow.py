"""GUI actions for acoustic analysis on the existing editable project."""

from copy import deepcopy
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QTableWidgetItem

from ..acoustic import AcousticResult, assemble_acoustic, plot_acoustic
from ..model import positive
from ..project import Project
from ..coupled import CoupledResult, plot_coupled, vector_peak


class AcousticWorkflow:
    def acoustic_candidate(self, boundary=False, coupled=False):
        candidate = Project(self.project.data)
        density = candidate.data.get("fluid_density", 0.)
        positive(density, "流体密度")
        candidate.data["fluid_density"] = density
        if "speed_of_sound" not in candidate.data.get("acoustic", {}):
            raise ValueError("请先在属性页设置流体密度和声速")
        config = candidate.data.setdefault("acoustic", {})
        if not boundary:
            settings = self.acoustic.coupled_settings() if coupled else self.acoustic.settings()
            config["analysis"] = config.get("analysis", {}) | settings
        if boundary:
            item = self.acoustic.boundary()
            config["boundaries"] = [b for b in config.get("boundaries", []) if b["node"] != item["node"]]+[item]
        return candidate

    def apply_acoustic(self, boundary=False, coupled=False):
        try:
            candidate = self.acoustic_candidate(boundary, coupled=coupled)
            compiled = candidate.compile()
            if compiled.elements:
                assemble_acoustic(compiled)
            if not self.commit(candidate): return
            if boundary:
                self.boundaries_button.setChecked(True)
                self.viewer.renderer.ResetCamera()
                self.viewer.widget.GetRenderWindow().Render()
            self.acoustic.preview_note.setText("已应用声学设置；可继续选择节点添加边界，或开始计算。")
        except (ValueError, TypeError, KeyError) as exc:
            self.error(exc)

    def remove_acoustic_boundary(self):
        candidate = Project(self.project.data)
        config = candidate.data.get("acoustic", {})
        config["boundaries"] = [b for b in config.get("boundaries", []) if b["node"] != self.acoustic.node.currentData()]
        try:
            self.commit(candidate)
        except (ValueError, TypeError) as exc:
            self.error(exc)

    def load_acoustic_boundary(self):
        refreshing = self._refreshing
        self._refreshing = True
        self.acoustic.load_boundary(self.project)
        self._refreshing = refreshing

    def solve_acoustic(self, coupled=False):
        if not self.properties_panel.confirm_pending(): return
        if self.busy:
            return
        from .window import SolveWorker
        try:
            candidate = self.acoustic_candidate(coupled=coupled)
            compiled = candidate.compile()
            if not compiled.elements:
                raise ValueError("请先添加管路组件")
            if candidate.data != self.project.data:
                if not self.commit(candidate): return
            self.model = compiled
            self.invalidate()
            self.viewer.set_scene(self.project, self.model, acoustic=True)
            self.set_busy(True)
            self.statusBar().showMessage("正在装配声学矩阵并求解…")
            self.worker = SolveWorker(self.model, {}, self, acoustic=True)
            self.worker.solved.connect(self.solved)
            self.worker.failed.connect(self.solve_failed)
            self.worker.start()
        except (ValueError, TypeError, KeyError) as exc:
            self.set_busy(False)
            self.error(exc)

    def acoustic_solved(self, result):
        # Include generated FE nodes, not only persistent geometry vertices.
        for combo in (self.acoustic.observation, self.acoustic.coupled_observation):
            previous = combo.currentData()
            combo.blockSignals(True); combo.clear()
            for node in result.node_ids:
                xyz=self.model.nodes[node]
                combo.addItem(f'N{node} ({xyz[0]:.4g}, {xyz[1]:.4g}, {xyz[2]:.4g})',node)
            combo.setCurrentIndex(max(0,combo.findData(previous)))
            combo.blockSignals(False)
        self.table.blockSignals(True)
        harmonic = result.analysis == "harmonic"
        coupled = isinstance(result, CoupledResult)
        self.table.setColumnCount(5 if coupled else 4)
        self.table.setHorizontalHeaderLabels(['频点', '频率 / Hz', '最大位移幅值 / mm', '最大振动速度 / mm/s', '相对残差'] if coupled else ["频点" if harmonic else "阶次", "频率 / Hz", "最大声压 / Pa" if harmonic else "类型", "相对残差"])
        if coupled:
            u_peak = vector_peak(result.displacements[:, :3])
            v_peak = vector_peak(result.velocities[:, :3])
        self.table.blockSignals(True)
        self.table.setRowCount(len(result.frequencies_hz))
        for i, f in enumerate(result.frequencies_hz):
            kind = f"{np.max(abs(result.pressures[:, i])):.5g}" if harmonic else ("常压零模态" if result.zero_modes[i] else "声学")
            if coupled:
                kind = f'{np.max(u_peak[:, i])*1000:.5g}'
            residual = max(result.relative_residuals[i], result.structural_residuals[i]) if coupled else result.relative_residuals[i]
            row_values = (str(i+1), f"{f:.6f}", kind, f'{np.max(v_peak[:, i])*1000:.5g}', f"{residual:.2e}") if coupled else (str(i+1), f"{f:.6f}", kind, f"{residual:.2e}")
            for j, value in enumerate(row_values):
                cell = QTableWidgetItem(value)
                if coupled and j in (2, 3):
                    peaks = u_peak if j == 2 else v_peak
                    node = result.node_ids[int(np.argmax(peaks[:, i]))]
                    cell.setToolTip(f'N{node} · 一个周期内矢量大小的最大值，非有效值')
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, j, cell)
        self.table.blockSignals(False)
        self.acoustic.plot.setEnabled(harmonic and not coupled)
        self.acoustic.coupled_plot.setEnabled(coupled)
        self.acoustic.postprocess.setEnabled(coupled)
        self.acoustic.locate_peak.setEnabled(coupled)
        self.acoustic.warnings.setText("\n".join(result.warnings))
        self.acoustic.coupled_warnings.setText("\n".join(result.warnings) if coupled else '请计算声固耦合以查看结构频响。')
        self.mode_label.setToolTip("\n".join(result.warnings))
        coupled = isinstance(result, CoupledResult)
        self.acoustic.plot.setText('查看声压频响曲线')
        self.amplitude.setEnabled(coupled)
        self.amplitude_slider.setEnabled(coupled)
        self.rotation_vectors.setEnabled(False)
        self.animate_button.setEnabled(True)
        self.table.selectRow(0)
        self.statusBar().showMessage(f"声学{'扫频' if harmonic else '模态'}完成：{len(result.frequencies_hz)} {'频点' if harmonic else '阶'}；最大残差 {np.max(result.relative_residuals):.2e}")
        if coupled:
            self.statusBar().showMessage(f'单向声固耦合完成：{len(result.frequencies_hz)} 个频点；结构最大残差 {np.max(result.structural_residuals):.2e}')

    def render_acoustic(self, factor):
        result = self.result
        shape = result.pressures[:, self.mode_index]
        limit = max(float(np.max(abs(shape))), np.finfo(float).tiny)
        harmonic = result.analysis == "harmonic"
        display = self.acoustic.coupled_display if isinstance(result, CoupledResult) else self.acoustic.display
        magnitude = harmonic and display.currentIndex() == 0 and not self.animation.isActive()
        if harmonic:
            values = abs(shape) if magnitude else np.real(shape*np.exp(1j*(self.phase-np.pi/2)))
            title = "p amplitude [Pa]" if magnitude else "p(t) [Pa]"
        else:
            values = factor*shape/limit
            limit, title = 1., "Normalized p"
        mapping = dict(zip(result.node_ids, values))
        displacement = None
        element_values = None
        actual_peak = 0.
        if isinstance(result, CoupledResult):
            u = result.displacements[:, :3, self.mode_index]
            actual_peak = float(np.max(vector_peak(u)))
            coords = np.array([self.model.nodes[n] for n in result.node_ids])
            span = max(float(np.max(np.ptp(coords, axis=0))), 1e-9)
            from ..postprocessing import deformation_scale
            scale = deformation_scale(self.deformation_mode.currentData(), self.amplitude.value(), span, actual_peak)
            editable_scale = self.deformation_mode.currentData() != 'actual'
            self.amplitude.setEnabled(editable_scale)
            self.amplitude_slider.setEnabled(editable_scale)
            self.amplitude.setToolTip('自动放大：1 将变形显示为管路尺寸的 10%。固定倍率：直接乘实际位移。真实比例：不放大。')
            instant = np.real(u*np.exp(1j*(self.phase-np.pi/2)))
            displacement = dict(zip(result.node_ids, scale*instant))
            selected = self.acoustic.coupled_display.currentIndex()
            self.acoustic.response_axis.setEnabled(selected in (2,3,4,6,7))
            self.acoustic.stress_component.setEnabled(selected == 5)
            peak_index = int(np.argmax(abs(shape)))
            self.result_peak = (self.model.nodes[result.node_ids[peak_index]], f'N{result.node_ids[peak_index]} | p {abs(shape[peak_index]):.5g} Pa')
            if selected in (2,3,4,6,7):
                if selected == 6:
                    quantity = result.displacements[:,3:,self.mode_index]
                    title, unit_scale = 'rotation peak [mrad]', 1000.
                elif selected == 7:
                    quantity = (result.reactions+result.spring_reactions)[:,:3,self.mode_index]
                    title, unit_scale = 'support force peak [N]', 1.
                else:
                    quantity = (result.displacements, result.velocities, result.accelerations)[selected-2][:,:3,self.mode_index]
                    title, unit_scale = ('u peak [mm]', 'v peak [mm/s]', 'a peak [mm/s2]')[selected-2], 1000.
                axis = self.acoustic.response_axis.currentIndex()
                values = (vector_peak(quantity) if axis == 0 else abs(quantity[:,axis-1]))*unit_scale
                title += ' | '+('resultant' if axis == 0 else 'XYZ'[axis-1])
                mapping = dict(zip(result.node_ids, values))
                limit, magnitude = max(float(np.max(values)), 1e-30), True
                peak_index = int(np.argmax(values))
                node = result.node_ids[peak_index]
                self.result_peak = (self.model.nodes[node]+displacement[node], f'N{node} | {values[peak_index]:.5g} | {title}')
            elif selected == 5:
                stress = abs(result.stresses[:,self.acoustic.stress_component.currentIndex(),self.mode_index])/1e6
                element_values = {tuple(nodes):float(stress[i]) if result.stress_valid[i] else None for i,nodes in enumerate(result.element_nodes)}
                mapping = {n:0. for n in result.node_ids}
                limit = max(float(np.max(stress[result.stress_valid], initial=0)), 1e-30)
                stress_label = ('Axial', 'Bending My', 'Bending Mz', 'Hoop inner', 'Torsion', 'Shear Fy', 'Shear Fz')[self.acoustic.stress_component.currentIndex()]
                title, magnitude = stress_label+' [MPa]', True
                if np.any(result.stress_valid):
                    peak_index = int(np.argmax(np.where(result.stress_valid,stress,-1)))
                    nodes = result.element_nodes[peak_index]
                    point = np.mean([self.model.nodes[n]+displacement[n] for n in nodes],axis=0)
                    self.result_peak = (point, f'E{peak_index+1} (N{nodes[0]}-N{nodes[1]}) | {stress[peak_index]:.5g} MPa')
                else:
                    self.result_peak = None
        self.viewer.set_scene(self.project, self.model, pressures=mapping, pressure_limit=limit,
                              pressure_title=title, acoustic=True, magnitude=magnitude, displacements=displacement,
                              element_values=element_values)
        self.last_displacements = displacement or {n: np.zeros(3) for n in result.node_ids}
        f = result.frequencies_hz[self.mode_index]
        text = f"峰值 {np.max(abs(shape)):.5g} Pa" if harmonic else "归一化声压（任意幅值）"
        self.mode_label.setText(f"声学 · {f:.5f} Hz · {text}")
        self.stats.setText(f"{len(result.node_ids)} 个声压自由度  /  {len(self.model.elements)} 个声学单元  |  色标：{'声压峰值/瞬时值（Pa）' if harmonic else '归一化声压'} · 管道几何不变形")
        if isinstance(result, CoupledResult):
            self.mode_label.setText(f'耦合 · {f:.3f} Hz')
            self.mode_label.setToolTip(f'最大位移幅值 {actual_peak*1000:.5g} mm；显示倍率 {scale:.6g}×，放大控制不改变计算结果。')
            node = result.node_ids[int(np.argmax(vector_peak(u)))]
            peak_text = self.result_peak[1] if self.result_peak else '此模型无适用普通管应力'
            self.stats.setText(f'实际最大位移 {actual_peak*1000:.6g} mm · N{node} · {f:.5g} Hz | 实际显示倍率 {scale:.6g}×\n云图峰值：{peak_text}'+(' · 灰色：应力不适用；单元中点分量，非等效应力' if selected == 5 else ''))
            self.stats.setWordWrap(True)
            self.viewer.set_result_caption(f'{f:.5g} Hz | max u = {actual_peak*1000:.6g} mm (N{node}) | deformation x{scale:.6g}\n{title} | '+('element midpoint; grey = N/A' if selected == 5 else 'peak phasors; not RMS'))
            if selected == 7:
                self.stats.setText(self.stats.text()+'\n反力仅作用于支撑节点；管面插值仅辅助定位，不代表沿管分布载荷。')

    def acoustic_display_changed(self):
        if isinstance(self.result, AcousticResult) and self.mode_displayed:
            self.render_mode(1.)

    def plot_acoustic_response(self):
        if not isinstance(self.result, AcousticResult) or self.result.analysis != "harmonic":
            return
        from .probe_dialog import ProbeDialog
        self.cancel_response_pick()
        previous=getattr(self,'acoustic_plot_dialog',None)
        if previous is not None:
            try: previous.close()
            except RuntimeError: pass
        from ..probes import node_probe
        combo = self.acoustic.coupled_observation if isinstance(self.result, CoupledResult) else self.acoustic.observation
        initial = node_probe(self.model, combo.currentData())
        self.acoustic_plot_dialog=ProbeDialog(self, initial_probe=initial)
        self.acoustic_plot_dialog.show()

    def cancel_response_pick(self, *_):
        if not hasattr(self, 'acoustic'): return
        for button in (self.acoustic.coupled_pick,self.acoustic.observation_pick):
            if button.isChecked(): button.setChecked(False)

    def start_response_pick(self, enabled, coupled):
        button = self.acoustic.coupled_pick if coupled else self.acoustic.observation_pick
        hint = self.acoustic.coupled_pick_hint if coupled else self.acoustic.observation_pick_hint
        if enabled:
            if not isinstance(self.result, AcousticResult) or self.result.analysis != 'harmonic' or isinstance(self.result, CoupledResult) != coupled:
                button.setChecked(False)
                hint.setText('请先完成本页的谐响应计算，再点击网格节点查看频响。')
                return
            if not self.model.elements:
                button.setChecked(False); hint.setText('请先建立管路。'); return
            other = self.acoustic.observation_pick if coupled else self.acoustic.coupled_pick
            other.setChecked(False)
            previous = getattr(self, 'acoustic_plot_dialog', None)
            if previous is not None:
                try: previous.close()
                except RuntimeError: pass
            self.animate_button.setChecked(False)
            self.response_pick_coupled = coupled
            self.response_hover_probe = None
            self.response_pick_previous_view = self.view_mode.currentIndex()
            self.viewer.set_probe_pick_enabled(True)
            self.view_mode.setCurrentIndex(self.view_mode.findData('mesh'))
            self.change_view()
            button.setText('取消选点')
            hint.setText('点击橙色网格节点直接查看频响；也可点击单元吸附最近节点。Esc 取消。')
        else:
            self.viewer.set_probe_pick_enabled(False)
            previous_view = getattr(self, 'response_pick_previous_view', None)
            self.response_pick_previous_view = None
            if previous_view is not None:
                self.view_mode.setCurrentIndex(previous_view)
                self.change_view()
            button.setText('三维选点')
            self.response_hover_probe = None
            self.viewer.show_probe_marker(getattr(self,'response_probe',None))
            hint.setText('已退出拾取；点击查看频响即可使用当前观测节点。')

    def preview_response_pick(self, cid, point):
        if not (self.acoustic.coupled_pick.isChecked() or self.acoustic.observation_pick.isChecked()): return
        from ..probes import pick_probe, locate_probe, node_probe
        coupled = self.response_pick_coupled
        hint = self.acoustic.coupled_pick_hint if coupled else self.acoustic.observation_pick_hint
        if cid < 0:
            self.response_hover_probe=None
            self.viewer.show_probe_marker(getattr(self,'response_probe',None))
            hint.setText('移到管道上预览节点；单击确定，Esc 取消。')
            return
        candidate=pick_probe(self.model,cid,point,self.viewer.display_positions,False)
        node,_,_,xyz,*_=locate_probe(self.model,candidate)
        candidate=node_probe(self.model,node)
        if candidate != getattr(self,'response_hover_probe',None):
            self.response_hover_probe=candidate
            self.viewer.show_probe_marker(candidate)
            hint.setText(f'候选 N{node} · ({xyz[0]:.5g}, {xyz[1]:.5g}, {xyz[2]:.5g}) m\n单击选定该节点')

    def commit_response_pick(self, cid, point):
        if not (self.acoustic.coupled_pick.isChecked() or self.acoustic.observation_pick.isChecked()): return
        self.preview_response_pick(cid,point)
        probe=getattr(self,'response_hover_probe',None)
        if probe is None: return
        from ..probes import locate_probe
        node,_,_,xyz,*_=locate_probe(self.model,probe)
        self.response_probe=probe
        for combo in (self.acoustic.observation,self.acoustic.coupled_observation):
            combo.blockSignals(True)
            if combo.findData(node)<0: combo.addItem(f'N{node} ({xyz[0]:.4g}, {xyz[1]:.4g}, {xyz[2]:.4g})',node)
            combo.setCurrentIndex(combo.findData(node)); combo.blockSignals(False)
        self.cancel_response_pick()
        for hint in (self.acoustic.coupled_pick_hint,self.acoustic.observation_pick_hint):
            hint.setText(f'已选 N{node} · ({xyz[0]:.5g}, {xyz[1]:.5g}, {xyz[2]:.5g}) m；直接查看频响。')
        if isinstance(self.result, AcousticResult) and self.result.analysis == 'harmonic':
            self.plot_acoustic_response()

    def response_node_changed(self, coupled):
        if getattr(self,'_refreshing',False) or not self.model.elements: return
        combo=self.acoustic.coupled_observation if coupled else self.acoustic.observation
        from ..probes import node_probe
        try: self.response_probe=node_probe(self.model,combo.currentData())
        except ValueError: return
        self.viewer.show_probe_marker(self.response_probe)

    def locate_result_peak(self):
        if not isinstance(self.result, CoupledResult) or not self.mode_displayed:
            return
        self.animate_button.setChecked(False)
        self.render_mode(1.)
        peak = getattr(self, 'result_peak', None)
        if peak is not None:
            self.viewer.mark_result_peak(*peak)

    def open_structural_postprocessing(self):
        if not isinstance(self.result, CoupledResult):
            return
        from .structural_results import StructuralResultsDialog
        self.structural_results_dialog = StructuralResultsDialog(self)
        self.structural_results_dialog.show()
