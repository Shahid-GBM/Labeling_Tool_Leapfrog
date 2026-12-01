"""
LEAPFROG LABEL TOOL - all-in-one, two steps.

STEP 1 (before Leapfrog): make a dense grid from your model extents
    python label_tool.py grid
        -> asks for name, min/max East, North, Elevation
        -> writes <name>_grid.csv
    In Leapfrog: Points folder -> Import Points -> this CSV
                 right-click points -> Evaluations -> tick geological model
                 right-click points -> Export -> CSV (include the layer column)

STEP 2 (after Leapfrog): thin the export into the final label set
    python label_tool.py final exported.csv
        -> writes exported_FINAL.csv (one balanced label set, all layers,
           thin layers protected, thick layers decimated)
    In Leapfrog: Import Points -> the FINAL csv -> display labels by layer
                 column -> add to section layouts. No filters needed.

You can also pass everything on the command line (no questions asked):
    python label_tool.py grid --name crossing_02 --east 460900 461200 \
        --north 5505120 5505200 --elev 70 130
    python label_tool.py final exported.csv --xy 25 --z 8
"""

import argparse
import csv
import os
import sys

# ----------------------- defaults you can tune -----------------------
GRID_XY = 10.0        # dense grid spacing, horizontal (m)
GRID_Z = 5.0          # dense grid spacing, vertical (m)
THIN_XY = 25.0        # min horizontal distance between same-layer labels (m)
THIN_Z = 8.0          # min vertical distance between same-layer labels (m)
SKIP_VALUES = {"", "outside", "unknown", "null", "none", "nan"}
# ---------------------------------------------------------------------


# ============================ STEP 1: GRID ============================

def frange(a, b, step):
    n = int(round((b - a) / step))
    return [a + i * step for i in range(n + 1)]


def make_grid(name, e0, e1, n0, n1, z0, z1, xy=GRID_XY, zs=GRID_Z):
    e0, e1 = sorted((e0, e1))
    n0, n1 = sorted((n0, n1))
    z0, z1 = sorted((z0, z1))
    out = f"{name}_grid.csv"
    count = 0
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["X", "Y", "Z"])
        for e in frange(e0, e1, xy):
            for n in frange(n0, n1, xy):
                for z in frange(z0, z1, zs):
                    w.writerow([round(e, 3), round(n, 3), round(z, 3)])
                    count += 1
    print(f"OK: {count} grid points -> {out}")
    print("Next: import into Leapfrog -> Evaluate geological model -> Export CSV")
    if count > 2_000_000:
        print("WARNING: very large grid - consider bigger spacing (--xy / --z).")
    return out


def make_section_grid(name, xs, ys, xe, ye, z0, z1, along=GRID_XY, zs=GRID_Z):
    """
    Grid of points lying exactly ON a vertical section plane defined by
    a start (xs, ys) and end (xe, ye) coordinate. Use this when labels
    must match the section face exactly (no projection mixing).
    """
    import math
    z0, z1 = sorted((z0, z1))
    length = math.hypot(xe - xs, ye - ys)
    if length == 0:
        sys.exit("Start and end points are identical - cannot define a section line.")
    n_steps = max(1, int(round(length / along)))
    out = f"{name}_sectiongrid.csv"
    count = 0
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["X", "Y", "Z"])
        for i in range(n_steps + 1):
            t = i / n_steps
            x = xs + t * (xe - xs)
            y = ys + t * (ye - ys)
            for z in frange(z0, z1, zs):
                w.writerow([round(x, 3), round(y, 3), round(z, 3)])
                count += 1
    print(f"OK: {count} points on section plane ({length:.0f} m long) -> {out}")
    print("Next: import into Leapfrog -> Evaluate geological model -> Export CSV")
    return out


def ask_float(prompt):
    while True:
        try:
            return float(input(prompt).replace("+", "").replace(",", ".").strip())
        except ValueError:
            print("  please enter a number")


def grid_interactive():
    print("--- STEP 1: generate grid ---")
    name = input("Model name (e.g. crossing_02): ").strip() or "model"
    e0 = ask_float("Min East:  ")
    e1 = ask_float("Max East:  ")
    n0 = ask_float("Min North: ")
    n1 = ask_float("Max North: ")
    z0 = ask_float("Min Elevation (m a.s.l.): ")
    z1 = ask_float("Max Elevation (m a.s.l.): ")
    make_grid(name, e0, e1, n0, n1, z0, z1)


# ============================ STEP 2: FINAL ===========================

