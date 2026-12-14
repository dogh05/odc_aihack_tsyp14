"""T2 - typology of a contact (LightGBM multiclass, no text).

Only information dated BEFORE each contact's creation_date is used: the contact itself, the customer's
earlier contacts, the BSS of the previous month, incidents on the home site in the 7 days before.
Test period (metrics.json): 5-fold cross-validation grouped by customer (train and test customers are disjoint).
Outputs: outputs/submission_t2.csv, outputs/t2_preds_all.csv, models/t2_lgbm_fold*.txt, metrics.json["t2"]
"""
import os

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupKFold

from config import COMP, LOT as L, MODELS, OUT, save_metrics, step

D = COMP + "t2_typology/"
THREADS = 4


def to_dt(s):
    return pd.to_datetime(s, errors="coerce", format="mixed")


step("Loading contacts...")
train = pd.read_csv(D + "train.csv")
test = pd.read_csv(D + "test.csv")
train["code"] = train["typologie"].astype(str).str.split("-").str[0].str.strip()
task = pd.concat([train.assign(is_train=1), test.assign(is_train=0)], ignore_index=True)
task["t"] = to_dt(task["creation_date"])
step(f"train {len(train):,} | test {len(test):,} | dates parsed {task['t'].notna().mean():.1%} "
     f"({task['t'].min()} -> {task['t'].max()})")

allc = pd.concat([pd.read_csv(L + f"reclamations/reclamations_{p}_2026.csv",
                              usecols=["contact_id", "msisdn", "creation_date"])
                  for p in ("mobile", "maxbox")], ignore_index=True)
allc["t"] = to_dt(allc["creation_date"])
allc = allc.dropna(subset=["t"]).sort_values(["msisdn", "t"])

# history of the customer strictly before the contact
step("Contact history features...")
hist = allc[["msisdn", "t"]].copy()
# a contact in the full complaints file but in neither T2 train nor test is an "autre" contact
# (information, IVR, admin): the task leaves them out, but they are part of the customer's story before a contact
hist["autre"] = (~allc["contact_id"].isin(task["contact_id"])).values
X = task[["contact_id", "msisdn", "t"]].copy()
X["_ord"] = np.arange(len(X))
m = X.merge(hist, on="msisdn", how="left", suffixes=("", "_h"))
dt_days = (m["t"] - m["t_h"]).dt.total_seconds() / 86400
m["prev"] = dt_days > 0
for w in (1, 7, 30, 3650):
    m[f"n_prev_{w}d"] = m["prev"] & (dt_days <= w)
m["gap"] = dt_days.where(m["prev"])
for kind, mask in (("autre", m["autre"] == True), ("scope", m["autre"] == False)):  # noqa: E712
    for w in (1, 7, 30):
        m[f"n_prev_{kind}_{w}d"] = m["prev"] & mask & (dt_days <= w)
    m[f"gap_{kind}"] = dt_days.where(m["prev"] & mask)
g = m.groupby("_ord")
H = g[[f"n_prev_{w}d" for w in (1, 7, 30, 3650)]].sum()
H["days_since_prev"] = g["gap"].min()
H["hours_since_prev"] = 24 * H["days_since_prev"]
H["n_same_day_before"] = g["n_prev_1d"].sum()
for kind in ("autre", "scope"):
    for w in (1, 7, 30):
        H[f"n_prev_{kind}_{w}d"] = g[f"n_prev_{kind}_{w}d"].sum()
    H[f"hours_since_prev_{kind}"] = 24 * g[f"gap_{kind}"].min()
H["minutes_since_prev"] = 1440 * H["days_since_prev"]
H = H.rename(columns={"n_prev_3650d": "n_prev_all"})
X = X.join(H, on="_ord")

F = pd.DataFrame(index=task.index)
F["product"] = task["product"]
F["hour"] = task["t"].dt.hour
F["weekday"] = task["t"].dt.weekday
F["day"] = task["t"].dt.day
F["month"] = task["t"].dt.month
F["mois_crm_lag"] = (pd.to_numeric(task["mois_crm"], errors="coerce") % 100) - F["month"]
F["plusieurs_lignes"] = pd.to_numeric(task["plusieurs_lignes"], errors="coerce")
F["site_mentionne"] = task["site_mentionne"].notna().astype(int)
for c in ["n_prev_1d", "n_prev_7d", "n_prev_30d", "n_prev_all", "days_since_prev", "hours_since_prev",
          "minutes_since_prev"] + [f"n_prev_{k}_{w}d" for k in ("autre", "scope") for w in (1, 7, 30)] + \
         ["hours_since_prev_autre", "hours_since_prev_scope"]:
    F[c] = X[c].values
