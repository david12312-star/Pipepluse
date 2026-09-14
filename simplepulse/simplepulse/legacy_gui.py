"""Optional Tk desktop shell; the solver has no dependency on the GUI."""

import json
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from .io import model_from_dict, save_results
from .plotting import plot_mode
from .solver import solve_modes


DEFAULT_MODEL = {
    "name": "Cantilever pipe", "material": {"young_modulus": 210000000000, "density": 7850, "poisson_ratio": 0.3},
    "section": {"outer_diameter": 0.1143, "thickness": 0.006, "shear_factor": 0.5},
    "fluid_density": 0,
    "nodes": [{"id": 1, "xyz": [0, 0, 0]}, {"id": 2, "xyz": [3, 0, 0]}],
    "pipes": [{"start": 1, "end": 2, "divisions": 40}],
    "supports": [{"node": 1, "fixed": "all"}], "analysis": {"modes": 12},
}


class Application:
    def __init__(self, root, path=None):
        self.root, self.result, self.model = root, None, None
        self.queue = Queue()
        self.busy = False
        root.title("SimplePulse · 管道结构固有频率求解器")
        root.geometry("1250x780")
        toolbar = ttk.Frame(root, padding=8)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="打开 JSON", command=self.open_model).pack(side="left", padx=3)
        ttk.Button(toolbar, text="保存模型", command=self.save_model).pack(side="left", padx=3)
        self.run_button = ttk.Button(toolbar, text="计算固有频率", command=self.solve)
        self.run_button.pack(side="left", padx=3)
        ttk.Button(toolbar, text="导出计算结果", command=self.export).pack(side="left", padx=3)
        ttk.Label(toolbar, text="单位：m、Pa、kg；每节点 ux uy uz rx ry rz").pack(side="left", padx=15)
        panes = ttk.Panedwindow(root, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=8)
        left, right = ttk.Frame(panes), ttk.Frame(panes)
        panes.add(left, weight=2)
        panes.add(right, weight=3)
        ttk.Label(left, text="模型 JSON（可编辑；修改后请重新计算）").pack(anchor="w")
        self.editor = ScrolledText(left, width=48, undo=True, font=("Consolas", 10))
        self.editor.pack(fill="both", expand=True)
        text = Path(path).read_text(encoding="utf-8-sig") if path else json.dumps(DEFAULT_MODEL, indent=2)
        self.editor.insert("1.0", text)
        self.table = ttk.Treeview(right, columns=("mode", "hz", "kind"), show="headings", height=8, selectmode="browse")
        for name, label in (("mode", "阶次"), ("hz", "频率 / Hz"), ("kind", "模态类型")):
            self.table.heading(name, text=label)
            self.table.column(name, width=100, anchor="center")
        self.table.pack(fill="x")
        self.table.bind("<<TreeviewSelect>>", self.show_mode)
        self.figure = Figure(figsize=(8, 5), constrained_layout=True)
        self.canvas = FigureCanvasTkAgg(self.figure, right)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        NavigationToolbar2Tk(self.canvas, right)
        self.status = tk.StringVar(value="打开或编辑模型后点击计算；选择频率行查看振型。")
        ttk.Label(root, textvariable=self.status, padding=8, wraplength=1200).pack(fill="x")
        root.after(100, self.poll)

    def open_model(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(filetypes=[("JSON model", "*.json")])
        if path:
            try:
                content = Path(path).read_text(encoding="utf-8-sig")
                self.editor.delete("1.0", "end")
                self.editor.insert("1.0", content)
                self.result = None
                self.table.delete(*self.table.get_children())
                self.figure.clear()
                self.canvas.draw_idle()
                self.status.set("模型已加载，请点击计算。")
            except OSError as exc:
                messagebox.showerror("读取失败", str(exc))

    def save_model(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON model", "*.json")])
        if path:
            try:
                Path(path).write_text(self.editor.get("1.0", "end-1c"), encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("保存失败", str(exc))

    def solve(self):
        if self.busy:
            return
        try:
            model, settings = model_from_dict(json.loads(self.editor.get("1.0", "end-1c")))
        except (ValueError, TypeError) as exc:
            messagebox.showerror("模型输入错误", str(exc))
            return
        self.busy = True
        self.run_button.state(["disabled"])
        self.status.set("正在装配矩阵并求解…")

        def worker():
            try:
                self.queue.put((model, solve_modes(model, **settings), None))
            except Exception as exc:
                self.queue.put((None, None, str(exc)))

        Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            model, result, error = self.queue.get_nowait()
        except Empty:
            pass
        else:
            self.busy = False
            self.run_button.state(["!disabled"])
            if error:
                self.status.set("计算失败，请检查模型。")
                messagebox.showerror("计算失败", error)
            else:
                self.model, self.result = model, result
                self.table.delete(*self.table.get_children())
                for i, frequency in enumerate(result.frequencies_hz):
                    self.table.insert("", "end", iid=str(i+1), values=(i+1, f"{frequency:.6f}", "刚体" if result.rigid_modes[i] else "弹性"))
                self.table.selection_set("1")
                info = f"完成：{len(model.nodes)} 节点，{len(model.elements)} 单元；最大残差 {max(result.relative_residuals):.2e}。"
                if result.total_rigid_modes:
                    info += f" 存在 {result.total_rigid_modes} 个零频率刚体模态（计入阶数）。"
                if len(result.warnings) > bool(result.total_rigid_modes):
                    info += " " + " ".join(result.warnings)
                self.status.set(info + " 当前图表及导出对应最近一次成功计算。")
        self.root.after(100, self.poll)

    def show_mode(self, event=None):
        selection = self.table.selection()
        if self.result is not None and selection:
            plot_mode(self.model, self.result, int(selection[0]), self.figure)
            self.canvas.draw_idle()

    def export(self):
        if self.result is None:
            messagebox.showinfo("尚无结果", "请先完成一次计算。")
            return
        directory = filedialog.askdirectory()
        if directory:
            try:
                save_results(self.model, self.result, directory)
                self.figure.savefig(Path(directory) / "selected_mode.png", dpi=160)
                self.status.set(f"最近一次成功计算的结果已导出至 {directory}")
            except (OSError, ValueError) as exc:
                messagebox.showerror("导出失败", str(exc))


def launch(path=None):
    root = tk.Tk()
    Application(root, path)
    root.mainloop()
