# Aero360: US Domestic Aviation Analysis, Q2 2026 (April to June)

BDMA team project. Big-data pipeline: public BTS and OurAirports files → cleaned Parquet (DuckDB) → MongoDB (`aviation_q2_2026`) → aggregation pipelines → outputs that are reconciled against the cleaned data → charts.

## Team

Team of 5 members, approved by the instructor. Presentation order: Michellepreet Kaur (intro and PS01), Dhruv Singh (PS02), Bikash Kumar (PS03), Tushar Raj (PS04), Arkaprava Dey (PS05, then leads the shared PS06).

| Member | Roll number | Problem statement owned |
|---|---|---|
| Michellepreet Kaur | 075032 | PS01 Airline punctuality |
| Dhruv Singh | 075023 | PS02 Airport congestion |
| Bikash Kumar | 075057 | PS03 Schedule pressure and disruption |
| Tushar Raj | 075048 | PS04 Seat capacity |
| Arkaprava Dey | 075011 | PS05 Fares and competition |
| All five members (lead presenter: Arkaprava Dey) | | PS06 Shared: top 10 route priorities |

## Data (Q2 2026, US domestic)

| Dataset | Source | Rows (Apr / May / Jun) | Used for |
|---|---|---|---|
| On-Time Reporting Carrier Performance | BTS TranStats PREZIP `On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2026_{4,5,6}.zip` | 597,919 / 611,735 / 607,577 | PS01, PS02, PS03, PS06 |
| T-100 Domestic Segment (all carriers) | BTS TranStats download form (table T_T100D_SEGMENT_ALL_CARRIER) | 37,544 / 38,859 / 38,487 | PS03, PS04, PS06 |
| DB1C Market (40% ticket sample, one row per passenger) | BTS DB1C public files `DB1C.MARKET.2026{04,05,06}.*.zip` | 20,369,717 / 21,322,235 / 21,733,983 | PS05, PS06 |
| DB1C Ticket | BTS DB1C public files `DB1C.TICKET.2026{04,05,06}.*.zip` | 12,835,558 / 13,517,709 / 13,822,006 | Join checks (Market ↔ Ticket 100%) |
| Airline and airport lookups | BTS `L_AIRLINE_ID`, `L_AIRPORT_ID`, `L_SERVICE_CLASS`; OurAirports `airports.csv` | 1,781 / 6,923 / 86,517 | Names, codes, service class |

Every file's URL, SHA-256, row count and month check is in `01_Data/Documentation/download_manifest.csv`, and all 15 files PASS. The raw data (about 21 GB) and the MongoDB data folder are not in the repository; see `.gitignore`. Rebuild them with the steps below.

## Folder map

| Folder | Contents |
|---|---|
| `01_Data/Raw` | Raw downloads, never modified (git-ignored) |
| `01_Data/Documentation` | Source documentation, download manifest, `validation/` (profiling, cleaning log, quality checks, join coverage, VALIDATION_REPORT.md) |
| `02_Cleaned_Data` | Cleaned Parquet with flag columns; no rows removed (git-ignored) |
| `03_Python_Scripts` | Download, staging, profiling, cleaning, joins, MongoDB import and index scripts |
| `04_MongoDB` | `start_mongodb.ps1`, `import_log.csv` (counts match the source), `index_plans.csv` (explain before and after each index) |
| `05_Queries` | One script per problem statement; `outputs/` holds the CSV results, the exact pipelines as JSON and the reconciliation CSVs |
| `06_Dashboard/fallback_charts` | One PNG chart per problem statement (dashboard fallback) |
| `07_Documentation` | `data_dictionary_and_model.md`: what one document represents, field dictionary, relationships with match rates, and why the MongoDB model is referenced rather than embedded. `metric_specification.md`: one page with the owner, decision, unit, formula, eligibility, minimum volume, fields and chart for each PS |

## Setup and run order

All paths below are relative to the `project/` folder (pass its full path as the root argument). Requirements: Python 3.12, MongoDB 7+ (local), and `pip install -r requirements.txt`. Copy `.env.example` to `.env` for any Atlas connection; **never commit `.env`**.

