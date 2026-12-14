#!/usr/bin/env bash
# Writes this EC2 instance's ID (read from the instance metadata) and its name into README.md and docs/T4_DRIVE_README.md.
#   bash scripts/fill_instance.sh "<name of the workspace>"     (name = the one given when launching the product)
set -euo pipefail
cd "$(dirname "$0")/.."
NAME="${1:-}"
TOKEN=$(curl -s -m 3 -X PUT "http://169.254.169.254/latest/api/token" -H "X-aws-ec2-metadata-token-ttl-seconds: 60" || true)
ID=$(curl -s -m 3 -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/instance-id || true)
[[ "$ID" =~ ^i-[0-9a-f]{8,17}$ ]] || { echo "could not read the instance ID (run this on the EC2 workspace)"; exit 1; }
[ -z "$NAME" ] && { echo "usage: bash scripts/fill_instance.sh \"<workspace name>\"   (instance ID found: $ID)"; exit 1; }
SAFE_NAME=$(printf '%s' "$NAME" | tr -cd 'A-Za-z0-9 _.-')   # no character that could break the replacement
sed -i "s|<i-XXXXXXXXXXXXXXXXX>|$ID|g; s|<WORKSPACE_NAME>|$SAFE_NAME|g" README.md docs/T4_DRIVE_README.md
echo "filled: $SAFE_NAME, $ID"
echo "line for the hub (T4 -> EC2 instances):  $SAFE_NAME, $ID"
