#!/usr/bin/env python3
"""Make q() reject Overpass responses that carry a remark (server-side
timeout / runtime error): those contain partial results and must be
retried, not accepted as complete data."""
src = open("building_completeness.py", encoding="utf-8").read()
old = '''            with urllib.request.urlopen(req, timeout=900) as r:
                return json.load(r)'''
new = '''            with urllib.request.urlopen(req, timeout=900) as r:
                d = json.load(r)
            if isinstance(d, dict) and d.get("remark"):
                raise RuntimeError("overpass remark: " + str(d["remark"]))
            return d'''
assert old in src
open("building_completeness.py", "w", encoding="utf-8").write(
    src.replace(old, new, 1))
print("patched OK")