```powershell
# 1. data and manifest
python -I 03_Python_Scripts/download_t100.py D:\Aero360\project        # On-Time / DB1C / lookups: URLs in the manifest
python -I 03_Python_Scripts/build_manifest.py D:\Aero360\project
# 2. staging, profiling, cleaning, join checks
python -I 03_Python_Scripts/p2_stage.py D:\Aero360\project
python -I 03_Python_Scripts/p2_profile.py D:\Aero360\project
python -I 03_Python_Scripts/p2_clean.py D:\Aero360\project
python -I 03_Python_Scripts/p2_joins.py D:\Aero360\project
# 3. MongoDB (project instance on port 27018), import, indexes
powershell -File 04_MongoDB/start_mongodb.ps1
python -I 03_Python_Scripts/p3_import.py D:\Aero360\project
python -I 03_Python_Scripts/p3_indexes.py D:\Aero360\project
# 4. analyses (each: MongoDB pipeline -> CSV -> DuckDB reconciliation -> chart)
python -I 05_Queries/PS06_route_definition_check.py D:\Aero360\project
python -I 05_Queries/PS01_airline_punctuality.py D:\Aero360\project
python -I 05_Queries/PS01_reconcile.py D:\Aero360\project
python -I 05_Queries/PS01_chart.py D:\Aero360\project
python -I 05_Queries/PS02_airport_congestion.py D:\Aero360\project
python -I 05_Queries/PS03_schedule_pressure.py D:\Aero360\project
python -I 05_Queries/PS04_seat_capacity.py D:\Aero360\project
python -I 05_Queries/PS05_fare_competition.py D:\Aero360\project
python -I 05_Queries/PS06_route_priorities.py D:\Aero360\project          # needs PS04 and PS05 outputs
python -I 06_Dashboard/build_dashboard.py D:\Aero360\project             # dashboard.html + PNG charts
python -I 04_MongoDB/load_atlas_summaries.py D:\Aero360\project         # 14 summary collections -> Atlas (needs ATLAS_URI in .env)
```

Each analysis script stops with "reconciliation FAILED" if any MongoDB result differs from the independent DuckDB recomputation on the cleaned Parquet. All six currently pass.

## Problem statement → query → output → chart → recommendation