F["minute_of_day"] = task["t"].dt.hour * 60 + task["t"].dt.minute
F["is_weekend"] = (task["t"].dt.weekday >= 5).astype(int)

# ---------------------------------------------------------------- BSS of the previous month
step("BSS of the month before each contact...")
bss_cols = ["month", "msisdn", "life_time", "offer_name", "type_offre", "prgname", "contract_status",
            "flag_30", "churn_max", "churn_mobile", "site", "total_usage_data", "usage_voix",
            "total_contacts", "total_recharge", "total_sos", "total_option", "revenu_total", "contrat_change"]
bss = pd.concat([pd.read_csv(L + f"bss/bss_{p}_2026.csv", usecols=lambda c: c in bss_cols, low_memory=False)
                 for p in ("mobile", "maxbox")], ignore_index=True)
bss = bss.sort_values(["msisdn", "month"])
for c in ["total_usage_data", "usage_voix", "total_recharge", "total_contacts"]:
    if c in bss:
        prev = bss.groupby("msisdn")[c].shift(1)
        bss[f"{c}_trend"] = bss[c] / (prev.abs() + 1e-6)
bss["churn_any"] = ((bss.get("churn_max", 0).fillna(0) > 0) | (bss.get("churn_mobile", 0).fillna(0) > 0)).astype(int)
bss["churn_sum_to_date"] = bss.groupby("msisdn")["churn_any"].cumsum()
gb = bss.groupby("msisdn")
bss["status_changed"] = (bss["contract_status"] != gb["contract_status"].shift(1)).astype(int)
bss["offer_changed"] = (bss["offer_name"] != gb["offer_name"].shift(1)).astype(int)
bss["sos_trend"] = bss["total_sos"] / (gb["total_sos"].shift(1).abs() + 1e-6)
bss["months_active_so_far"] = gb.cumcount() + 1

ym = task["t"].dt.year * 100 + task["t"].dt.month
prev_month = np.where(ym % 100 == 1, ym - 89, ym - 1)  # 202601 -> 202512
key = pd.DataFrame({"msisdn": task["msisdn"], "month": prev_month})
B = key.merge(bss, on=["msisdn", "month"], how="left").drop(columns=["msisdn", "month"])
B.index = task.index
site = B.pop("site")
for c in B.columns:
    F["bss_" + c] = B[c]

# ---------------------------------------------------------------- incidents on the home site
step("Incidents on the home site in the 7 days before...")
inc = pd.read_csv(L + "incidents/incidents_sites_2026.csv")
inc["d"] = to_dt(inc["date_debut"])
k = pd.DataFrame({"_ord": np.arange(len(task)), "site_code": site.values, "t": task["t"].values})
k = k.dropna(subset=["site_code"]).merge(inc[["site_code", "incident_id", "d"]], on="site_code")
lag = (k["t"] - k["d"]).dt.total_seconds() / 86400
k["inc_7d"] = (lag > 0) & (lag <= 7)
k["inc_1d"] = (lag > 0) & (lag <= 1)
I = k.groupby("_ord")[["inc_7d", "inc_1d"]].sum()
F["inc_home_7d"] = I["inc_7d"].reindex(range(len(task))).fillna(0).values
F["inc_home_1d"] = I["inc_1d"].reindex(range(len(task))).fillna(0).values
F["site_mentionne_is_home"] = (task["site_mentionne"].values == site.values).astype(int)
km = pd.DataFrame({"_ord": np.arange(len(task)), "site_code": task["site_mentionne"].values, "t": task["t"].values})
km = km.dropna(subset=["site_code"]).merge(inc[["site_code", "incident_id", "d"]], on="site_code")
lagm = (km["t"] - km["d"]).dt.total_seconds() / 86400
km["inc_m7"] = (lagm > 0) & (lagm <= 7)
F["inc_mentioned_7d"] = km.groupby("_ord")["inc_m7"].sum().reindex(range(len(task))).fillna(0).values

