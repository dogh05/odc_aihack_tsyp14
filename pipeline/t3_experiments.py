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
from t3_proxy import build_pairs, score_pairs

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
    pairs = build_pairs(df)
    print(f"matched proxy: {len(pairs) // 2:,} pairs (October churner + non-churner, same product / offer / tenure / traffic)")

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
    for k in ["loss", "messaging", "contacts", "latency", "voice"]:
        variants[f"probe_{k}"] = n[k].fillna(n[k].mean())
    if os.path.exists(OUT + "t3_probes_notes.csv"):  # new indicators (t3_probes.py), alone and added to v2
        pn = df[["msisdn"]].merge(pd.read_csv(OUT + "t3_probes_notes.csv").drop(columns=["product"]), on="msisdn", how="left")
        for k in pn.columns.drop("msisdn"):
            n[k] = pn[k].values
            if n[k].notna().any() and n[k].std() > 0:
                variants[f"probe_{k}"] = n[k].fillna(n[k].mean())
                variants[f"v2_plus_{k}_20"] = formula(n, {**v2, k: 20})

    if has_oct and "mo_success" in n:  # v3 candidates: the two signals that beat v2 on the matched proxy, together
        combos = {
            "G_octnov45_lat30_mo25": {"contacts_octnov": 45, "latency": 30, "mo_success": 25},
            "H_octnov45_lat20_voice15_mo20": {"contacts_octnov": 45, "latency": 20, "voice": 15, "mo_success": 20},
            "I_octnov50_voice25_mo25": {"contacts_octnov": 50, "voice": 25, "mo_success": 25},
            "J_octnov40_lat20_voice20_mo20": {"contacts_octnov": 40, "latency": 20, "voice": 20, "mo_success": 20},
            "K_octnov55_lat15_voice15_mo15": {"contacts_octnov": 55, "latency": 15, "voice": 15, "mo_success": 15},
        }
        for name, w in combos.items():
            variants[name] = formula(n, w)
    rows = []
    for name, s in variants.items():
        pear, spear = score_pairs(pairs, df["msisdn"], s)  # sign flipped like the leaderboard: higher = better
        rows.append((name, pear, spear, (s < 65).mean()))
        pd.DataFrame({"msisdn": df["msisdn"], "score": s.round(2)}).to_csv(CAND + f"t3_{name}.csv", index=False)
    t = pd.DataFrame(rows, columns=["variant", "proxy_pearson", "proxy_spearman", "share_below_65"])
    t = t.sort_values("proxy_pearson", ascending=False)
    print("\nVariants ranked by the MATCHED October proxy (higher = better; leaderboard: v2 0.102, contacts +0.083, latency +0.043, voice +0.041):")
    print(t.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
    ti = t.set_index("variant")["proxy_pearson"]
    known = {"v2_reference": 0.102, "probe_contacts": 0.083, "probe_latency": 0.043, "probe_voice": 0.041}
    agree = sum(np.sign(ti.get(k, 0)) == 1 for k in known)
    print(f"\nSANITY CHECK - proxy vs known leaderboard results: {agree}/4 agree in sign "
          + ", ".join(f"{k} {ti.get(k, float('nan')):+.3f} (LB {v:+.3f})" for k, v in known.items()))
    print(">> proxy " + ("CREDIBLE: use the ranking below to choose the uploads" if agree >= 3 else
                         "NOT credible: do not trust the ranking, rely on leaderboard probes"))
    ref = ti["v2_reference"]
    better = t[(t["proxy_pearson"] > ref + 0.003) & ~t["variant"].str.startswith("probe")]
    print("\n>> upload first:", ", ".join(f"t3_{v}.csv" for v in better["variant"].head(3)) or "none beats v2 on the proxy")


if __name__ == "__main__":
    main()
