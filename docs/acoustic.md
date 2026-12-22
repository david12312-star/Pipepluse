# Acoustic 声学仿真（v0.3）

v0.5 已新增[声压驱动结构的单向耦合谐响应](coupled.md)，下文介绍独立声学求解。双向反馈尚未实现。

声学模块与结构模块共用几何、组件和中心线网格。每个节点有一个声压自由度，三通交点共享声压并满足体积流量连续。支持声学模态与线性谐响应扫频。无需安装新的依赖，也无需运行 OpenPulse。

## 在界面中使用

双击项目目录的 `启动SimplePulse.cmd`。右侧新增“声学”页；打开包含声学设置的工程后会自动切换到此页。

1. 打开已有管网，或使用下方三个声学示例。
2. 在“属性”页编辑流体密度和声速，确认应用。声学求解页只显示摘要，边界在“边界与约束 → 声学边界”设置。密度使用工程的全局 `fluid_density`，也会影响后续结构计算中的流体附加质量；组件的自定义密度仍优先。
3. 在三维视窗或节点列表选择节点，选择声学边界。声压、体积速度和阻抗输入复数的实部、虚部。修改边界参数可预览标记，点击“应用边界”后写入工程；每个节点仅保留一种声学边界，可替换、移除、撤销。
4. 选择“声学模态”并设置阶数，或选择“声学谐响应”并设置扫频起止频率与频点数。边界编辑需要先应用；“计算声学”会采用当前介质与分析设置以及已应用的边界。
5. 点击“计算声学”。结果表每行对应一个模态或频点，选中后显示该行的声压云图。
6. 谐响应可以切换“声压幅值”与“瞬时声压”，点击“播放振型”会播放相位动画；管道几何保持不变。相位动画是便于观察的相位步进，不按实际 Hz 实时播放。
7. 选择“响应曲线观测点”，点击“查看声压频响曲线”。曲线窗口可缩放、平移和保存。
8. 在“固体”页调整目标单元长度，应用网格后重新计算。网格调整会使现有结果失效。

模态声压按质量矩阵归一化，画面再按最大绝对值归一化到 ±1，**不是实际声压幅值**。谐响应为输入激励对应的 **Pa 峰值复幅值**，不是 RMS 或声压级 SPL；本版不输出 dB。结构振幅放大滑块在声学结果下禁用，避免误改变 Pa 的显示含义。色标范围在同一频点/模态的相位动画中保持固定。

![声学模态界面](acoustic_modal.png)

![声学谐响应界面](acoustic_harmonic.png)

## 声学边界

| 类型 | 参数与单位 | 含义 |
|---|---|---|
| 封闭端 | 无参数 | 末端体积速度为零；未指定的末端也采用此自然边界 |
| 开口 | 无参数 | 理想压力释放边界 `p=0`，不含辐射或开口长度修正 |
| 声压激励 | 实部、虚部，Pa 峰值 | 规定节点复声压；模态计算中齐次化为 `p=0` |
| 体积速度激励 | 实部、虚部，m³/s 峰值 | 正方向为流入管网；模态计算时不参与特征值问题 |
| 无反射端 | 无参数 | 末端体积声阻抗 `Z=ρc/A`，自动使用末端截面与密度 |
| 阻抗端 | 实部、虚部，Pa·s/m³ | `Z=p/Qout`，`Qout` 向管外为正；实部非负且复阻抗非零 |

**体积声阻抗与比声阻抗单位不同。** 若已知比声阻抗 `z=p/u`（Pa·s/m），需先用实际流通面积换算为 `Z=z/A` 后填写。无反射端可直接选择，无需手算。

封闭端、无反射端与阻抗端只能设在拓扑度数为 1 的末端。内部节点的“封闭端”不能用于关闭阀门或切断三通连接。内部声压激励和体积速度源可通过插入几何节点后设置。结构固定支座和弹簧不决定声学边界。

无阻尼实模态不接受阻抗端或无反射端，程序会明确提示使用谐响应或修改边界，避免悄悄替换条件。没有压力释放节点的封闭连通管网含一个常压零模态；多个封闭、不连通区域分别计数。零模态在结果中明确标识，且不播放振动动画。

谐响应必须有非零声压或体积速度激励。未设置耗散阻抗时，系统无损共振的理论响应不有界；离散扫频显示的峰值依赖频率采样和网格，不能当作设备的实际有限峰值。当前可通过正实部终端阻抗表达终端能量耗散。

## 示例与命令行

| 文件 | 用途 |
|---|---|
| [acoustic_open_closed.json](../examples/acoustic_open_closed.json) | 长 2 m、声速 343 m/s 的开口—封闭直管；第一阶解析频率 42.875 Hz |
| [acoustic_tee_harmonic.json](../examples/acoustic_tee_harmonic.json) | 三通入口体积速度 0.001 m³/s，两个无反射出口，10～500 Hz 扫频 |
| [acoustic_network_modal.json](../examples/acoustic_network_modal.json) | 含三通、阀门、弯头、变径管和法兰的空气管网模态 |

在 `simplepulse` 项目目录运行：

```powershell
python -m simplepulse examples/acoustic_open_closed.json --analysis acoustic-modal --modes 6 --plot 1 --output results/acoustic_modal
python -m simplepulse examples/acoustic_tee_harmonic.json --analysis acoustic-harmonic --plot 1 --output results/acoustic_harmonic
python -m simplepulse examples/acoustic_network_modal.json --analysis acoustic-modal --plot 1 --output results/acoustic_network
```

