#!/usr/bin/env python3
"""Fix fgd_buildings.py: the duplicate-skip was keyed by mesh code, so
for meshes whose BldA data is split into several part files
(-0001, -0002, ...) only the first part was extracted. Key the skip by
XML file name instead (same name in another bundle is still skipped)."""
src = open("fgd_buildings.py", encoding="utf-8").read()

old = '''        code = m.group(1)
        if wanted and code not in wanted:
            continue
        if code in done:
            print(f"  {code}: スキップ済み（重複メッシュ）", flush=True)
            continue
        done.add(code)'''
new = '''        code = m.group(1)
        if wanted and code not in wanted:
            continue
        if name in done:
            print(f"  {name}: スキップ済み（重複ファイル）", flush=True)
            continue
        done.add(name)'''
assert old in src
src = src.replace(old, new, 1)

old = '''    count = 0
    meshes = set()'''
new = '''    count = 0
    meshes = set()
    done_files = set()'''
assert old in src
src = src.replace(old, new, 1)

old = '''                    for row in iter_blda_rows(zf, wanted, meshes):'''
new = '''                    for row in iter_blda_rows(zf, wanted, done_files):'''
assert old in src
src = src.replace(old, new, 1)

open("fgd_buildings.py", "w", encoding="utf-8").write(src)
print("patched OK")
