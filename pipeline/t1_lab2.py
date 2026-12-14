"""T1 lab 2 - diverse models + blend weights optimised on out-of-sample predictions (no leaderboard guessing).

Out-of-sample predictions available for every train customer (October label):
  v1    : first model, 5-fold CV on the September snapshot          (t1_v1.py   -> outputs/t1_v1_oof.csv)
  snap  : monthly-snapshot model trained on Jun-Aug, scored on Oct  (t1_churn.py -> t1_scores_all.csv, set=train)
  reg   : regularised LightGBM on the richer September features     (same folds as v1)
  prod  : one LightGBM per product line (Mobile / Maxbox churn are different mechanisms)
  et    : ExtraTrees (another model family -> different errors)
Blend = weighted mean of percentile ranks; weights searched on a 0.1 grid to maximise out-of-sample PR-AUC.
The current submission (0.6 v1 + 0.4 snap, leaderboard 0.551) is measured the same way: that is the yardstick.
Run after ./run_all.sh t1 :  python pipeline/t1_lab2.py      -> outputs/candidates/t1_lab2_best.csv
"""
import itertools
import os

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import average_precision_score as ap
from sklearn.model_selection import StratifiedKFold

import t1_churn as T
from config import COMP, LOT, OUT, step

CAND = OUT + "candidates/"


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
    F = T.features(bss, contacts, 202609)
    X, Xt = T.to_matrix(F, train["msisdn"], cats), T.to_matrix(F, test["msisdn"], cats)
    y = train["churn_oct"].values
    folds = list(StratifiedKFold(5, shuffle=True, random_state=42).split(X, y))
    oof, pt = {}, {}

    def lgb_cv(name, params, Xa, Xb, rows=None):
        o, p = np.zeros(len(Xa)), np.zeros(len(Xb))
        for a, b in folds:
            m = lgb.train(params, lgb.Dataset(Xa.iloc[a], y[a]), 5000, valid_sets=[lgb.Dataset(Xa.iloc[b], y[b])],
                          callbacks=[lgb.early_stopping(300, verbose=False)])
            o[b] = m.predict(Xa.iloc[b], num_iteration=m.best_iteration)
            p += m.predict(Xb, num_iteration=m.best_iteration) / 5
        return o, p

    reg = {**T.PARAMS, "learning_rate": 0.02, "num_leaves": 31, "min_child_samples": 200, "feature_fraction": 0.5,
           "lambda_l2": 10.0, "min_gain_to_split": 0.01}
    oof["reg"], pt["reg"] = lgb_cv("reg", reg, X, Xt)
    step(f"reg   : out-of-sample PR-AUC {ap(y, oof['reg']):.4f}")

    # one model per product line (same folds, rows restricted)
    o, p = np.zeros(len(X)), np.zeros(len(Xt))
    prod_tr, prod_te = train["ligne_pdt"].values, test["ligne_pdt"].values
    for prod in np.unique(prod_tr):
        r, rt = prod_tr == prod, prod_te == prod
        for a, b in folds:
            a2, b2 = a[r[a]], b[r[b]]
            if y[a2].sum() < 20:
                continue
            m = lgb.train({**reg, "seed": 7}, lgb.Dataset(X.iloc[a2], y[a2]), 5000,
                          valid_sets=[lgb.Dataset(X.iloc[b2], y[b2])], callbacks=[lgb.early_stopping(300, verbose=False)])
            o[b2] = m.predict(X.iloc[b2], num_iteration=m.best_iteration)
            if rt.any():
                p[rt] += m.predict(Xt[rt], num_iteration=m.best_iteration) / 5
    oof["prod"], pt["prod"] = o, p
    step(f"prod  : out-of-sample PR-AUC {ap(y, oof['prod']):.4f}")

    # ExtraTrees on numeric features (median-filled)
    num = [c for c in X.columns if pd.api.types.is_numeric_dtype(X[c])]
    med = X[num].median()
    Xn, Xtn = X[num].fillna(med).clip(-1e12, 1e12), Xt[num].fillna(med).clip(-1e12, 1e12)
    o, p = np.zeros(len(X)), np.zeros(len(Xt))
    for a, b in folds:
        et = ExtraTreesClassifier(n_estimators=400, min_samples_leaf=30, max_features=0.3, n_jobs=-1, random_state=42,
                                  class_weight="balanced_subsample").fit(Xn.iloc[a], y[a])
        o[b] = et.predict_proba(Xn.iloc[b])[:, 1]
        p += et.predict_proba(Xtn)[:, 1] / 5
    oof["et"], pt["et"] = o, p
    step(f"et    : out-of-sample PR-AUC {ap(y, oof['et']):.4f}")

    # existing models: v1 (CV) and snapshots (trained Jun-Aug, scored on October)
    v1o = train[["msisdn"]].merge(pd.read_csv(OUT + "t1_v1_oof.csv"), on="msisdn", how="left")["oof"].values
    sn = pd.read_csv(OUT + "t1_scores_all.csv")
    sno = train[["msisdn"]].merge(sn[sn["set"] == "train"], on="msisdn", how="left")["churn_risk"].values
    oof["v1"], oof["snap"] = v1o, sno
    tv1 = test[["msisdn"]].merge(pd.read_csv(OUT + "submission_t1_v1.csv"), on="msisdn", how="left")["score"].values
    tsn = test[["msisdn"]].merge(pd.read_csv(OUT + "submission_t1_snapshots.csv"), on="msisdn", how="left")["score"].values
    pt["v1"], pt["snap"] = tv1, tsn
    for k in ("v1", "snap"):
        step(f"{k:<6}: out-of-sample PR-AUC {ap(y, np.nan_to_num(oof[k], nan=np.nanmean(oof[k]))):.4f}")

    R = {k: pd.Series(v).fillna(pd.Series(v).mean()).rank(pct=True).values for k, v in oof.items()}
    RT = {k: pd.Series(v).fillna(pd.Series(v).mean()).rank(pct=True).values for k, v in pt.items()}
    cur = ap(y, 0.6 * R["v1"] + 0.4 * R["snap"])
    print(f"\nYARDSTICK current submission 0.6 v1 + 0.4 snap: out-of-sample PR-AUC {cur:.4f}  (leaderboard 0.551)")
    names = list(R)
    best, best_w = cur, {"v1": 0.6, "snap": 0.4}
    grid = np.round(np.arange(0, 1.01, 0.1), 1)
    for w in itertools.product(grid, repeat=len(names)):
        if abs(sum(w) - 1) > 1e-9:
            continue
        sc = ap(y, sum(wi * R[n] for wi, n in zip(w, names)))
        if sc > best + 1e-6:
            best, best_w = sc, {n: float(wi) for n, wi in zip(names, w) if wi > 0}
    print(f"BEST blend {best_w}: out-of-sample PR-AUC {best:.4f}  (gain {best - cur:+.4f})")
    s = sum(wi * RT[n] for n, wi in best_w.items())
    sample = pd.read_csv(D + "sample_submission.csv")[["msisdn"]]
    out = sample.merge(pd.DataFrame({"msisdn": test["msisdn"], "score": s}), on="msisdn", how="left").fillna(0.5)
    out.to_csv(CAND + "t1_lab2_best.csv", index=False)
    verdict = "UPLOAD t1_lab2_best.csv" if best - cur >= 0.010 else "NO UPLOAD (gain < 0.010: back to the planner)"
    print(f">> VERIFIER: {verdict}")


if __name__ == "__main__":
    main()
