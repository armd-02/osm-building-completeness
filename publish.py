# Daily publish: rebuild index.json from by-code/*.json, commit and push
# when anything changed. Uses the desktop ssh-agent recorded in
# ~/.ssh/agent-env for the git SSH remote.
import glob, json, os, re, subprocess, time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY = os.path.join(HERE, "history")
HISTORY_HEADER = ["集計日時", "OSM建物数", "OSM面積数", "基盤地図建物数", "基盤地図面積"]


def run(cmd, env=None):
    return subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, env=env)


def main():
    items = []
    for p in sorted(glob.glob(os.path.join(HERE, "by-code", "*.json"))):
        try:
            items.append(json.load(open(p)))
        except Exception as e:
            print("skip unreadable", p, e)
    fgd = {}
    for p in glob.glob(os.path.join(HERE, "fgd-by-code", "*.json")):
        try:
            d = json.load(open(p))
            fgd[d["code"]] = d
        except Exception:
            pass

    def merged(i):
        item = {"code": i["code"], "name": i["name"],
                "osm_count": i["osm_count"], "osm_area_m2": i["osm_area_m2"],
                "updated": i["updated"]}
        g = fgd.get(i["code"])
        if g and g.get("fgd_count"):
            item["gsi_count"] = g["fgd_count"]
            item["gsi_area_m2"] = g["fgd_area_m2"]
            item["rate_count"] = round(i["osm_count"] / g["fgd_count"] * 100, 1)
            item["rate_area"] = (round(i["osm_area_m2"] / g["fgd_area_m2"] * 100, 1)
                                 if g.get("fgd_area_m2") else None)
        return item

    index = {"generated": time.strftime("%Y-%m-%d"),
             "count": len(items),
             "items": [merged(i) for i in items]}
    json.dump(index, open(os.path.join(HERE, "index.json"), "w"), ensure_ascii=False, indent=1)

    # Append per-prefecture (and nation-wide) totals to history CSVs.
    # Never let a failure here stop the publish itself.
    try:
        append_pref_history(index["items"])
    except Exception as e:
        print("warning: history append failed:", e)

    # Daily snapshot of per-municipality values (for the dashboard's
    # date picker). Never let a failure here stop the publish itself.
    try:
        write_snapshot(time.strftime("%Y-%m-%d"))
    except Exception as e:
        print("warning: snapshot write failed:", e)

    # Per-municipality deltas for the history page's movers list.
    try:
        write_changes(index["items"])
    except Exception as e:
        print("warning: changes write failed:", e)

    env = dict(os.environ)
    agent_env = os.path.expanduser("~/.ssh/agent-env")
    if os.path.exists(agent_env):
        m = re.search(r"SSH_AUTH_SOCK=([^;\s]+)", open(agent_env).read())
        if m:
            env["SSH_AUTH_SOCK"] = m.group(1)
    run(["git", "add", "by-code", "history", "index.json"])
    diff = run(["git", "diff", "--cached", "--quiet"])
    if diff.returncode == 0:
        print("no changes to publish")
        return
    msg = "data: update %s (%d municipalities)" % (time.strftime("%Y-%m-%d"), len(items))
    c = run(["git", "commit", "-m", msg])
    print(c.stdout.strip(), c.stderr.strip())
    p = run(["git", "push", "origin", "main"], env=env)
    print("push rc=%d" % p.returncode, p.stderr.strip()[-300:])


def _csv_last_row(path):
    """Return the last non-empty row of a CSV file as a list of strings."""
    rows = []
    with open(path, newline="") as f:
        for line in f:
            if line.strip():
                rows.append(line.rstrip("\n").rstrip("\r"))
    if not rows:
        return None
    return rows[-1].split(",")


def _append_csv_row(path, row):
    """Append a row; write the header first if the file is new/empty.

    Skip if the last row already has today's date (same-day guard).
    """
    today = time.strftime("%Y-%m-%d")
    if os.path.exists(path):
        last = _csv_last_row(path)
        if last and last[0][:10] == today:
            return
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        if new:
            f.write(",".join(HISTORY_HEADER) + "\n")
        f.write(",".join(str(v) for v in row) + "\n")


