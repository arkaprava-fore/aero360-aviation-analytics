# Aero360 metric specification (Q2 2026: 1 April to 30 June)

All metrics run on the local MongoDB database `aviation_q2_2026` (port 27018), which is loaded from the cleaned tables in `02_Cleaned_Data`. Owners are placeholders until member names and roll numbers are confirmed. "Route" means a **directional airport pair** (OriginAirportID → DestAirportID, BTS airport IDs). Delay cut-offs follow the BTS convention of 15 minutes.

| | **PS01 Airline punctuality** | **PS02 Airport congestion** | **PS03 Schedule pressure and disruption** |
|---|---|---|---|
| Owner / stakeholder | Michellepreet Kaur / airline operations head | Dhruv Singh / airport operations manager | Bikash Kumar / operations control centre |
| Decision | Which airline-routes get a punctuality improvement plan first | Which airport and departure hour to investigate first for peak-hour measures | Where a closer operational review (buffers, spare aircraft) is warranted |
| Unit | Reporting airline × route, Q2 total (monthly split shown) | Origin airport × scheduled departure hour (local, from CRSDepTime) | Airline × route × month |
| Formula | On-time % = flights with ArrDelay < 15 ÷ flights with flag_arrival_eligible = 1. Also shown: eligible count and mean ArrDelay of eligible flights | Median TaxiOut and mean DepDelay over departed flights (field not null). Observation count = departed flights in the cell | Cancellation rate = Cancelled ÷ all scheduled flight records. Diversion rate = Diverted ÷ flights not cancelled. Cause share = cause minutes ÷ total cause minutes. T-100 load factor = ΣPASSENGERS ÷ ΣSEATS, plus Σ DEPARTURES_PERFORMED |
| Eligibility / minimum volume | ≥ 200 **arrival-eligible** flights (flag_arrival_eligible = 1) per airline-route over the quarter (about 2 a day; team decision 13 Dec). This keeps 3,048 routes and 67.5% of eligible flights. Robustness: at ≥ 300, 11 of the worst 15 are unchanged. Cancelled and diverted flights are reported separately | Airport ≥ 5,000 scheduled departures (all On-Time records) in Q2. Airport-hour cell ≥ 100 departed flights | Each source aggregated **separately** to airline × route × month, then joined on DOT_ID_Reporting_Airline = AIRLINE_ID + route + month. Cell needs ≥ 50 scheduled On-Time flights and T-100 class F seats > 0. Join coverage reported both ways. Results are associations, not causes |
| Source fields | flights: Reporting_Airline, DOT_ID_Reporting_Airline, OriginAirportID, DestAirportID, ArrDelay, flag_arrival_eligible, Cancelled, Diverted, Month | flights: OriginAirportID, CRSDepTime, TaxiOut, DepDelay, Cancelled | flights: Cancelled, Diverted, CarrierDelay…LateAircraftDelay. traffic_capacity: PASSENGERS, SEATS, DEPARTURES_PERFORMED, CLASS |
| Planned chart | Bar chart of the 15 lowest on-time % airline-routes, labelled with n. Airline-level on-time % bar | Heatmap of airport × hour (median taxi-out), with n in tooltip | Scatter of load factor against cancellation rate (point size = flights), plus cause-share stacked bar |

