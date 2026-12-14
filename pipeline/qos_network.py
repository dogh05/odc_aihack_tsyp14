"""M2 - network score (QoS) /100 per site, from the daily radio KPIs (4G and 5G), with the dictionary thresholds.

Each KPI of each cell-day is rated good / degraded / bad (dictionary thresholds; throughput units corrected per the
organisers' notes: 4G daily in Mbit/s, 5G daily in kbit/s). Cell-day score = 100 x (good + 0.5 x degraded) / rated KPIs;
site-day score = mean of its cells. Probable cause = KPI family with the most "bad" ratings on the site.

Outputs (outputs/):
  qos_national_daily.csv   date, tech, score, sites            -> 12-month chart
  qos_site_weekly.csv      site_code, week, tech, score        -> recurrence, zone trends
  qos_site_daily.csv.gz    site_code, day, score, bad_<family>   -> T2 (network just before a contact)
  qos_sites.csv            site_code, score_30d, recurrence (weeks < 80 among the last 4), probable cause, family shares
  qos_forecast.json        national weekly forecast (4 weeks, linear trend on the last 12 weeks +- 2 sd)
  events.json              calendar events + critical incidents to annotate the chart
"""
import json

import duckdb
import numpy as np
import pandas as pd

from config import LOT, OUT, step

# (column, family, higher_is_better, good_threshold, degraded_threshold)
KPI = {
    "4g": [("dl_user_thr_mbps", "debit", True, 5.0, 4.0), ("ul_user_thr_mbps", "debit", True, 1.2, 1.0),
           ("erab_sr_pct", "accessibilite", True, 98, 96), ("rrc_sr_pct", "accessibilite", True, 98, 97),
           ("s1_sr_pct", "accessibilite", True, 98, 97), ("drop_rate_pct", "maintien", False, 1.5, 2.0),
           ("csfb_sr_pct", "maintien", True, 98, 95), ("dl_prb_load_pct", "saturation", False, 78, 80),
           ("ul_prb_load_pct", "saturation", False, 78, 80), ("dl_radio_delay_ms", "saturation", False, 190, 200),
           ("avg_cqi", "couverture_radio", True, 7.5, 7.0), ("ul_interference_dbm", "couverture_radio", False, -105, -100)],
    "5g": [("dl_user_thr_kbps", "debit", True, 15000, 10000), ("ul_user_thr_kbps", "debit", True, 3000, 2000),
           ("sgnb_add_sr_pct", "accessibilite", True, 98, 97), ("drb_setup_sr_pct", "accessibilite", True, 98, 97),
           ("drb_drop_rate_pct", "maintien", False, 8, 10), ("dl_prb_load_pct", "saturation", False, 80, 85),
           ("ul_prb_load_pct", "saturation", False, 80, 85), ("service_delay", "saturation", False, 45, 50),
           ("avg_cqi", "couverture_radio", True, 10, 9), ("ul_interference_dbm", "couverture_radio", False, -100, -98)],
}
FAMILIES = ["debit", "accessibilite", "maintien", "saturation", "couverture_radio"]
EVENTS = [  # approximate dates, shown as context on the chart (association is not causation)
    {"start": "2026-02-18", "end": "2026-03-19", "label": "Ramadan (approx.)", "type": "calendar"},
    {"start": "2026-05-26", "end": "2026-05-28", "label": "Aïd el-Kébir (approx.)", "type": "calendar"},
    {"start": "2026-06-11", "end": "2026-07-19", "label": "Coupe du monde FIFA 2026", "type": "sport"},
]


def rating_sql(tech):
    g, d, n, fam_bad = [], [], [], {f: [] for f in FAMILIES}
    for col, fam, hb, good, deg in KPI[tech]:
        x = f"TRY_CAST({col} AS DOUBLE)"
        ok_g = f"{x} >= {good}" if hb else f"{x} <= {good}"
        ok_d = f"{x} >= {deg}" if hb else f"{x} <= {deg}"
        g.append(f"CASE WHEN {ok_g} THEN 1 ELSE 0 END")
        d.append(f"CASE WHEN NOT ({ok_g}) AND {ok_d} THEN 1 ELSE 0 END")
        n.append(f"CASE WHEN {x} IS NOT NULL THEN 1 ELSE 0 END")
        fam_bad[fam].append(f"CASE WHEN {x} IS NOT NULL AND NOT ({ok_d}) THEN 1 ELSE 0 END")
    cols = [f"({' + '.join(g)}) AS g", f"({' + '.join(d)}) AS d", f"({' + '.join(n)}) AS n"]
    cols += [f"({' + '.join(v)}) AS bad_{f}" if v else f"0 AS bad_{f}" for f, v in fam_bad.items()]
    return ", ".join(cols)


