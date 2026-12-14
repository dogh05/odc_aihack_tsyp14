"""T3 - new experience indicators from raw SmartCare, each written as a single-indicator probe.

Why: the hidden set pairs November churners with customers of the SAME traffic, so volume is useless; what differs is
the experience each customer personally gets. v1 lost two signals:
  * voice: user_failure calls were excluded and outgoing / incoming calls were mixed, while a line that is about to
    become inactive typically still RECEIVES calls but can no longer SUCCESSFULLY MAKE them;
  * web / DNS: the thresholds were wrong (DNS retransmissions are almost always > 0, page delays are long).
Every indicator is a note /100 (higher = better experience), "not evaluated" (empty) below MIN_EVENTS events.

Output: outputs/t3_probes_notes.csv + outputs/candidates/t3_probe_<name>.csv, ranked on the October-churn proxy.
Run:    python pipeline/t3_probes.py      (~5 min: one pass over the SmartCare files)
"""
import os
import time

import duckdb
import numpy as np
import pandas as pd

from config import COMP, LOT, OUT

CAND = OUT + "candidates/"
MIN_EVENTS = 3
t0 = time.time()


def step(m):
    print(f"[{time.time() - t0:5.0f}s] {m}", flush=True)


def src(p):
    return f"read_csv('{p}', header=true, all_varchar=true, union_by_name=true, ignore_errors=true, filename=true)"


