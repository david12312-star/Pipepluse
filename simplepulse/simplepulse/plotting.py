"""Modal plots. Deformation is magnified for display, never a physical amplitude."""

import numpy as np
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d.art3d import Line3DCollection


def plot_mode(model, result, mode=1, figure=None):
    if isinstance(mode, bool) or not isinstance(mode, (int, np.integer)) or not 1 <= mode <= len(result.frequencies_hz):
        raise ValueError("mode index must be between 1 and the number of solved modes")
    figure = figure if figure is not None else Figure(figsize=(10, 5), constrained_layout=True)
    figure.clear()
    ax = figure.add_subplot(121, projection="3d")
    rotation_ax = figure.add_subplot(122)
    coordinates = np.array([model.nodes[n] for n in result.node_ids])
    shape = result.mode_shapes[:, :, mode-1]
    span = max(float(np.max(np.ptp(coordinates, axis=0))), 1e-12)
    amplitude = np.max(np.linalg.norm(shape[:, :3], axis=1))
    # Pure torsion has only numerical translation noise: do not amplify it.
    characteristic = max(amplitude, span*np.max(np.linalg.norm(shape[:, 3:], axis=1)))
    scale = 0.15*span/amplitude if amplitude > 1e-8*characteristic else 0.0
    deformed = coordinates + scale*shape[:, :3]
    positions = {node: i for i, node in enumerate(result.node_ids)}
    edges = np.array([[positions[e.start], positions[e.end]] for e in model.elements])
    ax.add_collection3d(Line3DCollection(coordinates[edges], colors="#9ca3af", linestyles="--", linewidths=1.3, label="Undeformed"))
    ax.add_collection3d(Line3DCollection(deformed[edges], colors="#2563eb", linewidths=2.5, label="Mode (magnified)"))
    fixed_nodes = sorted({n for n, _ in model.constraints})
    if fixed_nodes:
        points = np.array([model.nodes[n] for n in fixed_nodes])
        ax.scatter(*points.T, marker="s", c="#dc2626", s=25, label="Constrained node")
    center = (coordinates.max(axis=0) + coordinates.min(axis=0))/2
    for setter, mid in zip((ax.set_xlim, ax.set_ylim, ax.set_zlim), center):
        setter(mid - 0.65*span, mid + 0.65*span)
    ax.set_box_aspect((1, 1, 1))
    ax.set(xlabel="X [m]", ylabel="Y [m]", zlabel="Z [m]", title="Translation (arbitrary amplitude)")
    ax.legend(fontsize=8)
    rotation = shape[:, 3:]
    maximum = np.max(np.abs(rotation))
    if maximum:
        rotation = rotation / maximum
    for i, label in enumerate(("rx", "ry", "rz")):
        rotation_ax.plot(np.arange(len(coordinates)), rotation[:, i], label=label, linewidth=1.3)
    rotation_ax.set(xlabel="Node index in exported node_ids", ylabel="Relative rotation",
                    title="Nodal rotations (torsional modes visible)", ylim=(-1.1, 1.1))
    rotation_ax.grid(alpha=0.2)
    rotation_ax.legend()
    kind = "rigid" if result.rigid_modes[mode-1] else "elastic"
    figure.suptitle(f"Mode {mode} | {result.frequencies_hz[mode-1]:.6g} Hz | {kind}")
    return figure
