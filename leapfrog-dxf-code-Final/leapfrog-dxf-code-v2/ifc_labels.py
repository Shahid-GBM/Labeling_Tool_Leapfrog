"""
IFC -> label points for Leapfrog.

Reads a geological-model IFC exported from Leapfrog (File > Export or
right-click model > Export, format IFC), finds every stratum (layer) with
its name and geometry, and writes a small CSV of perfectly placed label
points: spaced along the section, vertically centered in each layer.
Works with bent (polyline) sections; labels stay on the section plane.

No evaluation step needed - the IFC already knows which geometry is
which layer.

Usage:
    python3 ifc_labels.py model.ifc            (default 30 m label spacing)
    python3 ifc_labels.py model.ifc --spacing 50
"""

import argparse
import csv
import math
import os
import re
import sys


def parse_ifc(path):
    src = open(path, encoding="utf-8", errors="replace").read()
    ents = {}
    for m in re.finditer(r"#(\d+)=([A-Z0-9]+)\((.*?)\);\r?\n", src, re.S):
        ents[int(m.group(1))] = (m.group(2), m.group(3))
    return ents


def split_args(a):
    return re.split(r",(?![^()]*\))", a)


def nums_of(s):
    return re.findall(r"-?\d+\.?\d*(?:[eE][+-]?\d+)?", s)


def placement_offset(ents, pl_id):
    off = (0.0, 0.0, 0.0)
    while pl_id:
        parts = split_args(ents[pl_id][1])
        rel = parts[0].strip()
        ax = int(parts[1].strip()[1:])
        p2 = split_args(ents[ax][1])
        o = [float(x) for x in nums_of(ents[int(p2[0].strip()[1:])][1])[:3]]
        off = (off[0] + o[0], off[1] + o[1], off[2] + o[2])
        pl_id = int(rel[1:]) if rel.startswith("#") else None
    return off


def extract_layers(ents):
    """-> {layer_name: [(E,N,Z), ...]} in world coordinates."""
    layers = {}
    for sid, (t, args) in ents.items():
        if t != "IFCSOLIDSTRATUM":
            continue
        parts = split_args(args)
        name = parts[2].strip().strip("'")
        off = placement_offset(ents, int(parts[5].strip()[1:]))
        shape = int(parts[6].strip()[1:])
        rep = int(re.findall(r"#(\d+)", split_args(ents[shape][1])[-1])[0])
        tfs = int(re.findall(r"#(\d+)", split_args(ents[rep][1])[-1])[0])
        tfs_args = split_args(ents[tfs][1])
        plist = int(tfs_args[0].strip()[1:])
        ns = nums_of(ents[plist][1])
        pts = [(float(ns[i]) + off[0], float(ns[i+1]) + off[1], float(ns[i+2]) + off[2])
               for i in range(0, len(ns) - 2, 3)]
        # triangle indices: CoordIndex = the (( ... )) block in the raw faceset args
        raw = ents[tfs][1]
        start = raw.find("((")
        depth, end = 0, -1
        for i in range(start, len(raw)):
            if raw[i] == "(":
                depth += 1
            elif raw[i] == ")":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        idx_raw = raw[start:end + 1]
        tri_nums = [int(x) for x in re.findall(r"\d+", idx_raw)]
        tris = [(tri_nums[i]-1, tri_nums[i+1]-1, tri_nums[i+2]-1)
                for i in range(0, len(tri_nums)-2, 3)]
        if name in layers:
            base = len(layers[name][0])
            layers[name][0].extend(pts)
            layers[name][1].extend([(a+base, b+base, c+base) for a, b, c in tris])
        else:
            layers[name] = [pts, tris]
    return layers


def crossings_at_s(s0, sz_tris):
    """Z values where the vertical line s=s0 (in section-plane coords) crosses
    the layer's 2D triangulation. sz_tris: list of ((s,z),(s,z),(s,z))."""
    zs = []
    for tri in sz_tris:
        for i in range(3):
            (s1, z1), (s2, z2) = tri[i], tri[(i + 1) % 3]
            if (s1 - s0) * (s2 - s0) < 0:  # edge strictly crosses s0
                t = (s0 - s1) / (s2 - s1)
                zs.append(z1 + t * (z2 - z1))
    zs.sort()
    # collapse near-duplicates (shared edges counted twice)
    out = []
    for z in zs:
        if not out or z - out[-1] > 1e-6:
            out.append(z)
    return out


