import time
from PyQt6.QtCore import QThread, pyqtSignal
from core.solver.fsi_manager import FSIManager

class SolverThread(QThread):
    # 定义信号，用于后台线程与前台 GUI 通信
    progress_updated = pyqtSignal(int, str)
    computation_finished = pyqtSignal(bool, str)
    error_occurred = pyqtSignal(str)

    def __init__(self, project_data, parent=None):
        super().__init__(parent)
        self.project_data = project_data
        self.is_running = True

    def run(self):
        """线程的核心运行函数"""
        try:
            self.progress_updated.emit(5, "正在初始化 FEniCSx 求解器与 preCICE 耦合器...")
            
            # 定义一个回调函数，让底层的求解器能把进度传回界面
            def solver_progress_callback(percent, message):
                if not self.is_running:
                    raise InterruptedError("用户中止了计算！")
                self.progress_updated.emit(percent, message)

            # 调用我们最新编写的流固耦合大管家
            FSIManager.run_solid_fsi_loop(progress_callback=solver_progress_callback)

            self.progress_updated.emit(100, "3D 瞬态流固耦合计算完成！准备渲染结果。")
            self.computation_finished.emit(True, "求解成功结束。")

        except InterruptedError as e:
            self.error_occurred.emit(str(e))
        except Exception as e:
            # 捕获求解过程中的发散、奇异矩阵等致命错误
            self.error_occurred.emit(f"求解失败: {str(e)}")

    def stop(self):
        """提供给界面的中止接口"""
        self.is_running = False