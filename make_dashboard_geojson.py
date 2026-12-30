#!/usr/bin/env python3
"""Regenerate coverage-dashboard.json for the weather-map
style dashboard: one merged municipality-outline path
(white-map backdrop with borders), projected block anchors
and inset frames. Projection identical to the retired
choropleth version so the geometry lines up."""
import json
from shapely.geometry import shape

SRC = "coverage-municipality.geojson"
OUT = "coverage-dashboard.json"
KX, S = 0.79, 10.0
WINDOWS = {
    "main": dict(lon=(129.2, 149.3), lat=(29.0, 45.7), ox=30.0, oy=0.0, k=1.0),
    "okinawa": dict(lon=(122.9, 131.4), lat=(23.9, 29.2), ox=0.0, oy=140.0, k=0.44),
    "ogasawara": dict(lon=(135.9, 154.2), lat=(20.3, 27.4), ox=146.0, oy=140.0, k=0.32),
}


def proj(lon, lat, w):
    x = w["ox"] + (lon - w["lon"][0]) * KX * S * w["k"]
    y = w["oy"] + (w["lat"][1] - lat) * S * w["k"]
    return x, y


def inside(lon, lat, w):
    return (w["lon"][0] - 0.3 <= lon <= w["lon"][1] + 0.3
            and w["lat"][0] - 0.3 <= lat <= w["lat"][1] + 0.3)


def ring_path(coords, w):
    pts = []
    for lon, lat in coords:
        if not inside(lon, lat, w):
            return None
        x, y = proj(lon, lat, w)
        pts.append("%.1f,%.1f" % (x, y))
    if len(pts) < 3:
        return None
    return "M" + "L".join(pts) + "Z"


def geom_paths(geom, w):
    out = []
    polys = []
    if geom.geom_type == "Polygon":
        polys = [geom]
    elif geom.geom_type == "MultiPolygon":
        polys = list(geom.geoms)
    for poly in polys:
        for ring in [poly.exterior] + list(poly.interiors):
            p = ring_path(list(ring.coords), w)
            if p:
                out.append(p)
    return out


def polys_of(geom, w):
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom_paths(geom, w)
    if geom.geom_type == "GeometryCollection":
        out = []
        for sub in geom.geoms:
            out.extend(polys_of(sub, w))
        return out
    return []


data = json.load(open(SRC, encoding="utf-8"))
groups = {}
for f in data["features"]:
    g0 = shape(f["geometry"])
    if not g0.is_valid:
        g0 = g0.buffer(0)
    groups.setdefault(f["properties"]["code"][:2], []).append(g0)

from shapely.geometry import box as shp_box
from shapely.ops import unary_union
import shapely

MIN_AREA = 1e-4  # deg^2, roughly 1 km^2


def clean(geom):
    from shapely.geometry import Polygon as ShpPolygon
    from shapely.geometry import MultiPolygon as ShpMulti
    polys = []
    if geom.geom_type == "Polygon":
        polys = [geom]
    elif geom.geom_type == "MultiPolygon":
        polys = list(geom.geoms)
    elif geom.geom_type == "GeometryCollection":
        for sub in geom.geoms:
            c = clean(sub)
            if c is not None and not c.is_empty:
                polys.extend([c] if c.geom_type == "Polygon"
                             else list(c.geoms))
    kept = []
    for p in polys:
        if p.area < MIN_AREA:
            continue
        interiors = [r for r in p.interiors
                     if ShpPolygon(r).area >= MIN_AREA]
        kept.append(ShpPolygon(p.exterior, interiors))
    if not kept:
        return None
    return kept[0] if len(kept) == 1 else ShpMulti(kept)


parts = []
for code in sorted(groups):
    try:
        g = unary_union(groups[code])
    except Exception:
        g = shapely.union_all(groups[code], grid_size=0.0001)
    if not g.is_valid:
        g = g.buffer(0)
    for name, w in WINDOWS.items():
        clip = shp_box(w["lon"][0] - 0.3, w["lat"][0] - 0.3,
                       w["lon"][1] + 0.3, w["lat"][1] + 0.3)
        part = g.intersection(clip)
        if not part.is_empty:
            part = clean(part)
            if part is not None:
                parts.extend(polys_of(part, w))

ANCHORS_LONLAT = {
    "北海道": (141.35, 43.06, "main"),
    "北東北": (140.10, 39.72, "main"),
    "南東北": (140.87, 38.27, "main"),
    "北関東": (139.88, 36.55, "main"),
    "南関東": (139.77, 35.68, "main"),
    "甲信越・北陸": (139.04, 37.92, "main"),
    "東海": (136.91, 35.18, "main"),
    "近畿": (135.50, 34.69, "main"),
    "中国": (132.46, 34.39, "main"),
    "四国": (133.55, 33.55, "main"),
    "九州": (130.42, 33.61, "main"),
    "沖縄": (127.68, 26.21, "okinawa"),
}
anchors = {}
for name, (lon, lat, wn) in ANCHORS_LONLAT.items():
    x, y = proj(lon, lat, WINDOWS[wn])
    anchors[name] = [round(x, 1), round(y, 1)]

frames = []
for wn in ("okinawa", "ogasawara"):
    w = WINDOWS[wn]
    x0, y0 = proj(w["lon"][0], w["lat"][1], w)
    x1, y1 = proj(w["lon"][1], w["lat"][0], w)
    frames.append([round(x0, 1), round(y0, 1),
                   round(x1 - x0, 1), round(y1 - y0, 1)])

out = {"path": "".join(parts), "anchors": anchors, "frames": frames}
json.dump(out, open(OUT, "w", encoding="utf-8"))
print("dashboard json:", len(out["path"]), "chars,",
      len(anchors), "anchors, frames", frames)
