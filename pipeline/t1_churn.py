"""T1 - churn in October 2026 (LightGBM), trained on several monthly snapshots.

Idea: churn is a monthly event, so the same question can be asked every month.
  snapshot c = 2026-06, 07, 08 : features from data <= c  ->  label = churn in month c+1  (all customers)
  snapshot c = 2026-09         : features from data <= 09 ->  label = churn_oct (train.csv)
Test period (published in models/metrics.json): a model trained on the 06-08 snapshots only is scored on
October (train customers), i.e. on a month it has never seen.
Final model: all snapshots, then scores the test customers (features up to September).

Outputs: outputs/submission_t1.csv, outputs/t1_scores_all.csv, models/t1_lgbm.txt, metrics.json["t1"]
"""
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


def features(bss, contacts, cutoff):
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
    cats = {c: pd.Categorical(bss[c].dropna().astype(str).unique()).categories for c in CAT}
    for c in CAT:
        bss[c] = bss[c].astype(str).where(bss[c].notna())

    # ----------------------------------------------------------- snapshots
    snaps = []
    for c in (202606, 202607, 202608):
        nxt = bss[bss["month"] == next_month(c)][["msisdn", "churn_any"]]
        present = bss[bss["month"] <= c]["msisdn"].unique()
        nxt = nxt[nxt["msisdn"].isin(present)]
        F = features(bss, contacts, c)
        snaps.append((c, to_matrix(F, nxt["msisdn"], cats), nxt["churn_any"].values))
        step(f"snapshot {c}: {len(nxt):,} customers, churn next month {nxt['churn_any'].mean():.2%}")
    F9 = features(bss, contacts, 202609)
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
    sub.to_csv(OUT + "submission_t1.csv", index=False)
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
    step(f"Saved {OUT}submission_t1.csv ({len(sub):,} rows) and {MODELS}t1_lgbm.txt")
    print("\nTop 15 features:\n" + imp.head(15).round(3).to_string())


if __name__ == "__main__":
    main()
