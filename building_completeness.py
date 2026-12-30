# Building completeness pipeline v2 (numerator = OpenStreetMap, nightly).
# Municipality boundary polygons are generated once and cached in
# boundaries/<municipality code>.geojson; runs fetch all buildings in bbox tiles and
# assign each building to a municipality locally (point-in-polygon on the
# building centroid), and to a 2km mesh cell arithmetically.
# Denominator (GSI) is fixed: denominator_municipality.csv /
# denominator_mesh.csv in the work dir are merged when present.
import argparse, csv, json, math, os, time, urllib.request, urllib.parse

EP = "https://overpass.openacrossbase.net/api/interpreter"

def q(ql, tries=3):
    data = urllib.parse.urlencode({"data": ql}).encode()
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(EP, data=data, headers={"User-Agent": "building-completeness/2.0"})
            with urllib.request.urlopen(req, timeout=900) as r:
                d = json.load(r)
            if isinstance(d, dict) and d.get("remark"):
                raise RuntimeError("overpass remark: " + str(d["remark"]))
            return d
        except Exception as e:
            last = e
            print("retry", i, e, flush=True)
            time.sleep(15)
    raise RuntimeError(str(last))

def ring_area_m2(coords):
    if len(coords) < 4:
        return 0.0, None
    lat0 = sum(c[0] for c in coords) / len(coords)
    kx = 111320.0 * math.cos(math.radians(lat0))
    ky = 110540.0
    pts = [(c[1] * kx, c[0] * ky) for c in coords]
    a = 0.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]; x2, y2 = pts[i + 1]
        a += x1 * y2 - x2 * y1
    cx = sum(c[1] for c in coords) / len(coords)
    cy = sum(c[0] for c in coords) / len(coords)
    return abs(a) / 2.0, (cy, cx)

def stitch(segments):
    rings = []
    segs = [list(s) for s in segments if len(s) >= 2]
    while segs:
        ring = segs.pop(0)
        while (ring[0][0] != ring[-1][0] or ring[0][1] != ring[-1][1]):
            nxt = None
            for i, s in enumerate(segs):
                if s[0] == ring[-1]:
                    nxt = ring + s[1:]
                elif s[-1] == ring[-1]:
                    nxt = ring + list(reversed(s))[1:]
                elif s[-1] == ring[0]:
                    nxt = s[:-1] + ring
                elif s[0] == ring[0]:
                    nxt = list(reversed(s))[:-1] + ring
                if nxt is not None:
                    ring = nxt; segs.pop(i); break
            if nxt is None:
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append(ring)
    return rings

def rel_rings(members):
    outers, inners = [], []
    for m in members:
        if m.get("type") == "way" and "geometry" in m:
            seg = [(p["lat"], p["lon"]) for p in m["geometry"]]
            (inners if m.get("role") == "inner" else outers).append(seg)
    return stitch(outers), stitch(inners)

def rel_area_m2(members):
    outers, inners = rel_rings(members)
    total, center = 0.0, None
    for ring in outers:
        a, c = ring_area_m2(ring)
        total += a
        if c: center = c
    for ring in inners:
        a, _ = ring_area_m2(ring)
        total -= a
    return max(total, 0.0), center

