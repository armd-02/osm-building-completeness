#!/usr/bin/env python3
"""Compute the 2km-cell keys that belong to the Northern
Territories (Kunashir, Etorofu, Shikotan, Habomai) and write
them to nt_cells.txt, one "ilat,ilon" key per line.

Method: the land polygons are fragmented, so classify land
parts by connectivity. Land parts inside the four-island box
are buffered slightly and unioned into connected landmasses.
A landmass reaching the box's west edge is Hokkaido; every
other landmass is an island group. Each part inherits its
landmass's class. A cell is an NT cell when it contains at
least one island part and no mainland part (this catches
coastal cells whose centre falls on water).
"""
import json, math, os

HERE = os.path.dirname(os.path.abspath(__file__))
BOX = (145.2, 43.0, 149.2, 45.7)  # lon0, lat0, lon1, lat1

from shapely.geometry import shape, box as shapely_box
from shapely.ops import unary_union
from shapely import STRtree

def main():
    with open(os.path.join(HERE, "land-japan.geojson")) as f:
        land = json.load(f)
    if land["type"] == "FeatureCollection":
        raw = [shape(feat["geometry"]) for feat in land["features"]]
    elif land["type"] == "Feature":
        raw = [shape(land["geometry"])]
    else:
        raw = [shape(land)]
    parts = []
    for g in raw:
        if g.geom_type == "MultiPolygon":
            parts.extend(g.geoms)
        elif g.geom_type == "Polygon":
            parts.append(g)
    print("land parts:", len(parts))

    tree = STRtree(parts)
    idxs = tree.query(shapely_box(*BOX), predicate="intersects")
    box_parts = [parts[int(i)] for i in idxs]
    print("parts in box:", len(box_parts))

    merged = unary_union([p.buffer(0.0008) for p in box_parts])
    comps = list(merged.geoms) if merged.geom_type == "MultiPolygon" else [merged]
    is_mainland = [c.bounds[0] <= BOX[0] + 0.001 for c in comps]
    print("landmasses:", len(comps), "mainland:", sum(is_mainland))

    comp_tree = STRtree(comps)
    part_class = {}  # index into box_parts -> True if mainland
    for i, p in enumerate(box_parts):
        for h in comp_tree.query(p, predicate="intersects"):
            part_class[i] = is_mainland[int(h)]
            break
    island_idx = [i for i, m in part_class.items() if not m]
    print("island parts:", len(island_idx))

    # Candidate cells: any cell intersecting an island part.
    keys = set()
    for i in island_idx:
        b = box_parts[i].bounds
        for ilat in range(math.floor(b[1] * 60), math.floor(b[3] * 60) + 1):
            for ilon in range(math.floor(b[0] * 40), math.floor(b[2] * 40) + 1):
                keys.add((ilat, ilon))
    print("candidate cells:", len(keys))

    # Keep a cell only if it has an island part and no mainland part.
    nt = set()
    for ilat, ilon in keys:
        cell = shapely_box(ilon / 40.0, ilat / 60.0,
                           (ilon + 1) / 40.0, (ilat + 1) / 60.0)
        hits = tree.query(cell, predicate="intersects")
        has_island = has_mainland = False
        for h in hits:
            p = parts[int(h)]
            # Only parts inside the box were classified; a part
            # reaching into the cell from outside the box on the
            # Hokkaido side counts as mainland.
            cx, cy = p.centroid.x, p.centroid.y
            if BOX[0] <= cx <= BOX[2] and BOX[1] <= cy <= BOX[3]:
                # find its class via the component tree
                for hh in comp_tree.query(p, predicate="intersects"):
                    if is_mainland[int(hh)]:
                        has_mainland = True
                    else:
                        has_island = True
                    break
            else:
                has_mainland = True
            if has_island and has_mainland:
                break
        if has_island and not has_mainland:
            nt.add("%d,%d" % (ilat, ilon))
    print("NT cells:", len(nt))

    nosappu = "%d,%d" % (math.floor(43.3833 * 60), math.floor(145.8200 * 40))
    print("nosappu cell", nosappu, "excluded:", nosappu in nt)
    print("screenshot cell 2623,5817 excluded:", "2623,5817" in nt)

    with open(os.path.join(HERE, "nt_cells.txt"), "w") as f:
        for k in sorted(nt, key=lambda s: (int(s.split(",")[0]), int(s.split(",")[1]))):
            f.write(k + "\n")
    print("wrote nt_cells.txt")

if __name__ == "__main__":
    main()