def main():
    con = duckdb.connect()
    con.execute(f"SET threads=4; SET memory_limit='16GB'; SET temp_directory='{OUT}duckdb_tmp';")
    parts = []
    for tech in ("4g", "5g"):
        step(f"Rating {tech.upper()} daily KPIs...")
        parts.append(f"""
          SELECT '{tech}' AS tech, left(cell, 8) AS site_code,
                 coalesce(TRY_CAST(date AS DATE), try_strptime(date, '%d/%m/%Y')::DATE) AS day, {rating_sql(tech)}
          FROM read_csv('{LOT}kpi_radio/kpi_radio_{tech}_daily.csv', header=true, all_varchar=true, ignore_errors=true)
          WHERE cell IS NOT NULL""")
    con.execute(f"""
      CREATE TABLE cd AS SELECT *, CASE WHEN n > 0 THEN 100.0 * (g + 0.5 * d) / n END AS score
      FROM ({' UNION ALL '.join(parts)}) WHERE day IS NOT NULL""")
    con.execute("""CREATE TABLE sd AS SELECT tech, site_code, day, avg(score) AS score, sum(n) AS n,
                   """ + ", ".join(f"sum(bad_{f}) AS bad_{f}" for f in FAMILIES) + """
                   FROM cd WHERE score IS NOT NULL GROUP BY ALL""")
    last_day = con.execute("SELECT max(day) FROM sd").fetchone()[0]
    step(f"{con.execute('SELECT count(*) FROM sd').fetchone()[0]:,} site-days, last day {last_day}")

    nat = con.execute("SELECT day AS date, tech, avg(score) AS score, count(*) AS sites FROM sd GROUP BY ALL ORDER BY 1").df()
    nat.to_csv(OUT + "qos_national_daily.csv", index=False)
    con.execute(f"""COPY (SELECT site_code, day, avg(score) AS score,
                    """ + ", ".join(f"sum(bad_{f}) / sum(n) AS bad_{f}" for f in FAMILIES) + f"""
                    FROM sd GROUP BY ALL) TO '{OUT}qos_site_daily.csv.gz' (HEADER, COMPRESSION gzip)""")
    wk = con.execute("""SELECT site_code, date_trunc('week', day) AS week, tech, avg(score) AS score
                        FROM sd GROUP BY ALL""").df()
    wk.to_csv(OUT + "qos_site_weekly.csv", index=False)

    s30 = con.execute(f"""
      SELECT site_code, avg(score) AS score_30d, string_agg(DISTINCT tech, '/') AS techs,
             {", ".join(f"sum(bad_{f}) / sum(n) AS bad_{f}" for f in FAMILIES)}
      FROM sd WHERE day > DATE '{last_day}' - INTERVAL 30 DAY GROUP BY site_code""").df()
    fam = s30[[f"bad_{f}" for f in FAMILIES]]
    s30["probable_cause"] = np.where(fam.max(axis=1) > 0.02, fam.idxmax(axis=1).str.replace("bad_", ""), "aucune")
    last4 = sorted(wk["week"].unique())[-5:-1]  # the 4 last complete weeks
    w4 = wk[wk["week"].isin(last4)].groupby(["site_code", "week"])["score"].mean().reset_index()
    s30 = s30.merge(w4[w4["score"] < 80].groupby("site_code").size().rename("recurrence_4w"),
                    on="site_code", how="left").fillna({"recurrence_4w": 0})
    first = con.execute(f"""SELECT site_code, avg(score) AS score_prev FROM sd
                            WHERE day > DATE '{last_day}' - INTERVAL 60 DAY AND day <= DATE '{last_day}' - INTERVAL 30 DAY
                            GROUP BY 1""").df()
    s30 = s30.merge(first, on="site_code", how="left")
    s30.to_csv(OUT + "qos_sites.csv", index=False)
    step(f"{len(s30):,} sites scored | mean {s30['score_30d'].mean():.1f} | "
         f"<80: {(s30['score_30d'] < 80).mean():.1%} | causes: {s30['probable_cause'].value_counts().to_dict()}")

    # forecast: national weekly score, linear trend on the last 12 complete weeks
    nat["week"] = pd.to_datetime(nat["date"]).dt.to_period("W").dt.start_time
    fc = {}
    for tech, g in nat.groupby("tech"):
        w = g.groupby("week")["score"].mean().iloc[:-1].tail(12)
        x = np.arange(len(w))
        a, b = np.polyfit(x, w.values, 1)
        sd = float(np.std(w.values - (a * x + b)))
        fut = [pd.Timestamp(last_day) + pd.Timedelta(weeks=k) for k in range(1, 5)]  # after the last observed day
        fc[tech] = [{"week": str(d.date()), "score": round(float(a * (len(w) - 1 + k) + b), 2),
                     "low": round(float(a * (len(w) - 1 + k) + b - 2 * sd), 2),
                     "high": round(float(a * (len(w) - 1 + k) + b + 2 * sd), 2)} for k, d in enumerate(fut, 1)]
    json.dump({"method": "linear trend on the last 12 complete weeks, band = +-2 sd of residuals (indicative)",
               "forecast": fc}, open(OUT + "qos_forecast.json", "w"), indent=2)

    inc = pd.read_csv(LOT + "incidents/incidents_2026.csv", low_memory=False)
    inc["d"] = pd.to_datetime(inc["date_debut"], errors="coerce", format="mixed")
    crit = inc[(inc["criticite"].astype(str).str.lower().str.startswith("crit")) | inc["crise"].notna()]
    ev = EVENTS + [{"start": str(r.d.date()), "end": str(r.d.date()), "type": "incident",
                    "label": f"Incident {r.criticite} ({int(r.nb_sites) if pd.notna(r.nb_sites) else '?'} sites)"}
                   for r in crit.dropna(subset=["d"]).nlargest(12, "nb_sites").itertuples()]
    json.dump(ev, open(OUT + "events.json", "w"), indent=2)
    step(f"Saved national series ({len(nat):,} rows), site weekly scores, forecast and {len(ev)} events")


if __name__ == "__main__":
    main()
