"""Builds the Aero360 dashboard from the reconciled CSVs only (05_Queries/outputs).

Usage: python -I build_dashboard.py <project_root>
Output: 06_Dashboard/dashboard.html (open in any browser, works offline) and
        06_Dashboard/fallback_charts/0*_*.png (same charts as PNG, for slides and screenshots).
Style: one accent colour for the item that matters, greys for context, insight-style titles,
       units, population and denominator stated under every chart.
"""
import csv, os, sys, html
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

ROOT = sys.argv[1]
OUT = os.path.join(ROOT, "05_Queries", "outputs")
DASH = os.path.join(ROOT, "06_Dashboard")
PNG = os.path.join(DASH, "fallback_charts")
ACC, ACC2, GREY, LGREY, INK, MUTED = "#C8553D", "#E8A598", "#9AA3AD", "#D9DEE3", "#1F2933", "#616E7C"
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10, "axes.edgecolor": LGREY, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titlesize": 13, "axes.titleweight": "bold", "axes.titlecolor": INK, "axes.titlelocation": "left",
                     "figure.facecolor": "white", "savefig.facecolor": "white"})

def rd(name):
    return list(csv.DictReader(open(os.path.join(OUT, name), encoding="utf-8")))

def finish(fig, name, title, note):
    fig.suptitle(title, x=0.01, ha="left", fontsize=14, fontweight="bold", color=INK)
    fig.text(0.01, 0.01, note, fontsize=8.5, color=MUTED, ha="left", va="bottom")
    fig.tight_layout(rect=(0, 0.05, 1, 0.94)); fig.savefig(os.path.join(PNG, name), dpi=160); plt.close(fig)

def fmt(n):
    return f"{n:,.0f}"

cards = []

# ---------------- overview numbers
air = rd("PS01_airline.csv")
k_sched = sum(int(a["scheduled_flights"]) for a in air); k_canc = sum(int(a["cancelled"]) for a in air)
k_elig = sum(int(a["eligible_flights"]) for a in air); k_ot = sum(int(a["on_time_flights"]) for a in air)
mk = rd("PS05_markets.csv"); t4 = rd("PS04_routes.csv"); s6 = rd("PS06_route_scores.csv")
KPI = [("1.82 M", "flights scheduled", "On-Time, Apr-Jun 2026"),
       (f"{100 * k_ot / k_elig:.1f}%", "arrived on time", "< 15 min late, of flights that arrived"),
       (f"{100 * k_canc / k_sched:.2f}%", "cancelled", f"{fmt(k_canc)} flights"),
       ("209 M", "passengers on busy routes", f"T-100, {fmt(len(t4))} routes with ≥ 90 flights"),
       (f"{len(mk):,}", "fare markets analysed", "DB1C 40% ticket sample, 61.6 M fares"),
       (f"{len(s6):,}", "routes in all 3 sources", "used for the shared top 10")]
fig, axs = plt.subplots(1, 6, figsize=(16, 2.4))
for ax, (v, l, s) in zip(axs, KPI):
    ax.axis("off"); ax.add_patch(plt.Rectangle((0, 0), 1, 1, transform=ax.transAxes, color="#F4F5F7", zorder=0))
    ax.text(0.08, 0.62, v, fontsize=24, fontweight="bold", color=INK, transform=ax.transAxes)
    ax.text(0.08, 0.38, l, fontsize=10.5, color=INK, transform=ax.transAxes)
    ax.text(0.08, 0.16, s, fontsize=8, color=MUTED, transform=ax.transAxes)
finish(fig, "00_overview.png", "Aero360: US domestic aviation, Q2 2026 at a glance",
       "Sources: BTS On-Time Reporting, T-100 Domestic Segment (class F), DB1C Market 40% sample. Every number is reconciled MongoDB vs DuckDB.")

