#!/usr/bin/env python3
"""基盤地図情報 (FGD) 建築物 (BldA) の集計パーサ。

fgd/ 内の基盤地図情報 ZIP から建築物の棟数と面積を2次メッシュ単位で集計し、
fgd-mesh.json を出力する（カバー率の分母）。

入力の実測仕様:
- fgd/ には2種類が混在しうる:
  - まとめてダウンロードの束ZIP（ファイル名は日時-連番.zip）。
    中に FG-GML-<メッシュ>-<クラス>-<日付>.zip が入っている
  - FG-GML-*.zip が直接置かれている場合
- 内側ZIPの中は地物種別ごとにXMLが分かれており、建築物は
  FG-GML-<メッシュ>-BldA-<日付>-<連番>.xml（ALLクラスでも同じ）。
- XMLは接頭辞なし default 名前空間の場合があるので、タグはローカル名で判定する。
- <area> のジオメトリは gml:Surface > gml:patches > gml:PolygonPatch >
  gml:exterior / gml:interior > gml:Ring > gml:curveMember（複数ありうる）>
  gml:Curve > gml:segments > gml:LineStringSegment > gml:posList。
  posList は「緯度 経度」が改行区切り。座標系は JGD2024（緯度経度順は不変）。

面積は building_completeness.py の ring_area_m2 をそのまま流用する
（分子パイプラインと同じ近似式で分子・分母の基準を揃えるため）。
注: 指示書の括弧書き (111263.28 m/度) は既存コードの定数
（緯度方向 111320*cos(緯度) m/度、経度方向 110540 m/度）と異なっているが、
「building_completeness.py と同じ近似式」が主命令なので既存関数を再利用する。

- 同じ2次メッシュのZIPが重複して入っていても重複加算しない
  （処理済みメッシュを記録し、2回目以降はスキップ。日付違いの再ダウンロード対策）
- 標準ライブラリのみ。XMLはストリーミング（iterparse）。引数なしで実行。
"""
import io
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree.ElementTree import iterparse

from building_completeness import ring_area_m2

ROOT = Path(__file__).resolve().parent
FGD_DIR = ROOT / "fgd"
OUTPUT_PATH = ROOT / "fgd-mesh.json"

# 内側ZIP内の建築物XML: FG-GML-<メッシュ6桁>-BldA-<日付>-<連番>.xml
BLDA_NAME_RE = re.compile(r"^FG-GML-(\d{6})-BldA-.*\.xml$")
# メッシュZIP（クラス名は BldA / ALL など）
MESH_ZIP_RE = re.compile(r"^FG-GML-(\d{6})-.*\.zip$")


def local_name(tag):
    """'{ns}tag' の tag 部分（名前空間なしはそのまま）を返す。"""
    return tag.rsplit("}", 1)[-1]


def parse_poslist(text):
    """posList 本文（'緯度 経度' の改行区切り）を [(lat, lon), ...] にする。"""
    coords = []
    vals = text.split()
    for i in range(0, len(vals) - 1, 2):
        try:
            coords.append((float(vals[i]), float(vals[i + 1])))
        except ValueError:
            continue
    return coords


def collect_rings(blda):
    """BldA 要素から (外周の点列リスト, 穴の点列リスト) を返す。

    curveMember が複数ある場合、exterior の全 posList 点列は呼び出し側で
    順番をつなげて1つの座標列にする（指示どおり単純連結）。
    interior は曲線成员ごとに点列として返す（面積は差し引く）。
    """
    outers, inners = [], []
    for child in blda:
        if local_name(child.tag) != "area":
            continue

        def walk(node, in_hole):
            for sub in node:
                name = local_name(sub.tag)
                if name == "interior":
                    walk(sub, True)
                elif name == "posList":
                    coords = parse_poslist(sub.text or "")
                    if len(coords) >= 2:
                        (inners if in_hole else outers).append(coords)
                else:
                    walk(sub, in_hole)

        walk(child, False)
    return outers, inners


