"""Phase 3, step 1: import the cleaned Q2 2026 tables into local MongoDB (db aviation_q2_2026).

Usage: python -I p3_import.py <project_root> [collection ...]
Needs a running mongod on 127.0.0.1:27018 (see 04_MongoDB/start_mongodb.ps1; data lives on D:).

- One collection per cleaned table; every column and flag_* column is kept.
- Null/NaN fields are omitted from the document (sparse documents, the MongoDB norm).
- _id is the verified-unique natural key where one exists (DB1C Market: MktID, Ticket: ItinID),
  so lineage is the BTS identifier itself and no extra index is needed. Flights and T-100
  carry source_file + source_row (row number in the cleaned file) for lineage.
- Each collection is dropped and reloaded, so the script is idempotent.
- Imported counts are compared with the cleaned Parquet counts in 04_MongoDB/import_log.csv.
"""
import csv, datetime, math, os, shutil, sys, time
import pyarrow.parquet as pq
import pymongo

ROOT = sys.argv[1]
CL = os.path.join(ROOT, "02_Cleaned_Data")
LOG = os.path.join(ROOT, "04_MongoDB", "import_log.csv")
DB = pymongo.MongoClient("mongodb://127.0.0.1:27018", serverSelectionTimeoutMS=20000)["aviation_q2_2026"]
MIN_FREE_GB = 2.0

PLAN = {
    "flights": ([f"flights/flights_2026_{m}.parquet" for m in ("04", "05", "06")], None),
    "traffic_capacity": ([f"traffic_capacity/t100_segment_2026_{m}.parquet" for m in ("04", "05", "06")], None),
    "airlines": (["airlines/airlines.parquet"], "airline_id"),
    "airports": (["airports/airports.parquet"], "airport_id"),
    "db1c_ticket": ([f"db1c_ticket/db1c_ticket_2026_{m}.parquet" for m in ("04", "05", "06")], "ItinID"),
    "db1c_market": ([f"db1c_market/db1c_market_2026_{m}.parquet" for m in ("04", "05", "06")], "MktID"),
}
LINEAGE = {"flights", "traffic_capacity"}

def clean(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if isinstance(v, datetime.date) and not isinstance(v, datetime.datetime):
        return datetime.datetime(v.year, v.month, v.day)
    return v

def load(name, files, id_field):
    DB[name].drop()
    col = DB[name]
    rows = []
    for rel in files:
        path = os.path.join(CL, *rel.split("/"))
        expected = pq.ParquetFile(path).metadata.num_rows
        t0, n = time.time(), 0
        for batch in pq.ParquetFile(path).iter_batches(batch_size=20000):
            if shutil.disk_usage(ROOT).free / 1e9 < MIN_FREE_GB:
                raise SystemExit(f"stopped: less than {MIN_FREE_GB} GB free on the drive")
            docs = []
            for r in batch.to_pylist():
                d = {k: cv for k, v in r.items() if (cv := clean(v)) is not None}
                if id_field:
                    d["_id"] = d.pop(id_field)
                if name in LINEAGE:
                    d["source_file"], d["source_row"] = os.path.basename(path), n + len(docs) + 1
                docs.append(d)
            col.insert_many(docs, ordered=False)
            n += len(docs)
        month = rel.rsplit("_", 1)[-1][:2] if "2026" in rel else ""
        got = col.count_documents({"source_file": os.path.basename(path)}) if name in LINEAGE else None
        rows.append(dict(collection=name, month=month, source=rel, parquet_rows=expected, inserted=n,
                         counted_in_mongo=got if got is not None else "", match=(n == expected and (got is None or got == n)),
                         seconds=round(time.time() - t0), imported_at=datetime.datetime.now().isoformat(timespec="seconds")))
        print(rows[-1], flush=True)
    total = col.estimated_document_count()
    exact = col.count_documents({})
    rows.append(dict(collection=name, month="all", source="collection total", parquet_rows=sum(r["parquet_rows"] for r in rows),
                     inserted=sum(r["inserted"] for r in rows), counted_in_mongo=exact,
                     match=exact == sum(r["parquet_rows"] for r in rows), seconds="", imported_at=f"estimated={total}"))
    print(rows[-1], flush=True)
    return rows

wanted = sys.argv[2:] or list(PLAN)
log = list(csv.DictReader(open(LOG, encoding="utf-8"))) if os.path.exists(LOG) else []
for name in wanted:
    files, id_field = PLAN[name]
    log = [r for r in log if r["collection"] != name] + load(name, files, id_field)
    with open(LOG, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, log[0].keys()); w.writeheader(); w.writerows(log)
print("done")