# ---------------- PS01
r1 = sorted(rd("PS01_airline_route.csv"), key=lambda r: float(r["on_time_pct"]))[:12][::-1]
fig, ax = plt.subplots(figsize=(11, 6))
col = [ACC if r["dest"] == "SFO" else GREY for r in r1]
ax.barh([f"{r['airline']}  {r['origin']}-{r['dest']}" for r in r1], [float(r["on_time_pct"]) for r in r1], color=col, height=0.65)
for i, r in enumerate(r1):
    ax.text(float(r["on_time_pct"]) + 0.8, i, f"{float(r['on_time_pct']):.0f}%  (n = {int(r['eligible_flights'])})", va="center", fontsize=9, color=INK)
ax.axvline(100 * k_ot / k_elig, color=INK, lw=1, ls="--"); ax.text(100 * k_ot / k_elig + 0.5, 11.6, f"all flights {100 * k_ot / k_elig:.1f}%", fontsize=8.5, color=INK)
ax.set_xlim(0, 100); ax.set_xlabel("On-time arrivals (%)"); ax.grid(axis="x", color="#EEF0F2"); ax.set_axisbelow(True)
ax.set_title("Accent = arrivals into San Francisco (SFO)", fontsize=10, fontweight="normal", color=MUTED)
finish(fig, "01_PS01_punctuality.png", "PS01  11 of the 12 least punctual routes fly into SFO; the worst has 1 in 4 on time",
       "12 lowest airline-routes. On time = arrived < 15 min late. Denominator = flights that arrived. Routes with >= 200 such flights in Q2 (3,048 routes, 67.5% of flights).")
cards.append(("01_PS01_punctuality.png", "PS01 Airline punctuality (Michellepreet Kaur)",
              "Southwest's SFO arrivals are the worst routes in the country: LAS-SFO 24% on time, DEN-SFO 26%, BUR-SFO 28%, against 77.6% for all flights. LAS-SFO fell from 38% in April to 9% in June.",
              "Start the punctuality plan with Southwest's SFO arrivals: add schedule buffer into SFO and review the evening rotation. Spirit (NK) is the weakest airline overall at 65.4%."))

# ---------------- PS02
cells = rd("PS02_airport_hour.csv")
peak = {}
for r in cells:
    peak[r["airport"]] = max(peak.get(r["airport"], 0), float(r["median_taxi_out_min"]))
top = sorted(peak, key=lambda a: -peak[a])[:12]; hours = list(range(6, 23))
g = [[float("nan")] * len(hours) for _ in top]
for r in cells:
    if r["airport"] in top and int(r["dep_hour"]) in hours:
        g[top.index(r["airport"])][hours.index(int(r["dep_hour"]))] = float(r["median_taxi_out_min"])
fig, ax = plt.subplots(figsize=(13, 6))
cm = LinearSegmentedColormap.from_list("acc", ["#F4F5F7", "#F0C9BF", ACC, "#7A2E20"])
im = ax.imshow(g, aspect="auto", cmap=cm, vmin=12, vmax=37)
ax.set_xticks(range(len(hours)), [f"{h:02d}" for h in hours]); ax.set_yticks(range(len(top)), top)
for i in range(len(top)):
    for j in range(len(hours)):
        if g[i][j] == g[i][j]:
            ax.text(j, i, f"{g[i][j]:.0f}", ha="center", va="center", fontsize=8, color="white" if g[i][j] >= 27 else INK)
ax.spines[:].set_visible(False); ax.tick_params(length=0); ax.set_xlabel("Scheduled departure hour (local)")
cb = fig.colorbar(im, ax=ax, shrink=0.8); cb.outline.set_visible(False); cb.set_label("Median taxi-out (min)")
finish(fig, "02_PS02_congestion.png", "PS02  JFK evenings are the worst bottleneck: half of departures taxi 30-37 minutes",
       "Median taxi-out of departed flights, by airport and scheduled hour. 12 airports with the highest peak hour; cells with >= 100 flights. Airports with >= 5,000 departures.")
