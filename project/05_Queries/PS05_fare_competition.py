"""PS05 Fares and competition (owner: Arkaprava Dey; stakeholder: pricing and revenue team).

Decision: which markets have high fares with little competition (enter or reprice).
Usage: python -I PS05_fare_competition.py <project_root>

Definitions (07_Documentation/metric_specification.md):
  unit        DB1C Market origin-destination airport pair (directional), Q2 2026 (RpMonth 4-6)
  shares      passengers without a surface segment, zero fares included, by MktCarrier; code 99 (multiple carriers) excluded
  fare        fare-eligible = MktAmount present and > 0, no surface segment; mean fare = passenger-weighted mean MktAmount
  HHI         sum over carriers of (share x 100)^2, scale 0-10,000; carrier count = carriers with >= 1% share
  floor       >= 100 fare-eligible sampled passengers; n shown beside every result
  shortlist   one airline carries >= 70% of passengers AND mean fare is in the top quarter of markets in the same
              500-mile band of nonstop distance (NonStopMiles), ranked by fare-eligible passengers (plain rule for non-technical
              readers; HHI is reported alongside as the supporting concentration measure)
One heavy MongoDB pass writes ps05_od_carrier (O&D x carrier x nonstop); PS05 and PS06 both read it.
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
MIN_N, DOM = 100, 0.70

BASE = [
    {"$match": {"flag_surface_segment": 0}},
    {"$project": {"o": "$Origin", "d": "$Dest", "c": "$MktCarrier", "ns": {"$cond": [{"$eq": ["$MktCoupons", 1]}, 1, 0]},
                  "p": "$Passengers", "dg": "$MktDistanceGroup", "mi": "$NonStopMiles",
                  "fe": {"$cond": [{"$gt": [{"$ifNull": ["$MktAmount", 0]}, 0]}, 1, 0]}, "amt": "$MktAmount"}},
    {"$group": {"_id": {"o": "$o", "d": "$d", "c": "$c", "ns": "$ns"}, "pax": {"$sum": "$p"},
                "fare_pax": {"$sum": {"$multiply": ["$fe", "$p"]}},
                "fare_sum": {"$sum": {"$cond": [{"$eq": ["$fe", 1]}, {"$multiply": ["$amt", "$p"]}, 0]}},
                "dg": {"$first": "$dg"}, "miles": {"$first": "$mi"}}},
    {"$out": "ps05_od_carrier"},
]
if "--reuse" not in sys.argv:
    db.db1c_market.aggregate(BASE, allowDiskUse=True)
print("base collection", db.ps05_od_carrier.estimated_document_count())

def market_pipe(nonstop_only):
    m = {"_id.ns": 1} if nonstop_only else {}
    return [
        {"$match": m},
        {"$group": {"_id": {"o": "$_id.o", "d": "$_id.d", "c": "$_id.c"}, "pax": {"$sum": "$pax"},
                    "fare_pax": {"$sum": "$fare_pax"}, "fare_sum": {"$sum": "$fare_sum"}, "dg": {"$first": "$dg"}, "miles": {"$first": "$miles"}}},
        {"$group": {"_id": {"o": "$_id.o", "d": "$_id.d"}, "fare_pax": {"$sum": "$fare_pax"}, "fare_sum": {"$sum": "$fare_sum"},
                    "dg": {"$first": "$dg"}, "miles": {"$first": "$miles"},
                    "carriers": {"$push": {"$cond": [{"$ne": ["$_id.c", "99"]}, {"c": "$_id.c", "pax": "$pax"}, "$$REMOVE"]}}}},
        {"$match": {"fare_pax": {"$gte": MIN_N}}},
        {"$addFields": {"share_pax": {"$sum": "$carriers.pax"}}},
        {"$match": {"share_pax": {"$gt": 0}}},
        {"$addFields": {"shares": {"$map": {"input": "$carriers", "as": "x", "in": {"c": "$$x.c", "s": {"$divide": ["$$x.pax", "$share_pax"]}}}}}},
        {"$project": {"_id": 0, "origin": "$_id.o", "dest": "$_id.d", "distance_group": "$dg", "nonstop_miles": "$miles",
                      "fare_eligible_pax": "$fare_pax", "share_pax": 1,
                      "mean_fare": {"$round": [{"$divide": ["$fare_sum", "$fare_pax"]}, 2]},
                      "hhi": {"$round": [{"$sum": {"$map": {"input": "$shares", "in": {"$pow": [{"$multiply": ["$$this.s", 100]}, 2]}}}}, 1]},
                      "carriers_1pct": {"$size": {"$filter": {"input": "$shares", "cond": {"$gte": ["$$this.s", 0.01]}}}},
                      "top_carrier": {"$first": {"$sortArray": {"input": "$shares", "sortBy": {"s": -1}}}}}},
        {"$sort": {"fare_eligible_pax": -1}},
    ]

PIPE = market_pipe(False)
mk = list(db.ps05_od_carrier.aggregate(PIPE, allowDiskUse=True))
for name, p in (("base_od_carrier", BASE), ("market", PIPE)):
    json.dump(p, open(os.path.join(OUT, f"PS05_pipeline_{name}.json"), "w"), indent=2)
for m in mk:
    m["top_carrier_share"] = round(m["top_carrier"]["s"], 4); m["top_carrier"] = m["top_carrier"]["c"]
# shortlist: concentrated and expensive for its distance band
by_dg = {}
for m in mk:  # 500-mile band from NonStopMiles (same in both directions; MktDistanceGroup can differ by itinerary)
    m["distance_group"] = int((m["nonstop_miles"] or 0) // 500) + 1
for m in mk:
    by_dg.setdefault(m["distance_group"], []).append(m["mean_fare"])
q3 = {g: sorted(v)[int(0.75 * (len(v) - 1))] for g, v in by_dg.items()}
for m in mk:
    m["fare_top_quarter_in_band"] = int(m["mean_fare"] >= q3[m["distance_group"]])
cols = ["origin", "dest", "distance_group", "nonstop_miles", "fare_eligible_pax", "share_pax", "mean_fare", "hhi", "carriers_1pct",
        "top_carrier", "top_carrier_share", "fare_top_quarter_in_band"]
with open(os.path.join(OUT, "PS05_markets.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(mk)
short = sorted([m for m in mk if m["top_carrier_share"] >= DOM and m["fare_top_quarter_in_band"]], key=lambda m: -m["fare_eligible_pax"])
with open(os.path.join(OUT, "PS05_shortlist.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(short[:25])
print("markets", len(mk), "shortlist", len(short))

# ---- reconciliation (DuckDB on cleaned Parquet, straight from the passenger rows)
con = duckdb.connect()
MK = f"'{CL}/db1c_market/*.parquet'"
con.execute(f"""CREATE TABLE oc AS SELECT Origin o, Dest d, MktCarrier c, sum(Passengers) pax,
      sum(Passengers) FILTER (WHERE MktAmount > 0) fp, sum(MktAmount * Passengers) FILTER (WHERE MktAmount > 0) fs
      FROM {MK} WHERE flag_surface_segment = 0 GROUP BY ALL""")
con.execute(f"""CREATE TABLE m AS WITH t AS (SELECT o, d, sum(fp) fp, sum(fs) fs, sum(pax) FILTER (WHERE c <> '99') sp FROM oc GROUP BY ALL
      HAVING sum(fp) >= {MIN_N} AND sum(pax) FILTER (WHERE c <> '99') > 0)
      SELECT t.o, t.d, t.fp, round(t.fs / t.fp, 2) fare, round(sum(power(100.0 * oc.pax / t.sp, 2)), 1) hhi,
             count(*) FILTER (WHERE oc.pax / t.sp >= 0.01) nc
      FROM t JOIN oc ON oc.o = t.o AND oc.d = t.d AND oc.c <> '99' GROUP BY ALL""")
dd = {(o, d): (int(fp), fare, hhi, nc) for o, d, fp, fare, hhi, nc in con.execute("SELECT * FROM m").fetchall()}
diff = sum(1 for m in mk if (k := (m["origin"], m["dest"])) not in dd or dd[k][0] != m["fare_eligible_pax"] or dd[k][3] != m["carriers_1pct"]
           or abs(dd[k][1] - m["mean_fare"]) > 0.011 or abs(dd[k][2] - m["hhi"]) > 0.11)
tot = con.execute(f"SELECT sum(Passengers) FILTER (WHERE MktAmount > 0 AND flag_surface_segment = 0) FROM {MK}").fetchone()[0]
cov = sum(m["fare_eligible_pax"] for m in mk)
checks = [
    dict(check="markets with >= 100 fare-eligible passengers", mongodb=len(mk), duckdb_parquet=len(dd), match=len(mk) == len(dd)),
    dict(check="fare-eligible passengers in those markets", mongodb=cov, duckdb_parquet=sum(v[0] for v in dd.values()),
         match=cov == sum(v[0] for v in dd.values())),
    dict(check="markets whose n, mean fare, HHI or carrier count differ", mongodb=diff, duckdb_parquet=0, match=diff == 0),
    dict(check=f"share of all fare-eligible sampled passengers covered: {100 * cov / tot:.1f}%", mongodb=cov, duckdb_parquet=int(tot), match="info"),
]
checks.append(dict(check="shortlist size at the base rule (top airline >= 70%)", mongodb=len(short), duckdb_parquet="", match="info"))
for t in (0.5, 0.9):  # sensitivity of the dominance cut
    checks.append(dict(check=f"sensitivity: shortlist size if top-airline cut = {t:.0%}", mongodb=sum(1 for m in mk if m["top_carrier_share"] >= t and m["fare_top_quarter_in_band"]),
                       duckdb_parquet="", match="info"))
with open(os.path.join(OUT, "PS05_reconciliation.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, checks[0].keys()); w.writeheader(); w.writerows(checks)
for c in checks:
    print(c)
if not all(c["match"] in (True, "info") for c in checks):
    sys.exit("PS05 reconciliation FAILED")

# ---- chart from the reconciled CSV
rows = list(csv.DictReader(open(os.path.join(OUT, "PS05_markets.csv"), encoding="utf-8")))
sl = {(r["origin"], r["dest"]) for r in csv.DictReader(open(os.path.join(OUT, "PS05_shortlist.csv"), encoding="utf-8"))}
fig, ax = plt.subplots(figsize=(13, 7.5))
base = [r for r in rows if (r["origin"], r["dest"]) not in sl]
hl = [r for r in rows if (r["origin"], r["dest"]) in sl]
ax.scatter([float(r["top_carrier_share"]) * 100 for r in base], [float(r["mean_fare"]) for r in base], s=[int(r["fare_eligible_pax"]) / 400 + 2 for r in base],
           alpha=0.2, color="#888888", edgecolors="none", label=f"Markets (n = {len(rows):,}; size = fare-eligible sample)")
ax.scatter([float(r["top_carrier_share"]) * 100 for r in hl], [float(r["mean_fare"]) for r in hl], s=[int(r["fare_eligible_pax"]) / 400 + 8 for r in hl],
           color="#cc3311", alpha=0.8, label="Top 25 shortlist: one airline >= 70% and fare in top quarter for its distance")
for r in sorted(hl, key=lambda r: -int(r["fare_eligible_pax"]))[:10]:
    ax.annotate(f"{r['origin']}-{r['dest']} {r['top_carrier']} (n={int(r['fare_eligible_pax']):,})", (float(r["top_carrier_share"]) * 100, float(r["mean_fare"])),
                fontsize=7, xytext=(4, 4), textcoords="offset points")
ax.axvline(DOM * 100, ls="--", c="k", lw=0.8)
ax.set_xlabel("Share of passengers carried by the largest airline in the market (%)"); ax.set_ylabel("Mean one-way market fare (USD)")
ax.set_ylim(0, 1200); ax.legend(fontsize=8, loc="upper left")
ax.set_title("PS05 Fares and competition, Q2 2026 (DB1C 40% sample, O&D markets with >= 100 fare-eligible passengers)")
fig.tight_layout(); fig.savefig(os.path.join(PNG, "PS05_fare_hhi.png"), dpi=150)
print("chart saved")
