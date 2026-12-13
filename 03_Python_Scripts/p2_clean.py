"""Phase 2, step 3: type, flag and write the cleaned Q2 2026 tables, with an evidence log.

Usage: python -I p2_clean.py <project_root>

Principles (context PDF section 09): raw files are never modified; no record is deleted
unless it is an exact duplicate or out of scope (none were found); suspect values are
FLAGGED, not imputed or dropped; only columns that are 100% empty (or a CSV artefact) are
dropped. Every step is written to validation/cleaning_log.csv and every check to
validation/quality_checks.csv, with before/after reconciliation.
"""
import csv, os, sys, duckdb

ROOT = sys.argv[1]
STG = os.path.join(ROOT, "02_Cleaned_Data", "_staging").replace("\\", "/")
CLEAN = os.path.join(ROOT, "02_Cleaned_Data").replace("\\", "/")
VAL = os.path.join(ROOT, "01_Data", "Documentation", "validation")
con = duckdb.connect()
con.execute(f"SET memory_limit='3GB'; SET temp_directory='{STG}/_tmp'; SET preserve_insertion_order=false")
MONTHS = ("04", "05", "06")
prof = list(csv.DictReader(open(os.path.join(VAL, "profile_columns.csv"), encoding="utf-8")))
log, checks = [], []

def L(table, month, step, before, after, columns, reason):
    log.append(dict(table=table, month=month, step=step, rows_before=before, rows_after=after, columns=columns, reason=reason))

def C(table, month, check, n, denom, action):
    checks.append(dict(table=table, month=month, check=check, rows_flagged=n, rows_total=denom,
                       pct=round(100 * n / denom, 4) if denom else 0, action=action))

def one(sql):
    return con.execute(sql).fetchone()

TEXT_KEEP = {  # look numeric but are codes/clock times: keep leading zeros
    "CRSDepTime", "DepTime", "WheelsOff", "WheelsOn", "CRSArrTime", "ArrTime", "FirstDepTime",
    "OriginStateFips", "DestStateFips", "ORIGIN_STATE_FIPS", "DEST_STATE_FIPS", "AIRCRAFT_TYPE",
    "UNIQUE_CARRIER_ENTITY", "Flight_Number_Reporting_Airline", "PurchaseWindowGroup", "DwellTimeGroup",
    "Code", "id", "ident", "local_code", "gps_code", "elevation_ft"}
INT_FLAGS = {"Cancelled", "Diverted", "DepDel15", "ArrDel15", "DivReachedDest", "Flights", "Passengers",
             "MktCarrierChange", "OpCarrierChange", "DEPARTURES_SCHEDULED", "DEPARTURES_PERFORMED", "SEATS", "PASSENGERS"}

def typed_select(table_prefix, path):
    """Build a SELECT that casts text columns using the profile; drops 100%-empty columns."""
    rows = [r for r in prof if r["table"].startswith(table_prefix)]
    cols = list(dict.fromkeys(r["column"] for r in rows))
    exprs, dropped, casts = [], [], {}
    for c in cols:
        rs = [r for r in rows if r["column"] == c]
        if all(float(r["pct_null"]) == 100.0 for r in rs) or c == "column109":
            dropped.append(c); continue
        st = rs[0]["staged_type"]
        numeric = all(int(r["non_numeric_values"]) == 0 for r in rs)
        q = f'"{c}"'
        if st != "VARCHAR" or not numeric or c in TEXT_KEEP or c.endswith(("WheelsOn", "WheelsOff")):
            exprs.append(f"NULLIF(trim({q}), '') AS {q}" if st == "VARCHAR" else q); continue
        has_dot = any("." in (r["text_min"] + r["text_max"]) for r in rs)
        typ = "INTEGER" if c in INT_FLAGS else ("DOUBLE" if has_dot else "BIGINT")
        if c in INT_FLAGS:
            exprs.append(f"CAST(TRY_CAST(NULLIF(trim({q}), '') AS DOUBLE) AS INTEGER) AS {q}")
        else:
            exprs.append(f"TRY_CAST(NULLIF(trim({q}), '') AS {typ}) AS {q}")
        casts[c] = typ
    return exprs, dropped, casts

