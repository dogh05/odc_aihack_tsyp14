# CX Pulse · Orange AI Hackathon 2026 — team Bouchoucha

**Measure, understand, prioritise.** One reproducible pipeline scores every customer's experience (QoE) and every
site's network (QoS), predicts churn and the reason for the next contact; one web app (map → governorate → site →
customer, executive dashboard, AI agent) turns them into a prioritised action plan for Orange Tunisie's teams.

> **Data never leaves the EC2 workspace.** This repository holds code only: `.gitignore` excludes data, outputs,
> models, app tables, accounts and conversations. Customers, sites and cells appear by their tokens only.

## Results

| Task | Metric | First version | **Final (leaderboard, public)** | What made the difference |
|---|---|---:|---:|---|
| T1 · churn in October | PR-AUC | 0.539 | **0.551** | rank blend of two models with different errors |
| T2 · typology of a contact | weighted F1 | 0.339 | **0.3582** | network state before the contact, "autre" contact history, decision rule tuned for weighted F1 |
| T3 · QoE score /100 | Pearson with churn | 0.051 | **0.1435** | evidence-based weights: probes + matched-pairs proxy |

Each model publishes its performance on a test period in `models/metrics.json` (T1: October, never seen in training;
T2: out-of-fold, customer-disjoint, cross-fitted). `python scripts/verify.py` checks models, metrics, the three
submission files and the app tables before any upload.

## Where the code runs

| EC2 instance (name) | Instance ID | Code folder | Data folder |
|---|---|---|---|
| `version 2` | `i-0c44fd55327db12fe` | `/home/ec2-user/odc_aihack_tsyp14` | `/home/ec2-user/cxpulse/data` (synced from S3) |

Workspace: Service Catalog *Orange AI Hackathon - Workspace* v5 (provisioned product `pp-cblwl2o7ufxak`), Amazon Linux 2023, r6i.xlarge (4 vCPU, 32 GB), 100 GiB.
`bash scripts/fill_instance.sh "<name>"` writes the instance ID and name above (read from the instance itself).

## Spin up the project

```bash
# 1. code + Python dependencies (the v5 workspace venv already has pandas, numpy, boto3)
git clone https://github.com/dogh05/odc_aihack_tsyp14.git ~/odc_aihack_tsyp14 && cd ~/odc_aihack_tsyp14
~/.venvs/odc-hackathon/bin/python -m pip install -r requirements.txt

# 2. data: s3://odc-hackathon-tn-2026-assets/Data/{competition,lot_teams}/ -> ~/cxpulse/data (~23 GB, EC2 only)
bash scripts/sync_data.sh

# 3. every result: features, models, the 3 submissions, app tables (~30 min)
./run_all.sh                  # steps: qos t1 t2 t3 app   (one step: ./run_all.sh t2)
~/.venvs/odc-hackathon/bin/python scripts/verify.py

# 4. web app: React build + FastAPI on one port (rebuilds the front end by itself when its code changed)
bash scripts/start_app.sh     # open http://localhost:8000 (VS Code forwards port 8000)
cat app_data/FIRST_LOGIN.txt  # first start: 'admin' account and its random password (EC2 only)
```

Submissions are written to `outputs/submission_t1.csv`, `submission_t2.csv`, `submission_t3.csv`.
Node.js ≥ 18 + npm (in the v5 workspace) build the front end; the agent calls Amazon Bedrock (Nova Lite, eu-north-1)
through the workspace role — no key. Port: **8000**.

## The web app (T4)

* **Vue exécutive** — scores per usage, product-line × usage matrix, 12-month national network score with calendar
  events, critical incidents and a 4-week forecast, prioritised action plan, predictive KPIs with each model's performance.
* **Zones et segments** — map of the 24 governorates (geoBoundaries outlines); layers: share of customers below 65
  (grid of the spec), network score, complaints per 1 000, November contact rate, churn risk, QoE. Map, legend and
  table share one colour scale; search a governorate by name; drill down governorate → site → pseudonymised customers;
  export a population (written on the workspace, never downloaded) and create an action.
* **Irritants et impacts** — contact families and reasons (T2), complaints per 1 000 customers by governorate,
  churn risk by QoE band.
* **Client** — QoE score and what drives it, churn risk, likely reason of the next contact, recommended action.
* **Agent IA** — Amazon Nova Lite with tools over `backend/store.py` (the same functions as the screens): every number
  is computed and cited with its source; Markdown answers, clickable customer / site tokens, follow-up suggestions;
  conversations saved per user on the workspace.
* **Login and roles** (`direction`, `reseau`, `service_client`, `marketing`: each opens on its own screen):
  PBKDF2-hashed passwords, signed 12-hour session cookie, every `/api/*` route protected.
  Accounts: `~/.venvs/odc-hackathon/bin/python backend/auth.py add <user> <role>` | `list` | `remove <user>`.
  Light (white) / dark mode; each user gets back their last screen, filters and customer.

## Repository

