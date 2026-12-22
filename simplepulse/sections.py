"""Portable standard-section snapshots; dimensions in m."""
from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
import json
from .model import PipeSection


def validate_section_record(record):
    from .io import fields
    keys = ('id', 'family', 'standard', 'nominal', 'series', 'outer_diameter', 'thickness', 'source', 'basis')
    fields(record, keys, keys, 'section selection')
    for key in ('id', 'family', 'standard', 'nominal', 'series', 'source', 'basis'):
        if not isinstance(record[key], str) or not record[key].strip():
            raise ValueError(f'invalid section {key}')
    PipeSection(outer_diameter=record['outer_diameter'], thickness=record['thickness'])


@lru_cache(maxsize=1)
def _records():
    records = json.loads(files('simplepulse').joinpath('data', 'sections.json').read_text(encoding='utf-8'))
    for record in records:
        validate_section_record(record)
    if len({r['id'] for r in records}) != len(records):
        raise ValueError('duplicate section ID')
    return records


def section_catalog(query='', family=None, standard=None, nominal=None):
    tokens = query.casefold().split()
    return deepcopy([r for r in _records() if all(token in ' '.join(str(v) for v in r.values()).casefold() for token in tokens)
        and (not family or r['family'] == family) and (not standard or r['standard'] == standard) and (not nominal or r['nominal'] == nominal)])