def main():
    os.makedirs(CAND, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET threads=4; SET memory_limit='20GB'; SET temp_directory='{OUT}duckdb_tmp'; SET preserve_insertion_order=false;")

    step("voice: outgoing vs incoming calls, failures of any kind, drops, setup time...")
    voice = con.execute(f"""
      WITH s AS (SELECT msisdn, upper(trim(direction)) LIKE 'MO%' AS mo, lower(trim(connection_status)) AS cs,
                        coalesce(TRY_CAST(wireless_drop_time_ms AS DOUBLE) > 0, false) AS dropped,
                        TRY_CAST(alerting_time_ms AS DOUBLE) AS alert
                 FROM {src(LOT + 'smartcare/smartcare_voix_cdr.csv')} WHERE msisdn IS NOT NULL)
      SELECT msisdn,
        count(*) FILTER (WHERE mo) AS mo_calls, count(*) FILTER (WHERE NOT mo) AS mt_calls,
        count(*) FILTER (WHERE mo AND cs = 'success') AS mo_ok,
        count(*) FILTER (WHERE NOT mo AND cs = 'success') AS mt_ok,
        count(*) FILTER (WHERE cs = 'success' AND dropped) AS drops, count(*) FILTER (WHERE cs = 'success') AS answered,
        median(alert) FILTER (WHERE mo AND alert > 0) AS mo_alert_ms
      FROM s GROUP BY msisdn""").df()

    step("data sessions: HTTP errors, page failures, DNS failures, worst latency, retransmissions...")
    data = con.execute(f"""
      WITH s AS (SELECT msisdn, upper(trim(xdr_type)) AS xdr, trim(failure_cause) AS fc,
                        lower(trim(page_response_status)) AS prs, TRY_CAST(dns_response_code AS DOUBLE) AS dnsc,
                        TRY_CAST(dl_rtt_us AS DOUBLE) / 1000 AS rtt, TRY_CAST(dl_tcp_retrans_pct AS DOUBLE) AS retr,
                        TRY_CAST(get_requests AS DOUBLE) AS gr, TRY_CAST(get_success AS DOUBLE) AS gs,
                        CAST(TRY_CAST(start_time AS TIMESTAMP) AS DATE) AS d
                 FROM {src(LOT + 'smartcare_userplane/*/*.csv.gz')} WHERE msisdn IS NOT NULL)
      SELECT msisdn,
        count(*) FILTER (WHERE fc IS NOT NULL AND fc <> '') AS http_n,
        count(*) FILTER (WHERE fc LIKE '2%' OR fc LIKE '3%') AS http_ok,
        count(*) FILTER (WHERE prs IN ('success', 'failure')) AS page_n, count(*) FILTER (WHERE prs = 'success') AS page_ok,
        count(*) FILTER (WHERE dnsc IS NOT NULL) AS dns_n, count(*) FILTER (WHERE dnsc = 0) AS dns_ok,
        sum(gr) FILTER (WHERE gr > 0) AS get_n, sum(least(gs, gr)) FILTER (WHERE gr > 0) AS get_ok,
        quantile_cont(rtt, 0.9) FILTER (WHERE rtt > 0) AS rtt_p90, count(*) FILTER (WHERE rtt > 0) AS rtt_n,
        count(*) FILTER (WHERE retr IS NOT NULL) AS retr_n, count(*) FILTER (WHERE retr > 10) AS retr_bad,
        count(DISTINCT d) AS active_days
      FROM s GROUP BY msisdn""").df()

    cust = pd.read_csv(COMP + "t3_segmentation/customers.csv")
    df = cust.merge(voice, on="msisdn", how="left").merge(data, on="msisdn", how="left")

    def ratio(ok, n):
        return (100 * df[ok] / df[n]).where(df[n] >= MIN_EVENTS)

    notes = pd.DataFrame({"msisdn": df["msisdn"], "product": df["product"]})
    notes["mo_success"] = ratio("mo_ok", "mo_calls")              # outgoing calls that connect (any failure counts)
    notes["mt_success"] = ratio("mt_ok", "mt_calls")              # incoming calls that connect
    calls = df["mo_calls"].fillna(0) + df["mt_calls"].fillna(0)
    notes["can_call_out"] = (100 * df["mo_ok"].fillna(0) / calls).where(calls >= MIN_EVENTS)  # share of successful outgoing calls
    notes["no_drop"] = ratio("answered", "answered") - (100 * df["drops"] / df["answered"]).where(df["answered"] >= MIN_EVENTS)
    notes["call_setup"] = (100 * (1 - df["mo_alert_ms"].rank(pct=True))).where(df["mo_calls"] >= MIN_EVENTS)
    notes["http_ok"] = ratio("http_ok", "http_n")                 # web answers that are not errors (4xx/5xx)
    notes["page_ok"] = ratio("page_ok", "page_n")
    notes["dns_ok"] = ratio("dns_ok", "dns_n")
    notes["get_ok"] = ratio("get_ok", "get_n")
    notes["rtt_worst"] = (100 * (1 - df.groupby("product")["rtt_p90"].rank(pct=True))).where(df["rtt_n"] >= MIN_EVENTS)
    notes["retrans_ok"] = (100 - ratio("retr_bad", "retr_n"))
    notes.to_csv(OUT + "t3_probes_notes.csv", index=False)

    y = con.execute(f"""SELECT msisdn, max(CASE WHEN TRY_CAST(churn_max AS DOUBLE) > 0 OR TRY_CAST(churn_mobile AS DOUBLE) > 0
                                          THEN 1 ELSE 0 END) AS churn_oct
                        FROM {src(LOT + 'bss/*.csv')} WHERE TRY_CAST(month AS INT) = 202610 GROUP BY msisdn""").df()
    lab = notes[["msisdn"]].merge(y, on="msisdn", how="left")["churn_oct"]
    rows = []
    for k in [c for c in notes.columns if c not in ("msisdn", "product")]:
        v = notes[k]
        filled = v.fillna(v.mean())
        pd.DataFrame({"msisdn": notes["msisdn"], "score": filled.clip(0, 100).round(2)}).to_csv(
            CAND + f"t3_probe_{k}.csv", index=False)
        ok = lab.notna() & v.notna()
        r = -np.corrcoef(v[ok], lab[ok])[0, 1] if ok.sum() > 50 and v[ok].std() > 0 else np.nan
        rows.append((k, v.notna().mean(), v.mean(), v.std(), r))
    t = pd.DataFrame(rows, columns=["indicator", "coverage", "mean", "sd", "proxy_r"]).sort_values("proxy_r", ascending=False)
    print("\nNew indicators (coverage, distribution, correlation with the October-churn proxy, higher = better):")
    print(t.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    print("\nReference probes on the leaderboard: contacts +0.083, latency +0.043, voice +0.041.")
    print(">> upload as probes (outputs/candidates/), most promising first:",
          ", ".join(f"t3_probe_{k}.csv" for k in t[(t['proxy_r'] > 0) & (t['sd'] > 1)]["indicator"].head(6)))
    step("done")


if __name__ == "__main__":
    main()
