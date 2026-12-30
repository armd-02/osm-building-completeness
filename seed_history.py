# One-shot seeder: create history CSVs from the current by-code/fgd-by-code
# values. Municipalities, prefectures (grouped by the first two code digits)
# and the nation-wide total (pref-00.csv) are seeded. Existing files are
# skipped. Not run automatically; invoke manually with:
#   python3 seed_history.py
import csv, json, os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY = os.path.join(HERE, "history")
HEADER = ["集計日時", "OSM建物数", "OSM面積数", "基盤地図建物数", "基盤地図面積"]


def load_json(path):
    with open(path) as f:
        return json.load(f)


def write_row(path, row):
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(HEADER)
        w.writerow(row)


def main():
    os.makedirs(HISTORY, exist_ok=True)
    now = datetime.now().astimezone().isoformat(timespec="seconds")

    created = 0
    skipped = 0
    # Per-municipality: use the by-code updated date as the aggregation time.
    per_pref = {}
    nat = {"osm_count": 0, "osm_area_m2": 0.0, "fgd_count": 0, "fgd_area_m2": 0.0}
    for name in sorted(os.listdir(os.path.join(HERE, "by-code"))):
        if not name.endswith(".json"):
            continue
        code = name[:-5]
        data = load_json(os.path.join(HERE, "by-code", name))
        fgd = {}
        fgd_path = os.path.join(HERE, "fgd-by-code", code + ".json")
        if os.path.exists(fgd_path):
            fgd = load_json(fgd_path)
        has_fgd = "fgd_count" in fgd or "fgd_area_m2" in fgd

        path = os.path.join(HISTORY, code + ".csv")
        if os.path.exists(path):
            skipped += 1
        else:
            write_row(path, [
                str(data.get("updated", "")) + "T00:00:00+09:00",
                data.get("osm_count", ""),
                data.get("osm_area_m2", ""),
                fgd.get("fgd_count", "") if has_fgd else "",
                fgd.get("fgd_area_m2", "") if has_fgd else "",
            ])
            created += 1

        p = per_pref.setdefault(code[:2],
                                {"osm_count": 0, "osm_area_m2": 0.0,
                                 "fgd_count": 0, "fgd_area_m2": 0.0,
                                 "has_fgd": False})
        p["osm_count"] += data.get("osm_count", 0) or 0
        p["osm_area_m2"] += data.get("osm_area_m2", 0) or 0
        if has_fgd:
            p["has_fgd"] = True
            p["fgd_count"] += fgd.get("fgd_count", 0) or 0
            p["fgd_area_m2"] += fgd.get("fgd_area_m2", 0) or 0
        nat["osm_count"] += data.get("osm_count", 0) or 0
        nat["osm_area_m2"] += data.get("osm_area_m2", 0) or 0
        if has_fgd:
            nat["fgd_count"] += fgd.get("fgd_count", 0) or 0
            nat["fgd_area_m2"] += fgd.get("fgd_area_m2", 0) or 0

    # Per-prefecture totals.
    for pref in sorted(per_pref):
        path = os.path.join(HISTORY, "pref-%s.csv" % pref)
        if os.path.exists(path):
            skipped += 1
            continue
        p = per_pref[pref]
        write_row(path, [
            now,
            p["osm_count"],
            round(p["osm_area_m2"], 1),
            p["fgd_count"] if p["has_fgd"] else "",
            round(p["fgd_area_m2"], 1) if p["has_fgd"] else "",
        ])
        created += 1

    # Nation-wide total.
    path = os.path.join(HISTORY, "pref-00.csv")
    if os.path.exists(path):
        skipped += 1
    else:
        write_row(path, [
            now,
            nat["osm_count"],
            round(nat["osm_area_m2"], 1),
            nat["fgd_count"],
            round(nat["fgd_area_m2"], 1),
        ])
        created += 1

    print("created: %d files, skipped: %d files" % (created, skipped))


if __name__ == "__main__":
    main()