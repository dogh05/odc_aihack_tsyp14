# CX Pulse — T4 · Web app: the 3 challenges together

**Team Bouchoucha · Orange AI Hackathon 2026**
Demo video: `CX_Pulse_demo.mp4` (in this folder) · Code repository: https://github.com/dogh05/odc_aihack_tsyp14

## 1. EC2 instance holding the final code

| Name | Instance ID | Folder of the code | Region |
|---|---|---|---|
| version 2 | i-0c44fd55327db12fe | `/home/ec2-user/odc_aihack_tsyp14` | eu-north-1 (Stockholm) |

* Service Catalog provisioned product: `pp-cblwl2o7ufxak` (*Orange AI Hackathon - Workspace*, v5)
* Machine: Amazon Linux 2023 · r6i.xlarge (4 vCPU, 32 GB RAM) · 100 GiB disk · user `ec2-user`
* Data (never in the code folder, never in git): `/home/ec2-user/cxpulse/data`, a copy of
  `s3://odc-hackathon-tn-2026-assets/Data/competition/` and `s3://odc-hackathon-tn-2026-assets/Data/lot_teams/`

## 2. Spin up the project

The v5 workspace already provides the Python virtual environment `~/.venvs/odc-hackathon`, Node.js and npm.

```bash
cd /home/ec2-user/odc_aihack_tsyp14

# 1. Python dependencies: pandas, numpy, duckdb, lightgbm, scikit-learn, fastapi, uvicorn, boto3
~/.venvs/odc-hackathon/bin/python -m pip install -r requirements.txt

# 2. data from S3 to the workspace (~23 GB) - skip if /home/ec2-user/cxpulse/data is already there
bash scripts/sync_data.sh

# 3. every result: network scores, models, the 3 submissions, app tables (~30 min)
./run_all.sh
~/.venvs/odc-hackathon/bin/python scripts/verify.py        # PASS / FAIL checks

# 4. web app: installs and builds the React front end on first start, then starts the API
bash scripts/start_app.sh
```

* **Port: 8000** — open `http://localhost:8000` (one port: FastAPI serves the API and the built React app).
* **Login:** the first start creates an `admin` account; its password is written in `app_data/FIRST_LOGIN.txt`
  (on the workspace only). More accounts: `~/.venvs/odc-hackathon/bin/python backend/auth.py add <user> <role>`
  with role `direction`, `reseau`, `service_client` or `marketing`.
* **Where it reads the data:** the pipeline reads `CX_DATA` (default `/home/ec2-user/cxpulse/data`, i.e. the S3 paths
  above); the web app reads only the tables the pipeline writes in `app_data/`.
* **AI agent:** Amazon Bedrock, Nova Lite (`amazon.nova-lite-v1:0`, eu-north-1), through the workspace role — no key.
* **Dependencies to rebuild** (not stored in the folder): `frontend/node_modules` (`npm install`, done by
  `start_app.sh`) and the Python packages of `requirements.txt`.

## 3. Parts of the project

| Part | Command | Output |
|---|---|---|
| Network score per site (M2) | `./run_all.sh qos` | `outputs/qos_*` |
| T1 churn — blend of 2 LightGBM models | `./run_all.sh t1` | `outputs/submission_t1.csv` |
| T2 typology — LightGBM multiclass | `./run_all.sh t2` | `outputs/submission_t2.csv` |
| T3 QoE — explainable formula v3 | `./run_all.sh t3` | `outputs/submission_t3.csv` |
| Web app tables | `./run_all.sh app` | `app_data/` |
| Web app + AI agent | `bash scripts/start_app.sh` | port 8000 |

## 4. What the web app shows

* **Vue exécutive** — scores per usage, product-line × usage matrix, 12-month network score with events and a 4-week
  forecast, prioritised action plan, predictive KPIs with each model's performance.
* **Zones et segments** — map of the 24 governorates; layers: share of customers below 65, network score, complaints
  per 1 000, churn risk…; drill-down governorate → site → pseudonymised customers; export (on the workspace) and actions.
* **Irritants et impacts** — contact reasons (T2), complaints per 1 000 customers, churn risk by experience band.
* **Client** — QoE score and its drivers, churn risk, likely reason of the next contact, recommended action.
* **Agent IA** — answers only with numbers computed by the pipeline and cites the source; conversations saved per user.

## 5. Results (public leaderboard)

| T1 churn · PR-AUC | T2 typology · weighted F1 | T3 QoE · Pearson |
|---|---|---|
| **0.551** | **0.3582** | **0.1435** |

Method note: `README.md` of the repository. Customers, sites and cells appear only as tokens (`MSI_…`, `Zxx_####`).