| PS | Query (05_Queries) | Main outputs (05_Queries/outputs) | Check | Chart (06_Dashboard/fallback_charts) | Recommendation | Main limitation |
|---|---|---|---|---|---|---|
| **PS01** Airline punctuality | `PS01_airline_punctuality.py`, `PS01_reconcile.py`, `PS01_chart.py` | `PS01_airline_route.csv` (3,048 airline-routes with ≥ 200 eligible flights, 67.5% of eligible flights), `PS01_airline.csv`, `PS01_airline_route_monthly.csv` | `PS01_reconciliation.csv`: all True. Robustness: 11 of the worst 15 are the same at ≥ 300 | `01_PS01_punctuality.png` | Start the punctuality plan with Southwest's SFO arrivals: LAS-SFO 24.3% on time (n = 329), DEN-SFO 25.8%, BUR-SFO 28.2%. LAS-SFO fell from 37.7% in April to 9.4% in June. At airline level, Spirit (NK) is lowest at 65.4% against 77.6% overall | On-time is arrival-based (< 15 min). Cancelled and diverted flights are reported separately, not as late |
| **PS02** Airport congestion | `PS02_airport_congestion.py` | `PS02_airport_hour.csv` (1,218 airport-hour cells, 70 airports with ≥ 5,000 departures, 85% of departures), `PS02_airports.csv` | `PS02_reconciliation.csv`: all True; exact medians | `02_PS02_congestion.png` | Investigate JFK 17:00 to 21:00 first: median taxi-out 30 to 37 min, peaking at 37 min at 20:00. Next is ORD 16:00 to 18:00, where taxi-out is 29 min and mean departure delay is 32 min | Hours are scheduled local hours. Taxi-out also reflects de-icing, runway works and airline gate practice |
| **PS03** Schedule pressure and disruption | `PS03_schedule_pressure.py` | `PS03_airline_route_month.csv` (13,300 airline-route-month cells), `PS03_load_factor_bands.csv`, `PS03_association_summary.csv`, `PS03_review_shortlist.csv` | `PS03_reconciliation.csv`: all True. Join coverage: 100% of On-Time cells (≥ 50 flights) match T-100. 93.3% of T-100 class F passengers match On-Time | `03_PS03_disruption.png` | Fuller flights are **not** cancelled more often (about 1.2% in every band; Spearman ρ = 0.004, and still near 0 at floors of 30 and 100). Diversions rise from 0.19% to 0.45%, and carrier and NAS delays take a larger share. Review the high-load cells with cancellation spikes, such as PSA (OH) DFW-PNS in June: 18% cancelled at a 90% load factor | Associations, not causes. T-100 is reported by the operating carrier, so regional partners are separate airlines |
| **PS04** Seat capacity | `PS04_seat_capacity.py` | `PS04_routes.csv` (5,205 routes with ≥ 90 departures, 95.1% of class F passengers; flags: 444 sustained-high, 1,029 spike, 410 sustained-low) | `PS04_reconciliation.csv`: all True. Sensitivity: 1,418 sustained-high routes at 80% and 41 at 90% | `04_PS04_capacity.png` | Add seats on routes above 85% full in all three months, starting with the largest: LAX-JFK (91%, 2,517 departures), LAX-ORD (91%), JFK-SFO and SFO-JFK (90 to 91%). Review capacity on routes under 60% full in all three months; most are small island or commuter routes (HNL-LNY, ACK-BOS) | Load factor is all carriers combined. Spill and recapture and the fare effects of adding seats are not modelled |
| **PS05** Fares and competition | `PS05_fare_competition.py` | `PS05_markets.csv` (25,677 O&D markets with ≥ 100 paid fares, 98.1% of sampled fares), `PS05_shortlist.csv` (one airline ≥ 70% and fare in the top quarter for its distance: 2,751 markets; top 25 listed) | `PS05_reconciliation.csv`: all True. Sensitivity: 5,328 markets at 50% and 1,291 at 90% | `05_PS05_fares.png` (detail: `PS05_fare_hhi.png`) | Where one airline carries 90%+ of a market, fares are 40.9¢ a mile against 24.2¢ where no airline has half (+69%). Start fare review or entry with the big dominated, high-fare markets: EWR-SFO (UA 87%, $545), EWR-LAX (UA 81%), IAD-SFO (UA 96%), MSP-LGA (DL 94%) | DB1C is a 40% sample. Fares exclude ancillary fees. Code 99 (multi-carrier) is excluded from shares. Fare gaps also reflect business-travel mix, not only competition |
| **PS06** Shared top 10 | `PS06_route_definition_check.py`, `PS06_route_priorities.py` | `PS06_route_scores.csv` (2,783 routes in all three sources meeting every floor), `PS06_top10.csv`, `PS06_sensitivity.csv`, `PS06_route_definition_*.csv` | `PS06_reconciliation.csv`: all True; the top 10 is identical in DuckDB | `06_PS06_top10.png`, `07_PS06_sensitivity.png` | Every top-10 route is about 90% full, 56 to 67% on time, and flown by one airline. Fix reliability first on DEN-OAK, DFW-RNO, MDW-LAX, DFW-FAT, HOU-LAX and DFW-ORF. Add seats on DFW-SMF, LAX-HOU, CLT-SEA and DFW-ELP | Ranks are relative to the 2,783 eligible routes. Equal weights are a team choice: re-weighting keeps 8 to 10 of the 10, but dropping a factor changes the list |

Definitions, formulas and minimum volumes for every PS are in `07_Documentation/metric_specification.md`.

## Validation summary

- **Downloads:** 15 of 15 files pass the month and row checks (`download_manifest.csv`).
- **Cleaning:** 0 rows removed and 0 failed casts. Problems are flagged rather than deleted (`cleaning_log.csv`, `quality_checks.csv`).
- **Joins** (`join_coverage.csv`):
  - carriers → airlines 100%
  - airport IDs 100%
  - DB1C Market ↔ Ticket 100%
  - On-Time routes → T-100 99.99%
- **MongoDB import:** every collection's count equals its source (`import_log.csv`). Indexes are kept only where `explain()` shows fewer documents examined (`index_plans.csv`, for example 63.4 M → 46 k for a DB1C market lookup).
- **Analysis outputs:** every output is recomputed independently in DuckDB, and the `PS0x_reconciliation.csv` files record each check.

## Limitations (overall)

- One quarter only (Q2 2026), so there is no seasonality or year-over-year comparison.
- On-Time covers only the reporting carriers. T-100 covers all carriers.
- The DB1C 40% sample has a relative standard error of about 5.5% for a mean fare at n = 100 (`PS06_route_definition_fare_dispersion.csv`).
- 136 of the 1,112 airports used have no OurAirports match, and 5 match a foreign airport. No map is drawn from coordinates.
- Every finding is descriptive or associative. None is causal.

## Dashboard

Open **`06_Dashboard/dashboard.html`** in any browser; it works offline. It shows an overview strip and 7 charts, each with a plain-English insight and recommendation. It is built by `06_Dashboard/build_dashboard.py` from the reconciled CSVs only. The same charts are saved as PNGs for slides and as the fallback:

