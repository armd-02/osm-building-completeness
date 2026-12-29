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


def main():
    total_files, primary = collect()
    data = {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "total_files": total_files,
        "primary": primary,
    }
    OUTPUT_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUTPUT_PATH}: total_files={total_files}, "
          f"primary_meshes={len(primary)}")


if __name__ == "__main__":
    main()
