"""PS04 Seat capacity (owner: Tushar Raj; stakeholder: network planning team).

Decision: which routes should gain or lose seats.
Usage: python -I PS04_seat_capacity.py <project_root>

Definitions (07_Documentation/metric_specification.md):
  unit        directional airport route (all carriers), by month and Q2 total, T-100 CLASS = 'F', SEATS > 0
  floor       >= 90 DEPARTURES_PERFORMED summed over Q2 (about 1 a day)
  load factor sum(PASSENGERS) / sum(SEATS)
  flags       sustained_high = >= 0.85 in all three months; spike = >= 0.85 in exactly one month;
              sustained_low = < 0.60 in all three months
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
CL = os.path.join(ROOT, "02_Cleaned_Data").replace("\\", "/")
db = pymongo.MongoClient("mongodb://127.0.0.1:27018")["aviation_q2_2026"]
MIN_DEP, HIGH, LOW = 90, 0.85, 0.60

PIPE = [
    {"$match": {"CLASS": "F", "SEATS": {"$gt": 0}}},
    {"$group": {"_id": {"o": "$ORIGIN", "d": "$DEST", "m": "$MONTH"},
                "seats": {"$sum": "$SEATS"}, "pax": {"$sum": "$PASSENGERS"}, "dep": {"$sum": "$DEPARTURES_PERFORMED"}}},
    {"$sort": {"_id.m": 1}},
    {"$group": {"_id": {"o": "$_id.o", "d": "$_id.d"},
                "seats": {"$sum": "$seats"}, "pax": {"$sum": "$pax"}, "dep": {"$sum": "$dep"},
                "months": {"$push": {"m": "$_id.m", "lf": {"$divide": ["$pax", "$seats"]}, "seats": "$seats", "pax": "$pax"}}}},
    {"$match": {"dep": {"$gte": MIN_DEP}}},
    {"$addFields": {"q2_lf": {"$divide": ["$pax", "$seats"]}, "n_months": {"$size": "$months"},
                    "high_months": {"$size": {"$filter": {"input": "$months", "cond": {"$gte": ["$$this.lf", HIGH]}}}},
                    "low_months": {"$size": {"$filter": {"input": "$months", "cond": {"$lt": ["$$this.lf", LOW]}}}}}},
    {"$addFields": {"flag": {"$switch": {"branches": [
        {"case": {"$and": [{"$eq": ["$n_months", 3]}, {"$eq": ["$high_months", 3]}]}, "then": "sustained_high"},
        {"case": {"$eq": ["$high_months", 1]}, "then": "spike"},
        {"case": {"$and": [{"$eq": ["$n_months", 3]}, {"$eq": ["$low_months", 3]}]}, "then": "sustained_low"}],
        "default": "normal"}}}},
    {"$sort": {"q2_lf": -1}},
]
routes = list(db.traffic_capacity.aggregate(PIPE, allowDiskUse=True))
json.dump(PIPE, open(os.path.join(OUT, "PS04_pipeline_route.json"), "w"), indent=2)
cols = ["origin", "dest", "flag", "q2_load_factor", "lf_apr", "lf_may", "lf_jun", "seats", "passengers", "departures_performed"]
out = []
for r in routes:
    lf = {x["m"]: round(x["lf"], 4) for x in r["months"]}
    out.append({"origin": r["_id"]["o"], "dest": r["_id"]["d"], "flag": r["flag"], "q2_load_factor": round(r["q2_lf"], 4),
                "lf_apr": lf.get(4), "lf_may": lf.get(5), "lf_jun": lf.get(6), "seats": r["seats"], "passengers": r["pax"],
                "departures_performed": r["dep"]})
with open(os.path.join(OUT, "PS04_routes.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(out)
cnt = {}
for r in out:
    cnt[r["flag"]] = cnt.get(r["flag"], 0) + 1
print("routes", len(out), cnt)

# ---- reconciliation (DuckDB on cleaned Parquet)
con = duckdb.connect()
TC = f"'{CL}/traffic_capacity/*.parquet'"
con.execute(f"""CREATE TABLE m AS SELECT ORIGIN o, DEST d, MONTH mo, sum(SEATS) s, sum(PASSENGERS) p, sum(DEPARTURES_PERFORMED) dep
                FROM {TC} WHERE CLASS = 'F' AND SEATS > 0 GROUP BY ALL""")
con.execute(f"""CREATE TABLE r AS SELECT o, d, sum(s) s, sum(p) p, sum(dep) dep, sum(p) / sum(s) lf, count(*) nm,
                count(*) FILTER (WHERE p / s >= {HIGH}) hi, count(*) FILTER (WHERE p / s < {LOW}) lo
                FROM m GROUP BY ALL HAVING sum(dep) >= {MIN_DEP}""")
dd = {(o, d): (int(s), int(p), int(dep), f) for o, d, s, p, dep, f in con.execute("""SELECT o, d, s, p, dep,
      CASE WHEN nm = 3 AND hi = 3 THEN 'sustained_high' WHEN hi = 1 THEN 'spike' WHEN nm = 3 AND lo = 3 THEN 'sustained_low'
      ELSE 'normal' END FROM r""").fetchall()}
diff = sum(1 for r in out if dd.get((r["origin"], r["dest"])) != (r["seats"], r["passengers"], r["departures_performed"], r["flag"]))
tot = con.execute(f"SELECT sum(PASSENGERS) FROM {TC} WHERE CLASS = 'F' AND SEATS > 0").fetchone()[0]
cov = sum(r["passengers"] for r in out)
dcnt = dict(con.execute("""SELECT CASE WHEN nm = 3 AND hi = 3 THEN 'sustained_high' WHEN hi = 1 THEN 'spike'
      WHEN nm = 3 AND lo = 3 THEN 'sustained_low' ELSE 'normal' END f, count(*) FROM r GROUP BY 1""").fetchall())
checks = [
    dict(check="routes with >= 90 departures performed", mongodb=len(out), duckdb_parquet=len(dd), match=len(out) == len(dd)),
    dict(check="routes whose seats, passengers, departures or flag differ", mongodb=diff, duckdb_parquet=0, match=diff == 0),
    *[dict(check=f"routes flagged {k}", mongodb=cnt.get(k, 0), duckdb_parquet=dcnt.get(k, 0), match=cnt.get(k, 0) == dcnt.get(k, 0))
      for k in ("sustained_high", "spike", "sustained_low", "normal")],
    dict(check=f"share of class F passengers on eligible routes: {100 * cov / tot:.1f}%", mongodb=cov, duckdb_parquet=int(tot), match="info"),
]
# sensitivity: how many sustained_high routes remain at 0.80 / 0.90
for t in (0.80, 0.90):
    n = con.execute(f"SELECT count(*) FROM (SELECT o, d FROM m GROUP BY ALL HAVING sum(dep) >= {MIN_DEP} AND count(*) = 3 AND min(p / s) >= {t})").fetchone()[0]
    checks.append(dict(check=f"sensitivity: sustained-high routes if threshold = {t:.2f}", mongodb="", duckdb_parquet=n, match="info"))
with open(os.path.join(OUT, "PS04_reconciliation.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, checks[0].keys()); w.writeheader(); w.writerows(checks)
for c in checks:
    print(c)
if not all(c["match"] in (True, "info") for c in checks):
    sys.exit("PS04 reconciliation FAILED")

# ---- chart from the reconciled CSV
rows = list(csv.DictReader(open(os.path.join(OUT, "PS04_routes.csv"), encoding="utf-8")))
hi = sorted([r for r in rows if r["flag"] == "sustained_high"], key=lambda r: -int(r["departures_performed"]))[:12]
lo = sorted([r for r in rows if r["flag"] == "sustained_low"], key=lambda r: -int(r["departures_performed"]))[:12]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(16, 7))
for ax, sel, col, ttl in ((a1, hi, "#cc5544", f"A. Busiest sustained-high routes (>= 85% every month; {cnt.get('sustained_high', 0)} routes): add seats"),
                          (a2, lo, "#3366aa", f"B. Busiest sustained-low routes (< 60% every month; {cnt.get('sustained_low', 0)} routes): trim seats")):
    lab = [f"{r['origin']}-{r['dest']} (dep {int(r['departures_performed']):,})" for r in sel][::-1]
    for i, k in enumerate(("lf_apr", "lf_may", "lf_jun")):
        ax.barh([j + (i - 1) * 0.27 for j in range(len(sel))], [float(r[k]) * 100 for r in sel][::-1], height=0.27,
                color=col, alpha=0.45 + 0.25 * i, label=["Apr", "May", "Jun"][i])
    ax.set_yticks(range(len(sel)), lab); ax.axvline(85, ls="--", c="k", lw=0.8); ax.axvline(60, ls=":", c="k", lw=0.8)
    ax.set_xlabel("Monthly load factor (%)"); ax.set_title(ttl, fontsize=10); ax.legend(fontsize=8); ax.set_xlim(0, 105)
fig.suptitle("PS04 Seat capacity, Q2 2026: T-100 class F, all carriers, routes with >= 90 departures performed")
fig.tight_layout(); fig.savefig(os.path.join(PNG, "PS04_load_factor.png"), dpi=150)
print("chart saved")