| | **PS04 Seat capacity** | **PS05 Fares and competition** | **PS06 Shared: top 10 route priorities** |
|---|---|---|---|
| Owner / stakeholder | Tushar Raj / network planning team | Arkaprava Dey / pricing and revenue team | All five members, led by Arkaprava Dey / airline leadership |
| Decision | Which routes should gain or lose seats | Which markets have high fares with little competition (enter or reprice) | Top 10 routes for joint action: add seats, reliability fix or fare review |
| Unit | Route × month, all carriers | Directional O&D market (DB1C Market Origin → Dest, connections allowed), Q2 | Nonstop route, Q2 |
| Formula | Load factor = ΣPASSENGERS ÷ ΣSEATS (never an average of row ratios), monthly and Q2. Sustained pressure = load factor ≥ 0.85 in all three months. Spike = load factor ≥ 0.85 in one month only. Low = < 0.60 in all three months | Mean fare = mean MktAmount per sampled passenger (one row = one passenger). Market share = passengers by carrier ÷ market passengers. HHI = Σ(share %)², 0–10,000. Carrier count = carriers with ≥ 1% share | Score = Σ weight × percentile rank of: load factor (higher = more seat pressure), 1 − on-time % (higher = worse reliability), HHI (higher = less competition). Base weights 1/3 each. Sensitivity: 0.5/0.25/0.25 rotated across the three, and each metric dropped once. Overlap of each top 10 with the base top 10 is reported. Action = largest component |
| Eligibility / minimum volume | T-100 **CLASS = 'F'** ("Scheduled Passenger/Cargo Service", BTS L_SERVICE_CLASS lookup) and SEATS > 0. Route needs ≥ 90 **DEPARTURES_PERFORMED** summed over Q2 (about 1 a day) | **Fare eligibility:** MktAmount present and > 0, no surface segment. **Share eligibility:** all passengers without a surface segment, zero fares included. Carrier field = **MktCarrier** (marketing carrier). Rows coded 99 (multiple carriers) are excluded from shares. Minimum **100 fare-eligible sampled passengers** per market: the median fare CV of 0.55 gives a relative standard error of about 5.5% (p90 7.3%). Sample size is shown beside every result | DB1C restricted to **MktCoupons = 1** (single flight coupon = nonstop, the same journey as a flight segment) and fare-eligible. Route must appear in DB1C nonstop (≥ 100 sample), On-Time and T-100 class F, and pass the PS01 floor (≥ 200 eligible flights, route level) and PS04 (≥ 90 departures) floors |
| Source fields | traffic_capacity: CLASS, SEATS, PASSENGERS, DEPARTURES_PERFORMED, MONTH, ORIGIN/DEST_AIRPORT_ID | db1c_market: MktAmount, MktCarrier, flag_fare_zero, flag_fare_missing, flag_surface_segment, OriginAirportID, DestAirportID | All of the above |
| Planned chart | Monthly load-factor lines for flagged routes. Bar of top and bottom routes with departure counts | Scatter of HHI against mean fare (size = sample), table with n | Ranked table of the top 10 with score components and action. Sensitivity heat table |

**Checks for every PS:** the MongoDB pipeline output is reconciled against an independent DuckDB calculation on the cleaned Parquet (same numerator, denominator and row counts). Each chart is drawn only from the reconciled output file.

**PS06 route check (13 Dec 2026):** 74–75% of DB1C market passengers are nonstop (MktCoupons = 1). Of 13,262 routes in any source, 6,589 are in all three sources and 6,318 also meet the DB1C sample floor. Those routes carry 99.2% of On-Time flights and 96.9% of T-100 class F passengers. The excluded routes are:
- 3,418 served only in T-100 (small carriers that don't report On-Time, with 0.1% of passengers)
- 1,931 with no On-Time reporting carrier
- 1,322 that appear only in the DB1C sample

The undocumented `Nonstop` column disagrees with MktCoupons on 0.3% of rows. The documented MktCoupons is used. See `05_Queries/outputs/PS06_route_definition_*.csv`.

**Defaults chosen during the analysis (13 Dec 2026, for team review), each with a quick sensitivity check:**

| PS | Choice | Why | Sensitivity |
|---|---|---|---|
| PS02 | Chart rows = 20 airports with the highest peak-hour median taxi-out (not the 20 busiest) | The busiest-20 view left out JFK, which has the worst cells | All 1,218 cells are in `PS02_airport_hour.csv` |
| PS03 | Load-factor bands < 70, 70–80, 80–85, 85–90, ≥ 90% | Splits finely where pressure starts (85% is the PS04 cut) | Spearman ρ (load factor vs cancellation rate) = −0.02 / 0.004 / 0.06 at cell floors of 30 / 50 / 100: no association at any floor |
| PS03 | Review shortlist = cells with load factor ≥ 85%, ranked by cancellation rate | Pairs high pressure with high disruption | Full cell table is in `PS03_airline_route_month.csv` |
| PS04 | Route = directional airport pair, all carriers combined | Seats are a route-level capacity question | Sustained-high routes: 1,418 at 80% / 444 at 85% / 41 at 90% |
| PS04 | Spike = ≥ 85% in exactly one month | Separates one-off peaks from sustained demand | — |
| PS05 | Market = directional airport pair, all itineraries (nonstop and connecting) | DB1C reports origin–destination markets | Nonstop-only HHI is used in PS06 |
| PS05 | Shortlist = one airline carries ≥ 70% of the market's passengers and the mean fare is in the top quarter of its 500-mile nonstop-distance band. HHI is reported alongside as the supporting measure | A plain rule that non-technical members can explain. Distance bands stop long-haul markets from dominating | Shortlist size at 50% and 90% in `PS05_reconciliation.csv` |
| PS06 | Score = average of three percentile ranks: how full (load factor), how late (1 − on-time), how dominated (top airline's share of nonstop passengers). Equal weights | Simple and explainable. The top-airline share replaces HHI as an easier-to-explain measure of dominance | Top-10 overlap under 6 alternative weightings in `PS06_sensitivity.csv` |
| PS06 | On-time rate at route level (all airlines on the route, ≥ 200 eligible flights) | PS06 ranks routes, not airline-routes | Top-10 overlap under 6 alternative weightings in `PS06_sensitivity.csv` |
