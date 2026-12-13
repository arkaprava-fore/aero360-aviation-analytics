# Aero360: US Domestic Aviation, Q2 2026

Team project for Big Data Management & Analytics. We analyse US domestic flights from April to June 2026, covering punctuality, airport congestion, disruption, seat capacity and fares, and combine the results into one shared decision: which 10 routes need action first.

The pipeline is: public BTS and OurAirports files → cleaned Parquet (DuckDB) → MongoDB `aviation_q2_2026` → aggregation pipelines → outputs reconciled against the cleaned data → Atlas Charts dashboards (an overview plus one per problem statement).

## Team

Team of 5 members, approved by the instructor.

| Member | Roll no. | Owns |
|---|---|---|
| Michellepreet Kaur | 075032 | PS01 Airline punctuality |
| Dhruv Singh | 075023 | PS02 Airport congestion |
| Bikash Kumar | 075057 | PS03 Schedule pressure and disruption |
| Tushar Raj | 075048 | PS04 Seat capacity |
| Arkaprava Dey | 075011 | PS05 Fares and competition |
| All members | | PS06 Shared: top 10 route priorities |

Presentation order: Michellepreet Kaur (introduction, PS01), Dhruv Singh (PS02), Bikash Kumar (PS03), Tushar Raj (PS04), Arkaprava Dey (PS05, then PS06 with the whole team).

Slides: [`08_Presentation/Aero360_Presentation.pptx`](08_Presentation/Aero360_Presentation.pptx)

Each owner is responsible for their statement end to end: the question, eligibility rules, query, reconciliation, chart and conclusion.

## Problem statements

Period for all statements: April to June 2026, US domestic.

| ID | Stakeholder | Decision | Metric | Population |
|---|---|---|---|---|
| PS01 | Airline operations head | Which airline-routes get a punctuality plan first | On-time % = arrivals < 15 min late ÷ flights that arrived | Reporting airline × route with ≥ 200 arrived flights |
| PS02 | Airport operations manager | Which airport and hour to investigate for peak-hour congestion | Median taxi-out (min), mean departure delay | Airports with ≥ 5,000 departures; airport-hours with ≥ 100 departed flights that have a recorded taxi-out time |
| PS03 | Operations control centre | Where buffers or spare aircraft are needed | Cancellation rate (÷ scheduled flights), diversion rate (÷ flights not cancelled), delay-cause share by load factor | Airline-route-months with ≥ 50 flights and T-100 seats |
| PS04 | Network planning | Which routes should gain or lose seats | Load factor = passengers ÷ seats: monthly, and for the quarter as Q2 passengers ÷ Q2 seats | Routes with ≥ 90 flights performed (T-100 class F) |
| PS05 | Pricing and revenue | Which markets have high fares and little competition | Fare per mile, largest airline's share (of passengers on single-carrier tickets; code 99 excluded), HHI | O&D markets with ≥ 100 paid fares (DB1C) |
| PS06 | Airline leadership | Top 10 routes for joint action | Mean percentile rank of load factor, lateness and top-airline share | Nonstop routes (single-coupon DB1C markets as the nonstop proxy) found in all three sources and meeting every floor |

Full definitions, formulas and thresholds are in [`07_Documentation/metric_specification.md`](07_Documentation/metric_specification.md).

## Data

| Dataset | Source | Rows (Apr / May / Jun) | Used in |
|---|---|---|---|
| On-Time Reporting Carrier Performance | BTS TranStats | 597,919 / 611,735 / 607,577 | PS01, PS02, PS03, PS06 |
| T-100 Domestic Segment, all carriers | BTS TranStats | 37,544 / 38,859 / 38,487 | PS03, PS04, PS06 |
| DB1C Market, 40% ticket sample | BTS DB1C public files | 20,369,717 / 21,322,235 / 21,733,983 | PS05, PS06 |
| DB1C Ticket | BTS DB1C public files | 12,835,558 / 13,517,709 / 13,822,006 | Join check with Market |
| Airline, airport and service-class lookups | BTS `L_AIRLINE_ID`, `L_AIRPORT_ID`, `L_SERVICE_CLASS`; OurAirports | 1,781 / 6,923 / 86,517 rows | Names and codes |

All sources are public: the BTS files are US Government releases, and OurAirports is in the public domain. The raw files (about 21 GB) are not in this repository. Download URLs, SHA-256 checksums, row counts and month checks for all 15 files are in `01_Data/Documentation/download_manifest.csv`, and all 15 pass.

## Preparation and validation

