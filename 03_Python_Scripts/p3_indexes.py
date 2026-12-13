"""Phase 3, step 2: create indexes chosen from query plans, with before/after evidence.

Usage: python -I p3_indexes.py <project_root> [collection ...]
For each candidate index a representative query from the planned business questions is
explained (executionStats) without the index, the index is built, and the query is explained
again. Results go to 04_MongoDB/index_plans.csv. An index is kept only if it cuts documents
examined; otherwise it is dropped again and the row says so. Index sizes come from collStats.
"""
import csv, os, shutil, sys
import pymongo

ROOT = sys.argv[1]
DB = pymongo.MongoClient("mongodb://127.0.0.1:27018")["aviation_q2_2026"]
OUT = os.path.join(ROOT, "04_MongoDB", "index_plans.csv")

# (collection, index keys, query filter, purpose)
CANDIDATES = [
    ("flights", [("DOT_ID_Reporting_Airline", 1), ("Month", 1)],
     {"DOT_ID_Reporting_Airline": 19790, "Month": 6}, "carrier reliability by month (punctuality question)"),
    ("flights", [("OriginAirportID", 1), ("Month", 1)],
     {"OriginAirportID": 10397, "Month": 5}, "airport departure delays / taxi-out (congestion question)"),
    ("flights", [("FlightDate", 1)],
     {"FlightDate": {"$gte": __import__("datetime").datetime(2026, 6, 1), "$lt": __import__("datetime").datetime(2026, 6, 8)}}, "date-range drill-down"),
    ("traffic_capacity", [("ORIGIN_AIRPORT_ID", 1), ("DEST_AIRPORT_ID", 1), ("MONTH", 1)],
     {"ORIGIN_AIRPORT_ID": 12892, "DEST_AIRPORT_ID": 12478, "MONTH": 4}, "route load factor (capacity question)"),
    ("traffic_capacity", [("AIRLINE_ID", 1), ("MONTH", 1)],
     {"AIRLINE_ID": 19805, "MONTH": 5}, "carrier capacity by month"),
    ("db1c_market", [("OriginAirportID", 1), ("DestAirportID", 1), ("RpMonth", 1)],
     {"OriginAirportID": 12892, "DestAirportID": 12478, "RpMonth": 4}, "market fares on a route (fare competition question)"),
    ("db1c_ticket", [("OriginAirportID", 1), ("RpMonth", 1)],
     {"OriginAirportID": 12892, "RpMonth": 4}, "itinerary fares by origin"),
]

def stats(col, flt):
    e = DB.command("explain", {"find": col, "filter": flt}, verbosity="executionStats")
    s = e["executionStats"]
    plan = e["queryPlanner"]["winningPlan"]
    stage = plan.get("stage") or plan.get("queryPlan", {}).get("stage")
    inner = plan.get("inputStage") or plan.get("queryPlan", {}).get("inputStage") or {}
    return s["nReturned"], s["totalDocsExamined"], s["executionTimeMillis"], f"{stage}>{inner.get('stage', '')}".strip(">")

wanted = sys.argv[2:] or sorted({c[0] for c in CANDIDATES})
rows = list(csv.DictReader(open(OUT, encoding="utf-8"))) if os.path.exists(OUT) else []
rows = [r for r in rows if r["collection"] not in wanted]
for col, keys, flt, purpose in CANDIDATES:
    if col not in wanted:
        continue
    name = "_".join(f"{k}_{d}" for k, d in keys)
    if name in DB[col].index_information():
        DB[col].drop_index(name)
    b = stats(col, flt)
    if shutil.disk_usage(ROOT).free / 1e9 < 2.0:
        rows.append(dict(collection=col, index=name, purpose=purpose, query=str(flt), returned=b[0], docs_examined_before=b[1],
                         ms_before=b[2], plan_before=b[3], docs_examined_after="", ms_after="", plan_after="", index_mb="", decision="not built: under 2 GB free"))
        continue
    DB[col].create_index(keys, name=name)
    a = stats(col, flt)
    size = DB.command("collStats", col)["indexSizes"].get(name, 0) / 1e6
    keep = a[1] < b[1]
    if not keep:
        DB[col].drop_index(name)
    rows.append(dict(collection=col, index=name, purpose=purpose, query=str(flt), returned=b[0], docs_examined_before=b[1],
                     ms_before=b[2], plan_before=b[3], docs_examined_after=a[1], ms_after=a[2], plan_after=a[3],
                     index_mb=round(size, 1), decision="kept" if keep else "dropped (no gain)"))
    print(rows[-1], flush=True)
with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
print("done")
