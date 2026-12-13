"""PS02 Airport congestion (owner: Dhruv Singh; stakeholder: airport operations manager).

Decision: which airport and departure hour to investigate first for peak-hour measures.
Usage: python -I PS02_airport_congestion.py <project_root>

Definitions (07_Documentation/metric_specification.md):
  unit       origin airport x scheduled departure hour (local time; hour = CRSDepTime // 100)
  airport    eligible if >= 5,000 scheduled departures (all On-Time records) in Q2
  cell       ranked only if >= 100 departed flights with a TaxiOut value
  metrics    exact median TaxiOut (departed flights), mean DepDelay (departed flights with DepDelay),
             observation counts shown with every value
Steps: MongoDB pipeline -> CSV -> independent DuckDB recomputation on cleaned Parquet -> chart from CSV.
"""
import csv, json, os, sys
import duckdb, pymongo
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = sys.argv[1]
OUT = os.path.join(ROOT, "05_Queries", "outputs")
PNG = os.path.join(ROOT, "06_Dashboard", "fallback_charts")
CL = os.path.join(ROOT, "02_Cleaned_Data", "flights").replace("\\", "/")
db = pymongo.MongoClient("mongodb://127.0.0.1:27018")["aviation_q2_2026"]
MIN_AIRPORT, MIN_CELL = 5000, 100

AIRPORTS = [
    {"$group": {"_id": "$OriginAirportID", "code": {"$first": "$Origin"}, "city": {"$first": "$OriginCityName"},
                "scheduled_departures": {"$sum": 1}, "cancelled": {"$sum": "$Cancelled"}}},
    {"$match": {"scheduled_departures": {"$gte": MIN_AIRPORT}}},
    {"$sort": {"scheduled_departures": -1}},
]
airports = list(db.flights.aggregate(AIRPORTS, allowDiskUse=True))
ids = [a["_id"] for a in airports]

def exact_median(field):
    """exact median of a pushed, sorted array (avoids the approximate $median accumulator)"""
    arr, n = f"$sorted_{field}", {"$size": f"$sorted_{field}"}
    lo = {"$arrayElemAt": [arr, {"$floor": {"$divide": [{"$subtract": [n, 1]}, 2]}}]}
    hi = {"$arrayElemAt": [arr, {"$ceil": {"$divide": [{"$subtract": [n, 1]}, 2]}}]}
    return {"$divide": [{"$add": [lo, hi]}, 2]}

CELLS = [
    {"$match": {"OriginAirportID": {"$in": ids}, "Cancelled": 0}},
    {"$addFields": {"dep_hour": {"$toInt": {"$substrCP": ["$CRSDepTime", 0, 2]}}}},
    {"$group": {"_id": {"airport_id": "$OriginAirportID", "airport": "$Origin", "dep_hour": "$dep_hour"},
                "departed_flights": {"$sum": 1},
                "taxi": {"$push": "$TaxiOut"},
                "dep_delay_n": {"$sum": {"$cond": [{"$ne": [{"$type": "$DepDelay"}, "missing"]}, 1, 0]}},
                "mean_dep_delay_min": {"$avg": "$DepDelay"}}},
    {"$addFields": {"sorted_taxi": {"$sortArray": {"input": {"$filter": {"input": "$taxi", "cond": {"$ne": ["$$this", None]}}}, "sortBy": 1}}}},
    {"$addFields": {"taxi_out_n": {"$size": "$sorted_taxi"}}},
    {"$match": {"taxi_out_n": {"$gte": MIN_CELL}}},
    {"$project": {"_id": 0, "airport": "$_id.airport", "airport_id": "$_id.airport_id", "dep_hour": "$_id.dep_hour",
                  "departed_flights": 1, "taxi_out_n": 1, "dep_delay_n": 1,
                  "median_taxi_out_min": exact_median("taxi"),
                  "mean_dep_delay_min": {"$round": ["$mean_dep_delay_min", 2]}}},
    {"$sort": {"median_taxi_out_min": -1, "mean_dep_delay_min": -1}},
]
cells = list(db.flights.aggregate(CELLS, allowDiskUse=True))
for name, p in (("airports", AIRPORTS), ("airport_hour", CELLS)):
    json.dump(p, open(os.path.join(OUT, f"PS02_pipeline_{name}.json"), "w"), indent=2)

ap = {a["_id"]: a for a in airports}
apt = {}
for c in cells:  # airport-level medians are recomputed below in DuckDB; here keep cell outputs
    pass
with open(os.path.join(OUT, "PS02_airport_hour.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, ["airport", "airport_id", "city", "dep_hour", "departed_flights", "taxi_out_n", "dep_delay_n",
                           "median_taxi_out_min", "mean_dep_delay_min"])
    w.writeheader()
    for c in cells:
        w.writerow({**c, "city": ap[c["airport_id"]]["city"]})