def point_in_ring(lat, lon, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        yi, xi = ring[i]
        yj, xj = ring[j]
        if (yi > lat) != (yj > lat):
            xint = xi + (lat - yi) * (xj - xi) / (yj - yi)
            if lon < xint:
                inside = not inside
        j = i
    return inside

PREF_BY_CODE = {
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

MANUAL_CODES = {"米原市": "25214"}  # relation has no ref tag in OSM (checked 2026-12-29)
MANUAL_WARD_CODES = {"天竜区": "22140"}  # OSM wikidata tag points at the former Tenryu City;
# Hamamatsu City official: ward code 221406 since 2024-01-01

PREF_CODE_BY_NAME = {v: k for k, v in PREF_BY_CODE.items()}

# Boundary cache: one GeoJSON file per municipality code,
# boundaries/<code>.geojson (wards share the same directory; their
# features carry a "ward" property). No prefecture-named files.
def enrich_feature(f):
    props = f["properties"]
    code = props.get("code") or ""
    if "ward" in props:
        level, kind = 8, "ward"
    else:
        name = props.get("name", "")
        level = 7
        kind = ("city" if name.endswith("市") else
                "town" if name.endswith("町") else
                "village" if name.endswith("村") else
                "special_ward" if name.endswith("区") else "municipality")
    props.setdefault("prefecture_code", code[:2])
    props.setdefault("prefecture", PREF_BY_CODE.get(code[:2], ""))
    props.setdefault("type", kind)
    props.setdefault("admin_level", level)
    return f


def save_split(work, fc):
    bdir = os.path.join(work, "boundaries")
    os.makedirs(bdir, exist_ok=True)
    for f in fc["features"]:
        code = f["properties"].get("code")
        if code:
            one = {"type": "FeatureCollection",
                   "features": [enrich_feature(f)],
                   "metadata": {"source": "OpenStreetMap",
                                "license": "ODbL-1.0",
                                "attribution": "© OpenStreetMap contributors",
                                "generated": time.strftime("%Y-%m-%d")}}
            json.dump(one, open(os.path.join(bdir, code + ".geojson"), "w"), ensure_ascii=False)

def load_code_feature(work, code):
    path = os.path.join(work, "boundaries", code + ".geojson")
    if os.path.exists(path):
        return json.load(open(path))["features"][0]
    return None

def load_cached(work, pref_code2, wards=False):
    bdir = os.path.join(work, "boundaries")
    feats = []
    if os.path.isdir(bdir):
        for fn in sorted(os.listdir(bdir)):
            if fn[:2] == pref_code2 and fn.endswith(".geojson"):
                try:
                    f = json.load(open(os.path.join(bdir, fn)))["features"][0]
                except Exception:
                    continue
                if ("ward" in f["properties"]) == wards:
                    feats.append(f)
    return feats

def load_boundaries(work, prefecture, refresh=False):
    if not refresh:
        feats = load_cached(work, PREF_CODE_BY_NAME[prefecture])
        if feats:
            return {"type": "FeatureCollection", "features": feats}
    lst = q("[out:json][timeout:300];area[\"name\"=\"%s\"]->.pref;rel(area.pref)[\"boundary\"=\"administrative\"][\"admin_level\"=\"7\"];out geom;" % prefecture)
    feats = []
    for el in lst["elements"]:
        tags = el.get("tags") or {}
        name = tags.get("name")
        if not name:
            continue
        ref = tags.get("ref") or ""
        code = ref[:5] if len(ref) >= 5 else ""
        outers, _inners = rel_rings(el.get("members") or [])
        polys = []
        for ring in outers:
            polys.append([[[lon, lat] for lat, lon in ring]])
        if polys:
            props = {"name": name, "code": code, "osm_relation_id": el["id"]}
            if tags.get("wikidata"):
                props["wikidata"] = tags["wikidata"]
            feats.append({"type": "Feature",
                          "geometry": {"type": "MultiPolygon", "coordinates": polys},
                          "properties": props})
    fc = {"type": "FeatureCollection", "features": feats}
    save_split(work, fc)
    print("boundaries generated:", len(feats), flush=True)
    return fc

def wikidata_codes(qids):
    out = {}
    qids = [x for x in qids if x]
    for i in range(0, len(qids), 40):
        batch = qids[i:i + 40]
        url = "https://www.wikidata.org/w/api.php?action=wbgetentities&props=claims&format=json&ids=" + "|".join(batch)
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "building-completeness/2.0 (OSM building completeness survey)"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    d = json.load(r)
                for qid, ent in (d.get("entities") or {}).items():
                    claims = (ent.get("claims") or {}).get("P429", [])
                    if claims:
                        out[qid] = str(claims[0]["mainsnak"]["datavalue"]["value"])[:5]
                break
            except Exception as e:
                print("wikidata batch failed", attempt, e, flush=True)
                time.sleep(10 * (attempt + 1))
    return out

def load_wards(work, prefecture, city_fc, refresh=False):
    if not refresh:
        feats = load_cached(work, PREF_CODE_BY_NAME[prefecture], wards=True)
        if feats:
            return {"type": "FeatureCollection", "features": feats}
    cities = []
    for f in city_fc["features"]:
        rings = [[(c[1], c[0]) for c in poly[0]] for poly in f["geometry"]["coordinates"]]
        cities.append((f["properties"]["name"], rings))
    lst = q("[out:json][timeout:300];area[\"name\"=\"%s\"]->.pref;rel(area.pref)[\"boundary\"=\"administrative\"][\"admin_level\"=\"8\"];out geom;" % prefecture)
    codes = wikidata_codes([(el.get("tags") or {}).get("wikidata", "") for el in lst["elements"]])
    feats = []
    for el in lst["elements"]:
        tags = el.get("tags") or {}
        name = tags.get("name")
        if not name:
            continue
        outers, _inners = rel_rings(el.get("members") or [])
        if not outers:
            continue
        # parent city by containment of the first ring centroid
        ring0 = outers[0]
        clat = sum(p[0] for p in ring0) / len(ring0)
        clon = sum(p[1] for p in ring0) / len(ring0)
        city = ""
        for cname, crings in cities:
            if any(point_in_ring(clat, clon, r) for r in crings):
                city = cname
                break
        code = codes.get(tags.get("wikidata", ""), "")
        if not code and name in MANUAL_WARD_CODES:
            code = MANUAL_WARD_CODES[name]
        polys = [[[[lon, lat] for lat, lon in ring]] for ring in outers]
        wprops = {"name": (city + name) if city else name, "code": code,
                  "ward": name, "city": city, "osm_relation_id": el["id"]}
        if tags.get("wikidata"):
            wprops["wikidata"] = tags["wikidata"]
        feats.append({"type": "Feature",
                      "geometry": {"type": "MultiPolygon", "coordinates": polys},
                      "properties": wprops})
    fc = {"type": "FeatureCollection", "features": feats}
    save_split(work, fc)
    print("ward boundaries generated:", len(feats), "with code:", sum(1 for f in feats if f["properties"]["code"]), flush=True)
    return fc

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefecture", default=None)
    ap.add_argument("--code", default=None, help="municipality code, 5 digits (or 6 with check digit)")
    ap.add_argument("--work", default="/home/saka/osaka-buildings")
    ap.add_argument("--refresh-boundaries", action="store_true")
    args = ap.parse_args()
    work = args.work
    code5 = None
    if args.code:
        c = args.code.strip()
        if len(c) == 6:
            c = c[:5]
        if len(c) != 5 or not c.isdigit():
            print("invalid code:", args.code)
            return
        code5 = c
        pref_from_code = PREF_BY_CODE.get(c[:2])
        if args.prefecture is None:
            args.prefecture = pref_from_code
        elif pref_from_code and args.prefecture != pref_from_code:
            print("code/prefecture mismatch:", c, args.prefecture)
            return
    if args.prefecture is None:
        args.prefecture = "大阪府"
    day = time.strftime("%Y-%m-%d")
    outdir = os.path.join(work, "output", day)
    if code5:
        outdir = os.path.join(outdir, code5)
    os.makedirs(outdir, exist_ok=True)
    print("run", day, "prefecture", args.prefecture, "code", code5, flush=True)

    fc = None
    if code5 and not args.refresh_boundaries:
        one = load_code_feature(work, code5)
        if one:
            fc = {"type": "FeatureCollection", "features": [one]}
            print("target (cached):", one["properties"]["name"], flush=True)
    if fc is None:
        fc = load_boundaries(work, args.prefecture, args.refresh_boundaries)
        changed = False
        for f in fc["features"]:
            if not f["properties"].get("code") and f["properties"].get("name") in MANUAL_CODES:
                f["properties"]["code"] = MANUAL_CODES[f["properties"]["name"]]
                changed = True
        if code5 and any(not f["properties"].get("code") for f in fc["features"]):
            lst = q("[out:json][timeout:120];area[\"name\"=\"%s\"]->.pref;rel(area.pref)[\"boundary\"=\"administrative\"][\"admin_level\"=\"7\"];out tags;" % args.prefecture)
            by_name = {}
            for el in lst["elements"]:
                t = el.get("tags") or {}
                if t.get("name") and t.get("ref"):
                    by_name[t["name"]] = t["ref"][:5]
            for f in fc["features"]:
                if not f["properties"].get("code"):
                    f["properties"]["code"] = by_name.get(f["properties"]["name"], "")
            changed = True
            print("codes backfilled", flush=True)
        if changed:
            save_split(work, fc)
        if code5:
            hit = [f for f in fc["features"] if f["properties"].get("code") == code5]
            if not hit:
                wfc = load_wards(work, args.prefecture, fc, args.refresh_boundaries)
                hit = [f for f in wfc["features"] if f["properties"].get("code") == code5]
            if not hit:
                print("municipality not found for code", code5)
                return
            fc = {"type": "FeatureCollection", "features": hit}
            print("target:", hit[0]["properties"]["name"], flush=True)
    munis = []
    all_pts = []
    for f in fc["features"]:
        rings = []
        bbox = [90.0, 180.0, -90.0, -180.0]
        for poly in f["geometry"]["coordinates"]:
            ring = [(c[1], c[0]) for c in poly[0]]
            rings.append(ring)
            for lat, lon in ring:
                bbox[0] = min(bbox[0], lat); bbox[1] = min(bbox[1], lon)
                bbox[2] = max(bbox[2], lat); bbox[3] = max(bbox[3], lon)
                all_pts.append((lat, lon))
        munis.append({"name": f["properties"]["name"], "code": f["properties"].get("code", ""),
                      "rings": rings, "bbox": bbox,
                      "buildings": 0, "area_m2": 0.0, "area_counted": 0, "mesh": {}})
    print("municipalities:", len(munis), flush=True)
    lat_min = min(p[0] for p in all_pts) - 0.01; lat_max = max(p[0] for p in all_pts) + 0.01
    lon_min = min(p[1] for p in all_pts) - 0.01; lon_max = max(p[1] for p in all_pts) + 0.01

    def assign(lat, lon):
        for m in munis:
            b = m["bbox"]
            if b[0] <= lat <= b[2] and b[1] <= lon <= b[3]:
                for ring in m["rings"]:
                    if point_in_ring(lat, lon, ring):
                        return m
        return None

    mesh = {}
    seen = set()
    unassigned = 0
    step = 0.2
    tiles = []
    la = lat_min
    while la < lat_max:
        lo = lon_min
        while lo < lon_max:
            tiles.append((la, lo, min(la + step, lat_max), min(lo + step, lon_max)))
            lo += step
        la += step
    print("tiles:", len(tiles), flush=True)
    for ti, (s, w_, n, e) in enumerate(tiles):
        bb = "%f,%f,%f,%f" % (s, w_, n, e)
        rw = q("[out:json][timeout:600];way(%s)[\"building\"][\"building\"!~\"^no$\"];out geom;" % bb)
        for el in rw["elements"]:
            key = ("w", el["id"])
            if key in seen:
                continue
            seen.add(key)
            g = [(p["lat"], p["lon"]) for p in (el.get("geometry") or [])]
            if len(g) >= 4 and g[0] == g[-1]:
                a, c = ring_area_m2(g)
            elif g:
                lat_c = sum(p[0] for p in g) / len(g); lon_c = sum(p[1] for p in g) / len(g)
                a, c = 0.0, (lat_c, lon_c)
            else:
                continue
            m = assign(c[0], c[1])
            if m is None:
                unassigned += 1
                continue
            m["buildings"] += 1
            if a > 0:
                m["area_m2"] += a; m["area_counted"] += 1
                cell = (math.floor(c[0] * 60), math.floor(c[1] * 40))
                v = mesh.setdefault(cell, [0, 0.0]); v[0] += 1; v[1] += a
                vm = m["mesh"].setdefault(cell, [0, 0.0]); vm[0] += 1; vm[1] += a
        rr = q("[out:json][timeout:600];rel(%s)[\"building\"][\"building\"!~\"^no$\"];out geom;" % bb)
        for el in rr["elements"]:
            key = ("r", el["id"])
            if key in seen:
                continue
            seen.add(key)
            a, c = rel_area_m2(el.get("members") or [])
            if c is None:
                continue
            m = assign(c[0], c[1])
            if m is None:
                unassigned += 1
                continue
            m["buildings"] += 1
            if a > 0:
                m["area_m2"] += a; m["area_counted"] += 1
                cell = (math.floor(c[0] * 60), math.floor(c[1] * 40))
                v = mesh.setdefault(cell, [0, 0.0]); v[0] += 1; v[1] += a
                vm = m["mesh"].setdefault(cell, [0, 0.0]); vm[0] += 1; vm[1] += a
        print("tile", ti + 1, "/", len(tiles), "seen", len(seen), flush=True)
    print("unassigned:", unassigned, flush=True)

    results = sorted(({"name": m["name"], "buildings": m["buildings"],
                       "area_m2": round(m["area_m2"], 1), "area_counted": m["area_counted"]} for m in munis),
                     key=lambda x: -x["buildings"])
    json.dump(results, open(os.path.join(outdir, "municipalities.json"), "w"), ensure_ascii=False, indent=1)

    bycode_dir = os.path.join(work, "by-code")
    os.makedirs(bycode_dir, exist_ok=True)
    for m in munis:
        if not m["code"]:
            continue
        rec = {"code": m["code"], "name": m["name"], "osm_count": m["buildings"],
               "osm_area_m2": round(m["area_m2"], 1), "updated": day,
               "mesh": {("%d,%d" % k): [v[0], round(v[1], 1)] for k, v in sorted(m["mesh"].items())}}
        json.dump(rec, open(os.path.join(bycode_dir, m["code"] + ".json"), "w"), ensure_ascii=False)
    print("by-code files written:", sum(1 for m in munis if m["code"]), flush=True)

    denom_muni = {}
    p = os.path.join(work, "denominator_municipality.csv")
    if os.path.exists(p):
        for row in csv.DictReader(open(p)):
            denom_muni[row["name"]] = (int(row["count"]), float(row["area_m2"]))
    with open(os.path.join(outdir, "municipalities.csv"), "w", newline="") as f:
        wcsv = csv.writer(f)
        wcsv.writerow(["name", "osm_count", "osm_area_m2", "gsi_count", "gsi_area_m2", "rate_count", "rate_area"])
        for m in results:
            g = denom_muni.get(m["name"])
            if g:
                rc = round(m["buildings"] / g[0] * 100, 1) if g[0] else ""
                ra = round(m["area_m2"] / g[1] * 100, 1) if g[1] else ""
                wcsv.writerow([m["name"], m["buildings"], m["area_m2"], g[0], g[1], rc, ra])
            else:
                wcsv.writerow([m["name"], m["buildings"], m["area_m2"], "", "", "", ""])

    denom_mesh = {}
    p = os.path.join(work, "denominator_mesh.csv")
    if os.path.exists(p):
        for row in csv.DictReader(open(p)):
            denom_mesh[(int(row["ilat"]), int(row["ilon"]))] = (int(row["count"]), float(row["area_m2"]))
    feats = []
    for (ilat, ilon), (cnt, a) in sorted(mesh.items()):
        lon0, lat0 = ilon / 40.0, ilat / 60.0
        lon1, lat1 = (ilon + 1) / 40.0, (ilat + 1) / 60.0
        props = {"count": cnt, "area_m2": round(a, 1)}
        g = denom_mesh.get((ilat, ilon))
        if g:
            props["gsi_count"] = g[0]
            props["gsi_area_m2"] = g[1]
            props["rate_count"] = round(cnt / g[0] * 100, 1) if g[0] else None
            props["rate_area"] = round(a / g[1] * 100, 1) if g[1] else None
        feats.append({"type": "Feature",
                      "geometry": {"type": "Polygon", "coordinates": [[[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]]},
                      "properties": props})
    json.dump({"type": "FeatureCollection", "features": feats}, open(os.path.join(outdir, "mesh.geojson"), "w"))
    latest = os.path.join(work, "output", "latest")
    try:
        if os.path.islink(latest) or os.path.exists(latest):
            os.remove(latest)
        os.symlink(day, latest)
    except OSError as e:
        print("latest link:", e, flush=True)
    print("DONE", outdir, "mesh cells", len(feats), flush=True)

if __name__ == "__main__":
    main()
