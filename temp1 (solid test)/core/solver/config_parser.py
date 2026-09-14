import json
import os

class SolverConfig:
    def __init__(self, config_path):
        if not os.path.exists(config_path):
            raise FileNotFoundError(f"找不到求解器配置文件: {config_path}")
            
        with open(config_path, 'r', encoding='utf-8') as f:
            self.data = json.load(f)
            
        self._parse_data()

    def _parse_data(self):
        # 1. 基础信息
        self.mesh_path = self.data.get('project_info', {}).get('mesh_path', 'temp_mesh.msh')
        
        # 2. 材料属性
        mat = self.data.get('material', {})
        self.E = float(mat.get('youngs_modulus_E', 200e9))
        self.nu = float(mat.get('poisson_ratio_nu', 0.3))
        self.rho = float(mat.get('density', 7850.0))
        
        # 3. 截面参数
        cross = self.data.get('cross_section', {})
        self.d_out = float(cross.get('d_out', 0.1))
        self.thickness = float(cross.get('t', 0.01))
        
        # 4. 求解器与分析步设置 (新增)
        settings = self.data.get('solver_settings', {})
        self.num_modes = int(settings.get('num_modes', 6))
        self.algorithm = settings.get('algorithm', 'Lanczos')
        
        # 5. 边界条件
        self.bcs = self.data.get('boundary_conditions', {'fixed': {}, 'force': {}})

    def get_fixed_bcs(self):
        return list(self.bcs.get('fixed', {}).values())