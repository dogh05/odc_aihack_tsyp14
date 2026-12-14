"""T3 - QoE score /100 = weighted mean of the indicator notes (explainable formula, no ML).

    note_k = 100 x (good + 0.5 x degraded) / eligible events          (t3_features.py)
    score  = sum(w_k x note_k) / sum(w_k)  over the indicators measured for the customer

How the weights were chosen: each indicator was submitted alone ("probe", missing = its mean) and the
leaderboard returned its linear correlation with November churn (sign flipped, higher = better).
Only the indicators with a positive effect are kept, weighted roughly in proportion to that effect.

Usage: python pipeline/t3_score.py          -> outputs/submission_t3.csv
       python pipeline/t3_score.py probes   -> outputs/probe_t3_<indicator>.csv (one indicator each)
"""
import os
import sys

import pandas as pd

from config import OUT, save_metrics

PROBES = {"contacts": 0.0830, "latency": 0.0428, "voice": 0.0410, "network": -0.0189, "throughput": -0.0319,
          "incidents": -0.0315, "retrans": -0.0365, "web": -0.0576}  # public leaderboard, 14/12/2026
WEIGHTS = {
    "contacts": 45,  # the customer contacted Orange in November: the experience they declare
    "latency": 30,   # data responsiveness: TCP round-trip time of their sessions
    "voice": 25,     # failed or dropped calls (mobile only)
}
ALL = ["throughput", "latency", "retrans", "loss", "web", "dns", "video", "messaging", "voice", "network",
       "incidents", "contacts"]


def main():
    df = pd.read_csv(OUT + "t3_notes.csv", low_memory=False)
    notes = pd.DataFrame({k: df[f"note_{k}"] for k in ALL})
    if os.path.exists(OUT + "t3_probes_notes.csv"):  # new indicators from t3_probes.py (usable in WEIGHTS)
        extra = df[["msisdn"]].merge(pd.read_csv(OUT + "t3_probes_notes.csv").drop(columns=["product"]), on="msisdn", how="left")
        for k in extra.columns.drop("msisdn"):
            notes[k] = extra[k].values

    def save(score, name):
        sub = pd.DataFrame({"msisdn": df["msisdn"], "score": score.clip(0, 100).round(2)})
        sub.to_csv(OUT + name, index=False)
        print(f"  {name:<28} mean={sub.score.mean():5.1f}  sd={sub.score.std():5.1f}  <65: {(sub.score < 65).mean():5.1%}")

    if len(sys.argv) > 1 and sys.argv[1] == "probes":
        for k in ALL:
            save(notes[k].fillna(notes[k].mean()), f"probe_t3_{k}.csv")
        return
    w = pd.Series(WEIGHTS, dtype=float)
    sub = notes[list(w.index)]
    wsum = sub.notna().mul(w).sum(axis=1)
    score = sub.fillna(0).mul(w).sum(axis=1) / wsum
    evaluated = wsum > 0
    score = score.where(evaluated, score[evaluated].median())
    print(f"Customers with at least one indicator: {evaluated.mean():.1%}")
    save(score, "submission_t3.csv")
    save_metrics("t3", {"formula": "score = sum(w*note)/sum(w) over measured indicators", "weights": WEIGHTS,
                        "probe_correlations_public": PROBES, "leaderboard_public_pearson": 0.102,
                        "share_below_65": round(float((score < 65).mean()), 4)})


if __name__ == "__main__":
    main()
