import openseespy.opensees as ops
import numpy as np
import meshio
import os

class ModelBuilder:
    @staticmethod
    def build_model(config):
        """根据配置文件与网格在 OpenSees 中构建 3D 结构有限元模型"""
        # 1. 初始化 OpenSees 基础模型 (3维空间, 每个节点 6 个自由度: 3平动, 3转动)
        ops.wipe()
        ops.model('basic', '-ndm', 3, '-ndf', 6)
        
        # 2. 读取网格文件获取节点和单元连接关系
        if not os.path.exists(config.mesh_path):
            # 如果没有找到网格，尝试读取清洗后的网格
            clean_path = config.mesh_path.replace(".msh", "_clean.msh")
            if os.path.exists(clean_path):
                mesh_file = clean_path
            else:
                raise FileNotFoundError(f"找不到网格文件: {config.mesh_path}")
        else:
            mesh_file = config.mesh_path

        m = meshio.read(mesh_file)
        points = m.points  # 节点坐标 (N, 3)
        
        # 提取 3D 线性/高阶单元的连接关系（主要适配梁单元或实体简化）
        # 这里我们自动将网格节点转化为 OpenSees 节点
        for i, coord in enumerate(points):
            node_tag = i + 1  # OpenSees 节点 ID 从 1 开始
            ops.node(node_tag, float(coord[0]), float(coord[1]), float(coord[2]))
            
            # 赋予节点平动与转动质量 (通过密度和集中质量估算，确保模态分析有质量矩阵)
            # 简化处理：赋予默认集中质量
            node_mass = 1.0 * config.rho
            ops.mass(node_tag, node_mass, node_mass, node_mass, 1e-3, 1e-3, 1e-3)

        # 3. 定义材料本构 (Elastic 弹性材料, Tag = 1)
        mat_tag = 1
        G = config.E / (2.0 * (1.0 + config.nu))  # 剪切模量
        ops.uniaxialMaterial('Elastic', mat_tag, config.E)
        
        # 4. 自动识别并施加边界条件 (固定支座)
        fixed_bcs = config.get_fixed_bcs()
        for bc in fixed_bcs:
            nodes = bc.get('nodes', [])
            dofs = bc.get('dof', {})
            
            # OpenSees dof 映射: ux, uy, uz, rx, ry, rz -> 1, 2, 3, 4, 5, 6
            ux = 1 if dofs.get('ux', True) else 0
            uy = 1 if dofs.get('uy', True) else 0
            uz = 1 if dofs.get('uz', True) else 0
            rx = 1 if dofs.get('rx', True) else 0
            ry = 1 if dofs.get('ry', True) else 0
            rz = 1 if dofs.get('rz', True) else 0
            
            for node_idx in nodes:
                node_tag = node_idx + 1  # 对应网格下标转 OpenSees 标签
                if node_tag <= len(points):
                    ops.fix(node_tag, ux, uy, uz, rx, ry, rz)

        return len(points)