#!/usr/bin/env bash
# Copies the hackathon data from S3 to the EC2 workspace (never to a laptop, never to git).
set -euo pipefail
DEST="${CX_DATA:-$HOME/cxpulse/data}"
B="s3://odc-hackathon-tn-2026-assets/Data"
aws s3 sync "$B/competition/" "$DEST/competition/" --region eu-north-1 --only-show-errors
aws s3 sync "$B/lot_teams/" "$DEST/lot_teams/" --region eu-north-1 --only-show-errors
du -sh "$DEST"/*