cards.append(("02_PS02_congestion.png", "PS02 Airport congestion (Dhruv Singh)",
              "At JFK, flights leaving between 17:00 and 21:00 wait a median 30-37 minutes to take off, the worst of 1,218 airport-hours. Chicago O'Hare 16:00-18:00 follows at 29 minutes, with 32 minutes of average departure delay.",
              "Investigate JFK 17:00-21:00 first (runway sequencing, de-peaking the evening bank), then ORD 16:00-18:00."))

# ---------------- PS03
b3 = rd("PS03_load_factor_bands.csv")
fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5))
lab = [b["load_factor_band"] for b in b3]
for ax, k, c, t in ((a1, "cancellation_rate", GREY, "Cancelled (% of scheduled)"), (a2, "diversion_rate", ACC, "Diverted (% of flights that departed)")):
    v = [100 * float(b[k]) for b in b3]
    ax.bar(lab, v, color=c, width=0.6)
    for i, x in enumerate(v):
        ax.text(i, x, f"{x:.2f}%", ha="center", va="bottom", fontsize=9, color=INK)
    ax.set_title(t, fontsize=11); ax.set_xlabel("How full the flights were (T-100 load factor)"); ax.set_ylim(0, max(v) * 1.25)
    ax.set_yticks([]); ax.spines["left"].set_visible(False)
finish(fig, "03_PS03_disruption.png", "PS03  Fuller flights are not cancelled more, but diversions more than double",
       "13,300 airline-route-months with >= 50 scheduled flights, On-Time joined to T-100 class F. Association, not cause. Spearman rho (load factor vs cancellation) = 0.004.")
cards.append(("03_PS03_disruption.png", "PS03 Schedule pressure and disruption (Bikash Kumar)",
              "Cancellations stay at about 1.2% whether flights are 65% or 95% full, so busy schedules are not what causes cancellations. Diversions rise from 0.19% to 0.45% on the fullest flights, and carrier and air-traffic delays make up a bigger share of the minutes.",
              "Target spare aircraft and buffers at the specific full routes with cancellation spikes, for example PSA (OH) DFW-PNS in June, 18% cancelled at 90% full, rather than cutting busy schedules in general."))

# ---------------- PS04
hi = sorted([r for r in t4 if r["flag"] == "sustained_high"], key=lambda r: -int(r["departures_performed"]))[:12][::-1]
fig, ax = plt.subplots(figsize=(11, 6))
for i, r in enumerate(hi):
    m = [100 * float(r[k]) for k in ("lf_apr", "lf_may", "lf_jun")]
    ax.plot([min(m), max(m)], [i, i], color=LGREY, lw=3, zorder=1)
    ax.scatter(m, [i] * 3, color=[ACC2, ACC2, ACC], s=[30, 30, 55], zorder=2)
    ax.text(101, i, f"{fmt(int(r['departures_performed']))} flights", va="center", fontsize=8.5, color=MUTED)
ax.set_yticks(range(len(hi)), [f"{r['origin']}-{r['dest']}" for r in hi]); ax.set_xlim(80, 108)
ax.axvline(85, color=INK, lw=1, ls="--"); ax.text(85.2, len(hi) - 0.4, "85% = full", fontsize=8.5)
ax.set_xlabel("Seats filled each month (%): light dots Apr and May, dark dot June"); ax.grid(axis="x", color="#EEF0F2")
finish(fig, "04_PS04_capacity.png", "PS04  444 routes were over 85% full every month; the biggest need more seats",
       "T-100 class F, all airlines combined. Load factor = passengers / seats. Routes with >= 90 flights in Q2 (5,205 routes, 95% of passengers). The 12 busiest of the 444 are shown.")