def thickest_interval_at(s0, sz_tris):
    """(thickness, mid_z) of the thickest inside-interval at chainage s0, or (0, None)."""
    zs = crossings_at_s(s0, sz_tris)
    if len(zs) < 2:
        return 0.0, None
    best, bz = 0.0, None
    for i in range(0, len(zs) - 1, 2):
        th = zs[i + 1] - zs[i]
        if th > best:
            best, bz = th, (zs[i] + zs[i + 1]) / 2
    return best, bz


def best_interior_z_at(s0, sz_tris):
    """Midpoint of thickest inside-interval at chainage s0, or None."""
    zs = crossings_at_s(s0, sz_tris)
    if len(zs) < 2:
        return None
    best, bz = 0.0, None
    for i in range(0, len(zs) - 1, 2):
        th = zs[i + 1] - zs[i]
        if th > best:
            best, bz = th, (zs[i] + zs[i + 1]) / 2
    return bz


def read_stations(shp_path):
    """Read point shapefile + sibling .dbf -> [(E, N, station_name)].
    Uses the 'station' field (case-insensitive), else the first text field."""
    import struct
    dbf_path = os.path.splitext(shp_path)[0] + ".dbf"
    d = open(shp_path, "rb").read()
    pts = []
    off = 100
    while off + 12 <= len(d):
        clen = struct.unpack(">i", d[off+4:off+8])[0]
        stype = struct.unpack("<i", d[off+8:off+12])[0]
        if stype == 1 and clen * 2 >= 20:
            x, y = struct.unpack("<dd", d[off+12:off+28])
            pts.append((x, y))
        else:
            pts.append(None)
        off += 8 + clen * 2
    b = open(dbf_path, "rb").read()
    nrec = struct.unpack("<I", b[4:8])[0]
    hdrlen, reclen = struct.unpack("<HH", b[8:12])
    fields = []
    p = 32
    while p < len(b) and b[p] != 0x0D:
        fname = b[p:p+11].split(b"\x00")[0].decode("latin1")
        fields.append((fname, b[p+16]))
        p += 32
    idx = None
    for i, (fname, _l) in enumerate(fields):
        if fname.lower() == "station":
            idx = i
            break
    if idx is None:
        idx = 0
    out = []
    p = hdrlen
    for i in range(min(nrec, len(pts))):
        rec = b[p:p+reclen]; p += reclen
        q = 1
        val = ""
        for j, (fname, flen) in enumerate(fields):
            if j == idx:
                val = rec[q:q+flen].decode("utf-8", "replace").strip()
            q += flen
        if pts[i] is not None and val:
            out.append((pts[i][0], pts[i][1], val))
    return out


def load_avoid(path):
    """Read a CSV of drillhole/CPT positions; returns [(E,N), ...].
    Accepts any CSV with X/East and Y/North columns (extra columns ignored)."""
    out = []
    with open(path, newline="") as f:
        reader = csv.reader(f)
        header = [h.strip().lower() for h in next(reader)]
        def find(*names):
            for n in names:
                if n in header:
                    return header.index(n)
            return None
        ix = find("x", "east", "easting")
        iy = find("y", "north", "northing")
        if ix is None or iy is None:
            sys.exit(f"Avoid file needs X/East and Y/North columns, got: {header}")
        for row in reader:
            try:
                out.append((float(row[ix]), float(row[iy])))
            except (ValueError, IndexError):
                continue
    return out