def cast_failures(path, casts):
    """Rows where a value existed in the text but the cast produced NULL (must be 0)."""
    if not casts:
        return 0
    parts = [f"count(*) FILTER (WHERE NULLIF(trim(\"{c}\"), '') IS NOT NULL AND TRY_CAST(trim(\"{c}\") AS DOUBLE) IS NULL)" for c in casts]
    return sum(one(f"SELECT {', '.join(parts)} FROM '{path}'"))

def write(sql, out):
    os.makedirs(os.path.dirname(out), exist_ok=True)
    con.execute(f"COPY ({sql}) TO '{out}' (FORMAT parquet, COMPRESSION zstd)")

# ---------------------------------------------------------------- flights (On-Time)
for m in MONTHS:
    src, out = f"{STG}/ontime_2026_{m}.parquet", f"{CLEAN}/flights/flights_2026_{m}.parquet"
    exprs, dropped, casts = typed_select(f"ontime_2026_", src)
    n = one(f"SELECT count(*) FROM '{src}'")[0]
    L("flights", m, "drop empty columns", n, n, "; ".join(dropped), "CSV trailing-comma artefact (column109) and Div3-Div5 fields that are 100% empty in all three months")
    L("flights", m, "type columns", n, n, f"{len(casts)} columns cast to numeric; FlightDate to DATE", "Text-to-number casts; clock times (HHMM), FIPS and flight numbers kept as text")
    C("flights", m, "values that failed a numeric cast", cast_failures(src, casts), n, "none expected; would be NULL")
    sel = ", ".join(exprs).replace('NULLIF(trim("FlightDate"), \'\') AS "FlightDate"', 'CAST("FlightDate" AS DATE) AS "FlightDate"')
    base = f"SELECT {sel} FROM '{src}'"
    flagged = f"""SELECT *,
        (Cancelled = 0 AND Diverted = 0 AND ArrDelay IS NOT NULL)::INTEGER AS flag_arrival_eligible,
        (CRSElapsedTime IS NOT NULL AND CRSElapsedTime <= 0)::INTEGER AS flag_bad_scheduled_elapsed,
        (Cancelled = 0 AND Diverted = 0 AND ArrDelay IS NULL)::INTEGER AS flag_missing_arrival
      FROM ({base})"""
    write(flagged, out)
    t = f"'{out}'"
    a = one(f"""SELECT count(*),
        count(*) FILTER (WHERE Cancelled=1),
        count(*) FILTER (WHERE Diverted=1),
        count(*) FILTER (WHERE flag_arrival_eligible=1),
        count(*) FILTER (WHERE flag_missing_arrival=1),
        count(*) FILTER (WHERE flag_bad_scheduled_elapsed=1),
        count(*) FILTER (WHERE Cancelled=1 AND ArrDelay IS NOT NULL),
        count(*) FILTER (WHERE (Cancelled=1) <> (CancellationCode IS NOT NULL)),
        count(*) FILTER (WHERE ArrDelay >= 15 AND Cancelled=0 AND Diverted=0 AND CarrierDelay IS NULL),
        count(*) FILTER (WHERE CarrierDelay IS NOT NULL AND abs(CarrierDelay+WeatherDelay+NASDelay+SecurityDelay+LateAircraftDelay - ArrDelayMinutes) > 0.5),
        count(*) FILTER (WHERE DepDelay < 0), count(*) FILTER (WHERE ArrDelay < 0),
        count(*) FILTER (WHERE FlightDate < DATE '2026-{m}-01' OR month(FlightDate) <> {int(m)}),
        count(*) FILTER (WHERE TaxiOut < 0 OR TaxiIn < 0 OR Distance <= 0)
      FROM {t}""")
    rows = a[0]
    L("flights", m, "write cleaned file", n, rows, "all", "No rows removed: no exact or key duplicates and every FlightDate is in the month")
    C("flights", m, "cancelled flights", a[1], rows, "kept; excluded from on-time % via flag_arrival_eligible")
    C("flights", m, "diverted flights", a[2], rows, "kept; excluded from on-time % via flag_arrival_eligible")
    C("flights", m, "arrival-eligible flights (denominator for on-time %)", a[3], rows, "flag_arrival_eligible=1")
    C("flights", m, "not cancelled/diverted but ArrDelay missing", a[4], rows, "flagged flag_missing_arrival; not imputed")
    C("flights", m, "scheduled elapsed time <= 0", a[5], rows, "flagged flag_bad_scheduled_elapsed; not used for duration metrics")
    C("flights", m, "cancelled but ArrDelay present (inconsistent)", a[6], rows, "none expected")
    C("flights", m, "CancellationCode present iff Cancelled=1 (mismatches)", a[7], rows, "none expected")
    C("flights", m, "ArrDelay>=15 without delay-cause minutes", a[8], rows, "reported as-is; BTS fills causes for 15+ min arrivals")
    C("flights", m, "delay causes do not sum to ArrDelayMinutes", a[9], rows, "reported as-is")
    C("flights", m, "early departures (negative DepDelay)", a[10], rows, "valid, kept (context PDF: keep negative delays)")
    C("flights", m, "early arrivals (negative ArrDelay)", a[11], rows, "valid, kept")
    C("flights", m, "FlightDate outside the file month", a[12], rows, "none expected")
    C("flights", m, "negative taxi time or non-positive distance", a[13], rows, "none expected")
    s0 = one(f"SELECT sum(TRY_CAST(ArrDelay AS DOUBLE)), sum(TRY_CAST(Distance AS DOUBLE)) FROM '{src}'")
    s1 = one(f"SELECT sum(ArrDelay), sum(Distance) FROM {t}")
    C("flights", m, f"reconciliation: sum ArrDelay staged={s0[0]:.0f} cleaned={s1[0]:.0f}; sum Distance staged={s0[1]:.0f} cleaned={s1[1]:.0f}", int(abs(s0[0]-s1[0]) + abs(s0[1]-s1[1])), rows, "0 = totals identical")
    print("flights", m, rows, flush=True)

