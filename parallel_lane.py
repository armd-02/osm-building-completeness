# Parallel initial-fetch lane with a start offset and direction.
# Usage: parallel_lane.py <start_index> <step:+1|-1> <tag>
# Skips municipalities that already have by-code output; a claim file
# (.claims/<code>) prevents two lanes from processing the same code at
# the same time. Stops after 50 consecutive already-covered codes.
import fcntl, json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = 1200
START = int(sys.argv[1]); STEP = int(sys.argv[2]); TAG = sys.argv[3]
LOG = os.path.join(HERE, "parallel_%s.log" % TAG)
CLAIMS = os.path.join(HERE, ".claims")
os.makedirs(CLAIMS, exist_ok=True)


def log(msg):
    line = "%s [%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), TAG, msg)
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def main():
    lock = open(os.path.join(HERE, ".parallel_%s.lock" % TAG), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("skip: lane already running")
        return
    codes = json.load(open(os.path.join(HERE, "codes.json")))
    n = len(codes)
    consecutive_covered = 0
    done = 0
    i = START % n
    visited = 0
    while visited < n:
        visited += 1
        entry = codes[i]
        i = (i + STEP) % n
        code = entry["code"]
        target = os.path.join(HERE, "by-code", code + ".json")
        if os.path.exists(target):
            consecutive_covered += 1
            if consecutive_covered >= 50:
                log("reached covered territory; lane finished (%d fetched)" % done)
                return
            continue
        claim = os.path.join(CLAIMS, code)
        try:
            fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            consecutive_covered += 1
            if consecutive_covered >= 50:
                log("reached covered territory; lane finished (%d fetched)" % done)
                return
            continue
        consecutive_covered = 0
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
        finally:
            try:
                os.remove(claim)
            except OSError:
                pass
        day_dir = os.path.join(HERE, "output", time.strftime("%Y-%m-%d"))
        shutil.rmtree(os.path.join(day_dir, code), ignore_errors=True)
        time.sleep(3)
    log("full circle; lane finished (%d fetched)" % done)


if __name__ == "__main__":
    main()