def append_pref_history(items):
    """Aggregate merged index items per prefecture and append to history CSVs.

    Only prefectures that already have a history/pref-<2digit>.csv are
    updated; pref-00.csv holds the nation-wide total.
    """
    os.makedirs(HISTORY, exist_ok=True)
    now = datetime.now().astimezone().isoformat(timespec="seconds")

    per_pref = {}
    nat = {"osm_count": 0, "osm_area_m2": 0.0, "gsi_count": 0, "gsi_area_m2": 0.0}
    for it in items:
        pref = str(it["code"])[:2]
        p = per_pref.setdefault(pref, {"osm_count": 0, "osm_area_m2": 0.0,
                                       "gsi_count": 0, "gsi_area_m2": 0.0,
                                       "has_gsi": False})
        p["osm_count"] += it.get("osm_count", 0) or 0
        p["osm_area_m2"] += it.get("osm_area_m2", 0) or 0
        if it.get("gsi_count"):
            p["has_gsi"] = True
            p["gsi_count"] += it["gsi_count"]
            p["gsi_area_m2"] += it.get("gsi_area_m2", 0) or 0
        nat["osm_count"] += it.get("osm_count", 0) or 0
        nat["osm_area_m2"] += it.get("osm_area_m2", 0) or 0
        if it.get("gsi_count"):
            nat["gsi_count"] += it["gsi_count"]
            nat["gsi_area_m2"] += it.get("gsi_area_m2", 0) or 0

    for pref in sorted(per_pref):
        path = os.path.join(HISTORY, "pref-%s.csv" % pref)
        if not os.path.exists(path):
            continue  # only update prefectures that already have a file
        p = per_pref[pref]
        _append_csv_row(path, [
            now,
            p["osm_count"],
            round(p["osm_area_m2"], 1),
            p["gsi_count"] if p["has_gsi"] else "",
            round(p["gsi_area_m2"], 1) if p["has_gsi"] else "",
        ])

    # Nation-wide total.
    _append_csv_row(os.path.join(HISTORY, "pref-00.csv"), [
        now,
        nat["osm_count"],
        round(nat["osm_area_m2"], 1),
        nat["gsi_count"],
        round(nat["gsi_area_m2"], 1),
    ])


def write_snapshot(date_str):
    """Write history/snap-<date>.json: for each municipality CSV (5-digit
    code files in history/), the latest row dated on or before date_str.

    Output format: {"date": "YYYY-MM-DD",
                    "items": {"45205": [osm, osm_area, gsi, gsi_area], ...}}
    Municipalities with no row on or before date_str are omitted.
    """
    items = {}
    pattern = os.path.join(HISTORY, "[0-9][0-9][0-9][0-9][0-9].csv")
    for path in sorted(glob.glob(pattern)):
        code = os.path.basename(path)[:5]
        best = None
        with open(path, newline="") as f:
            for line in f:
                if not line.strip():
                    continue
                row = line.rstrip("\r\n").split(",")
                if not row or not row[0][:1].isdigit():
                    continue  # skip header / blank lines
                if row[0][:10] > date_str:
                    continue
                if best is None or row[0] > best[0]:
                    best = row
        if best is None:
            continue
        items[code] = [int(best[1]), round(float(best[2]), 1),
                       int(best[3]), round(float(best[4]), 1)]
    out = os.path.join(HISTORY, "snap-%s.json" % date_str)
    json.dump({"date": date_str, "items": items}, open(out, "w"),
              ensure_ascii=False)
    print("snapshot %s: %d municipalities" % (out, len(items)))
    return out, len(items)


def write_changes(items):
    """Write history/changes.json: for each municipality, the delta
    between its two most recent history rows (non-zero deltas only),
    sorted by delta descending. The history page renders this as
    the top-movers list."""
    names = {it["code"]: it["name"] for it in items}
    changes = []
    for path in glob.glob(os.path.join(HISTORY, "*.csv")):
        base = os.path.basename(path)
        if not re.fullmatch(r"\d{5}\.csv", base):
            continue
        code = base[:5]
        rows = []
        with open(path, newline="") as f:
            for line in f:
                if line.strip():
                    rows.append(line.rstrip("\r\n").split(","))
        rows = [r for r in rows if r and r[0][:1].isdigit()]
        if len(rows) < 2:
            continue
        prev, last = rows[-2], rows[-1]
        try:
            entry = {
                "code": code,
                "name": names.get(code, code),
                "prev_at": prev[0][:10],
                "last_at": last[0][:10],
                "prev_osm": int(prev[1]),
                "last_osm": int(last[1]),
                "prev_gsi": int(prev[3]) if len(prev) > 3 and prev[3] else None,
                "last_gsi": int(last[3]) if len(last) > 3 and last[3] else None,
            }
        except (ValueError, IndexError):
            continue
        entry["delta"] = entry["last_osm"] - entry["prev_osm"]
        if entry["delta"] != 0:
            changes.append(entry)
    changes.sort(key=lambda d: -d["delta"])
    out = {"generated": datetime.now().astimezone().isoformat(timespec="seconds"),
           "changes": changes}
    json.dump(out, open(os.path.join(HISTORY, "changes.json"), "w"),
              ensure_ascii=False, indent=1)
    print("changes.json:", len(changes), "municipalities with a delta")


def backfill_snapshots():
    """Generate snapshots for every date present in history/pref-00.csv.
    Idempotent: re-running rewrites the same files with the same content."""
    dates = set()
    with open(os.path.join(HISTORY, "pref-00.csv"), newline="") as f:
        for line in f:
            if line.strip() and line[0].isdigit():
                dates.add(line[:10])
    for d in sorted(dates):
        write_snapshot(d)


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "backfill":
        backfill_snapshots()
    else:
        main()