# ---------------------------------------------------------------- DB1C Market
for m in MONTHS:
    src, out = f"{STG}/market_2026_{m}.parquet", f"{CLEAN}/db1c_market/db1c_market_2026_{m}.parquet"
    exprs, dropped, casts = typed_select("market_2026_", src)
    n = one(f"SELECT count(*) FROM '{src}'")[0]
    L("db1c_market", m, "drop empty columns", n, n, "; ".join(dropped), "GateID is documented as 'Not used' and is 100% empty")
    L("db1c_market", m, "type columns", n, n, f"{len(casts)} columns cast to numeric", "Text-to-number casts; IDs and amounts")
    C("db1c_market", m, "values that failed a numeric cast", cast_failures(src, casts), n, "none expected")
    flagged = f"""SELECT *,
        (MktAmount IS NULL)::INTEGER AS flag_fare_missing,
        (MktAmount = 0)::INTEGER AS flag_fare_zero,
        (MktCarrierGroup LIKE '%--%' OR OpCarrierGroup LIKE '%--%' OR OpCarrierGroup LIKE '%BUS%' OR OpCarrierGroup LIKE '%TRN%')::INTEGER AS flag_surface_segment,
        (SchFlYear = 2026 AND SchFlMonth = RpMonth)::INTEGER AS flag_flown_in_report_month
      FROM (SELECT {', '.join(exprs)} FROM '{src}')"""
    write(flagged, out)
    t = f"'{out}'"
    a = one(f"""SELECT count(*), count(*) FILTER (WHERE flag_fare_missing=1), count(*) FILTER (WHERE flag_fare_zero=1),
        count(*) FILTER (WHERE flag_surface_segment=1), count(*) FILTER (WHERE flag_flown_in_report_month=0),
        count(*) FILTER (WHERE RpYear<>2026 OR RpMonth<>{int(m)}), count(*) FILTER (WHERE Passengers<>1),
        count(*) FILTER (WHERE MktAmount<0 OR MktTax<0 OR MktTax>MktAmount),
        count(*) FILTER (WHERE OriginAirportID = DestAirportID),
        count(*) FILTER (WHERE CAST(ItinID AS VARCHAR) NOT LIKE '2026{m}%' OR CAST(MktID AS VARCHAR) NOT LIKE '2026{m}%'),
        count(*) FILTER (WHERE MktCarrierAirlineID IN (1, 99) OR OpCarrierAirlineID IN (1, 99))
      FROM {t}""")
    rows = a[0]
    L("db1c_market", m, "write cleaned file", n, rows, "all", "No rows removed: MktID unique, no exact duplicates, all RpMonth in scope")
    C("db1c_market", m, "fare (MktAmount) missing", a[1], rows, "flag_fare_missing; exclude from fare metrics")
    C("db1c_market", m, "fare (MktAmount) = 0 (e.g. award/zero-fare tickets)", a[2], rows, "flag_fare_zero; exclude from fare averages, keep for demand counts")
    C("db1c_market", m, "surface or bus/train segment in market", a[3], rows, "flag_surface_segment")
    C("db1c_market", m, "first flight not in the report month (SchFl month differs)", a[4], rows, "kept; RpMonth is the data month, documented")
    C("db1c_market", m, "RpYear/RpMonth outside file month", a[5], rows, "none expected")
    C("db1c_market", m, "Passengers <> 1 (docs: one row = one passenger)", a[6], rows, "none expected")
    C("db1c_market", m, "negative fare or tax > fare", a[7], rows, "reported as-is")
    C("db1c_market", m, "origin equals destination", a[8], rows, "reported as-is")
    C("db1c_market", m, "ItinID/MktID prefix not 2026+month (docs rule)", a[9], rows, "reported as-is")
    C("db1c_market", m, "carrier ID 99 = market flown on more than one carrier (e.g. AA+MQ regional); 1 = surface segment", a[10], rows, "kept; use RpCarrier or MktCarrierGroup for carrier analysis")
    s0 = one(f"SELECT sum(TRY_CAST(MktAmount AS DOUBLE)) FROM '{src}'")[0]
    s1 = one(f"SELECT sum(MktAmount) FROM {t}")[0]
    C("db1c_market", m, f"reconciliation: sum MktAmount staged={s0:.2f} cleaned={s1:.2f}", int(round(abs(s0 - s1))), rows, "0 = totals identical")
    print("market", m, rows, flush=True)

