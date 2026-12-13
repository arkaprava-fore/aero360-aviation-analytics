"""Build download_manifest.csv for the Q2 2026 raw data (Phase 1 acquisition QA).

Usage: python -I build_manifest.py <data_root> <manifest_out.csv>
Read-only over raw files: computes size, SHA-256, ZIP integrity, HTML-error check,
header, row count and the year/month values actually present. Streams; never loads a file whole.
"""
import csv, datetime, hashlib, io, os, sys, zipfile

csv.field_size_limit(10**9)
ROOT, OUT = sys.argv[1], sys.argv[2]
RAW = os.path.join(ROOT, "Raw")
BLOB = "https://ostrapeispubdownloadprod.blob.core.windows.net/ostrapeis-pub-download-prod/ond40/products/db1c_public/"
PREZIP = "https://transtats.bts.gov/PREZIP/"
T100 = "https://transtats.bts.gov/DL_SelectFields.aspx?QO_fu146_anzr=Nv4+Pn44vr45&gnoyr_VQ=GEE (form POST: Geography=All, Year=2026, Period=<month>, all fields)"

DB1C_STAMP = {4: "15JUL2026", 5: "20AUG2026", 6: "16SEP2026"}
ONTIME_CSV = {4: "On_Time_Reporting_2026_4.csv", 5: "On_Time_Reporting_2026_5.csv", 6: "On_Time_Reporting_C2026_6.csv"}

entries = []  # (source, month, url, path, member_spec, downloaded_by)
for m in (4, 5, 6):
    oz = f"On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2026_{m}.zip"
    entries.append(("On-Time Performance (extracted CSV)", m, PREZIP + oz, f"On_Time/{ONTIME_CSV[m]}", None, "user"))
MONTH_NAME = {4: "April", 5: "May", 6: "June"}
local = lambda kind, m, ext: f"DB1C/DB1C_{kind}_2026-{m:02d}_{MONTH_NAME[m]}__BTS_released_{DB1C_STAMP[m]}.{ext}"  # renamed locally
for m in (4, 5, 6):
    n = f"DB1C.MARKET.2026{m:02d}.{DB1C_STAMP[m]}"
    entries.append(("DB1C Market (extracted CSV)", m, BLOB + n + ".zip", local("MARKET", m, "csv"), None, "user"))
for m in (4, 5, 6):
    n = f"DB1C.TICKET.2026{m:02d}.{DB1C_STAMP[m]}"
    entries.append(("DB1C Ticket (original ZIP)", m, BLOB + n + ".zip", local("TICKET", m, "zip"), [n + ".csv.zip", n + ".csv"], "Claude"))
for f in sorted(os.listdir(os.path.join(RAW, "T-100"))):
    if f.endswith(".zip"):
        m = int(f.split("_")[5])
        entries.append(("T-100 Domestic Segment (All Carriers)", m, T100, f"T-100/{f}", ["T_T100D_SEGMENT_ALL_CARRIER.csv"], "Claude"))
entries.append(("BTS AirlineID lookup (L_AIRLINE_ID)", "", "https://transtats.bts.gov/Download_Lookup.asp?Y11x72=Y_NVeYVaR_VQ", "Airline_Master/L_AIRLINE_ID.csv", None, "user"))
entries.append(("BTS AirportID lookup (L_AIRPORT_ID)", "", "https://transtats.bts.gov/Download_Lookup.asp?Y11x72=Y_NVecbeg_VQ", "Airport_Master/L_AIRPORT_ID.csv", None, "user"))
entries.append(("OurAirports airports.csv (current snapshot)", "", "https://davidmegginson.github.io/ourairports-data/airports.csv", "Airport_Master/airports.csv", None, "Claude"))

YEAR_COLS = ("Year", "RpYear", "YEAR", "Rp_Year")
MONTH_COLS = ("Month", "RpMonth", "MONTH", "Rp_Month")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 24), b""):
            h.update(chunk)
    return h.hexdigest()


def open_member(path, spec):
    """Return a text stream for the CSV inside (possibly nested) ZIP."""
    z = zipfile.ZipFile(path)
    f = z.open(spec[0])
    for inner in spec[1:]:
        f = zipfile.ZipFile(f).open(inner)
    return io.TextIOWrapper(f, encoding="latin-1", newline="")


def profile(stream):
    r = csv.reader(stream)
    header = next(r)
    header = [h.strip() for h in header if h.strip() != ""] if header and header[-1] == "" else [h.strip() for h in header]
    yi = next((header.index(c) for c in YEAR_COLS if c in header), None)
    mi = next((header.index(c) for c in MONTH_COLS if c in header), None)
    di = header.index("FlightDate") if "FlightDate" in header else None
    ym, dmin, dmax, rows = {}, None, None, 0
    for row in r:
        if not row:
            continue
        rows += 1
        if yi is not None and mi is not None and len(row) > max(yi, mi):
            k = f"{row[yi]}-{int(row[mi]):02d}" if row[mi].strip().isdigit() else f"{row[yi]}-{row[mi]}"
            ym[k] = ym.get(k, 0) + 1
        if di is not None and len(row) > di:
            d = row[di]
            dmin = d if dmin is None or d < dmin else dmin
            dmax = d if dmax is None or d > dmax else dmax
    return header, rows, ym, dmin, dmax


cols = ["source", "month", "url", "downloaded_by", "file_timestamp", "path", "bytes", "sha256",
        "is_html_error_page", "archive_status", "data_member", "header_columns", "header_sample",
        "row_count", "year_month_values", "flight_date_min", "flight_date_max", "month_check", "errors"]
with open(OUT, "w", newline="", encoding="utf-8") as out:
    w = csv.DictWriter(out, cols)
    w.writeheader()
    for source, month, url, rel, spec, by in entries:
        path = os.path.join(RAW, *rel.split("/"))
        rec = {"source": source, "month": month, "url": url, "downloaded_by": by, "path": path, "errors": ""}
        print("profiling", rel, flush=True)
        try:
            st = os.stat(path)
            rec["bytes"] = st.st_size
            rec["file_timestamp"] = datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")
            with open(path, "rb") as fh:
                head = fh.read(512).lstrip().lower()
            rec["is_html_error_page"] = head.startswith((b"<!doctype", b"<html", b"<?xml"))
            rec["sha256"] = sha256(path)
            if spec:
                bad = zipfile.ZipFile(path).testzip()
                rec["archive_status"] = "ZIP OK (CRC verified), not extracted" if bad is None else f"ZIP CORRUPT at {bad}"
                rec["data_member"] = " > ".join(spec)
                stream = open_member(path, spec)
            else:
                rec["archive_status"] = "plain CSV"
                stream = open(path, encoding="latin-1", newline="")
            with stream:
                header, rows, ym, dmin, dmax = profile(stream)
            rec["header_columns"] = len(header)
            rec["header_sample"] = "|".join(header[:8])
            rec["row_count"] = rows
            rec["year_month_values"] = "; ".join(f"{k}:{v}" for k, v in sorted(ym.items()))
            rec["flight_date_min"], rec["flight_date_max"] = dmin or "", dmax or ""
            if month:
                want = f"2026-{month:02d}"
                rec["month_check"] = "PASS" if list(ym) == [want] else ("NO MONTH COLUMN" if not ym else f"FAIL (expected only {want})")
            else:
                rec["month_check"] = "n/a (reference)"
        except Exception as e:  # record and continue
            rec["errors"] = f"{type(e).__name__}: {e}"
        w.writerow(rec)
        out.flush()
print("wrote", OUT)
