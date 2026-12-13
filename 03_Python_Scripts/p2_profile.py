"""Phase 2, step 2: profile every staged column and the candidate keys.

Usage: python -I p2_profile.py <project_root>
Writes 01_Data/Documentation/validation/profile_columns.csv and profile_keys.csv.
"""
import csv, os, sys, duckdb

ROOT = sys.argv[1]
STG = os.path.join(ROOT, "02_Cleaned_Data", "_staging").replace("\\", "/")
OUT = os.path.join(ROOT, "01_Data", "Documentation", "validation")
os.makedirs(OUT, exist_ok=True)
con = duckdb.connect()
con.execute(f"SET memory_limit='3GB'; SET temp_directory='{STG}/_tmp'; SET preserve_insertion_order=false")

TABLES = {f[:-8]: f"{STG}/{f}" for f in sorted(os.listdir(STG)) if f.endswith(".parquet")}

col_rows = []
for t, path in TABLES.items():
    cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM '{path}'").fetchall()]
    types = dict(con.execute(f"SELECT column_name, column_type FROM (DESCRIBE SELECT * FROM '{path}')").fetchall())
    aggs = []
    for c in cols:
        qc = f'"{c}"'
        txt = f"NULLIF(trim(CAST({qc} AS VARCHAR)), '')"
        aggs += [f"count(*) FILTER (WHERE {txt} IS NULL)",
                 f"approx_count_distinct({qc})",
                 f"count(*) FILTER (WHERE {txt} IS NOT NULL AND TRY_CAST({txt} AS DOUBLE) IS NULL)",
                 f"min(TRY_CAST({txt} AS DOUBLE))", f"max(TRY_CAST({txt} AS DOUBLE))",
                 f"min({txt})", f"max({txt})"]
    n = con.execute(f"SELECT count(*) FROM '{path}'").fetchone()[0]
    res = [n]
    step = 7 * 12  # 12 columns per pass keeps memory bounded on wide tables
    for j in range(0, len(aggs), step):
        res += list(con.execute(f"SELECT {', '.join(aggs[j:j + step])} FROM '{path}'").fetchone())
    for i, c in enumerate(cols):
        v = res[1 + 7 * i: 8 + 7 * i]
        col_rows.append({"table": t, "column": c, "staged_type": types[c], "rows": n, "null_or_blank": v[0],
                         "pct_null": round(100 * v[0] / n, 3) if n else 0, "approx_distinct": v[1],
                         "non_numeric_values": v[2], "num_min": v[3], "num_max": v[4], "text_min": v[5], "text_max": v[6]})
    print("profiled", t, n, flush=True)

with open(os.path.join(OUT, "profile_columns.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, col_rows[0].keys()); w.writeheader(); w.writerows(col_rows)

# candidate-key / duplicate checks
KEYS = {
    "ontime": ["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "OriginAirportID", "DestAirportID", "CRSDepTime"],
    "market": ["MktID"],
    "ticket": ["ItinID"],
    "t100": ["AIRLINE_ID", "UNIQUE_CARRIER", "ORIGIN_AIRPORT_ID", "DEST_AIRPORT_ID", "AIRCRAFT_TYPE", "AIRCRAFT_CONFIG", "CLASS", "MONTH"],
    "airlines": ["Code"], "airports_bts": ["Code"], "airports_ourairports": ["id"],
}
key_rows = []
for t, path in TABLES.items():
    k = KEYS[t.split("_2026")[0]]
    kc = ", ".join(f'"{c}"' for c in k)
    n, nk = con.execute(f"SELECT count(*), count(DISTINCT ({kc})) FROM '{path}'").fetchone()
    exact = n - con.execute(f"SELECT count(*) FROM (SELECT DISTINCT * FROM '{path}')").fetchone()[0]
    key_rows.append({"table": t, "key": "+".join(k), "rows": n, "distinct_keys": nk, "rows_with_repeated_key": n - nk,
                     "exact_duplicate_rows": exact})
    print("keys", key_rows[-1], flush=True)
with open(os.path.join(OUT, "profile_keys.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, key_rows[0].keys()); w.writeheader(); w.writerows(key_rows)