# ---------------------------------------------------------------- DB1C Ticket (BTS parquet is already typed)
for m in MONTHS:
    src, out = f"{STG}/ticket_2026_{m}.parquet", f"{CLEAN}/db1c_ticket/db1c_ticket_2026_{m}.parquet"
    n = one(f"SELECT count(*) FROM '{src}'")[0]
    L("db1c_ticket", m, "type columns", n, n, "none", "BTS ships Ticket as typed Parquet inside the ZIP; types kept; row count equals the CSV in the same ZIP")
    flagged = f"""SELECT *,
        (TotalAmount IS NULL)::INTEGER AS flag_fare_missing,
        (TotalAmount = 0)::INTEGER AS flag_fare_zero,
        (MktCarrierGroupString LIKE '%--%' OR OpCarrierGroupString LIKE '%--%' OR OpCarrierGroupString LIKE '%BUS%' OR OpCarrierGroupString LIKE '%TRN%')::INTEGER AS flag_surface_segment,
        (SchFlYear = 2026 AND SchFlMonth = RpMonth)::INTEGER AS flag_flown_in_report_month
      FROM '{src}'"""
    write(flagged, out)
    t = f"'{out}'"
    a = one(f"""SELECT count(*), count(*) FILTER (WHERE flag_fare_missing=1), count(*) FILTER (WHERE flag_fare_zero=1),
        count(*) FILTER (WHERE flag_surface_segment=1), count(*) FILTER (WHERE flag_flown_in_report_month=0),
        count(*) FILTER (WHERE RpYear<>2026 OR RpMonth<>{int(m)}), count(*) FILTER (WHERE Passengers<>1),
        count(*) FILTER (WHERE TotalAmount<0 OR TaxAmount<0 OR TaxAmount>TotalAmount),
        count(*) FILTER (WHERE DollarCred<>0),
        count(*) FILTER (WHERE CAST(ItinID AS VARCHAR) NOT LIKE '2026{m}%')
      FROM {t}""")
    rows = a[0]
    L("db1c_ticket", m, "write cleaned file", n, rows, "all", "No rows removed: ItinID unique, no exact duplicates, all RpMonth in scope")
    C("db1c_ticket", m, "fare (TotalAmount) missing", a[1], rows, "flag_fare_missing")
    C("db1c_ticket", m, "fare (TotalAmount) = 0", a[2], rows, "flag_fare_zero; exclude from fare averages")
    C("db1c_ticket", m, "surface or bus/train segment in itinerary", a[3], rows, "flag_surface_segment")
    C("db1c_ticket", m, "first flight not in the report month", a[4], rows, "kept; RpMonth is the data month")
    C("db1c_ticket", m, "RpYear/RpMonth outside file month", a[5], rows, "none expected")
    C("db1c_ticket", m, "Passengers <> 1", a[6], rows, "none expected")
    C("db1c_ticket", m, "negative fare or tax > fare", a[7], rows, "reported as-is")
    C("db1c_ticket", m, "DollarCred <> 0 (field is 0 on every row, so it cannot screen fares)", a[8], rows, "documented limitation")
    C("db1c_ticket", m, "ItinID prefix not 2026+month", a[9], rows, "reported as-is")
    print("ticket", m, rows, flush=True)

