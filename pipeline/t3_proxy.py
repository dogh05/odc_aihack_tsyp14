"""Local stand-in for the T3 leaderboard: matched pairs, like the hidden set.

The hidden set pairs each November churner with a non-churner of the same product, offer, tenure and traffic. Without
pairing, an October proxy is biased (churners are less active -> fewer contacts / failures -> higher scores: v2 scored
-0.024 unpaired vs +0.102 on the leaderboard). Here every October churner is paired with a random non-churner in the
same cell (product x offer x tenure band x traffic decile) and the Pearson / Spearman are computed on those pairs,
sign flipped like the leaderboard (higher = better).
"""
import duckdb
import numpy as np
import pandas as pd

from config import LOT


def labels_and_profile():
    con = duckdb.connect()
    return con.execute(f"""
      SELECT msisdn,
             max(CASE WHEN TRY_CAST(churn_max AS DOUBLE) > 0 OR TRY_CAST(churn_mobile AS DOUBLE) > 0 THEN 1 ELSE 0 END) AS churn_oct,
             any_value(offer_name) AS offer, max(TRY_CAST(life_time AS DOUBLE)) AS tenure
      FROM read_csv('{LOT}bss/*.csv', header=true, all_varchar=true, union_by_name=true, ignore_errors=true)
      WHERE TRY_CAST(month AS INT) = 202610 GROUP BY msisdn""").df()


def build_pairs(notes, seed=0):
    """notes: DataFrame with msisdn, product, up_sessions, calls. Returns the msisdn list of the pairs and labels."""
    d = notes[["msisdn", "product", "up_sessions", "calls"]].merge(labels_and_profile(), on="msisdn", how="inner")
    d["traffic"] = d["up_sessions"].fillna(0) + d["calls"].fillna(0)
    d = d[d["traffic"] > 0].copy()  # the hidden set only holds customers with QoE data
    d["tbin"] = pd.cut(d["tenure"].fillna(0), [-1, 6, 12, 24, 1e9], labels=False)
    d["vbin"] = d.groupby("product")["traffic"].transform(lambda s: pd.qcut(s.rank(method="first"), 10, labels=False))
    rng = np.random.default_rng(seed)
    keep = []
    for _, g in d.groupby(["product", "offer", "tbin", "vbin"], dropna=False):
        ch, no = g[g["churn_oct"] == 1], g[g["churn_oct"] == 0]
        k = min(len(ch), len(no))
        if k:
            keep += list(ch["msisdn"].sample(k, random_state=int(rng.integers(1e9))))
            keep += list(no["msisdn"].sample(k, random_state=int(rng.integers(1e9))))
    p = d.set_index("msisdn").loc[keep, ["churn_oct"]].reset_index()
    return p


def score_pairs(pairs, msisdn, score):
    s = pd.Series(np.asarray(score, dtype=float), index=np.asarray(msisdn)).reindex(pairs["msisdn"])
    s = s.fillna(s.mean())
    y = pairs["churn_oct"].values
    if s.std() == 0:
        return 0.0, 0.0
    return -float(np.corrcoef(s, y)[0, 1]), -float(s.rank().corr(pd.Series(y).rank().set_axis(s.index)))
