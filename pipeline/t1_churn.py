"""T1 - churn in October 2026 (LightGBM), trained on several monthly snapshots.

Idea: churn is a monthly event, so the same question can be asked every month.
  snapshot c = 2026-06, 07, 08 : features from data <= c  ->  label = churn in month c+1  (all customers)
  snapshot c = 2026-09         : features from data <= 09 ->  label = churn_oct (train.csv)
Test period (published in models/metrics.json): a model trained on the 06-08 snapshots only is scored on
October (train customers), i.e. on a month it has never seen.
Final model: all snapshots, then scores the test customers (features up to September).

Outputs: outputs/submission_t1_snapshots.csv (blended by t1_blend.py), outputs/t1_scores_all.csv, models/t1_lgbm.txt, metrics.json["t1"]
"""
import os
import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from config import COMP, LOT, MODELS, OUT, save_metrics, step

warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)

D = COMP + "t1_churn/"
CAT = ["offer_name", "type_offre", "ligne_pdt", "prgname", "contract_status", "localisation", "entity_type_name"]
TREND = ["revenu_total", "total_recharge", "total_usage_data", "usage_voix", "total_contacts", "total_sos"]
PARAMS = dict(objective="binary", learning_rate=0.03, num_leaves=63, min_child_samples=100,
              feature_fraction=0.7, bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0,
              metric="average_precision", verbose=-1, seed=42)