| Order | File (`06_Dashboard/fallback_charts`) | Talk slot (12 min) |
|---|---|---|
| 0 | `00_overview.png` | Intro, data and approach (1 min), opened by Michellepreet Kaur |
| 1 | `01_PS01_punctuality.png` | PS01 (1.5 min) |
| 2 | `02_PS02_congestion.png` | PS02 (1.5 min) |
| 3 | `03_PS03_disruption.png` | PS03 (1.5 min) |
| 4 | `04_PS04_capacity.png` | PS04 (1.5 min) |
| 5 | `05_PS05_fares.png` | PS05 (1.5 min) |
| 6 | `06_PS06_top10.png` | PS06 shared decision (2.5 min) |
| 7 | `07_PS06_sensitivity.png` | PS06 robustness and limitations (1 min) |

The `PS0x_*.png` files in the same folder are the more detailed charts written by each query script. **Atlas:** the 14 reconciled summary tables are loaded into the Atlas database `aero360_dashboard` (`ps01_*` … `ps06_*`). Every collection's count matches its CSV (`04_MongoDB/atlas_load_log.csv`). The full raw data stays in the local MongoDB. The Atlas Charts dashboard is built on these collections.

## Key insights and recommendations (plain English)

- **PS01 Punctuality.** 11 of the 12 least punctual routes fly into San Francisco, and the worst, Southwest Las Vegas to SFO, arrives on time only 24% of the time against 78% nationally. *Recommendation:* start the punctuality plan with Southwest's SFO arrivals by adding schedule buffer and reviewing the evening rotation.
- **PS02 Congestion.** At New York JFK, half of the flights leaving between 5 pm and 9 pm wait 30 to 37 minutes before take-off, the worst of 1,218 airport-hours. *Recommendation:* investigate JFK evenings first, then Chicago O'Hare 4 to 6 pm.
- **PS03 Disruption.** Full flights are cancelled no more often than empty ones (about 1.2% in every band), but diversions more than double, from 0.19% to 0.45%. *Recommendation:* put spare aircraft and buffers on the specific full routes with cancellation spikes, rather than cutting busy schedules in general.
- **PS04 Capacity.** 444 routes were more than 85% full in every month, led by LAX-JFK at 91% across 2,517 flights, while 410 routes stayed below 60%. *Recommendation:* add seats on the biggest always-full routes before summer, and review the always-empty ones.
- **PS05 Fares.** Where one airline carries 90% or more of passengers, people pay 69% more per mile. *Recommendation:* review fares or consider entry on Newark-San Francisco, Newark-Los Angeles, Dulles-San Francisco and Minneapolis-LaGuardia.
- **PS06 Shared decision.** The top 10 routes are full, late and flown by one airline, so that airline can act alone. *Recommendation:* fix reliability first on 6 routes, led by Denver-Oakland (56% on time), and add seats on 4 routes, led by Dallas-Sacramento. The list keeps 8 to 10 of its 10 routes when the weights change.

## Individual contributions

Each member owns one problem statement end to end: its question, eligibility rules, query, reconciliation, chart, inference and Q&A defence. The owners are listed in the Team table. PS06 is the shared group decision: it combines PS01 (punctuality), PS04 (seat capacity) and PS05 (fares and competition) into one ranked list, and every member presents and defends it together.

## Data licence and access

All sources are public. The BTS files are US Government releases from transtats.bts.gov, and OurAirports is in the public domain. The raw files (about 21 GB) are not redistributed here because of their size. Every file's download URL, checksum and row count is in `01_Data/Documentation/download_manifest.csv`, and the scripts above rebuild everything from them.

## Submission checklist

| Item | Where |
|---|---|
| Problem statements and owners | Team table; `07_Documentation/metric_specification.md` |
| Validated dataset and model | `07_Documentation/data_dictionary_and_model.md`; `01_Data/Documentation/validation/` |
| Reproducible analysis | `05_Queries/*.py`; `05_Queries/outputs/` (results, pipeline JSON, reconciliation CSVs) |
| Working dashboard | Atlas Charts link: _to be added_; offline dashboard `06_Dashboard/dashboard.html`; fallback PNGs in `06_Dashboard/fallback_charts/` |
| Inferences and recommendations | "Key insights and recommendations" section above |
| Slide deck | `presentation/` (_to be added_) |
| Credentials | `.env` (git-ignored); template `.env.example` |

## Use of AI

AI use: Claude (Anthropic) and ChatGPT were used to plan the project, write the download, cleaning and MongoDB query scripts, build the dashboard and draft the README. All results were checked against the source data by the team.
