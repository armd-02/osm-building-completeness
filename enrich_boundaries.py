#!/usr/bin/env python3
"""Enrich boundaries/<code>.geojson with generic-use metadata.

Adds to each feature's properties:
  prefecture_code, prefecture, type (city/town/village/ward/special_ward),
  admin_level, osm_relation_id, wikidata (when resolvable)
and a collection-level "metadata" member:
  {source, license, attribution, generated (file mtime date)}.

Relation ids / wikidata are resolved with one Overpass query per
prefecture (admin_level 7 and 8). Idempotent: safe to re-run.
"""
import glob
import json
import os
import time
from datetime import datetime

import building_completeness as bc

HERE = os.path.dirname(os.path.abspath(__file__))
BDIR = os.path.join(HERE, "boundaries")


def kind_of(props):
    if "ward" in props:
        return 8, "ward"
    name = props.get("name", "")
    if name.endswith("市"):
        return 7, "city"
    if name.endswith("町"):
        return 7, "town"
    if name.endswith("村"):
        return 7, "village"
    if name.endswith("区"):
        return 7, "special_ward"
    return 7, "municipality"


def relation_maps():
    """code -> (relation_id, wikidata) for admin_level 7 and 8."""
    by_code = {}
    for pref_name, pref_code in bc.PREF_CODE_BY_NAME.items():
        for level in (7, 8):
            ql = ('[out:json][timeout:300];area["name"="%s"]->.pref;'
                  'rel(area.pref)["boundary"="administrative"]'
                  '["admin_level"="%d"];out tags;') % (pref_name, level)
            try:
                lst = bc.q(ql)
            except Exception as e:
                print(f"{pref_name} level {level}: query failed: {e}",
                      flush=True)
                continue
            els = lst.get("elements", [])
            # ward codes come from wikidata P429, as in load_wards
            wd_codes = {}
            if level == 8:
                wd_codes = bc.wikidata_codes(
                    [(el.get("tags") or {}).get("wikidata", "") for el in els])
            for el in els:
                tags = el.get("tags") or {}
                code = ""
                ref = tags.get("ref") or ""
                if len(ref) >= 5:
                    code = ref[:5]
                elif level == 8:
                    code = wd_codes.get(tags.get("wikidata", ""), "")
                    if not code and tags.get("name") in bc.MANUAL_WARD_CODES:
                        code = bc.MANUAL_WARD_CODES[tags["name"]]
                if not code and tags.get("name") in bc.MANUAL_CODES:
                    code = bc.MANUAL_CODES[tags["name"]]
                if code:
                    by_code[code] = (el["id"], tags.get("wikidata"))
            print(f"{pref_name} level {level}: {len(els)} relations",
                  flush=True)
    return by_code


def main():
    by_code = relation_maps()
    print(f"relation map: {len(by_code)} codes", flush=True)
    n = n_rel = 0
    for path in sorted(glob.glob(os.path.join(BDIR, "*.geojson"))):
        d = json.load(open(path))
        feat = d["features"][0]
        props = feat["properties"]
        code = props.get("code", "")
        level, kind = kind_of(props)
        props["prefecture_code"] = code[:2]
        props["prefecture"] = bc.PREF_BY_CODE.get(code[:2], "")
        props["type"] = kind
        props["admin_level"] = level
        rel = by_code.get(code)
        if rel:
            props["osm_relation_id"] = rel[0]
            if rel[1]:
                props["wikidata"] = rel[1]
            n_rel += 1
        feat["properties"] = props
        d["metadata"] = {
            "source": "OpenStreetMap",
            "license": "ODbL-1.0",
            "attribution": "© OpenStreetMap contributors",
            "generated": datetime.fromtimestamp(
                os.path.getmtime(path)).strftime("%Y-%m-%d"),
        }
        json.dump(d, open(path, "w"), ensure_ascii=False)
        n += 1
    print(f"enriched {n} files, {n_rel} with relation id")


if __name__ == "__main__":
    main()
