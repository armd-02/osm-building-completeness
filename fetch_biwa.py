#!/usr/bin/env python3
"""Fetch the Lake Biwa water polygon from the project's Overpass
and save it as biwa.geojson (a build input for make_coverage.py,
used to cut the lake out of the municipality polygons)."""
import json
import urllib.request

from shapely.geometry import LineString, mapping, shape
from shapely.ops import polygonize, unary_union

EP = "https://overpass.openacrossbase.net/api/interpreter"
Q = ('[out:json][timeout:180];'
     'rel["name"="琵琶湖"]["natural"="water"];'
     'out geom;')
import urllib.parse
req = urllib.request.Request(
    EP, data=urllib.parse.urlencode({"data": Q}).encode(),
    headers={"Content-Type": "application/x-www-form-urlencoded",
             "User-Agent": "osm-building-completeness/1.0"})
with urllib.request.urlopen(req, timeout=240) as r:
    data = json.load(r)
els = data["elements"]
assert els, "no elements"
rel = els[0]
print("relation", rel["id"], rel.get("tags", {}).get("name"))
lines = []
for m in rel.get("members", []):
    if m.get("type") == "way" and m.get("role") in ("outer", "") and m.get("geometry"):
        lines.append(LineString([(p["lon"], p["lat"]) for p in m["geometry"]]))
print("outer ways:", len(lines))
polys = list(polygonize(unary_union(lines)))
assert polys, "polygonize failed"
lake = unary_union(polys)
print("geom type:", lake.geom_type, "area deg2:", round(lake.area, 4),
      "bounds:", [round(x, 3) for x in lake.bounds])
feat = {"type": "Feature",
        "properties": {"name": "琵琶湖", "source": "OpenStreetMap",
                       "license": "ODbL-1.0"},
        "geometry": mapping(lake)}
with open("biwa.geojson", "w") as f:
    json.dump({"type": "FeatureCollection", "features": [feat]}, f,
              ensure_ascii=False)
print("saved biwa.geojson")