# ---------------------------------------------------------------- T-100 (also as CSV: small)
for m in MONTHS:
    src, out = f"{STG}/t100_2026_{m}.parquet", f"{CLEAN}/traffic_capacity/t100_segment_2026_{m}.parquet"
    exprs, dropped, casts = typed_select("t100_2026_", src)
    n = one(f"SELECT count(*) FROM '{src}'")[0]
    L("traffic_capacity", m, "type columns", n, n, f"{len(casts)} columns cast to numeric", "AIRCRAFT_TYPE and FIPS kept as text (leading zeros)")
    C("traffic_capacity", m, "values that failed a numeric cast", cast_failures(src, casts), n, "none expected")
    flagged = f"""SELECT *,
        (CLASS IN ('F','L'))::INTEGER AS flag_passenger_service,
        (PASSENGERS > 0 AND SEATS = 0)::INTEGER AS flag_pax_without_seats,
        (SEATS > 0 AND PASSENGERS > SEATS)::INTEGER AS flag_pax_exceed_seats,
        (DEPARTURES_PERFORMED = 0)::INTEGER AS flag_no_departures_performed
      FROM (SELECT {', '.join(exprs)} FROM '{src}')"""
    write(flagged, out)
    con.execute(f"COPY (SELECT * FROM '{out}') TO '{out[:-8]}.csv' (HEADER)")
    t = f"'{out}'"
    a = one(f"""SELECT count(*), count(*) FILTER (WHERE flag_passenger_service=1), count(*) FILTER (WHERE flag_pax_without_seats=1),
        count(*) FILTER (WHERE flag_pax_exceed_seats=1), count(*) FILTER (WHERE flag_no_departures_performed=1),
        count(*) FILTER (WHERE YEAR<>2026 OR MONTH<>{int(m)}),
        count(*) FILTER (WHERE SEATS<0 OR PASSENGERS<0 OR DEPARTURES_PERFORMED<0 OR DISTANCE<0),
        count(*) FILTER (WHERE ORIGIN_AIRPORT_ID = DEST_AIRPORT_ID),
        count(*) FILTER (WHERE DEPARTURES_PERFORMED > DEPARTURES_SCHEDULED AND DEPARTURES_SCHEDULED > 0)
      FROM {t}""")
    rows = a[0]
    L("traffic_capacity", m, "write cleaned file", n, rows, "all", "No rows removed: repeated carrier/route/aircraft/class keys differ by UNIQUE_CARRIER_ENTITY/REGION (domestic vs international entity), so they are distinct records")
    C("traffic_capacity", m, "passenger-service rows (CLASS F or L)", a[1], rows, "flag_passenger_service; load factor uses these only")
    C("traffic_capacity", m, "passengers > 0 but seats = 0", a[2], rows, "flag_pax_without_seats; excluded from load factor")
    C("traffic_capacity", m, "passengers exceed seats", a[3], rows, "flag_pax_exceed_seats; reported")
    C("traffic_capacity", m, "zero departures performed", a[4], rows, "flagged; kept")
    C("traffic_capacity", m, "YEAR/MONTH outside file month", a[5], rows, "none expected")
    C("traffic_capacity", m, "negative counts or distance", a[6], rows, "none expected")
    C("traffic_capacity", m, "origin equals destination", a[7], rows, "reported as-is")
    C("traffic_capacity", m, "departures performed > scheduled", a[8], rows, "valid for extra sections/charters; reported")
    s0 = one(f"SELECT sum(TRY_CAST(PASSENGERS AS DOUBLE)), sum(TRY_CAST(SEATS AS DOUBLE)) FROM '{src}'")
    s1 = one(f"SELECT sum(PASSENGERS), sum(SEATS) FROM {t}")
    C("traffic_capacity", m, f"reconciliation: passengers staged={s0[0]:.0f} cleaned={s1[0]:.0f}; seats staged={s0[1]:.0f} cleaned={s1[1]:.0f}", int(abs(s0[0]-s1[0]) + abs(s0[1]-s1[1])), rows, "0 = totals identical")
    print("t100", m, rows, flush=True)

