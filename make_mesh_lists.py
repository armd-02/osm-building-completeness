"""都道府県ごとの2次メッシュ番号リストを生成する。

boundaries/<自治体コード>.geojson (その都道府県の全自治体) の結合と
交差する2次メッシュを列挙し、カンマ区切りで mesh-lists/<都道府県コード>.txt
に出力する。基盤地図情報ダウンロードサービスの「メッシュ番号」欄に
貼り付けて、項目指定 (建築物の外周線のみ) で落とすためのリスト。

使い方: python3 make_mesh_lists.py 27
"""
import json, sys
from pathlib import Path
from shapely.geometry import shape, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent

def load_prefecture(pref: str):
    polys = []
    for path in sorted((ROOT / "boundaries").glob(f"{pref}*.geojson")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for feat in data.get("features", []):
            geom = feat.get("geometry")
            if geom:
                polys.append(shape(geom))
    if not polys:
        raise SystemExit(f"no boundaries for prefecture {pref}")
    return unary_union(polys)

def secondary_meshes(area):
    minlon, minlat, maxlon, maxlat = area.bounds
    codes = []
    # 1次メッシュ候補: 緯度コード = floor(lat*1.5), 経度コード = floor(lon-100)
    for latc in range(int(minlat * 1.5), int(maxlat * 1.5) + 1):
        for lonc in range(int(minlon - 100), int(maxlon - 100) + 1):
            lat0 = latc * (2 / 3); lon0 = lonc + 100
            for i in range(8):          # 緯度方向 5分ずつ
                for j in range(8):      # 経度方向 7分30秒ずつ
                    rect = box(lon0 + j / 8, lat0 + i / 12,
                               lon0 + (j + 1) / 8, lat0 + (i + 1) / 12)
                    if rect.intersects(area):
                        codes.append(f"{latc:02d}{lonc:02d}{i}{j}")
    return sorted(codes)

def main():
    pref = sys.argv[1]
    area = load_prefecture(pref)
    codes = secondary_meshes(area)
    outdir = ROOT / "mesh-lists"
    outdir.mkdir(exist_ok=True)
    out = outdir / f"{pref}.txt"
    out.write_text(",".join(codes) + "\n", encoding="utf-8")
    print(f"{pref}: {len(codes)} meshes -> {out}")

if __name__ == "__main__":
    main()
