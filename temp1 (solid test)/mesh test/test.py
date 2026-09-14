from sfepy.discrete.fem import Mesh

# 尝试读取你的网格文件
mesh = Mesh.from_file("temp_mesh.msh")

print(f"✅ 读取成功！")
print(f"网格空间维度: {mesh.dim}D")
print(f"总节点数量: {mesh.n_nod}")
print(f"总单元数量: {mesh.n_el}")
print(f"识别到的物理块标签 (Cell groups): {set(mesh.cmesh.cell_groups)}")