- **Cleaning:** no rows were removed and no casts failed. Problem values are flagged rather than deleted, so each analysis states its own filter and denominator. See `validation/cleaning_log.csv` and `quality_checks.csv`.
- **Joins** (`validation/join_coverage.csv`): carriers to airlines 100%; airport IDs 100%; DB1C Market to Ticket 100%; On-Time routes to T-100 99.99%.
- **MongoDB import:** every collection's count equals its source file (`04_MongoDB/import_log.csv`). Indexes are kept only where `explain()` shows fewer documents examined; for example, a DB1C route lookup dropped from 63.4 M to 46 k documents (`04_MongoDB/index_plans.csv`).
- **Results:** every MongoDB output is recomputed independently with DuckDB on the cleaned Parquet, and each `PS0x_reconciliation.csv` records the comparison. All six statements pass.

The data dictionary, collection relationships and the reasons for the MongoDB model are in [`07_Documentation/data_dictionary_and_model.md`](07_Documentation/data_dictionary_and_model.md).

## Repository structure

```
project/
├── 01_Data/Documentation/     source documentation, download manifest, validation evidence
├── 03_Python_Scripts/         download, staging, profiling, cleaning, joins, MongoDB import and indexes
├── 04_MongoDB/                start script, Atlas loader, import, index and Atlas load logs
├── 05_Queries/                one script per problem statement
│   └── outputs/               results (CSV), pipelines (JSON), reconciliation checks
├── 06_Dashboard/              fallback_screenshots/ of the Atlas Charts dashboards (overview, one per PS, original single dashboard)
├── 07_Documentation/          metric specification, data dictionary and model
├── 08_Presentation/          Aero360_Presentation.pptx (slide deck)
├── requirements.txt
└── .env.example
```

`01_Data/Raw`, `02_Cleaned_Data` and the MongoDB data folder are created locally and excluded by `.gitignore`.

## Setup

Requirements: Python 3.12, MongoDB 7 or later, and a MongoDB Atlas cluster for the dashboards.

```powershell
pip install -r requirements.txt
copy .env.example .env        # add ATLAS_URI; .env is git-ignored and must never be committed
```

Run from the `project/` folder, passing its full path as the root argument:

```powershell
# 1. Download and record sources
python -I 03_Python_Scripts/download_t100.py <root>
python -I 03_Python_Scripts/build_manifest.py <root>

# 2. Stage, profile, clean and check joins
python -I 03_Python_Scripts/p2_stage.py <root>
python -I 03_Python_Scripts/p2_profile.py <root>
python -I 03_Python_Scripts/p2_clean.py <root>
python -I 03_Python_Scripts/p2_joins.py <root>

# 3. Load MongoDB (local instance on port 27018) and build indexes
powershell -File 04_MongoDB/start_mongodb.ps1
python -I 03_Python_Scripts/p3_import.py <root>
python -I 03_Python_Scripts/p3_indexes.py <root>

# 4. Analyses, in order
python -I 05_Queries/PS06_route_definition_check.py <root>
python -I 05_Queries/PS01_airline_punctuality.py <root>
python -I 05_Queries/PS01_reconcile.py <root>
python -I 05_Queries/PS01_chart.py <root>
python -I 05_Queries/PS02_airport_congestion.py <root>
python -I 05_Queries/PS03_schedule_pressure.py <root>
python -I 05_Queries/PS04_seat_capacity.py <root>
python -I 05_Queries/PS05_fare_competition.py <root>
python -I 05_Queries/PS06_route_priorities.py <root>      # uses PS04 and PS05 outputs

# 5. Dashboard data
python -I 04_MongoDB/load_atlas_summaries.py <root>       # 14 summary collections to Atlas
```

Each analysis script stops with "reconciliation FAILED" if a MongoDB result does not match the DuckDB recomputation.

## Results

### PS01 Airline punctuality (Michellepreet Kaur)

- **Query:** `PS01_airline_punctuality.py`, `PS01_reconcile.py`, `PS01_chart.py`
- **Dashboard:** [Aero360 PS01](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/746f359e-3107-4baf-9e86-6fbbdb0098ec) (screenshot `PS01_dashboard.png`)
- **Airline:** the reporting (operating) carrier, field `Reporting_Airline` in On-Time, not the marketing airline. Flights a regional partner operates are counted under the partner (for example OO SkyWest).
- **Output:** `PS01_airline_route.csv`: 3,048 airline-routes covering 67.5% of arrived flights. Robustness: at a 300-flight floor, 11 of the worst 15 are unchanged.
- **Finding:** 11 of the 12 least punctual airline-routes involve San Francisco, 10 of them as arrivals. Southwest LAS-SFO is on time 24.3% (n = 329), DEN-SFO 25.8% and BUR-SFO 28.2%, against 77.6% for all flights. LAS-SFO fell from 37.7% in April to 9.4% in June. At airline level, Spirit (NK) is lowest at 65.4%.
- **Recommendation:** start the punctuality plan with Southwest's SFO arrivals, adding schedule buffer and reviewing the evening rotation.
- **Limitation:** on-time is measured on arrival. Cancelled and diverted flights are reported separately, not counted as late.

