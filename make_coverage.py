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

from shapely.geometry import mapping, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

HERE = os.path.dirname(os.path.abspath(__file__))
LAND_PATH = os.path.join(HERE, "land-japan.geojson")

_land_tree = None
_land_geoms = None


def land_clip(geom):
    """Clip a geometry to the land polygons (removes sea areas).

    Land polygons are simplified once (~50 m) for speed; results are
    snapped to a ~1 m precision grid to keep the output compact.
    """
    global _land_tree, _land_geoms
    if _land_tree is None:
        with open(LAND_PATH) as f:
            land = json.load(f)
        if land["type"] == "FeatureCollection":
            raw = [shape(feat["geometry"]) for feat in land["features"]]
        elif land["type"] == "Feature":
            raw = [shape(land["geometry"])]
        else:  # bare geometry
            raw = [shape(land)]
        # Explode multipolygons into single polygons so the STRtree can
        # actually discriminate by location (one Japan-wide multipolygon
        # would make every query intersect the whole coastline).
        geoms = []
        for g in raw:
            parts = g.geoms if g.geom_type in (
                "MultiPolygon", "GeometryCollection") else [g]
            for part in parts:
                if part.geom_type != "Polygon":
                    continue
                s = part.simplify(0.003, preserve_topology=True)
                if not s.is_empty:
                    geoms.append(s)
        _land_geoms = geoms
        _land_tree = STRtree(geoms)
    clipped = None
    for idx in _land_tree.query(geom, predicate="intersects"):
        inter = geom.intersection(_land_geoms[int(idx)])
        if not inter.is_empty:
            clipped = inter if clipped is None else unary_union([clipped, inter])
    if clipped is None:
        return None
    from shapely import set_precision
    result = set_precision(clipped, 0.00001, mode="valid_output")
    if result.geom_type in ("Polygon", "MultiPolygon"):
        return result
    parts = []

    def collect(g):
        if g.geom_type == "Polygon":
            if not g.is_empty:
                parts.append(g)
        elif hasattr(g, "geoms"):
            for sub in g.geoms:
                collect(sub)

    collect(result)
    if not parts:
        return None
    return unary_union(parts)


def rate(num, den):
    if not den:
        return None
    return round(num / den * 100, 2)


def round_geom(geom_dict, ndigits=4):
    def rc(c):
        if isinstance(c, (int, float)):
            return round(c, ndigits)
        return [rc(x) for x in c]
    geom_dict = dict(geom_dict)
    geom_dict["coordinates"] = rc(geom_dict["coordinates"])
    return geom_dict


_biwa = None


def biwa_geom():
    """Lake Biwa polygon (biwa.geojson, from OpenStreetMap).

    The lakeside municipalities' boundaries include the lake
    surface, so the map paints over the lake. Cut it out.
    Only Biwa is handled, per the site owner's call.
    """
    global _biwa
    if _biwa is None:
        path = os.path.join(HERE, "biwa.geojson")
        if os.path.exists(path):
            data = json.load(open(path))
            _biwa = shape(data["features"][0]["geometry"])
    return _biwa


def drop_specks(geom):
    """Drop polygon parts under 0.01 km2.

    The land clip leaves coastline slivers (tens to hundreds
    of m2) around islands and shores; at map scale they read
    as garbage specks. Real islets are far larger.
    """
    if geom.geom_type != "MultiPolygon":
        return geom
    import math
    from shapely.geometry import MultiPolygon
    lat = geom.centroid.y
    min_deg2 = 0.01 / (111.32 * 111.32 * math.cos(math.radians(lat)))
    parts = [p for p in geom.geoms if p.area >= min_deg2]
    if not parts:
        parts = [max(geom.geoms, key=lambda p: p.area)]
    if len(parts) == 1:
        return parts[0]
    return MultiPolygon(parts)