cards.append(("04_PS04_capacity.png", "PS04 Seat capacity (Tushar Raj)",
              "444 routes were more than 85% full in April, May and June, led by LAX-JFK (91%, 2,517 flights), LAX-ORD and JFK-SFO, and most got fuller in June. At the other end, 410 routes stayed below 60% full every month, mostly small island and commuter routes.",
              "Add seats (larger aircraft or extra frequencies) on the busiest always-full routes before the summer peak, and review capacity on routes that stay under 60% full."))

# ---------------- PS05
bands = [(0, 0.5, "< 50%"), (0.5, 0.7, "50-70%"), (0.7, 0.9, "70-90%"), (0.9, 1.01, "90%+")]
fpm, nmk = [], []
for lo, h, _ in bands:
    gsel = [m for m in mk if lo <= float(m["top_carrier_share"]) < h and float(m["nonstop_miles"] or 0) > 0]
    w = sum(int(m["fare_eligible_pax"]) for m in gsel)
    fpm.append(100 * sum(float(m["mean_fare"]) / float(m["nonstop_miles"]) * int(m["fare_eligible_pax"]) for m in gsel) / w); nmk.append(len(gsel))
sl = rd("PS05_shortlist.csv")[:10][::-1]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 5.5), gridspec_kw={"width_ratios": [1, 1.3]})
a1.bar([b[2] for b in bands], fpm, color=[GREY, GREY, ACC2, ACC], width=0.6)
for i, (v, n) in enumerate(zip(fpm, nmk)):
    a1.text(i, v, f"{v:.1f}¢\n{n:,} markets", ha="center", va="bottom", fontsize=9)
a1.set_title("Fare per mile by the largest airline's share", fontsize=11); a1.set_xlabel("Share of passengers carried by the largest airline")
a1.set_yticks([]); a1.spines["left"].set_visible(False); a1.set_ylim(0, max(fpm) * 1.3)
a2.barh([f"{m['origin']}-{m['dest']}  ({m['top_carrier']} {100 * float(m['top_carrier_share']):.0f}%)" for m in sl], [float(m["mean_fare"]) for m in sl], color=ACC, height=0.6)
for i, m in enumerate(sl):
    a2.text(float(m["mean_fare"]) + 5, i, f"${float(m['mean_fare']):.0f}  n = {int(m['fare_eligible_pax']):,}", va="center", fontsize=8.5)
a2.set_title("Biggest markets with one dominant airline AND a high fare", fontsize=11); a2.set_xlabel("Average one-way fare (USD)"); a2.set_xlim(0, 700)
finish(fig, "05_PS05_fares.png", f"PS05  Where one airline dominates, passengers pay {fpm[3] / fpm[0] - 1:.0%} more per mile",
       "DB1C Market 40% sample, Q2 2026. 25,677 origin-destination markets with >= 100 paid fares. Fare per mile is weighted by passengers. Dominant = one airline >= 70%; high fare = top quarter for its distance.")
cards.append(("05_PS05_fares.png", "PS05 Fares and competition (Arkaprava Dey)",
              f"In markets where one airline carries 90% or more of passengers, fares are {fpm[3]:.1f} cents a mile against {fpm[0]:.1f} cents where no airline has half: {fpm[3] / fpm[0] - 1:.0%} more. The biggest dominated, high-fare markets are Newark-San Francisco (United 87%, $545), Newark-Los Angeles (United 81%) and Washington Dulles-San Francisco (United 96%).",
              "Pricing team: these are the markets where a rival entry or a fare review has the most room. Start with the Newark and Dulles transcontinental markets and Minneapolis-LaGuardia (Delta 94%)."))

# ---------------- PS06a: top 10
t10 = rd("PS06_top10.csv")[::-1]
fig, ax = plt.subplots(figsize=(13, 6))
ax.barh([f"{r['rank']}.  {r['origin']}-{r['dest']}" for r in t10], [float(r["score"]) for r in t10],
        color=[ACC if r["action"] == "reliability fix" else ACC2 for r in t10], height=0.62)
