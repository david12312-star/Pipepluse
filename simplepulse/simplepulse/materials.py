"""Offline material catalog and portable selection snapshots, all values in SI."""

from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
import json
import re

import numpy as np

from .model import Material, positive


def validate_record(record, kind=None):
    from .io import fields
    fields(record, ("id", "kind", "name", "category", "aliases", "properties", "temperature_c",
                    "pressure_pa", "phase", "source", "notes"),
           ("id", "kind", "name", "category", "properties", "temperature_c", "pressure_pa", "phase", "source", "notes"),
           "material library record")
    if record["kind"] not in ("solid", "fluid") or (kind is not None and record["kind"] != kind):
        raise ValueError("material selection kind mismatch")
    for key in ("id", "name", "category", "phase", "notes"):
        if not isinstance(record[key], str) or not record[key].strip():
            raise ValueError(f"material record {key} must be nonempty text")
    aliases = record.get("aliases", [])
    if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
        raise ValueError("material aliases must be text array")
    t = record["temperature_c"]
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not np.isfinite(t) or t <= -273.15:
        raise ValueError("invalid reference temperature")
    if record["pressure_pa"] is not None:
        positive(record["pressure_pa"], "reference absolute pressure")
    props = record["properties"]
    if record["kind"] == "solid":
        fields(props, ("density", "young_modulus", "poisson_ratio"), ("density", "young_modulus", "poisson_ratio"), "solid properties")
        Material(**props)
    else:
        fields(props, ("density", "speed_of_sound"), ("density", "speed_of_sound"), "fluid properties")
        positive(props["density"], "fluid density")
        if props["speed_of_sound"] is not None:
            positive(props["speed_of_sound"], "fluid speed of sound")
        if record["pressure_pa"] is None:
            raise ValueError("fluid reference pressure is required")
    fields(record["source"], ("title", "url", "basis"), ("title", "url", "basis"), "material source")
    if not all(isinstance(record["source"][key], str) and record["source"][key].strip() for key in ("title", "url", "basis")):
        raise ValueError("material source must include title, URL and data basis")
    if not record["source"]["url"].startswith("https://"):
        raise ValueError("material source URL must use HTTPS")


def validate_selections(selections):
    from .io import fields
    fields(selections, ("solid", "fluid"), context="material_selections")
    for kind, record in selections.items():
        validate_record(record, kind)


@lru_cache(maxsize=2)
def _records(kind):
    if kind not in ("solid", "fluid"):
        raise ValueError("library kind must be solid or fluid")
    name = "solids.json" if kind == "solid" else "fluids.json"
    records = json.loads(files("simplepulse").joinpath("data", name).read_text(encoding="utf-8"))
    seen = set()
    for record in records:
        validate_record(record, kind)
        if record["id"] in seen:
            raise ValueError("duplicate library record ID")
        seen.add(record["id"])
    return records


def _search_key(text):
    return re.sub(r"[^\w]", "", text.casefold())


def catalog(kind, query="", category=None):
    tokens = [_search_key(t) for t in query.split()]
    result = []
    for record in _records(kind):
        if category is not None and record["category"] != category:
            continue
        key = _search_key(" ".join([record["id"], record["name"], record["category"], *record.get("aliases", [])]))
        if all(token in key for token in tokens):
            result.append(deepcopy(record))
    return result


def get_record(kind, identifier):
    for record in _records(kind):
        if record["id"] == identifier:
            return deepcopy(record)
    raise ValueError(f"unknown {kind} library ID: {identifier}")


def matches(record, actual):
    for key, expected in record["properties"].items():
        value = actual.get(key)
        if expected is None or value is None:
            if value != expected:
                return False
        elif not np.isclose(value, expected, rtol=1e-10, atol=0):
            return False
    return True


def reference_text(record):
    pressure = record["pressure_pa"]
    return f"{record['temperature_c']:g} °C"+(f" · {pressure/1e6:g} MPa 绝压" if pressure is not None else "")+f" · {record['phase']}"
