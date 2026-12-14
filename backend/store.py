"""Data access for the API and the agent: every number shown in the app is computed here, from app_data/."""
import json
import os
import re
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/"
APP = ROOT + "app_data/"
EXPORTS = ROOT + "outputs/exports/"
THRESHOLD, CRITICAL = 65, 50
USAGE_COL = {"all": "qoe_score", "voix": "note_voice", "data": "data_score", "streaming": "note_video"}
USAGE_LABEL = {"voix": "Voix", "data": "Navigation / data", "streaming": "Streaming vidéo"}
CAUSE_ACTION = {"saturation": "Audit de charge et ajout de capacité", "accessibilite": "Analyse accessibilité (RRC / E-RAB)",
                "couverture_radio": "Optimisation radio (tilt, puissance, interférences)",
                "maintien": "Analyse des coupures (drop)", "debit": "Optimisation du débit 4G/5G",
                "aucune": "Vérification terrain"}


def _read(name, **kw):
    p = APP + name
    if not os.path.exists(p):
        return None
    if name.endswith(".json") or name.endswith(".geojson"):
        return json.load(open(p))
    return pd.read_csv(p, low_memory=False, **kw)


def clean(obj):
    """NaN -> None, numpy -> python, rounded floats: safe JSON."""
    if isinstance(obj, pd.DataFrame):
        obj = obj.replace({np.nan: None}).to_dict("records")
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        return None if np.isnan(obj) else round(float(obj), 4)
    return obj


