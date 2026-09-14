import argparse
from pathlib import Path

from .io import load_model, save_results
from .solver import solve_modes


def main(argv=None):
    parser = argparse.ArgumentParser(description="SimplePulse: pipe structural and acoustic simulation (SI units)")
    parser.add_argument("model", nargs="?", type=Path, help="JSON model path")
    parser.add_argument("--modes", type=int, help="number of modes, including rigid modes")
    parser.add_argument("--method", choices=("auto", "dense", "sparse"))
    parser.add_argument("--output", type=Path, default=Path("results"), help="result directory")
    parser.add_argument("--plot", type=int, metavar="MODE", help="export a mode plot (1-based)")
    parser.add_argument("--gui", action="store_true", help="open the desktop interface")
    parser.add_argument("--analysis", choices=("structural", "acoustic-modal", "acoustic-harmonic", "acoustic-coupled"), default="structural")
    args = parser.parse_args(argv)
    if args.gui:
        from .gui import launch
        try:
            launch(args.model)
        except (RuntimeError, ValueError, TypeError, OSError) as exc:
            parser.exit(2, f"GUI error: {exc}\n")
        return 0
    if args.model is None:
        parser.error("provide a model JSON or use --gui")
    try:
        model, settings = load_model(args.model)
        if args.analysis.startswith("acoustic-"):
            from .acoustic import solve_acoustic, save_acoustic_results, plot_acoustic
            result = solve_acoustic(model, kind=args.analysis.split("-", 1)[1], modes=args.modes, method=args.method)
            if args.plot is not None and not 1 <= args.plot <= len(result.frequencies_hz):
                raise ValueError("--plot index is out of range")
            from .coupled import CoupledResult, save_coupled_results, plot_coupled
            destination = save_coupled_results(model, result, args.output) if isinstance(result, CoupledResult) else save_acoustic_results(model, result, args.output)
            if args.plot is not None:
                from matplotlib.backends.backend_agg import FigureCanvasAgg
                figure = plot_acoustic(model, result, args.plot-1)
                FigureCanvasAgg(figure)
                figure.savefig(destination/"acoustic_plot.png", dpi=160)
                if isinstance(result, CoupledResult):
                    figure = plot_coupled(result)
                    FigureCanvasAgg(figure)
                    figure.savefig(destination/'coupled_response.png', dpi=160)
            print(f"{model.name}: acoustic {result.analysis}, {len(result.node_ids)} pressure DOFs ({result.solver})")
            if isinstance(result, CoupledResult):
                import numpy as np
                print(f'Coupled structural peak displacement norm: {np.max(np.linalg.norm(abs(result.displacements[:, :3]), axis=1)):.6g} m; structural residual: {np.max(result.structural_residuals):.2e}')
            for i, frequency in enumerate(result.frequencies_hz):
                print(f"{i+1:4d}  {frequency:12.6f} Hz  max|p|={max(abs(result.pressures[:, i])):.6g}  residual={result.relative_residuals[i]:.2e}")
            for message in result.warnings:
                print(f"NOTE: {message}")
            print(f"Results: {destination.resolve()}")
            return 0
        if args.modes is not None:
            settings["modes"] = args.modes
        if args.method is not None:
            settings["method"] = args.method
        result = solve_modes(model, **settings)
        if args.plot is not None and not 1 <= args.plot <= len(result.frequencies_hz):
            raise ValueError("--plot mode index is out of range")
        destination = save_results(model, result, args.output)
        if args.plot is not None:
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            from .plotting import plot_mode
            figure = plot_mode(model, result, args.plot)
            FigureCanvasAgg(figure)
            figure.savefig(destination / f"mode_{args.plot:02d}.png", dpi=160)
        print(f"{model.name}: {len(model.nodes)} nodes, {len(model.elements)} elements, {result.free_dof_count} free DOFs ({result.solver})")
        print("Mode      Frequency [Hz]       Type        Residual")
        for i, frequency in enumerate(result.frequencies_hz):
            kind = "rigid" if result.rigid_modes[i] else "elastic"
            print(f"{i+1:4d}      {frequency:14.6f}       {kind:7s}     {result.relative_residuals[i]:.2e}")
        for message in result.warnings:
            print(f"NOTE: {message}")
        print(f"Results: {destination.resolve()}")
        return 0
    except (ValueError, TypeError, OSError) as exc:
        parser.exit(2, f"Model/solution error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
