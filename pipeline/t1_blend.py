"""T1 submitted = rank blend of the two churn models (leaderboard: v1 0.539, snapshots alone lower, blend 0.551).

    score = 0.6 x percentile rank (v1, September snapshot) + 0.4 x percentile rank (monthly snapshots model)
Two models that make different mistakes average out; ranks make their scales comparable (PR-AUC only uses the order).
Output: outputs/submission_t1.csv
"""
import pandas as pd

from config import OUT, save_metrics, step

W_V1, W_SNAP = 0.6, 0.4


def main():
    a = pd.read_csv(OUT + "submission_t1_v1.csv")
    b = pd.read_csv(OUT + "submission_t1_snapshots.csv")
    m = a.merge(b, on="msisdn", suffixes=("_v1", "_snap"), how="outer")
    m["score"] = W_V1 * m["score_v1"].rank(pct=True).fillna(0.5) + W_SNAP * m["score_snap"].rank(pct=True).fillna(0.5)
    m[["msisdn", "score"]].to_csv(OUT + "submission_t1.csv", index=False)
    r = m[["score_v1", "score_snap"]].corr(method="spearman").iloc[0, 1]
    save_metrics("t1", {"submitted": f"rank blend {W_V1} v1 + {W_SNAP} snapshots", "leaderboard_public": {
        "v1_september_snapshot": 0.539, "blend": 0.551}, "rank_corr_v1_vs_snapshots": round(float(r), 3)})
    step(f"Saved {OUT}submission_t1.csv ({len(m):,} rows) | rank correlation between the two models {r:.3f}")


if __name__ == "__main__":
    main()
