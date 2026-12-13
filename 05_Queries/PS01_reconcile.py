"""PS01 reconciliation: recompute every PS01 number from the cleaned Parquet with DuckDB
(independent of MongoDB) and compare with the saved MongoDB outputs.

Usage: python -I PS01_reconcile.py <project_root>
Writes 05_Queries/outputs/PS01_reconciliation.csv; exits non-zero if anything differs.
"""
import csv, os, sys, duckdb

ROOT = sys.argv[1]
CL = os.path.join(ROOT, "02_Cleaned_Data", "flights").replace("\\", "/")
OUT = os.path.join(ROOT, "05_Queries", "outputs")
con = duckdb.connect()
F = f"'{CL}/*.parquet'"
checks = []

def chk(name, mongo, duck):
    ok = mongo == duck if not isinstance(mongo, float) else abs(mongo - duck) < 0.011
    checks.append(dict(check=name, mongodb=mongo, duckdb_parquet=duck, match=ok))

mongo = list(csv.DictReader(open(os.path.join(OUT, "PS01_airline_route.csv"), encoding="utf-8")))
duck = con.execute(f"""SELECT Reporting_Airline, Origin, Dest, count(*) n, sum((ArrDelay < 15)::INT) ot, round(avg(ArrDelay), 2) d
                      FROM {F} WHERE flag_arrival_eligible = 1 GROUP BY ALL HAVING count(*) >= 200""").fetchall()
d = {(a, o, de): (n, ot, dl) for a, o, de, n, ot, dl in duck}
chk("eligible airline-routes (>=200)", len(mongo), len(d))
diff = 0
for r in mongo:
    n, ot, dl = d.get((r["airline"], r["origin"], r["dest"]), (None, None, None))
    if (int(r["eligible_flights"]), int(r["on_time_flights"])) != (n, ot) or abs(float(r["mean_arr_delay_min"]) - dl) > 0.011:
        diff += 1
chk("airline-routes whose numerator, denominator or mean delay differ", diff, 0)
chk("sum of denominators over eligible routes", sum(int(r["eligible_flights"]) for r in mongo), sum(v[0] for v in d.values()))
chk("sum of numerators over eligible routes", sum(int(r["on_time_flights"]) for r in mongo), sum(v[1] for v in d.values()))

tot = con.execute(f"""SELECT count(*), sum(Cancelled), sum(Diverted), sum(flag_arrival_eligible),
                      count(*) FILTER (WHERE flag_arrival_eligible = 1 AND ArrDelay < 15),
                      count(*) FILTER (WHERE flag_arrival_eligible = 1 AND ArrDel15 = 0) FROM {F}""").fetchone()
al = list(csv.DictReader(open(os.path.join(OUT, "PS01_airline.csv"), encoding="utf-8")))
for i, name in enumerate(["scheduled_flights", "cancelled", "diverted", "eligible_flights", "on_time_flights"]):
    chk(f"airline table total {name} = all cleaned flights", sum(int(r[name]) for r in al), int(tot[i]))
chk("scheduled = eligible + cancelled + diverted", int(tot[0]), int(tot[3] + tot[1] + tot[2]))
chk("ArrDelay < 15 agrees with BTS ArrDel15 = 0", int(tot[4]), int(tot[5]))
covered = sum(int(r["eligible_flights"]) for r in mongo)
checks.append(dict(check=f"share of all eligible flights inside the >=200 population: {100 * covered / tot[3]:.2f}%",
                   mongodb=covered, duckdb_parquet=int(tot[3]), match="info"))

# robustness: does the worst-15 list depend on the 200 vs 300 threshold?
rank = lambda floor: [tuple(r[:3]) for r in con.execute(f"""SELECT Reporting_Airline, Origin, Dest FROM {F} WHERE flag_arrival_eligible = 1
        GROUP BY ALL HAVING count(*) >= {floor} ORDER BY avg((ArrDelay < 15)::INT), count(*) DESC LIMIT 15""").fetchall()]
t300, t200 = rank(300), rank(200)
n300 = con.execute(f"SELECT count(*), sum(n) FROM (SELECT count(*) n FROM {F} WHERE flag_arrival_eligible = 1 GROUP BY Reporting_Airline, Origin, Dest HAVING count(*) >= 300)").fetchone()
checks.append(dict(check=f"robustness: of the worst 15 at >=300, {len(set(t300) & set(t200))} are also in the worst 15 at >=200; "
                         f">=300 keeps {n300[0]} routes / {100 * n300[1] / tot[3]:.1f}% of eligible flights; "
                         f"new in >=200 top 15: {'; '.join(' '.join(x) for x in t200 if x not in t300) or 'none'}",
                   mongodb=len(set(t300) & set(t200)), duckdb_parquet=15, match="info"))

with open(os.path.join(OUT, "PS01_reconciliation.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, checks[0].keys()); w.writeheader(); w.writerows(checks)
for c in checks:
    print(c)
sys.exit(0 if all(c["match"] in (True, "info") for c in checks) else 1)