def make_labels(layers, spacing, avoid_pts=None, buffer_m=8.0):
    # section direction (PCA in plan) -> chainage axis
    allp = [p for pts, _t in layers.values() for p in pts]
    me = sum(p[0] for p in allp) / len(allp)
    mn = sum(p[1] for p in allp) / len(allp)
    sxx = sum((p[0] - me) ** 2 for p in allp)
    sxy = sum((p[0] - me) * (p[1] - mn) for p in allp)
    syy = sum((p[1] - mn) ** 2 for p in allp)
    ang = 0.5 * math.atan2(2 * sxy, sxx - syy)
    dx, dy = math.cos(ang), math.sin(ang)

    avoid_s = []
    if avoid_pts:
        avoid_s = [(p[0] - me) * dx + (p[1] - mn) * dy for p in avoid_pts]

    def clear_of_holes(s):
        return all(abs(s - a) >= buffer_m for a in avoid_s)

    rows = []
    for name, (pts, tris) in sorted(layers.items()):
        ch = [(p[0] - me) * dx + (p[1] - mn) * dy for p in pts]
        pe = [-(p[0] - me) * dy + (p[1] - mn) * dx for p in pts]
        sz_tris = []
        for a, b, c in tris:
            try:
                sz_tris.append(((ch[a], pts[a][2]), (ch[b], pts[b][2]), (ch[c], pts[c][2])))
            except IndexError:
                continue
        lo, hi = min(ch), max(ch)
        extent = hi - lo

        # sample thickness along the section
        step = max(0.5, extent / 400.0)
        samples = []
        s = lo + step
        while s < hi:
            th, zmid = thickest_interval_at(s, sz_tris)
            if th > 0 and zmid is not None:
                samples.append((th, s, zmid))
            s += step
        if not samples:
            mid = (lo + hi) / 2
            th, zmid = thickest_interval_at(mid, sz_tris)
            if zmid is None:
                zs_all = [p[2] for p in pts]
                zmid = (min(zs_all) + max(zs_all)) / 2
            samples = [(th, mid, zmid)]

        max_th = max(t for t, _s, _z in samples)
        # only consider reasonably thick spots (keeps labels out of thin tails)
        floor = max_th * 0.35
        candidates = sorted((c for c in samples if c[0] >= floor), reverse=True)

        # greedy: thickest first, keep min gap = spacing; prefer clear of holes
        chosen = []
        for require_clear in (True, False):
            for th, s0, zmid in candidates:
                if any(abs(s0 - c[1]) < spacing for c in chosen):
                    continue
                if require_clear and not clear_of_holes(s0):
                    continue
                chosen.append((th, s0, zmid))
            if chosen:
                break

        if not chosen:  # guarantee one label at the overall thickest spot
            chosen = [max(samples)]

        chosen.sort(key=lambda c: c[1])
        centre = (lo + hi) / 2
        for idx, (th, s0, zmid) in enumerate(chosen, 1):
            # verify at the final (rounded) position; nudge toward centre if on an edge
            for _try in range(20):
                near = sorted(zip(ch, pe), key=lambda cp: abs(cp[0] - s0))[:6]
                t = sum(o for _c, o in near) / len(near)
                E, N, Z = round(me + s0 * dx - t * dy, 2), round(mn + s0 * dy + t * dx, 2), round(zmid, 2)
                s_check = (E - me) * dx + (N - mn) * dy
                zs = crossings_at_s(s_check, sz_tris)
                ok = False
                for i in range(0, len(zs) - 1, 2):
                    if zs[i] <= Z <= zs[i + 1]:
                        ok = True
                        break
                if ok:
                    break
                s0 += 0.5 if s0 < centre else -0.5
                th2, z2 = thickest_interval_at(s0, sz_tris)
                if z2 is not None:
                    zmid = z2
            rows.append([E, N, Z, name, f"{name}_{idx}"])
        print(f"  layer {name:>10}: {len(chosen)} labels (max thickness {max_th:.1f} m)")
    return rows


