"""T1 lab: candidate submissions ranked by a local estimate before any upload.

Local estimate = 5-fold CV PR-AUC on the September snapshot (October labels), the same protocol as t1_v1.py
(CV 0.482 -> leaderboard 0.539), so the numbers are comparable.
  sept_plus : September snapshot only (what works best on the leaderboard) + the richer features of t1_churn.py
              (contacts with Orange, status changes, optional home-site network), 3 seeds x 5 folds
Candidates (outputs/candidates/t1_*.csv) are rank blends of v1, sept_plus and the monthly-snapshot model.
Run after ./run_all.sh t1:   python pipeline/t1_experiments.py
"""
import os

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from sklearn.model_selection import StratifiedKFold

import t1_churn as T
from config import COMP, LOT, OUT, step

CAND = OUT + "candidates/"
SEEDS = [42, 7, 2026]


def rank(s):
    return s.rank(pct=True)


def main():
    os.makedirs(CAND, exist_ok=True)
    D = COMP + "t1_churn/"
    bss = pd.read_csv(D + "bss_history.csv", low_memory=False)
    train, test = pd.read_csv(D + "train.csv"), pd.read_csv(D + "test.csv")
    bss["midx"] = T.midx(bss["month"])
    bss["churn_any"] = ((bss["churn_max"].fillna(0) > 0) | (bss["churn_mobile"].fillna(0) > 0)).astype(int)
    bss = bss.sort_values(["msisdn", "month"])
    contacts = pd.concat([pd.read_csv(LOT + f"reclamations/reclamations_{p}_2026.csv", usecols=["msisdn", "creation_date"])
                          for p in ("mobile", "maxbox")])
    contacts["t"] = pd.to_datetime(contacts["creation_date"], errors="coerce", format="mixed")
    contacts = contacts.dropna(subset=["t"])
    cats = {c: pd.Categorical(bss[c].dropna().astype(str).unique()).categories for c in T.CAT}
    for c in T.CAT:
        bss[c] = bss[c].astype(str).where(bss[c].notna())

    results = {}
    for name, use_site in (("sept_plus", False), ("sept_plus_site", True)):
        net, inc = T.site_monthly() if use_site else (None, None)
        if use_site and net is None:
            step("skip sept_plus_site: run ./run_all.sh qos first")
            continue
        F = T.features(bss, contacts, 202609, net, inc)
        X, y, Xt = T.to_matrix(F, train["msisdn"], cats), train["churn_oct"].values, T.to_matrix(F, test["msisdn"], cats)
        oof, pt = np.zeros(len(X)), np.zeros(len(Xt))
        for seed in SEEDS:
            p = {**T.PARAMS, "seed": seed, "min_child_samples": 50}
            for a, b in StratifiedKFold(5, shuffle=True, random_state=seed).split(X, y):
                m = lgb.train(p, lgb.Dataset(X.iloc[a], y[a]), 4000, valid_sets=[lgb.Dataset(X.iloc[b], y[b])],
                              callbacks=[lgb.early_stopping(200, verbose=False)])
                oof[b] += m.predict(X.iloc[b], num_iteration=m.best_iteration) / len(SEEDS)
                pt += m.predict(Xt, num_iteration=m.best_iteration) / (5 * len(SEEDS))
        ap = average_precision_score(y, oof)
        results[name] = ap
        step(f"{name}: CV PR-AUC {ap:.4f}   (t1_v1 = 0.4823 with the same protocol)")
        pd.DataFrame({"msisdn": test["msisdn"], "score": pt}).to_csv(CAND + f"t1_raw_{name}.csv", index=False)

    v1 = pd.read_csv(OUT + "submission_t1_v1.csv").set_index("msisdn")["score"]
    snap = pd.read_csv(OUT + "submission_t1_snapshots.csv").set_index("msisdn")["score"]
    parts = {"v1": rank(v1), "snap": rank(snap)}
    for name in results:
        parts[name] = rank(pd.read_csv(CAND + f"t1_raw_{name}.csv").set_index("msisdn")["score"])
    best = max(results, key=results.get) if results else None
    blends = {"A_v1_.5_snap_.5": {"v1": .5, "snap": .5}, "B_v1_.7_snap_.3": {"v1": .7, "snap": .3}}
    if best:
        blends.update({f"C_{best}_.6_snap_.4": {best: .6, "snap": .4},
                       f"D_v1_.4_{best}_.3_snap_.3": {"v1": .4, best: .3, "snap": .3},
                       f"E_{best}_alone": {best: 1.0}})
    sample = pd.read_csv(D + "sample_submission.csv")[["msisdn"]]
    print("\nCandidates (submitted today: 0.6 v1 + 0.4 snap = 0.551 on the leaderboard):")
    for name, w in blends.items():
        s = sum(wt * parts[k].reindex(sample["msisdn"]).fillna(0.5).values for k, wt in w.items())
        sample.assign(score=s).to_csv(CAND + f"t1_{name}.csv", index=False)
        print(f"  outputs/candidates/t1_{name}.csv")
    if best and results[best] > 0.4823 + 0.005:
        print(f"\n>> {best} beats v1 locally ({results[best]:.4f} vs 0.4823): upload C first, then D.")
    else:
        print("\n>> no clear local gain over v1: upload A and B only (blend weights).")


if __name__ == "__main__":
    main()
