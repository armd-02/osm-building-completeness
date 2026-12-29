# Parallel initial-fetch lane: work codes.json from the END backwards,
# skipping municipalities that already have by-code output, while the
# 5-minute rotation works from the start. Stops when it reaches territory
# the rotation has already covered (50 consecutive existing files).
# Calls building_completeness.py directly (runner.py's flock would make
# a second runner skip). Own lock file; logs to parallel_fetch.log.
import fcntl, json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = 1200


def log(msg):
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    with open(os.path.join(HERE, "parallel_fetch.log"), "a") as f:
        f.write(line + "\n")


def main():
    lock = open(os.path.join(HERE, ".parallel.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("skip: parallel lane already running")
        return
    codes = json.load(open(os.path.join(HERE, "codes.json")))
    consecutive_done = 0
    done = 0
    for entry in reversed(codes):
        code = entry["code"]
        target = os.path.join(HERE, "by-code", code + ".json")
        if os.path.exists(target):
            consecutive_done += 1
            if consecutive_done >= 50:
                log("reached already-covered territory; lane finished (%d fetched)" % done)
                return
            continue
        consecutive_done = 0
        t0 = time.time()
        try:
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "building_completeness.py"),
                 "--code", code, "--work", HERE],
                capture_output=True, text=True, timeout=TIMEOUT)
            ok = r.returncode == 0 and "by-code files written: 1" in r.stdout
            tail = (r.stdout.strip().splitlines() or [""])[-1]
            log("%s %s %s (%.0fs) %s" % (code, entry["name"],
                                         "OK" if ok else "FAIL",
                                         time.time() - t0, tail))
            if ok:
                done += 1
        except subprocess.TimeoutExpired:
            log("%s %s TIMEOUT (>%ds)" % (code, entry["name"], TIMEOUT))
        day_dir = os.path.join(HERE, "output", time.strftime("%Y-%m-%d"))
        shutil.rmtree(os.path.join(day_dir, code), ignore_errors=True)
        time.sleep(3)
    log("end of list reached; lane finished (%d fetched)" % done)


if __name__ == "__main__":
    main()