with open(os.path.join(OUT, "PS02_airports.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, ["airport", "airport_id", "city", "scheduled_departures", "cancelled"])
    w.writeheader()
    for a in airports:
        w.writerow({"airport": a["code"], "airport_id": a["_id"], "city": a["city"],
                    "scheduled_departures": a["scheduled_departures"], "cancelled": a["cancelled"]})
print("airports", len(airports), "cells", len(cells))

# ---- reconciliation against cleaned Parquet (DuckDB, independent of MongoDB)
con = duckdb.connect()
F = f"'{CL}/*.parquet'"
d = con.execute(f"""WITH ap AS (SELECT OriginAirportID FROM {F} GROUP BY 1 HAVING count(*) >= {MIN_AIRPORT})
    SELECT Origin, CAST(substr(CRSDepTime, 1, 2) AS INT) h, count(*) n, count(TaxiOut) nt, count(DepDelay) nd,
           median(TaxiOut) mt, round(avg(DepDelay), 2) md
    FROM {F} WHERE Cancelled = 0 AND OriginAirportID IN (SELECT * FROM ap) GROUP BY 1, 2 HAVING count(TaxiOut) >= {MIN_CELL}""").fetchall()
dd = {(a, h): (n, nt, nd, mt, md) for a, h, n, nt, nd, mt, md in d}
diff = sum(1 for c in cells if dd.get((c["airport"], c["dep_hour"])) is None or
           (c["departed_flights"], c["taxi_out_n"], c["dep_delay_n"]) != dd[(c["airport"], c["dep_hour"])][:3] or
           abs(c["median_taxi_out_min"] - dd[(c["airport"], c["dep_hour"])][3]) > 1e-9 or
           abs(c["mean_dep_delay_min"] - dd[(c["airport"], c["dep_hour"])][4]) > 0.011)
na = con.execute(f"SELECT count(*), sum(n) FROM (SELECT count(*) n FROM {F} GROUP BY OriginAirportID HAVING count(*) >= {MIN_AIRPORT})").fetchone()
tot = con.execute(f"SELECT count(*) FROM {F}").fetchone()[0]
checks = [
    dict(check="eligible airports (>= 5,000 scheduled departures)", mongodb=len(airports), duckdb_parquet=na[0], match=len(airports) == na[0]),
    dict(check="scheduled departures at eligible airports", mongodb=sum(a["scheduled_departures"] for a in airports), duckdb_parquet=int(na[1]),
         match=sum(a["scheduled_departures"] for a in airports) == na[1]),
    dict(check="airport-hour cells (>= 100 taxi-out observations)", mongodb=len(cells), duckdb_parquet=len(dd), match=len(cells) == len(dd)),
    dict(check="cells whose counts, median taxi-out or mean delay differ", mongodb=diff, duckdb_parquet=0, match=diff == 0),
    dict(check=f"share of all scheduled departures at eligible airports: {100 * na[1] / tot:.1f}%", mongodb=int(na[1]), duckdb_parquet=tot, match="info"),
]
with open(os.path.join(OUT, "PS02_reconciliation.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, checks[0].keys()); w.writeheader(); w.writerows(checks)
for c in checks:
    print(c)
if not all(c["match"] in (True, "info") for c in checks):
    sys.exit("PS02 reconciliation FAILED")

# ---- chart from the reconciled CSV: heatmap of median taxi-out for the 20 airports whose worst hour is highest
rows = list(csv.DictReader(open(os.path.join(OUT, "PS02_airport_hour.csv"), encoding="utf-8")))
peak = {}
for r in rows:
    peak[r["airport"]] = max(peak.get(r["airport"], 0), float(r["median_taxi_out_min"]))
top = sorted(peak, key=lambda a: -peak[a])[:20]
hours = list(range(5, 24))
grid = [[float("nan")] * len(hours) for _ in top]
for r in rows:
    if r["airport"] in top and int(r["dep_hour"]) in hours:
        grid[top.index(r["airport"])][hours.index(int(r["dep_hour"]))] = float(r["median_taxi_out_min"])
fig, ax = plt.subplots(figsize=(14, 8))
im = ax.imshow(grid, aspect="auto", cmap="YlOrRd")
ax.set_xticks(range(len(hours)), [f"{h:02d}" for h in hours]); ax.set_yticks(range(len(top)), top)
ax.set_xlabel("Scheduled departure hour (local)"); ax.set_ylabel("Origin airport (20 with highest peak-hour median taxi-out)")
for i in range(len(top)):
    for j in range(len(hours)):
        if grid[i][j] == grid[i][j]:
            ax.text(j, i, f"{grid[i][j]:.0f}", ha="center", va="center", fontsize=7)
fig.colorbar(im, label="Median taxi-out (minutes)")
ax.set_title("PS02 Median taxi-out by airport and departure hour, Q2 2026 (cells with >= 100 departed flights; blank = below minimum)")
fig.tight_layout(); fig.savefig(os.path.join(PNG, "PS02_congestion_heatmap.png"), dpi=150)
print("chart saved")