# ---------------------------------------------------------------- reference: airlines
out = f"{CLEAN}/airlines/airlines.parquet"
write(f"""SELECT CAST(Code AS INTEGER) AS airline_id,
          CASE WHEN contains(Description, ': ') THEN trim(regexp_extract(Description, '^(.*): ([^:]*)$', 1)) ELSE Description END AS airline_name,
          CASE WHEN contains(Description, ': ') THEN trim(regexp_extract(Description, '^(.*): ([^:]*)$', 2)) END AS carrier_code,
          Description AS source_description
        FROM '{STG}/airlines.parquet'""", out)
con.execute(f"COPY (SELECT * FROM '{out}') TO '{out[:-8]}.csv' (HEADER)")
a = one(f"SELECT count(*), count(*) FILTER (WHERE carrier_code IS NULL OR carrier_code=''), count(DISTINCT airline_id) FROM '{out}'")
L("airlines", "", "parse Description", a[0], a[0], "airline_name; carrier_code", "BTS format 'Name: CODE' split into two fields; original kept")
C("airlines", "", "descriptions without a carrier code", a[1], a[0], "kept; code NULL")
C("airlines", "", "duplicate airline_id", a[0] - a[2], a[0], "none expected")

# ---------------------------------------------------------------- reference: airports (BTS ID + code seen in facts + OurAirports)
codes = " UNION ALL ".join(
    [f"SELECT CAST(OriginAirportID AS INTEGER) id, Origin code FROM '{STG}/ontime_2026_{m}.parquet' UNION ALL SELECT CAST(DestAirportID AS INTEGER), Dest FROM '{STG}/ontime_2026_{m}.parquet'" for m in MONTHS] +
    [f"SELECT CAST(ORIGIN_AIRPORT_ID AS INTEGER), ORIGIN FROM '{STG}/t100_2026_{m}.parquet' UNION ALL SELECT CAST(DEST_AIRPORT_ID AS INTEGER), DEST FROM '{STG}/t100_2026_{m}.parquet'" for m in MONTHS] +
    [f"SELECT DISTINCT OriginAirportID, Origin FROM '{STG}/ticket_2026_{m}.parquet'" for m in MONTHS] +
    [f"SELECT DISTINCT CAST(OriginAirportID AS INTEGER), Origin FROM '{STG}/market_2026_{m}.parquet' UNION ALL SELECT DISTINCT CAST(DestAirportID AS INTEGER), Dest FROM '{STG}/market_2026_{m}.parquet'" for m in MONTHS])
