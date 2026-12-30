# Daily publish: rebuild index.json from by-code/*.json, commit and push
# when anything changed. Uses the desktop ssh-agent recorded in
# ~/.ssh/agent-env for the git SSH remote.
import glob, json, os, re, subprocess, time

HERE = os.path.dirname(os.path.abspath(__file__))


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

    env = dict(os.environ)
    agent_env = os.path.expanduser("~/.ssh/agent-env")
    if os.path.exists(agent_env):
        m = re.search(r"SSH_AUTH_SOCK=([^;\s]+)", open(agent_env).read())
        if m:
            env["SSH_AUTH_SOCK"] = m.group(1)
    run(["git", "add", "by-code", "index.json"])
    diff = run(["git", "diff", "--cached", "--quiet"])
    if diff.returncode == 0:
        print("no changes to publish")
        return
    msg = "data: update %s (%d municipalities)" % (time.strftime("%Y-%m-%d"), len(items))
    c = run(["git", "commit", "-m", msg])
    print(c.stdout.strip(), c.stderr.strip())
    p = run(["git", "push", "origin", "main"], env=env)
    print("push rc=%d" % p.returncode, p.stderr.strip()[-300:])


if __name__ == "__main__":
    main()
