#!/usr/bin/env python3
"""Stream buildings.csv.gz once and tally per-mesh counts/areas by type.

Low memory: only per-mesh aggregates are kept (no per-building storage).
Output: fgd-mesh-counts.json
  {mesh: {count, area_m2, by_type: {type: {count, area_m2}}}}
"""
import gzip
import json
import time

SRC = "buildings.csv.gz"
OUT = "fgd-mesh-counts.json"


def main():
    meshes = {}
    t0 = time.time()
    n = 0
    with gzip.open(SRC, "rt", encoding="utf-8") as f:
        f.readline()  # header: mesh,lat,lon,area_m2,type
        for line in f:
            parts = line.rstrip("\n").split(",")
            if len(parts) != 5:
                continue
            mesh, _lat, _lon, area, typ = parts
            a = float(area)
            m = meshes.get(mesh)
            if m is None:
                m = meshes[mesh] = {"count": 0, "area_m2": 0.0, "by_type": {}}
            m["count"] += 1
            m["area_m2"] += a
            t = m["by_type"].get(typ)
            if t is None:
                t = m["by_type"][typ] = {"count": 0, "area_m2": 0.0}
            t["count"] += 1
            t["area_m2"] += a
            n += 1
            if n % 10_000_000 == 0:
                print(f"{n / 1e6:.0f}M rows, {len(meshes)} meshes, "
                      f"{time.time() - t0:.0f}s", flush=True)
    for m in meshes.values():
        m["area_m2"] = round(m["area_m2"], 1)
        for t in m["by_type"].values():
            t["area_m2"] = round(t["area_m2"], 1)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(meshes, f, ensure_ascii=False)
    print(f"done: {n} buildings, {len(meshes)} meshes, "
          f"{time.time() - t0:.0f}s -> {OUT}")


if __name__ == "__main__":
    main()