# ---------------------------------------------------------------- network state of the site in the 3 days before
qd = OUT + "qos_site_daily.csv.gz"
if os.path.exists(qd):
    step("Network score of the home / mentioned site in the 3 days before...")
    q = pd.read_csv(qd)
    q["day"] = pd.to_datetime(q["day"]).dt.normalize()
    fams = [c for c in q.columns if c.startswith("bad_")]
    for who, codes in (("home", site.values), ("ment", task["site_mentionne"].values)):
        base = pd.DataFrame({"_ord": np.arange(len(task)), "site_code": codes, "d0": task["t"].dt.normalize().values})
        base = base.dropna(subset=["site_code", "d0"])
        rows = pd.concat([base.assign(day=base["d0"] - pd.Timedelta(days=k)) for k in (1, 2, 3)])
        rows = rows.merge(q, on=["site_code", "day"], how="inner")
        agg = rows.groupby("_ord").agg(**{f"qos3d_{who}": ("score", "mean"), f"qos3d_{who}_min": ("score", "min")},
                                       **{f"{f}_3d_{who}": (f, "mean") for f in fams})
        for c in agg.columns:
            F[c] = agg[c].reindex(range(len(task))).values
else:
    step("(no outputs/qos_site_daily.csv.gz: run ./run_all.sh qos first to add the network features)")

for c in F.columns:
    if not pd.api.types.is_numeric_dtype(F[c]) and not pd.api.types.is_bool_dtype(F[c]):
        F[c] = F[c].astype("category")

# ---------------------------------------------------------------- model
tr = task["is_train"].values == 1
Xtr, Xte = F[tr].reset_index(drop=True), F[~tr].reset_index(drop=True)
codes = train["code"].values
counts = pd.Series(codes).value_counts()
keep = counts[counts >= 10].index  # rare codes -> merged (they weigh ~nothing in weighted F1)
y_lab = np.where(pd.Series(codes).isin(keep), codes, "RARE")
classes = np.array(sorted(set(y_lab)))
y = np.searchsorted(classes, y_lab)
top = counts.index[0]
step(f"{Xtr.shape[1]} features | {len(classes)} classes | most frequent: {top} ({counts.iloc[0] / len(codes):.1%})")

params = dict(objective="multiclass", num_class=len(classes), learning_rate=0.04, num_leaves=48,
              min_child_samples=25, feature_fraction=0.7, bagging_fraction=0.8, bagging_freq=1,
              lambda_l2=1.0, verbose=-1, num_threads=THREADS, seed=42)
oof = np.zeros((len(Xtr), len(classes)))
pte = np.zeros((len(Xte), len(classes)))
imp = pd.Series(0.0, index=Xtr.columns)
gkf = GroupKFold(n_splits=5)
# T2_SEEDS="42,7,2026" averages several seeds per fold (less variance); T2_LR overrides the learning rate.
SEEDS = [int(x) for x in os.environ.get("T2_SEEDS", "42").split(",")]
if os.environ.get("T2_LR"):
    params["learning_rate"] = float(os.environ["T2_LR"])
EXPERIMENT = len(SEEDS) > 1 or bool(os.environ.get("T2_LR")) or os.environ.get("T2_EXPERIMENT") == "1"  # experiments never touch the official outputs
STACK = os.environ.get("T2_STACK") == "1"
EXPERIMENT = EXPERIMENT or STACK


