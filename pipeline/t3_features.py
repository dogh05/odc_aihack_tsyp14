"""T3 - step 1: measure each customer's experience (QoE) from SmartCare + network data.

For every indicator, each event (data session, call, busy hour...) is rated
good / degraded / bad with explicit thresholds, then per customer:
    note = 100 * (good + 0.5 * degraded) / eligible events      (formula of the spec)

Run:         python pipeline/t3_features.py   (or run_all.sh)
Output:      outputs/t3_notes.csv  (one row per customer of customers.csv)
Prints only aggregated statistics (no customer rows).
"""
import os
import time

import duckdb
import pandas as pd

from config import COMP, LOT as L, OUT

C = COMP + "t3_segmentation/"
MIN_EVENTS = 3  # fewer eligible events than this -> indicator "not evaluated" for the customer
t0 = time.time()

con = duckdb.connect()
con.execute(f"SET threads=4; SET memory_limit='20GB'; SET temp_directory='{OUT}duckdb_tmp';"
             "SET preserve_insertion_order=false;")
con.execute("CREATE MACRO truthy(x) AS coalesce(TRY_CAST(x AS DOUBLE) = 1 "
            "OR lower(trim(x)) IN ('true', 'success', 'yes', 'y'), false)")


def src(pattern):
    return (f"read_csv('{pattern}', header=true, all_varchar=true, union_by_name=true, "
            "ignore_errors=true, filename=true)")


def step(msg):
    print(f"[{time.time() - t0:6.0f}s] {msg}", flush=True)


# ------------------------------------------------------------------ thresholds (session level)
# (eligible, good, good-or-degraded). Everything else eligible = bad. mx = Maxbox session.
UP_IND = {
    # latency: TCP round-trip time (dl_rtt_us), NOT dl_delay_ms (organisers' note)
    "latency": ("rtt_ms > 0",
                "rtt_ms <= CASE WHEN mx THEN 80 ELSE 150 END",
                "rtt_ms <= CASE WHEN mx THEN 200 ELSE 300 END"),
    "retrans": ("retr IS NOT NULL", "retr <= 2", "retr <= 5"),
    "loss": ("loss IS NOT NULL", "loss <= 1", "loss <= 3"),
    # throughput only on sessions big enough to measure it (>= 1 MB downloaded)
    "throughput": ("thr > 0 AND dlkb >= 1000",
                   "thr >= CASE WHEN mx THEN 8000 ELSE 4000 END",
                   "thr >= CASE WHEN mx THEN 3000 ELSE 1500 END"),
    "web": ("xdr = 'WEB' AND pbs IN ('success', 'failure')",
            "pbs = 'success' AND coalesce(pbd, 0) <= 3000",
            "pbs = 'success' AND coalesce(pbd, 0) <= 8000"),
    "dns": ("dnsc IS NOT NULL", "dnsc = 0 AND coalesce(dnsr, 0) = 0", "dnsc = 0"),
    "video": ("xdr = 'STREAMING' AND ss_raw IS NOT NULL AND trim(ss_raw) <> ''",
              "truthy(ss_raw) AND NOT truthy(sd_raw) AND coalesce(stalls, 0) = 0 AND coalesce(ibd, 0) <= 3000",
              "truthy(ss_raw) AND NOT truthy(sd_raw) AND coalesce(stalls, 0) <= 2"),
    "messaging": ("imd > 0", "imd <= 1000", "imd <= 3000"),
}


def agg_sql(ind):
    parts = []
    for k, (e, g, d) in ind.items():
        parts += [f"count(*) FILTER (WHERE {e}) AS {k}_n",
                  f"count(*) FILTER (WHERE ({e}) AND ({g})) AS {k}_good",
                  f"count(*) FILTER (WHERE ({e}) AND ({d})) AS {k}_okdeg"]
    return ",\n  ".join(parts)


