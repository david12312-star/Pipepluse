"""Solve K phi = omega^2 M phi for real, undamped structural modes."""

from dataclasses import dataclass

import numpy as np
from scipy.linalg import eigh
from scipy.sparse import diags
from scipy.sparse.linalg import ArpackNoConvergence, eigsh, norm

from .assembly import assemble, rigid_mode_count
from .model import DOFS, Model, integer


@dataclass
class ModalResult:
    frequencies_hz: np.ndarray
    mode_shapes: np.ndarray  # (nodes, 6, modes), mass-normalized
    node_ids: tuple[int, ...]
    eigenvalues: np.ndarray
    relative_residuals: np.ndarray
    backward_errors: np.ndarray
    rigid_modes: np.ndarray
    total_rigid_modes: int
    free_dof_count: int
    solver: str
    warnings: list[str]

    def to_dict(self):
        return {
            "frequencies_hz": self.frequencies_hz.tolist(),
            "eigenvalues_rad2_s2": self.eigenvalues.tolist(),
            "node_ids": list(self.node_ids), "dof_order": list(DOFS),
            "mode_shapes": self.mode_shapes.tolist(),
            "normalization": "phi.T @ M @ phi = I; shape = [node][dof][mode]",
            "relative_residuals": self.relative_residuals.tolist(),
            "backward_errors": self.backward_errors.tolist(),
            "rigid_modes": self.rigid_modes.tolist(),
            "total_rigid_modes": self.total_rigid_modes,
            "free_dof_count": self.free_dof_count,
            "solver": self.solver, "warnings": self.warnings,
        }


def solve_modes(model: Model, modes=12, method="auto"):
    """Return the lowest modes, INCLUDING zero-frequency rigid modes.

    Dense symmetric solver for <=600 free DOFs, sparse shift-invert otherwise.
    Sparse full-spectrum requests are rejected to avoid accidental dense OOM.
    """
    integer(modes, "modes")
    if method not in ("auto", "dense", "sparse"):
        raise ValueError("method must be auto, dense or sparse")
    assembly = assemble(model)
    k, m = assembly.stiffness, assembly.mass
    n = k.shape[0]
    rigid_count, components = rigid_mode_count(model)
    messages = list(model.diagnostics)
    if components > 1:
        messages.append(f"Model has {components} disconnected pipe components.")
    if rigid_count:
        messages.append(f"{rigid_count} rigid-body modes exist; zero frequencies are included in mode count.")
    if modes > n:
        messages.append(f"Requested {modes} modes, but only {n} free DOFs exist; returning {n}.")
    wanted = min(modes, n)
    # Include all rigid modes plus one elastic mode in internal calculation.
    count = min(n, max(wanted, rigid_count + 1))
    selected = ("dense" if n <= 600 else "sparse") if method == "auto" else method
    if selected == "sparse" and count >= n:
        if n <= 600:
            selected = "dense"
        else:
            raise ValueError("sparse solver requires fewer modes than free DOFs; reduce modes or use method='dense'")
    if np.any(m.diagonal() <= 0):
        raise ValueError("mass matrix has nonpositive diagonal")
    # Balance translation and rotation units before the eigensolve.
    scaling = 1 / np.sqrt(m.diagonal())
    d = diags(scaling)
    kb, mb = (d @ k @ d).tocsr(), (d @ m @ d).tocsr()
    try:
        if selected == "dense":
            values, vectors = eigh(kb.toarray(), mb.toarray(), subset_by_index=(0, count - 1))
        else:
            # A shift extremely close to the rigid-body eigenvalues amplifies
            # roundoff and can spoil elastic vectors of stiff free structures.
            # Scale the negative shift when the known nullspace is nonempty.
            shift = -max(1., float(np.median(kb.diagonal()))*1e-5) if rigid_count else -1.
            values, vectors = eigsh(kb, M=mb, k=count, sigma=shift, which="LM", tol=1e-12,
                                    ncv=min(n, max(2*count+1, 4*count+12)),
                                    maxiter=max(1000, 10*n), v0=np.random.default_rng(0).normal(size=n))
    except ArpackNoConvergence as exc:
        raise ValueError("sparse modal solver did not converge; check the model or try a coarser mesh") from exc
    except (np.linalg.LinAlgError, RuntimeError) as exc:
        raise ValueError(f"eigenvalue solution failed; check material, geometry and supports: {exc}") from exc
    order = np.argsort(values)
    values, vectors = values[order], scaling[:, None] * vectors[:, order]
    # Topology determines the nullity. Never take abs() of negative eigenvalues.
    spectral_scale = max(float(norm(kb, np.inf)), 1.0)
    if rigid_count and np.max(np.abs(values[:rigid_count])) > 1e-8 * spectral_scale:
        raise ValueError("computed rigid modes disagree with support topology; check numerical conditioning")
    if np.any(values[rigid_count:] <= 0):
        raise ValueError("nonpositive elastic eigenvalue; check model conditioning and units")
    values[:rigid_count] = 0
    values, vectors = values[:wanted], vectors[:, :wanted]
    rigid = np.arange(wanted) < rigid_count
    residuals, backward_errors = [], []
    stiffness_norm, mass_norm = float(norm(k, np.inf)), float(norm(m, np.inf))
    for index, value in enumerate(values):
        vector = vectors[:, index]
        vector /= np.sqrt(vector @ (m @ vector))
        # Fix only the sign; repeated eigenvalues may have any orthonormal basis.
        vector *= 1 if vector[np.argmax(np.abs(vector))] >= 0 else -1
        kv, mv = k @ vector, m @ vector
        denominator = (stiffness_norm * np.linalg.norm(vector) if rigid[index]
                       else np.linalg.norm(kv) + abs(value)*np.linalg.norm(mv))
        residual = np.linalg.norm(kv - value*mv)
        residuals.append(residual / max(denominator, np.finfo(float).tiny))
        backward_errors.append(residual / ((stiffness_norm + abs(value)*mass_norm)*np.linalg.norm(vector)))
    residuals = np.array(residuals)
    backward_errors = np.array(backward_errors)
    if np.max(backward_errors) > 1e-10 or np.max(residuals) > 1e-3:
        raise ValueError(f"modal residual is too large ({max(residuals):.2e}); check mesh conditioning, units or use another solver method")
    if np.max(residuals) > 1e-5:
        messages.append("Some force-relative residuals exceed 1e-5 despite small backward errors; "
                        "very soft modes are sensitive to floating-point cancellation. Check convergence.")
    full = np.zeros((6*len(assembly.node_ids), wanted))
    full[assembly.free_dofs] = vectors
    return ModalResult(np.sqrt(values)/(2*np.pi), full.reshape(-1, 6, wanted), assembly.node_ids,
                       values, residuals, backward_errors, rigid, rigid_count, n, selected, messages)
