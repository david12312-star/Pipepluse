"""Hidden-window smoke test for asynchronous solve, selection and export."""

import time

import pytest


def test_desktop_solve_select_export(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from simplepulse.legacy_gui import Application
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        app = Application(root)
        app.solve()
        deadline = time.monotonic() + 10
        while app.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        assert not app.busy
        assert app.result is not None
        assert len(app.table.get_children()) == 12
        app.table.selection_set("3")
        app.show_mode()
        assert "Mode 3" in app.figure._suptitle.get_text()
        monkeypatch.setattr("simplepulse.legacy_gui.filedialog.askdirectory", lambda: str(tmp_path))
        app.export()
        assert (tmp_path / "results.json").exists()
        assert (tmp_path / "selected_mode.png").exists()
    finally:
        root.destroy()
