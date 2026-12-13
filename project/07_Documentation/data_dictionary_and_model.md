# Data dictionary, relationships and MongoDB model

Every column of every table is profiled in `01_Data/Documentation/validation/profile_columns.csv`, with its type, null count, distinct count and range. This page covers the fields the analysis uses, what one document represents, how the collections relate, and why the model looks the way it does. The official field definitions are in `01_Data/Documentation` (On-Time readme, DB1C PDFs, OurAirports dictionary, L_SERVICE_CLASS).

## What one document represents

| Collection | One document = | Documents (Q2 2026) | Source |
|---|---|---|---|
| `flights` | one scheduled domestic flight of a reporting carrier | 1,817,231 | BTS On-Time Reporting Carrier Performance |
| `traffic_capacity` | one carrier × route × aircraft type × service class × month row | 114,890 | BTS T-100 Domestic Segment (all carriers) |
| `db1c_market` | one sampled passenger's directional market (origin to destination) | 63,425,935 | BTS DB1C Market, a 40% ticket sample |
| `db1c_ticket` | one sampled ticket (itinerary) | 40,175,273 | BTS DB1C Ticket |
| `airlines` | one airline (BTS airline ID) | 1,781 | BTS L_AIRLINE_ID |
| `airports` | one airport (BTS airport ID), with OurAirports attributes where matched | 6,923 | BTS L_AIRPORT_ID + OurAirports |

## Fields used in the analysis

| Collection | Field | Type | Unit / allowed values | Meaning | Missing means |
|---|---|---|---|---|---|
| flights | Month | int | 4–6 | Flight month | never missing |
| flights | Reporting_Airline, DOT_ID_Reporting_Airline | str, int | IATA code, BTS airline ID | Operating (reporting) carrier | never missing |
| flights | OriginAirportID, DestAirportID, Origin, Dest | int, str | BTS airport ID, IATA code | Directional route | never missing |
| flights | CRSDepTime | str | hhmm, local time | Scheduled departure; hour = first 2 digits | never missing |
| flights | ArrDelay | float | minutes, negative = early | Arrival delay | cancelled or diverted flight |
| flights | DepDelay, TaxiOut | float | minutes | Departure delay, wheels-off minus gate-out | flight did not depart |
| flights | Cancelled, Diverted | int | 0 / 1 | Flight outcome | never missing |
| flights | CarrierDelay, WeatherDelay, NASDelay, SecurityDelay, LateAircraftDelay | float | minutes | Cause minutes, reported only for flights ≥ 15 min late | flight not ≥ 15 min late (not zero) |
| flights | flag_arrival_eligible | int | 0 / 1 | 1 = not cancelled, not diverted, ArrDelay present: the on-time denominator | added in cleaning |
| traffic_capacity | AIRLINE_ID, ORIGIN_AIRPORT_ID, DEST_AIRPORT_ID, ORIGIN, DEST, MONTH | int, str | BTS IDs, IATA, 4–6 | Carrier, route, month | never missing |
| traffic_capacity | SEATS, PASSENGERS, DEPARTURES_PERFORMED | int | counts per month | Capacity, traffic, flights flown | never missing; 0 is a real value |
| traffic_capacity | CLASS | str | F, L, G, P… | Service class; F = scheduled passenger/cargo service | never missing |
| db1c_market | Origin, Dest, OriginAirportID, DestAirportID | str, int | IATA, BTS ID | Directional O&D market | null airport ID on a few rows |
| db1c_market | MktCarrier | str | IATA; 99 = more than one carrier (left out of PS05/PS06 market shares) | Marketing carrier | never missing |
| db1c_market | MktCoupons | int | 1 = one flight coupon, the nonstop proxy used in PS06 | Flight coupons in the market | never missing |
| db1c_market | MktAmount | float | USD, one-way market fare | Fare for the market | missing fare (flag_fare_missing = 1) |
| db1c_market | Passengers | int | always 1 | Sampled passengers | never missing |
| db1c_market | NonStopMiles | float | miles | Great-circle distance | never missing |
| db1c_market | flag_fare_zero, flag_fare_missing, flag_surface_segment | int | 0 / 1 | Fare excluded from averages; surface (non-air) segment | added in cleaning |
| db1c_market | RpMonth | int | 4–6 | Data month | never missing |

## Relationships (all referenced by ID, verified in `join_coverage.csv`)

| From | To | Key | Match rate |
|---|---|---|---|
| flights | airlines | DOT_ID_Reporting_Airline = `_id` | 100% |
| flights | airports | OriginAirportID / DestAirportID = `_id` | 100% |
| traffic_capacity | airlines | AIRLINE_ID = `_id` | 100% |
| db1c_market | db1c_ticket | ItinID | 100% both ways |
| flights route | traffic_capacity route | carrier + origin + dest + month | 99.99% (T-100 → On-Time 99.4%) |
| flights, traffic_capacity, db1c_market | each other (PS06) | directional airport pair | 6,589 routes are in all three sources; the 6,318 that also meet the DB1C sample floor carry 99.2% of flights |

## Why this model (storage and modelling choices)

- **Referenced, not embedded.**
  - Airlines and airports are small lookup tables shared by millions of fact documents, so the fact collections keep only the ID and `$lookup` joins the name when an output needs it.
  - Embedding the names would repeat them 1.8 to 63 million times.
  - Each source keeps its own grain, so counts reconcile to the source files one-to-one (`04_MongoDB/import_log.csv`).
- **One collection per source grain.**
  - Flights, T-100 rows and DB1C passengers measure different things.
  - PS03 and PS06 aggregate each source on its own first, then join the summaries, so no flight or passenger is double-counted.
- **Flags instead of deletions.**
  - Cleaning removed 0 rows. Problem values are flagged, so every analysis states its own eligibility filter and denominator.
- **Indexes are kept only with evidence.**
  - Each candidate index was tested with `explain()` before and after (`04_MongoDB/index_plans.csv`).
  - Example: the DB1C market route lookup went from 63.4 M to 46 k documents examined.
- **Two deployments.**
  - The full data (about 11 GB) runs on a local MongoDB.
  - The 14 small reconciled summary collections are loaded into MongoDB Atlas (`aero360_dashboard`) for the Atlas Charts dashboards (an overview plus one per problem statement), which stays within the free tier.