for i, r in enumerate(t10):
    ax.text(float(r["score"]) + 0.005, i, f"{r['action'].upper()}   ·   {100 * float(r['load_factor']):.0f}% full  ·  {100 * float(r['on_time_rate']):.0f}% on time  ·  "
            f"top airline {100 * float(r['top_share']):.0f}%   (n = {int(r['flights'])} flights / {int(r['db1c_nonstop_n']):,} fares)", va="center", fontsize=8.5)
ax.set_xlim(0, 1.75); ax.set_xticks([0, 0.25, 0.5, 0.75, 1]); ax.set_xlabel("Priority score (0-1): average of the route's rank on how full, how late, how dominated")
ax.set_title("Dark = reliability fix first; light = add seats first", fontsize=10, fontweight="normal", color=MUTED)
finish(fig, "06_PS06_top10.png", "PS06  Top 10 routes for joint action: full, late, and served by one airline",
       f"{len(s6):,} nonstop routes found in all three sources (On-Time >= 200 flights, T-100 >= 90 flights, DB1C >= 100 fares). Equal weights. Action = the factor on which the route ranks worst.")
cards.append(("06_PS06_top10.png", "PS06 Shared decision: top 10 routes (all five members, led by Arkaprava Dey)",
              "Every top-10 route is over 88% full, arrives on time only 56-67% of the time, and is flown by essentially one airline. Denver-Oakland ranks first: 91% full, 56% on time.",
              "Leadership: fix reliability first on DEN-OAK, DFW-RNO, MDW-LAX, DFW-FAT, HOU-LAX and DFW-ORF; add seats on DFW-SMF, LAX-HOU, CLT-SEA and DFW-ELP. Because one airline flies each route, that airline can act alone."))

# ---------------- PS06b: sensitivity
sv = rd("PS06_sensitivity.csv")
nm = {"load_factor weight 0.5": "Double weight on 'how full'", "unreliability weight 0.5": "Double weight on 'how late'",
      "top_share weight 0.5": "Double weight on 'how dominated'", "drop load_factor": "Leave out 'how full'",
      "drop unreliability": "Leave out 'how late'", "drop top_share": "Leave out 'how dominated'"}
fig, ax = plt.subplots(figsize=(11, 4.6))
ax.barh([nm[s["scheme"]] for s in sv][::-1], [int(s["top10_overlap_with_base"]) for s in sv][::-1],
        color=[GREY if s["scheme"].startswith("drop") else ACC for s in sv][::-1], height=0.6)
for i, s in enumerate(sv[::-1]):
    ax.text(int(s["top10_overlap_with_base"]) + 0.15, i, f"{s['top10_overlap_with_base']} of 10", va="center", fontsize=9)
ax.set_xlim(0, 11.5); ax.set_xlabel("Routes still in the top 10"); ax.set_xticks(range(0, 11, 2))
finish(fig, "07_PS06_sensitivity.png", "PS06  The top 10 holds when the weights change: 8 to 10 routes stay",
       "Accent = re-weighting (0.5 / 0.25 / 0.25). Grey = removing a factor completely, which changes the question being asked (e.g. without 'how full' the list becomes SFO's late short-haul routes).")

# ---------------- HTML dashboard
def card(img, h, ins, rec):
    return f"""<section class="card"><h2>{html.escape(h)}</h2><img src="fallback_charts/{img}" alt="{html.escape(h)}">
<div class="txt"><p><b>Key insight.</b> {html.escape(ins)}</p><p class="rec"><b>Recommendation.</b> {html.escape(rec)}</p></div></section>"""

