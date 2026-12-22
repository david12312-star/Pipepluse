"""One-dimensional, rigid-wall pressure FEM on the shared pipe graph (SI).

The lossless element follows OpenPulse's FEMAcousticElement. Harmonic response
uses the same consistent FEM with passive terminal impedances, e^(+i omega t),
and volume velocity positive INTO the network. It is not OpenPulse's FETM.
"""

from dataclasses import dataclass
import csv
import json
from pathlib import Path
import warnings

import numpy as np
from scipy.linalg import eigh
from scipy.sparse import coo_matrix, diags
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import ArpackNoConvergence, MatrixRankWarning, eigsh, norm, spsolve

from .model import integer, positive


BOUNDARIES = {"closed": "封闭管端", "open": "理想开口端", "pressure": "压力脉动源",
              "volume_velocity": "体积流量脉动源", "matched": "无反射终端", "impedance": "阻抗终端"}


def validate_config(config, nodes):
    """Validate persisted input without requiring a meshed/nonempty project."""
    from .io import fields
    fields(config, ("speed_of_sound", "boundaries", "analysis"), ("speed_of_sound",), "acoustic")
    positive(config["speed_of_sound"], "acoustic.speed_of_sound [m/s]")
    boundaries = config.get("boundaries", [])
    if not isinstance(boundaries, list):
        raise ValueError("acoustic.boundaries must be an array")
    seen = set()
    for boundary in boundaries:
        fields(boundary, ("node", "type", "real", "imag", "display_scale", "display_rotation", "impedance_basis"), ("node", "type"), "acoustic boundary")
        if boundary.get('impedance_basis', 'volume') not in ('volume', 'specific'):
            raise ValueError('impedance_basis must be volume or specific')
        if 'impedance_basis' in boundary and boundary['type'] != 'impedance':
            raise ValueError('impedance_basis applies only to impedance boundaries')
        scale=boundary.get('display_scale',1.)
        positive(scale,'boundary display scale')
        if not .25<=scale<=4: raise ValueError('设备显示比例应在 0.25–4 之间')
        rotation=boundary.get('display_rotation',0.)
        if isinstance(rotation,bool) or not isinstance(rotation,(int,float)) or not np.isfinite(rotation): raise ValueError('显示旋转角度无效')
        node, kind = boundary["node"], boundary["type"]
        integer(node, "acoustic boundary node", 0)
        if node not in nodes or node in seen:
            raise ValueError("声学边界节点不存在，或同一节点设置了多个声学边界")
        seen.add(node)
        if kind not in BOUNDARIES:
            raise ValueError(f"unknown acoustic boundary type: {kind}")
        for key in ("real", "imag"):
            value = boundary.get(key, 0.)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not np.isfinite(value):
                raise ValueError("声学边界实部和虚部必须为有限数值")
        value = complex(boundary.get("real", 0.), boundary.get("imag", 0.))
        if kind in ("closed", "open", "matched") and value != 0:
            raise ValueError("封闭端、开口和无反射端不接受额外激励数值")
        if kind == "impedance" and (abs(value) == 0 or value.real < 0):
            raise ValueError("体积声阻抗必须非零，且实部不能为负；开口请选择 p=0")
    settings = config.get("analysis", {})
    fields(settings, ("kind", "modes", "method", "fmin", "fmax", "points", "loss_factor", "rayleigh_alpha", "rayleigh_beta", "capped", "wave_method", "wall_compliance", "acoustic_loss_factor", "damping_scope"), context="acoustic.analysis")
    if settings.get('wave_method', 'fem') not in ('fem', 'fetm'):
        raise ValueError('wave_method must be fem or fetm')
    if not isinstance(settings.get('wall_compliance', False), bool):
        raise ValueError('wall_compliance must be boolean')
    positive(settings.get('acoustic_loss_factor', 0.), 'acoustic loss factor', True)
    if settings.get('damping_scope', 'elements') not in ('elements', 'total'):
        raise ValueError('damping_scope must be elements or total')
    if settings.get("kind", "modal") not in ("modal", "harmonic", "coupled"):
        raise ValueError("acoustic analysis.kind must be modal, harmonic or coupled")
    for key in ('loss_factor', 'rayleigh_alpha', 'rayleigh_beta'):
        positive(settings.get(key, 0.), key, True)
    if not isinstance(settings.get('capped', True), bool):
        raise ValueError('capped must be boolean')
    integer(settings.get("modes", 12), "acoustic modes")
    if settings.get("method", "auto") not in ("auto", "dense", "sparse"):
        raise ValueError("acoustic method must be auto, dense or sparse")
    lo, hi = settings.get("fmin", 1.), settings.get("fmax", 500.)
    positive(lo, "minimum harmonic frequency [Hz]")
    positive(hi, "maximum harmonic frequency [Hz]")
    if hi <= lo:
        raise ValueError("扫频终止频率必须大于起始频率")
    integer(settings.get("points", 201), "frequency points", 2)
    if settings.get("points", 201) > 10000:
        raise ValueError("单次扫频最多 10000 个频点")


