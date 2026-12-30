#!/usr/bin/env python3
"""Exact per-municipality FGD tallies by building centroid, streamed.

Streams buildings.csv.gz once. Per secondary mesh, the candidate
municipalities are resolved once (STRtree + coverage test): meshes fully
inside one municipality take a fast path (dict lookup per building);
only buildings in border meshes get an exact point-in-polygon test.

Memory: boundaries + per-code aggregates only (a few hundred MB max).
Output: fgd-by-code/<code>.json (same fields as fgd_by_code.py, plus
"method": "centroid-exact"). Re-run whenever boundaries grow.
"""
import glob
import gzip
import json
import os
import time
from datetime import datetime, timezone

from shapely.geometry import box, shape, Point
from shapely.prepared import prep
from shapely.strtree import STRtree

SRC = "buildings.csv.gz"
OUTDIR = "fgd-by-code"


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
    bounds = []  # (code, name, geometry, prepared)
    for path in sorted(glob.glob("boundaries/*.geojson")):
        with open(path) as f:
            d = json.load(f)
        feat = d["features"][0]
        props = feat["properties"]
        g = shape(feat["geometry"])
        bounds.append((props["code"], props["name"], g, prep(g), g.area))
    tree = STRtree([b[2] for b in bounds])
    names = {b[0]: b[1] for b in bounds}
    print(f"boundaries: {len(bounds)} ({time.time() - t0:.0f}s)", flush=True)

    # Per-mesh resolution: mesh -> ("one", code) | ("multi", [codes]) | ("none",)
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
            # Fast path: the smallest candidate covering the whole mesh
            # wins — but only if no smaller candidate overlaps the mesh
            # interior (e.g. a ward partially inside the mesh: its
            # buildings must go through the per-building path, not be
            # handed to the parent city wholesale).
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

    bounds_by_code = {b[0]: b for b in bounds}
    agg = {}
    total = 0
    unassigned = 0
    slow = 0

    def add(code, area, typ):
        a = agg.get(code)
        if a is None:
            a = agg[code] = {"count": 0, "area_m2": 0.0, "by_type": {}}
        a["count"] += 1
        a["area_m2"] += area
        t = a["by_type"].get(typ)
        if t is None:
            t = a["by_type"][typ] = {"count": 0, "area_m2": 0.0}
        t["count"] += 1
        t["area_m2"] += area

    with gzip.open(SRC, "rt", encoding="utf-8") as f:
        f.readline()
        for line in f:
            parts = line.rstrip("\n").split(",")
            if len(parts) != 5:
                continue
            mesh, lat, lon, area, typ = parts
            total += 1
            r = resolve(mesh)
            kind = r[0]
            if kind == "one":
                add(r[1], float(area), typ)
            elif kind == "multi":
                slow += 1
                pt = Point(float(lon), float(lat))
                hit = None
                # candidates are pre-sorted smallest-first (wards win)
                for c in r[1]:
                    if bounds_by_code[c][3].contains(pt):
                        hit = c
                        break
                if hit:
                    add(hit, float(area), typ)
                else:
                    unassigned += 1
            else:
                unassigned += 1
            if total % 10_000_000 == 0:
                print(f"{total / 1e6:.0f}M rows, slow-path {slow}, "
                      f"{time.time() - t0:.0f}s", flush=True)

    os.makedirs(OUTDIR, exist_ok=True)
    gen = datetime.now(timezone.utc).isoformat()
    for code, a in agg.items():
        out = {
            "code": code,
            "name": names[code],
            "fgd_count": a["count"],
            "fgd_area_m2": round(a["area_m2"], 1),
            "by_type": {
                k: {"count": v["count"], "area_m2": round(v["area_m2"], 1)}
                for k, v in a["by_type"].items()
            },
            "generated": gen,
            "method": "centroid-exact",
        }
        with open(f"{OUTDIR}/{code}.json", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"done: {total} buildings, municipalities {len(agg)}, "
          f"unassigned {unassigned}, slow-path {slow}, "
          f"{time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
