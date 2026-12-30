#!/bin/bash
# Full FGD refresh chain after the part-file extraction fix.
cd /mnt/ugreen/Program/osm-building-completeness || exit 1
exec > reextract.log 2>&1
set -x
python3 fgd_buildings.py &&
python3 fgd_mesh_count.py &&
python3 fgd_by_code_stream.py &&
python3 make_coverage.py &&
python3 publish.py &&
git add coverage-municipality.geojson coverage-mesh.geojson fgd-by-code &&
git commit -m "Re-extract FGD including all part files; refresh denominators and coverage"
source ~/.ssh/agent-env
git push
echo CHAIN-DONE
