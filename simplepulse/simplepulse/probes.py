"""Mesh-independent probes, located by component/path and arc-length fraction."""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Probe:
    component: int
    path: int = 0
    fraction: float = 0.
    interpolate: bool = True


def node_probe(model, node):
    """Resolve a mesh node to a persistent component/path position."""
    for cid, paths in model.component_paths.items():
        for path_index, nodes in enumerate(paths):
            if node not in nodes: continue
            coordinates = np.array([model.nodes[n] for n in nodes])
            cumulative = np.r_[0.,np.cumsum(np.linalg.norm(np.diff(coordinates,axis=0),axis=1))]
            return Probe(cid,path_index,float(cumulative[nodes.index(node)]/cumulative[-1]),False)
    raise ValueError('观测节点不在当前管网中')


def locate_probe(model, probe):
    if probe.component not in model.component_paths:
        raise ValueError('测点所属组件已不存在')
    paths = model.component_paths[probe.component]
    if not 0 <= probe.path < len(paths) or not np.isfinite(probe.fraction) or not 0 <= probe.fraction <= 1:
        raise ValueError('测点路径或沿程比例无效')
    nodes = paths[probe.path]
    coords = np.array([model.nodes[n] for n in nodes])
    lengths = np.linalg.norm(np.diff(coords, axis=0), axis=1)
    cumulative = np.r_[0., np.cumsum(lengths)]
    distance = probe.fraction*cumulative[-1]
    if not probe.interpolate:
        i = int(np.argmin(abs(cumulative-distance)))
        return nodes[i], nodes[i], 0., coords[i], cumulative[i], cumulative[-1]
    i = min(max(int(np.searchsorted(cumulative, distance, side='right'))-1, 0), len(nodes)-2)
    weight = float(np.clip((distance-cumulative[i])/lengths[i], 0, 1))
    return nodes[i], nodes[i+1], weight, (1-weight)*coords[i]+weight*coords[i+1], distance, cumulative[-1]


def sample_probe(model, result, probe, quantity='pressure'):
    a,b,t,*_ = locate_probe(model, probe)
    i,j = result.node_ids.index(a), result.node_ids.index(b)
    if quantity == 'pressure':
        values = result.pressures
    else:
        if not hasattr(result, 'displacements'):
            raise ValueError('结构响应测点需要声固耦合谐响应结果')
        values = {'displacement': result.displacements, 'velocity': result.velocities, 'acceleration': result.accelerations}[quantity]
    # Interpolate phasors before computing magnitude or phase.
    return (1-t)*values[i]+t*values[j]


def pick_probe(model, component, point, positions=None, interpolate=False):
    best = None
    coordinates = positions or model.nodes
    for path_index, nodes in enumerate(model.component_paths[component]):
        original = np.array([model.nodes[n] for n in nodes])
        lengths = np.linalg.norm(np.diff(original,axis=0),axis=1)
        cumulative = np.r_[0.,np.cumsum(lengths)]
        for i,(a,b) in enumerate(zip(nodes[:-1],nodes[1:])):
            x,y = np.asarray(coordinates[a]), np.asarray(coordinates[b])
            segment = y-x
            denominator = float(segment@segment)
            t = float(np.clip((np.asarray(point)-x)@segment/denominator,0,1)) if denominator > 1e-24 else 0.
            distance = float(np.linalg.norm(np.asarray(point)-(x+t*segment)))
            fraction = float((cumulative[i]+t*lengths[i])/cumulative[-1])
            candidate = (distance, path_index, fraction)
            if best is None or candidate < best:
                best = candidate
    return Probe(component, best[1], best[2], interpolate)
