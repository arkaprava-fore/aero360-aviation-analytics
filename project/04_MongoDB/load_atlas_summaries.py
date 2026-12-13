"""Load the small, reconciled summary tables to MongoDB Atlas for the Atlas Charts dashboards.

Usage: python -I load_atlas_summaries.py <project_root>
Reads ATLAS_URI (or ATLAS_MONGO_URI) from <project_root>/.env; the URI is never printed.
Full data stays on the local MongoDB; Atlas only receives the summary CSVs from 05_Queries/outputs
(well within the free-tier 512 MB). Re-running replaces each collection, so it is idempotent.
"""
import csv, os, sys
import pymongo

ROOT = sys.argv[1]
env = {}
for line in open(os.path.join(ROOT, ".env"), encoding="utf-8"):
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.split("=", 1); env[k.strip()] = v.strip().strip('"').strip("'")
uri = env.get("ATLAS_URI") or env.get("ATLAS_MONGO_URI")
if not uri or "<" in uri:
    sys.exit("ATLAS_URI is missing in .env")
DB = env.get("ATLAS_DB", "aero360_dashboard")
OUT = os.path.join(ROOT, "05_Queries", "outputs")
TABLES = {
    "ps01_airline": "PS01_airline.csv", "ps01_airline_route": "PS01_airline_route.csv",
    "ps01_airline_route_monthly": "PS01_airline_route_monthly.csv",
    "ps02_airport_hour": "PS02_airport_hour.csv", "ps02_airports": "PS02_airports.csv",
    "ps03_load_factor_bands": "PS03_load_factor_bands.csv", "ps03_airline_route_month": "PS03_airline_route_month.csv",
    "ps03_review_shortlist": "PS03_review_shortlist.csv",
    "ps04_routes": "PS04_routes.csv",
    "ps05_markets": "PS05_markets.csv", "ps05_shortlist": "PS05_shortlist.csv",
    "ps06_route_scores": "PS06_route_scores.csv", "ps06_top10": "PS06_top10.csv", "ps06_sensitivity": "PS06_sensitivity.csv",
}

def num(v):
    if v == "" or v is None:
        return None
    try:
        f = float(v)
        return int(f) if f.is_integer() and "." not in v else f
    except ValueError:
        return v

KEEP_TEXT = {"origin", "dest", "airline", "airport", "top_carrier", "load_factor_band", "flag", "action", "scheme", "routes_in_top10"}
db = pymongo.MongoClient(uri, serverSelectionTimeoutMS=20000)[DB]
db.command("ping")
report = []
for coll, f in TABLES.items():
    rows = [{k: (v if k in KEEP_TEXT else num(v)) for k, v in r.items()} for r in csv.DictReader(open(os.path.join(OUT, f), encoding="utf-8"))]
    for r in rows:  # route label for charts
        if "origin" in r and "dest" in r:
            r["route"] = f"{r['origin']}-{r['dest']}"
    db[coll].drop(); db[coll].insert_many(rows)
    n = db[coll].count_documents({})
    report.append((coll, len(rows), n, n == len(rows)))
    print(f"{coll}: csv {len(rows)} -> atlas {n} {'OK' if n == len(rows) else 'MISMATCH'}")
with open(os.path.join(ROOT, "04_MongoDB", "atlas_load_log.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(["collection", "csv_rows", "atlas_documents", "match"]); w.writerows(report)
if not all(r[3] for r in report):
    sys.exit("Atlas load mismatch")
print("Atlas database:", DB, "| collections:", len(report))
