"""Default Qt/VTK desktop entry point."""


def launch(path=None):
    try:
        from .studio.window import launch as studio_launch
    except ImportError as exc:
        raise RuntimeError("The 3D GUI requires PySide6 and VTK. Run: python -m pip install -e .[gui]") from exc
    return studio_launch(path)
