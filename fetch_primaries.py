"""Fetch prefecture (admin_level=4) polygons from the project Overpass,
then derive (a) the list of primary meshes covering Japan and
(b) per-prefecture secondary mesh lists for FGD downloads.

Outputs (repo root):
  primaries.json            {"codes": ["3036", ...]}  (sorted)
  mesh-lists/<pref>.txt     comma-separated secondary mesh codes
  mesh-lists/pref-polys/<pref>.geojson  cached prefecture polygons
"""
import json, time, urllib.request
from pathlib import Path
from shapely.geometry import LineString, mapping, shape
from shapely.ops import polygonize, unary_union

ROOT = Path(__file__).resolve().parent
EP = "https://overpass.openacrossbase.net/api/interpreter"
PREFS = {
    "01": "北海道", "02": "青森県", "03": "岩手県", "04": "宮城県", "05": "秋田県",
    "06": "山形県", "07": "福島県", "08": "茨城県", "09": "栃木県", "10": "群馬県",
    "11": "埼玉県", "12": "千葉県", "13": "東京都", "14": "神奈川県", "15": "新潟県",
    "16": "富山県", "17": "石川県", "18": "福井県", "19": "山梨県", "20": "長野県",
    "21": "岐阜県", "22": "静岡県", "23": "愛知県", "24": "三重県", "25": "滋賀県",
    "26": "京都府", "27": "大阪府", "28": "兵庫県", "29": "奈良県", "30": "和歌山県",
    "31": "鳥取県", "32": "島根県", "33": "岡山県", "34": "広島県", "35": "山口県",
    "36": "徳島県", "37": "香川県", "38": "愛媛県", "39": "高知県", "40": "福岡県",
    "41": "佐賀県", "42": "長崎県", "43": "熊本県", "44": "大分県", "45": "宮崎県",
    "46": "鹿児島県", "47": "沖縄県",
}

def query(name):
    q = f'[out:json][timeout:300];rel["boundary"="administrative"]["admin_level"="4"]["name"="{name}"];out geom;'
    req = urllib.request.Request(EP, data=("data=" + urllib.parse.quote(q)).encode(),
                                 headers={"User-Agent": "osm-building-completeness/1.0"})
    with urllib.request.urlopen(req, timeout=330) as r:
        return json.load(r)

def relation_polygon(rel):
    lines = []
    for m in rel.get("members", []):
        if m.get("type") == "way" and m.get("role") in ("outer", "") and m.get("geometry"):
            pts = [(p["lon"], p["lat"]) for p in m["geometry"]]
            if len(pts) >= 2:
                lines.append(LineString(pts))
    if not lines:
        return None
    polys = list(polygonize(unary_union(lines)))
    if not polys:
        return None
    return unary_union(polys)

def mesh_rect(latc, lonc, i=None, j=None):
    from shapely.geometry import box
    lat0 = latc * (2 / 3); lon0 = lonc + 100
    if i is None:
        return box(lon0, lat0, lon0 + 1, lat0 + 2 / 3)
    return box(lon0 + j / 8, lat0 + i / 12, lon0 + (j + 1) / 8, lat0 + (i + 1) / 12)

def main():
    import urllib.parse
    outdir = ROOT / "mesh-lists" / "pref-polys"
    outdir.mkdir(parents=True, exist_ok=True)
    primaries = set()
    for pref, name in PREFS.items():
        cache = outdir / f"{pref}.geojson"
        if cache.exists():
            area = shape(json.loads(cache.read_text(encoding="utf-8"))["geometry"])
        else:
            data = query(name)
            rels = [e for e in data.get("elements", []) if e.get("type") == "relation"]
            if not rels:
                print(pref, name, "NO RELATION", flush=True); continue
            area = relation_polygon(rels[0])
            if area is None:
                print(pref, name, "NO POLYGON", flush=True); continue
            cache.write_text(json.dumps({"type": "Feature", "geometry": mapping(area)},
                                        ensure_ascii=False), encoding="utf-8")
            time.sleep(2)
        minlon, minlat, maxlon, maxlat = area.bounds
        codes = []
        for latc in range(int(minlat * 1.5), int(maxlat * 1.5) + 1):
            for lonc in range(int(minlon - 100), int(maxlon - 100) + 1):
                if not mesh_rect(latc, lonc).intersects(area):
                    continue
                primaries.add(f"{latc:02d}{lonc:02d}")
                for i in range(8):
                    for j in range(8):
                        if mesh_rect(latc, lonc, i, j).intersects(area):
                            codes.append(f"{latc:02d}{lonc:02d}{i}{j}")
        (ROOT / "mesh-lists" / f"{pref}.txt").write_text(
            ",".join(sorted(codes)) + "\n", encoding="utf-8")
        print(pref, name, "meshes:", len(codes), flush=True)
    (ROOT / "primaries.json").write_text(
        json.dumps({"codes": sorted(primaries)}, ensure_ascii=False) + "\n", encoding="utf-8")
    print("primary meshes:", len(primaries), flush=True)

if __name__ == "__main__":
    main()
