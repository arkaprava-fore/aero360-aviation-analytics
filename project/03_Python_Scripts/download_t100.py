"""Download T-100 Domestic Segment (All Carriers), all fields, one ZIP per month.

Usage: python -I download_t100.py <out_dir> <year> <month> [<month> ...]
Replays the TranStats ASP.NET form (Geography=All, all fields ticked) for each month.
"""
import html, http.cookiejar, os, re, sys, urllib.parse, urllib.request

URL = "https://transtats.bts.gov/DL_SelectFields.aspx?QO_fu146_anzr=Nv4+Pn44vr45&gnoyr_VQ=GEE"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"

out_dir, year, months = sys.argv[1], sys.argv[2], sys.argv[3:]
os.makedirs(out_dir, exist_ok=True)
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
opener.addheaders = [("User-Agent", UA)]

def fields(page):
    data = {}
    for tag in re.findall(r"<input[^>]*>", page, re.I):
        name = re.search(r'name="([^"]+)"', tag)
        if not name:
            continue
        name = name.group(1)
        typ = (re.search(r'type="([^"]+)"', tag, re.I) or [None, ""])[1].lower()
        val = html.unescape((re.search(r'value="([^"]*)"', tag) or [None, ""])[1])
        if typ == "hidden":
            data[name] = val
        elif typ == "checkbox" and re.fullmatch(r"[A-Z_0-9]+", name):  # data-field checkboxes
            data[name] = "on"
    return data

for m in months:
    page = opener.open(URL).read().decode("utf-8", "replace")
    data = fields(page)
    data.update({"chkAllVars": "on", "cboGeography": "All", "cboYear": year,
                 "cboPeriod": m, "btnDownload": "Download"})
    resp = opener.open(URL, urllib.parse.urlencode(data).encode())
    body = resp.read()
    ctype = resp.headers.get("Content-Type", "")
    disp = resp.headers.get("Content-Disposition", "")
    if not body.startswith(b"PK"):
        print(f"month {m}: FAILED, got {ctype} {len(body)} bytes")
        continue
    orig = re.search(r"filename=([^;]+)", disp).group(1).strip('"') if "filename=" in disp else "download.zip"
    name = f"T100D_SEGMENT_ALL_CARRIER_{year}_{int(m):02d}__{orig}"
    path = os.path.join(out_dir, name)
    with open(path, "wb") as fh:
        fh.write(body)
    print(f"month {m}: {path} {len(body)} bytes ({len(data) - 7} fields)")
