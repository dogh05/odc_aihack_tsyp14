# CX Pulse · Orange AI Hackathon 2026 — team Bouchoucha

Measure, understand, prioritise: one pipeline that scores every customer's experience (QoE) and every site's network
(QoS), predicts churn and the reason for the next contact, and a web app (map → governorate → site → customer, executive
dashboard, AI agent) that turns them into a prioritised action plan.

> **Data never leaves the EC2 workspace.** This repository contains code only (`.gitignore` excludes data, outputs,
> models and app tables). Customers, sites and cells are shown by their tokens only.

## Where the code runs

| EC2 instance (name) | Instance ID | Code folder | Data folder |
|---|---|---|---|
| `<WORKSPACE_NAME>` | `<i-XXXXXXXXXXXXXXXXX>` | `/home/ec2-user/odc_aihack_tsyp14` | `/home/ec2-user/cxpulse/data` (synced from S3) |

Workspace: Service Catalog *Orange AI Hackathon - Workspace* v5, Amazon Linux 2023, r6i.xlarge (4 vCPU, 32 GB), 100 GiB.

## Spin up the project

```bash
# 1. code
git clone https://github.com/dogh05/odc_aihack_tsyp14.git ~/odc_aihack_tsyp14 && cd ~/odc_aihack_tsyp14
~/.venvs/odc-hackathon/bin/python -m pip install -r requirements.txt

# 2. data: s3://odc-hackathon-tn-2026-assets/Data/{competition,lot_teams}/  ->  ~/cxpulse/data  (~23 GB, EC2 only)
bash scripts/sync_data.sh

# 3. every result (features, models, submissions, app tables) — about 15 min
./run_all.sh                 # order qos t1 t2 t3 app; or one step: ./run_all.sh t2

# 4. web app (React build + FastAPI on one port)
bash scripts/start_app.sh    # then open http://localhost:8000 (VS Code forwards port 8000)
cat app_data/FIRST_LOGIN.txt # first start: 'admin' account and its random password (EC2 only)
```

**Accounts.** The app requires a login (PBKDF2-hashed passwords, signed 12-hour session cookie, every `/api/*` route
protected). Accounts live in `app_data/users.json` on the workspace, never in git. Manage them with
`~/.venvs/odc-hackathon/bin/python backend/auth.py add <user> <role>` (roles: `direction`, `reseau`,
`service_client`, `marketing` — each opens on its own screen), `list`, `remove <user>`. Light / dark mode in the header.
The last screen, filters and customer are remembered per user; agent conversations are saved per user on the
workspace (`app_data/chats/`, git-ignored) and survive logout, reload and tab changes.

Node.js ≥ 18 and npm (included in the v5 workspace) build the front end; the AI agent uses Amazon Bedrock
(Nova Lite, eu-north-1) through the workspace role — no key needed.

## Repository

```
pipeline/   config.py            paths (CX_DATA, outputs/, models/, app_data/)
            t1_churn.py          T1 · churn model (LightGBM, monthly snapshots)          -> outputs/submission_t1.csv
            t2_typology.py       T2 · contact typology (LightGBM multiclass)              -> outputs/submission_t2.csv
            t3_features.py       T3 · QoE notes per customer (SmartCare + network, DuckDB)
            t3_score.py          T3 · explainable QoE formula                             -> outputs/submission_t3.csv
            qos_network.py       M2 · network score per site from the radio KPIs + forecast + events
            build_app_data.py    tables for the app (governorate of each site by point-in-polygon)
backend/    main.py (FastAPI), store.py (every number shown), agent.py (Bedrock agent + tools)
frontend/   React + Vite + Leaflet + Recharts (Orange palette)
scripts/    sync_data.sh, fetch_geo.sh (geoBoundaries ADM1, CC BY 4.0), start_app.sh
models/     metrics.json — each model's performance on its test period (rules: published)
```

## Method note

