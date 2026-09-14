"""Run from the project root: python -m examples.convergence"""

import json
from pathlib import Path

import numpy as np

from simplepulse import Material, Model, PipeSection, solve_modes
from simplepulse.io import model_from_dict


def main():
    print("3 m cantilever: modes 1, 3, 5 (Hz)")
    for divisions in (10, 20, 40, 80, 160):
        model = Model()
        model.add_node(1, [0, 0, 0])
        model.add_node(2, [3, 0, 0])
        model.add_pipe(1, 2, divisions=divisions)
        model.fix(1)
        result = solve_modes(model, 6)
        print(divisions, *[f"{value:.8f}" for value in result.frequencies_hz[::2]])
    material, section = Material(), PipeSection()
    roots = np.array([1.8751040687, 4.6940911330, 7.8547574382])
    reference = roots**2/(2*np.pi*3**2)*np.sqrt(material.young_modulus*section.inertia/(material.density*section.area))
    print("Euler-Bernoulli reference (ignores shear / rotary inertia):", reference)
    print("\n3D wet pipe: first six frequencies (Hz)")
    path = Path(__file__).with_name("spatial_pipe.json")
    for factor in (1, 2, 4):
        data = json.loads(path.read_text(encoding="utf-8"))
        for pipe in data["pipes"]:
            pipe["divisions"] *= factor
        model, _ = model_from_dict(data)
        result = solve_modes(model, 6)
        print(len(model.elements), *[f"{value:.8f}" for value in result.frequencies_hz])


if __name__ == "__main__":
    main()