def blda_metrics(blda):
    """1建筑物の (面積 m2, 種別) を返す。計算不能なら (0.0, 種別 or None)。"""
    btype = None
    for child in blda:
        if local_name(child.tag) == "type":
            btype = (child.text or "").strip() or None
    outers, inners = collect_rings(blda)
    area = 0.0
    if outers:
        # 外周: 全点列をつなげて1リングとして扱う
        joined = [p for seg in outers for p in seg]
        a, _ = ring_area_m2(joined)
        area += a
    for seg in inners:
        a, _ = ring_area_m2(seg)
        area -= a
    return max(area, 0.0), btype


def parse_blda_xml(fileobj):
    """iterparse で BldA ごとに (面積, 種別) のリストを返す。"""
    results = []
    for _, elem in iterparse(fileobj, events=("end",)):
        if local_name(elem.tag) != "BldA":
            continue
        results.append(blda_metrics(elem))
        elem.clear()
    return results


def accumulate(entry, records):
    """(面積, 種別) のリストを集計エントリに積み込む。"""
    for area, btype in records:
        entry["count"] += 1
        entry["area_m2"] += area
        if btype is not None:
            bt = entry["by_type"].setdefault(btype, {"count": 0, "area_m2": 0.0})
            bt["count"] += 1
            bt["area_m2"] += area
    entry["area_m2"] = round(entry["area_m2"], 1)
    for bt in entry["by_type"].values():
        bt["area_m2"] = round(bt["area_m2"], 1)


def new_entry():
    return {"count": 0, "area_m2": 0.0, "by_type": {}}


def process_mesh_zip(zf, meshes, skipped):
    """メッシュZIP（内部に BldA XML を持つ）を処理して集計 dict に足し込む。

    meshes: {code: {"count", "area_m2", "by_type"}} を更新する。
    処理済みメッシュはスキップ（重複加算防止・日付違いの再ダウンロード対策）。
    """
    for name in zf.namelist():
        match = BLDA_NAME_RE.match(name)
        if match is None:
            continue
        code = match.group(1)
        if code in meshes:
            skipped.add(code)
            print(f"  {code}: スキップ済み（重複メッシュ）", flush=True)
            continue
        with zf.open(name) as fh:
            records = parse_blda_xml(fh)
        entry = new_entry()
        accumulate(entry, records)
        meshes[code] = entry
        print(f"  {code}: {entry['count']} 棟 / {entry['area_m2']} ㎡", flush=True)


def process_zip(zf, meshes, skipped, depth=0):
    """fgd/ 直下のZIPまたは束ZIPを処理する。ネストしたZIPを再帰的に開く。"""
    for name in sorted(zf.namelist()):
        if name.endswith("/"):
            continue
        if name.lower().endswith(".zip"):
            m = MESH_ZIP_RE.match(name)
            label = f"{'  ' * (depth + 1)}{name}" + ("（メッシュZIP）" if m else "（束ZIP）")
            print(label, flush=True)
            try:
                inner = zipfile.ZipFile(io.BytesIO(zf.read(name)))
            except zipfile.BadZipFile:
                print(f"{'  ' * (depth + 1)}  !! ZIPを開けないためスキップ", flush=True)
                continue
            with inner:
                process_zip(inner, meshes, skipped, depth + 1)
        elif BLDA_NAME_RE.match(name):
            # ZIP直下に BldA XML がある場合も対応する
            code = BLDA_NAME_RE.match(name).group(1)
            if code in meshes:
                skipped.add(code)
                continue
            with zf.open(name) as fh:
                records = parse_blda_xml(fh)
            entry = new_entry()
            accumulate(entry, records)
            meshes[code] = entry
            print(f"  {name}: {entry['count']} 棟", flush=True)


def main():
    meshes = {}
    skipped = set()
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
                process_zip(zf, meshes, skipped)
    data = {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "meshes": {k: meshes[k] for k in sorted(meshes)},
    }
    OUTPUT_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    total = sum(m["count"] for m in meshes.values())
    print(f"{OUTPUT_PATH}: meshes={len(meshes)}, buildings={total}", flush=True)


if __name__ == "__main__":
    main()