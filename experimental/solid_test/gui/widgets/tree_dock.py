from PyQt6.QtWidgets import QDockWidget, QTreeWidget, QTreeWidgetItem
from PyQt6.QtCore import Qt

class ModelTreeDock(QDockWidget):
    def __init__(self, title="模型树", parent=None):
        super().__init__(title, parent)
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        
        self.tree_widget = QTreeWidget()
        self.tree_widget.setHeaderHidden(True) 
        self._init_tree_nodes()
        self.setWidget(self.tree_widget)

    def _init_tree_nodes(self):
        # 1. 几何体
        geo_node = QTreeWidgetItem(self.tree_widget, ["几何 (Geometry)"])
        QTreeWidgetItem(geo_node, ["1. 截面定义 (Cross-Section)"])
        QTreeWidgetItem(geo_node, ["2. 管道走向 (Routing)"])
        geo_node.setExpanded(True)

        # 2. 属性
        prop_node = QTreeWidgetItem(self.tree_widget, ["属性 (Properties)"])
        QTreeWidgetItem(prop_node, ["材料参数 (Material)"])
        QTreeWidgetItem(prop_node, ["流体参数 (Fluid)"])
        prop_node.setExpanded(True)

        # 3. 网格 (修改点)
        mesh_node = QTreeWidgetItem(self.tree_widget, ["网格 (Mesh)"])
        QTreeWidgetItem(mesh_node, ["全局网格尺寸 (Mesh Size)"])
        QTreeWidgetItem(mesh_node, ["生成网格 (Generate Mesh)"]) # 新增触发节点
        mesh_node.setExpanded(True)

        # 4. 边界条件
        bc_node = QTreeWidgetItem(self.tree_widget, ["边界条件 (BCs)"])
        QTreeWidgetItem(bc_node, ["固定约束 (Fixed)"])
        QTreeWidgetItem(bc_node, ["外部载荷 (Forces)"])
        bc_node.setExpanded(True)

        # 5. 求解 & 6. 结果
        solve_node = QTreeWidgetItem(self.tree_widget, ["求解设置 (Solution)"])
        QTreeWidgetItem(solve_node, ["频响分析步 (Harmonic)"])
        
        res_node = QTreeWidgetItem(self.tree_widget, ["结果 (Results)"])
        QTreeWidgetItem(res_node, ["位移频响曲线"])
        QTreeWidgetItem(res_node, ["三维振型图"])