def elementary_matrices(length, area, density, speed_of_sound):
    for value, name in ((length, "length"), (area, "fluid area"), (density, "fluid density"),
                        (speed_of_sound, "speed of sound")):
        positive(value, name)
    stiffness = area/(density*length)*np.array([[1., -1.], [-1., 1.]])
    mass = area*length/(6*density*speed_of_sound**2)*np.array([[2., 1.], [1., 2.]])
    return stiffness, mass


def effective_sound_speed(model, element):
    """Input is free-fluid c when compliance is enabled; otherwise effective c."""
    c = element.fluid_speed_of_sound or model.acoustic['speed_of_sound']
    settings = model.acoustic.get('analysis', {})
    expansion = any(component['type'] == 'expansion_joint' and
        any((element.start, element.end) in zip(path[:-1], path[1:])
            for path in model.component_paths[cid])
        for cid, component in model.component_data.items())
    if settings.get('wall_compliance', False) and not expansion:
        s = element.section
        c /= np.sqrt(1+s.inner_diameter*element.fluid_density*c*c/(element.material.young_modulus*s.thickness))
    return c


def harmonic_operator(model, assembly, omega):
    """Pressure dynamic stiffness. Positive bulk loss is passive for exp(+iwt)."""
    settings = model.acoustic.get('analysis', {})
    loss = settings.get('acoustic_loss_factor', 0.)
    if settings.get('wave_method', 'fem') == 'fem':
        dynamic = assembly.stiffness-omega**2*assembly.mass/(1+1j*loss)
    else:
        positions = {n:i for i,n in enumerate(assembly.node_ids)}
        rows, cols, values = [], [], []
        for e in model.elements:
            length = np.linalg.norm(model.nodes[e.end]-model.nodes[e.start])
            k = omega/effective_sound_speed(model, e)/np.sqrt(1+1j*loss)
            z = k*length
            if abs(np.sin(z)) < 1e-12 and abs(z) > 1e-6:
                raise ValueError('FETM 单元传递矩阵位于极点，请细分单元或设置物理声学损耗')
            # sinc is analytic at zero, retaining the static limit.
            factor = e.section.fluid_area/(e.fluid_density*length)/np.sinc(z/np.pi)
            block = factor*np.array([[np.cos(z), -1], [-1, np.cos(z)]])
            ix = [positions[e.start], positions[e.end]]
            rows.extend(np.repeat(ix, 2)); cols.extend(np.tile(ix, 2)); values.extend(block.ravel())
        dynamic = coo_matrix((values, (rows, cols)), shape=assembly.stiffness.shape).tocsr()
    admittance = assembly.admittance.copy()
    for b in model.acoustic.get('boundaries', []):
        if b['type'] == 'matched':
            admittance[assembly.node_ids.index(b['node'])] /= np.sqrt(1+1j*loss)
    return (dynamic+1j*omega*diags(admittance)).tocsr()


