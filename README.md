# 管脉 PipePulse

**节点频响与云图更新**：在“声学”或“声固耦合”页计算谐响应后，点击“三维选点”，再点击橙色有限元节点，自动打开对应频响曲线。支持内部细分节点和 CSV 导出；曲线窗口已精简为物理量控件与图表。程序正常关闭后记住工程路径，下次启动自动打开。耦合结果包含位移、速度、加速度、转角、支撑反力和七类管梁应力分量云图，详见[操作与物理量说明](docs/node_results.md)。

**界面更新**：属性入口、六个功能页、六类三维声学边界、885 条标准/产品截面尺寸、紧凑结果控制条，以及位移/振动速度峰值列。见[操作说明](docs/pipepulse.md)。

**声固耦合**：声压载荷驱动结构谐响应，支持结构阻尼、声压与变形同步显示、位移/速度/加速度曲线和复数导出。进入独立的“声固耦合”页。见[耦合使用说明](docs/coupled.md)。

** 材料库**： 31 个管材条目和 44 个流体工况条目，支持搜索、分类、来源与工况查看、自动填参及手动修改。全局属性、组件属性和声学页面均可选择；组件支持独立声速，材料选择随工程保存。见[材料库使用说明](docs/materials.md)。

参考本地 OpenPulse 的架构、三维 Timoshenko 管单元及一维声学压力单元，独立实现的轻量版结构与声学求解器。包含 Python API、命令行、中文桌面界面、JSON 建模、结构/声学模态、声学谐响应扫频、结果导出和验证测试。

计算内核依赖 NumPy、SciPy、Matplotlib；新版桌面工作室采用 PySide6 + VTK。参考 `experimental/solid_test` 的中心线扫掠与三维拾取思路，以及 OpenPulse 的组件、六自由度约束和集中参数体系。无需导入这两个参考工程，也不依赖 Gmsh、PyVista 或 REFPROP。

**v0.2 新增**：七类参数化组件、实时预览、节点与弹簧约束、厂家转动惯量输入、振幅滑块、网格密度控制、撤销/重做。[操作说明](docs/studio.md)包含完整步骤和参数含义。

**v0.3 新增 Acoustic**：声学模态与谐响应扫频、六类声学边界、声压云图/相位动画、节点频响曲线及复声压导出。右侧进入“声学”页；完整操作、示例与适用范围见 [声学模块说明](docs/acoustic.md)。

![管脉 PipePulse](docs/pipepulse_boundaries.png)

## 直接运行

当前环境已具备所需依赖。可直接双击本目录的 **`启动管脉PipePulse.cmd`**，或在 PowerShell 中运行：

```powershell
cd "C:\Users\Administrator\Desktop\管道\code\simplepulse"
python -m simplepulse --gui
```

左侧是模型树，中间是三维视窗，右侧为“建模”“属性”“边界与约束”“固体”“声学”“声固耦合”页面。默认展示含三通、弯头、阀门、变径管和法兰的充液管系。

1. 点选节点，在“建模”页选择组件；输入参数后自动预览，点击“确认添加组件”才写入工程。可从端点延伸或连接已有节点；新段自动继承端点截面和接续方向。
2. 在“边界与约束 → 结构约束”页设置固定、铰支、导向或自定义弹簧；也可输入质量与转动惯量。内部支撑需先在选中直管上按比例插入节点。
3. 在“固体”页设置目标单元长度，预览并应用网格密度，然后计算频率。
4. 点击结果行显示振型。下方的振幅数值框和滑块可调节 0～20 倍显示幅度；弹簧地基端固定，管道端随节点变形。转角向量可单独开关。

预览不会修改工程或使结果失效；**确认修改后旧结果会被清除，需要重新计算**。位移和转角均为显示用放大值，不是受载响应的实际幅值。“高级 JSON”用于直接编辑完整工程数据。

命令行计算并导出第 1 阶振型：

```powershell
python -m simplepulse examples/cantilever.json --modes 12 --plot 1 --output results/cantilever
python -m simplepulse examples/spatial_pipe.json --plot 1 --output results/spatial
python -m simplepulse examples/free_free.json --output results/free_free
python -m simplepulse examples/tee_studio.json --plot 1 --output results/studio
python -m simplepulse examples/measured_components.json --plot 1 --output results/measured
python -m simplepulse examples/acoustic_open_closed.json --analysis acoustic-modal --plot 1 --output results/acoustic_modal
python -m simplepulse examples/acoustic_tee_harmonic.json --analysis acoustic-harmonic --plot 1 --output results/acoustic_harmonic
```

