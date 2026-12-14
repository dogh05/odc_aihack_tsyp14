#!/usr/bin/env bash
# Downloads the 24 governorate outlines of Tunisia (geoBoundaries gbOpen ADM1, CC BY 4.0) into app_data/.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p app_data
API="https://www.geoboundaries.org/api/current/gbOpen/TUN/ADM1/"
URL=$(curl -fsSL "$API" | python3 -c "import json,sys; print(json.load(sys.stdin)['simplifiedGeometryGeoJSON'])" 2>/dev/null || true)
[ -z "$URL" ] && URL="https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/main/releaseData/gbOpen/TUN/ADM1/geoBoundaries-TUN-ADM1_simplified.geojson"
curl -fsSL "$URL" -o app_data/tun_adm1.geojson
python3 -c "import json; f=json.load(open('app_data/tun_adm1.geojson'))['features']; print(len(f), 'governorates:', ', '.join(sorted(x['properties']['shapeName'] for x in f)))"
