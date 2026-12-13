"""PS06 Shared: top 10 route priorities (whole group; stakeholder: airline leadership).

Decision: top 10 routes for joint action - add seats, reliability fix or fare review.
Usage: python -I PS06_route_priorities.py <project_root>   (run after PS04 and PS05)

Definitions (07_Documentation/metric_specification.md):
  route       directional airport pair present in all three sources:
              On-Time (>= 200 arrival-eligible flights, all airlines on the route),
              T-100 class F (>= 90 departures performed, from PS04_routes.csv),
              DB1C nonstop (MktCoupons = 1, >= 100 fare-eligible passengers, from ps05_od_carrier)
  components  how full (load factor), how late (1 - on-time rate), how dominated (largest airline's share of nonstop passengers)
  score       mean of percentile ranks (percent_rank, 0-1) of the three components, weights 1/3 each
  action      the component with the largest percentile rank: add seats / reliability fix / fare review
  sensitivity weights 0.5/0.25/0.25 rotated, and each component dropped once; top-10 overlap with the base list
Steps: MongoDB pipelines -> CSV -> independent DuckDB recomputation on cleaned Parquet -> chart from CSV.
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
MIN_FLT, MIN_N = 200, 100
COMP = ["load_factor", "unreliability", "top_share"]
ACTION = {"load_factor": "add seats", "unreliability": "reliability fix", "top_share": "fare review"}

ONTIME = [
    {"$match": {"flag_arrival_eligible": 1}},
    {"$group": {"_id": {"o": "$Origin", "d": "$Dest"}, "eligible": {"$sum": 1},
                "on_time": {"$sum": {"$cond": [{"$lt": ["$ArrDelay", 15]}, 1, 0]}}}},
    {"$match": {"eligible": {"$gte": MIN_FLT}}},
    {"$project": {"_id": 0, "o": "$_id.o", "d": "$_id.d", "eligible": 1, "on_time_rate": {"$divide": ["$on_time", "$eligible"]}}},
]
NONSTOP = [
    {"$match": {"_id.ns": 1}},
    {"$group": {"_id": {"o": "$_id.o", "d": "$_id.d"}, "fare_pax": {"$sum": "$fare_pax"}, "fare_sum": {"$sum": "$fare_sum"},
                "carriers": {"$push": {"$cond": [{"$ne": ["$_id.c", "99"]}, {"c": "$_id.c", "pax": "$pax"}, "$$REMOVE"]}}}},
    {"$match": {"fare_pax": {"$gte": MIN_N}}},
    {"$addFields": {"sp": {"$sum": "$carriers.pax"}}},
    {"$match": {"sp": {"$gt": 0}}},
    {"$project": {"_id": 0, "o": "$_id.o", "d": "$_id.d", "fare_pax": 1, "mean_fare": {"$divide": ["$fare_sum", "$fare_pax"]},
                  "top_share": {"$divide": [{"$max": "$carriers.pax"}, "$sp"]},
                  "hhi": {"$sum": {"$map": {"input": "$carriers", "in": {"$pow": [{"$multiply": [{"$divide": ["$$this.pax", "$sp"]}, 100]}, 2]}}}}}},
]
ot = {(r["o"], r["d"]): r for r in db.flights.aggregate(ONTIME, allowDiskUse=True)}
ns = {(r["o"], r["d"]): r for r in db.ps05_od_carrier.aggregate(NONSTOP, allowDiskUse=True)}
lf = {(r["origin"], r["dest"]): float(r["q2_load_factor"]) for r in csv.DictReader(open(os.path.join(OUT, "PS04_routes.csv"), encoding="utf-8"))}
for name, p in (("ontime_route", ONTIME), ("db1c_nonstop", NONSTOP)):
    json.dump(p, open(os.path.join(OUT, f"PS06_pipeline_{name}.json"), "w"), indent=2)

keys = sorted(set(ot) & set(ns) & set(lf))
R = [{"origin": o, "dest": d, "load_factor": lf[(o, d)], "on_time_rate": ot[(o, d)]["on_time_rate"],
      "unreliability": 1 - ot[(o, d)]["on_time_rate"], "hhi": ns[(o, d)]["hhi"], "top_share": ns[(o, d)]["top_share"], "mean_fare": ns[(o, d)]["mean_fare"],
      "flights": ot[(o, d)]["eligible"], "db1c_nonstop_n": ns[(o, d)]["fare_pax"]} for o, d in keys]

def prank(vals):  # same definition as SQL percent_rank(): (rank - 1) / (n - 1), ties share the lowest rank
    s = sorted(vals); first = {}
    for i, v in enumerate(s):
        first.setdefault(v, i)
    return [first[v] / (len(vals) - 1) for v in vals]

for c in COMP:
    for r, p in zip(R, prank([r[c] for r in R])):
        r[f"pr_{c}"] = p

def top10(w):
    sc = sorted(R, key=lambda r: -sum(w[c] * r[f"pr_{c}"] for c in COMP) / sum(w.values()))
    return [(r["origin"], r["dest"]) for r in sc[:10]]

for r in R:
    r["score"] = round(sum(r[f"pr_{c}"] for c in COMP) / 3, 4)
    r["action"] = ACTION[max(COMP, key=lambda c: r[f"pr_{c}"])]
R.sort(key=lambda r: -r["score"])
base = top10({c: 1 for c in COMP})
schemes = {**{f"{c} weight 0.5": {k: (0.5 if k == c else 0.25) for k in COMP} for c in COMP},
           **{f"drop {c}": {k: (0 if k == c else 1) for k in COMP} for c in COMP}}
sens = [{"scheme": n, "top10_overlap_with_base": len(set(top10(w)) & set(base)),
         "routes_in_top10": " ".join(f"{o}-{d}" for o, d in top10(w))} for n, w in schemes.items()]
cols = ["rank", "origin", "dest", "score", "action", "load_factor", "on_time_rate", "top_share", "hhi", "mean_fare", "flights", "db1c_nonstop_n",
        "pr_load_factor", "pr_unreliability", "pr_top_share"]
for i, r in enumerate(R, 1):
    r["rank"] = i
    for k in ("load_factor", "on_time_rate", "top_share", "pr_load_factor", "pr_unreliability", "pr_top_share"):
        r[k] = round(r[k], 4)
    r["hhi"] = round(r["hhi"], 1); r["mean_fare"] = round(r["mean_fare"], 2)
with open(os.path.join(OUT, "PS06_route_scores.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(R)
with open(os.path.join(OUT, "PS06_top10.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(R[:10])
with open(os.path.join(OUT, "PS06_sensitivity.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, sens[0].keys()); w.writeheader(); w.writerows(sens)
print("routes", len(R)); [print(r["rank"], r["origin"], r["dest"], r["score"], r["action"]) for r in R[:10]]; [print(s) for s in sens]

# ---- reconciliation (DuckDB on cleaned Parquet, independent of MongoDB and of the PS04/PS05 outputs)
con = duckdb.connect()
FL, TC, MK = (f"'{CL}/{p}/*.parquet'" for p in ("flights", "traffic_capacity", "db1c_market"))
con.execute(f"""CREATE TABLE ot AS SELECT Origin o, Dest d, avg(CASE WHEN ArrDelay < 15 THEN 1.0 ELSE 0 END) otr FROM {FL}
                WHERE flag_arrival_eligible = 1 GROUP BY ALL HAVING count(*) >= {MIN_FLT}""")
con.execute(f"""CREATE TABLE lf AS SELECT ORIGIN o, DEST d, sum(PASSENGERS) / sum(SEATS) lf FROM {TC}
                WHERE CLASS = 'F' AND SEATS > 0 GROUP BY ALL HAVING sum(DEPARTURES_PERFORMED) >= 90""")
con.execute(f"""CREATE TABLE oc AS SELECT Origin o, Dest d, MktCarrier c, sum(Passengers) pax,
                sum(Passengers) FILTER (WHERE MktAmount > 0) fp FROM {MK}
                WHERE flag_surface_segment = 0 AND MktCoupons = 1 GROUP BY ALL""")
con.execute(f"""CREATE TABLE hh AS WITH t AS (SELECT o, d, sum(fp) fp, sum(pax) FILTER (WHERE c <> '99') sp FROM oc GROUP BY ALL
                HAVING sum(fp) >= {MIN_N} AND sum(pax) FILTER (WHERE c <> '99') > 0)
                SELECT t.o, t.d, max(oc.pax) / any_value(t.sp) ts FROM t JOIN oc USING (o, d) WHERE oc.c <> '99' GROUP BY ALL""")
dtop = con.execute("""WITH j AS (SELECT o, d, lf, 1 - otr u, ts FROM ot JOIN lf USING (o, d) JOIN hh USING (o, d)),
      p AS (SELECT o, d, (percent_rank() OVER (ORDER BY lf) + percent_rank() OVER (ORDER BY u) + percent_rank() OVER (ORDER BY ts)) / 3 s FROM j)
      SELECT o, d, s, (SELECT count(*) FROM j) FROM p ORDER BY s DESC LIMIT 10""").fetchall()
mtop = [(r["origin"], r["dest"]) for r in R[:10]]
ds = {(o, d): s for o, d, s, _ in dtop}
checks = [
    dict(check="routes in all three sources meeting every floor", mongodb=len(R), duckdb_parquet=dtop[0][3], match=len(R) == dtop[0][3]),
    dict(check="top 10 routes identical and in the same order", mongodb=" ".join(f"{o}-{d}" for o, d in mtop),
         duckdb_parquet=" ".join(f"{o}-{d}" for o, d, _, _ in dtop), match=mtop == [(o, d) for o, d, _, _ in dtop]),
    dict(check="largest score difference in top 10", mongodb=max(abs(r["score"] - ds.get((r["origin"], r["dest"]), -9)) for r in R[:10]),
         duckdb_parquet=0, match=max(abs(r["score"] - ds.get((r["origin"], r["dest"]), -9)) for r in R[:10]) < 1e-4),
    dict(check="sensitivity: minimum top-10 overlap across 6 alternative schemes", mongodb=min(s["top10_overlap_with_base"] for s in sens),
         duckdb_parquet="", match="info"),
]
with open(os.path.join(OUT, "PS06_reconciliation.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, checks[0].keys()); w.writeheader(); w.writerows(checks)
for c in checks:
    print(c)
if not all(c["match"] in (True, "info") for c in checks):
    sys.exit("PS06 reconciliation FAILED")

# ---- chart from the reconciled CSVs: top 10 component bars + sensitivity overlap
top = list(csv.DictReader(open(os.path.join(OUT, "PS06_top10.csv"), encoding="utf-8")))
sv = list(csv.DictReader(open(os.path.join(OUT, "PS06_sensitivity.csv"), encoding="utf-8")))
fig, (a1, a2) = plt.subplots(1, 2, figsize=(17, 7), gridspec_kw={"width_ratios": [2.2, 1]})
lab = [f"{int(r['rank'])}. {r['origin']}-{r['dest']}: {r['action']}" for r in top][::-1]
cl = {"load_factor": "#cc5544", "unreliability": "#3366aa", "top_share": "#ddaa33"}
nm = {"load_factor": "how full (load factor)", "unreliability": "how late (1 - on-time)", "top_share": "how dominated (top airline share)"}
for i, c in enumerate(COMP):
    a1.barh([j + (i - 1) * 0.27 for j in range(len(top))], [float(r[f"pr_{c}"]) for r in top][::-1], height=0.27, color=cl[c], label=f"percentile: {nm[c]}")
for j, r in enumerate(top[::-1]):
    a1.text(1.02, j, f"score {float(r['score']):.2f} | LF {float(r['load_factor']) * 100:.0f}% | OT {float(r['on_time_rate']) * 100:.0f}% | "
            f"top airline {float(r['top_share']) * 100:.0f}% | n={int(r['flights']):,}/{int(r['db1c_nonstop_n']):,}", va="center", fontsize=7)
a1.set_yticks(range(len(top)), lab); a1.set_xlim(0, 1.9); a1.set_xlabel("Percentile rank among eligible routes (0-1)")
a1.legend(fontsize=8, loc="lower right"); a1.set_title(f"A. Top 10 of {len(R):,} routes (equal weights); action = largest component", fontsize=10)
a2.barh([s["scheme"] for s in sv][::-1], [int(s["top10_overlap_with_base"]) for s in sv][::-1], color="#777777")
for j, s in enumerate(sv[::-1]):
    a2.text(int(s["top10_overlap_with_base"]) + 0.1, j, s["top10_overlap_with_base"], va="center", fontsize=8)
a2.set_xlim(0, 11); a2.set_xlabel("Routes shared with the base top 10"); a2.set_title("B. Sensitivity of the top 10 to weights", fontsize=10)
fig.suptitle("PS06 Shared route priorities, Q2 2026 (routes in On-Time, T-100 class F and DB1C nonstop, all floors met)")
fig.tight_layout(); fig.savefig(os.path.join(PNG, "PS06_top10_routes.png"), dpi=150)
print("chart saved")
