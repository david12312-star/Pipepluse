"""Editable component graph, versioned persistence, and deterministic meshing.

Geometry vertices are persistent support targets. Generated FE nodes are private
to compilation; mesh refinement never changes the support's physical location.
"""

from copy import deepcopy
from dataclasses import asdict, replace

import numpy as np

from .geometry import arc_points, unit
from .model import DOFS, Element, Material, Model, PipeSection, integer, positive

KINDS = {"pipe": "直管", "elbow": "圆弧弯头", "tee": "T 形三通", "reducer": "变径管",
         "valve": "阀门", "flange": "法兰", "expansion_joint": "膨胀节"}


class Project:
    def __init__(self, data=None):
        self.data = deepcopy(data) if data is not None else {
            "version": 2, "name": "未命名管路", "material": asdict(Material()),
            "section": asdict(PipeSection(shear_factor="auto")), "fluid_density": 0.0,
            "nodes": [{"id": 1, "xyz": [0., 0., 0.]}], "components": [], "supports": [], "masses": [],
            "analysis": {"modes": 12, "method": "auto"}}

    @classmethod
    def from_dict(cls, data):
        from .io import fields, model_from_dict
        if not isinstance(data, dict):
            raise ValueError("project must be a JSON object")
        if "components" not in data:
            model_from_dict(data)  # Validate legacy input before conversion.
            data = deepcopy(data)
            data["components"] = [dict(pipe, id=i+1, type="pipe") for i, pipe in enumerate(data.pop("pipes"))]
            data["version"] = 2
        fields(data, ("version", "name", "material", "section", "fluid_density", "nodes", "components", "supports", "masses", "analysis", "acoustic", "material_selections", "section_selection"),
               ("nodes", "components"), "project")
        if data.get("version", 2) != 2:
            raise ValueError("unsupported project version")
        return cls(data)

    def point(self, node):
        for item in self.data["nodes"]:
            if item["id"] == node:
                return np.array(item["xyz"], dtype=float)
        raise ValueError(f"unknown geometry node {node}")

    def port_section(self, node):
        """Exact endpoint section, for continuing reduced-diameter branches."""
        section = asdict(PipeSection(shear_factor="auto")) | self.data.get("section", {})
        for c in reversed(self.data["components"]):
            if node in [c.get(key) for key in ("start", "end", "center", "branch")]:
                section |= c.get("section", {})
                if c["type"] == "reducer" and node == c["end"]:
                    section |= c["end_section"]
                if c["type"] == "tee" and node == c["branch"]:
                    section |= c.get("branch_section", {})
                break
        return section

    def port_tangent(self, node):
        """Outward tangent for continuing an existing endpoint."""
        for c in reversed(self.data["components"]):
            if c["type"] == "tee" and node == c["branch"]:
                return unit(self.point(node)-self.point(c["center"]))
            if node == c["end"]:
                if c["type"] == "elbow":
                    t, n = unit(c["tangent"]), unit(c["normal"])
                    angle = np.deg2rad(c["angle"])
                    return t*np.cos(angle)+np.cross(n, t)*np.sin(angle)
                return unit(self.point(c["end"])-self.point(c["start"]))
            if node == c["start"]:
                return -unit(c["tangent"]) if c["type"] == "elbow" else unit(self.point(c["start"])-self.point(c["end"]))
        return np.array([1., 0., 0.])

    def set_mesh_size(self, size, component_id=None):
        positive(size, "mesh size")
        if component_id is not None:
            selected = next(c for c in self.data["components"] if c["id"] == component_id)
            if selected["type"] == "expansion_joint":
                raise ValueError("膨胀节采用一个等效连接单元，无需网格细分")
        for c in self.data["components"]:
            if c["type"] == "expansion_joint" or (component_id is not None and c["id"] != component_id):
                continue
            c.pop("divisions", None)
            c["mesh_size"] = size

    def add_point(self, xyz):
        point = np.asarray(xyz, dtype=float)
        if point.shape != (3,) or not np.all(np.isfinite(point)):
            raise ValueError("coordinates must be three finite numbers")
        # Explicit endpoint snap joins primitives; intersections aren't auto-welded.
        for node in self.data["nodes"]:
            if np.linalg.norm(point-np.array(node["xyz"])) < 1e-8:
                return node["id"]
        node_id = max((node["id"] for node in self.data["nodes"]), default=0)+1
        self.data["nodes"].append({"id": node_id, "xyz": point.tolist()})
        return node_id

    def append_component(self, kind, start, delta=(1, 0, 0), **settings):
        """Endpoint-based routing. Caller uses a copy for undoable transactions."""
        if kind not in KINDS:
            raise ValueError("unknown component type")
        a = self.point(start)
        component = dict(settings, type=kind, start=start)
        if kind == "elbow":
            component["tangent"] = unit(delta).tolist()
            points = arc_points(a, delta, settings.get("normal", [0, 0, 1]), settings.get("radius", .3),
                                settings.get("angle", 90), 20)
            component.update(normal=settings.get("normal", [0, 0, 1]), radius=settings.get("radius", .3),
                             angle=settings.get("angle", 90), end=self.add_point(points[-1]))
        else:
            delta = np.asarray(delta, dtype=float)
            unit(delta)
            component["end"] = self.add_point(a+delta)
            if kind == "tee":
                branch = unit(settings.pop("branch_direction", [0, 1, 0]), "branch direction")
                if abs(np.dot(unit(delta), branch)) > 1e-7:
                    raise ValueError("T branch must be perpendicular to the main run")
                branch_length = settings.pop("branch_length", .5)
                positive(branch_length, "branch length")
                component.pop("branch_direction", None)
                component.pop("branch_length", None)
                component["center"] = self.add_point(a+delta/2)
                component["branch"] = self.add_point(a+delta/2+branch_length*branch)
        component["id"] = max((c["id"] for c in self.data["components"]), default=0)+1
        if kind != "elbow":
            endpoints = {component["start"], component["end"]}
            for existing in self.data["components"]:
                if existing["type"] != "elbow" and {existing["start"], existing["end"]} == endpoints:
                    raise ValueError("这两个节点之间已有组件，请编辑该组件，避免重复建模")
        self.data["components"].append(component)
        return component

    def split_pipe(self, component_id, fraction=.5):
        """Insert a persistent node on a straight pipe for a support or a branch."""
        if not np.isfinite(fraction) or not 0 < fraction < 1:
            raise ValueError("split fraction must lie strictly between 0 and 1")
        item = next(c for c in self.data["components"] if c["id"] == component_id)
        if item["type"] != "pipe":
            raise ValueError("insert-node currently supports straight pipe components")
        a, b = self.point(item["start"]), self.point(item["end"])
        node = self.add_point(a+fraction*(b-a))
        second = deepcopy(item)
        second["id"] = max(c["id"] for c in self.data["components"])+1
        second["start"] = node
        item["end"] = node
        if "divisions" in item:
            total = item["divisions"]
            item["divisions"] = max(1, int(round(total*fraction)))
            second["divisions"] = max(1, total-item["divisions"])
        self.data["components"].append(second)
        return node

    def set_support(self, node, fixed=(), springs=None):
        self.point(node)
        self.data["supports"] = [s for s in self.data.get("supports", []) if s["node"] != node]
        if fixed or springs:
            self.data["supports"].append({"node": node, "fixed": list(fixed), "springs": springs or {}})

    def delete_component(self, component_id):
        self.data["components"] = [c for c in self.data["components"] if c["id"] != component_id]
        used = {c[key] for c in self.data["components"] for key in ("start", "end", "center", "branch") if key in c}
        if not used:
            used = {self.data["nodes"][0]["id"]}
        self.data["nodes"] = [n for n in self.data["nodes"] if n["id"] in used]
        for key in ("supports", "masses"):
            self.data[key] = [item for item in self.data.get(key, []) if item["node"] in used]
        if "acoustic" in self.data:
            self.data["acoustic"]["boundaries"] = [b for b in self.data["acoustic"].get("boundaries", []) if b["node"] in used]

    def compile(self, max_elements=None):
        from .io import fields, model_from_dict
        base = {key: deepcopy(value) for key, value in self.data.items() if key not in ("version", "components")}
        base["pipes"] = []
        model, _ = model_from_dict(base)
        components = self.data["components"]
        if not isinstance(components, list):
            raise ValueError("components must be an array")
        seen = set()
        common = ("id", "type", "start", "end", "material", "section", "fluid_density", "divisions", "mesh_size", "bending_flexibility", "fluid_speed_of_sound", "material_selections", "section_selection", "profile", "template_selection", "effective_area")
        special = {"pipe": (), "elbow": ("tangent", "normal", "radius", "angle"),
                   "tee": ("center", "branch", "branch_section"), "reducer": ("end_section",),
                   "valve": ("mass", "stiffness_scale", "inertia"), "flange": ("mass", "stiffness_scale", "inertia"),
                   "expansion_joint": ("mass", "joint_stiffness", "inertia")}
        for c in components:
            kind = c.get("type") if isinstance(c, dict) else None
            if kind not in special:
                raise ValueError(f"unknown component type: {kind}")
            fields(c, (*common, *special[kind]), ("id", "type", "start", "end", *({"elbow": ("tangent", "normal", "radius", "angle"),
                   "tee": ("center", "branch"), "reducer": ("end_section",), "expansion_joint": ("mass", "joint_stiffness"),
                   "valve": ("mass",), "flange": ("mass",)}.get(kind, ()))), "component")
            integer(c["id"], "component ID")
            if c["id"] in seen:
                raise ValueError("duplicate component ID")
            seen.add(c["id"])
            for key in ("start", "end", "center", "branch"):
                if key in c:
                    model._node(c[key])
            if "section_selection" in c:
                from .sections import validate_section_record
                validate_section_record(c["section_selection"])
            if 'profile' in c:
                from .component_properties import validate_profile
                validate_profile(kind,c['profile'])
            if c.get('effective_area') is not None:
                if kind!='expansion_joint': raise ValueError('有效压力面积仅用于膨胀节')
                positive(c['effective_area'],'effective pressure area')
            if 'template_selection' in c:
                selection=c['template_selection']
                fields(selection,('id','kind','name','source','notes'),('id','kind','name','source','notes'),'component template selection')
                if selection['kind']!=kind or not all(isinstance(v,str) for v in selection.values()): raise ValueError('构件模板快照无效')
            material = Material(**(self.data.get("material", {}) | c.get("material", {})))
            section = PipeSection(**(self.data.get("section", {}) | c.get("section", {})))
            fluid = c.get("fluid_density", self.data.get("fluid_density", 0))
            positive(fluid, "fluid density", True)
            sound_speed = c.get("fluid_speed_of_sound")
            if sound_speed is not None:
                positive(sound_speed, "component fluid speed of sound")
            if "material_selections" in c:
                from .materials import validate_selections
                validate_selections(c["material_selections"])
            flexibility = c.get("bending_flexibility", 1.0)
            positive(flexibility, "bending flexibility")
            if flexibility < 1:
                raise ValueError("bending flexibility must be >= 1")
            a, b = model.nodes[c["start"]], model.nodes[c["end"]]
            length = np.linalg.norm(b-a)
            positive(length, "component length")
            rotary = None
            if c.get("inertia") is not None:
                if not isinstance(c["inertia"], list) or len(c["inertia"]) != 3:
                    raise ValueError("component inertia must be three local rotational inertias")
                for value in c["inertia"]:
                    positive(value, "component rotational inertia")
                rotary = tuple(value/length for value in c["inertia"])
            mesh_size = c.get("mesh_size", .1)
            positive(mesh_size, "mesh size")
            if "divisions" in c:
                integer(c["divisions"], "divisions")
            paths = []
            first_element = len(model.elements)

            def add_path(start, end, points, section_start, section_end=None):
                if max_elements is not None and len(model.elements)+len(points)-1 > max_elements:
                    raise ValueError(f"实时预览最多显示 {max_elements} 个单元，请增大目标单元长度")
                chain = [start]
                for point in points[1:-1]:
                    node = max(model.nodes)+1
                    model.add_node(node, point)
                    chain.append(node)
                chain.append(end)
                for index, (u, v) in enumerate(zip(chain[:-1], chain[1:])):
                    local_section = section_start
                    if section_end is not None:
                        t = (index+.5)/(len(chain)-1)
                        local_section = replace(section_start,
                            outer_diameter=(1-t)*section_start.outer_diameter+t*section_end.outer_diameter,
                            thickness=(1-t)*section_start.thickness+t*section_end.thickness)
                    model.elements.append(Element(u, v, material, local_section, fluid, bending_flexibility=flexibility))
                paths.append(chain)

            def straight_path(start, end, sec, end_sec=None):
                size = np.linalg.norm(model.nodes[end]-model.nodes[start])
                positive(size, "component arm length")
                divisions = c.get("divisions", max(1, int(np.ceil(size/mesh_size))))
                if max_elements is not None and divisions+len(model.elements) > max_elements:
                    raise ValueError(f"实时预览最多显示 {max_elements} 个单元，请增大目标单元长度")
                add_path(start, end, np.linspace(model.nodes[start], model.nodes[end], divisions+1), sec, end_sec)

            if kind == "elbow":
                positive(c["radius"], "bend radius")
                if c["radius"] <= section.outer_diameter/2:
                    raise ValueError("bend centerline radius must exceed the pipe outer radius")
                arc_length = c["radius"]*np.deg2rad(c["angle"])
                divisions = c.get("divisions", max(8, int(np.ceil(arc_length/mesh_size)), int(np.ceil(c["angle"]/5))))
                if max_elements is not None and divisions+len(model.elements) > max_elements:
                    raise ValueError(f"实时预览最多显示 {max_elements} 个单元，请增大目标单元长度")
                points = arc_points(a, c["tangent"], c["normal"], c["radius"], c["angle"], divisions)
                if np.linalg.norm(points[-1]-b) > 1e-7:
                    raise ValueError("elbow endpoint does not match its radius/tangent/angle")
                add_path(c["start"], c["end"], points, section)
            elif kind == "tee":
                center, branch = model.nodes[c["center"]], model.nodes[c["branch"]]
                direction = unit(b-a)
                if np.linalg.norm(np.cross(center-a, direction)) > 1e-8 or not 0 < np.dot(center-a, direction) < length:
                    raise ValueError("tee center must lie inside its straight run")
                if abs(np.dot(unit(branch-center), direction)) > 1e-7:
                    raise ValueError("T branch must be perpendicular to run")
                branch_section = PipeSection(**(asdict(section) | c.get("branch_section", {})))
                if branch_section.outer_diameter > section.outer_diameter:
                    raise ValueError("tee branch diameter cannot exceed run diameter")
                straight_path(c["start"], c["center"], section)
                straight_path(c["center"], c["end"], section)
                straight_path(c["center"], c["branch"], branch_section)
            elif kind == "expansion_joint":
                values = c["joint_stiffness"]
                if not isinstance(values, list) or len(values) != 6:
                    raise ValueError("joint_stiffness must contain six local-axis values")
                for value in values:
                    positive(value, "expansion joint stiffness")
                positive(c["mass"], "component total dry mass")
                model.elements.append(Element(c["start"], c["end"], material, section, fluid,
                                               dry_line_mass=c["mass"]/length, joint_stiffness=tuple(values), dry_rotary_inertia=rotary))
                paths.append([c["start"], c["end"]])
            else:
                end_section = PipeSection(**(asdict(section) | c["end_section"])) if kind == "reducer" else None
                straight_path(c["start"], c["end"], section, end_section)
            if kind in ("valve", "flange"):
                positive(c["mass"], "component total dry mass")
                scale = c.get("stiffness_scale", 10.0)
                positive(scale, "component stiffness scale")
                for index in range(first_element, len(model.elements)):
                    model.elements[index] = replace(model.elements[index], dry_line_mass=c["mass"]/length, stiffness_scale=scale,
                                                    dry_rotary_inertia=rotary)
            model.component_paths[c["id"]] = paths
            if sound_speed is not None:
                for index in range(first_element, len(model.elements)):
                    model.elements[index] = replace(model.elements[index], fluid_speed_of_sound=sound_speed)
            model.component_data[c["id"]] = deepcopy(c)
        if any(c["type"] in ("tee", "elbow") for c in components):
            model.diagnostics.append("Elbows/tees use centerline beam segments and user bending flexibility; local shell deformation is not resolved.")
        if any(c["type"] in ("valve", "flange", "expansion_joint") for c in components):
            model.diagnostics.append("Special component mass/stiffness are equivalent inputs; omitted rotational inertias are estimated from the annular section.")
        used = {n for e in model.elements for n in (e.start, e.end)}
        if used:
            targeted = {n for n, _ in model.constraints | set(model.springs) | set(model.masses)}
            targeted |= {b["node"] for b in model.acoustic.get("boundaries", [])}
            if targeted-used:
                raise ValueError("a support or mass targets an unconnected geometry point")
            model.nodes = {n: point for n, point in model.nodes.items() if n in used}
        return model


def demo_project():
    project = Project()
    project.data["name"] = "三通支路 · 充液管系"
    project.data["fluid_density"] = 1000.0
    pipe = project.append_component("pipe", 1, [1.5, 0, 0])
    tee = project.append_component("tee", pipe["end"], [1.0, 0, 0], branch_direction=[0, 1, 0], branch_length=.8,
                                   branch_section={"outer_diameter": .0889, "thickness": .005})
    valve = project.append_component("valve", tee["end"], [.25, 0, 0], mass=12, stiffness_scale=10)
    elbow = project.append_component("elbow", valve["end"], [1, 0, 0], normal=[0, 0, 1], radius=.3, angle=90,
                                     bending_flexibility=1.0)
    project.append_component("pipe", elbow["end"], [0, 1.2, 0])
    reducer = project.append_component("reducer", tee["branch"], [0, .35, 0],
        section={"outer_diameter": .0889, "thickness": .005}, end_section={"outer_diameter": .0603, "thickness": .004})
    project.append_component("flange", reducer["end"], [0, .1, 0], mass=3,
        section={"outer_diameter": .0603, "thickness": .004})
    project.set_support(1, DOFS)
    project.set_support(tee["center"], [], {"uz": 2e5})
    return project