命令行默认仍为结构计算。`--analysis` 显式选择声学类型；扫频范围取工程的 `acoustic.analysis`。模态的 `--plot N` 导出第 N 阶声压图；谐响应的 `--plot N` 导出全扫频的节点幅频曲线，自动选取全扫频最大声压所在节点。界面可指定曲线观测点。

导出包括 `acoustic_results.json`、`acoustic_results.npz` 和 `acoustic_pressures.csv`。JSON 包含归一化/单位说明、节点坐标、复声压实部与虚部、残差和模型诊断；CSV 逐频点逐节点列出复声压、幅值和相位角；NPZ 保留复数组。界面还导出工程 JSON、当前声压云图及曲线/模态图。

## JSON 与 Python API

原 v2 工程新增可选 `acoustic` 字段；旧 `pipes` 格式也支持。未添加此字段的结构工程保持兼容。

```json
{
  "speed_of_sound": 343.0,
  "boundaries": [
    {"node": 1, "type": "volume_velocity", "real": 0.001, "imag": 0.0},
    {"node": 2, "type": "matched"}
  ],
  "analysis": {"kind": "harmonic", "fmin": 10, "fmax": 500, "points": 201}
}
```

上段是 `acoustic` 字段的内容，不能作为独立工程。声速单位 m/s；流体密度使用全局或组件上的 `fluid_density`，所有参与声学计算的管段都必须大于零。频率必须为正，最多 10000 个频点。

```python
import numpy as np
from simplepulse import solve_acoustic_modes, solve_acoustic_harmonic
from simplepulse.io import load_model

model, _ = load_model("examples/acoustic_open_closed.json")
modal = solve_acoustic_modes(model, modes=6)
print(modal.frequencies_hz)
# modal.pressures[node_index, mode_index]: arbitrary M-normalized pressure

model, _ = load_model("examples/acoustic_tee_harmonic.json")
response = solve_acoustic_harmonic(model, np.linspace(10, 500, 201))
print(np.abs(response.pressures[0]))
# response.pressures[node_index, frequency_index]: complex Pa peak
# response.node_ids maps each array row to a mesh node ID.
```

## 数值模型

采用与本地 OpenPulse `FEMAcousticElement.fem_elementary_matrices` 相同的无损一维两节点压力单元。令单元长度为 `L`、流通面积为 `A`、介质密度为 `ρ`、声速为 `c`：

```text
Ke = A/(ρL)       × [[ 1, -1], [-1, 1]]
Me = AL/(6ρc²)    × [[ 2,  1], [ 1, 2]]

模态：      K p = ω² M p
谐响应：   (K - ω² M + iωY) p = iω Qin
```

`Y` 是末端体积声导纳的对角矩阵，元素为 `1/Z`。采用 `exp(+iωt)` 约定。非零规定声压通过自由/已知自由度分块移到右端项，不能简单将其行列删除后忽略载荷。三通共节点装配实现压力连续与动态流量守恒。变径管使用各段中点流通面积，圆弧使用折线近似，随网格加密收敛。

模态采用 SciPy 对称广义特征值求解：小模型默认稠密，大模型采用负移位稀疏求解；已知拓扑决定常压零模态数量。谐响应用稀疏直接法逐频点求解，并计算约化方程的范数后向残差。小残差仅说明离散方程解得准确，不说明网格已收敛。

本版谐响应也使用一致质量的 FEM，**不是 OpenPulse 的 FETM 谐响应算法**。参考：[官方声学单元说明](https://open-pulse.readthedocs.io/en/latest/_modules/pulse/preprocessing/acoustic_element.html)、[官方求解器说明](https://open-pulse.readthedocs.io/en/latest/api/processing.html)。本地单元矩阵通过直接读取上游源函数进行数值对照；这里直接使用输入声速，不自动采用 OpenPulse 的管壁柔度声速修正。

## 范围与网格

本版为刚壁、无平均流、无分布粘热损耗的低频一维平面波模型。v0.4 支持组件独立密度和声速：组件 `fluid_speed_of_sound` 覆盖全局 `acoustic.speed_of_sound`，缺省或 null 时继承全局值，单元内参数恒定。可通过[材料库](materials.md)选择参考工况。v0.5 可将声压传给结构求解受迫响应；未实现双向声固反馈、平均流修正、粘热阻尼、辐射阻抗模型、穿孔板及高阶横向模态。

阀门、法兰与膨胀节使用给定内径的贯通声管等效，不会根据结构质量、惯量或刚度推导声学节流/腔体参数；阀门在声学模型中默认贯通。三通局部散射和弯头截面变形也未单独修正。膨胀节沿用现有单个等效连接单元，不能通过结构网格按钮细分；若其声学长度过长，应关注最长单元给出的频率限制。

程序按最高关注频率检查最长单元，少于每波长 10 个单元时给出加密提示，并用最大圆管内径估计首个横向截止频率 `1.841 c/(πD)`。这些是筛查指标：应继续加密比较关注频率、曲线峰位和幅值；接近或超过横向截止频率时应改用更高维模型。

当前验证包括开口—开口、开口—封闭、封闭—封闭解析频率；稀疏/稠密结果；质量正交性；密度和声速比例；无反射管的复压力及复流量激励；复阻抗传递关系；三通流量平衡；工程读写与复数导出；完整 Qt/VTK 声学工作流。详见 [验证记录](validation.md)。
