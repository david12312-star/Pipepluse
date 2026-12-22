"""Pure numerical paths, shared by the CAD preview and finite element mesh."""

import numpy as np

from .model import integer, positive


def unit(vector, label="direction"):
    vector = np.asarray(vector, dtype=float)
    if vector.shape != (3,) or not np.all(np.isfinite(vector)) or np.linalg.norm(vector) < 1e-12:
        raise ValueError(f"{label} must be a finite nonzero 3D vector")
    return vector / np.linalg.norm(vector)


def arc_points(start, tangent, normal, radius, angle_degrees, divisions):
    """True circular arc with an exact radius; no silent radius clamping."""
    integer(divisions, "arc divisions", 2)
    positive(radius, "bend radius")
    positive(angle_degrees, "bend angle")
    if angle_degrees > 180:
        raise ValueError("bend angle must be <= 180 degrees; use several bends for a larger turn")
    tangent, normal = unit(tangent), unit(normal, "plane normal")
    if abs(np.dot(tangent, normal)) > 1e-7:
        raise ValueError("bend tangent and plane normal must be perpendicular")
    radial = -radius*np.cross(normal, tangent)
    center = np.asarray(start, dtype=float) - radial
    angles = np.linspace(0, np.deg2rad(angle_degrees), divisions+1)
    return center + np.cos(angles)[:, None]*radial + np.sin(angles)[:, None]*np.cross(normal, radial)


def project_to_segment(point, start, end):
    delta = np.asarray(end) - start
    fraction = np.clip(np.dot(np.asarray(point)-start, delta)/np.dot(delta, delta), 0, 1)
    return np.asarray(start)+fraction*delta, float(fraction)
