# Phase 2: cleaning and validation report (Q2 2026)

Prepared 13 December 2026. Scope: April, May and June 2026, US domestic aviation.
Raw files in `01_Data/Raw` were not changed. Cleaned tables are in `02_Cleaned_Data`.
The evidence files are in this folder.

## 1. What was done

| Step | Script | Output |
|---|---|---|
| Stage raw files as text-typed Parquet (nothing coerced) | `03_Python_Scripts/p2_stage.py` | temporary, deleted after cleaning |
| Profile every column and candidate key | `p2_profile.py` | `profile_columns.csv`, `profile_keys.csv` |
| Type, flag and write cleaned tables; reconcile totals | `p2_clean.py` | `02_Cleaned_Data/*`, `cleaning_log.csv`, `quality_checks.csv` |
| Join coverage in both directions | `p2_joins.py` | `join_coverage.csv` |

To reproduce, run the four scripts in order with `python -I <script> D:\Aero360`.

**Cleaning rules (from the context PDF, section 09)**
- Only exact duplicates or rows outside Q2 would be removed. None were found, so **0 rows were removed**.
- Suspect values are **flagged** (`flag_*` columns), never imputed or deleted.
- Negative delays (early departures and arrivals) are valid and kept.
- Null arrival fields on cancelled or diverted flights are valid and kept.
- Columns are dropped only if they are 100% empty, or are a CSV artefact.
- Every numeric cast was checked: **0 values failed** in any table.
- Totals reconcile exactly between raw and cleaned data: arrival-delay minutes, distance, MktAmount, passengers and seats.

## 2. Cleaned tables (planned MongoDB collections)

| Collection | Grain | Apr | May | Jun | Key (verified unique) |
|---|---|---|---|---|---|
| flights | one reported flight | 597,919 | 611,735 | 607,577 | date+carrier+flight no.+origin+dest+sched. dep. |
| db1c_market | one directional market, one passenger | 20,369,717 | 21,322,235 | 21,733,983 | MktID |
| db1c_ticket | one itinerary, one passenger | 12,835,558 | 13,517,709 | 13,822,006 | ItinID |
| traffic_capacity (T-100) | carrier/route/aircraft/class/entity per month | 37,544 | 38,859 | 38,487 | no single key, see 3.4 |
| airlines | BTS AirlineID | 1,781 | | | airline_id |
| airports | BTS AirportID + code + OurAirports geography | 6,923 | | | airport_id |

The formats are Parquet for every table, plus CSV for flights, T-100, airlines and airports. DB1C would need about 25 GB as CSV, which is more than the free space on drive D.

## 3. Findings by source

### 3.1 On-Time (flights)
- **Dropped columns:** the empty trailing column and the Div3–Div5 diversion fields, which are 100% empty in all three months.
- **Cancelled flights:** 0.90% in April, 0.92% in May, 1.65% in June.
- **Diverted flights:** 0.22% in April, 0.28% in May, 0.39% in June.
- **Denominator for on-time %:** `flag_arrival_eligible = 1`, meaning not cancelled, not diverted and with an arrival delay. That is 591,206, 604,346 and 595,195 flights.
- **Internal consistency:** 0 cancelled flights have an arrival delay. CancellationCode is present exactly when Cancelled = 1. Every arrival 15 or more minutes late has delay-cause minutes.
- **Delay causes:** 18–20 flights a month have causes that don't add up to ArrDelayMinutes. They are reported as they are.
- **Bad schedule:** 1 April flight has a scheduled elapsed time of 0 or less. It is flagged `flag_bad_scheduled_elapsed`.

