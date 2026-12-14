"""T1 v1 - the first model (leaderboard 0.539): LightGBM on the September snapshot only, 5-fold CV.

Kept as-is because the submitted T1 blends it with the multi-month model (t1_blend.py).
Output: outputs/submission_t1_v1.csv
"""
import time

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from sklearn.model_selection import StratifiedKFold

from config import COMP, OUT

D = COMP + "t1_churn/"
CUTOFF = 202609  # last month available for test customers -> never use October
t0 = time.time()
# ---------------------------------------------------------------- load
print("Loading data...")
bss = pd.read_csv(D + "bss_history.csv", low_memory=False)
train = pd.read_csv(D + "train.csv")
test = pd.read_csv(D + "test.csv")
print("bss", bss.shape, "train", train.shape, "test", test.shape)

bss = bss[bss["month"] <= CUTOFF].copy()  # drop October rows (they hold the answer)
bss["midx"] = (bss["month"] // 100) * 12 + bss["month"] % 100
cut_idx = (CUTOFF // 100) * 12 + CUTOFF % 100
bss["churn_any"] = ((bss["churn_max"].fillna(0) > 0) | (bss["churn_mobile"].fillna(0) > 0)).astype(int)

cat_cols = ["offer_name", "type_offre", "ligne_pdt", "prgname", "contract_status",
            "localisation", "entity_type_name"]
skip = {"month", "midx", "msisdn"}
num_cols = [c for c in bss.columns
            if c not in skip and c not in cat_cols and pd.api.types.is_numeric_dtype(bss[c])]

# ---------------------------------------------------------------- features
print("Building features...")
bss = bss.sort_values(["msisdn", "midx"])
g = bss.groupby("msisdn")

last = g.tail(1).set_index("msisdn")
F = last[num_cols].add_prefix("last_")
for c in cat_cols:
    F["last_" + c] = last[c]
F["months_since_last_row"] = cut_idx - last["midx"]
F["n_months"] = g.size()
F["months_since_first_row"] = cut_idx - g["midx"].min()

F = F.join(g[num_cols].mean().add_prefix("all_mean_"))
g3 = bss[bss["midx"] > cut_idx - 3].groupby("msisdn")
F = F.join(g3[num_cols].mean().add_prefix("m3_mean_"))
F["m3_n"] = g3.size()

for c in ["revenu_total", "total_recharge", "total_usage_data", "usage_voix",
          "total_contacts", "total_sos"]:
    F["ratio_last_vs_all_" + c] = F["last_" + c] / (F["all_mean_" + c].abs() + 1e-6)
    F["diff_m3_vs_all_" + c] = F["m3_mean_" + c] - F["all_mean_" + c]

# past churn is a strong signal (churn is monthly and reversible)
F["churn_sum"] = g["churn_any"].sum()
F["churn_max_sum"] = g["churn_max"].sum()
F["churn_mobile_sum"] = g["churn_mobile"].sum()
F["churn_m3_sum"] = g3["churn_any"].sum()
F["months_since_churn"] = cut_idx - bss[bss["churn_any"] == 1].groupby("msisdn")["midx"].max()
F["flag30_sum"] = g["flag_30"].sum()

for c in cat_cols:
    F["last_" + c] = F["last_" + c].astype("category")

X = train[["msisdn"]].join(F, on="msisdn").drop(columns="msisdn")
Xt = test[["msisdn"]].join(F, on="msisdn").drop(columns="msisdn")
cats = pd.Categorical(pd.concat([train["ligne_pdt"], test["ligne_pdt"]])).categories
X["ligne_pdt_file"] = pd.Categorical(train["ligne_pdt"], categories=cats)
Xt["ligne_pdt_file"] = pd.Categorical(test["ligne_pdt"], categories=cats)
y = train["churn_oct"].values

print(f"{X.shape[1]} features | train customers with BSS history: {X['n_months'].notna().mean():.1%}"
      f" | test: {Xt['n_months'].notna().mean():.1%} | churn rate {y.mean():.4f}")

# ---------------------------------------------------------------- model
params = dict(objective="binary", learning_rate=0.03, num_leaves=63, min_child_samples=50,
              feature_fraction=0.7, bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0,
              metric="average_precision", verbose=-1, seed=42)
oof = np.zeros(len(X))
pred = np.zeros(len(Xt))
imp = pd.Series(0.0, index=X.columns)
skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
for k, (tr, va) in enumerate(skf.split(X, y)):
    m = lgb.train(params, lgb.Dataset(X.iloc[tr], y[tr]), num_boost_round=5000,
                  valid_sets=[lgb.Dataset(X.iloc[va], y[va])],
                  callbacks=[lgb.early_stopping(200, verbose=False)])
    oof[va] = m.predict(X.iloc[va], num_iteration=m.best_iteration)
    pred += m.predict(Xt, num_iteration=m.best_iteration) / skf.n_splits
    imp += pd.Series(m.feature_importance("gain"), index=X.columns)
    print(f"  fold {k}: PR-AUC = {average_precision_score(y[va], oof[va]):.4f}  ({m.best_iteration} trees)")

print(f"\nCross-validated PR-AUC: {average_precision_score(y, oof):.4f}   (random guess = {y.mean():.4f})")

# ---------------------------------------------------------------- save
sub = pd.read_csv(D + "sample_submission.csv")[["msisdn"]]
sub = sub.merge(pd.DataFrame({"msisdn": test["msisdn"], "score": pred}), on="msisdn", how="left")
sub["score"] = sub["score"].fillna(y.mean())
sub.to_csv(OUT + "submission_t1_v1.csv", index=False)
pd.DataFrame({"msisdn": train["msisdn"], "oof": oof}).to_csv(OUT + "t1_v1_oof.csv", index=False)  # for blend weights
print(f"Saved {OUT}submission_t1_v1.csv  ({len(sub)} rows)")

print("\nTop 20 features (importance):")
print((imp / imp.sum()).sort_values(ascending=False).head(20).round(3).to_string())
print(f"\nDone in {time.time() - t0:.0f} s")
