#!/usr/bin/env python3
"""Build coverage-dashboard.json for the top-page Japan map:
per-municipality SVG path strings, pre-projected into three
windows (mainland / Okinawa inset / Ogasawara inset), so the
page only has to create <path> elements.
Item format: [code, name, rate_count, d_main, d_okinawa,
d_ogasawara] ('' when the municipality is outside a window).
Re-run after make_coverage.py regenerates the source file."""
import json
import os
from shapely.geometry import shape, box

SRC = "coverage-municipality.geojson"
DST = "coverage-dashboard.json"
KX, S = 0.79, 10.0
# name, lon0, lat0, lon1, lat1, offset_x, offset_y, scale
WINS = [
    ("main", 129.2, 29.0, 149.3, 45.7, 30.0, 0.0, 1.0),
    ("okinawa", 122.9, 23.9, 131.4, 29.2, 0.0, 140.0, 0.44),
    ("ogasawara", 135.9, 20.3, 154.2, 27.4, 146.0, 140.0, 0.32),
]


def proj(win, x, y):
    _, lon0, _lat0, _lon1, lat1, ox, oy, k = win
    return (ox + (x - lon0) * KX * S * k, oy + (lat1 - y) * S * k)


def ring_d(win, ring):
    pts = []
    for (x, y) in ring:
        px, py = proj(win, x, y)
        pts.append("%.1f,%.1f" % (px, py))
    return "M" + "L".join(pts) + "Z"


def geom_d(win, g):
    _, lon0, lat0, lon1, lat1, *_ = win
    clipped = g.intersection(box(lon0, lat0, lon1, lat1))
    if clipped.is_empty:
        return ""
    polys = [clipped] if clipped.geom_type == "Polygon" else \
        [p for p in clipped.geoms if p.geom_type == "Polygon"]
    d = ""
    for p in polys:
        d += ring_d(win, list(p.exterior.coords))
        for hole in p.interiors:
            d += ring_d(win, list(hole.coords))
    return d


src = json.load(open(SRC, encoding="utf-8"))
items = []
for f in src["features"]:
    g = shape(f["geometry"]).simplify(0.01, preserve_topology=True)
    if not g.is_valid:
        g = g.buffer(0)
    ds = [geom_d(w, g) for w in WINS]
    p = f["properties"]
    items.append([p["code"], p["name"], p["rate_count"],
                  ds[0], ds[1], ds[2]])

with open(DST, "w", encoding="utf-8") as fh:
    json.dump({"items": items}, fh, ensure_ascii=False,
              separators=(",", ":"))
print("items:", len(items), "size MB:",
      round(os.path.getsize(DST) / 1e6, 2))
