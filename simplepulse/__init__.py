"""Small, GUI-independent structural and acoustic pipe solvers (SI)."""

from .model import Material, Model, PipeSection
from .solver import ModalResult, solve_modes
from .acoustic import AcousticResult, solve_acoustic, solve_acoustic_modes, solve_acoustic_harmonic
from .coupled import CoupledResult, solve_coupled, save_coupled_results

__all__ = ["Material", "Model", "PipeSection", "ModalResult", "solve_modes", "AcousticResult",
           "solve_acoustic", "solve_acoustic_modes", "solve_acoustic_harmonic",
           "CoupledResult", "solve_coupled", "save_coupled_results"]
