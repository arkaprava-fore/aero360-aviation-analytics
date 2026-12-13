"""Phase 2, step 4: join coverage in both directions between the cleaned tables.

Usage: python -I p2_joins.py <project_root>
Writes 01_Data/Documentation/validation/join_coverage.csv (incl. markets-per-itinerary distribution).
"""
import csv, os, sys, duckdb

ROOT = sys.argv[1]
CL = os.path.join(ROOT, "02_Cleaned_Data").replace("\\", "/")
VAL = os.path.join(ROOT, "01_Data", "Documentation", "validation")
con = duckdb.connect()
con.execute(f"SET memory_limit='3GB'; SET temp_directory='{CL}/_tmp'; SET preserve_insertion_order=false")
MONTHS = ("04", "05", "06")
F = lambda t, m: f"'{CL}/{t}/{t}_2026_{m}.parquet'"
T100 = lambda m: f"'{CL}/traffic_capacity/t100_segment_2026_{m}.parquet'"
AL, AP = f"'{CL}/airlines/airlines.parquet'", f"'{CL}/airports/airports.parquet'"
out = []

def cov(check, month, left_desc, sql_total_matched_keys):
    """sql returns rows_total, rows_matched, keys_total, keys_matched."""
    a = con.execute(sql_total_matched_keys).fetchone()
    out.append(dict(check=check, month=month, direction=left_desc, rows_total=a[0], rows_matched=a[1],
                    rows_unmatched=a[0] - a[1], pct_rows_matched=round(100 * a[1] / a[0], 4) if a[0] else 0,
                    distinct_keys=a[2], distinct_keys_unmatched=a[2] - a[3]))
    print(out[-1], flush=True)

def fk(check, m, src, col, dim, dimcol):
    cov(check, m, f"{col} -> {dimcol}", f"""
      SELECT count(*), count(d.k), count(DISTINCT s.v), count(DISTINCT CASE WHEN d.k IS NOT NULL THEN s.v END)
      FROM (SELECT {col} AS v FROM {src}) s LEFT JOIN (SELECT DISTINCT {dimcol} AS k FROM {dim}) d ON d.k = s.v""")

for m in MONTHS:
    fk("flights carrier -> airlines", m, F("flights", m), "DOT_ID_Reporting_Airline", AL, "airline_id")
    fk("flights origin -> airports", m, F("flights", m), "OriginAirportID", AP, "airport_id")
    fk("flights dest -> airports", m, F("flights", m), "DestAirportID", AP, "airport_id")
    fk("T-100 carrier -> airlines", m, T100(m), "AIRLINE_ID", AL, "airline_id")
    fk("T-100 origin -> airports", m, T100(m), "ORIGIN_AIRPORT_ID", AP, "airport_id")
    fk("T-100 dest -> airports", m, T100(m), "DEST_AIRPORT_ID", AP, "airport_id")
    fk("market reporting carrier -> airlines", m, F("db1c_market", m), "RpCarrierAirlineID", AL, "airline_id")
    fk("market origin -> airports", m, F("db1c_market", m), "OriginAirportID", AP, "airport_id")
    fk("market dest -> airports", m, F("db1c_market", m), "DestAirportID", AP, "airport_id")
    fk("ticket reporting carrier -> airlines", m, F("db1c_ticket", m), "RpCarrierAirlineID", AL, "airline_id")
    fk("ticket issuing carrier -> airlines", m, F("db1c_ticket", m), "IssuingCarrierAirlineID", AL, "airline_id")
    fk("ticket origin -> airports", m, F("db1c_ticket", m), "OriginAirportID", AP, "airport_id")

    # DB1C Market <-> Ticket on ItinID (documented link), both directions
    con.execute(f"CREATE OR REPLACE TEMP TABLE mk AS SELECT ItinID, count(*) AS n_markets FROM {F('db1c_market', m)} GROUP BY ItinID")
    con.execute(f"CREATE OR REPLACE TEMP TABLE tk AS SELECT ItinID FROM {F('db1c_ticket', m)}")
    cov("market ItinID -> ticket ItinID", m, "market rows whose itinerary is in Ticket",
        f"SELECT sum(n_markets), sum(n_markets) FILTER (WHERE t.ItinID IS NOT NULL), count(*), count(t.ItinID) FROM mk LEFT JOIN tk t USING (ItinID)")
    cov("ticket ItinID -> market ItinID", m, "tickets that have at least one market",
        "SELECT count(*), count(mk.ItinID), count(*), count(mk.ItinID) FROM tk LEFT JOIN mk USING (ItinID)")
    for n, c in con.execute("SELECT least(n_markets, 4), count(*) FROM mk GROUP BY 1 ORDER BY 1").fetchall():
        out.append(dict(check="markets per itinerary (4 = 4 or more)", month=m, direction=f"{n} market(s)", rows_total=c,
                        rows_matched="", rows_unmatched="", pct_rows_matched="", distinct_keys="", distinct_keys_unmatched=""))

    # On-Time <-> T-100 at carrier + directed airport pair + month (passenger service only)
    con.execute(f"""CREATE OR REPLACE TEMP TABLE ot AS SELECT DOT_ID_Reporting_Airline a, OriginAirportID o, DestAirportID d, count(*) n
                    FROM {F('flights', m)} GROUP BY ALL""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE tt AS SELECT AIRLINE_ID a, ORIGIN_AIRPORT_ID o, DEST_AIRPORT_ID d, sum(DEPARTURES_PERFORMED) n
                    FROM {T100(m)} WHERE flag_passenger_service = 1 AND DEPARTURES_PERFORMED > 0 GROUP BY ALL""")
    cov("on-time route -> T-100 route", m, "flights whose carrier+origin+dest exists in T-100 passenger service",
        "SELECT sum(ot.n), sum(ot.n) FILTER (WHERE tt.a IS NOT NULL), count(*), count(tt.a) FROM ot LEFT JOIN tt USING (a, o, d)")
    cov("T-100 route -> on-time route (on-time carriers only)", m, "T-100 departures of on-time reporting carriers whose route is in On-Time",
        "SELECT sum(tt.n), sum(tt.n) FILTER (WHERE ot.a IS NOT NULL), count(*), count(ot.a) FROM tt LEFT JOIN ot USING (a, o, d) WHERE tt.a IN (SELECT DISTINCT a FROM ot)")

with open(os.path.join(VAL, "join_coverage.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, out[0].keys()); w.writeheader(); w.writerows(out)
print("done")
