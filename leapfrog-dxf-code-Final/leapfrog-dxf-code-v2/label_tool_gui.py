"""
LEAPFROG LABEL TOOL - GUI.
Run:  python3 label_tool_gui.py
"""

import io
import os
import sys
import contextlib
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import json
import label_tool
import ifc_labels

NAMES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "layer_names.json")


def load_names():
    try:
        with open(NAMES_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_names(d):
    try:
        with open(NAMES_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def num(entry, name):
    raw = entry.get().replace("+", "").replace(",", ".").strip()
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"'{name}' must be a number (got: '{raw}')")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Leapfrog Label Tool")
        self.geometry("640x640")
        self.ifc_path = None
        self.avoid_path = None

        outer = ttk.Frame(self, padding=10)
        outer.pack(fill="both", expand=True)

        # ============ MAIN: IFC METHOD ============
        s3 = ttk.LabelFrame(outer, text=" Make labels from IFC (best method) ", padding=10)
        s3.pack(fill="x", pady=(0, 8))

        tk.Button(s3, text="1.  ATTACH IFC FILE...", font=("Helvetica", 13, "bold"),
                  height=2, command=self.pick_ifc).pack(fill="x", pady=(0, 2))
        self.lbl_ifc = ttk.Label(s3, text="No IFC attached yet", foreground="grey")
        self.lbl_ifc.pack(anchor="w", pady=(0, 6))

        tk.Button(s3, text="2.  ATTACH DRILLHOLE/CPT POSITIONS CSV  (optional)",
                  command=self.pick_avoid).pack(fill="x", pady=(0, 2))
        self.lbl_avoid = ttk.Label(s3, text="No positions file (labels may sit on drillholes/CPTs)",
                                   foreground="grey")
        self.lbl_avoid.pack(anchor="w", pady=(0, 6))

        tk.Button(s3, text="ATTACH STATIONS SHAPEFILE (.shp, optional)",
                  command=self.pick_stations).pack(fill="x", pady=(0, 2))
        self.lbl_stations = ttk.Label(s3, text="No stations file (no SP labels on x-axis)",
                                      foreground="grey")
        self.lbl_stations.pack(anchor="w", pady=(0, 2))
        rowst = ttk.Frame(s3)
        rowst.pack(anchor="w", pady=(0, 6))
        ttk.Label(rowst, text="Stations at:").pack(side="left")
        self.stations_at = tk.StringVar(value="bottom")
        ttk.Radiobutton(rowst, text="x-axis (bottom)", variable=self.stations_at,
                        value="bottom").pack(side="left", padx=4)
        ttk.Radiobutton(rowst, text="above ground (top)", variable=self.stations_at,
                        value="top").pack(side="left", padx=4)

        rowi = ttk.Frame(s3)
        rowi.pack(anchor="w", pady=(0, 6))
        ttk.Label(rowi, text="Label spacing (m):").pack(side="left")
        self.e_ifc_sp = ttk.Entry(rowi, width=6); self.e_ifc_sp.pack(side="left", padx=(4, 14))
        self.e_ifc_sp.insert(0, "50")
        ttk.Label(rowi, text="Clearance around holes (m):").pack(side="left")
        self.e_buffer = ttk.Entry(rowi, width=6); self.e_buffer.pack(side="left", padx=4)
        self.e_buffer.insert(0, "8")

        self.b_names = tk.Button(s3, text="EDIT LAYER NAMES (Schicht-Nr -> Beschreibung)...",
                                 state="disabled", command=self.edit_names)
        self.b_names.pack(fill="x", pady=(2, 2))
        self.lbl_names = ttk.Label(s3, text="", foreground="grey")
        self.lbl_names.pack(anchor="w", pady=(0, 4))

        self.b_export = tk.Button(s3, text="3.  EXPORT LABELS CSV...", font=("Helvetica", 14, "bold"),
                                  height=2, state="disabled", command=self.export_labels)
        self.b_export.pack(fill="x", pady=(4, 0))

        # ============ toggle for old methods ============
        self.adv_visible = False
        self.b_adv = ttk.Button(outer, text="Show grid methods (advanced) ▸", command=self.toggle_adv)
        self.b_adv.pack(anchor="w", pady=(0, 6))

        self.adv = ttk.Frame(outer)

        # --- advanced: STEP 1 volumetric grid ---
        s1 = ttk.LabelFrame(self.adv, text=" Grid from model extents ", padding=8)
        s1.pack(fill="x", pady=(0, 6))
        pad = {"padx": 4, "pady": 2}
        ttk.Label(s1, text="Name:").grid(row=0, column=0, sticky="e", **pad)
        self.e_name = ttk.Entry(s1, width=16); self.e_name.grid(row=0, column=1, **pad)
        self.e_name.insert(0, "crossing")
        fields = [("Min E", "e0"), ("Max E", "e1"), ("Min N", "n0"),
                  ("Max N", "n1"), ("Min Z", "z0"), ("Max Z", "z1")]
        self.entries = {}
        for i, (text, key) in enumerate(fields):
            r, c = 1 + i // 2, (i % 2) * 2
            ttk.Label(s1, text=text + ":").grid(row=r, column=c, sticky="e", **pad)
            e = ttk.Entry(s1, width=13); e.grid(row=r, column=c + 1, **pad)
            self.entries[key] = e
        ttk.Label(s1, text="Spacing XY/Z:").grid(row=4, column=0, sticky="e", **pad)
        sp = ttk.Frame(s1); sp.grid(row=4, column=1, columnspan=3, sticky="w", **pad)
        self.e_gxy = ttk.Entry(sp, width=5); self.e_gxy.pack(side="left"); self.e_gxy.insert(0, "10")
        ttk.Label(sp, text="/").pack(side="left")
        self.e_gz = ttk.Entry(sp, width=5); self.e_gz.pack(side="left"); self.e_gz.insert(0, "5")
        ttk.Button(s1, text="Create grid CSV", command=self.make_grid).grid(
            row=5, column=0, columnspan=4, sticky="ew", pady=4)

        # --- advanced: STEP 2 thinning ---
        s2 = ttk.LabelFrame(self.adv, text=" Thin evaluated export (old workflow) ", padding=8)
        s2.pack(fill="x", pady=(0, 6))
        ttk.Button(s2, text="Attach evaluated export CSV...", command=self.pick_file).pack(fill="x")
        self.lbl_file = ttk.Label(s2, text="No file attached", foreground="grey")
        self.lbl_file.pack(anchor="w")
        row2 = ttk.Frame(s2); row2.pack(anchor="w", pady=2)
        ttk.Label(row2, text="Spacing XY/Z (m):").pack(side="left")
        self.e_xy = ttk.Entry(row2, width=5); self.e_xy.pack(side="left", padx=2); self.e_xy.insert(0, "25")
        self.e_z = ttk.Entry(row2, width=5); self.e_z.pack(side="left", padx=2); self.e_z.insert(0, "8")
        self.b_final = ttk.Button(s2, text="Create FINAL labels CSV", state="disabled",
                                  command=self.make_final)
        self.b_final.pack(fill="x", pady=2)

        # ============ LOG ============
        self.log = tk.Text(outer, height=9, state="disabled",
                           bg="#111", fg="#8f8", font=("Menlo", 11))
        self.log.pack(fill="both", expand=True)
        self._log("Ready.")
        self._log("Leapfrog: export model as IFC -> attach here -> EXPORT LABELS CSV -> import in Leapfrog.")

    # ---------------- IFC ----------------
    def pick_ifc(self):
        path = filedialog.askopenfilename(
            title="Select the IFC exported from Leapfrog",
            filetypes=[("IFC files", "*.ifc"), ("All files", "*.*")])
        if path:
            self.ifc_path = path
            self.lbl_ifc.config(text=os.path.basename(path), foreground="black")
            self.b_export.config(state="normal")
            self._log(f"Attached IFC: {path}")
            try:
                ents = ifc_labels.parse_ifc(path)
                self.ifc_layers = sorted(ifc_labels.extract_layers(ents).keys())
                known = load_names()
                missing = [l for l in self.ifc_layers if not known.get(l, "").strip()]
                self.b_names.config(state="normal")
                self._log(f"Layers in this IFC: {', '.join(self.ifc_layers)}")
                if missing:
                    self.lbl_names.config(
                        text=f"{len(self.ifc_layers)-len(missing)}/{len(self.ifc_layers)} layers have names - missing: {', '.join(missing)}",
                        foreground="#b00")
                else:
                    self.lbl_names.config(text=f"All {len(self.ifc_layers)} layers have saved names", foreground="green")
            except SystemExit as err:
                self._log(str(err))
            except Exception as err:
                self._log(f"Could not read layers: {err}")

    def pick_avoid(self):
        path = filedialog.askopenfilename(
            title="CSV with drillhole/CPT X,Y positions (e.g. exported collar table)",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if path:
            self.avoid_path = path
            self.lbl_avoid.config(text=os.path.basename(path), foreground="black")
            self._log(f"Avoiding positions from: {path}")

    def pick_stations(self):
        path = filedialog.askopenfilename(
            title="Stationierungspunkte shapefile (.shp; .dbf must sit next to it)",
            filetypes=[("Shapefiles", "*.shp"), ("All files", "*.*")])
        if path:
            dbf = os.path.splitext(path)[0] + ".dbf"
            if not os.path.exists(dbf):
                messagebox.showerror("Missing .dbf",
                                     "The .dbf file with the station names must be in the "
                                     "same folder as the .shp (same name).")
                return
            self.stations_path = path
            self.lbl_stations.config(text=os.path.basename(path), foreground="black")
            self._log(f"Stations shapefile: {path}")

    def edit_names(self):
        layers = getattr(self, "ifc_layers", [])
        if not layers:
            messagebox.showinfo("No layers", "Attach an IFC first.")
            return
        known = load_names()
        win = tk.Toplevel(self)
        win.title("Layer names (saved for all sections)")
        win.geometry("520x" + str(min(90 + 34 * len(layers), 700)))
        frame = ttk.Frame(win, padding=10)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Schicht-Nr").grid(row=0, column=0, sticky="w", padx=4)
        ttk.Label(frame, text="Beschreibung (paste here)").grid(row=0, column=1, sticky="w", padx=4)
        entries = {}
        for i, layer in enumerate(layers):
            ttk.Label(frame, text=layer).grid(row=1 + i, column=0, sticky="e", padx=4, pady=3)
            e = ttk.Entry(frame, width=44)
            e.grid(row=1 + i, column=1, sticky="w", padx=4, pady=3)
            e.insert(0, known.get(layer, ""))
            entries[layer] = e

        def do_save():
            for layer, e in entries.items():
                val = e.get().strip()
                if val:
                    known[layer] = val
                elif layer in known:
                    del known[layer]
            save_names(known)
            self.lbl_names.config(text="Names saved (layer_names.json)", foreground="green")
            self._log(f"Saved names for {sum(1 for l in layers if known.get(l))}/{len(layers)} layers")
            win.destroy()

        tk.Button(frame, text="SAVE NAMES", font=("Helvetica", 12, "bold"),
                  command=do_save).grid(row=1 + len(layers), column=0, columnspan=2,
                                        sticky="ew", pady=(10, 0))

    def export_labels(self):
        if not self.ifc_path or not os.path.exists(self.ifc_path):
            messagebox.showerror("No file", "Attach the IFC file first.")
            return
        try:
            sp = num(self.e_ifc_sp, "Label spacing")
        except ValueError as err:
            messagebox.showerror("Input error", str(err))
            return
        try:
            buffer_m = num(self.e_buffer, "Clearance")
        except ValueError:
            buffer_m = 8.0

        default_name = os.path.splitext(os.path.basename(self.ifc_path))[0] + "_labels_FINAL.csv"
        save_to = filedialog.asksaveasfilename(
            title="Save labels CSV as...",
            initialfile=default_name,
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")])
        if not save_to:
            return

        os.chdir(os.path.dirname(os.path.abspath(save_to)))
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                out = ifc_labels.run(self.ifc_path, sp, self.avoid_path, buffer_m,
                                     load_names(), getattr(self, "stations_path", None),
                                     self.stations_at.get())
        except SystemExit as err:
            self._log(str(err))
            messagebox.showerror("Error", str(err))
            return
        # move to the chosen filename if different
        if os.path.abspath(out) != os.path.abspath(save_to):
            os.replace(out, save_to)
        for line in buf.getvalue().splitlines():
            self._log(line)
        self._log(f"Saved: {save_to}")
        messagebox.showinfo("Exported",
                            f"Saved:\n{save_to}\n\n"
                            "Leapfrog: Import Points -> this file ->\n"
                            "labels by 'Layer' column -> add to section layout\n"
                            "(projection distance 1-2 m).")

    # ---------------- advanced ----------------
    def toggle_adv(self):
        self.adv_visible = not self.adv_visible
        if self.adv_visible:
            self.adv.pack(fill="x", before=self.log)
            self.b_adv.config(text="Hide grid methods (advanced) ▾")
        else:
            self.adv.pack_forget()
            self.b_adv.config(text="Show grid methods (advanced) ▸")

    def make_grid(self):
        try:
            name = self.e_name.get().strip().replace(" ", "_") or "model"
            vals = [num(self.entries[k], k) for k in ("e0", "e1", "n0", "n1", "z0", "z1")]
            gxy = num(self.e_gxy, "Spacing XY")
            gz = num(self.e_gz, "Spacing Z")
        except ValueError as err:
            messagebox.showerror("Input error", str(err))
            return
        os.chdir(os.path.dirname(os.path.abspath(__file__)))
        out = label_tool.make_grid(name, *vals, xy=gxy, zs=gz)
        self._log(f"Grid created: {os.path.abspath(out)}")

    def pick_file(self):
        path = filedialog.askopenfilename(
            title="Select the evaluated CSV exported from Leapfrog",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if path:
            self.export_path = path
            self.lbl_file.config(text=os.path.basename(path), foreground="black")
            self.b_final.config(state="normal")

    def make_final(self):
        path = getattr(self, "export_path", None)
        if not path or not os.path.exists(path):
            messagebox.showerror("No file", "Attach the exported CSV first.")
            return
        try:
            xy = num(self.e_xy, "Spacing XY")
            z = num(self.e_z, "Spacing Z")
        except ValueError as err:
            messagebox.showerror("Input error", str(err))
            return
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                out = label_tool.make_final(path, xy, z)
        except SystemExit as err:
            messagebox.showerror("Error", str(err))
            return
        for line in buf.getvalue().splitlines():
            self._log(line)
        self._log(f"FINAL: {os.path.abspath(out)}")

    def _log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")


if __name__ == "__main__":
    App().mainloop()
