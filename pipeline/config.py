"""Paths shared by every pipeline step.

Code lives in this repository; data stays on the EC2 workspace (never in git):
  CX_DATA  (default ~/cxpulse/data)  <- synced from s3://odc-hackathon-tn-2026-assets/Data/
  outputs/, models/, app_data/       <- created inside the repository folder, git-ignored
"""
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/"
DATA = os.path.expanduser(os.environ.get("CX_DATA", "~/cxpulse/data")).rstrip("/") + "/"
LOT = DATA + "lot_teams/"
COMP = DATA + "competition/"
OUT = ROOT + "outputs/"
MODELS = ROOT + "models/"
APP = ROOT + "app_data/"
for d in (OUT, MODELS, APP):
    os.makedirs(d, exist_ok=True)

_T0 = time.time()


def step(msg):
    print(f"[{time.time() - _T0:6.0f}s] {msg}", flush=True)


def save_metrics(task, values):
    """models/metrics.json keeps each model's performance on its test period (rules: publish it)."""
    path = MODELS + "metrics.json"
    m = json.load(open(path)) if os.path.exists(path) else {}
    m[task] = {**m.get(task, {}), **values, "updated": time.strftime("%Y-%m-%d %H:%M")}
    json.dump(m, open(path, "w"), indent=2)