@dataclass
class AcousticAssembly:
    stiffness: object
    mass: object
    node_ids: tuple
    prescribed: dict
    sources: np.ndarray
    admittance: np.ndarray
    constant_modes: int
    components: int
    warnings: list
    mesh_frequency_limit: float
    plane_wave_limit: float


def assemble_acoustic(model):
    if not model.elements:
        raise ValueError("请先添加管路组件")
    if not model.acoustic:
        raise ValueError("请先在“声学”页设置介质声速及声学边界")
    validate_config(model.acoustic, model.nodes)
    ids = tuple(sorted(model.nodes))
    indexes = {node: i for i, node in enumerate(ids)}
    count = len(ids)
    c = model.acoustic["speed_of_sound"]
    for component in model.component_data.values():
        selection = component.get("material_selections", {}).get("fluid")
        if selection and selection["properties"]["speed_of_sound"] is None and component.get("fluid_speed_of_sound") is None:
            raise ValueError(f"组件 C{component['id']} 所选流体未收录声速，请在组件属性中补填")
    rows, cols, kvals, mvals = [], [], [], []
    degree = np.zeros(count, dtype=int)
    terminal_impedance = {}
    terminal_area = {}
    mesh_limit, plane_wave_limit = np.inf, np.inf
    for element in model.elements:
        a, b = indexes[element.start], indexes[element.end]
        length = float(np.linalg.norm(model.nodes[element.end]-model.nodes[element.start]))
        if element.fluid_density <= 0:
            raise ValueError("声学计算要求所有管段流体密度大于零；请设置介质密度，并检查组件覆盖值")
        local_speed = effective_sound_speed(model, element)
        k, m = elementary_matrices(length, element.section.fluid_area, element.fluid_density, local_speed)
        ix = [a, b]
        rows.extend(np.repeat(ix, 2))
        cols.extend(np.tile(ix, 2))
        kvals.extend(k.ravel())
        mvals.extend(m.ravel())
        degree[ix] += 1
        for i in ix:
            terminal_impedance[i] = element.fluid_density*local_speed/element.section.fluid_area
            terminal_area[i] = element.section.fluid_area
        mesh_limit = min(mesh_limit, local_speed/(10*length))
        plane_wave_limit = min(plane_wave_limit, 1.841*local_speed/(np.pi*element.section.inner_diameter))
    if np.any(degree == 0):
        raise ValueError("声学模型包含未连接的节点")
    shape = (count, count)
    k = coo_matrix((kvals, (rows, cols)), shape=shape).tocsr()
    m = coo_matrix((mvals, (rows, cols)), shape=shape).tocsr()
    prescribed, sources, admittance = {}, np.zeros(count, complex), np.zeros(count, complex)
    settings = model.acoustic.get('analysis', {})
    messages = [('管壁柔性修正声速（K=ρc²）；' if settings.get('wall_compliance', False) else '使用输入有效声速，不重复修正管壁柔性；') + '一维无平均流模型；声学损耗为等效体积模量损耗，非粘热模型。']
    for boundary in model.acoustic.get("boundaries", []):
        i, kind = indexes[boundary["node"]], boundary["type"]
        value = complex(boundary.get("real", 0.), boundary.get("imag", 0.))
        if kind in ("closed", "matched", "impedance") and degree[i] != 1:
            raise ValueError("封闭端、无反射端和阻抗端只能设置在管网末端，不能用于切断内部连接")
        if kind in ("open", "pressure"):
            prescribed[i] = value if kind == "pressure" else 0j
        elif kind == "volume_velocity":
            sources[i] = value
        elif kind in ("matched", "impedance"):
            if kind == 'impedance' and boundary.get('impedance_basis', 'volume') == 'specific':
                value /= terminal_area[i]
            admittance[i] = 1/(terminal_impedance[i] if kind == "matched" else value)
    components, labels = connected_components(k, directed=False)
    anchored = {labels[i] for i in prescribed}
    constant_modes = components-len(anchored)
    if components > 1:
        messages.append(f"管网含 {components} 个不连通区域，请检查连接。")
    if any(c["type"] in ("valve", "flange", "expansion_joint") for c in model.component_data.values()):
        messages.append("阀门、法兰和膨胀节按给定内径的贯通声管等效；内部腔体和节流损失未建模。")
    return AcousticAssembly(k, m, ids, prescribed, sources, admittance, constant_modes, components,
                            messages, mesh_limit, plane_wave_limit)


