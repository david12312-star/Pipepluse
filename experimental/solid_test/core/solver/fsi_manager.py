import openseespy.opensees as ops
import numpy as np
from core.solver.config_parser import SolverConfig
from core.solver.model_builder import ModelBuilder

class FSIManager:
    """OpenSeesPy 模态分析调度总管"""
    
    @staticmethod
    def run_modal_analysis(config_path="solver_config.json", progress_callback=None):
        if progress_callback: progress_callback(10, "正在读取求解器配置文件...")
        config = SolverConfig(config_path)
        
        if progress_callback: progress_callback(30, "正在初始化 OpenSees 3D 核心模型并写入节点/约束...")
        
        # 1. 调用模型构建器生成 OpenSees 有限元模型
        num_nodes = ModelBuilder.build_model(config)
        
        if progress_callback: progress_callback(60, f"模型构建完成 (节点数: {num_nodes})。正在执行特征值求解...")
        
        # 2. 执行模态分析 (调用 OpenSees 的 eigen 命令)
        num_modes = config.num_modes
        try:
            # ops.eigen 返回特征值列表 lambda (其中 omega^2 = lambda)
            eigenvalues = ops.eigen(num_modes)
        except Exception as e:
            raise RuntimeError(f"OpenSees 特征值求解失败，请检查约束是否足够 (防止刚体位移):\n{str(e)}")
        
        if progress_callback: progress_callback(90, "特征值提取成功，正在计算自然频率...")
        
        # 3. 后处理：将特征值转换为工程频率 (Hz)
        frequencies = []
        for lam in eigenvalues:
            if lam > 0:
                omega = np.sqrt(lam)
                freq = omega / (2.0 * np.pi)
                frequencies.append(freq)
            else:
                frequencies.append(0.0)
                
        # 4. 生成友好的结果文本报告
        result_msg = "模态分析圆满完成！\n管道前几阶固有频率:\n"
        for i, freq in enumerate(frequencies):
            result_msg += f" - 第 {i+1} 阶: {freq:.2f} Hz\n"
            
        if progress_callback: progress_callback(100, result_msg)
        
        return frequencies, eigenvalues