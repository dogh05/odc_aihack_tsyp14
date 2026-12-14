# CX Pulse — T4 · Web app: the 3 challenges together (team Bouchoucha)

Demo video: `CX_Pulse_demo.mp4` (in this folder). Code repository: https://github.com/dogh05/odc_aihack_tsyp14

## EC2 instances holding the final code

| Name | Instance ID | Folder of the code | Region |
|---|---|---|---|
| `<WORKSPACE_NAME>` | `<i-XXXXXXXXXXXXXXXXX>` | `/home/ec2-user/odc_aihack_tsyp14` | eu-north-1 (Stockholm) |

Data (never in the code folder, never in git): `/home/ec2-user/cxpulse/data`, a copy of
`s3://odc-hackathon-tn-2026-assets/Data/competition/` and `s3://odc-hackathon-tn-2026-assets/Data/lot_teams/`.

## Spin up the project

Workspace: Service Catalog *Orange AI Hackathon - Workspace* v5, Amazon Linux 2023 (Python venv
`~/.venvs/odc-hackathon`, Node.js and npm included), r6i.xlarge, 100 GiB.

```bash
cd ~/odc_aihack_tsyp14

# 1. Python dependencies (pandas, numpy, duckdb, lightgbm, scikit-learn, fastapi, uvicorn, boto3)
~/.venvs/odc-hackathon/bin/python -m pip install -r requirements.txt

# 2. data from S3 to the workspace (~23 GB)
bash scripts/sync_data.sh

# 3. every result: network scores, the 3 models / formula, submissions, app tables (~30 min)
./run_all.sh
~/.venvs/odc-hackathon/bin/python scripts/verify.py          # PASS / FAIL checks

# 4. the web app (npm install + build of the React front end on first start, then FastAPI)
bash scripts/start_app.sh
```

* **Port:** 8000 — `http://localhost:8000` (one port: the FastAPI back end also serves the built React app).
* **Login:** the first start creates an `admin` account; its password is in `app_data/FIRST_LOGIN.txt` (workspace only).
  Other accounts: `~/.venvs/odc-hackathon/bin/python backend/auth.py add <user> <role>`
  (roles `direction`, `reseau`, `service_client`, `marketing`).
* **Where it reads the data:** `CX_DATA` (default `~/cxpulse/data`) for the pipeline; the app reads only the tables the
  pipeline writes in `app_data/` (customers, sites, contacts, network series, governorate outlines from geoBoundaries).
* **AI agent:** Amazon Bedrock, Nova Lite (`amazon.nova-lite-v1:0`, eu-north-1), through the workspace role.
* Dependencies to rebuild (not stored in the folder): `frontend/node_modules` (`npm install`), Python packages
  (`requirements.txt`).

## Parts of the project

| Part | Command | Output |
|---|---|---|
| Network score per site (M2) | `./run_all.sh qos` | `outputs/qos_*` |
| T1 churn (blend of 2 LightGBM) | `./run_all.sh t1` | `outputs/submission_t1.csv` |
| T2 typology (LightGBM multiclass) | `./run_all.sh t2` | `outputs/submission_t2.csv` |
| T3 QoE formula v3 | `./run_all.sh t3` | `outputs/submission_t3.csv` |
| App tables | `./run_all.sh app` | `app_data/` |
| Web app + agent | `bash scripts/start_app.sh` | port 8000 |

Leaderboard (public): T1 0.551 · T2 0.3582 · T3 0.1435. Method note: `README.md` of the repository.