@dataclass
class AcousticResult:
    analysis: str
    frequencies_hz: np.ndarray
    pressures: np.ndarray  # [node, mode/frequency]; modal M-normalized, harmonic Pa peak phasors.
    node_ids: tuple
    relative_residuals: np.ndarray
    zero_modes: np.ndarray
    solver: str
    warnings: list

    def to_dict(self):
        return dict(analysis=f"acoustic_{self.analysis}", frequencies_hz=self.frequencies_hz.tolist(),
                    node_ids=list(self.node_ids), pressures_real=self.pressures.real.tolist(),
                    pressures_imag=self.pressures.imag.tolist(), relative_residuals=self.relative_residuals.tolist(),
                    zero_modes=self.zero_modes.tolist(), solver=self.solver, warnings=self.warnings,
                    normalization="p.T M p = I; arbitrary modal amplitude" if self.analysis == "modal" else
                                  "Pa peak complex phasor; real(p exp(+i omega t)); Q positive into network")


def _frequency_warnings(assembly, maximum):
    messages = list(assembly.warnings)
    if maximum > assembly.mesh_frequency_limit:
        messages.append(f"最高频率处最长单元不足每波长 10 个；建议加密，当前建议上限约 {assembly.mesh_frequency_limit:.1f} Hz。")
    if maximum >= assembly.plane_wave_limit:
        messages.append(f"频率达到圆管首个横向模态截止估计 {assembly.plane_wave_limit:.1f} Hz；一维平面波模型不再适用。")
    return messages


def solve_acoustic_modes(model, modes=12, method="auto"):
    integer(modes, "modes")
    if method not in ("auto", "dense", "sparse"):
        raise ValueError("method must be auto, dense or sparse")
    assembly = assemble_acoustic(model)
    if np.any(assembly.admittance):
        raise ValueError("当前声学模态为无阻尼实模态；阻抗端/无反射端请使用谐响应，或明确改为开口/封闭边界")
    free = np.array([i for i in range(len(assembly.node_ids)) if i not in assembly.prescribed], dtype=int)
    n = len(free)
    if not n:
        raise ValueError("所有声压自由度均被规定，无法求解声学模态")
    wanted = min(modes, n)
    count = min(n, max(wanted, assembly.constant_modes+1))
    k, m = (a[free][:, free].tocsr() for a in (assembly.stiffness, assembly.mass))
    scaling = 1/np.sqrt(m.diagonal())
    d = diags(scaling)
    kb, mb = (d @ a @ d for a in (k, m))
    selected = ("dense" if n <= 600 else "sparse") if method == "auto" else method
    if selected == "sparse" and count >= n:
        if n > 600:
            raise ValueError("稀疏求解阶数必须小于自由度数")
        selected = "dense"
    try:
        if selected == "dense":
            values, vectors = eigh(kb.toarray(), mb.toarray(), subset_by_index=(0, count-1))
        else:
            shift = -max(1., float(np.median(kb.diagonal()))*1e-5)
            values, vectors = eigsh(kb, M=mb, k=count, sigma=shift, which="LM", tol=1e-11,
                                    v0=np.random.default_rng(0).normal(size=n), maxiter=max(1000, 10*n))
    except (ArpackNoConvergence, np.linalg.LinAlgError, RuntimeError) as exc:
        raise ValueError(f"声学特征值求解失败：{exc}") from exc
    order = np.argsort(values)
    values, vectors = values[order], scaling[:, None]*vectors[:, order]
    nullity = assembly.constant_modes
    if np.any(np.abs(values[:nullity]) > 1e-8*max(float(norm(kb, np.inf)), 1.)) or np.any(values[nullity:] <= 0):
        raise ValueError("声学零模态与管网拓扑不一致，请检查输入与数值条件")
    values[:nullity] = 0.
    values, vectors = values[:wanted], vectors[:, :wanted]
    residuals = []
    for j, value in enumerate(values):
        v = vectors[:, j]
        v /= np.sqrt(v @ (m @ v))
        v *= 1 if v[np.argmax(abs(v))] >= 0 else -1
        kv, mv = k @ v, m @ v
        denominator = float(norm(k, np.inf))*np.linalg.norm(v) if j < nullity else np.linalg.norm(kv)+value*np.linalg.norm(mv)
        residuals.append(np.linalg.norm(kv-value*mv)/max(denominator, np.finfo(float).tiny))
    residuals = np.array(residuals)
    if np.max(residuals) > 1e-4:
        raise ValueError("声学模态残差过大，请检查网格和参数尺度")
    pressures = np.zeros((len(assembly.node_ids), wanted))
    pressures[free] = vectors
    frequencies = np.sqrt(values)/(2*np.pi)
    messages = _frequency_warnings(assembly, frequencies[-1])
    if model.acoustic.get('analysis', {}).get('acoustic_loss_factor', 0.):
        messages.append('声学模态仍采用无损 FEM 实特征值；声学损耗只参与谐响应。')
    if nullity:
        messages.append(f"含 {nullity} 个封闭区域的常压零模态，这是声压参考自由度，不是结构刚体运动。")
    if any(assembly.prescribed.values()) or np.any(assembly.sources):
        messages.append("模态计算将规定声压齐次化为零，体积速度激励不参与特征值计算。")
    if modes > n:
        messages.append(f"仅有 {n} 个自由声压自由度，已返回全部 {n} 阶。")
    return AcousticResult("modal", frequencies, pressures, assembly.node_ids, residuals,
                          np.arange(wanted) < nullity, selected, messages)


