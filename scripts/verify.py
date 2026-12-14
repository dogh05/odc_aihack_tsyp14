"""Checks everything before submitting: models, metrics, the 3 submission files, the app tables.

Run on EC2:  ~/.venvs/odc-hackathon/bin/python scripts/verify.py
Prints only PASS / WARN / FAIL lines and aggregated numbers (no customer rows): safe to share.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
from config import APP, COMP, MODELS, OUT  # noqa: E402

OLD = os.path.expanduser("~/cxpulse/")  # first submissions (baseline scripts), if still there
res = {"PASS": 0, "WARN": 0, "FAIL": 0}


def check(ok, msg, warn=False):
    tag = "PASS" if ok else ("WARN" if warn else "FAIL")
    res[tag] += 1
    print(f"  [{tag}] {msg}")
    return ok


def head(t):
    print(f"\n=== {t}")


# ------------------------------------------------------------------ models and metrics
head("Models and published metrics (models/metrics.json)")
m = json.load(open(MODELS + "metrics.json")) if os.path.exists(MODELS + "metrics.json") else {}
check(bool(m), "metrics.json exists")
t1 = m.get("t1", {})
if check("pr_auc" in t1, "T1 metrics present"):
    print(f"        T1 test period: {t1.get('test_period')}")
    print(f"        PR-AUC {t1['pr_auc']} | ROC-AUC {t1['roc_auc']} | churn observed {t1['churn_rate_observed']} "
          f"| predicted (test) {t1['churn_rate_predicted_test']} | {t1.get('trees')} trees | updated {t1.get('updated')}")
    check(t1["pr_auc"] > 5 * t1["churn_rate_observed"], "T1 PR-AUC well above random (> 5x the churn rate)")
    check(0.3 < t1["churn_rate_predicted_test"] / max(t1["churn_rate_observed"], 1e-9) < 3,
          "T1 predicted churn rate in a plausible range of the observed one", warn=True)
    print("        top features:", ", ".join(list(t1.get("top_features", {}))[:6]))
t2 = m.get("t2", {})
if check("weighted_f1" in t2, "T2 metrics present"):
    print(f"        T2 weighted F1 (honest, cross-fitted) {t2['weighted_f1']} | argmax {t2.get('weighted_f1_argmax')} "
          f"| constant {t2.get('baseline_constant')} | decision {t2.get('decision')} | {t2.get('classes')} classes | updated {t2.get('updated')}")
    check(t2["weighted_f1"] > t2.get("baseline_constant", 0) + 0.05, "T2 clearly beats the constant answer")
    print("        top features:", ", ".join(list(t2.get("top_features", {}))[:8]))
t3 = m.get("t3", {})
check("weights" in t3, f"T3 formula recorded: weights {t3.get('weights')}")
for f in ["t1_lgbm.txt"] + [f"t2_lgbm_fold{i}.txt" for i in range(5)]:
    check(os.path.exists(MODELS + f), f"model file {f}")
try:
    import lightgbm as lgb
    b = lgb.Booster(model_file=MODELS + "t1_lgbm.txt")
    check(b.num_trees() > 10, f"T1 model loads ({b.num_trees()} trees, {b.num_feature()} features)")
except Exception as e:
    check(False, f"T1 model loads: {e}")


# ------------------------------------------------------------------ submissions
def sub_check(name, sample, key, col, kind):
    head(f"Submission {name}")
    p = OUT + name
    if not check(os.path.exists(p), f"{name} exists"):
        return None
    s, smp = pd.read_csv(p), pd.read_csv(sample)
    check(list(s.columns) == [key, col], f"columns are {key},{col} (found {list(s.columns)})")
    check(len(s) == len(smp), f"{len(s):,} rows = sample's {len(smp):,}")
    check(s[key].is_unique, "no duplicate id")
    check(set(s[key]) == set(smp[key]), "same ids as the sample submission")
    check(s[col].notna().all(), "no empty value")
    if kind == "prob":
        v = s[col]
        check(v.between(0, 1).all(), f"scores in [0,1] (min {v.min():.4f}, max {v.max():.4f})")
        check(v.nunique() > 100, f"scores vary ({v.nunique():,} distinct values, mean {v.mean():.4f})")
    elif kind == "qoe":
        v = s[col]
        check(v.between(0, 100).all(), f"scores in [0,100] (min {v.min():.1f}, max {v.max():.1f})")
        check(v.std() > 1, f"scores vary (mean {v.mean():.1f}, sd {v.std():.1f}, <65: {(v < 65).mean():.1%})")
    else:
        codes = s[col].astype(str).str.split("-").str[0]
        ty = pd.read_csv(COMP + "t2_typology/typologies.csv").iloc[:, 0].astype(str).str.split("-").str[0].str.strip()
        check(codes.isin(set(ty)).all(), f"every code exists in typologies.csv ({codes.nunique()} distinct codes predicted)")
        share = codes.value_counts(normalize=True)
        check(share.iloc[0] < 0.9, f"not a constant answer (most frequent {share.index[0]} = {share.iloc[0]:.1%})")
        print("        predicted shares:", ", ".join(f"{k} {v:.1%}" for k, v in share.head(6).items()))
    return s


s1 = sub_check("submission_t1.csv", COMP + "t1_churn/sample_submission.csv", "msisdn", "score", "prob")
s2 = sub_check("submission_t2.csv", COMP + "t2_typology/sample_submission.csv", "contact_id", "typologie", "code")
s3 = sub_check("submission_t3.csv", COMP + "t3_segmentation/sample_submission.csv", "msisdn", "score", "qoe")

head("Comparison with the first submissions (~/cxpulse), when present")
for name, s, key, col in [("submission_t1.csv", s1, "msisdn", "score"), ("submission_t2.csv", s2, "contact_id", "typologie"),
                          ("t3/submission_t3.csv", s3, "msisdn", "score")]:
    p = OLD + name
    if s is None or not os.path.exists(p):
        print(f"  [----] {name}: no old file to compare")
        continue
    o = pd.read_csv(p).merge(s, on=key, suffixes=("_old", "_new"))
    if col == "typologie":
        agree = (o["typologie_old"].astype(str).str[:6] == o["typologie_new"].astype(str).str[:6]).mean()
        print(f"  [info] T2 new vs old: same code for {agree:.1%} of contacts")
    else:
        r = o[[f"{col}_old", f"{col}_new"]].corr(method="spearman").iloc[0, 1]
        print(f"  [info] {name} new vs old: rank correlation {r:.3f} (1 = same ranking)")
        check(r > 0.3, f"{name} new ranking consistent with the old one", warn=True)

# ------------------------------------------------------------------ app tables
head("Web app tables (app_data/)")
for f in ["customers.csv.gz", "sites.csv", "contacts.csv.gz", "qos_national_daily.csv", "qos_forecast.json",
          "events.json", "gov_weekly.csv", "metrics.json", "tun_adm1.geojson"]:
    check(os.path.exists(APP + f), f"{f}")
if os.path.exists(APP + "customers.csv.gz"):
    c = pd.read_csv(APP + "customers.csv.gz", usecols=["gov", "qoe_score", "churn_risk", "site_code"], low_memory=False)
    govs = sorted(set(c["gov"].dropna()) - {"inconnu"})
    check(len(govs) >= 20, f"{len(govs)} governorates with customers")
    check(c["churn_risk"].notna().mean() > 0.5, f"churn risk known for {c['churn_risk'].notna().mean():.1%} of app customers")
    check(c["site_code"].notna().mean() > 0.7, f"home site known for {c['site_code'].notna().mean():.1%}")
    print(f"        {len(c):,} customers | unknown location {(c['gov'] == 'inconnu').mean():.1%}")
if os.path.exists(APP + "tun_adm1.geojson"):
    n = len(json.load(open(APP + "tun_adm1.geojson"))["features"])
    check(n == 24, f"map outlines: {n} governorates (24 expected)")
check(os.path.exists(APP + "users.json"), "login accounts exist (app_data/users.json)", warn=True)
check(os.path.isdir(os.path.join(APP, "..", "frontend", "dist")), "React app built (frontend/dist)", warn=True)

print(f"\nRESULT: {res['PASS']} PASS, {res['WARN']} WARN, {res['FAIL']} FAIL")