### 3.2 DB1C Market
- **Data month:** every row has RpYear 2026 and RpMonth equal to the file month. About 5% of passengers flew their first leg in a later month (`flag_flown_in_report_month = 0`). **RpMonth is the data month**, as BTS organises the files.
- **Zero fares:** 0.89–0.98% of rows (`flag_fare_zero`, likely award tickets). Exclude them from fare averages and keep them for demand counts.
- **Missing fares:** 0.003–0.007% of rows (`flag_fare_missing`).
- **Multi-carrier markets:** carrier ID 99 means the market was flown on more than one carrier, for example AA plus its regional MQ. That is about 9% of rows. ID 1 means a surface segment. Use RpCarrier or MktCarrierGroup for carrier analysis.
- **Unused fields:** GateID ("Not used" in the BTS documentation) is 100% empty and was dropped. V_Yield is 0 or blank on every row, so it cannot be used.
- **Passengers:** the column is always 1 (one row is one passenger), as documented. This is a 40% sample, so do not treat row counts as total traffic.

### 3.3 DB1C Ticket
- **Source format:** BTS ships an already typed Parquet inside the ZIP. Its row counts equal the CSV in the same ZIP.
- **Zero fares:** 0.07% of rows (`flag_fare_zero`).
- **DollarCred:** the credibility field is 0 on every row, so it cannot screen fares. This is a documented limitation.

### 3.4 T-100 Domestic Segment
- **Repeated keys:** 21, 19 and 44 rows share carrier, route, aircraft, config, class and month. They differ by UNIQUE_CARRIER_ENTITY or REGION (a domestic versus an international reporting entity), so they are separate records and are kept.
- **Passenger service:** CLASS F or L is about 91% of rows (`flag_passenger_service`). Load factor must use only these rows and `sum(PASSENGERS) / sum(SEATS)`.
- **Passengers without seats:** passengers > 0 with 0 seats in 0, 1 and 2 rows. Flagged and excluded from load factor.
- **Passengers above seats:** 2, 2 and 10 rows. Flagged.
- **Totals:** passengers are 70.4M, 74.4M and 76.2M; seats are 91.7M, 93.3M and 92.6M.

### 3.5 Reference tables
- **Airlines:** BTS "Name: CODE" was split into airline_name and carrier_code. 0 duplicates.
- **Airports:** the BTS lookup has only ID and description, so each 3-letter code is taken from the Q2 fact files for the same ID.
  - Geography (lat/long, region) comes from OurAirports via that code.
  - 1,112 airports are used in Q2. 136 of them, mostly small Alaska and territory strips, have no OurAirports match. They are kept without coordinates.
  - 5 matched a foreign airport with the same code. Check these before mapping.

## 4. Join coverage (both directions, `join_coverage.csv`)

| Join | Result |
|---|---|
| Flights, T-100, Market, Ticket carriers → airlines | 100% of rows match |
| Ticket *issuing* carrier → airlines | 99.97–99.98% (2–4 non-airline issuers) |
| All airport IDs → airports | 100% of IDs. 4–75 Market/Ticket rows a month have a blank airport ID |
| Market ItinID → Ticket | **100%** both ways, every month |
| Markets per ticket | 1: 43–45%, 2: 53–55%, 3+: ~2% |
| On-Time route → T-100 passenger route | 99.99% of flights |
| T-100 route → On-Time route | 99.4–99.5% of departures of the same carriers |

**Rule for later phases:** each ticket has 1–4 markets. Join Ticket to Market for path or fare questions, but never sum ticket fares after joining, because that double counts. On-Time and T-100 can be compared at carrier + origin + destination + month. T-100 passengers must not be assigned to single flights.

## 5. Open points for Phase 3 (MongoDB)
- **Size:** DB1C Market (63M rows) and Ticket (40M rows) are far too large for a MongoDB Atlas free cluster (512 MB). Choose between these before importing:
  - local MongoDB Community
  - pre-aggregated DB1C collections, for example carrier + route + month
  - a documented sample
- **Metric definitions** to agree before writing queries:
  - on-time threshold: arrival within 15 minutes
  - fare averages: exclude zero fares
  - load factor: passenger-service rows only