def solve_acoustic_harmonic(model, frequencies):
    frequencies = np.asarray(frequencies, dtype=float)
    if frequencies.ndim != 1 or not 1 <= len(frequencies) <= 10000 or not np.all(np.isfinite(frequencies)) or np.any(frequencies <= 0) or np.any(np.diff(frequencies) <= 0):
        raise ValueError("扫频频率须为有限、正值、严格递增数组（最多 10000 点）")
    assembly = assemble_acoustic(model)
    if not np.any(assembly.sources) and not any(assembly.prescribed.values()):
        raise ValueError("谐响应需要非零声压或体积速度激励")
    n = len(assembly.node_ids)
    fixed = np.array(sorted(assembly.prescribed), dtype=int)
    free = np.array([i for i in range(n) if i not in assembly.prescribed], dtype=int)
    pressures = np.zeros((n, len(frequencies)), complex)
    prescribed_values = np.array([assembly.prescribed[i] for i in fixed])
    residuals = []
    for j, frequency in enumerate(frequencies):
        omega = 2*np.pi*frequency
        dynamic = harmonic_operator(model, assembly, omega)
        rhs = 1j*omega*assembly.sources
        pressures[fixed, j] = prescribed_values
        if len(free):
            reduced = dynamic[free][:, free]
            load = rhs[free]-dynamic[free][:, fixed] @ prescribed_values
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", MatrixRankWarning)
                    pressures[free, j] = spsolve(reduced, load)
            except (MatrixRankWarning, RuntimeError) as exc:
                raise ValueError(f"{frequency:g} Hz 处声学方程奇异，可能位于无损系统共振点；请检查终端阻抗") from exc
            p = pressures[free, j]
            residual = np.linalg.norm(reduced @ p-load)/max(float(norm(reduced, np.inf))*np.linalg.norm(p)+np.linalg.norm(load), np.finfo(float).tiny)
        else:
            residual = 0.
        if not np.all(np.isfinite(pressures[:, j])) or not np.isfinite(residual) or residual > 1e-8:
            raise ValueError(f"{frequency:g} Hz 处声学响应求解失败或残差过大")
        residuals.append(residual)
    messages = _frequency_warnings(assembly, frequencies[-1])
    if not np.any(assembly.admittance.real > 0) and not model.acoustic.get('analysis', {}).get('acoustic_loss_factor', 0.):
        messages.append("模型没有耗散阻抗；无损共振处响应不有界，离散扫频峰值不能视为实际有限峰值。")
    return AcousticResult("harmonic", frequencies, pressures, assembly.node_ids, np.array(residuals),
                          np.zeros(len(frequencies), dtype=bool), 'sparse direct '+model.acoustic.get('analysis', {}).get('wave_method', 'fem').upper(), messages)


