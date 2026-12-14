"""Build the tables served by the web app (app_data/), from the pipeline outputs and the inventory.

Governorate of each site = the geoBoundaries ADM1 polygon that contains it (point in polygon), so the map,
the filters and the agent all use the same 24 governorates. Run scripts/fetch_geo.sh first (downloads the outlines).
"""
import json
import os
import shutil

import duckdb
import numpy as np
import pandas as pd

from config import APP, COMP, LOT, MODELS, OUT, step

GEO = APP + "tun_adm1.geojson"
NOTES = ["contacts_octnov", "mo_success", "contacts", "latency", "voice", "throughput", "retrans", "loss", "web", "video", "messaging", "network",
         "incidents"]


def rings_of(geom):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    return [np.asarray(r)[:, :2] for p in polys for r in p]


def in_rings(x, y, rings):
    """even-odd rule over all rings (outer + holes), vectorised over points."""
    inside = np.zeros(len(x), dtype=bool)
    for r in rings:
        xi, yi = r[:, 0], r[:, 1]
        xj, yj = np.roll(xi, 1), np.roll(yi, 1)
        for a, b, c, d in zip(xi, yi, xj, yj):
            cross = ((b > y) != (d > y)) & (x < (c - a) * (y - b) / (d - b + 1e-15) + a)
            inside ^= cross
    return inside


def governorates(sites):
    if not os.path.exists(GEO):
        step("  no geojson: using the inventory's governorate names")
        return sites["gouvernorat"].fillna("inconnu").astype(str).str.title()
    gj = json.load(open(GEO))
    x, y = sites["longitude"].values, sites["latitude"].values
    gov = np.full(len(sites), None, dtype=object)
    cent = []
    for f in gj["features"]:
        name = f["properties"].get("shapeName") or f["properties"].get("name")
        rings = rings_of(f["geometry"])
        hit = in_rings(x, y, rings) & (gov == None)  # noqa: E711
        gov[hit] = name
        allpts = np.vstack(rings)
        cent.append((name, allpts[:, 0].mean(), allpts[:, 1].mean()))
    miss = (gov == None) & ~np.isnan(x)  # noqa: E711  sites on the coast: nearest governorate centre
    for i in np.where(miss)[0]:
        gov[i] = min(cent, key=lambda c: (c[1] - x[i]) ** 2 + (c[2] - y[i]) ** 2)[0]
    step(f"  sites placed in {len(set(gov) - {None})} governorates ({miss.sum()} by nearest centre)")
    return pd.Series(gov, index=sites.index).fillna("inconnu")


