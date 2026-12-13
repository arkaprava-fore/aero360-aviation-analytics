"""Phase 2, step 1: copy each raw Q2 file into a column-preserving Parquet staging copy.

Usage: python -I p2_stage.py <project_root>
Reads raw files only (never modifies them). Every column is kept as text so that
nothing is silently coerced; typing happens in p2_clean.py where failed casts are counted.
DB1C Ticket: the BTS ZIP already ships a .parquet member, which is extracted as-is.
"""
import os, sys, zipfile, duckdb

ROOT = sys.argv[1]
RAW = os.path.join(ROOT, "01_Data", "Raw")
STG = os.path.join(ROOT, "02_Cleaned_Data", "_staging")
os.makedirs(STG, exist_ok=True)
con = duckdb.connect()
con.execute(f"SET memory_limit='3GB'; SET temp_directory='{os.path.join(STG, '_tmp').replace(chr(92), '/')}'; SET preserve_insertion_order=false")

def q(p):
    return p.replace("\\", "/")

def csv_to_parquet(src, dst, enc="utf-8"):
    if os.path.exists(dst):
        print("exists", dst); return
    con.execute(f"""COPY (SELECT * FROM read_csv('{q(src)}', all_varchar=true, header=true, quote='"',
                    null_padding=true, strict_mode=false, filename=false, encoding='{enc}'))
                    TO '{q(dst)}' (FORMAT parquet, COMPRESSION zstd)""")
    print("staged", dst, flush=True)

ontime = {4: "On_Time_Reporting_2026_4.csv", 5: "On_Time_Reporting_2026_5.csv", 6: "On_Time_Reporting_C2026_6.csv"}
stamp = {4: "15JUL2026", 5: "20AUG2026", 6: "16SEP2026"}
for m in (4, 5, 6):
    csv_to_parquet(os.path.join(RAW, "On_Time", ontime[m]), os.path.join(STG, f"ontime_2026_{m:02d}.parquet"))
mname = {4: "April", 5: "May", 6: "June"}
local = lambda kind, m, ext: os.path.join(RAW, "DB1C", f"DB1C_{kind}_2026-{m:02d}_{mname[m]}__BTS_released_{stamp[m]}.{ext}")
for m in (4, 5, 6):
    csv_to_parquet(local("MARKET", m, "csv"), os.path.join(STG, f"market_2026_{m:02d}.parquet"))
for m in (4, 5, 6):
    dst = os.path.join(STG, f"ticket_2026_{m:02d}.parquet")
    if not os.path.exists(dst):
        z = zipfile.ZipFile(local("TICKET", m, "zip"))
        with z.open(f"DB1C.TICKET.2026{m:02d}.{stamp[m]}.parquet") as s, open(dst, "wb") as d:
            while chunk := s.read(1 << 24):
                d.write(chunk)
        print("staged", dst, flush=True)
for m in (4, 5, 6):  # CSVs extracted beside the T-100 ZIPs
    csv_to_parquet(os.path.join(RAW, "T-100", f"T100D_SEGMENT_ALL_CARRIER_2026_{m:02d}.csv"), os.path.join(STG, f"t100_2026_{m:02d}.parquet"))
for name, rel in [("airlines", "Airline_Master/L_AIRLINE_ID.csv"), ("airports_bts", "Airport_Master/L_AIRPORT_ID.csv"),
                  ("airports_ourairports", "Airport_Master/airports.csv")]:
    csv_to_parquet(os.path.join(RAW, *rel.split("/")), os.path.join(STG, f"{name}.parquet"), "latin-1" if name == "airports_bts" else "utf-8")

# row-count reconciliation against the Phase 1 manifest
for f in sorted(os.listdir(STG)):
    if f.endswith(".parquet"):
        n = con.execute(f"SELECT count(*) FROM '{q(os.path.join(STG, f))}'").fetchone()[0]
        print(f"{f}\t{n}")
