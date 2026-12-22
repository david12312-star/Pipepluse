# References and attribution

SimplePulse is a compact educational/research implementation based on the
architecture and centered circular-pipe structural formulation of OpenPulse.
It is not an official OpenPulse distribution.

OpenPulse contributors and project:
https://github.com/open-pulse/OpenPulse

Local reference revision: 737e2502a15e87f2cabd7ae50f62df718d1229a7.
Reference paths:

- `pulse/model/elements/pipe_structural_element.py`
- `pulse/model/elements/structural_element.py`
- `pulse/processing/assembly_structural.py`
- `pulse/processing/structural_solver.py`
- `pulse/model/elements/beam_structural_element.py` (circular shear factor)
- `pulse/model/elements/valve_structural_element.py`
- `pulse/model/elements/expansion_joint_structural_element.py`
- `pulse/interface/user_input/model/setup/structural/prescribed_dof_input.py`
- `pulse/interface/user_input/model/setup/structural/mass_spring_damper_input.py`
- `pulse/model/elements/acoustic/fem_acoustic_element.py`
- `pulse/processing/assembly_acoustic.py`
- `pulse/processing/acoustic_solver.py`

The v0.3 pressure FEM uses the same lossless, rigid-wall two-node elementary
matrices as the local acoustic reference with zero length correction. Its
harmonic implementation uses consistent FEM and terminal volume impedances,
not OpenPulse's FETM. Mean flow, distributed thermoviscous loss, radiation
models and acoustic-structural coupling are outside this implementation.
Acoustic reference documentation: https://open-pulse.readthedocs.io/en/latest/api/processing.html

The user's local `experimental/solid_test` reference informed the centerline routing,
cross-section sweep, model tree/property panel organization and 3D selection:

- `core/geometry/pipe_builder.py`
- `gui/widgets/vtk_viewer.py`
- `gui/widgets/prop_panel.py`
- `gui/main_window.py`

The new implementation uses native PySide6/VTK, exact radius arc sampling,
parallel-transport annular sweeps and persistent geometry-node constraints.
It does not import either reference project. Its finite-length expansion joint
includes rigid-rotation-consistent shear coupling and positive rotary inertia,
rather than copying upstream's diagonal endpoint-difference formulation.

The matrix implementation is written in compact strain-energy form with the
same reduced-integration stiffness and consistent translational/rotational
mass formulation for centered circular sections. Section shear factors are
user parameters here; OpenPulse's full cross-section computation is omitted.
The reference tests read and evaluate selected local upstream matrix routines
solely for numerical comparison; no upstream repository files are modified.

This project is distributed under GNU GPL version 3 or, at your option, any
later version. The GPL text is included in LICENSE. OpenPulse's existing
copyright and license remain applicable to upstream material.

PipePulse v0.6 keeps the `simplepulse` Python package name for compatibility.
The offline steel and stainless section dimensions are derived from the local
OpenPulse standard_cross_sections_carbon_steel.dat and
standard_cross_sections_stainless_steel.dat tables. The upstream loader identifies
ASME B36.10M / B36.19M (2018); these records are not a claim of current-standard
certification. Copper dimensions reference Taylor Walraven's Type L table, and
PE100 dimensions reference GF Marine's ecoFIT SDR11 product table (p. 124).
Each record retains a source URL and basis. No nominal DN equivalence, pressure
rating, material assignment or manufacturer certification is inferred.

Boundary equipment meshes are original procedural visualization symbols.
They do not introduce pump curves, reservoir volumes or equipment physics.