def fit_cv(Xa, Xb, save=True):
    """5 folds grouped by customer: out-of-fold probabilities for train, mean of the folds for test."""
    o, p = np.zeros((len(Xa), len(classes))), np.zeros((len(Xb), len(classes)))
    im = pd.Series(0.0, index=Xa.columns)
    for f, (a, b) in enumerate(gkf.split(Xa, y, groups=train["msisdn"])):
        for seed in SEEDS:
            mdl = lgb.train({**params, "seed": seed}, lgb.Dataset(Xa.iloc[a], y[a]), 4000,
                            valid_sets=[lgb.Dataset(Xa.iloc[b], y[b])],
                            callbacks=[lgb.early_stopping(100, verbose=False)])
            o[b] += mdl.predict(Xa.iloc[b], num_iteration=mdl.best_iteration) / len(SEEDS)
            p += mdl.predict(Xb, num_iteration=mdl.best_iteration) / (5 * len(SEEDS))
            im += pd.Series(mdl.feature_importance("gain"), index=Xa.columns)
        if save and not EXPERIMENT:
            mdl.save_model(MODELS + f"t2_lgbm_fold{f}.txt")
        pred_b = np.where(classes[o[b].argmax(1)] == "RARE", top, classes[o[b].argmax(1)])
        step(f"  fold {f}: weighted F1 = {f1_score(codes[b], pred_b, average='weighted'):.4f} "
             f"({mdl.best_iteration} trees)")
    return o, p, im


oof, pte, imp = fit_cv(Xtr, Xte)

if STACK:
    # Stage 2: what the stage-1 model predicted for the customer's EARLIER contacts (strictly before this one).
    # Train contacts carry out-of-fold predictions (a model that never saw this customer), test contacts the test
    # predictions: both are computed from information dated before the contact -> same situation in train and test.
    step("Stage 2: predicted type of the customer's earlier contacts...")
    P = np.vstack([oof, pte])                      # rows in task order (train rows, then test rows)
    fam = pd.Series(classes).str[:3]
    keep_cls = list(pd.Series(codes).value_counts().index[:15])
    cols = [np.where(classes == c)[0][0] for c in keep_cls if c in classes]
    Z = pd.DataFrame(P[:, cols], columns=[f"p_{classes[c]}" for c in cols])
    for fm in ("RET", "REC", "RES"):
        Z[f"p_fam_{fm}"] = P[:, np.where(fam == fm)[0]].sum(1) if (fam == fm).any() else 0.0
    order = task.assign(_i=np.arange(len(task))).sort_values(["msisdn", "t", "_i"])
    Zs = Z.iloc[order["_i"].values].reset_index(drop=True)
    g_ = order["msisdn"].values
    same_prev = np.r_[False, g_[1:] == g_[:-1]] & np.r_[False, order["t"].values[1:] > order["t"].values[:-1]]
    prev1 = Zs.shift(1)
    prev1.loc[~same_prev, :] = np.nan                # only the same customer's strictly earlier contact
    # sum / count over STRICTLY earlier contacts: contacts with the very same timestamp are excluded too
    tt = order["t"].values
    blk = [g_, tt]
    csum = Zs.groupby(g_).cumsum().groupby(blk).transform("last") - Zs.groupby(blk).transform("sum")
    one = pd.Series(1.0, index=Zs.index)
    cnt = one.groupby(g_).cumsum().groupby(blk).transform("last") - one.groupby(blk).transform("sum")
    mean_prev = csum.div(cnt.replace(0, np.nan), axis=0)
    S2 = pd.concat([prev1.add_prefix("prev1_"), mean_prev.add_prefix("prevmean_")], axis=1)
    S2.index = order["_i"].values
    S2 = S2.sort_index()
    Xtr2 = pd.concat([Xtr, S2.iloc[:len(Xtr)].reset_index(drop=True)], axis=1)
    Xte2 = pd.concat([Xte, S2.iloc[len(Xtr):].reset_index(drop=True)], axis=1)
    stage1 = f1_score(codes, np.where(classes[oof.argmax(1)] == "RARE", top, classes[oof.argmax(1)]), average="weighted")
    step(f"stage 1 argmax F1 {stage1:.4f} | stage 2 with {S2.shape[1]} extra features "
         f"(earlier contact known for {prev1.iloc[:, 0].notna().mean():.0%} of contacts)")
    oof, pte, imp = fit_cv(Xtr2, Xte2, save=False)


# weighted F1: rescale each class probability by a factor tuned on out-of-fold predictions.
# Honest estimate: tune on the customers of folds A, measure on folds B (and the reverse) -> "cross-fitted" F1.
def tune(idx, rounds=2):
    sc = np.ones(len(classes))
    def f(sc_):
        lab = classes[(oof[idx] * sc_).argmax(1)]
        return f1_score(codes[idx], np.where(lab == "RARE", top, lab), average="weighted")
    for _ in range(rounds):
        for j in range(len(classes)):
            best, best_s = f(sc), sc[j]
            for m_ in (0.5, 0.7, 0.85, 1.15, 1.4, 2.0):
                sc[j] = best_s * m_
                v = f(sc)
                if v > best + 1e-4:
                    best, best_s = v, sc[j]
            sc[j] = best_s
    return sc


