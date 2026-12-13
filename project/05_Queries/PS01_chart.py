"""PS01 chart, drawn only from the reconciled MongoDB outputs.

Usage: python -I PS01_chart.py <project_root>
Writes 06_Dashboard/fallback_charts/PS01_punctuality.png (dashboard fallback screenshot).
"""
import csv, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = sys.argv[1]
OUT = os.path.join(ROOT, "05_Queries", "outputs")
PNG = os.path.join(ROOT, "06_Dashboard", "fallback_charts")
os.makedirs(PNG, exist_ok=True)
al = list(csv.DictReader(open(os.path.join(OUT, "PS01_airline.csv"), encoding="utf-8")))
rt = list(csv.DictReader(open(os.path.join(OUT, "PS01_airline_route.csv"), encoding="utf-8")))[:15]
overall = 100 * sum(int(r["on_time_flights"]) for r in al) / sum(int(r["eligible_flights"]) for r in al)

fig, (a, b) = plt.subplots(1, 2, figsize=(15, 7), gridspec_kw={"width_ratios": [1, 1.25]})
al = sorted(al, key=lambda r: float(r["on_time_pct"]))
a.barh([r["airline"] for r in al], [float(r["on_time_pct"]) for r in al], color="#4C78A8")
for i, r in enumerate(al):
    a.text(float(r["on_time_pct"]) + 0.5, i, f'{float(r["on_time_pct"]):.1f}%  (n={int(r["eligible_flights"]):,})', va="center", fontsize=8)
a.axvline(overall, color="#888", ls="--", lw=1)
a.text(overall, len(al) - 0.4, f" all airlines {overall:.1f}%", fontsize=8, color="#555")
a.set_xlim(0, 105); a.set_xlabel("On-time arrival % (ArrDelay < 15 min) of arrival-eligible flights")
a.set_title("A. On-time % by reporting airline, Apr-Jun 2026")

labels = [f'{r["airline"]} {r["origin"]}-{r["dest"]}' for r in rt][::-1]
vals = [float(r["on_time_pct"]) for r in rt][::-1]
b.barh(labels, vals, color="#E45756")
for i, r in enumerate(rt[::-1]):
    b.text(float(r["on_time_pct"]) + 0.5, i, f'{float(r["on_time_pct"]):.1f}%  n={int(r["eligible_flights"])}  avg delay {float(r["mean_arr_delay_min"]):.0f} min', va="center", fontsize=8)
b.set_xlim(0, 100); b.set_xlabel("On-time arrival % (ArrDelay < 15 min)")
b.set_title("B. 15 least punctual airline-routes (>= 200 eligible flights)")
fig.suptitle("PS01 Airline punctuality - US domestic, Q2 2026 (source: BTS On-Time, n = arrival-eligible flights)", fontsize=11)
fig.text(0.01, 0.01, "Eligible = not cancelled, not diverted, arrival delay recorded. Cancellations and diversions are reported separately in PS01_airline.csv.", fontsize=8, color="#555")
fig.tight_layout(rect=(0, 0.03, 1, 0.96))
fig.savefig(os.path.join(PNG, "PS01_punctuality.png"), dpi=150)
print("saved")