def detect_columns(header):
    low = [h.strip().lower() for h in header]

    def find(*names):
        for nm in names:
            if nm in low:
                return low.index(nm)
        return None

    ix = find("x", "east", "easting")
    iy = find("y", "north", "northing")
    iz = find("z", "elev", "elevation")
    if None in (ix, iy, iz):
        sys.exit(f"Could not find X/Y/Z columns in: {header}")
    layer_candidates = [i for i, h in enumerate(low)
                        if i not in (ix, iy, iz) and h not in ("lod", "id")]
    if not layer_candidates:
        sys.exit(f"No layer column found in: {header}")
    return ix, iy, iz, layer_candidates[0]


def thin(points, min_xy, min_z):
    kept = []
    cells = {}

    def key(p):
        return (int(p[0] / min_xy), int(p[1] / min_xy), int(p[2] / min_z))

    for p in points:
        k = key(p)
        ok = True
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for q in cells.get((k[0] + dx, k[1] + dy, k[2] + dz), ()):
                        if ((p[0]-q[0])**2 + (p[1]-q[1])**2) / min_xy**2 \
                           + (p[2]-q[2])**2 / min_z**2 < 1.0:
                            ok = False
                            break
                    if not ok:
                        break
                if not ok:
                    break
            if not ok:
                break
        if ok:
            kept.append(p)
            cells.setdefault(k, []).append(p)
    return kept


def make_final(path, min_xy=THIN_XY, min_z=THIN_Z):
    with open(path, newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        ix, iy, iz, il = detect_columns(header)
        layer_name = header[il]
        print(f"Layer column detected: '{layer_name}'")

        by_layer = {}
        for row in reader:
            if not row or len(row) <= max(ix, iy, iz, il):
                continue
            layer = row[il].strip()
            if layer.lower() in SKIP_VALUES:
                continue
            try:
                p = (float(row[ix]), float(row[iy]), float(row[iz]))
            except ValueError:
                continue
            by_layer.setdefault(layer, []).append(p)

    if not by_layer:
        sys.exit("No usable points found - check the export has the layer column.")

    out_rows = []
    for layer, pts in sorted(by_layer.items()):
        kept = thin(pts, min_xy, min_z)
        print(f"  layer {layer:>10}: {len(pts):>7} -> {len(kept):>5} labels")
        out_rows += [[p[0], p[1], p[2], layer] for p in kept]

    out = os.path.splitext(path)[0] + "_FINAL.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["X", "Y", "Z", layer_name])
        w.writerows(out_rows)
    print(f"OK: {len(out_rows)} labels -> {out}")
    print("Next: import into Leapfrog -> display labels by layer column -> add to sections")
    return out


# =============================== MAIN =================================

def main():
    ap = argparse.ArgumentParser(description="Leapfrog label tool")
    sub = ap.add_subparsers(dest="cmd")

    g = sub.add_parser("grid", help="Step 1: generate dense grid from extents")
    g.add_argument("--name")
    g.add_argument("--east", nargs=2, type=float)
    g.add_argument("--north", nargs=2, type=float)
    g.add_argument("--elev", nargs=2, type=float)
    g.add_argument("--xy", type=float, default=GRID_XY)
    g.add_argument("--z", type=float, default=GRID_Z)

    s = sub.add_parser("section", help="Grid exactly on a section plane (start/end coords)")
    s.add_argument("--name", required=True)
    s.add_argument("--start", nargs=2, type=float, required=True, metavar=("E", "N"))
    s.add_argument("--end", nargs=2, type=float, required=True, metavar=("E", "N"))
    s.add_argument("--elev", nargs=2, type=float, required=True)
    s.add_argument("--along", type=float, default=GRID_XY)
    s.add_argument("--z", type=float, default=GRID_Z)

    t = sub.add_parser("final", help="Step 2: thin evaluated export to final labels")
    t.add_argument("export_csv")
    t.add_argument("--xy", type=float, default=THIN_XY)
    t.add_argument("--z", type=float, default=THIN_Z)

    a = ap.parse_args()
    if a.cmd == "grid":
        if a.name and a.east and a.north and a.elev:
            make_grid(a.name, *a.east, *a.north, *a.elev, xy=a.xy, zs=a.z)
        else:
            grid_interactive()
    elif a.cmd == "section":
        make_section_grid(a.name, *a.start, *a.end, *a.elev, along=a.along, zs=a.z)
    elif a.cmd == "final":
        make_final(a.export_csv, a.xy, a.z)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