def place_stations(layers, stations, corridor_m=30.0, above_m=2.0, at="top"):
    """Project stations onto the section sheet: keep those within corridor_m of
    the sheet and inside its chainage range; Z = ground top at that chainage + above_m.
    Returns rows [E, N, Z, station]."""
    allp = [p for pts, _t in layers.values() for p in pts]
    me = sum(p[0] for p in allp) / len(allp)
    mn = sum(p[1] for p in allp) / len(allp)
    sxx = sum((p[0]-me)**2 for p in allp)
    sxy = sum((p[0]-me)*(p[1]-mn) for p in allp)
    syy = sum((p[1]-mn)**2 for p in allp)
    ang = 0.5 * math.atan2(2*sxy, sxx-syy)
    dx, dy = math.cos(ang), math.sin(ang)

    ch_all = [(p[0]-me)*dx + (p[1]-mn)*dy for p in allp]
    pe_all = [-(p[0]-me)*dy + (p[1]-mn)*dx for p in allp]
    lo, hi = min(ch_all), max(ch_all)

    # all layers' triangles in (s,z) for ground-top lookup
    sz_all = []
    for name, (pts, tris) in layers.items():
        ch = [(p[0]-me)*dx + (p[1]-mn)*dy for p in pts]
        for a, b, c in tris:
            try:
                sz_all.append(((ch[a], pts[a][2]), (ch[b], pts[b][2]), (ch[c], pts[c][2])))
            except IndexError:
                continue

    rows = []
    for (x, y, name) in stations:
        s = (x-me)*dx + (y-mn)*dy
        t = -(x-me)*dy + (y-mn)*dx
        if s < lo or s > hi:
            continue
        # offset of the sheet itself at this chainage
        near = sorted(zip(ch_all, pe_all), key=lambda cp: abs(cp[0]-s))[:6]
        sheet_t = sum(o for _c, o in near) / len(near)
        if abs(t - sheet_t) > corridor_m:
            continue
        E = me + s*dx - sheet_t*dy
        N = mn + s*dy + sheet_t*dx
        if at == "bottom":
            Z = min(p[2] for p in allp) + 1.0   # constant height just above the x-axis line
        else:
            zs = crossings_at_s(s, sz_all)
            top = max(zs) if zs else max(p[2] for p in allp)
            Z = top + above_m
        rows.append([round(E, 2), round(N, 2), round(Z, 2), name])
    return rows


def run(path, spacing=30.0, avoid_path=None, buffer_m=8.0, names=None, stations_shp=None, stations_at="top"):
    ents = parse_ifc(path)
    layers = extract_layers(ents)
    if not layers:
        sys.exit("No IFCSOLIDSTRATUM entities found - is this a Leapfrog geological model IFC export?")
    print(f"Found {len(layers)} layers: {', '.join(sorted(layers))}")
    avoid_pts = load_avoid(avoid_path) if avoid_path else None
    if avoid_pts:
        print(f"Avoiding {len(avoid_pts)} drillhole/CPT positions (buffer {buffer_m} m)")
    rows = make_labels(layers, spacing, avoid_pts, buffer_m)
    base = os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(os.getcwd(), base + "_labels_FINAL.csv")
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["X", "Y", "Z", "Layer", "Name", "Full", "LabelID", "Row"])
        for i, r in enumerate(rows):
            layer = r[3]
            desc = (names or {}).get(layer, "").strip()
            full = f"{layer} - {desc}" if desc else layer
            w.writerow(r[:4] + [desc, full] + r[4:] + [i])
    print(f"OK: {len(rows)} labels -> {out}")
    if stations_shp:
        stations = read_stations(stations_shp)
        st_rows = place_stations(layers, stations, at=stations_at)
        st_out = os.path.join(os.getcwd(), base + "_stations.csv")
        with open(st_out, "w", newline="") as f2:
            w2 = csv.writer(f2)
            w2.writerow(["X", "Y", "Z", "Station"])
            w2.writerows(sorted(st_rows, key=lambda r: r[3]))
        print(f"OK: {len(st_rows)} stations on this section -> {st_out}")
    print("Leapfrog: Import Points -> this file -> labels by 'Layer' column -> add to section layout.")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ifc_file")
    ap.add_argument("--spacing", type=float, default=30.0,
                    help="distance between labels along the section (m), default 30")
    ap.add_argument("--avoid", default=None,
                    help="CSV of drillhole/CPT positions (X,Y columns) to keep labels away from")
    ap.add_argument("--buffer", type=float, default=8.0,
                    help="clearance around each avoided position (m), default 8")
    ap.add_argument("--stations-at", default="top", choices=["top", "bottom"],
                    help="place station labels above ground (top) or on the x-axis line (bottom)")
    ap.add_argument("--stations", default=None,
                    help="point shapefile (.shp) of Stationierungspunkte; writes <name>_stations.csv")
    ap.add_argument("--names", default=None,
                    help="JSON file mapping Schicht-Nr to description, e.g. {\"7.1\": \"Auffuellung\"}")
    a = ap.parse_args()
    ap2 = a
    nm = None
    if a.names:
        import json
        nm = json.load(open(a.names, encoding="utf-8"))
    run(a.ifc_file, a.spacing, a.avoid, a.buffer, nm, getattr(a, "stations", None), a.stations_at)