# ------------------------------------------------------------------ 1. data sessions
step("1/5 SmartCare data sessions (the long step, ~10-30 min)...")
con.execute(f"""
CREATE TABLE up AS
WITH s AS (
  SELECT msisdn,
    filename LIKE '%maxbox%'                         AS mx,
    TRY_CAST(dl_rtt_us AS DOUBLE) / 1000             AS rtt_ms,
    TRY_CAST(dl_tcp_retrans_pct AS DOUBLE)           AS retr,
    TRY_CAST(dl_packet_loss_pct AS DOUBLE)           AS loss,
    TRY_CAST(dl_thr_kbps AS DOUBLE)                  AS thr,
    TRY_CAST(dl_traffic_kb AS DOUBLE)                AS dlkb,
    upper(trim(xdr_type))                            AS xdr,
    lower(trim(page_browsing_status))                AS pbs,
    TRY_CAST(page_browsing_delay_ms AS DOUBLE)       AS pbd,
    TRY_CAST(dns_response_code AS DOUBLE)            AS dnsc,
    TRY_CAST(dns_retrans AS DOUBLE)                  AS dnsr,
    streaming_success                                AS ss_raw,
    streaming_disconnect                             AS sd_raw,
    TRY_CAST(stall_count AS DOUBLE)                  AS stalls,
    TRY_CAST(initial_buffer_delay_ms AS DOUBLE)      AS ibd,
    TRY_CAST(interactive_delay_ms AS DOUBLE)         AS imd
  FROM {src(L + 'smartcare_userplane/*/*.csv.gz')}
  WHERE msisdn IS NOT NULL
)
SELECT msisdn, bool_or(mx) AS up_maxbox, count(*) AS up_sessions,
  {agg_sql(UP_IND)}
FROM s GROUP BY msisdn
""")
step(f"   {con.execute('SELECT count(*) FROM up').fetchone()[0]:,} customers with data sessions")

# ------------------------------------------------------------------ 2. voice calls (mobile)
step("2/5 SmartCare voice calls...")
VOICE_IND = {
    # user_failure (callee did not answer...) is not the network's fault -> not eligible
    "voice": ("cs IN ('success', 'failure', 'handover_out')",
              "cs = 'success' AND NOT dropped AND cdr = 'normal'",
              "cs IN ('success', 'handover_out') AND NOT dropped"),
}
con.execute(f"""
CREATE TABLE voix AS
WITH s AS (
  SELECT msisdn, lower(trim(connection_status)) AS cs, lower(trim(cdr_status)) AS cdr,
         coalesce(TRY_CAST(wireless_drop_time_ms AS DOUBLE) > 0, false) AS dropped
  FROM {src(L + 'smartcare/smartcare_voix_cdr.csv')}
  WHERE msisdn IS NOT NULL
)
SELECT msisdn, count(*) AS calls, {agg_sql(VOICE_IND)} FROM s GROUP BY msisdn
""")
step(f"   {con.execute('SELECT count(*) FROM voix').fetchone()[0]:,} customers with calls")

# ------------------------------------------------------------------ 3. home site (BSS)
step("3/5 Home site from BSS (last known month)...")
con.execute(f"""
CREATE TABLE home AS
SELECT msisdn, arg_max(site, TRY_CAST(month AS INT)) AS site_code
FROM {src(L + 'bss/*.csv')}
WHERE site IS NOT NULL AND trim(site) <> ''
GROUP BY msisdn
""")

# ------------------------------------------------------------------ 4. network around the site
step("4/5 Radio KPIs (Nov, busy hours) and incidents of each site...")
con.execute(f"""
CREATE TABLE site_net AS
SELECT left(cell, 8) AS site_code,
  count(*) FILTER (WHERE TRY_CAST(busy_hour AS DOUBLE) = 1) AS network_n,
  count(*) FILTER (WHERE TRY_CAST(busy_hour AS DOUBLE) = 1
                   AND TRY_CAST(degradation_flag AS DOUBLE) = 0) AS network_good,
  count(*) FILTER (WHERE TRY_CAST(site_down_flag AS DOUBLE) = 1) AS site_down_hours
FROM {src(L + 'kpi_radio_hourly/kpi_*_hourly_2026-11.csv.gz')}
WHERE cell IS NOT NULL
GROUP BY 1
""")
con.execute(f"""
CREATE TABLE inc AS
WITH s AS (
  SELECT site_code, incident_id,
    coalesce(TRY_CAST(date_debut AS TIMESTAMP),
             try_strptime(date_debut, '%d/%m/%Y %H:%M:%S'),
             try_strptime(date_debut, '%d/%m/%Y %H:%M')) AS d
  FROM {src(L + 'incidents/incidents_sites_2026.csv')}
)
SELECT site_code, count(DISTINCT incident_id) AS incidents_n
FROM s WHERE d >= TIMESTAMP '2026-11-01' AND d < TIMESTAMP '2026-12-11'
GROUP BY 1
""")
n_inc_rows, n_inc_parsed = con.execute(f"""
  SELECT count(*), count(coalesce(TRY_CAST(date_debut AS TIMESTAMP),
         try_strptime(date_debut, '%d/%m/%Y %H:%M:%S'), try_strptime(date_debut, '%d/%m/%Y %H:%M')))
  FROM {src(L + 'incidents/incidents_sites_2026.csv')}""").fetchone()
