#!/usr/bin/env python3
"""Build the coverage-map data files for coverage.html.

coverage-municipality.geojson:
  One feature per municipality that has an OSM tally (by-code/<code>.json)
  and a boundary polygon. Properties: code, name, osm_count, osm_area_m2,
  and when an FGD tally (fgd-by-code/<code>.json) exists also gsi_count,
  gsi_area_m2, rate_count (%), rate_area (%); otherwise the rates are null.

coverage-mesh.geojson:
  One rectangle feature per 2km cell (ilat = floor(lat*60),
  ilon = floor(lon*40)) aggregated from all by-code mesh tallies.
  FGD tallies per cell come from streaming buildings.csv.gz once.
  Properties: count (OSM buildings), and where FGD data exists also
  gsi_count, rate_count, rate_area.
"""
import glob
import gzip
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def rate(num, den):
    if not den:
        return None
    return round(num / den * 100, 2)


def build_municipality():
    features = []
    n_rate = 0
    for path in sorted(glob.glob(os.path.join(HERE, "by-code", "*.json"))):
        osm = json.load(open(path))
        code = osm["code"]
        bpath = os.path.join(HERE, "boundaries", f"{code}.geojson")
        if not os.path.exists(bpath):
            continue
        geom = json.load(open(bpath))["features"][0]["geometry"]
        props = {
            "code": code,
            "name": osm["name"],
            "osm_count": osm["osm_count"],
            "osm_area_m2": osm["osm_area_m2"],
            "gsi_count": None,
            "gsi_area_m2": None,
            "rate_count": None,
            "rate_area": None,
        }
        fpath = os.path.join(HERE, "fgd-by-code", f"{code}.json")
        if os.path.exists(fpath):
            fgd = json.load(open(fpath))
            props["gsi_count"] = fgd["fgd_count"]
            props["gsi_area_m2"] = fgd["fgd_area_m2"]
            props["rate_count"] = rate(osm["osm_count"], fgd["fgd_count"])
            props["rate_area"] = rate(osm["osm_area_m2"], fgd["fgd_area_m2"])
            n_rate += 1
        features.append({"type": "Feature", "geometry": geom,
                         "properties": props})
    out = {"type": "FeatureCollection", "features": features}
    with open(os.path.join(HERE, "coverage-municipality.geojson"), "w") as f:
        json.dump(out, f, ensure_ascii=False)
    print(f"municipality: {len(features)} features, {n_rate} with rates")


def build_mesh():
    osm_cells = {}  # "ilat,ilon" -> [count, area]
    for path in sorted(glob.glob(os.path.join(HERE, "by-code", "*.json"))):
        osm = json.load(open(path))
        for key, (cnt, area) in osm.get("mesh", {}).items():
            cell = osm_cells.get(key)
            if cell is None:
                osm_cells[key] = [cnt, area]
            else:
                cell[0] += cnt
                cell[1] += area
    print(f"mesh: {len(osm_cells)} OSM cells; tallying FGD cells...")
    fgd_cells = {}
    with gzip.open(os.path.join(HERE, "buildings.csv.gz"), "rt") as f:
        f.readline()
        for line in f:
            parts = line.split(",")
            if len(parts) != 5:
                continue
            key = f"{math.floor(float(parts[1]) * 60)}," \
                  f"{math.floor(float(parts[2]) * 40)}"
            cell = fgd_cells.get(key)
            if cell is None:
                fgd_cells[key] = [1, float(parts[3])]
            else:
                cell[0] += 1
                cell[1] += float(parts[3])
    print(f"mesh: {len(fgd_cells)} FGD cells")
    features = []
    n_rate = 0
    for key, (cnt, area) in osm_cells.items():
        ilat, ilon = (int(x) for x in key.split(","))
        lon0, lat0 = ilon / 40.0, ilat / 60.0
        rect = [[lon0, lat0], [lon0 + 1 / 40.0, lat0],
                [lon0 + 1 / 40.0, lat0 + 1 / 60.0], [lon0, lat0 + 1 / 60.0],
                [lon0, lat0]]
        props = {"count": cnt}
        g = fgd_cells.get(key)
        if g is not None:
            props["gsi_count"] = g[0]
            props["rate_count"] = rate(cnt, g[0])
            props["rate_area"] = rate(area, g[1])
            n_rate += 1
        features.append({
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [rect]},
            "properties": props,
        })
    out = {"type": "FeatureCollection", "features": features}
    with open(os.path.join(HERE, "coverage-mesh.geojson"), "w") as f:
        json.dump(out, f, ensure_ascii=False)
    print(f"mesh: {len(features)} features, {n_rate} with rates")


if __name__ == "__main__":
    build_municipality()
    build_mesh()