```
pipeline/  config.py            paths (CX_DATA, outputs/, models/, app_data/), metrics.json writer
           qos_network.py       M2 · network score per site and day from the radio KPIs, causes, forecast, events
           t1_v1.py             T1 · first model: September snapshot, 5-fold CV            -> submission_t1_v1.csv
           t1_churn.py          T1 · monthly-snapshot model, tested on October              -> submission_t1_snapshots.csv
           t1_blend.py          T1 · submitted rank blend 0.6 / 0.4                         -> submission_t1.csv
           t2_typology.py       T2 · LightGBM multiclass + weighted-F1 decision rule        -> submission_t2.csv
           t3_features.py       T3 · QoE notes per customer (SmartCare + network, DuckDB)
           t3_probes.py         T3 · extra experience indicators (outgoing calls that connect, web, DNS...)
           t3_score.py          T3 · the explainable formula (v3)                           -> submission_t3.csv
           t3_proxy.py          T3 · matched-pairs local stand-in for the leaderboard
           t1_experiments.py, t1_lab2.py, t3_experiments.py   score labs -> outputs/candidates/ (never the submissions)
           build_app_data.py    app tables (governorate of each site by point in polygon)
backend/   main.py (FastAPI), store.py (every number shown), agent.py (Bedrock + tools), auth.py, chats.py
frontend/  React + Vite + Leaflet + Recharts, Orange palette
scripts/   sync_data.sh, fetch_geo.sh, start_app.sh, verify.py, fill_instance.sh
docs/      T4_DRIVE_README.md (README for the Drive folder), DEMO_SCRIPT.md (demo video), SUBMISSION_CHECKLIST.md
```

## Method note

**T1 · churn in October (PR-AUC 0.551).** Churn is a monthly, reversible event. Model 1 (`t1_v1.py`): LightGBM on the
September snapshot — last month, 3-month and full-history means, usage / recharge / SOS trends, past churn months,
tenure — 5-fold CV PR-AUC 0.482, leaderboard 0.539. Model 2 (`t1_churn.py`): the same question asked every month
(snapshots June, July, August: features ≤ month *c*, label = churn in *c + 1*; plus September), with status changes and
contacts with Orange before the cut-off; **test period**: trained on June–August only, scored on October (never seen).
Submitted: rank blend 0.6 × model 1 + 0.4 × model 2 → **0.551**; 0.5 / 0.5 and 0.7 / 0.3 both scored lower.
`./run_all.sh t1` rebuilds exactly this file. Home-site network features exist (`T1_SITE_FEATURES=1`) but did not
improve the leaderboard, so they are off.

**T2 · typology of a contact (weighted F1 0.3582).** Only information dated **before** `creation_date`: the contact
itself (product, time, flags); the customer's earlier contacts, split into in-scope ones and **"autre" contacts**
(present in the full complaints file but outside the task: information, IVR, admin), with counts and minutes since the
previous one; the BSS of the previous month (status and offer changes, usage / recharge / SOS trends); incidents on the
home and the mentioned site in the 7 previous days; the **network state of those sites in the 3 days before** (daily
QoS score and share of bad KPIs per family). LightGBM multiclass, 5 folds grouped by customer. Weighted F1 penalises
always answering the majority code, so class probabilities are rescaled by factors tuned on out-of-fold predictions; the
published F1 is **cross-fitted** (tuned on folds 0-2, measured on 3-4 and the reverse), never the in-sample value.
Leaderboard: 0.339 → 0.3555 → **0.3582**.

**T3 · QoE score /100, no ML (Pearson 0.1435).** Every data session, call and busy hour is rated good / degraded / bad
with explicit thresholds; per parameter `note = 100 × (good + 0.5 × degraded) / events`;
`score = Σ wₖ·noteₖ / Σ wₖ` over the parameters measured for the customer.

| Parameter | Weight | Why |
|---|---|---|
| Contacts with Orange in **October + November** (0 → 100, 1 → 50, 2+ → 0) | 50 % | the experience the customer declares; an October complaint precedes a November departure |
| Calls that do not fail or drop (network failures) | 25 % | the voice quality actually lived |
| **Outgoing calls that connect** (every failure counted) | 25 % | a line about to go inactive still receives calls but can no longer make them |

How the weights were found, with evidence: (1) each parameter submitted alone ("probe") gives its correlation with
November churn — contacts +0.083, latency +0.043, voice +0.041; web −0.058, TCP retransmissions −0.037, throughput
−0.032, site incidents −0.032, site busy hours −0.019 (they track heavy users, not unhappy ones: left out). (2) Candidate
formulas are ranked on a **matched-pairs proxy** that mimics the hidden set (October churners vs non-churners of the same
product, offer, tenure band and traffic decile; checked against the known leaderboard signs), then confirmed on the
leaderboard. Progression: v1 (12 parameters) 0.051 → v2 (November contacts / latency / voice) 0.102 → **v3 0.1435**.

**M2 · network score per site.** Each daily 4G / 5G KPI of each cell is rated with the dictionary thresholds
(throughput units corrected: 4G daily in Mbit/s, 5G daily in kbit/s); site-day score = mean of its cells; probable cause
= KPI family with the most "bad" ratings; recurrence = weeks below 80 among the last 4; national 4-week forecast = linear
trend on the last 12 weeks (indicative, ± 2 sd).

**M10 · priority.** Customers: `0.4 × churn-risk percentile + 0.4 × (1 − QoE / 100) + 0.2 × usage-value percentile`.
Sites: `customers with QoE < 65 × (1 + 10 × mean churn risk) × (1 + 0.25 × degraded weeks)`.

**Score labs.** `./run_all.sh lab t1lab2 t2lab t2stack t3probe` write candidates to `outputs/candidates/`, each with a
local estimate comparable to the leaderboard (T1: same CV protocol as model 1, blend weights on out-of-sample
predictions; T2: cross-fitted F1; T3: matched-pairs proxy). They never overwrite the submissions, models or metrics.

Association ≠ causation; every model publishes its performance on a test period; no forecast is presented as certain.