kpi = "".join(f'<div class="kpi"><div class="v">{v}</div><div class="l">{l}</div><div class="s">{s}</div></div>' for v, l, s in KPI)
page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Aero360 dashboard: US domestic aviation, Q2 2026</title>
<style>
:root {{ --ink:{INK}; --muted:{MUTED}; --acc:{ACC}; --line:#E4E7EB; --bg:#F7F8FA; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; font-family:"Segoe UI", system-ui, -apple-system, Roboto, sans-serif; color:var(--ink); background:var(--bg); }}
header {{ padding:28px 40px 8px; }}
header h1 {{ margin:0; font-size:28px; letter-spacing:-0.3px; }}
header p {{ margin:6px 0 0; color:var(--muted); }}
.kpis {{ display:grid; grid-template-columns:repeat(6, 1fr); gap:14px; padding:18px 40px; }}
.kpi {{ background:#fff; border:1px solid var(--line); border-radius:12px; padding:16px 18px; }}
.kpi .v {{ font-size:28px; font-weight:700; }} .kpi .l {{ font-size:14px; margin-top:2px; }} .kpi .s {{ font-size:11.5px; color:var(--muted); margin-top:6px; }}
.kpi:nth-child(2) .v {{ color:var(--acc); }}
main {{ display:grid; grid-template-columns:1fr 1fr; gap:20px; padding:8px 40px 40px; }}
.card {{ background:#fff; border:1px solid var(--line); border-radius:14px; padding:18px 20px; }}
.card.wide {{ grid-column:1 / -1; }}
.card h2 {{ margin:0 0 10px; font-size:13px; text-transform:uppercase; letter-spacing:0.8px; color:var(--muted); }}
.card img {{ width:100%; height:auto; display:block; }}
.txt p {{ margin:10px 0 0; line-height:1.5; font-size:14px; }}
.txt .rec {{ border-left:3px solid var(--acc); padding-left:10px; }}
footer {{ padding:0 40px 30px; color:var(--muted); font-size:12px; line-height:1.6; }}
@media (max-width:1100px) {{ .kpis {{ grid-template-columns:repeat(3,1fr); }} main {{ grid-template-columns:1fr; }} }}
</style></head><body>
<header><h1>Aero360 · US domestic aviation, Q2 2026</h1>
<p>Five questions for five decision-makers, plus one shared decision. April to June 2026, BTS public data, MongoDB pipelines, each result checked against an independent recomputation.</p></header>
<div class="kpis">{kpi}</div>
<main>
{card(*cards[0])}{card(*cards[1])}{card(*cards[2])}{card(*cards[3])}
<section class="card wide"><h2>{html.escape(cards[4][1])}</h2><img src="fallback_charts/{cards[4][0]}" alt="PS05"><div class="txt"><p><b>Key insight.</b> {html.escape(cards[4][2])}</p><p class="rec"><b>Recommendation.</b> {html.escape(cards[4][3])}</p></div></section>
<section class="card wide"><h2>{html.escape(cards[5][1])}</h2><img src="fallback_charts/{cards[5][0]}" alt="PS06 top 10">
<img src="fallback_charts/07_PS06_sensitivity.png" alt="PS06 sensitivity" style="max-width:820px;margin-top:10px">
<div class="txt"><p><b>Key insight.</b> {html.escape(cards[5][2])}</p><p class="rec"><b>Recommendation.</b> {html.escape(cards[5][3])}</p></div></section>
</main>
<footer>Sources: BTS On-Time Reporting Carrier Performance; BTS T-100 Domestic Segment (all carriers, service class F); BTS DB1C Market (40% ticket sample); BTS and OurAirports lookups.
Definitions and thresholds: 07_Documentation/metric_specification.md. Reconciliation files: 05_Queries/outputs/PS0x_reconciliation.csv. Findings are descriptive or associative, not causal.</footer>
</body></html>"""
import base64, re  # embed the PNGs so dashboard.html is one self-contained file
page = re.sub(r'src="fallback_charts/([^"]+)"', lambda m: 'src="data:image/png;base64,' +
              base64.b64encode(open(os.path.join(PNG, m.group(1)), "rb").read()).decode() + '"', page)
open(os.path.join(DASH, "dashboard.html"), "w", encoding="utf-8").write(page)
print("dashboard built")
