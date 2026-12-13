"""PS01 Airline punctuality (owner: Michellepreet Kaur; stakeholder: airline operations head).

Decision: which airline-routes get a punctuality improvement plan first.
Usage: python -I PS01_airline_punctuality.py <project_root>

Definitions (07_Documentation/metric_specification.md):
  on-time % = flights with ArrDelay < 15  /  flights with flag_arrival_eligible = 1
  eligible  = not cancelled, not diverted, ArrDelay present (flag set during cleaning)
  minimum   = >= 200 arrival-eligible (user decision 13 Dec 2026; 300 kept as robustness check) flights per airline-route over Q2 (Apr-Jun 2026)
Outputs (05_Queries/outputs):
  PS01_airline_route.csv   every eligible airline-route, ranked worst first
  PS01_airline_route_monthly.csv  monthly split for the same airline-routes
  PS01_airline.csv         airline totals incl. cancellations/diversions for context
  PS01_pipeline_*.json     the exact MongoDB pipelines (paste into Compass / mongosh)
"""
import csv, json, os, sys
import pymongo

ROOT = sys.argv[1]
OUT = os.path.join(ROOT, "05_Queries", "outputs")
os.makedirs(OUT, exist_ok=True)
db = pymongo.MongoClient("mongodb://127.0.0.1:27018")["aviation_q2_2026"]
MIN_FLIGHTS = 200

def by_route(extra_key=None):
    key = {"airline": "$Reporting_Airline", "airline_id": "$DOT_ID_Reporting_Airline",
           "origin_id": "$OriginAirportID", "dest_id": "$DestAirportID", "origin": "$Origin", "dest": "$Dest"}
    if extra_key:
        key["month"] = "$Month"
    return key

ROUTE_PIPELINE = [
    {"$match": {"flag_arrival_eligible": 1}},
    {"$group": {"_id": by_route(),
                "eligible_flights": {"$sum": 1},
                "on_time_flights": {"$sum": {"$cond": [{"$lt": ["$ArrDelay", 15]}, 1, 0]}},
                "mean_arr_delay_min": {"$avg": "$ArrDelay"}}},
    {"$match": {"eligible_flights": {"$gte": MIN_FLIGHTS}}},
    {"$addFields": {"on_time_pct": {"$round": [{"$multiply": [100, {"$divide": ["$on_time_flights", "$eligible_flights"]}]}, 2]},
                    "late_flights": {"$subtract": ["$eligible_flights", "$on_time_flights"]},
                    "mean_arr_delay_min": {"$round": ["$mean_arr_delay_min", 2]}}},
    {"$lookup": {"from": "airlines", "localField": "_id.airline_id", "foreignField": "_id", "as": "al"}},
    {"$project": {"_id": 0, "airline": "$_id.airline", "airline_name": {"$first": "$al.airline_name"},
                  "origin": "$_id.origin", "dest": "$_id.dest", "origin_id": "$_id.origin_id", "dest_id": "$_id.dest_id",
                  "eligible_flights": 1, "on_time_flights": 1, "late_flights": 1, "on_time_pct": 1, "mean_arr_delay_min": 1}},
    {"$sort": {"on_time_pct": 1, "eligible_flights": -1}},
]

MONTHLY_PIPELINE = [
    {"$match": {"flag_arrival_eligible": 1}},
    {"$group": {"_id": by_route(True), "eligible_flights": {"$sum": 1},
                "on_time_flights": {"$sum": {"$cond": [{"$lt": ["$ArrDelay", 15]}, 1, 0]}},
                "mean_arr_delay_min": {"$avg": "$ArrDelay"}}},
    {"$project": {"_id": 0, "airline": "$_id.airline", "origin": "$_id.origin", "dest": "$_id.dest", "month": "$_id.month",
                  "eligible_flights": 1, "on_time_flights": 1,
                  "on_time_pct": {"$round": [{"$multiply": [100, {"$divide": ["$on_time_flights", "$eligible_flights"]}]}, 2]},
                  "mean_arr_delay_min": {"$round": ["$mean_arr_delay_min", 2]}}},
    {"$sort": {"airline": 1, "origin": 1, "dest": 1, "month": 1}},
]

AIRLINE_PIPELINE = [
    {"$group": {"_id": {"airline": "$Reporting_Airline", "airline_id": "$DOT_ID_Reporting_Airline"},
                "scheduled_flights": {"$sum": 1},
                "cancelled": {"$sum": "$Cancelled"}, "diverted": {"$sum": "$Diverted"},
                "eligible_flights": {"$sum": "$flag_arrival_eligible"},
                "on_time_flights": {"$sum": {"$cond": [{"$and": [{"$eq": ["$flag_arrival_eligible", 1]}, {"$lt": ["$ArrDelay", 15]}]}, 1, 0]}},
                "sum_arr_delay": {"$sum": {"$cond": [{"$eq": ["$flag_arrival_eligible", 1]}, "$ArrDelay", 0]}}}},
    {"$lookup": {"from": "airlines", "localField": "_id.airline_id", "foreignField": "_id", "as": "al"}},
    {"$project": {"_id": 0, "airline": "$_id.airline", "airline_name": {"$first": "$al.airline_name"},
                  "scheduled_flights": 1, "cancelled": 1, "diverted": 1, "eligible_flights": 1, "on_time_flights": 1,
                  "on_time_pct": {"$round": [{"$multiply": [100, {"$divide": ["$on_time_flights", "$eligible_flights"]}]}, 2]},
                  "mean_arr_delay_min": {"$round": [{"$divide": ["$sum_arr_delay", "$eligible_flights"]}, 2]},
                  "cancel_rate_pct": {"$round": [{"$multiply": [100, {"$divide": ["$cancelled", "$scheduled_flights"]}]}, 2]}}},
    {"$sort": {"on_time_pct": 1}},
]

def run(name, pipeline, cols):
    with open(os.path.join(OUT, f"PS01_pipeline_{name}.json"), "w", encoding="utf-8") as f:
        json.dump(pipeline, f, indent=2)
    rows = list(db.flights.aggregate(pipeline, allowDiskUse=True))
    with open(os.path.join(OUT, f"PS01_{name}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rows)
    print(name, len(rows), "rows")
    return rows

routes = run("airline_route", ROUTE_PIPELINE, ["airline", "airline_name", "origin", "dest", "origin_id", "dest_id",
                                               "eligible_flights", "on_time_flights", "late_flights", "on_time_pct", "mean_arr_delay_min"])
monthly = run("airline_route_monthly", MONTHLY_PIPELINE, ["airline", "origin", "dest", "month", "eligible_flights",
                                                          "on_time_flights", "on_time_pct", "mean_arr_delay_min"])
keep = {(r["airline"], r["origin"], r["dest"]) for r in routes}
monthly = [r for r in monthly if (r["airline"], r["origin"], r["dest"]) in keep]
with open(os.path.join(OUT, "PS01_airline_route_monthly.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, monthly[0].keys()); w.writeheader(); w.writerows(monthly)
run("airline", AIRLINE_PIPELINE, ["airline", "airline_name", "scheduled_flights", "cancelled", "diverted", "eligible_flights",
                                  "on_time_flights", "on_time_pct", "mean_arr_delay_min", "cancel_rate_pct"])
