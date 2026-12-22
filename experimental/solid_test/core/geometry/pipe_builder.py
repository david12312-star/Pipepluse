import numpy as np
import pyvista as pv

class PipePathBuilder:
    def __init__(self, start_point=[0.0, 0.0, 0.0]):
        self.nodes = [np.array(start_point)]
        self.cross_data = {
            'd_out': 1.0, 't': 0.2, 'e_y': 0.0, 'e_z': 0.0, 't_i': 0.0, 'rho_i': 0.0
        }
        self.bending_radius = 1.0

    def update_cross_section(self, new_data):
        self.cross_data.update(new_data)

    def add_segment(self, dx, dy, dz):
        last_node = self.nodes[-1]
        new_node = last_node + np.array([dx, dy, dz])
        self.nodes.append(new_node)
        
    def delete_last(self):
        if len(self.nodes) > 1:
            self.nodes.pop()

    def _create_filleted_path(self, nodes, radius, num_arc_points=20):
        """核心算法：模拟真实管线，在两段直管交汇处插入真实的圆弧弯头"""
        if len(nodes) < 3 or radius <= 0:
            return nodes

        path = [nodes[0]]
        for i in range(1, len(nodes) - 1):
            p0 = nodes[i - 1]
            p1 = nodes[i]
            p2 = nodes[i + 1]

            v1 = p0 - p1
            v2 = p2 - p1
            l1 = np.linalg.norm(v1)
            l2 = np.linalg.norm(v2)

            if l1 == 0 or l2 == 0: continue

            v1_dir = v1 / l1
            v2_dir = v2 / l2

            # 计算两段直管的夹角
            dot_val = np.clip(np.dot(v1_dir, v2_dir), -1.0, 1.0)
            theta = np.arccos(dot_val)

            # 如果是平角（直线），不需要弯曲
            if theta < 1e-3 or np.abs(theta - np.pi) < 1e-3:
                path.append(p1)
                continue

            # 计算切点距离
            d = radius / np.tan(theta / 2.0)
            # 限制弯头长度，防止超过半根管子导致重叠交错
            d = min(d, l1 / 2.0, l2 / 2.0)

            # 弯头的起点和终点
            start_arc = p1 + d * v1_dir
            end_arc = p1 + d * v2_dir
            path.append(start_arc)

            # 计算圆弧中心并生成插值点 (罗德里格旋转公式)
            bisector = (v1_dir + v2_dir)
            bisector = bisector / np.linalg.norm(bisector)
            center_dist = radius / np.sin(theta / 2.0)
            center = p1 + center_dist * bisector

            v_start = start_arc - center
            v_end = end_arc - center
            axis = np.cross(v_start, v_end)
            axis_len = np.linalg.norm(axis)
            
            if axis_len > 1e-6:
                axis = axis / axis_len
                arc_angle = np.arccos(np.clip(np.dot(v_start, v_end) / (radius**2), -1.0, 1.0))
                for j in range(1, num_arc_points):
                    angle = arc_angle * (j / num_arc_points)
                    v_rot = v_start * np.cos(angle) + np.cross(axis, v_start) * np.sin(angle) + axis * np.dot(axis, v_start) * (1 - np.cos(angle))
                    path.append(center + v_rot)

            path.append(end_arc)

        path.append(nodes[-1])
        return np.array(path)

    def generate_meshes(self, bending_radius=1.0):
        if len(self.nodes) < 2:
            return None, None
            
        r_out = self.cross_data['d_out'] / 2.0
        r_in = r_out - self.cross_data['t']
        if r_in < 0: r_in = 0.0
        
        # 使用新的直管+弯头算法生成路径点
        if len(self.nodes) >= 3 and bending_radius > 0:
            path_points = self._create_filleted_path(self.nodes, bending_radius)
            path = pv.MultipleLines(path_points)
        else:
            path = pv.MultipleLines(self.nodes)
        
        pipe_outer = path.tube(radius=r_out, n_sides=40)
        pipe_inner = path.tube(radius=r_in, n_sides=40)
        
        return pipe_outer, pipe_inner