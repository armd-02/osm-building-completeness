#!/usr/bin/env python3
"""基盤地図情報 (FGD) の建物数を自治体単位で集計する。

buildings.csv.gz（fgd_buildings.py の出力）を読み、
boundaries/<自治体コード>.geojson のポリゴンで各建物の重心が
どの自治体に入るかを判定（shapely の STRtree）して
fgd-by-code/<自治体コード>.json を出力する（カバー率の分子・分母用）。

- boundaries が存在する自治体だけが対象。
  どの自治体にも入らない建物（海・未 Boundary 地域など）は数えない
- fgd-by-code/<コード>.json の形式は by-code/<コード>.json に合わせる:
  code / name（境界ファイルのプロパティから）/ fgd_count / fgd_area_m2 /
  by_type（種別内訳）/ generated（データ生成日）
- 建物が1件も入らなかった自治体はファイルを書かない
  （ファイルが無い＝基盤地図情報の対象外・未処理として扱う）
- --code <コード>（複数可）で対象自治体を絞れる（検証用）
- shapely は STRtree.query(predicate='contains') を1回だけ使い
  全建物をベクトルで判定する（数百万行でも速い）
"""
import argparse
import csv
import gzip
import json
from datetime import date
from pathlib import Path

import shapely
from shapely import STRtree
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parent
BUILDINGS_PATH = ROOT / "buildings.csv.gz"
BOUNDARIES_DIR = ROOT / "boundaries"
OUTPUT_DIR = ROOT / "fgd-by-code"


def load_boundaries(only_codes):
    """boundaries/*.geojson を読み [(code, name, geom), ...] とする。"""
    entries = []
    for path in sorted(BOUNDARIES_DIR.glob("*.geojson")):
        code = path.stem
        if only_codes and code not in only_codes:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for feature in data.get("features", []):
            geom = shape(feature["geometry"])
            props = feature.get("properties", {})
            name = props.get("name") or code
            entries.append((code, name, geom))
    return entries


def read_buildings():
    """buildings.csv.gz を (lat配列, lon配列, area配列, type配列, mesh配列) で返す。"""
    lats, lons, areas, types, meshes = [], [], [], [], []
    with gzip.open(BUILDINGS_PATH, "rt", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if not row.get("lat"):
                continue  # 座標なしの建物は所属判定できないため除外
            lats.append(float(row["lat"]))
            lons.append(float(row["lon"]))
            areas.append(float(row["area_m2"]))
            types.append(row.get("type") or "")
            meshes.append(row.get("mesh") or "")
    return lats, lons, areas, types, meshes


def main():
    ap = argparse.ArgumentParser(description="FGD 建物数を自治体単位で集計")
    ap.add_argument("--code", action="append", default=None,
                    help="対象自治体コード（5桁）。複数指定可。省略時は全自治体")
    args = ap.parse_args()
    only_codes = set(args.code) if args.code else None

    entries = load_boundaries(only_codes)
    if not entries:
        print("境界ファイルが見つからないため終了します")
        return
    geoms = [e[2] for e in entries]
    tree = STRtree(geoms)

    lats, lons, areas, types, meshes = read_buildings()
    print(f"建物 {len(lats)} 件 / 境界 {len(entries)} 件 を読み込みました", flush=True)

    # 全建物を一度に判定する。
    # 注: shapely 2.x の STRtree.query の述語は predicate(入力, ツリー側)
    # で評価されるため、「ポリゴンが点を包含」は 'covered_by'（境界上も含む）。
    # 配列入力時の戻り値は shape (2,n) で、1つ目が入力側の添字、
    # 2つ目がツリー（境界ポリゴン）側の添字。
    pts = shapely.points(lons, lats)
    pt_idx, poly_idx = tree.query(pts, predicate="covered_by")

    stats = {}  # code -> {"name", "count", "area_m2", "by_type"}
    for code, name, geom in entries:
        stats.setdefault(code, {"name": name, "count": 0, "area_m2": 0.0,
                                "by_type": {}})
    for i in range(len(poly_idx)):
        code = entries[poly_idx[i]][0]
        j = pt_idx[i]
        s = stats[code]
        s["count"] += 1
        a = areas[j]
        s["area_m2"] += a
        t = types[j]
        if t:
            bt = s["by_type"].setdefault(t, {"count": 0, "area_m2": 0.0})
            bt["count"] += 1
            bt["area_m2"] += a

    OUTPUT_DIR.mkdir(exist_ok=True)
    today = date.today().isoformat()
    written = 0
    for code in sorted(stats):
        s = stats[code]
        if s["count"] == 0:
            continue  # 建物が1件も入らなかった自治体は書かない
        s["area_m2"] = round(s["area_m2"], 1)
        for bt in s["by_type"].values():
            bt["area_m2"] = round(bt["area_m2"], 1)
        out = {
            "code": code,
            "name": s["name"],
            "fgd_count": s["count"],
            "fgd_area_m2": s["area_m2"],
            "by_type": dict(sorted(s["by_type"].items())),
            "generated": today,
        }
        path = OUTPUT_DIR / f"{code}.json"
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        print(f"{code} {s['name']}: {s['count']} 棟 / {s['area_m2']} ㎡",
              flush=True)
        written += 1
    unmatched = len(lats) - len(poly_idx)
    print(f"fgd-by-code/: {written} 自治体を書き出し"
          f"（どの自治体にも入らない建物: {unmatched} 件）", flush=True)


if __name__ == "__main__":
    main()