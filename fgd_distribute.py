#!/usr/bin/env python3
"""Distribute per-mesh FGD tallies to municipalities by area overlap.

For each secondary mesh, compute the share of its area covered by each
municipality boundary (boundaries/<code>.geojson), then distribute the
mesh's building count / area / per-type tallies by those shares.

Reads : fgd-mesh-counts.json (from fgd_mesh_count.py)
Writes: fgd-by-code/<code>.json (same fields as fgd_by_code.py, plus
        "method": "mesh-area-share")
Re-runnable in seconds whenever more boundaries arrive. Meshes whose
boundaries are not all downloaded yet lose the uncovered share; the
script reports how many buildings that affects.
"""
import glob
import json
import math
import os
from datetime import datetime, timezone

from shapely.affinity import scale as shapely_scale
from shapely.geometry import box, shape
from shapely.strtree import STRtree


def mesh_polygon(code):
    """Secondary (2nd-order) mesh code -> (polygon, centre latitude)."""
    p_lat = int(code[0:2])
    p_lon = int(code[2:4])
    i_lat = int(code[4])
    i_lon = int(code[5])
    lat0 = p_lat * (2.0 / 3.0) + i_lat * (5.0 / 60.0)
    lon0 = 100.0 + p_lon + i_lon * (7.5 / 60.0)
    return box(lon0, lat0, lon0 + 7.5 / 60.0, lat0 + 5.0 / 60.0), lat0 + 2.5 / 60.0


def main():
    counts = json.load(open("fgd-mesh-counts.json"))
    bounds = []  # (code, name, geometry)
    for path in sorted(glob.glob("boundaries/*.geojson")):
        with open(path) as f:
            d = json.load(f)
        feat = d["features"][0]
        props = feat["properties"]
        bounds.append((props["code"], props["name"], shape(feat["geometry"])))
    tree = STRtree([b[2] for b in bounds])

    agg = {}
    total = 0
    lost = 0.0  # buildings in mesh parts with no downloaded boundary
    for mesh, m in counts.items():
        total += m["count"]
        poly, latc = mesh_polygon(mesh)
        coslat = math.cos(math.radians(latc))

        def sarea(g):
            return shapely_scale(g, xfact=coslat, origin=(0, 0)).area

        mesh_area = sarea(poly)
        shares = []
        for idx in tree.query(poly, predicate="intersects"):
            code, name, g = bounds[int(idx)]
            inter = poly.intersection(g)
            if not inter.is_empty:
                shares.append((code, name, sarea(inter) / mesh_area))
        covered = sum(s[2] for s in shares)
        if covered < 0.999:
            lost += m["count"] * max(0.0, 1.0 - covered)
        for code, name, frac in shares:
            a = agg.get(code)
            if a is None:
                a = agg[code] = {"name": name, "count": 0.0,
                                 "area_m2": 0.0, "by_type": {}}
            a["count"] += m["count"] * frac
            a["area_m2"] += m["area_m2"] * frac
            for typ, t in m["by_type"].items():
                at = a["by_type"].get(typ)
                if at is None:
                    at = a["by_type"][typ] = {"count": 0.0, "area_m2": 0.0}
                at["count"] += t["count"] * frac
                at["area_m2"] += t["area_m2"] * frac

    os.makedirs("fgd-by-code", exist_ok=True)
    gen = datetime.now(timezone.utc).isoformat()
    for code, a in agg.items():
        out = {
            "code": code,
            "name": a["name"],
            "fgd_count": int(round(a["count"])),
            "fgd_area_m2": round(a["area_m2"], 1),
            "by_type": {
                k: {"count": int(round(v["count"])),
                    "area_m2": round(v["area_m2"], 1)}
                for k, v in a["by_type"].items()
            },
            "generated": gen,
            "method": "mesh-area-share",
        }
        with open(f"fgd-by-code/{code}.json", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    assigned = total - lost
    print(f"boundaries: {len(bounds)}, municipalities written: {len(agg)}")
    print(f"buildings: total {total}, assigned {assigned:,.0f} "
          f"({assigned / total * 100:.2f}%), unassigned {lost:,.0f}")


if __name__ == "__main__":
    main()
