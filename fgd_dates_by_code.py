#!/usr/bin/env python3
"""Per-municipality FGD package-date range.

The FGD bundle ZIPs hold one inner ZIP per secondary mesh, named
FG-GML-<mesh>-ALL-<YYYYMMDD>.zip; that date is the mesh package's
data date. This script maps mesh -> date from the filenames, then
streams buildings.csv.gz with the SAME centroid assignment logic as
fgd_by_code_stream.py and records, per municipality, the min/max
package date among the meshes its buildings came from.

Output: fgd-dates.json {code: {"from": "YYYY-MM-DD", "to": "YYYY-MM-DD"}}
"""
import glob
import gzip
import json
import os
import re
import time
import zipfile

from shapely.geometry import box, shape, Point
from shapely.prepared import prep
from shapely.strtree import STRtree

SRC = "buildings.csv.gz"
PAT = re.compile(r"FG-GML-(\d{6})-(?:ALL|11)-(\d{8})\.zip")


def mesh_polygon(code):
    p_lat = int(code[0:2])
    p_lon = int(code[2:4])
    i_lat = int(code[4])
    i_lon = int(code[5])
    lat0 = p_lat * (2.0 / 3.0) + i_lat * (5.0 / 60.0)
    lon0 = 100.0 + p_lon + i_lon * (7.5 / 60.0)
    return box(lon0, lat0, lon0 + 7.5 / 60.0, lat0 + 5.0 / 60.0)


def main():
    t0 = time.time()
    mesh_date = {}
    for path in glob.glob("fgd/*.zip"):
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                m = PAT.search(name)
                if m:
                    d = m.group(2)
                    iso = f"{d[0:4]}-{d[4:6]}-{d[6:8]}"
                    mesh_date[m.group(1)] = iso
    print(f"mesh dates: {len(mesh_date)} ({time.time() - t0:.0f}s)", flush=True)

    bounds = []
    for path in sorted(glob.glob("boundaries/*.geojson")):
        with open(path) as f:
            d = json.load(f)
        feat = d["features"][0]
        props = feat["properties"]
        g = shape(feat["geometry"])
        bounds.append((props["code"], props["name"], g, prep(g), g.area))
    tree = STRtree([b[2] for b in bounds])
    bounds_by_code = {b[0]: b for b in bounds}
    print(f"boundaries: {len(bounds)} ({time.time() - t0:.0f}s)", flush=True)

    mesh_cache = {}

    def resolve(mesh):
        r = mesh_cache.get(mesh)
        if r is not None:
            return r
        poly = mesh_polygon(mesh)
        cand = [bounds[int(i)][0]
                for i in tree.query(poly, predicate="intersects")]
        if not cand:
            r = ("none",)
        else:
            full = None
            blocked = False
            for c in sorted(cand, key=lambda c: bounds_by_code[c][4]):
                g = bounds_by_code[c][2]
                if g.covers(poly):
                    full = c
                    break
                if g.intersection(poly).area > 0:
                    blocked = True
                    break
            r = ("one", full) if (full and not blocked) else (
                "multi", sorted(cand, key=lambda c: bounds_by_code[c][4]))
        mesh_cache[mesh] = r
        return r

    rng = {}  # code -> [min_date, max_date]
    total = 0
    nodate = 0

    def add(code, d):
        r = rng.get(code)
        if r is None:
            rng[code] = [d, d]
        else:
            if d < r[0]:
                r[0] = d
            if d > r[1]:
                r[1] = d

    with gzip.open(SRC, "rt", encoding="utf-8") as f:
        f.readline()
        for line in f:
            parts = line.rstrip("\n").split(",")
            if len(parts) != 5:
                continue
            mesh, lat, lon, area, typ = parts
            total += 1
            d = mesh_date.get(mesh)
            if d is None:
                nodate += 1
                continue
            r = resolve(mesh)
            kind = r[0]
            if kind == "one":
                add(r[1], d)
            elif kind == "multi":
                pt = Point(float(lon), float(lat))
                for c in r[1]:
                    if bounds_by_code[c][3].contains(pt):
                        add(c, d)
                        break
            if total % 10_000_000 == 0:
                print(f"{total / 1e6:.0f}M rows ({time.time() - t0:.0f}s)",
                      flush=True)

    out = {code: {"from": r[0], "to": r[1]} for code, r in rng.items()}
    with open("fgd-dates.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print(f"done: {total} rows, {len(out)} municipalities, "
          f"no-date rows {nodate}, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
