#!/usr/bin/env python3
"""基盤地図情報 (FGD) 建築物 (BldA) の建物単位抽出。

fgd/ 内の全ZIP（束ZIP・直接ZIPの両方、ネストも再帰的に開く）から
*-BldA-*.xml だけをストリーミングで読み、建物1件ごとに
buildings.csv.gz（gzip圧縮CSV）へ書き出す。
自治体別・2kmメッシュ別など単位を変えた再集計を安くするための
建物単位データ（fgd-mesh.json は2次メッシュ単位の集計）。

列: mesh,lat,lon,area_m2,type（ヘッダー行付き）
- mesh: 2次メッシュコード6桁（ファイル名から）
- lat,lon: 外周リングの点の単純平均（重心の近似）
- area_m2: fgd_parse.py と同じ近似式（building_completeness.ring_area_m2）。
  穴（interior）は差し引く
- type: <type> の値（普通建物/堅ろう建物/普通無壁舎/堅ろう無壁舎 等）

- 同じ2次メッシュのZIPが重複して入っていても1回だけ処理する
  （fgd_parse.py と同じ重複回避。日付違いの再ダウンロード対策）
- --mesh <コード> （複数可）で対象メッシュを絞れる（検証用）。
  指定時はそのメッシュだけの buildings.csv.gz を出力する。
- 標準ライブラリのみ。XMLはストリーミング（iterparse）。
"""
import argparse
import csv
import gzip
import io
import re
import zipfile
from pathlib import Path
from xml.etree.ElementTree import iterparse

from building_completeness import ring_area_m2
from fgd_parse import BLDA_NAME_RE, collect_rings, local_name

ROOT = Path(__file__).resolve().parent
FGD_DIR = ROOT / "fgd"
OUTPUT_PATH = ROOT / "buildings.csv.gz"

# メッシュZIP（クラス名は BldA / ALL など）
MESH_ZIP_RE = re.compile(r"^FG-GML-(\d{6})-.*\.zip$")


def blda_row(blda, mesh):
    """BldA 要素1件から (mesh, lat, lon, area_m2, type) の行を作る。

    面積・穴の処理は fgd_parse.py の blda_metrics と同じ。
    重心は指示どおり外周リングの点の単純平均（リング面積重心ではない）。
    """
    btype = None
    for child in blda:
        if local_name(child.tag) == "type":
            btype = (child.text or "").strip() or ""
    outers, inners = collect_rings(blda)
    area = 0.0
    lat = lon = ""
    if outers:
        joined = [p for seg in outers for p in seg]
        a, _ = ring_area_m2(joined)
        area += a
        if joined:
            lat = sum(p[0] for p in joined) / len(joined)
            lon = sum(p[1] for p in joined) / len(joined)
    for seg in inners:
        a, _ = ring_area_m2(seg)
        area -= a
    return (mesh,
            f"{lat:.7f}" if lat != "" else "",
            f"{lon:.7f}" if lon != "" else "",
            f"{max(area, 0.0):.1f}",
            btype)


def iter_blda_rows(zf, wanted, done, depth=0):
    """（入れ子でも）ZIP を再帰的に走査し BldA 行を yield する。

    wanted: 対象メッシュコードの集合（空なら全部）。
    done: 処理済みメッシュコード集合（重複ZIPのスキップに使用）。
    """
    for name in sorted(zf.namelist()):
        if name.endswith("/"):
            continue
        if name.lower().endswith(".zip"):
            try:
                inner = zipfile.ZipFile(io.BytesIO(zf.read(name)))
            except zipfile.BadZipFile:
                print(f"  !! ZIPを開けないためスキップ: {name}", flush=True)
                continue
            with inner:
                yield from iter_blda_rows(inner, wanted, done, depth + 1)
            continue
        m = BLDA_NAME_RE.match(name)
        if m is None:
            continue
        code = m.group(1)
        if wanted and code not in wanted:
            continue
        if name in done:
            print(f"  {name}: スキップ済み（重複ファイル）", flush=True)
            continue
        done.add(name)
        with zf.open(name) as fh:
            for _, elem in iterparse(fh, events=("end",)):
                if local_name(elem.tag) != "BldA":
                    continue
                yield blda_row(elem, code)
                elem.clear()


def main():
    ap = argparse.ArgumentParser(description="FGD BldA を建物単位で buildings.csv.gz へ抽出")
    ap.add_argument("--mesh", action="append", default=None,
                    help="対象メッシュコード（6桁）。複数指定可。省略時は全メッシュ")
    args = ap.parse_args()
    wanted = set(args.mesh) if args.mesh else set()

    count = 0
    meshes = set()
    done_files = set()
    with gzip.open(OUTPUT_PATH, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["mesh", "lat", "lon", "area_m2", "type"])
        if FGD_DIR.is_dir():
            for path in sorted(FGD_DIR.iterdir()):
                if not path.is_file() or not path.name.lower().endswith(".zip"):
                    continue
                print(path.name, flush=True)
                try:
                    zf = zipfile.ZipFile(path)
                except zipfile.BadZipFile:
                    print("  !! ZIPを開けないためスキップ", flush=True)
                    continue
                with zf:
                    for row in iter_blda_rows(zf, wanted, done_files):
                        w.writerow(row)
                        count += 1
                        meshes.add(row[0])
    print(f"{OUTPUT_PATH}: buildings={count}, meshes={len(meshes)}", flush=True)


if __name__ == "__main__":
    main()