con.execute(f"CREATE TEMP TABLE fact_codes AS SELECT DISTINCT id, code FROM ({codes})")
multi = one("SELECT count(*) FROM (SELECT id FROM fact_codes GROUP BY id HAVING count(DISTINCT code) > 1)")[0]
multi2 = one("SELECT count(*) FROM (SELECT code FROM fact_codes GROUP BY code HAVING count(DISTINCT id) > 1)")[0]
con.execute(f"""CREATE TEMP TABLE oa AS SELECT iata_code, id AS ourairports_id, ident, type, name, latitude_deg, longitude_deg,
                elevation_ft, iso_country, iso_region, municipality, scheduled_service
              FROM '{STG}/airports_ourairports.parquet' WHERE iata_code IS NOT NULL AND trim(iata_code) <> ''""")
oa_dup = one("SELECT count(*) FROM (SELECT iata_code FROM oa GROUP BY 1 HAVING count(*) > 1)")[0]
out = f"{CLEAN}/airports/airports.parquet"
write(f"""WITH b AS (SELECT CAST(Code AS INTEGER) AS airport_id,
                   trim(split_part(Description, ': ', 1)) AS city_state, trim(regexp_extract(Description, ': (.*)$', 1)) AS airport_name_bts,
                   Description AS source_description FROM '{STG}/airports_bts.parquet'),
           fc AS (SELECT id, min(code) AS iata_code, count(DISTINCT code) AS n_codes FROM fact_codes GROUP BY id),
           oa1 AS (SELECT * FROM oa QUALIFY row_number() OVER (PARTITION BY iata_code ORDER BY (iso_country='US') DESC, (scheduled_service='yes') DESC, ourairports_id) = 1)
         SELECT b.*, fc.iata_code, (fc.id IS NOT NULL)::INTEGER AS used_in_q2_facts,
                oa1.ourairports_id, oa1.ident AS oa_ident, oa1.name AS oa_name, CAST(oa1.latitude_deg AS DOUBLE) AS latitude,
                CAST(oa1.longitude_deg AS DOUBLE) AS longitude, TRY_CAST(oa1.elevation_ft AS INTEGER) AS elevation_ft,
                oa1.iso_country, oa1.iso_region, oa1.municipality, oa1.type AS oa_type
         FROM b LEFT JOIN fc ON fc.id = b.airport_id LEFT JOIN oa1 ON oa1.iata_code = fc.iata_code""", out)
con.execute(f"COPY (SELECT * FROM '{out}') TO '{out[:-8]}.csv' (HEADER)")
a = one(f"""SELECT count(*), count(*) FILTER (WHERE used_in_q2_facts=1), count(*) FILTER (WHERE used_in_q2_facts=1 AND ourairports_id IS NULL),
            count(*) FILTER (WHERE used_in_q2_facts=1 AND iso_country NOT IN ('US','PR','VI','GU','AS','MP','UM')) FROM '{out}'""")
L("airports", "", "build airport dimension", a[0], a[0], "city_state; airport_name_bts; iata_code; OurAirports fields",
  "BTS lookup is ID+description only; the 3-letter code is taken from the Q2 fact files for the same ID; geography joined from OurAirports on that code")
C("airports", "", "BTS airport IDs with more than one code in Q2 facts", multi, a[0], "none expected; first code kept")
C("airports", "", "codes used by more than one BTS airport ID in Q2 facts", multi2, a[0], "reported")
C("airports", "", "IATA codes repeated in OurAirports (resolved: prefer US, scheduled service)", oa_dup, a[0], "deterministic tie-break")
C("airports", "", "airports used in Q2 facts", a[1], a[0], "used_in_q2_facts=1")
C("airports", "", "airports used in Q2 facts with no OurAirports match", a[2], a[1], "kept without coordinates")
C("airports", "", "matched OurAirports record outside the US/territories (code clash)", a[3], a[1], "check manually before mapping")

for name, rows in (("cleaning_log.csv", log), ("quality_checks.csv", checks)):
    with open(os.path.join(VAL, name), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
print("done")