step(f"   incident dates parsed: {n_inc_parsed}/{n_inc_rows}")

# ------------------------------------------------------------------ 5. contacts in November
step("5/5 Customer contacts in November...")
con.execute(f"""
CREATE TABLE contacts AS
SELECT msisdn,
  count(*) FILTER (WHERE mois_crm = '202611' OR creation_date LIKE '2026-11%') AS contacts_nov,
  count(*) FILTER (WHERE mois_crm = '202610' OR creation_date LIKE '2026-10%') AS contacts_oct,
  count(*) FILTER (WHERE creation_date >= '2026-11-15') AS contacts_late_nov
FROM {src(L + 'reclamations/*.csv')}
WHERE mois_crm IN ('202610', '202611') OR creation_date LIKE '2026-10%' OR creation_date LIKE '2026-11%'
GROUP BY msisdn
""")

# ------------------------------------------------------------------ assemble
cust = pd.read_csv(C + "customers.csv")
con.register("cust", cust)
df = con.execute("""
SELECT c.*, h.site_code, up.* EXCLUDE (msisdn), v.* EXCLUDE (msisdn),
       sn.network_n, sn.network_good, sn.site_down_hours,
       coalesce(i.incidents_n, 0) AS incidents_n, coalesce(ct.contacts_nov, 0) AS contacts_nov,
       coalesce(ct.contacts_oct, 0) AS contacts_oct, coalesce(ct.contacts_late_nov, 0) AS contacts_late_nov
FROM cust c
LEFT JOIN home h USING (msisdn)
LEFT JOIN up USING (msisdn)
LEFT JOIN voix v USING (msisdn)
LEFT JOIN site_net sn ON sn.site_code = h.site_code
LEFT JOIN inc i ON i.site_code = h.site_code
LEFT JOIN contacts ct USING (msisdn)
""").df()

notes = []
for k in list(UP_IND) + list(VOICE_IND):
    n, good, okdeg = df[f"{k}_n"], df[f"{k}_good"], df[f"{k}_okdeg"]
    note = 100 * (good + 0.5 * (okdeg - good)) / n
    df[f"note_{k}"] = note.where(n >= MIN_EVENTS)
    notes.append(f"note_{k}")
df["note_network"] = (100 * df["network_good"] / df["network_n"]).where(df["network_n"] >= MIN_EVENTS)
known_site = df["site_code"].notna()
df["note_incidents"] = (100.0 * (df["incidents_n"] == 0) + 50.0 * (df["incidents_n"] == 1)).where(known_site)
df["note_contacts"] = 100.0 * (df["contacts_nov"] == 0) + 50.0 * (df["contacts_nov"] == 1)
notes += ["note_network", "note_incidents", "note_contacts"]

df.to_csv(OUT + "t3_notes.csv", index=False)
step(f"Saved {OUT}t3_notes.csv  ({len(df):,} customers)")

# ------------------------------------------------------------------ aggregated report (safe to share)
print("\nCoverage (% of customers evaluated) and mean note, by product:")
rep = df.groupby("product")[notes].agg(lambda s: f"{s.notna().mean():5.1%} | {s.mean():5.1f}")
print(rep.T.to_string())
print("\nShare of eligible events rated good / degraded / bad (all customers):")
for k in list(UP_IND) + list(VOICE_IND):
    n, g, od = df[f"{k}_n"].sum(), df[f"{k}_good"].sum(), df[f"{k}_okdeg"].sum()
    if n:
        print(f"  {k:<11} events={int(n):>12,}  good={g / n:6.1%}  degraded={(od - g) / n:6.1%}  bad={1 - od / n:6.1%}")
print(f"\nDone in {time.time() - t0:.0f} s")