def solve_acoustic(model, kind=None, modes=None, method=None, frequencies=None):
    settings = model.acoustic.get("analysis", {})
    kind = kind or settings.get("kind", "modal")
    if kind == 'coupled':
        from .coupled import solve_coupled
        return solve_coupled(model, frequencies)
    if kind == "modal":
        return solve_acoustic_modes(model, settings.get("modes", 12) if modes is None else modes,
                                    settings.get("method", "auto") if method is None else method)
    if kind != "harmonic":
        raise ValueError("acoustic analysis must be modal or harmonic")
    if frequencies is None:
        validate_config(model.acoustic, model.nodes)
        frequencies = np.linspace(settings.get("fmin", 1.), settings.get("fmax", 500.), settings.get("points", 201))
    return solve_acoustic_harmonic(model, frequencies)


def save_acoustic_results(model, result, directory):
    destination = Path(directory)
    destination.mkdir(parents=True, exist_ok=True)
    payload = result.to_dict()
    payload.update(name=model.name, coordinates_m=[model.nodes[n].tolist() for n in result.node_ids])
    (destination/"acoustic_results.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    np.savez_compressed(destination/"acoustic_results.npz", frequencies_hz=result.frequencies_hz,
                        pressures=result.pressures, node_ids=result.node_ids)
    with (destination/"acoustic_pressures.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["index", "frequency_hz", "node", "pressure_real", "pressure_imag", "magnitude", "phase_deg", "relative_residual"])
        for j, frequency in enumerate(result.frequencies_hz):
            for i, node in enumerate(result.node_ids):
                p = result.pressures[i, j]
                writer.writerow([j+1, frequency, node, p.real, p.imag, abs(p), np.angle(p, deg=True), result.relative_residuals[j]])
    return destination


def plot_acoustic(model, result, index=0, node=None):
    from matplotlib.figure import Figure
    figure = Figure(figsize=(9, 5), layout="constrained")
    if result.analysis == "harmonic":
        i = result.node_ids.index(node) if node is not None else int(np.argmax(np.max(abs(result.pressures), axis=1)))
        ax = figure.add_subplot(111)
        ax.plot(result.frequencies_hz, abs(result.pressures[i]), color="#1672b8")
        ax.set(xlabel="Frequency [Hz]", ylabel="Pressure peak amplitude [Pa]", title=f"Acoustic response at N{result.node_ids[i]}")
        ax.grid(alpha=.25)
    else:
        from mpl_toolkits.mplot3d.art3d import Line3DCollection
        from matplotlib.colors import Normalize
        ax = figure.add_subplot(111, projection="3d")
        mapping = dict(zip(result.node_ids, result.pressures[:, index]))
        scale = max(float(np.max(abs(result.pressures[:, index]))), np.finfo(float).tiny)
        segments = [[model.nodes[e.start], model.nodes[e.end]] for e in model.elements]
        colors = [(mapping[e.start]+mapping[e.end])/(2*scale) for e in model.elements]
        collection = Line3DCollection(segments, cmap="coolwarm", norm=Normalize(-1, 1), linewidths=4)
        collection.set_array(np.asarray(colors))
        ax.add_collection3d(collection)
        coords = np.array([model.nodes[n] for n in result.node_ids])
        ax.auto_scale_xyz(*coords.T)
        ax.set(xlabel="X [m]", ylabel="Y [m]", zlabel="Z [m]", title=f"Acoustic mode {index+1}: {result.frequencies_hz[index]:.3f} Hz")
        figure.colorbar(collection, ax=ax, label="Normalized pressure", shrink=.7)
    return figure