### PS02 Airport congestion (Dhruv Singh)

- **Query:** `PS02_airport_congestion.py`
- **Dashboard:** [Aero360 PS02](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/5e1ac905-14fe-49c4-b2f7-9fa32207564c) (screenshot `PS02_dashboard.png`)
- **Output:** `PS02_airport_hour.csv`: 1,218 airport-hours across 70 airports, covering 85% of departures. Medians are exact. Floors, both applied in the pipeline: airports need ≥ 5,000 scheduled departures, and an airport-hour is shown only if it has ≥ 100 departed flights with a recorded taxi-out time (the smallest shown cell has exactly 100).
- **Finding:** at JFK, flights scheduled between 17:00 and 21:00 have a median taxi-out of 30 to 37 minutes, the highest of any airport-hour. Chicago O'Hare 16:00 to 18:00 is next, at 29 minutes with a mean departure delay of 32 minutes.
- **Recommendation:** investigate JFK evenings first, then O'Hare's late afternoon.
- **Limitation:** taxi-out also reflects de-icing, runway works and gate practice, not only congestion.

### PS03 Schedule pressure and disruption (Bikash Kumar)

- **Query:** `PS03_schedule_pressure.py`
- **Dashboard:** [Aero360 PS03](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/28797666-79c4-4ee2-bb55-5f2141c2662c) (screenshot `PS03_dashboard.png`)
- **Denominators:** cancellation rate = cancelled ÷ scheduled flights; diversion rate = diverted ÷ flights not cancelled (a cancelled flight cannot divert).
- **Output:** `PS03_airline_route_month.csv` (13,300 cells), `PS03_load_factor_bands.csv`, `PS03_review_shortlist.csv`. Join coverage: 100% of On-Time cells match T-100; 93.3% of T-100 class F passengers match On-Time.
- **Finding:** fuller flights are not cancelled more often: about 1.2% in every load-factor band (Spearman ρ = 0.004, still near zero at floors of 30 and 100). Diversions rise from 0.19% to 0.45% of flights not cancelled, and carrier and air-traffic delays take a larger share of delay minutes.
- **Recommendation:** place spare aircraft and buffers on the specific full routes with cancellation spikes, for example PSA (OH) DFW-PNS in June: 18% cancelled at 90% load factor.
- **Limitation:** these are associations, not causes. T-100 reports regional partners as separate airlines.

### PS04 Seat capacity (Tushar Raj)

- **Query:** `PS04_seat_capacity.py`
- **Dashboard:** [Aero360 PS04](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/b7ca77a7-1d68-463a-8628-12fce4577588) (screenshot `PS04_dashboard.png`)
- **Output:** `PS04_routes.csv`: 5,205 routes covering 95.1% of class F passengers. 444 were over 85% full every month, 1,029 spiked in one month, and 410 stayed under 60% every month. The other 3,322 are "normal", including 735 routes that were over 85% full in exactly two of the three months. Sensitivity: 1,418 routes at an 80% cut-off, 41 at 90%.
- **Two load factors:** the monthly load factor is that month's passengers ÷ seats and decides the pattern (sustained high, spike, sustained low, normal). The Q2 load factor is the quarter's passengers ÷ the quarter's seats, used to rank routes and shown on the bar chart. It is not the average of the three monthly values.
- **Finding:** the largest always-full routes are LAX-JFK (91%, 2,517 departures), LAX-ORD (91%), and JFK-SFO and SFO-JFK (90 to 91%). Most always-empty routes are small island or commuter services such as HNL-LNY and ACK-BOS.
- **Recommendation:** add seats on the largest always-full routes before the summer peak, and review capacity on the always-empty ones.
- **Limitation:** load factor is all airlines combined. Spill, recapture and the fare effect of extra seats are not modelled.

### PS05 Fares and competition (Arkaprava Dey)

