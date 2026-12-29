# Generate codes.json: the rotation target list.
# Municipalities (admin_level=7) come from OSM relation ref tags;
# designated-city parent codes are excluded (their wards are the targets).
# Wards (admin_level=8) get their code from Wikidata P429 via the wikidata tag.
import json, os, time, urllib.request, urllib.parse

EP = "https://overpass.openacrossbase.net/api/interpreter"
HERE = os.path.dirname(os.path.abspath(__file__))

DESIGNATED_CITIES = {
    "01100", "04100", "11100", "12100", "14100", "14130", "14150",
    "15100", "22100", "22130", "23100", "26100", "27100", "27140",
    "28100", "33100", "34100", "40100", "40130", "43100",
}
MANUAL = {"25214": "米原市"}  # no ref tag on the OSM relation
MANUAL_WARDS = {"22140": "天竜区"}  # OSM wikidata tag points at the former Tenryu City;
# Hamamatsu City official: ward code 221406 since 2024-01-01


def q(ql):
    data = urllib.parse.urlencode({"data": ql}).encode()
    req = urllib.request.Request(EP, data=data, headers={"User-Agent": "building-completeness/2.0"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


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


def main():
    targets = {}
    d = q('[out:json][timeout:300];area["ISO3166-1"="JP"]["admin_level"="2"]->.jp;'
          'rel(area.jp)["boundary"="administrative"]["admin_level"="7"];out tags;')
    for el in d["elements"]:
        t = el.get("tags") or {}
        ref = (t.get("ref") or "")[:5]
        if ref and t.get("name"):
            targets[ref] = {"code": ref, "name": t["name"], "type": "municipality"}
    for code, name in MANUAL.items():
        targets.setdefault(code, {"code": code, "name": name, "type": "municipality"})
    n_muni = len(targets)
    for c in DESIGNATED_CITIES:
        targets.pop(c, None)

    d = q('[out:json][timeout:300];area["ISO3166-1"="JP"]["admin_level"="2"]->.jp;'
          'rel(area.jp)["boundary"="administrative"]["admin_level"="8"];out tags;')
    codes = wikidata_codes([(el.get("tags") or {}).get("wikidata", "") for el in d["elements"]])
    n_ward = 0
    missing = []
    for el in d["elements"]:
        t = el.get("tags") or {}
        code = codes.get(t.get("wikidata", ""), "")
        if code:
            targets[code] = {"code": code, "name": t.get("name", ""), "type": "ward"}
            n_ward += 1
        else:
            missing.append(t.get("name", "?"))
    for code, name in MANUAL_WARDS.items():
        targets.setdefault(code, {"code": code, "name": name, "type": "ward"})
    lst = [targets[k] for k in sorted(targets)]
    json.dump(lst, open(os.path.join(HERE, "codes.json"), "w"), ensure_ascii=False, indent=1)
    print("municipalities (incl. designated cities):", n_muni)
    print("wards with code:", n_ward, "wards missing code:", len(missing), missing[:10])
    print("rotation targets:", len(lst))


if __name__ == "__main__":
    main()