def build_municipality():
    features = []
    n_rate = 0
    dates_path = os.path.join(HERE, "fgd-dates.json")
    gsi_dates = {}
    if os.path.exists(dates_path):
        gsi_dates = json.load(open(dates_path))
    codes = json.load(open(os.path.join(HERE, "codes.json")))
    for entry in codes:
        code = entry["code"]
        bpath = os.path.join(HERE, "boundaries", f"{code}.geojson")
        if not os.path.exists(bpath):
            continue
        bfeat = json.load(open(bpath))["features"][0]
        geom = shape(bfeat["geometry"])
        geom = geom.simplify(0.001, preserve_topology=True)
        clipped = land_clip(geom)
        if clipped is None or clipped.is_empty:
            clipped = geom
        lake = biwa_geom()
        if lake is not None and clipped.intersects(lake):
            clipped = clipped.difference(lake)
        simp = clipped.simplify(0.0005, preserve_topology=True)
        if not simp.is_empty:
            clipped = simp
        clipped = drop_specks(clipped)
        geom = round_geom(mapping(clipped))
        props = {
            "code": code,
            "name": bfeat["properties"].get("name") or entry["name"],
            "osm_count": None,
            "osm_area_m2": None,
            "gsi_count": None,
            "gsi_area_m2": None,
            "rate_count": None,
            "rate_area": None,
            "osm_updated": None,
            "gsi_date_from": None,
            "gsi_date_to": None,
        }
        osm = None
        opath = os.path.join(HERE, "by-code", f"{code}.json")
        if os.path.exists(opath):
            osm = json.load(open(opath))
            props["osm_count"] = osm["osm_count"]
            props["osm_area_m2"] = osm["osm_area_m2"]
            props["osm_updated"] = osm.get("updated")
        fpath = os.path.join(HERE, "fgd-by-code", f"{code}.json")
        if os.path.exists(fpath):
            fgd = json.load(open(fpath))
            props["gsi_count"] = fgd["fgd_count"]
            props["gsi_area_m2"] = fgd["fgd_area_m2"]
            gd = gsi_dates.get(code)
            if gd:
                props["gsi_date_from"] = gd["from"]
                props["gsi_date_to"] = gd["to"]
            if osm is not None:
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
    osm_dates = {}  # "ilat,ilon" -> [earliest, latest] aggregation date
    for path in sorted(glob.glob(os.path.join(HERE, "by-code", "*.json"))):
        osm = json.load(open(path))
        upd = osm.get("updated")
        for key, (cnt, area) in osm.get("mesh", {}).items():
            cell = osm_cells.get(key)
            if cell is None:
                osm_cells[key] = [cnt, area]
            else:
                cell[0] += cnt
                cell[1] += area
            if upd:
                rng = osm_dates.get(key)
                if rng is None:
                    osm_dates[key] = [upd, upd]
                else:
                    if upd < rng[0]:
                        rng[0] = upd
                    if upd > rng[1]:
                        rng[1] = upd
    print(f"mesh: {len(osm_cells)} OSM cells; tallying FGD cells...")
    # FGD package date per secondary mesh, from the inner ZIP
    # names in fgd/ (same source as fgd_dates_by_code.py).
    import re
    import zipfile
    mesh_dates = {}
    pat = re.compile(r"FG-GML-(\d{6})-(?:ALL|11)-(\d{8})\.zip")
    for zpath in glob.glob(os.path.join(HERE, "fgd", "*.zip")):
        try:
            with zipfile.ZipFile(zpath) as z:
                names = z.namelist()
        except Exception:
            continue
        for nm in names:
            m = pat.search(nm)
            if m:
                d = m.group(2)
                mesh_dates[m.group(1)] = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    print(f"mesh: FGD dates for {len(mesh_dates)} meshes")
    fgd_cells = {}
    fgd_dates = {}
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
            dt = mesh_dates.get(parts[0])
            if dt is not None:
                fgd_dates[key] = dt
    print(f"mesh: {len(fgd_cells)} FGD cells")
    from shapely.geometry import box as shapely_box
    features = []
    n_rate = 0
    all_keys = set(osm_cells) | set(fgd_cells)
    nt_keys = set()
    nt_path = os.path.join(HERE, "nt_cells.txt")
    if os.path.exists(nt_path):
        with open(nt_path) as f:
            nt_keys = {ln.strip() for ln in f if ln.strip()}
    if nt_keys:
        n_before = len(all_keys)
        all_keys -= nt_keys
        print(f"mesh: excluded {n_before - len(all_keys)} "
              "Northern Territories cells")
    for key in all_keys:
        ilat, ilon = (int(x) for x in key.split(","))
        lon0, lat0 = ilon / 40.0, ilat / 60.0
        clipped = land_clip(shapely_box(lon0, lat0, lon0 + 1 / 40.0,
                                         lat0 + 1 / 60.0))
        if clipped is None or clipped.is_empty:
            continue
        cnt, area = osm_cells.get(key, [0, 0.0])
        props = {"count": cnt}
        od = osm_dates.get(key)
        if od is not None:
            props["osm_date_from"] = od[0]
            props["osm_date_to"] = od[1]
        g = fgd_cells.get(key)
        if g is not None:
            props["gsi_count"] = g[0]
            props["rate_count"] = rate(cnt, g[0])
            props["rate_area"] = rate(area, g[1])
            gd = fgd_dates.get(key)
            if gd is not None:
                props["gsi_date_from"] = gd
                props["gsi_date_to"] = gd
            n_rate += 1
        features.append({
            "type": "Feature",
            "geometry": round_geom(mapping(clipped), 5),
            "properties": props,
        })
    # Land cells with no buildings in either dataset: grey features.
    # Candidates are the 1'x1.5' cells inside the land secondary
    # meshes listed in mesh-lists/*.txt (25 cells per mesh).
    land = set()
    list_dir = os.path.join(HERE, "mesh-lists")
    if os.path.isdir(list_dir):
        for name in sorted(os.listdir(list_dir)):
            if not name.endswith(".txt"):
                continue
            with open(os.path.join(list_dir, name)) as f:
                for code in f.read().replace("\n", ",").split(","):
                    code = code.strip()
                    if len(code) == 6 and code.isdigit():
                        land.add(code)
    n_empty = 0
    for code in land:
        ilat0 = int(code[:2]) * 40 + int(code[4]) * 5
        ilon0 = (100 + int(code[2:4])) * 40 + int(code[5]) * 5
        for a in range(5):
            for b in range(5):
                key = f"{ilat0 + a},{ilon0 + b}"
                if key in all_keys or key in nt_keys:
                    continue
                lon0, lat0 = (ilon0 + b) / 40.0, (ilat0 + a) / 60.0
                clipped = land_clip(shapely_box(lon0, lat0,
                                                 lon0 + 1 / 40.0,
                                                 lat0 + 1 / 60.0))
                if clipped is None or clipped.is_empty:
                    continue
                features.append({
                    "type": "Feature",
                    "geometry": round_geom(mapping(clipped), 5),
                    "properties": {"count": 0, "gsi_count": 0},
                })
                n_empty += 1
    out = {"type": "FeatureCollection", "features": features}
    with open(os.path.join(HERE, "coverage-mesh.geojson"), "w") as f:
        json.dump(out, f, ensure_ascii=False)
    print(f"mesh: {len(features)} features, {n_rate} with rates, "
          f"{n_empty} no-building land cells")

    # Overview for fast first display: aggregate cells into their
    # parent secondary meshes (5x5 cells per mesh).
    groups = {}
    for key in all_keys:
        ilat, ilon = (int(x) for x in key.split(","))
        gkey = (ilat // 5 * 5, ilon // 5 * 5)
        cnt, area = osm_cells.get(key, [0, 0.0])
        acc = groups.setdefault(gkey, [0, 0.0, 0, 0.0, False,
                                       None, None, None, None])
        acc[0] += cnt
        acc[1] += area
        od = osm_dates.get(key)
        if od is not None:
            if acc[5] is None or od[0] < acc[5]:
                acc[5] = od[0]
            if acc[6] is None or od[1] > acc[6]:
                acc[6] = od[1]
        g = fgd_cells.get(key)
        if g is not None:
            acc[2] += g[0]
            acc[3] += g[1]
            acc[4] = True
            gd = fgd_dates.get(key)
            if gd is not None:
                if acc[7] is None or gd < acc[7]:
                    acc[7] = gd
                if acc[8] is None or gd > acc[8]:
                    acc[8] = gd
    grey_groups = set()
    for code in land:
        ilat0 = int(code[:2]) * 40 + int(code[4]) * 5
        ilon0 = (100 + int(code[2:4])) * 40 + int(code[5]) * 5
        if (ilat0, ilon0) in groups:
            continue
        if nt_keys and all(f"{ilat0 + a},{ilon0 + b}" in nt_keys
                           for a in range(5) for b in range(5)):
            continue
        if not any(f"{ilat0 + a},{ilon0 + b}" in all_keys
                   for a in range(5) for b in range(5)):
            grey_groups.add((ilat0, ilon0))
    ofeatures = []
    for (ilat_g, ilon_g), acc in sorted(groups.items()):
        lon0, lat0 = ilon_g / 40.0, ilat_g / 60.0
        clipped = land_clip(shapely_box(lon0, lat0, lon0 + 5 / 40.0,
                                         lat0 + 5 / 60.0))
        if clipped is None or clipped.is_empty:
            continue
        simp = clipped.simplify(0.002, preserve_topology=True)
        if not simp.is_empty:
            clipped = simp
        props = {"count": acc[0]}
        if acc[5] is not None:
            props["osm_date_from"] = acc[5]
            props["osm_date_to"] = acc[6]
        if acc[4]:
            props["gsi_count"] = acc[2]
            props["rate_count"] = rate(acc[0], acc[2])
            props["rate_area"] = rate(acc[1], acc[3])
            if acc[7] is not None:
                props["gsi_date_from"] = acc[7]
                props["gsi_date_to"] = acc[8]
        ofeatures.append({"type": "Feature",
                          "geometry": round_geom(mapping(clipped), 5),
                          "properties": props})
    for (ilat0, ilon0) in sorted(grey_groups):
        lon0, lat0 = ilon0 / 40.0, ilat0 / 60.0
        clipped = land_clip(shapely_box(lon0, lat0, lon0 + 5 / 40.0,
                                         lat0 + 5 / 60.0))
        if clipped is None or clipped.is_empty:
            continue
        simp = clipped.simplify(0.002, preserve_topology=True)
        if not simp.is_empty:
            clipped = simp
        ofeatures.append({"type": "Feature",
                          "geometry": round_geom(mapping(clipped), 5),
                          "properties": {"count": 0, "gsi_count": 0}})
    oout = {"type": "FeatureCollection", "features": ofeatures}
    with open(os.path.join(HERE, "coverage-mesh-overview.geojson"),
              "w") as f:
        json.dump(oout, f, ensure_ascii=False, separators=(",", ":"))
    print(f"mesh overview: {len(ofeatures)} features")


if __name__ == "__main__":
    build_municipality()
    build_mesh()
    import subprocess, sys
    subprocess.run([sys.executable, "make_dashboard_geojson.py"],
                   check=False)