在其他 Python 环境中，可先安装：

```powershell
python -m pip install -e ".[gui]"
```

安装后也可使用 `simplepulse ...` 命令。Python 要求 3.10 或更高。只需要命令行时，可使用 `python -m pip install -e .` 安装计算依赖；测试依赖可用 `python -m pip install -e ".[gui,test]"` 安装。

输出文件：

| 文件 | 内容 |
|---|---|
| `frequencies.csv` | 阶次、Hz、刚体/弹性分类、残差；Excel 可直接打开 |
| `results.json` | 频率、质量归一化振型、节点坐标、连接关系、求解诊断 |
| `modes.npz` | NumPy 格式的频率、振型、节点 ID、坐标及单元连接 |
| `mode_01.png` | `--plot 1` 对应的位移与转角图 |

同一输出目录中的同名结果会被覆盖。

## 建模格式

下例为保留兼容的直管 `pipes` 格式。新版工作室保存为 `version: 2` 的 `components` 格式，支持三通、圆弧等组件；详见 [新版格式与示例](docs/studio.md)。两种格式均可从命令行求解，旧文件在工作室中自动转换。

全部采用 SI 单位。节点顺序为 `ux, uy, uz, rx, ry, rz`：三个全局平移和三个按右手规则定义的全局转角。节点 ID 为非负整数，可不连续。

```json
{
  "name": "3 m cantilever",
  "material": {"young_modulus": 210000000000, "density": 7850, "poisson_ratio": 0.3},
  "section": {"outer_diameter": 0.1143, "thickness": 0.006, "shear_factor": 0.5},
  "fluid_density": 1000,
  "nodes": [
    {"id": 1, "xyz": [0, 0, 0]},
    {"id": 2, "xyz": [3, 0, 0]}
  ],
  "pipes": [{"start": 1, "end": 2, "divisions": 40}],
  "supports": [
    {"node": 1, "fixed": "all"},
    {"node": 2, "springs": {"uz": 200000}}
  ],
  "masses": [{"node": 2, "ux": 10, "uy": 10, "uz": 10}],
  "analysis": {"modes": 12, "method": "auto"}
}
```

| 字段 | 含义 / 单位 |
|---|---|
| `young_modulus` | 弹性模量，Pa；钢材常用输入 `2.1e11` |
| `density` | 管材密度，kg/m³ |
| `poisson_ratio` | 泊松比，必须满足 −1 < ν < 0.5 |
| `outer_diameter`, `thickness` | 管外径、壁厚，m；`0 < 2t < D` |
| `shear_factor` | 有效剪切面积系数 κ；可为 `"auto"`（由圆环几何及泊松比计算）或 `0 < κ <= 1` 的数值。新工程默认 auto，旧 API 默认 0.5 |
| `insulation_thickness`, `insulation_density` | 保温层厚度 m、密度 kg/m³，计入平动附加质量 |
| `fluid_density` | 内部流体密度，kg/m³；默认 0，表示不计流体附加质量 |
| `xyz` | 管道中心线坐标，m |
| `divisions` | 每段等长单元数，正整数，默认 1；需做网格收敛检查 |
| `fixed` | `"all"` 或零约束列表，例如 `["uy", "uz"]` |
| `springs.ux/uy/uz` | 连接到地面的全局平移弹簧，N/m |
| `springs.rx/ry/rz` | 连接到地面的全局转动弹簧，N·m/rad |
| `masses.ux/uy/uz` | 各平移方向的质量，kg；一个各向同性 10 kg 集中质量应在三个方向都填 10 |
| `masses.rx/ry/rz` | 全局轴向的转动惯量，kg·m²；不是转动刚度 |
| `analysis.modes` | 返回阶数，默认 12，**包括零频率刚体模态** |
| `analysis.method` | `auto`、`dense` 或 `sparse`；命令行同名参数可覆盖 |

`material`、`section` 和 `fluid_density` 可在每个 `pipes` 对象内覆盖；材料、截面只覆盖给出的属性，其余继承全局值。同一个节点多次指定弹簧或质量时累加；约束重复指定时合并。

相连管段必须共用端点 **ID**。坐标相同但 ID 不同的节点不自动连接；线段交叉处也不自动生成连接。内部支撑或分支应先声明为节点，再把管段拆开。所有声明的几何节点先加载，自动细分生成的内部节点从最大 ID 后编号，结果文件给出完整节点顺序。