**T1 · churn (October).** Churn is a monthly, reversible event, so the same question is asked every month: snapshots
June, July, August (features from data ≤ month *c*, label = churn in *c+1*, all customers) plus September (label =
`churn_oct`). Features: last month, 3-month and full-history means, trends (usage, recharges, SOS), past churn months,
status changes, tenure, contacts with Orange before the cut-off, and the home site's network score (cut-off month, 3-month mean, worst day) and incidents. **Test period:** a model trained on June–August only
is scored on October (never seen) → PR-AUC in `models/metrics.json`. Final model: all snapshots.

**T2 · typology of a contact.** Only information dated before `creation_date`: the contact (product, time, flags),
the customer's earlier contacts (counts, hours since the previous one), the BSS of the previous month (status and
offer changes, usage / recharge / SOS trends), incidents on the home and on the mentioned site in the 7 previous days,
and the **network state of those sites in the 3 days before** (daily QoS score and share of bad KPIs per family from
`qos_network.py` — it separates "slowness" from "connection failure"). LightGBM multiclass, 5 folds grouped by
customer. Weighted F1 penalises always answering the majority code, so class probabilities are rescaled by factors
tuned on out-of-fold predictions; the published F1 is **cross-fitted** (factors tuned on folds 0-2, measured on 3-4
and the reverse), never the in-sample tuned value.

**T3 · QoE score /100 (no ML).** For each customer, every data session, call and busy hour is rated good / degraded /
bad with explicit thresholds (e.g. TCP RTT `dl_rtt_us` ≤ 150 ms mobile / 80 ms Maxbox is good — `dl_delay_ms` is not a
latency); per parameter `note = 100 × (good + 0.5 × degraded) / events`.
`score = Σ wₖ·noteₖ / Σ wₖ` over the parameters measured for the customer.
The weights come from evidence: each parameter was submitted alone and the leaderboard returned its correlation with
November churn. Kept (positive): **contacts with Orange in November 45 %** (+0.083), **data latency 30 %** (+0.043),
**voice calls 25 %** (+0.041). Measured but left out of the score because they move the wrong way (they track heavy
users, not unhappy ones): web −0.058, TCP retransmissions −0.037, throughput −0.032, site incidents −0.032, site busy
hours −0.019. The formula reaches 0.102 (Pearson, public) vs 0.051 for the first 12-parameter version.

**Experiments (score lab).** `./run_all.sh lab t2lab` writes candidate submissions to `outputs/candidates/` and ranks
them locally before any upload: T1 with the same 5-fold CV protocol as the first model (comparable numbers), T2 with the
cross-fitted F1 (3 seeds), T3 with a proxy label (October churn of the same customers). Experiments never overwrite the
submitted files, models or metrics.

**M2 · network score per site.** Each daily 4G/5G KPI of each cell is rated with the dictionary thresholds
(throughput units corrected: 4G daily in Mbit/s, 5G daily in kbit/s); site-day score = mean of its cells; probable cause
= KPI family with the most "bad" ratings (débit, accessibilité, maintien, saturation, couverture radio); recurrence =
weeks < 80 among the last 4. National 4-week forecast = linear trend on the last 12 weeks (indicative, ± 2 sd).

**M10 · priority.** Customers: `0.4 × churn-risk percentile + 0.4 × (1 − QoE/100) + 0.2 × usage-value percentile`.
Sites: `customers with QoE < 65 × (1 + 10 × mean churn risk) × (1 + 0.25 × degraded weeks)`.

**T1 submitted.** Rank blend `0.6 × first model (September snapshot, CV 0.482, leaderboard 0.539) + 0.4 × monthly
snapshots model` → leaderboard **0.551**: two models with different errors average out (`t1_v1.py`, `t1_churn.py`,
`t1_blend.py`; `./run_all.sh t1` rebuilds exactly this file).

**Agent.** Amazon Nova Lite (Bedrock) with tools over `backend/store.py` — the same functions as the screens — so
every number it gives is computed and returned with its source; it is instructed never to invent one.

Association ≠ causation; every model publishes its performance on a test period; no forecast is presented as certain.
