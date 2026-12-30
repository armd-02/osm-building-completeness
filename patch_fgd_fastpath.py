#!/usr/bin/env python3
"""Fix the fast path in fgd_by_code_stream.py: a mesh fully covered by a
parent city must NOT be assigned wholesale to the city when a smaller
candidate (a ward) partially overlaps the mesh — those buildings belong
to the ward and need the per-building point-in-polygon path."""
src = open("fgd_by_code_stream.py", encoding="utf-8").read()

old = '''        if not cand:
            r = ("none",)
        else:
            # fully covered by a single candidate? (prefer the smallest,
            # so city wards win over their parent city)
            full = None
            for c in sorted(cand, key=lambda c: bounds_by_code[c][4]):
                if bounds_by_code[c][2].covers(poly):
                    full = c
                    break
            r = ("one", full) if full else (
                "multi", sorted(cand, key=lambda c: bounds_by_code[c][4]))'''
new = '''        if not cand:
            r = ("none",)
        else:
            # Fast path: the smallest candidate covering the whole mesh
            # wins — but only if no smaller candidate overlaps the mesh
            # interior (e.g. a ward partially inside the mesh: its
            # buildings must go through the per-building path, not be
            # handed to the parent city wholesale).
            full = None
            blocked = False
            for c in sorted(cand, key=lambda c: bounds_by_code[c][4]):
                g = bounds_by_code[c][2]
                if g.covers(poly):
                    full = c
                    break
                if g.intersection(poly).area > 0:
                    blocked = True
                    break
            r = ("one", full) if (full and not blocked) else (
                "multi", sorted(cand, key=lambda c: bounds_by_code[c][4]))'''
assert old in src
open("fgd_by_code_stream.py", "w", encoding="utf-8").write(
    src.replace(old, new, 1))
print("patched OK")