def main():
    step("Sites and governorates...")
    sites = pd.read_csv(LOT + "inventaire/inventaire_sites.csv")
    sites["gov"] = governorates(sites)
    qos = pd.read_csv(OUT + "qos_sites.csv") if os.path.exists(OUT + "qos_sites.csv") else pd.DataFrame(
        columns=["site_code"])
    sites = sites.merge(qos, on="site_code", how="left")

    step("Customers (BSS profile + T1 + T2 + T3)...")
    con = duckdb.connect()
    bss = con.execute(f"""
      WITH b AS (SELECT msisdn, TRY_CAST(month AS INT) AS month, ligne_pdt, offer_name, type_offre, contract_status,
                        site, TRY_CAST(life_time AS DOUBLE) AS life_time, TRY_CAST(total_usage_data AS DOUBLE) AS data_ko
                 FROM read_csv('{LOT}bss/*.csv', header=true, all_varchar=true, union_by_name=true, ignore_errors=true))
      SELECT msisdn, arg_max(ligne_pdt, month) AS ligne_pdt, arg_max(offer_name, month) AS offer_name,
             arg_max(type_offre, month) AS type_offre, arg_max(contract_status, month) AS contract_status,
             arg_max(site, month) FILTER (WHERE site IS NOT NULL AND trim(site) <> '') AS bss_site,
             max(life_time) AS tenure_months, avg(data_ko) FILTER (WHERE month >= 202608) AS data_ko_3m
      FROM b GROUP BY msisdn""").df()
    t3 = pd.read_csv(OUT + "t3_notes.csv", low_memory=False)
    n_oct_nov = t3["contacts_nov"].fillna(0) + t3.get("contacts_oct", pd.Series(0, index=t3.index)).fillna(0)
    t3["note_contacts_octnov"] = 100.0 * (n_oct_nov == 0) + 50.0 * (n_oct_nov == 1)
    if os.path.exists(OUT + "t3_probes_notes.csv"):
        pn = pd.read_csv(OUT + "t3_probes_notes.csv")[["msisdn", "mo_success"]].rename(columns={"mo_success": "note_mo_success"})
        t3 = t3.merge(pn, on="msisdn", how="left")
    else:
        t3["note_mo_success"] = np.nan
    t3 = t3[["msisdn", "product", "site_code", "contacts_nov"] + [f"note_{k}" for k in NOTES]].merge(
        pd.read_csv(OUT + "submission_t3.csv").rename(columns={"score": "qoe_score"}), on="msisdn", how="left")
    t1 = pd.read_csv(OUT + "t1_scores_all.csv")[["msisdn", "churn_risk"]]
    c = t3.merge(t1, on="msisdn", how="outer").merge(bss, on="msisdn", how="left")
    c["site_code"] = c["site_code"].fillna(c["bss_site"])
    c["product"] = c["product"].fillna(c["ligne_pdt"]).fillna("?")
    c["product"] = np.where(c["product"].astype(str).str.lower().isin(["maxbox", "fwa 5g"]), "Maxbox", "Mobile")
    c["segment"] = np.where(c["product"] == "Maxbox", "MAXBOX", c["type_offre"].fillna("?").astype(str).str.upper())
    c = c.merge(sites[["site_code", "gov", "ville", "score_30d"]].rename(columns={"score_30d": "site_qos"}),
                on="site_code", how="left")
    c["gov"] = c["gov"].fillna("inconnu")
    c["data_score"] = c[["note_latency", "note_throughput"]].mean(axis=1)

    labels = {}
    tp = COMP + "t2_typology/typologies.csv"
    if os.path.exists(tp):
        ty = pd.read_csv(tp).astype(str)
        full = ty.iloc[:, 0]
        if ty.shape[1] > 1 and not full.str.contains("-").any():
            full = ty.iloc[:, 0] + "-" + ty.iloc[:, 1]
        labels = dict(zip(full.str.split("-").str[0].str.strip(), full))
    t2 = pd.read_csv(OUT + "t2_preds_all.csv") if os.path.exists(OUT + "t2_preds_all.csv") else None
    if t2 is not None:
        t2["t"] = pd.to_datetime(t2["creation_date"], errors="coerce", format="mixed")
        last = t2.sort_values("t").groupby("msisdn").tail(1)
        c = c.merge(last[["msisdn", "pred_code", "proba"]].rename(
            columns={"pred_code": "likely_reason", "proba": "reason_conf"}), on="msisdn", how="left")
        c["likely_reason"] = c["likely_reason"].map(lambda x: labels.get(x, x) if isinstance(x, str) else x)
        fam = {"RET": "technique", "REC": "commerciale", "RES": "résiliation"}
        t2["family"] = t2["pred_code"].astype(str).str[:3].map(fam).fillna("autre")
        t2["label"] = t2["pred_code"].map(lambda x: labels.get(x, x))
        t2 = t2.merge(c[["msisdn", "product", "segment", "gov"]], on="msisdn", how="left")
        t2[["contact_id", "msisdn", "t", "pred_code", "label", "family", "proba", "true_code", "set", "product",
            "segment", "gov"]].to_csv(APP + "contacts.csv.gz", index=False)

    # M10 priority: gravity (QoE), churn risk, value
    c["risk_pct"] = c["churn_risk"].rank(pct=True)
    c["value_pct"] = c.groupby("product")["data_ko_3m"].rank(pct=True)
    gap = 1 - c["qoe_score"].fillna(c["qoe_score"].median()) / 100
    c["priority"] = (100 * (0.4 * c["risk_pct"].fillna(0.5) + 0.4 * gap + 0.2 * c["value_pct"].fillna(0.5))).round(1)
    conds = [c["note_voice"] < 80, c["note_latency"] < 70, (c["risk_pct"] >= 0.9) & (c["contacts_nov"] >= 1),
             c["risk_pct"] >= 0.9, c["qoe_score"] < 65]
    acts = ["Voix : vérifier la couverture 2G/3G du site, rappeler le client",
            "Data : analyser latence / charge du site de rattachement",
            "Rétention : rappel prioritaire (contact récent + risque élevé)",
            "Rétention : offre ciblée (risque élevé, réseau OK)",
            "Expérience : message proactif + suivi au prochain contact"]
    c["action"] = np.select(conds, acts, default="Surveiller")
    keep = ["msisdn", "product", "segment", "offer_name", "contract_status", "tenure_months", "site_code", "gov",
            "ville", "churn_risk", "risk_pct", "qoe_score", "data_score", "site_qos", "likely_reason", "reason_conf",
            "contacts_nov", "value_pct", "priority", "action"] + [f"note_{k}" for k in NOTES]
    c = c[[k for k in keep if k in c.columns]]
    c.to_csv(APP + "customers.csv.gz", index=False)

    sites[["site_code", "latitude", "longitude", "gov", "ville", "technos"] +
          [k for k in qos.columns if k != "site_code"]].to_csv(APP + "sites.csv", index=False)
    for f in ["qos_national_daily.csv", "qos_forecast.json", "events.json"]:
        if os.path.exists(OUT + f):
            shutil.copy(OUT + f, APP + f)
    if os.path.exists(OUT + "qos_site_weekly.csv"):
        w = pd.read_csv(OUT + "qos_site_weekly.csv").merge(sites[["site_code", "gov"]], on="site_code")
        w.groupby(["gov", "week", "tech"])["score"].mean().round(2).reset_index().to_csv(APP + "gov_weekly.csv",
                                                                                          index=False)
    if os.path.exists(MODELS + "metrics.json"):
        shutil.copy(MODELS + "metrics.json", APP + "metrics.json")
    step(f"Saved {APP}: {len(c):,} customers, {len(sites):,} sites, {c['gov'].nunique()} governorates")


if __name__ == "__main__":
    main()