- **Query:** `PS05_fare_competition.py`
- **Dashboard:** [Aero360 PS05](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/c158b412-5398-4be4-a5ec-c3eb1964bf41) (screenshot `PS05_dashboard.png`)
- **Output:** `PS05_markets.csv`: 25,677 markets covering 98.1% of sampled fares. `PS05_shortlist.csv` holds 2,751 markets where one airline has ≥ 70% and the fare is in the top quarter for its distance; the top 25 are listed. Sensitivity: 5,328 markets at a 50% cut-off, 1,291 at 90%.
- **Share denominator:** the largest airline's share = its passengers ÷ all market passengers on single-carrier tickets. Passengers on tickets coded 99 (more than one marketing airline) are left out of both the numerator and the denominator, so shares add up to 100%. Zero fares count in shares; fares use paid fares only.
- **Finding:** where one airline carries 90% or more of passengers, fares average 40.9¢ per mile, against 24.2¢ where no airline has half: 69% more.
- **Recommendation:** review fares or consider entry first in the largest dominated, high-fare markets: SFO-EWR (United 87%, mean fare $545; $539.80 in the EWR-SFO direction), EWR-LAX (United 81%), IAD-SFO (United 96%) and MSP-LGA (Delta 94%).
- **Limitation:** DB1C is a 40% sample, and fares exclude ancillary fees. Part of the fare gap reflects business-travel mix, not only competition.

### PS06 Shared decision: top 10 routes (all members)

- **Query:** `PS06_route_definition_check.py`, `PS06_route_priorities.py`
- **Dashboard:** [Aero360 PS06](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/3dd7b272-aebe-4dc4-8d36-6db71bbfc469) (screenshot `PS06_dashboard.png`)
- **Output:** `PS06_route_scores.csv` (2,783 eligible routes), `PS06_top10.csv`, `PS06_sensitivity.csv`. The DuckDB recomputation gives the same top 10 in the same order.
- **Method:** each route is ranked on how full it is (PS04), how late it runs (PS01 method) and how dominated it is by one airline (PS05). The score is the average of the three percentile ranks, with equal weights. The action is the factor on which the route ranks worst.
- **Nonstop routes:** DB1C reports markets that can include connections, so only single-coupon markets (`MktCoupons = 1`, one flight coupon) are used as the proxy for a nonstop route, the same journey as an On-Time or T-100 flight segment. The check (`PS06_route_definition_check.py`, outputs `PS06_route_definition_*.csv`): 74 to 75% of DB1C market records are single-coupon in each month; BTS's own `Nonstop` column disagrees with `MktCoupons` on only 0.3% of records; and 6,318 routes are in all three sources with ≥ 100 nonstop paid fares, carrying 99.2% of On-Time flights and 96.9% of T-100 class F passengers. Limitation: the proxy shows the passenger flew nonstop between the two airports, not on which flight, and DB1C is a 40% sample.
- **Why PS02 and PS03 are not in the score:** the score ranks routes, so it uses only route-level measures. PS02 is measured per airport and departure hour, not per route. PS03 is an association at airline-route-month level and found no link between load factor and cancellations. Both are used as supporting operational evidence when acting on a top-10 route (for example, an evening departure from a congested hub), not as scoring inputs.
- **Finding:** every top-10 route is about 90% full, on time only 56 to 67% of the time, and flown by a single airline, so that airline can act on it alone.
- **Recommendation:** fix reliability first on DEN-OAK, DFW-RNO, MDW-LAX, DFW-FAT, HOU-LAX and DFW-ORF. Add seats on DFW-SMF, LAX-HOU, CLT-SEA and DFW-ELP.
- **Limitation:** ranks are relative to the eligible routes. Raising any one weight from 1/3 to 0.5 (the other two to 0.25 each) keeps 8 to 10 of the 10 routes, but dropping a factor entirely changes the list.

## Dashboard

**Start here: Aero360 - Overview (public):** https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/a3e5b1df-7373-4e01-a250-50f7fa15f459

The overview shows one headline number per problem statement; the link under each tile's title opens that problem's own dashboard. Each problem dashboard reads top to bottom: headline number (top left), main chart (top right), supporting chart (bottom). All are public and were checked in a signed-out browser.

