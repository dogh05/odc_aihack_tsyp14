#!/usr/bin/env bash
# Reproduces every result from the S3 data: features, models, submissions, app tables.
#   ./run_all.sh            all steps          ./run_all.sh t1        one step (t1 t2 t3 qos app)
set -euo pipefail
cd "$(dirname "$0")"
PY="${PY:-$HOME/.venvs/odc-hackathon/bin/python}"
STEPS="${*:-qos t1 t2 t3 app}"
for s in $STEPS; do
  echo "================ $s"
  case $s in
    t1)  $PY pipeline/t1_v1.py && $PY pipeline/t1_churn.py && $PY pipeline/t1_blend.py ;;
    t2)  $PY pipeline/t2_typology.py ;;
    t3)  $PY pipeline/t3_features.py && $PY pipeline/t3_score.py ;;
    qos) $PY pipeline/qos_network.py ;;
    app) [ -f app_data/tun_adm1.geojson ] || bash scripts/fetch_geo.sh; $PY pipeline/build_app_data.py ;;
    *)   echo "unknown step $s"; exit 1 ;;
  esac
done
echo "Submissions in outputs/: $(ls outputs/submission_*.csv 2>/dev/null | xargs -n1 basename | tr '\n' ' ')"
