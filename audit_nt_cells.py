#!/usr/bin/env python3
"""Audit nt_cells.txt: flag excluded cells whose box also
contains a non-trivial amount of Hokkaido-mainland land, and
count how many published mesh features sit in the NT region."""
import json, math, os
from shapely.geometry import shape, box as shapely_box
from shapely.ops import unary_union
from shapely import STRtree

HERE = os.path.dirname(os.path.abspath(__file__))
BOX = (145.2, 43.0, 149.2, 45.7)

with open(os.path.join(HERE, "land-japan.geojson")) as f:
    land = json.load(f)
raw = [shape(feat["geometry"]) for feat in land["features"]] \
    if land["type"] == "FeatureCollection" else [shape(land["geometry"])]
parts = []
for g in raw:
    if g.geom_type == "MultiPolygon":
        parts.extend(g.geoms)
    elif g.geom_type == "Polygon":
        parts.append(g)
tree = STRtree(parts)
idxs = tree.query(shapely_box(*BOX), predicate="intersects")
box_parts = [parts[int(i)] for i in idxs]
merged = unary_union([p.buffer(0.0008) for p in box_parts])
comps = list(merged.geoms) if merged.geom_type == "MultiPolygon" else [merged]
mainland_comps = [c for c in comps if c.bounds[0] <= BOX[0] + 0.001]
comp_tree = STRtree(comps)
mainland_parts = []
for p in box_parts:
    for h in comp_tree.query(p, predicate="intersects"):
        if comps[int(h)] in mainland_comps:
            mainland_parts.append(p)
            break
mainland = unary_union(mainland_parts)
print("mainland parts:", len(mainland_parts))

keys = [ln.strip() for ln in open(os.path.join(HERE, "nt_cells.txt")) if ln.strip()]
print("excluded cells:", len(keys))
flagged = []
for k in keys:
    ilat, ilon = (int(x) for x in k.split(","))
    cell = shapely_box(ilon / 40.0, ilat / 60.0,
                       (ilon + 1) / 40.0, (ilat + 1) / 60.0)
    inter = cell.intersection(mainland)
    if not inter.is_empty and inter.area > 0.05 * cell.area:
        flagged.append((k, round(inter.area / cell.area, 3)))
print("cells with >5% mainland land:", flagged)

# Published features in the NT region (before exclusion)
pub = json.load(open(os.path.join(HERE, "coverage-mesh.geojson")))
n_reg = 0
for f in pub["features"]:
    g = shape(f["geometry"])
    cx, cy = g.centroid.x, g.centroid.y
    if BOX[0] + 0.1 <= cx <= BOX[2] and BOX[1] <= cy <= BOX[3]:
        n_reg += 1
print("published features with centroid in NT box:", n_reg)