def midx(m):
    return (m // 100) * 12 + m % 100


def next_month(c):
    return c + 89 if c % 100 == 12 else c + 1


def site_monthly():
    """Network quality of every site per month (qos_network.py) and incidents per site-month: home-site signals."""
    net = None
    if os.path.exists(OUT + "qos_site_daily.csv.gz"):
        q = pd.read_csv(OUT + "qos_site_daily.csv.gz")
        q["month"] = pd.to_datetime(q["day"]).dt.strftime("%Y%m").astype(int)
        net = q.groupby(["site_code", "month"]).agg(qos=("score", "mean"), qos_worst_day=("score", "min")).reset_index()
    inc = pd.read_csv(LOT + "incidents/incidents_sites_2026.csv")
    inc["month"] = pd.to_datetime(inc["date_debut"], errors="coerce", format="mixed").dt.strftime("%Y%m")
    inc = inc.dropna(subset=["month"]).assign(month=lambda d: d["month"].astype(int))
    inc = inc.groupby(["site_code", "month"])["incident_id"].nunique().rename("incidents").reset_index()
    return net, inc


def features(bss, contacts, cutoff, net=None, inc=None):
    """One row per customer, using only months <= cutoff and contacts before the end of the cutoff month."""
    b = bss[bss["month"] <= cutoff]
    ci = midx(cutoff)
    num = [c for c in b.columns if c not in CAT + ["month", "midx", "msisdn", "site", "entity_name"]
           and pd.api.types.is_numeric_dtype(b[c])]
    g = b.groupby("msisdn")
    last = g.tail(1).set_index("msisdn")
    F = last[num].add_prefix("last_")
    for c in CAT:
        F["last_" + c] = last[c]
    F["months_since_last_row"] = ci - last["midx"]
    F["n_months"] = g.size()
    F["months_since_first_row"] = ci - g["midx"].min()
    F = F.join(g[num].mean().add_prefix("all_mean_"))
    g3 = b[b["midx"] > ci - 3].groupby("msisdn")
    F = F.join(g3[num].mean().add_prefix("m3_mean_"))
    F["m3_n"] = g3.size()
    for c in TREND:
        F["ratio_last_vs_all_" + c] = F["last_" + c] / (F["all_mean_" + c].abs() + 1e-6)
        F["diff_m3_vs_all_" + c] = F["m3_mean_" + c] - F["all_mean_" + c]
    F["churn_sum"] = g["churn_any"].sum()
    F["churn_m3_sum"] = g3["churn_any"].sum()
    F["months_since_churn"] = ci - b[b["churn_any"] == 1].groupby("msisdn")["midx"].max()
    F["status_changes"] = g["contract_status"].agg(lambda s: (s != s.shift()).sum() - 1)
    F["flag30_sum"] = g["flag_30"].sum()
    # complaints / contacts known before the end of the cutoff month
    end = pd.Timestamp(year=next_month(cutoff) // 100, month=next_month(cutoff) % 100, day=1)
    k = contacts[contacts["t"] < end]
    age = (end - k["t"]).dt.days
    F["contacts_30d"] = k[age <= 30].groupby("msisdn").size()
    F["contacts_90d"] = k[age <= 90].groupby("msisdn").size()
    F["contacts_all"] = k.groupby("msisdn").size()
    F["days_since_contact"] = age.groupby(k["msisdn"]).min()
    for c in ["contacts_30d", "contacts_90d", "contacts_all"]:
        F[c] = F[c].fillna(0)
    # home site network quality and incidents (cutoff month and the 3 months up to it)
    home = last["site"].rename("site_code").reset_index()
    if net is not None:
        n = net[(midx(net["month"]) <= midx(cutoff)) & (midx(net["month"]) > midx(cutoff) - 3)]
        cur = n[n["month"] == cutoff].set_index("site_code")
        m3 = n.groupby("site_code")[["qos", "qos_worst_day"]].agg({"qos": "mean", "qos_worst_day": "min"})
        h = home.join(cur[["qos", "qos_worst_day"]].add_prefix("site_last_"), on="site_code")
        h = h.join(m3.add_prefix("site_3m_"), on="site_code").set_index("msisdn")
        for c in ["site_last_qos", "site_last_qos_worst_day", "site_3m_qos", "site_3m_qos_worst_day"]:
            F[c] = h[c]
        F["site_qos_drop"] = F["site_last_qos"] - F["site_3m_qos"]
    if inc is not None:
        i_cur = inc[inc["month"] == cutoff].set_index("site_code")["incidents"]
        i_3m = inc[(midx(inc["month"]) <= midx(cutoff)) & (midx(inc["month"]) > midx(cutoff) - 3)].groupby("site_code")["incidents"].sum()
        F["site_incidents_last"] = home.set_index("msisdn")["site_code"].map(i_cur).fillna(0)
        F["site_incidents_3m"] = home.set_index("msisdn")["site_code"].map(i_3m).fillna(0)
    return F


def to_matrix(F, ids, cats):
    X = F.reindex(ids).reset_index(drop=True)
    for c in CAT:
        X["last_" + c] = pd.Categorical(X["last_" + c], categories=cats[c])
    return X


def main():
    step("Loading BSS history and contacts...")
    bss = pd.read_csv(D + "bss_history.csv", low_memory=False)
    train = pd.read_csv(D + "train.csv")
    test = pd.read_csv(D + "test.csv")
    bss["midx"] = midx(bss["month"])
    bss["churn_any"] = ((bss["churn_max"].fillna(0) > 0) | (bss["churn_mobile"].fillna(0) > 0)).astype(int)
    bss = bss.sort_values(["msisdn", "month"])
    contacts = pd.concat([pd.read_csv(LOT + f"reclamations/reclamations_{p}_2026.csv",
                                      usecols=["msisdn", "creation_date"]) for p in ("mobile", "maxbox")])
    contacts["t"] = pd.to_datetime(contacts["creation_date"], errors="coerce", format="mixed")
    contacts = contacts.dropna(subset=["t"])
    # home-site network features: off by default so that run_all.sh reproduces the submitted T1 exactly;
    # T1_SITE_FEATURES=1 switches them on (experiment)
    net, inc = site_monthly() if os.environ.get("T1_SITE_FEATURES") == "1" else (None, None)
    step("home-site network features: " + ("on" if net is not None else "off (T1_SITE_FEATURES=1 to enable)"))
    cats = {c: pd.Categorical(bss[c].dropna().astype(str).unique()).categories for c in CAT}
    for c in CAT:
        bss[c] = bss[c].astype(str).where(bss[c].notna())

    # ----------------------------------------------------------- snapshots
    snaps = []
    for c in (202606, 202607, 202608):
        nxt = bss[bss["month"] == next_month(c)][["msisdn", "churn_any"]]
        present = bss[bss["month"] <= c]["msisdn"].unique()
        nxt = nxt[nxt["msisdn"].isin(present)]
        F = features(bss, contacts, c, net, inc)
        snaps.append((c, to_matrix(F, nxt["msisdn"], cats), nxt["churn_any"].values))
        step(f"snapshot {c}: {len(nxt):,} customers, churn next month {nxt['churn_any'].mean():.2%}")
    F9 = features(bss, contacts, 202609, net, inc)
    X9 = to_matrix(F9, train["msisdn"], cats)
    y9 = train["churn_oct"].values
    Xt = to_matrix(F9, test["msisdn"], cats)
    step(f"snapshot 202609 (train.csv, October label): {len(X9):,} customers, churn {y9.mean():.2%} | "
         f"{X9.shape[1]} features")

    # ----------------------------------------------------------- test period: October, never seen
    Xh = pd.concat([s[1] for s in snaps], ignore_index=True)
    yh = np.concatenate([s[2] for s in snaps])
    m_hist = lgb.train(PARAMS, lgb.Dataset(Xh, yh), 3000, valid_sets=[lgb.Dataset(X9, y9)],
                       callbacks=[lgb.early_stopping(200, verbose=False)])
    p_oct = m_hist.predict(X9, num_iteration=m_hist.best_iteration)
    ap, auc = average_precision_score(y9, p_oct), roc_auc_score(y9, p_oct)
    step(f"TEST PERIOD October (model trained on Jun-Aug snapshots): PR-AUC={ap:.4f}  ROC-AUC={auc:.4f}  "
         f"({m_hist.best_iteration} trees; random = {y9.mean():.4f})")

    # ----------------------------------------------------------- final model: every snapshot
    n_trees = int(m_hist.best_iteration * 1.15) + 20
    Xa = pd.concat([Xh, X9], ignore_index=True)
    ya = np.concatenate([yh, y9])
    final = lgb.train(PARAMS, lgb.Dataset(Xa, ya), n_trees)
    final.save_model(MODELS + "t1_lgbm.txt")
    p_test = final.predict(Xt)

    sub = pd.read_csv(D + "sample_submission.csv")[["msisdn"]].merge(
        pd.DataFrame({"msisdn": test["msisdn"], "score": p_test}), on="msisdn", how="left")
    sub["score"] = sub["score"].fillna(y9.mean())
    sub.to_csv(OUT + "submission_t1_snapshots.csv", index=False)
    # churn risk for the app: out-of-time scores for train customers, final model for test customers
    pd.concat([pd.DataFrame({"msisdn": train["msisdn"], "churn_risk": p_oct, "set": "train"}),
               pd.DataFrame({"msisdn": test["msisdn"], "churn_risk": p_test, "set": "test"})]
              ).to_csv(OUT + "t1_scores_all.csv", index=False)

    imp = pd.Series(final.feature_importance("gain"), index=Xa.columns)
    imp = (imp / imp.sum()).sort_values(ascending=False)
    save_metrics("t1", {"model": "LightGBM, monthly snapshots Jun-Sep 2026",
                        "test_period": "October 2026 (train customers), model trained on Jun-Aug only",
                        "pr_auc": round(ap, 4), "roc_auc": round(auc, 4), "churn_rate_observed": round(y9.mean(), 4),
                        "churn_rate_predicted_test": round(float(p_test.mean()), 4), "trees": n_trees,
                        "top_features": {k: round(v, 3) for k, v in imp.head(10).items()}})
    step(f"Saved {OUT}submission_t1_snapshots.csv ({len(sub):,} rows) and {MODELS}t1_lgbm.txt")
    print("\nTop 15 features:\n" + imp.head(15).round(3).to_string())


if __name__ == "__main__":
    main()
