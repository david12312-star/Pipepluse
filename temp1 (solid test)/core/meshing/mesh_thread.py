import traceback
from PyQt6.QtCore import QThread, pyqtSignal
from core.meshing.gmsh_engine import MeshEngine

class MeshThread(QThread):
    # 定义信号：进度数值(int), 进度提示(str)
    progress_updated = pyqtSignal(int, str)
    # 成功信号：返回节点、单元、单元类型
    finished_success = pyqtSignal(object, object, object)
    # 错误信号
    finished_error = pyqtSignal(str)

    def __init__(self, path_points, r_out, r_in, mesh_config, parent=None):
        super().__init__(parent)
        self.path_points = path_points
        self.r_out = r_out
        self.r_in = r_in
        self.mesh_config = mesh_config

    def run(self):
        try:
            # 执行网格生成，并传入一个更新进度的回调函数
            nodes, cells, cell_types = MeshEngine.generate_3d_mesh(
                self.path_points, 
                self.r_out, 
                self.r_in, 
                self.mesh_config,
                progress_callback=self._update_prog
            )
            
            self.progress_updated.emit(100, "网格数据提取完毕！")
            self.finished_success.emit(nodes, cells, cell_types)
            
        except Exception as e:
            # 捕获所有崩溃，打印详细追踪防止静默闪退
            error_msg = f"{str(e)}\n{traceback.format_exc()}"
            self.finished_error.emit(error_msg)

    def _update_prog(self, val, msg):
        """用于接收引擎的回调并触发 PyQt 信号"""
        self.progress_updated.emit(val, msg)

