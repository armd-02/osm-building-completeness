# Rotation runner: run building_completeness.py for the next codes in
# codes.json, up to BATCH codes per invocation, sequentially. State
# (next index, failures) is kept in state.json (not committed) and saved
# after each code. A lock file prevents overlapping runs; the systemd
# timer fires every 5 minutes and overlapping invocations simply skip.
import csv, fcntl, json, os, shutil, subprocess, sys, time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = 1200  # first code of a prefecture also builds its boundary cache
BATCH = 3       # codes processed per invocation (user decision 2027-01-02)


def log(msg):
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    with open(os.path.join(HERE, "rotation.log"), "a") as f:
        f.write(line + "\n")


HISTORY_HEADER = ["集計日時", "OSM建物数", "OSM面積数", "基盤地図建物数", "基盤地図面積"]


def append_history(code):
    """Append the current by-code/fgd-by-code values to history/<code>.csv."""
    hist_dir = os.path.join(HERE, "history")
    os.makedirs(hist_dir, exist_ok=True)
    path = os.path.join(hist_dir, "%s.csv" % code)
    data = json.load(open(os.path.join(HERE, "by-code", "%s.json" % code)))
    fgd = {}
    fgd_path = os.path.join(HERE, "fgd-by-code", "%s.json" % code)
    if os.path.exists(fgd_path):
        try:
            fgd = json.load(open(fgd_path))
        except Exception:
            fgd = {}
    new_file = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(HISTORY_HEADER)
        w.writerow([datetime.now().astimezone().isoformat(timespec="seconds"),
                    data.get("osm_count", ""),
                    data.get("osm_area_m2", ""),
                    fgd.get("fgd_count", ""),
                    fgd.get("fgd_area_m2", "")])


def process_entry(entry, state, state_path, ncodes, test_code):
    t0 = time.time()
    try:
        r = subprocess.run(
            [sys.executable, os.path.join(HERE, "building_completeness.py"),
             "--code", entry["code"], "--work", HERE],
            capture_output=True, text=True, timeout=TIMEOUT)
        ok = r.returncode == 0 and "by-code files written: 1" in r.stdout
        tail = (r.stdout.strip().splitlines() or [""])[-1]
        log("%s %s %s (%.0fs) %s" % (entry["code"], entry["name"],
                                     "OK" if ok else "FAIL", time.time() - t0, tail))
        if not ok:
            err = (r.stderr.strip().splitlines() or [""])[-1]
            log("  stderr tail: %s" % err)
    except subprocess.TimeoutExpired:
        ok = False
        log("%s %s TIMEOUT (>%ds)" % (entry["code"], entry["name"], TIMEOUT))
    # The per-run output/<date>/<code>/ files duplicate by-code/<code>.json;
    # remove them so dated folders do not accumulate.
    day_dir = os.path.join(HERE, "output", time.strftime("%Y-%m-%d"))
    shutil.rmtree(os.path.join(day_dir, entry["code"]), ignore_errors=True)
    try:
        os.rmdir(day_dir)
    except OSError:
        pass
    if not test_code:
        if ok:
            state["failures"].pop(entry["code"], None)
        else:
            state["failures"][entry["code"]] = state["failures"].get(entry["code"], 0) + 1
        state["next"] = (state["next"] + 1) % ncodes
        state["last"] = {"code": entry["code"], "ok": ok, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        json.dump(state, open(state_path, "w"), ensure_ascii=False, indent=1)
    if ok and not test_code:
        try:
            append_history(entry["code"])
        except Exception as e:
            log("  history append failed for %s: %s" % (entry["code"], e))


def main():
    lock = open(os.path.join(HERE, ".runner.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("skip: previous run still active")
        return
    codes = json.load(open(os.path.join(HERE, "codes.json")))
    state_path = os.path.join(HERE, "state.json")
    state = {"next": 0, "failures": {}}
    if os.path.exists(state_path):
        state = json.load(open(state_path))
    test_code = sys.argv[1] if len(sys.argv) > 1 else None
    if test_code:
        entry = next((c for c in codes if c["code"] == test_code), None)
        if entry is None:
            log("test code not in codes.json: %s" % test_code)
            return
        process_entry(entry, state, state_path, len(codes), test_code)
        return
    for _ in range(BATCH):
        entry = codes[state["next"] % len(codes)]
        process_entry(entry, state, state_path, len(codes), test_code)


if __name__ == "__main__":
    main()