固定端可约束全部六个自由度。直管简支弯曲边界通常在两端约束横向位移，并补充轴向、绕轴转动约束来去除无关刚体自由度；具体约束应符合实际支撑。所有自由度都是**全局**方向。

## 架构与 OpenPulse 对应

| 本项目 | OpenPulse 对应模块 | 职责 |
|---|---|---|
| `simplepulse/model.py` | `model/model.py`、`node.py`、材料/截面/预处理 | 数据校验、截面属性、直线细分、支撑和质量 |
| `simplepulse/element.py` | `model/elements/pipe_structural_element.py` | 12 自由度管单元的局部矩阵及坐标转换 |
| `simplepulse/assembly.py` | `processing/assembly_structural.py` | 稀疏装配、集中参数叠加、约束消元 |
| `simplepulse/solver.py` | `processing/structural_solver.py` | 广义特征值求解、振型恢复、诊断 |
| `simplepulse/io.py`、`plotting.py` | 项目文件与后处理模块 | 简化 JSON/CSV/NPZ 输入输出、振型展示 |
| `simplepulse/cli.py`、`gui.py` | 用户界面模块 | 调用同一个计算内核 |
| `simplepulse/project.py`、`geometry.py` | 几何结构及预处理模块 | 组件图、精确圆弧、端点连接、三通共享节点、网格细分 |
| `simplepulse/studio/` | `experimental/solid_test` 三维视窗/属性面板及 OpenPulse 约束输入 | Qt 界面、VTK 截面扫掠、实时预览、地基弹簧符号、振型动画 |

核对的本地 OpenPulse 提交：`737e2502a15e87f2cabd7ae50f62df718d1229a7`。

数学细节见 [算法说明](docs/algorithm.md)。OpenPulse 的官方项目介绍也说明其结构部分使用 Timoshenko 梁有限元：[官方仓库](https://github.com/open-pulse/OpenPulse)、[结构理论文档](https://open-pulse.github.io/OpenPulse/doc/Theory_Structural.pdf)。本项目以本地代码为核对基准，网页与本地版本可能不同。

## Python 调用

```python
from simplepulse import Material, Model, PipeSection, solve_modes

model = Model(name="My pipe")
model.add_node(1, [0, 0, 0])
model.add_node(2, [3, 0, 0])
model.add_pipe(1, 2, Material(), PipeSection(), divisions=40, fluid_density=1000)
model.fix(1)
model.add_mass(2, ux=10, uy=10, uz=10)
result = solve_modes(model, modes=12)
print(result.frequencies_hz)
# result.mode_shapes[node_index, dof_index, mode_index]
# result.node_ids maps node_index to the original/generated node ID.
```

## 验证与使用范围

```powershell
python -m pytest -q
```

当前 Windows 环境 **83 项测试通过**。除结构解析解和 OpenPulse 单元矩阵对照外，还覆盖七类组件、惯量、约束、预览、振幅及网格；声学部分覆盖管道解析模态、复声压幅值与相位、阻抗、三通守恒、稀疏求解、导出和界面操作。OpenPulse 对照测试需要相邻源码；Qt/VTK 界面测试需要 GUI 依赖，Windows 下用隐藏的原生窗口测试。

示例验证数据和网格加密结果见 [验证报告](docs/validation.md)。网格数不能由一个算例推广到所有管系；实际使用时应将每段 `divisions` 加倍，检查关注频率和振型是否收敛。圆截面直管常出现两阶相同的横向弯曲频率，这是物理简并；重复特征值的振型方向不唯一。

结构模块为线弹性、无阻尼、无预应力的管系结构振动。支持三通、圆弧中心线、变径管、阀门/法兰等效质量与刚度、六方向等效膨胀节，以及可输入的弯曲柔度系数。**实体外观不是实体/壳有限元网格**：三通臂未进行 CAD 布尔并集，局部应力、截面椭圆化、波纹管壳体细节和弯头自动柔度不在本版范围。结构计算中的流体与保温层只计平动附加质量。

声学模块单独求解刚壁一维平面波；支持终端复阻抗耗散，未实现声固耦合、平均流、分布粘热损耗和高阶横向模态。阀门等复杂组件按贯通声管等效。输入参数宜采用厂家或校核数据，并检查网格收敛；详见 [声学范围与算法](docs/acoustic.md)。

项目采用 GPL-3.0-or-later；许可证见 [LICENSE](LICENSE)，参考和归属见 [NOTICE.md](NOTICE.md)。