def decode(p, sc=None):
    lab = classes[(p * (scale if sc is None else sc)).argmax(1)]
    return np.where(lab == "RARE", top, lab)


fold_of = np.zeros(len(Xtr), dtype=int)
for f, (_, b) in enumerate(gkf.split(Xtr, y, groups=train["msisdn"])):
    fold_of[b] = f
A, B = np.where(fold_of < 3)[0], np.where(fold_of >= 3)[0]
scale = np.ones(len(classes))
base_f1 = f1_score(codes, decode(oof), average="weighted")
cross = (f1_score(codes[B], decode(oof[B], tune(A)), average="weighted") * len(B)
         + f1_score(codes[A], decode(oof[A], tune(B)), average="weighted") * len(A)) / len(codes)
scale = tune(np.arange(len(codes)))  # final factors: all out-of-fold predictions
use_tuned = cross > base_f1 + 0.002
if not use_tuned:
    scale = np.ones(len(classes))
print(f"Decision rule: argmax {base_f1:.4f} | tuned, cross-fitted (honest) {cross:.4f} -> "
      f"{'tuned factors kept' if use_tuned else 'argmax kept'}")
f1_cv = cross if use_tuned else base_f1  # honest number (never the in-sample tuned score)
const = f1_score(codes, np.full(len(codes), top), average="weighted")
print(f"\nCross-validated weighted F1 (honest): {f1_cv:.4f}   (always '{top}' = {const:.4f})")

sub = pd.DataFrame({"contact_id": test["contact_id"], "typologie": decode(pte)})
if EXPERIMENT:  # never overwrite the submitted file with an experiment
    os.makedirs(OUT + "candidates", exist_ok=True)
    name = f"t2_{'stack_' if STACK else ''}seeds{len(SEEDS)}_lr{params['learning_rate']}_f1_{f1_cv:.4f}.csv"
    sub.to_csv(OUT + "candidates/" + name, index=False)
    print(f">> EXPERIMENT saved to outputs/candidates/{name} (current submission_t2.csv untouched)")
else:
    sub.to_csv(OUT + "submission_t2.csv", index=False)
if not EXPERIMENT:
  pd.concat([pd.DataFrame({"contact_id": train["contact_id"], "msisdn": train["msisdn"], "creation_date": train["creation_date"],
                         "pred_code": decode(oof), "proba": oof.max(1), "true_code": codes, "set": "train"}),
           pd.DataFrame({"contact_id": test["contact_id"], "msisdn": test["msisdn"], "creation_date": test["creation_date"],
                         "pred_code": decode(pte), "proba": pte.max(1), "true_code": None, "set": "test"})]
          ).to_csv(OUT + "t2_preds_all.csv", index=False)
imp = (imp / imp.sum()).sort_values(ascending=False)
if not EXPERIMENT:
  np.save(MODELS + "t2_classes.npy", classes)
  np.save(MODELS + "t2_scale.npy", scale)
  save_metrics("t2", {"model": "LightGBM multiclass, 5 folds grouped by customer", "test_period": "out-of-fold (customer-disjoint)",
                    "weighted_f1": round(f1_cv, 4), "leaderboard_public": {"v1_baseline": 0.339, "v2_network_bss": 0.3555,
                    "v3_autre_contacts_history": 0.3582}, "weighted_f1_argmax": round(base_f1, 4), "decision": "tuned" if use_tuned else "argmax", "baseline_constant": round(const, 4),
                    "classes": int(len(classes)), "top_features": {k: round(v, 3) for k, v in imp.head(10).items()}})
print(f"Saved {OUT}submission_t2.csv ({len(sub):,} rows)")
print("\nPredicted code shares (test):")
print(sub["typologie"].value_counts(normalize=True).head(10).round(3).to_string())
print("\nTop 15 features:")
print(imp.head(15).round(3).to_string())
step("Done")
