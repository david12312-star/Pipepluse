"""Strict JSON model input and portable numerical result export."""

import csv
import json
from pathlib import Path

import numpy as np

from .model import DOFS, Material, Model, PipeSection, integer, positive


def fields(data, allowed, required=(), context="object"):
    if not isinstance(data, dict):
        raise ValueError(f"{context} must be an object")
    unknown = set(data) - set(allowed)
    missing = set(required) - set(data)
    if unknown or missing:
        raise ValueError(f"{context}: unknown fields {sorted(unknown)}, missing fields {sorted(missing)}")


def model_from_dict(data):
    if isinstance(data, dict) and "components" in data:
        from .project import Project
        project = Project.from_dict(data)
        return project.compile(), dict(project.data.get("analysis", {}))
    fields(data, ("name", "material", "section", "fluid_density", "nodes", "pipes", "supports", "masses", "analysis", "acoustic", "material_selections", "section_selection"),
           ("nodes", "pipes"), "model")
    if "section_selection" in data:
        from .sections import validate_section_record
        validate_section_record(data["section_selection"])
    model = Model(name=str(data.get("name", "Pipe model")))
    material_data = data.get("material", {})
    section_data = data.get("section", {})
    fields(material_data, ("young_modulus", "density", "poisson_ratio"), context="material")
    fields(section_data, ("outer_diameter", "thickness", "shear_factor", "insulation_thickness", "insulation_density"), context="section")
    Material(**material_data)
    PipeSection(**section_data)
    positive(data.get("fluid_density", 0.0), "fluid_density", True)
    for key in ("nodes", "pipes", "supports", "masses"):
        if not isinstance(data.get(key, []), list):
            raise ValueError(f"{key} must be an array")
    for node in data["nodes"]:
        fields(node, ("id", "xyz"), ("id", "xyz"), "node")
        model.add_node(node["id"], node["xyz"])
    for pipe in data["pipes"]:
        fields(pipe, ("start", "end", "divisions", "material", "section", "fluid_density", "fluid_speed_of_sound", "material_selections", "section_selection"), ("start", "end"), "pipe")
        if "material_selections" in pipe:
            from .materials import validate_selections
            validate_selections(pipe["material_selections"])
        if "section_selection" in pipe:
            from .sections import validate_section_record
            validate_section_record(pipe["section_selection"])
        local_material, local_section = pipe.get("material", {}), pipe.get("section", {})
        fields(local_material, ("young_modulus", "density", "poisson_ratio"), context="pipe material")
        fields(local_section, ("outer_diameter", "thickness", "shear_factor", "insulation_thickness", "insulation_density"), context="pipe section")
        model.add_pipe(pipe["start"], pipe["end"], Material(**(material_data | local_material)),
                       PipeSection(**(section_data | local_section)), pipe.get("divisions", 1),
                       pipe.get("fluid_density", data.get("fluid_density", 0.0)), pipe.get("fluid_speed_of_sound"))
    for support in data.get("supports", []):
        fields(support, ("node", "fixed", "springs"), ("node",), "support")
        model._node(support["node"])
        fixed = support.get("fixed", [])
        if fixed == "all":
            fixed = DOFS
        elif not isinstance(fixed, list):
            raise ValueError("support.fixed must be 'all' or an array of DOF names")
        model.fix(support["node"], fixed)
        springs = support.get("springs", {})
        fields(springs, DOFS, context="springs")
        model.add_spring(support["node"], **springs)
    for mass in data.get("masses", []):
        fields(mass, ("node", *DOFS), ("node",), "mass")
        model._node(mass["node"])
        model.add_mass(mass["node"], **{key: value for key, value in mass.items() if key != "node"})
    analysis = data.get("analysis", {})
    fields(analysis, ("modes", "method"), context="analysis")
    integer(analysis.get("modes", 12), "modes")
    if analysis.get("method", "auto") not in ("auto", "dense", "sparse"):
        raise ValueError("analysis.method must be auto, dense or sparse")
    if "acoustic" in data:
        from copy import deepcopy
        from .acoustic import validate_config
        validate_config(data["acoustic"], model.nodes)
        model.acoustic = deepcopy(data["acoustic"])
    if "material_selections" in data:
        from copy import deepcopy
        from .materials import validate_selections
        validate_selections(data["material_selections"])
        model.material_selections = deepcopy(data["material_selections"])
    return model, analysis


def load_model(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return model_from_dict(json.load(stream))


def save_results(model, result, directory):
    destination = Path(directory)
    destination.mkdir(parents=True, exist_ok=True)
    payload = result.to_dict()
    payload.update(name=model.name, coordinates_m=[model.nodes[n].tolist() for n in result.node_ids],
                   elements=[[e.start, e.end] for e in model.elements])
    (destination / "results.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    with (destination / "frequencies.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["mode", "frequency_hz", "kind", "relative_residual"])
        for index, frequency in enumerate(result.frequencies_hz):
            writer.writerow([index+1, frequency, "rigid" if result.rigid_modes[index] else "elastic", result.relative_residuals[index]])
    np.savez_compressed(destination / "modes.npz", frequencies_hz=result.frequencies_hz,
                        mode_shapes=result.mode_shapes, node_ids=result.node_ids,
                        coordinates_m=np.array([model.nodes[n] for n in result.node_ids]),
                        elements=np.array([[e.start, e.end] for e in model.elements]))
    return destination