class Store:
    def __init__(self):
        self.c = _read("customers.csv.gz")
        self.s = _read("sites.csv")
        self.k = _read("contacts.csv.gz")
        self.geo = _read("tun_adm1.geojson")
        self.nat = _read("qos_national_daily.csv")
        self.gw = _read("gov_weekly.csv")
        self.fc = _read("qos_forecast.json") or {}
        self.events = _read("events.json") or []
        self.metrics = _read("metrics.json") or {}
        self.built = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(APP + "customers.csv.gz")))
        self.plan = []  # actions created from the app (status "À valider")
        if self.s is not None:
            cust = self.c.groupby("site_code").size().rename("customers")
            self.s = self.s.merge(cust, on="site_code", how="left")

    # ------------------------------------------------------------ filters
    def filt(self, product="all", segment="all", gov=None):
        c = self.c
        if product and product != "all":
            c = c[c["product"] == product]
        if segment and segment != "all":
            c = c[c["segment"] == segment]
        if gov:
            c = c[c["gov"] == gov]
        return c

    def meta(self):
        return clean({"built": self.built, "customers": len(self.c), "sites": len(self.s),
                      "products": sorted(self.c["product"].dropna().unique()),
                      "segments": sorted(self.c["segment"].dropna().unique()),
                      "governorates": sorted(self.c["gov"].dropna().unique()), "threshold": THRESHOLD,
                      "has_geo": self.geo is not None, "metrics": self.metrics})

    # ------------------------------------------------------------ zones (map)
    def _zone_stats(self, c, col):
        v = c[col]
        ev = v.notna()
        return {"customers": len(c), "evaluated": int(ev.sum()), "impacted": int((v < THRESHOLD).sum()),
                "critical": int((v < CRITICAL).sum()), "share_below": float((v < THRESHOLD).sum() / max(ev.sum(), 1)),
                "score_mean": float(v.mean()) if ev.any() else None, "coverage": float(ev.mean()) if len(c) else 0,
                "churn_risk_mean": float(c["churn_risk"].mean()) if len(c) else None}

    def zones(self, product="all", segment="all", usage="all"):
        col = USAGE_COL.get(usage, "qoe_score")
        c = self.filt(product, segment)
        out = [{"gov": g, **self._zone_stats(d, col)} for g, d in c.groupby("gov")]
        # extra map layers: network score of the sites, complaints per 1 000 customers, contact rate in November
        qos = self.s.groupby("gov")["score_30d"].mean() if "score_30d" in self.s else pd.Series(dtype=float)
        k = self.k
        if k is not None:
            if product != "all":
                k = k[k["product"] == product]
            if segment != "all":
                k = k[k["segment"] == segment]
            kc = k.groupby("gov").size()
        for z in out:
            z["qos_mean"] = float(qos.get(z["gov"], np.nan))
            z["complaints_per_1000"] = float(1000 * kc.get(z["gov"], 0) / max(z["customers"], 1)) if k is not None else None
            d = c[c["gov"] == z["gov"]]
            z["contact_rate_nov"] = float((d["contacts_nov"].fillna(0) > 0).mean()) if len(d) else None
        return clean({"usage": usage, "national": self._zone_stats(c, col), "zones": out})

    def zone(self, gov, product="all", segment="all", usage="all"):
        col = USAGE_COL.get(usage, "qoe_score")
        c = self.filt(product, segment, gov)
        stats = self._zone_stats(c, col)
        usages = [{"usage": USAGE_LABEL[u], "key": u, "impacted": int((c[USAGE_COL[u]] < THRESHOLD).sum()),
                   "evaluated": int(c[USAGE_COL[u]].notna().sum())} for u in USAGE_LABEL]
        sites = self.sites_table(c, col)
        sites = sites[sites["gov"] == gov] if len(sites) else sites
        villes = (c.groupby("ville").agg(customers=("msisdn", "size"),
                                         impacted=(col, lambda v: int((v < THRESHOLD).sum())))
                  .reset_index().sort_values("impacted", ascending=False))
        trend = []
        if self.gw is not None:
            t = self.gw[(self.gw["gov"] == gov)].pivot_table(index="week", columns="tech", values="score").tail(16)
            trend = t.reset_index().rename(columns=str).to_dict("records")
        return clean({"gov": gov, "usage": usage, "stats": stats, "usages": usages, "sites": sites.head(12),
                      "villes": villes, "trend": trend})

    def sites_table(self, c, col="qoe_score"):
        g = c.dropna(subset=["site_code"]).groupby("site_code")
        agg = pd.DataFrame({"customers_eval": g[col].count(), "impacted": g[col].apply(lambda v: int((v < THRESHOLD).sum())),
                            "qoe_mean": g[col].mean(), "churn_risk_mean": g["churn_risk"].mean()}).reset_index()
        keep = ["site_code", "gov", "ville", "latitude", "longitude", "technos", "score_30d", "score_prev",
                "recurrence_4w", "probable_cause"]
        s = self.s[[k for k in keep if k in self.s.columns]].merge(agg, on="site_code", how="inner")
        rec = s.get("recurrence_4w", pd.Series(0, index=s.index)).fillna(0)
        s["fix_priority"] = (s["impacted"] * (1 + 10 * s["churn_risk_mean"].fillna(0)) * (1 + 0.25 * rec)).round(1)
        s["action"] = s.get("probable_cause", pd.Series("aucune", index=s.index)).fillna("aucune").map(CAUSE_ACTION)
        return s.sort_values("fix_priority", ascending=False)

    def site(self, code, product="all", segment="all"):
        s = self.s[self.s["site_code"] == code]
        if s.empty:
            return {"error": f"site inconnu {code}"}
        c = self.filt(product, segment)
        c = c[c["site_code"] == code].sort_values("priority", ascending=False)
        cols = ["msisdn", "product", "segment", "qoe_score", "churn_risk", "priority", "likely_reason", "action"]
        return clean({"site": s.iloc[0].to_dict(), "customers": c[cols].head(200), "n_customers": len(c),
                      "impacted": int((c["qoe_score"] < THRESHOLD).sum())})

    def customer(self, msisdn):
        r = self.c[self.c["msisdn"] == msisdn.strip()]
        if r.empty:
            return {"error": f"client inconnu {msisdn}"}
        rec = r.iloc[0].to_dict()
        site = self.s[self.s["site_code"] == rec.get("site_code")]
        contacts = []
        if self.k is not None:
            contacts = self.k[self.k["msisdn"] == rec["msisdn"]].sort_values("t", ascending=False).head(10)
        return clean({"customer": rec, "site": site.iloc[0].to_dict() if len(site) else None, "contacts": contacts,
                      "weights": self.metrics.get("t3", {}).get("weights", {})})

    # ------------------------------------------------------------ executive view
    def executive(self, product="all", segment="all"):
        c = self.filt(product, segment)
        cards = []
        for key, col, label in [("voix", "note_voice", "Voix"), ("data", "data_score", "Navigation / data"),
                                ("streaming", "note_video", "Streaming vidéo"), ("acces", "site_qos", "Accès réseau (site)")]:
            v = c[col]
            cards.append({"key": key, "label": label, "score": float(v.mean()) if v.notna().any() else None,
                          "share_below": float((v < THRESHOLD).sum() / max(v.notna().sum(), 1)),
                          "coverage": float(v.notna().mean()) if len(c) else 0})
        qoe = c["qoe_score"]
        cards.insert(0, {"key": "qoe", "label": "Score QoE client", "score": float(qoe.mean()),
                         "share_below": float((qoe < THRESHOLD).mean()), "coverage": float(qoe.notna().mean())})
        matrix = []
        for seg, d in self.c.groupby("segment"):
            row = {"segment": seg, "customers": len(d)}
            for key, col in [("voix", "note_voice"), ("data", "data_score"), ("streaming", "note_video"),
                             ("acces", "site_qos")]:
                row[key] = float(d[col].mean()) if d[col].notna().mean() >= 0.05 else None  # n.é. if < 5 % measured
            matrix.append(row)
        series = []
        if self.nat is not None:
            p = self.nat.pivot_table(index="date", columns="tech", values="score").reset_index()
            series = p.rename(columns=str).to_dict("records")
        st = self.sites_table(c)
        plan = []
        for g, d in st.groupby("gov"):
            top = d.head(2)
            plan.append({"gov": g, "impacted": int(d["impacted"].sum()), "score": float(d["qoe_mean"].mean()),
                         "recurrence": float(d["recurrence_4w"].max()) if "recurrence_4w" in d else None,
                         "sites": ", ".join(top["site_code"]), "action": top["action"].iloc[0] if len(top) else "",
                         "status": "À valider",
                         "priority": float(d["impacted"].sum() * (1 + (d["recurrence_4w"].max() if "recurrence_4w" in d else 0)))})
        plan = sorted(plan, key=lambda x: -x["priority"])[:6] + self.plan
        m = self.metrics
        kpis = {"churn_predicted": float(c["churn_risk"].mean()) if c["churn_risk"].notna().any() else None,
                "churn_observed_oct": m.get("t1", {}).get("churn_rate_observed"),
                "churn_pr_auc": m.get("t1", {}).get("pr_auc"), "churn_roc_auc": m.get("t1", {}).get("roc_auc"),
                "typology_f1": m.get("t2", {}).get("weighted_f1"),
                "qoe_corr_churn": m.get("t3", {}).get("leaderboard_public_pearson"),
                "contacts_per_1000": float(1000 * c["contacts_nov"].fillna(0).gt(0).mean()),
                "multi_contacts": int((c["contacts_nov"].fillna(0) >= 2).sum())}
        return clean({"cards": cards, "matrix": matrix, "series": series, "forecast": self.fc, "events": self.events,
                      "plan": plan, "kpis": kpis, "rule": "priorité = clients impactés × (1 + récurrence)"})

    # ------------------------------------------------------------ irritants
    def irritants(self, product="all", segment="all", gov=None):
        if self.k is None:
            return {"error": "no contact predictions"}
        k = self.k
        if product != "all":
            k = k[k["product"] == product]
        if segment != "all":
            k = k[k["segment"] == segment]
        if gov:
            k = k[k["gov"] == gov]
        c = self.filt(product, segment, gov)
        fam = k["family"].value_counts().rename_axis("family").reset_index(name="contacts")
        top = k["label"].value_counts().head(10).rename_axis("label").reset_index(name="contacts")
        per_gov = (k.groupby("gov").size() / self.filt(product, segment).groupby("gov").size() * 1000).dropna()
        per_gov = per_gov.round(1).sort_values(ascending=False).rename_axis("gov").reset_index(name="per_1000")
        multi = k.groupby("msisdn").size()
        band = pd.cut(c["qoe_score"], [-1, 50, 65, 80, 90, 101], labels=["<50", "50–65", "65–80", "80–90", "≥90"])
        impact = c.groupby(band, observed=False).agg(customers=("msisdn", "size"), churn_risk=("churn_risk", "mean"),
                                                     contacted=("contacts_nov", lambda v: float((v > 0).mean())))
        acc = None
        tr = k[k["set"] == "train"]
        if len(tr):
            acc = float((tr["pred_code"] == tr["true_code"]).mean())
        return clean({"families": fam, "top_reasons": top, "per_1000_by_gov": per_gov,
                      "multi_contact_customers": int((multi >= 2).sum()), "contacts": len(k),
                      "impact": impact.reset_index().rename(columns={"qoe_score": "band"}),
                      "model_accuracy_oof": acc, "source": "T2 predictions (out-of-fold for train contacts)"})

    # ------------------------------------------------------------ actions
    def actions(self, product="all", segment="all", gov=None, n=50):
        c = self.filt(product, segment, gov)
        cols = ["msisdn", "product", "segment", "gov", "site_code", "qoe_score", "churn_risk", "priority", "action"]
        return clean({"customers": c.nlargest(n, "priority")[cols], "sites": self.sites_table(c).head(n),
                      "rule_customers": "priorité = 0,4 × percentile risque churn + 0,4 × (1 − QoE/100) + 0,2 × percentile valeur",
                      "rule_sites": "clients QoE<65 × (1 + 10 × risque churn moyen) × (1 + 0,25 × semaines dégradées)"})

    def export(self, product="all", segment="all", gov=None, site=None):
        c = self.filt(product, segment, gov)
        if site:
            c = c[c["site_code"] == site]
        c = c[c["qoe_score"] < THRESHOLD]
        os.makedirs(EXPORTS, exist_ok=True)
        safe = lambda x: re.sub(r"[^A-Za-z0-9_-]+", "-", str(x))[:40]  # never a path from the browser
        name = f"population_{safe(gov or 'national')}_{safe(site or 'all')}_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        c[["msisdn", "product", "segment", "gov", "site_code", "qoe_score", "churn_risk", "action"]].to_csv(
            EXPORTS + name, index=False)
        return {"saved_on_workspace": "outputs/exports/" + name, "customers": len(c)}

    def add_action(self, zone, text):
        zone, text = str(zone)[:60], str(text)[:300]
        if len(self.plan) >= 50:
            self.plan.pop(0)
        self.plan.append({"gov": zone, "action": text, "status": "À valider", "impacted": None, "sites": "",
                          "created": time.strftime("%H:%M")})
        return {"ok": True, "plan_size": len(self.plan)}
