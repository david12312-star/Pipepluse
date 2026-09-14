import gmsh

import numpy as np

import signal



class MeshEngine:

    """封装 Gmsh API，支持空间弯管的平移+旋转挤出法，生成完美的六面体网格"""



    @staticmethod

    def generate_3d_mesh(path_points, r_out, r_in, mesh_config, bend_radius=None, progress_callback=None):

        def emit_progress(val, msg):

            if progress_callback: progress_callback(val, msg)



        # 默认弯曲半径为管道外径的 2 倍（保证不发生自相交）

        if bend_radius is None:

            bend_radius = r_out * 2.0



        def normalize(v):

            norm = np.linalg.norm(v)

            return v / norm if norm > 1e-12 else np.array([0, 0, 1])



        emit_progress(5, "正在初始化 Gmsh 几何内核...")

        original_signal = signal.signal

        signal.signal = lambda *args, **kwargs: None

        try:

            gmsh.initialize()

        finally:

            signal.signal = original_signal

           

        gmsh.option.setNumber("General.Terminal", 0)

        gmsh.model.add("PipeSystem3D_Bend")



        try:

            emit_progress(15, "正在计算空间路径与切点...")

           

            # ==========================================

            # 1. 解析路径，生成“平移”和“旋转”指令集

            # ==========================================

            commands = []

            current_pt = np.array(path_points[0])

           

            for i in range(len(path_points) - 2):

                A = current_pt

                B = np.array(path_points[i+1])

                C = np.array(path_points[i+2])



                v1 = normalize(B - A)

                v2 = normalize(C - B)

               

                # 计算旋转轴 (两段向量的法向量)

                axis = np.cross(v1, v2)

                axis_norm = np.linalg.norm(axis)



                # 如果三点共线，直接记为一段直线

                if axis_norm < 1e-6:

                    commands.append(('extrude', B - A))

                    current_pt = B

                    continue



                axis = axis / axis_norm

                # 计算转折角

                angle = np.arccos(np.clip(np.dot(v1, v2), -1.0, 1.0))

               

                # 计算圆弧的起点和终点到交点 B 的距离

                d_tan = bend_radius * np.tan(angle / 2.0)

               

                T1 = B - d_tan * v1 # 圆弧起点

                T2 = B + d_tan * v2 # 圆弧终点

               

                # 记录第一段直线 (A -> T1)

                if np.linalg.norm(T1 - A) > 1e-6:

                    commands.append(('extrude', T1 - A))

                   

                # 计算旋转中心 O

                to_center = normalize(np.cross(axis, v1))

                O = T1 + bend_radius * to_center

               

                # 记录圆弧旋转 (从 T1 绕 O 旋转到 T2)

                arc_length = bend_radius * angle

                commands.append(('revolve', O, axis, angle, arc_length))

               

                current_pt = T2



            # 记录最后一段直线

            final_pt = np.array(path_points[-1])

            if np.linalg.norm(final_pt - current_pt) > 1e-6:

                commands.append(('extrude', final_pt - current_pt))



            # ==========================================

            # 2. 在第一段路径的起点建立基础截面

            # ==========================================

            p0 = np.array(path_points[0])

            # 获取第一条指令的方向作为初始圆盘的法向量

            if commands[0][0] == 'extrude':

                z_axis = normalize(commands[0][1]).tolist()

            else:

                z_axis = [0, 0, 1]



            outer_disk = gmsh.model.occ.addDisk(p0[0], p0[1], p0[2], r_out, r_out, zAxis=z_axis)

            if r_in > 0:

                inner_disk = gmsh.model.occ.addDisk(p0[0], p0[1], p0[2], r_in, r_in, zAxis=z_axis)

                cut_out, _ = gmsh.model.occ.cut([(2, outer_disk)], [(2, inner_disk)])

                current_surf = cut_out[0][1]

            else:

                current_surf = outer_disk



            gmsh.model.occ.synchronize()



            # ==========================================

            # ==========================================

            # 3. 执行分段几何挤出，并强制统一纵向网格步长

            # ==========================================

            emit_progress(25, "正在沿路径动态挤出 3D 几何实体...")

           

            # 【核心修改】：定义一把“统一的尺子”

            # 允许在 mesh_config 中单独定义 longitudinal_size（纵向长度）

            # 如果没定义，就默认使用截面的 size_max

            step_size = mesh_config.get('longitudinal_size', mesh_config['size_max'])

           

            for cmd in commands:

                if cmd[0] == 'extrude':

                    vec = cmd[1]

                    length = np.linalg.norm(vec)

                   

                    # 用统一的尺子量直管：保证每个网格的长度 = step_size

                    layers = max(1, int(round(length / step_size)))

                   

                    extents = gmsh.model.occ.extrude(

                        [(2, current_surf)], vec[0], vec[1], vec[2],

                        numElements=[layers], recombine=True

                    )

                elif cmd[0] == 'revolve':

                    O, axis, angle, arc_length = cmd[1], cmd[2], cmd[3], cmd[4]

                   

                    # 用同一把尺子量弯管中心线：保证弯管每个网格的中心长度也 = step_size

                    layers = max(2, int(round(arc_length / step_size)))

                   

                    extents = gmsh.model.occ.revolve(

                        [(2, current_surf)],

                        O[0], O[1], O[2],

                        axis[0], axis[1], axis[2],

                        angle,

                        numElements=[layers], recombine=True

                    )

               

                # 捕获新生成的顶面，作为下一段拉伸的起点

                for e in extents:

                    if e[0] == 2:

                        current_surf = e[1]

                        break



            gmsh.model.occ.synchronize()



            # ==========================================

            # 4. 配置算法并生成网格

            # ==========================================

            emit_progress(40, "正在配置网格算法参数...")

            gmsh.option.setNumber("Mesh.MeshSizeMax", mesh_config['size_max'])

            gmsh.option.setNumber("Mesh.MeshSizeMin", mesh_config['size_min'])

           

            gmsh.option.setNumber("Mesh.RecombineAll", 1)

            gmsh.option.setNumber("Mesh.Algorithm", 8)  

            gmsh.option.setNumber("Mesh.Algorithm3D", 1)



            emit_progress(60, "正在生成完美 3D 体网格...")

            gmsh.model.mesh.generate(3)

            emit_progress(60, "正在生成完美 3D 体网格...")
            gmsh.model.mesh.generate(3)

            # ==========================================
            # 过滤 2D 表皮并导出纯 3D 网格文件
            # ==========================================
            emit_progress(75, "正在清洗 2D 表皮并导出纯 3D 网格...")
            
            # 1. 获取所有生成的 3D 实体 (Volumes)
            vols = gmsh.model.getEntities(3)
            vol_tags = [v[1] for v in vols]
            
            # 2. 将它们加入到一个 Physical Group 中
            # Gmsh 规则：一旦存在 Physical Group，导出时就会自动丢弃所有未被标记的 1D/2D 实体
            gmsh.model.addPhysicalGroup(3, vol_tags, tag=1, name="SolidVolume")
            
            # 3. 直接在这里将纯净的网格保存到本地，供 SfePy 读取
            # 建议直接存为 .msh 格式，SfePy 对其原生支持最好
            gmsh.write("temp_mesh.msh")


            emit_progress(85, "网格计算完成，正在解析数据以供渲染...")
            # ... 下面保留你原有的 getNodes 和 getElements 提取逻辑 ...



            emit_progress(85, "网格计算完成，正在解析数据...")

           

            node_tags, node_coords, _ = gmsh.model.mesh.getNodes()

            node_coords = np.array(node_coords).reshape(-1, 3)

            tag_to_index = {tag: idx for idx, tag in enumerate(node_tags)}



            elem_types, elem_tags, elem_node_tags = gmsh.model.mesh.getElements(dim=3)

            vtk_cells, vtk_cell_types = [], []



            for e_type, e_tags, e_n_tags in zip(elem_types, elem_tags, elem_node_tags):

                if e_type == 4:    nodes_per_elem, vtk_type = 4, 10    

                elif e_type == 5:   nodes_per_elem, vtk_type = 8, 12    

                elif e_type == 6:   nodes_per_elem, vtk_type = 6, 13    

                elif e_type == 7:   nodes_per_elem, vtk_type = 5, 14    

                elif e_type == 11:  nodes_per_elem, vtk_type = 10, 24  

                elif e_type == 17:  nodes_per_elem, vtk_type = 20, 25  

                elif e_type == 16:  nodes_per_elem, vtk_type = 15, 26  

                else: continue



                conn = np.array(e_n_tags).reshape(-1, nodes_per_elem)

                for c in conn:

                    mapped_c = [tag_to_index[t] for t in c]

                    vtk_cells.extend([nodes_per_elem] + mapped_c)

                    vtk_cell_types.append(vtk_type)



            return node_coords, np.array(vtk_cells), np.array(vtk_cell_types)



        finally:

            gmsh.finalize()