| PS | Owner | Public dashboard | Charts | Screenshot |
|---|---|---|---|---|
| Overview | All members | [Aero360 - Overview](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/a3e5b1df-7373-4e01-a250-50f7fa15f459) | 6 number tiles: 24.32, 37, 0.45, 444, 40.9, 2,783 | `00_parent.png` |
| PS01 | Michellepreet Kaur | [Aero360 PS01](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/746f359e-3107-4baf-9e86-6fbbdb0098ec) | Number (lowest on-time %), bar (12 least punctual airline-routes), bar (on-time % by airline) | `PS01_dashboard.png` |
| PS02 | Dhruv Singh | [Aero360 PS02](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/5e1ac905-14fe-49c4-b2f7-9fa32207564c) | Number (worst median taxi-out), heatmap (taxi-out by hub and hour), line (mean departure delay by hour) | `PS02_dashboard.png` |
| PS03 | Bikash Kumar | [Aero360 PS03](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/28797666-79c4-4ee2-bb55-5f2141c2662c) | Number (diversion rate, fullest band), column (cancellation and diversion by band), stacked column (delay-cause shares by band) | `PS03_dashboard.png` |
| PS04 | Tushar Raj | [Aero360 PS04](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/b7ca77a7-1d68-463a-8628-12fce4577588) | Number (sustained-high routes), bar (12 busiest sustained-high routes), donut (routes by load-factor pattern) | `PS04_dashboard.png` |
| PS05 | Arkaprava Dey | [Aero360 PS05](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/c158b412-5398-4be4-a5ec-c3eb1964bf41) | Number (fare per mile where one airline has 90%+), scatter (fare per mile vs largest airline's share, Y up to 100 cents), column (passenger-weighted fare per mile by share band) | `PS05_dashboard.png` |
| PS06 | All members | [Aero360 PS06](https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/3dd7b272-aebe-4dc4-8d36-6db71bbfc469) | Number (routes scored), donut (top-10 action split), bar (sensitivity to re-weighting), table (top 10), scatter (all 2,783 routes) | `PS06_dashboard.png` |

Screenshots are in `06_Dashboard/fallback_screenshots/`; use them if the live dashboards are slow during the presentation. The new dashboards read the same collections as the original one, plus `ps01_airline`, `ps06_route_scores` and `ps06_sensitivity` (all already loaded and reconciled). No new collections were added.

### Original single dashboard (kept for reference)

**Atlas Charts dashboard "Aero360" (public):** https://charts.mongodb.com/charts-project-0-aoqeuyu/public/dashboards/95dee318-fde3-4672-bc14-ce81b31464e7

Built first, before the per-PS dashboards above: one chart per problem statement, each titled with its finding and owner, and described with its population, minimum volume and denominator. The charts read the 14 reconciled summary collections in the Atlas database `aero360_dashboard`; each collection's count matches its CSV (`04_MongoDB/atlas_load_log.csv`).

| PS | Owner | Atlas chart | Collection | Fallback screenshot (`06_Dashboard/fallback_screenshots/`) |
|---|---|---|---|---|
| PS01 | Michellepreet Kaur | Bar: 12 least punctual airline-routes | `ps01_airline_route` | `PS01_least_punctual_routes.png` |
| PS02 | Dhruv Singh | Heatmap: median taxi-out by hub and hour | `ps02_airport_hour` | `PS02_taxi_out_heatmap.png` |
| PS03 | Bikash Kumar | Column: cancellation and diversion rate by load-factor band | `ps03_load_factor_bands` | `PS03_load_factor_disruption.png` |
| PS04 | Tushar Raj | Bar: busiest routes over 85% full every month | `ps04_routes` | `PS04_sustained_high_routes.png` |
| PS05 | Arkaprava Dey | Scatter: fare per mile (Y axis, US cents per mile, shown up to 100) against largest airline's share (X axis, %) | `ps05_markets` | `PS05_fare_vs_dominance.png` |
| PS06 | All members | Table: top 10 routes with action | `ps06_top10` | `PS06_top10_routes.png` |

The whole original dashboard is in `00_dashboard.png`. Each of these six charts is also the headline chart on its PS dashboard.

## Limitations

- One quarter only, so there is no seasonal or year-on-year comparison.
- On-Time covers the reporting carriers only; T-100 covers all carriers.
- DB1C is a 40% ticket sample, so fares and shares are estimates. Every market needs ≥ 100 paid fares, and the sample size is shown beside each result.
- 136 of the 1,112 airports used have no OurAirports match and 5 match a foreign airport, so no maps are drawn from coordinates.
- All findings are descriptive or associative, not causal.

## Use of AI

AI use: Claude (Anthropic) and ChatGPT were used throughout the project. Data cleaning and preparation were carried out with AI assistance, following cleaning rules and thresholds reviewed and approved by Arkaprava Dey. AI also assisted with planning, the download and MongoDB query scripts, the charts and the documentation. All results were checked against the source data by the team.
