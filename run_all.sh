#!/usr/bin/env bash
# Reproduces every result from the S3 data: features, models, submissions, app tables.
#   ./run_all.sh            all steps          ./run_all.sh t1        one step (qos t1 t2 t3 app)
#   ./run_all.sh lab t2lab  score experiments -> outputs/candidates/ (never overwrite the submissions)
set -euo pipefail
cd "$(dirname "$0")"
PY="${PY:-$HOME/.venvs/odc-hackathon/bin/python}"
STEPS="${*:-qos t1 t2 t3 app}"
for s in $STEPS; do
  echo "================ $s"
  case $s in
    t1)  $PY pipeline/t1_v1.py && $PY pipeline/t1_churn.py && $PY pipeline/t1_blend.py ;;
    t2)  $PY pipeline/t2_typology.py ;;
    t3)  $PY pipeline/t3_features.py && $PY pipeline/t3_probes.py && $PY pipeline/t3_score.py ;;
    qos) $PY pipeline/qos_network.py ;;
    t3probe) $PY pipeline/t3_probes.py ;;                                       # new T3 indicators as probes
    t1lab2) $PY pipeline/t1_lab2.py ;;
    t2stack) T2_STACK=1 $PY pipeline/t2_typology.py ;;                            # T2 two-stage candidate                                          # T1 diverse models + optimised blend
    lab)   $PY pipeline/t1_experiments.py && $PY pipeline/t3_experiments.py ;;      # candidates, ranked locally
    t2lab) T2_SEEDS=42,7,2026 $PY pipeline/t2_typology.py ;;                      # T2 3-seed candidate
    app) [ -f app_data/tun_adm1.geojson ] || bash scripts/fetch_geo.sh; $PY pipeline/build_app_data.py ;;
    *)   echo "unknown step $s"; exit 1 ;;
  esac || { echo "!!!! step '$s' FAILED - stopping (see the error above)"; exit 1; }
done
echo "Submissions in outputs/: $(ls outputs/submission_*.csv 2>/dev/null | xargs -n1 basename | tr '\n' ' ')"
