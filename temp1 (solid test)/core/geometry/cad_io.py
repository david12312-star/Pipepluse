import json
import numpy as np
import pyvista as pv

class ProjectIO:
    """负责处理工程文件的导入与导出"""

    @staticmethod
    def export_to_json(filepath, nodes, cross_data, bending_radius):
        """将当前管道模型状态导出为 JSON 文件"""
        # 将 numpy 数组转换为普通的 Python 列表，以便 json 序列化
        nodes_list = [node.tolist() for node in nodes]
        
        data = {
            "version": "1.0",
            "geometry": {
                "nodes": nodes_list,
                "bending_radius": bending_radius
            },
            "cross_section": cross_data
        }
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4)

    @staticmethod
    def import_from_json(filepath):
        """从 JSON 文件读取并还原模型状态"""
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
            
        nodes_list = data["geometry"]["nodes"]
        # 转换回 numpy 数组
        nodes = [np.array(pt) for pt in nodes_list]
        bending_radius = data["geometry"].get("bending_radius", 1.0)
        cross_data = data.get("cross_section", {})
        
        return nodes, cross_data, bending_radius

    @staticmethod
    def export_to_stl(filepath, outer_mesh, inner_mesh=None):
        """
        导出 3D 网格到 STL 文件。
        如果你需要导出真实的空心管（Hollow STL），我们需要将外壁和内壁合并。
        """
        if outer_mesh is None:
            raise ValueError("没有可导出的三维网格。")

        if inner_mesh is not None:
            # 翻转内层网格的法线，使其朝向内部，并与外层网格合并
            # 这样导出的 STL 就是一个真正的带壁厚的空心模型
            inner_mesh_flipped = inner_mesh.copy()
            inner_mesh_flipped.flip_normals()
            combined_mesh = outer_mesh.merge(inner_mesh_flipped)
            combined_mesh.save(filepath)
        else:
            outer_mesh.save(filepath)