"""T3 lab: variants of the explainable QoE formula, ranked by a local proxy before any upload.

No November churn label exists locally (BSS stops in October). Proxy = churn flag in OCTOBER (lot_teams BSS) for the
T3 customers: churn is reversible but recurrent, so a good experience score should also be low for them.
The proxy is imperfect (the hidden set is paired on traffic, November), so use it to ORDER variants, then confirm on
the leaderboard. Reference: v2 = contacts 45 / latency 30 / voice 25 (leaderboard Pearson 0.102).
Outputs: outputs/candidates/t3_<variant>.csv + a table (proxy Pearson, Spearman).
"""
import os

import duckdb
import numpy as np
import pandas as pd

from config import LOT, OUT

CAND = OUT + "candidates/"


def contacts_note(n, harsh=False):
    n = n.fillna(0)
    return np.select([n == 0, n == 1], [100.0, 20.0 if harsh else 50.0], 0.0)


def formula(notes, weights):
    w = pd.Series(weights, dtype=float)
    sub = notes[list(w.index)]
    wsum = sub.notna().mul(w).sum(axis=1)
    s = sub.fillna(0).mul(w).sum(axis=1) / wsum
    return s.where(wsum > 0, s[wsum > 0].median()).clip(0, 100)


def main():
    os.makedirs(CAND, exist_ok=True)
    df = pd.read_csv(OUT + "t3_notes.csv", low_memory=False)
    con = duckdb.connect()
    y = con.execute(f"""SELECT msisdn, max(CASE WHEN TRY_CAST(churn_max AS DOUBLE) > 0 OR TRY_CAST(churn_mobile AS DOUBLE) > 0
                                          THEN 1 ELSE 0 END) AS churn_oct
                        FROM read_csv('{LOT}bss/*.csv', header=true, all_varchar=true, union_by_name=true, ignore_errors=true)
                        WHERE TRY_CAST(month AS INT) = 202610 GROUP BY msisdn""").df()
    df = df.merge(y, on="msisdn", how="left")
    lab = df["churn_oct"]
    print(f"proxy: October churn known for {lab.notna().mean():.1%} of T3 customers, rate {lab.mean():.2%}")

    n = pd.DataFrame({k: df[f"note_{k}"] for k in ["contacts", "latency", "voice", "throughput", "retrans", "loss",
                                                     "messaging", "network", "incidents"]})
    has_oct = "contacts_oct" in df
    n["contacts_harsh"] = contacts_note(df["contacts_nov"], harsh=True)
    if has_oct:
        n["contacts_octnov"] = contacts_note(df["contacts_nov"].fillna(0) + df["contacts_oct"].fillna(0))
        n["contacts_late"] = contacts_note(df["contacts_late_nov"])
    v2 = {"contacts": 45, "latency": 30, "voice": 25}
    variants = {
        "v2_reference": formula(n, v2),
        "A_contacts_harsh": formula(n, {"contacts_harsh": 45, "latency": 30, "voice": 25}),
        "B_contacts_55": formula(n, {"contacts": 55, "latency": 25, "voice": 20}),
        "C_v2_power4": 100 * (formula(n, v2) / 100) ** 4,
        "D_v2_plus_loss_msg": formula(n, {**v2, "loss": 5, "messaging": 5}),
    }
    if has_oct:
        variants["E_contacts_oct_nov"] = formula(n, {"contacts_octnov": 45, "latency": 30, "voice": 25})
        variants["F_octnov_power4"] = 100 * (formula(n, {"contacts_octnov": 45, "latency": 30, "voice": 25}) / 100) ** 4
        for k in ["contacts_octnov", "contacts_late"]:  # single-parameter probes for the leaderboard
            variants[f"probe_{k}"] = n[k].astype(float)
    for k in ["loss", "messaging"]:
        variants[f"probe_{k}"] = n[k].fillna(n[k].mean())

    rows = []
    ok = lab.notna()
    for name, s in variants.items():
        # the leaderboard flips the sign: higher = better = churners low
        pear = -np.corrcoef(s[ok], lab[ok])[0, 1] if s[ok].std() > 0 else 0.0
        spear = -pd.Series(s[ok]).rank().corr(lab[ok].rank()) if s[ok].std() > 0 else 0.0
        rows.append((name, pear, spear, (s < 65).mean()))
        pd.DataFrame({"msisdn": df["msisdn"], "score": s.round(2)}).to_csv(CAND + f"t3_{name}.csv", index=False)
    t = pd.DataFrame(rows, columns=["variant", "proxy_pearson", "proxy_spearman", "share_below_65"])
    t = t.sort_values("proxy_pearson", ascending=False)
    print("\nVariants ranked by the October-churn proxy (higher = better; v2_reference = leaderboard 0.102):")
    print(t.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
    ref = t.set_index("variant").loc["v2_reference", "proxy_pearson"]
    better = t[(t["proxy_pearson"] > ref + 0.003) & ~t["variant"].str.startswith("probe")]
    print("\n>> upload first:", ", ".join(f"t3_{v}.csv" for v in better["variant"].head(3)) or "none beats v2 on the proxy")


if __name__ == "__main__":
    main()
