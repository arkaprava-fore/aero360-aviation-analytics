"""PS03 Schedule pressure and disruption (owner: Bikash Kumar; stakeholder: operations control centre).

Decision: where a closer operational review (buffers, spare aircraft) is warranted.
Usage: python -I PS03_schedule_pressure.py <project_root>

Definitions (07_Documentation/metric_specification.md):
  unit        airline x route x month
  On-Time     aggregated alone: scheduled records, cancelled, diverted, delay-cause minutes
  T-100       aggregated alone: CLASS = 'F' only, sum of SEATS, PASSENGERS, DEPARTURES_PERFORMED
  join        DOT_ID_Reporting_Airline = AIRLINE_ID, OriginAirportID = ORIGIN_AIRPORT_ID,
              DestAirportID = DEST_AIRPORT_ID, Month = MONTH (MongoDB $lookup on two derived collections)
  cell        kept if >= 50 scheduled On-Time records and T-100 seats > 0
  rates       cancellation = cancelled / scheduled; diversion = diverted / (scheduled - cancelled)
              load factor = passengers / seats; cause share = cause minutes / all cause minutes
  reading     associations only (load-factor bands, Spearman rank correlation), not causes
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
MIN_CELL = 50
SENS = (30, 100)  # sensitivity of the cell floor
BANDS = [(0, 0.70, "< 70%"), (0.70, 0.80, "70-80%"), (0.80, 0.85, "80-85%"), (0.85, 0.90, "85-90%"), (0.90, 9, ">= 90%")]
CAUSES = ["CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay"]

# ---- 1. each source aggregated separately into a derived collection
ONTIME = [
    {"$group": {"_id": {"airline_id": "$DOT_ID_Reporting_Airline", "o": "$OriginAirportID", "d": "$DestAirportID", "m": "$Month"},
                "airline": {"$first": "$Reporting_Airline"}, "origin": {"$first": "$Origin"}, "dest": {"$first": "$Dest"},
                "scheduled": {"$sum": 1}, "cancelled": {"$sum": "$Cancelled"}, "diverted": {"$sum": "$Diverted"},
                **{c: {"$sum": f"${c}"} for c in CAUSES}}},
    {"$out": "ps03_ontime_cells"},
]
T100 = [
    {"$match": {"CLASS": "F"}},
    {"$group": {"_id": {"airline_id": "$AIRLINE_ID", "o": "$ORIGIN_AIRPORT_ID", "d": "$DEST_AIRPORT_ID", "m": "$MONTH"},
                "seats": {"$sum": "$SEATS"}, "passengers": {"$sum": "$PASSENGERS"},
                "departures_performed": {"$sum": "$DEPARTURES_PERFORMED"}}},
    {"$out": "ps03_t100_cells"},
]
db.flights.aggregate(ONTIME, allowDiskUse=True)
db.traffic_capacity.aggregate(T100, allowDiskUse=True)

# ---- 2. join with $lookup (on _id, which is the compound key, so the lookup uses the _id index)
JOIN = [
    {"$match": {"scheduled": {"$gte": min(SENS)}}},
    {"$lookup": {"from": "ps03_t100_cells", "localField": "_id", "foreignField": "_id", "as": "t"}},
    {"$unwind": "$t"},
    {"$match": {"t.seats": {"$gt": 0}}},
    {"$project": {"_id": 0, "airline": 1, "airline_id": "$_id.airline_id", "origin": 1, "dest": 1, "month": "$_id.m",
                  "scheduled": 1, "cancelled": 1, "diverted": 1, **{c: 1 for c in CAUSES},
                  "seats": "$t.seats", "passengers": "$t.passengers", "departures_performed": "$t.departures_performed",
                  "load_factor": {"$round": [{"$divide": ["$t.passengers", "$t.seats"]}, 4]},
                  "cancellation_rate": {"$round": [{"$divide": ["$cancelled", "$scheduled"]}, 4]},
                  "diversion_rate": {"$round": [{"$cond": [{"$gt": [{"$subtract": ["$scheduled", "$cancelled"]}, 0]},
                      {"$divide": ["$diverted", {"$subtract": ["$scheduled", "$cancelled"]}]}, None]}, 4]}}},
    {"$sort": {"load_factor": -1, "cancellation_rate": -1}},
]
joined_all = list(db.ps03_ontime_cells.aggregate(JOIN, allowDiskUse=True))
for c in joined_all:
    for k in ("cancelled", "diverted", *CAUSES):
        c[k] = int(c[k])
    c["lf_exact"] = c["passengers"] / c["seats"]  # bands use the unrounded value
joined = [c for c in joined_all if c["scheduled"] >= MIN_CELL]
for name, p in (("ontime_cells", ONTIME), ("t100_cells", T100), ("join", JOIN)):
    json.dump(p, open(os.path.join(OUT, f"PS03_pipeline_{name}.json"), "w"), indent=2)

# join coverage both ways (MongoDB)
ot = list(db.ps03_ontime_cells.aggregate([{"$match": {"scheduled": {"$gte": MIN_CELL}}},
                                          {"$group": {"_id": None, "cells": {"$sum": 1}, "flights": {"$sum": "$scheduled"}}}]))[0]
tf = list(db.ps03_t100_cells.aggregate([{"$match": {"seats": {"$gt": 0}}},
                                        {"$group": {"_id": None, "cells": {"$sum": 1}, "pax": {"$sum": "$passengers"}}}]))[0]
t_matched = list(db.ps03_t100_cells.aggregate([
    {"$match": {"seats": {"$gt": 0}}},
    {"$lookup": {"from": "ps03_ontime_cells", "localField": "_id", "foreignField": "_id", "as": "o"}},
    {"$match": {"o.0": {"$exists": True}}},
    {"$group": {"_id": None, "cells": {"$sum": 1}, "pax": {"$sum": "$passengers"}}}]))[0]

# ---- 3. associations
def band(lf):
    return next(b[2] for b in BANDS if b[0] <= lf < b[1])

def avg_rank(v):
    order = sorted(range(len(v)), key=lambda i: v[i]); r = [0.0] * len(v); i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r

def spearman(x, y):
    rx, ry = avg_rank(x), avg_rank(y); n = len(x); mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    return num / (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5

bands = []
for lo, hi, lab in BANDS:
    cs = [c for c in joined if lo <= c["lf_exact"] < hi]
    s, ca, dv = sum(c["scheduled"] for c in cs), sum(c["cancelled"] for c in cs), sum(c["diverted"] for c in cs)
    cm = {k: sum(c[k] for c in cs) for k in CAUSES}; tot = sum(cm.values())
    bands.append({"load_factor_band": lab, "cells": len(cs), "scheduled": s, "cancelled": ca, "diverted": dv,
                  "cancellation_rate": round(ca / s, 4) if s else None, "diversion_rate": round(dv / (s - ca), 4) if s else None,
                  **{f"share_{k}": round(cm[k] / tot, 4) if tot else None for k in CAUSES}})
rho = {}
for floor in (MIN_CELL, *SENS):
    cs = [c for c in joined_all if c["scheduled"] >= floor]
    rho[floor] = (len(cs), round(spearman([c["lf_exact"] for c in cs], [c["cancelled"] / c["scheduled"] for c in cs]), 4),
                  round(spearman([c["lf_exact"] for c in cs], [c["LateAircraftDelay"] / max(1, sum(c[k] for k in CAUSES)) for c in cs]), 4))

cols = ["airline", "airline_id", "origin", "dest", "month", "scheduled", "cancelled", "diverted", "cancellation_rate", "diversion_rate",
        "seats", "passengers", "departures_performed", "load_factor", *CAUSES]
with open(os.path.join(OUT, "PS03_airline_route_month.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(joined)
with open(os.path.join(OUT, "PS03_load_factor_bands.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, bands[0].keys()); w.writeheader(); w.writerows(bands)
# review shortlist: high pressure (load factor >= 85%) with the highest cancellation rates
short = sorted([c for c in joined if c["lf_exact"] >= 0.85], key=lambda c: (-c["cancellation_rate"], -c["scheduled"]))[:15]
with open(os.path.join(OUT, "PS03_review_shortlist.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(short)
with open(os.path.join(OUT, "PS03_association_summary.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["cell_floor_scheduled", "cells", "spearman_lf_vs_cancellation_rate", "spearman_lf_vs_late_aircraft_share"])
    for k, v in rho.items():
        w.writerow([k, *v])
print("cells", len(joined), "rho", rho)
for b in bands: print(b)

# ---- 4. reconciliation against cleaned Parquet (DuckDB, independent of MongoDB)
con = duckdb.connect()
FL, TC = f"'{CL}/flights/*.parquet'", f"'{CL}/traffic_capacity/*.parquet'"
cs_sum = ", ".join(f"sum({c}) {c}" for c in CAUSES)
con.execute(f"""CREATE TABLE o AS SELECT DOT_ID_Reporting_Airline a, OriginAirportID o, DestAirportID d, Month m, count(*) s,
                sum(Cancelled) c, sum(Diverted) v, {cs_sum} FROM {FL} GROUP BY ALL""")
con.execute(f"""CREATE TABLE t AS SELECT AIRLINE_ID a, ORIGIN_AIRPORT_ID o, DEST_AIRPORT_ID d, MONTH m, sum(SEATS) seats,
                sum(PASSENGERS) pax, sum(DEPARTURES_PERFORMED) dep FROM {TC} WHERE CLASS = 'F' GROUP BY ALL""")
con.execute(f"""CREATE TABLE j AS SELECT o.*, seats, pax, dep, pax / seats lf, c / s cr FROM o JOIN t USING (a, o, d, m)
                WHERE s >= {MIN_CELL} AND seats > 0""")
dj = con.execute("SELECT count(*), sum(s), sum(c), sum(v), sum(seats), sum(pax) FROM j").fetchone()
mj = (len(joined), sum(c["scheduled"] for c in joined), sum(c["cancelled"] for c in joined), sum(c["diverted"] for c in joined),
      sum(c["seats"] for c in joined), sum(c["passengers"] for c in joined))
rows = {(a, o, d, m): (s, c, v, seats, pax) for a, o, d, m, s, c, v, seats, pax in
        con.execute("SELECT a, o, d, m, s, c, v, seats, pax FROM j").fetchall()}
# key match on airport ids: rebuild Mongo keys from the derived collection to compare cell by cell
mk = {(x["_id"]["airline_id"], x["_id"]["o"], x["_id"]["d"], x["_id"]["m"]): x for x in
      db.ps03_ontime_cells.find({"scheduled": {"$gte": MIN_CELL}}, {"scheduled": 1, "cancelled": 1, "diverted": 1})}
tk = {(x["_id"]["airline_id"], x["_id"]["o"], x["_id"]["d"], x["_id"]["m"]): x for x in
      db.ps03_t100_cells.find({"seats": {"$gt": 0}}, {"seats": 1, "passengers": 1})}
both = {k for k in mk if k in tk}
diff = sum(1 for k in both if rows.get(k) is None or
           (mk[k]["scheduled"], int(mk[k]["cancelled"]), int(mk[k]["diverted"]), tk[k]["seats"], tk[k]["passengers"]) != tuple(int(x) for x in rows[k]))
diff += len(set(rows) - both)
dband = {lab: con.execute(f"SELECT count(*), sum(c) / sum(s) FROM j WHERE lf >= {lo} AND lf < {hi}").fetchone() for lo, hi, lab in BANDS}
drho = con.execute("""WITH r AS (SELECT rank() OVER (ORDER BY lf) + (count(*) OVER (PARTITION BY lf) - 1) / 2 rx,
                                        rank() OVER (ORDER BY cr) + (count(*) OVER (PARTITION BY cr) - 1) / 2 ry FROM j)
                      SELECT corr(rx, ry) FROM r""").fetchone()[0]
dcov_o = con.execute(f"SELECT count(*), sum(s) FROM o WHERE s >= {MIN_CELL}").fetchone()
dcov_t = con.execute("SELECT count(*), sum(pax) FROM t WHERE seats > 0").fetchone()
dcov_tm = con.execute("SELECT count(*), sum(pax) FROM t WHERE seats > 0 AND (a, o, d, m) IN (SELECT (a, o, d, m) FROM o)").fetchone()
checks = [
    dict(check="joined cells (>= 50 scheduled, seats > 0)", mongodb=mj[0], duckdb_parquet=dj[0], match=mj[0] == dj[0]),
    dict(check="scheduled / cancelled / diverted in joined cells", mongodb=f"{mj[1]}/{mj[2]}/{mj[3]}",
         duckdb_parquet=f"{int(dj[1])}/{int(dj[2])}/{int(dj[3])}", match=mj[1:4] == tuple(int(x) for x in dj[1:4])),
    dict(check="seats / passengers in joined cells", mongodb=f"{mj[4]}/{mj[5]}", duckdb_parquet=f"{int(dj[4])}/{int(dj[5])}",
         match=mj[4:] == tuple(int(x) for x in dj[4:])),
    dict(check="cells whose counts, seats or passengers differ", mongodb=diff, duckdb_parquet=0, match=diff == 0),
    *[dict(check=f"band {b['load_factor_band']}: cells, cancellation rate", mongodb=f"{b['cells']}/{b['cancellation_rate']}",
           duckdb_parquet=f"{dband[b['load_factor_band']][0]}/{round(dband[b['load_factor_band']][1], 4)}",
           match=b["cells"] == dband[b["load_factor_band"]][0] and abs(b["cancellation_rate"] - dband[b["load_factor_band"]][1]) < 1e-4)
      for b in bands],
    dict(check="Spearman load factor vs cancellation rate", mongodb=rho[MIN_CELL][1], duckdb_parquet=round(drho, 4),
         match=abs(rho[MIN_CELL][1] - drho) < 1e-4),
    dict(check=f"On-Time cells (>= 50) matched to T-100: {100 * dj[0] / dcov_o[0]:.1f}% of cells, {100 * dj[1] / dcov_o[1]:.1f}% of flights",
         mongodb=f"{ot['cells']}/{ot['flights']}", duckdb_parquet=f"{dcov_o[0]}/{int(dcov_o[1])}",
         match=(ot["cells"], ot["flights"]) == (dcov_o[0], int(dcov_o[1]))),
    dict(check=f"T-100 class F cells matched to On-Time: {100 * dcov_tm[0] / dcov_t[0]:.1f}% of cells, {100 * dcov_tm[1] / dcov_t[1]:.1f}% of passengers",
         mongodb=f"{t_matched['cells']}/{t_matched['pax']}", duckdb_parquet=f"{dcov_tm[0]}/{int(dcov_tm[1])}",
         match=(t_matched["cells"], t_matched["pax"]) == (dcov_tm[0], int(dcov_tm[1]))),
]
with open(os.path.join(OUT, "PS03_reconciliation.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, checks[0].keys()); w.writeheader(); w.writerows(checks)
for c in checks:
    print(c)
if not all(c["match"] in (True, "info") for c in checks):
    sys.exit("PS03 reconciliation FAILED")

# ---- 5. chart from the reconciled CSVs
cells = list(csv.DictReader(open(os.path.join(OUT, "PS03_airline_route_month.csv"), encoding="utf-8")))
bd = list(csv.DictReader(open(os.path.join(OUT, "PS03_load_factor_bands.csv"), encoding="utf-8")))
fig, (a1, a2, a3) = plt.subplots(1, 3, figsize=(18, 6), gridspec_kw={"width_ratios": [1.3, 1, 1.2]})
a1.scatter([float(c["load_factor"]) * 100 for c in cells], [float(c["cancellation_rate"]) * 100 for c in cells],
           s=[int(c["scheduled"]) / 25 for c in cells], alpha=0.25, color="#3366aa", edgecolors="none")
a1.set_xlabel("T-100 load factor (%)"); a1.set_ylabel("Cancellation rate (%)")
a1.set_title(f"A. Airline-route-month cells (n = {len(cells):,}; size = scheduled flights)\nSpearman rho = {rho[MIN_CELL][1]:.3f}")
labels = [b["load_factor_band"] for b in bd]
a2.bar(labels, [float(b["cancellation_rate"]) * 100 for b in bd], color="#cc5544")
for i, b in enumerate(bd):
    a2.text(i, float(b["cancellation_rate"]) * 100, f"{float(b['cancellation_rate']) * 100:.2f}%\n{int(b['scheduled']):,} flts",
            ha="center", va="bottom", fontsize=8)
a2.set_ylabel("Pooled cancellation rate (%)"); a2.set_xlabel("Load-factor band"); a2.set_title("B. Cancellation rate by load-factor band")
a2.set_ylim(0, max(float(b["cancellation_rate"]) for b in bd) * 130)
bottom = [0] * len(bd); colors = ["#4477aa", "#66ccee", "#228833", "#ccbb44", "#ee6677"]
for k, col in zip(CAUSES, colors):
    v = [float(b[f"share_{k}"]) * 100 for b in bd]
    a3.bar(labels, v, bottom=bottom, label=k.replace("Delay", ""), color=col); bottom = [x + y for x, y in zip(bottom, v)]
a3.set_ylabel("Share of delay-cause minutes (%)"); a3.set_xlabel("Load-factor band"); a3.set_title("C. Delay-cause mix by load-factor band")
a3.legend(fontsize=8, loc="lower right")
fig.suptitle("PS03 Schedule pressure and disruption, Q2 2026 (cells with >= 50 scheduled flights and T-100 class F seats; associations, not causes)")
fig.tight_layout(); fig.savefig(os.path.join(PNG, "PS03_pressure_disruption.png"), dpi=150)
print("chart saved")
