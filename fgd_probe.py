"""FGD probe: dump the structure of the first building (BldA) element
found in the downloads under fgd/, so the real schema can be confirmed
before the full denominator parser is written.
Handles both direct FG-GML zips and まとめてDL bundle zips (nested).
Streaming parse; stops at the first BldA element."""
import glob, io, sys, zipfile
import xml.etree.ElementTree as ET

def local(tag):
    return tag.rsplit("}", 1)[-1]

def describe(elem, depth=0, max_depth=5):
    name = local(elem.tag)
    attrs = {local(k): v for k, v in elem.attrib.items()}
    text = (elem.text or "").strip()
    line = "  " * depth + name
    if attrs:
        line += " " + str(attrs)
    if text:
        line += " = " + text[:100]
    print(line)
    if depth < max_depth:
        for child in elem:
            describe(child, depth + 1, max_depth)

def xml_streams(zpath):
    """Yield (label, fileobj) for every XML inside a (possibly nested) zip."""
    with zipfile.ZipFile(zpath) as z:
        for name in z.namelist():
            if name.lower().endswith(".zip"):
                data = z.read(name)
                with zipfile.ZipFile(io.BytesIO(data)) as inner:
                    for iname in inner.namelist():
                        if iname.lower().endswith(".xml"):
                            yield name + "!" + iname, io.BytesIO(inner.read(iname))
            elif name.lower().endswith(".xml"):
                yield name, io.BytesIO(z.read(name))

zips = sorted(glob.glob("fgd/*.zip"))
print("zips found:", len(zips))
for zpath in zips:
    for label, stream in xml_streams(zpath):
        for event, elem in ET.iterparse(stream, events=("end",)):
            if local(elem.tag) == "BldA":
                print("first BldA in", zpath, label)
                describe(elem)
                sys.exit(0)
            elem.clear()
print("no BldA element found")
