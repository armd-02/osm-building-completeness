"""Regenerate primaries.json and mesh-lists with a land filter.

A mesh is kept only if it contains actual land (OSM coastline-derived
land polygons, osmdata.openstreetmap.de), not just prefecture sea area.
Per-prefecture lists additionally require intersecting the prefecture.

Inputs : work-land/land-polygons-complete-4326.zip (shapefile inside)
         mesh-lists/pref-polys/<pref>.geojson (cached prefecture polygons)
Outputs: primaries.json, mesh-lists/<pref>.txt (overwritten)
Prints before/after counts.
"""
import json, zipfile
from pathlib import Path
import shapefile
from shapely.geometry import shape, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent
JAPAN = box(122.0, 20.0, 154.0, 50.0)

def load_land():
    zpath = ROOT / "work-land" / "land-polygons-complete-4326.zip"
    polys = []
    with zipfile.ZipFile(zpath) as z:
        shp = [n for n in z.namelist() if n.endswith(".shp")][0]
        base = shp[:-4]
        r = shapefile.Reader(
            shp=z.open(base + ".shp"), shx=z.open(base + ".shx"),
            dbf=z.open(base + ".dbf"))
        for sr in r.iterShapeRecords():
            x0, y0, x1, y1 = sr.shape.bbox
            if x1 < 122.0 or x0 > 154.0 or y1 < 20.0 or y0 > 50.0:
                continue
            g = shape(sr.shape.__geo_interface__)
            if g.intersects(JAPAN):
                polys.append(g)
    print("land parts:", len(polys), flush=True)
    return unary_union(polys)

def mesh_rect(latc, lonc, i=None, j=None):
    lat0 = latc * (2 / 3); lon0 = lonc + 100
    if i is None:
        return box(lon0, lat0, lon0 + 1, lat0 + 2 / 3)
    return box(lon0 + j / 8, lat0 + i / 12, lon0 + (j + 1) / 8, lat0 + (i + 1) / 12)

def main():
    land = load_land()
    (ROOT / "work-land" / "land-japan.geojson").write_text(
        json.dumps({"type": "Feature", "geometry": land.__geo_interface__},
                   ensure_ascii=False), encoding="utf-8")
    primaries = set()
    total_before = total_after = 0
    for pref_path in sorted((ROOT / "mesh-lists").glob("[0-9][0-9].txt")):
        pref = pref_path.stem
        before = pref_path.read_text(encoding="utf-8").strip().split(",")
        total_before += len(before)
        poly_path = ROOT / "mesh-lists" / "pref-polys" / f"{pref}.geojson"
        area = shape(json.loads(poly_path.read_text(encoding="utf-8"))["geometry"])
        kept = []
        for code in before:
            latc, lonc = int(code[:2]), int(code[2:4])
            i, j = int(code[4]), int(code[5])
            rect = mesh_rect(latc, lonc, i, j)
            if rect.intersects(land) and rect.intersects(area):
                kept.append(code)
        total_after += len(kept)
        pref_path.write_text(",".join(kept) + "\n", encoding="utf-8")
        print(pref, len(before), "->", len(kept), flush=True)
    # primaries: any land at all
    old = json.loads((ROOT / "primaries.json").read_text(encoding="utf-8"))["codes"]
    for code in old:
        if mesh_rect(int(code[:2]), int(code[2:4])).intersects(land):
            primaries.add(code)
    (ROOT / "primaries.json").write_text(
        json.dumps({"codes": sorted(primaries)}, ensure_ascii=False) + "\n", encoding="utf-8")
    print("secondary total:", total_before, "->", total_after, flush=True)
    print("primaries:", len(old), "->", len(primaries), flush=True)

if __name__ == "__main__":
    main()
