"""PS06 early check: is a DB1C route the same journey as an On-Time / T-100 route?

Usage: python -I PS06_route_definition_check.py <project_root>
Reads the cleaned Parquet (same data as MongoDB) and writes
05_Queries/outputs/PS06_route_definition_*.csv.

Route = directional airport pair (OriginAirportID -> DestAirportID) over Q2 2026.
- On-Time and T-100 rows are single nonstop flight segments by construction.
- A DB1C market can include connections, so only markets with MktCoupons = 1
  (one flight coupon = flown nonstop) describe the same journey. The 'Nonstop'
  column is checked against MktCoupons as a consistency test.
"""
import os, sys, duckdb

ROOT = sys.argv[1]
CL = os.path.join(ROOT, "02_Cleaned_Data").replace("\\", "/")
OUT = os.path.join(ROOT, "05_Queries", "outputs")
os.makedirs(OUT, exist_ok=True)
con = duckdb.connect()
con.execute(f"SET memory_limit='3GB'; SET temp_directory='{CL}/_tmp'")
MK, FL, TC = f"'{CL}/db1c_market/*.parquet'", f"'{CL}/flights/*.parquet'", f"'{CL}/traffic_capacity/*.parquet'"
MIN_DB1C = 100  # fare-eligible sampled passengers per route-quarter (see metric spec, PS05)

def save(sql, name):
    path = f"{OUT}/PS06_route_definition_{name}.csv".replace("\\", "/")
    con.execute(f"COPY ({sql}) TO '{path}' (HEADER)")
    r = con.execute(f"SELECT * FROM read_csv('{path}')")
    print(name, [d[0] for d in r.description]); [print("  ", row) for row in r.fetchall()]

# 1. How much of DB1C is nonstop, and does 'Nonstop' agree with MktCoupons?
save(f"""SELECT RpMonth AS month, count(*) AS market_rows,
          count(*) FILTER (WHERE MktCoupons = 1) AS nonstop_rows,
          round(100.0 * count(*) FILTER (WHERE MktCoupons = 1) / count(*), 2) AS pct_nonstop,
          count(*) FILTER (WHERE (MktCoupons = 1) <> (Nonstop = 1)) AS nonstop_field_disagreements,
          count(*) FILTER (WHERE MktCoupons = 1 AND flag_surface_segment = 1) AS nonstop_but_surface
        FROM {MK} GROUP BY 1 ORDER BY 1""", "db1c_nonstop_share")

# 2. Route sets per source
con.execute(f"""CREATE TEMP TABLE r_db1c AS
    SELECT OriginAirportID o, DestAirportID d, count(*) AS db1c_fare_pax
    FROM {MK} WHERE MktCoupons = 1 AND flag_surface_segment = 0 AND flag_fare_missing = 0 AND flag_fare_zero = 0
    GROUP BY 1, 2""")
con.execute(f"CREATE TEMP TABLE r_ot AS SELECT OriginAirportID o, DestAirportID d, count(*) AS ontime_flights FROM {FL} GROUP BY 1, 2")
con.execute(f"""CREATE TEMP TABLE r_tc AS SELECT ORIGIN_AIRPORT_ID o, DEST_AIRPORT_ID d, sum(DEPARTURES_PERFORMED) AS t100_departures,
               sum(PASSENGERS) AS t100_pax FROM {TC} WHERE CLASS = 'F' GROUP BY 1, 2""")
con.execute("""CREATE TEMP TABLE r_all AS
    SELECT coalesce(a.o, b.o, c.o) o, coalesce(a.d, b.d, c.d) d, a.db1c_fare_pax, b.ontime_flights, c.t100_departures, c.t100_pax
    FROM r_db1c a FULL JOIN r_ot b ON a.o = b.o AND a.d = b.d FULL JOIN r_tc c ON coalesce(a.o, b.o) = c.o AND coalesce(a.d, b.d) = c.d""")
save(f"""SELECT (db1c_fare_pax IS NOT NULL)::INT AS in_db1c_nonstop, (ontime_flights IS NOT NULL)::INT AS in_ontime,
          (t100_departures IS NOT NULL)::INT AS in_t100_classF, count(*) AS routes,
          sum(coalesce(ontime_flights, 0)) AS ontime_flights, sum(coalesce(t100_pax, 0)) AS t100_passengers,
          sum(coalesce(db1c_fare_pax, 0)) AS db1c_fare_pax
        FROM r_all GROUP BY ALL ORDER BY routes DESC""", "coverage_by_source")

# 3. Eligible routes for the PS06 ranking: in all three sources and above the DB1C sample floor
save(f"""SELECT 'all routes (any source)' AS stage, count(*) AS routes, sum(coalesce(ontime_flights,0)) AS ontime_flights, sum(coalesce(t100_pax,0)) AS t100_passengers FROM r_all
        UNION ALL SELECT 'in all three sources', count(*), sum(ontime_flights), sum(t100_pax) FROM r_all WHERE db1c_fare_pax IS NOT NULL AND ontime_flights IS NOT NULL AND t100_departures IS NOT NULL
        UNION ALL SELECT 'in all three and DB1C nonstop fare sample >= {MIN_DB1C}', count(*), sum(ontime_flights), sum(t100_pax) FROM r_all WHERE db1c_fare_pax >= {MIN_DB1C} AND ontime_flights IS NOT NULL AND t100_departures IS NOT NULL""",
     "eligible_routes")

# 4. Fare dispersion on nonstop routes, used to justify the DB1C minimum sample (relative standard error)
save(f"""WITH r AS (SELECT OriginAirportID, DestAirportID, count(*) n, stddev_samp(MktAmount) / avg(MktAmount) AS cv
                FROM {MK} WHERE MktCoupons = 1 AND flag_surface_segment = 0 AND flag_fare_missing = 0 AND flag_fare_zero = 0
                GROUP BY 1, 2 HAVING count(*) >= 30)
        SELECT count(*) AS routes_n30, round(median(cv), 3) AS median_fare_cv, round(quantile_cont(cv, 0.9), 3) AS p90_fare_cv,
               round(100 * median(cv) / sqrt({MIN_DB1C}), 2) AS median_rel_std_error_pct_at_min,
               round(100 * quantile_cont(cv, 0.9) / sqrt({MIN_DB1C}), 2) AS p90_rel_std_error_pct_at_min FROM r""", "fare_dispersion")
