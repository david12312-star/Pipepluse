import numpy as np
import pyvista as pv
import meshio
import os

class MeshIO:
    """有限元 3D 网格数据导入与导出引擎 (基于 meshio)"""

    @staticmethod
    def export_vtu(filepath, fem_grid):
        """导出为 VTK/VTU 格式 (适合 ParaView 可视化与 FEniCSx 计算)"""
        if fem_grid is None:
            raise ValueError("没有可导出的有限元网格数据！")
        fem_grid.save(filepath)

    @staticmethod
    def export_inp(filepath, fem_grid):
        """导出为 Abaqus INP 格式"""
        if fem_grid is None:
            raise ValueError("没有可导出的有限元网格数据！")
        # 直接使用 meshio 将 PyVista 网格导出为 inp 会更简洁，但为了保持高度定制的格式，保留手写逻辑
        nodes = fem_grid.points
        cell_types = fem_grid.celltypes
        cells = fem_grid.cells
        
        vtk_to_abaqus = {10: "C3D4", 12: "C3D8", 13: "C3D6", 24: "C3D10", 25: "C3D20"}
        element_blocks = {k: [] for k in vtk_to_abaqus.values()}
        
        idx = 0; elem_id = 1
        for ctype in cell_types:
            n_pts = cells[idx]
            pts = cells[idx+1 : idx+1+n_pts] + 1 
            if ctype in vtk_to_abaqus:
                abq_type = vtk_to_abaqus[ctype]
                element_blocks[abq_type].append((elem_id, pts))
            idx += n_pts + 1; elem_id += 1

        with open(filepath, 'w', encoding='utf-8') as f:
            f.write("*Heading\n** 3D Solid Mesh Exported from PipeFEM Studio\n")
            f.write("*Node\n")
            for i, coord in enumerate(nodes):
                f.write(f"{i+1}, {coord[0]:.6f}, {coord[1]:.6f}, {coord[2]:.6f}\n")
            for abq_type, elems in element_blocks.items():
                if not elems: continue
                f.write(f"*Element, type={abq_type}\n")
                for eid, pts in elems:
                    f.write(f"{eid}, {', '.join(map(str, pts))}\n")

    @staticmethod
    def export_msh(filepath, fem_grid):
        """新增：导出为 Gmsh (.msh) 格式"""
        if fem_grid is None:
            raise ValueError("没有可导出的有限元网格数据！")
            
        # 建立 VTK Cell Type 到 Meshio Cell Type 的映射
        vtk_to_meshio = {
            10: "tetra", 
            12: "hexahedron", 
            13: "wedge", 
            24: "tetra10", 
            25: "hexahedron20"
        }
        
        blocks = {}
        idx = 0
        cells = fem_grid.cells
        for ctype in fem_grid.celltypes:
            n_pts = cells[idx]
            pts = cells[idx+1 : idx+1+n_pts]
            if ctype in vtk_to_meshio:
                m_type = vtk_to_meshio[ctype]
                if m_type not in blocks:
                    blocks[m_type] = []
                blocks[m_type].append(pts)
            idx += n_pts + 1
            
        # 转换为 meshio.Mesh 对象并导出为 Gmsh 2.2 版本 (兼容性最好)
        meshio_cells = [(k, np.array(v)) for k, v in blocks.items()]
        mesh = meshio.Mesh(points=fem_grid.points, cells=meshio_cells)
        meshio.write(filepath, mesh, file_format="gmsh22")

    @staticmethod
    def import_mesh(filepath):
        """新增：智能导入通用网格 (支持 .msh, .inp, .vtu 等)"""
        # 利用 meshio 解析任意网格文件
        mesh = meshio.read(filepath)
        
        # Meshio Cell Type 到 VTK Cell Type 的逆映射
        meshio_to_vtk = {
            "tetra": (10, 4),
            "hexahedron": (12, 8),
            "wedge": (13, 6),
            "tetra10": (24, 10),
            "hexahedron20": (25, 20),
            "triangle": (5, 3), # 兼容二维表面
            "quad": (9, 4)
        }
        
        vtk_cells = []
        vtk_cell_types = []
        
        # 解析 Block 数据
        for block in mesh.cells:
            m_type = block.type
            if m_type in meshio_to_vtk:
                v_type, n_pts = meshio_to_vtk[m_type]
                for row in block.data:
                    vtk_cells.extend([n_pts] + row.tolist())
                    vtk_cell_types.append(v_type)
        
        if not vtk_cells:
            raise ValueError("该网格文件中未找到受支持的 3D/2D 体单元！")
            
        nodes = mesh.points
        cells = np.array(vtk_cells)
        cell_types = np.array(vtk_cell_types)
        
        # 构建用于显示的 PyVista 结构
        fem_grid = pv.UnstructuredGrid(cells, cell_types, nodes)
        
        return fem_grid, nodes, cells, cell_types

    """处理网格格式转换与物理域拆分的 I/O 模块"""

    @staticmethod
    def process_fsi_mesh(msh_filepath, output_dir):
        """
        读取 Gmsh 生成的混合网格，根据 Physical Group 拆分流体和固体域，
        并分别保存为 XDMF 格式供 FEniCSx 读取。
        
        :param msh_filepath: 原始 .msh 文件路径
        :param output_dir: 输出 .xdmf 文件的目标目录
        :return: (fluid_xdmf_path, solid_xdmf_path)
        """
        print(f"正在读取网格文件: {msh_filepath} ...")
        mesh = meshio.read(msh_filepath)

        fluid_cells = []
        solid_cells = []
        
        # 遍历网格中的所有单元块
        for cell_block in mesh.cells:
            # 我们只关心 3D 体单元 (hexahedron:六面体, wedge:三棱柱, tetra:四面体)
            if cell_block.type in ["hexahedron", "wedge", "tetra"]:
                # 获取该类单元对应的 Physical Group 标签数组
                # Gmsh 默认将标签存在 "gmsh:physical" 中
                if "gmsh:physical" in mesh.cell_data_dict:
                    tags = mesh.cell_data_dict["gmsh:physical"][cell_block.type]
                    
                    # Tag == 1 为流体域
                    fluid_indices = np.where(tags == 1)[0]
                    if len(fluid_indices) > 0:
                        fluid_cells.append((cell_block.type, cell_block.data[fluid_indices]))
                        
                    # Tag == 2 为固体域
                    solid_indices = np.where(tags == 2)[0]
                    if len(solid_indices) > 0:
                        solid_cells.append((cell_block.type, cell_block.data[solid_indices]))

        if not fluid_cells or not solid_cells:
            raise ValueError("在网格文件中未能同时找到流体(Tag=1)和固体(Tag=2)的 3D 单元！")

        # 确保输出目录存在
        os.makedirs(output_dir, exist_ok=True)
        
        fluid_xdmf = os.path.join(output_dir, "fluid_mesh.xdmf")
        solid_xdmf = os.path.join(output_dir, "solid_mesh.xdmf")

        print("正在分离并生成流体网格 (Fluid Mesh)...")
        # 创建纯流体网格对象并剔除游离节点
        fluid_mesh = meshio.Mesh(points=mesh.points, cells=fluid_cells)
        # 剔除那些不属于流体单元的冗余节点坐标（减小文件体积，防止求解器报错）
        fluid_mesh.remove_orphaned_nodes() 
        meshio.write(fluid_xdmf, fluid_mesh)

        print("正在分离并生成固体网格 (Solid Mesh)...")
        # 创建纯固体网格对象并剔除游离节点
        solid_mesh = meshio.Mesh(points=mesh.points, cells=solid_cells)
        solid_mesh.remove_orphaned_nodes()
        meshio.write(solid_xdmf, solid_mesh)

        print(f"网格拆分完成！\n流体网格: {fluid_xdmf}\n固体网格: {solid_xdmf}")
        return fluid_xdmf, solid_xdmf