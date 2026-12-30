#!/usr/bin/env python3
"""基盤地図情報 (FGD) ZIPのダウンロード状況を集計する。

fgd/ 内の ZIP を走査する。対象は2通り:
- FG-GML-<2次メッシュコード6桁>-<クラス>-<日付>.zip が直接置かれている場合
- まとめてダウンロードの束ZIP (日時名) の中に上記が入っている場合 (中身のファイル名だけを見る)
クラスは 11 (建築物) でも ALL (全項目) でも数える。
先頭4桁を1次メッシュコードとして集計し mesh-status.json を出力する。
同じメッシュが複数あっても1件として数える (ユニーク集計)。

使い方: python3 mesh_status.py  （引数なしで実行）
標準ライブラリのみ使用。
"""
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path

ZIP_NAME_RE = re.compile(r"^FG-GML-(\d{6})-[A-Za-z0-9]+-.*\.zip$")

FGD_DIR = Path(__file__).resolve().parent / "fgd"
OUTPUT_PATH = Path(__file__).resolve().parent / "mesh-status.json"


def collect():
    """fgd/ を走査し {1次メッシュコード: {"count": n, "meshes": [...]}} を作る。"""
    meshes = set()
    if FGD_DIR.is_dir():
        for path in sorted(FGD_DIR.iterdir()):
            if not path.is_file() or path.suffix.lower() != ".zip":
                continue
            match = ZIP_NAME_RE.match(path.name)
            if match:
                meshes.add(match.group(1))
                continue
            # 束ZIP: 内側のファイル名だけを見る
            try:
                with zipfile.ZipFile(path) as z:
                    for name in z.namelist():
                        m = ZIP_NAME_RE.match(Path(name).name)
                        if m:
                            meshes.add(m.group(1))
            except zipfile.BadZipFile:
                continue
    primary = {}
    for mesh_code in sorted(meshes):
        code = mesh_code[:4]
        entry = primary.setdefault(code, {"count": 0, "meshes": []})
        entry["count"] += 1
        entry["meshes"].append(mesh_code)
    return len(meshes), primary


def load_land():
    """mesh-lists/*.txt から陸地2次メッシュの集合を読む。"""
    land = set()
    list_dir = Path(__file__).resolve().parent / "mesh-lists"
    if list_dir.is_dir():
        for path in sorted(list_dir.glob("*.txt")):
            for code in path.read_text(encoding="utf-8").replace("\n", ",").split(","):
                code = code.strip()
                if code:
                    land.add(code)
    return land


def load_nodata():
    path = Path(__file__).resolve().parent / "nodata_meshes.txt"
    if not path.is_file():
        return set()
    return {line.strip() for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()}


def main():
    total_files, primary = collect()
    land = load_land()
    nodata = load_nodata()
    for code, entry in primary.items():
        meshes = set(entry["meshes"])
        entry["land"] = sum(1 for m in land if m[:4] == code)
        entry["got_land"] = len(meshes & land)
        entry["nodata"] = sum(1 for m in nodata if m[:4] == code)
    # 1次メッシュ輪郭だけ存在しダウンロード実績が無い行にも分母を持たせる
    for m in land:
        code = m[:4]
        if code not in primary:
            primary[code] = {"count": 0, "meshes": [],
                             "land": sum(1 for x in land if x[:4] == code),
                             "got_land": 0,
                             "nodata": sum(1 for x in nodata if x[:4] == code)}
    data = {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "total_files": total_files,
        "land_total": len(land),
        "nodata_meshes": sorted(nodata),
        "primary": primary,
    }
    OUTPUT_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUTPUT_PATH}: total_files={total_files}, "
          f"primary_meshes={len(primary)}")


if __name__ == "__main__":
    main()
