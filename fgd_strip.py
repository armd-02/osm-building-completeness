"""Strip non-building data from FGD downloads in fgd/.

Bundle zips (and direct FG-GML-*-ALL-*.zip files) contain one inner zip
per mesh with one XML per feature type. Only *-BldA-*.xml is needed, so
each inner zip is rewritten keeping just those entries. Inner zip names
are preserved (mesh_status.py counts them). Originals are replaced only
after the rewritten bundle is complete.
"""
import io, os, zipfile
from pathlib import Path

FGD = Path(__file__).resolve().parent / "fgd"

def stripped_inner(data: bytes) -> bytes | None:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        keep = [i for i in z.infolist() if "-BldA-" in i.filename]
        if not keep:
            return None
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as oz:
            for i in keep:
                oz.writestr(i.filename, z.read(i.filename))
        return out.getvalue()

def process_bundle(path: Path) -> tuple[int, int]:
    before = path.stat().st_size
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as z, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as oz:
        for name in z.namelist():
            data = z.read(name)
            if name.lower().endswith(".zip") and "-11-" not in name:
                new = stripped_inner(data)
                if new is not None:
                    oz.writestr(name, new)
                else:
                    oz.writestr(name, data)
            else:
                oz.writestr(name, data)
    after = tmp.stat().st_size
    os.replace(tmp, path)
    return before, after

def main():
    total_b = total_a = 0
    for path in sorted(FGD.glob("*.zip")):
        if path.name.startswith("FG-GML-") and "-ALL-" in path.name:
            data = stripped_inner(path.read_bytes())
            if data is not None:
                before = path.stat().st_size
                path.write_bytes(data)
                total_b += before; total_a += len(data)
                print(path.name, f"{before/1e6:.1f}MB -> {len(data)/1e6:.1f}MB")
            continue
        b, a = process_bundle(path)
        total_b += b; total_a += a
        print(path.name, f"{b/1e6:.1f}MB -> {a/1e6:.1f}MB")
    print(f"TOTAL {total_b/1e6:.1f}MB -> {total_a/1e6:.1f}MB")

if __name__ == "__main__":
    main()
