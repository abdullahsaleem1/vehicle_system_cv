"""Charts of the measured results for Chapter 5 (written to docs/report/diagrams/results/)."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

R = Path(__file__).resolve().parents[1] / "results"
OUT = Path(__file__).resolve().parents[1] / "diagrams" / "results"
OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "savefig.dpi": 170, "axes.spines.top": False,
                     "axes.spines.right": False})
C1, C2, C3 = "#2f6f9f", "#c77c2e", "#4a9a5b"


def save(fig, name):
    fig.tight_layout(); fig.savefig(OUT / f"{name}.png", facecolor="white"); plt.close(fig)


# 1. plate reading before / after
fig, ax = plt.subplots(figsize=(7.5, 3.6))
labels = ["EasyOCR only\n(before)", "Trained recogniser\nonly", "Ensemble\n(final)"]
exact = [45.7, 60.9, 95.7]; chars = [68.1, 71.6, 99.1]
xs = range(3)
b1 = ax.bar([x - 0.18 for x in xs], exact, 0.36, color=C1, label="Exact plate match (%)")
b2 = ax.bar([x + 0.18 for x in xs], chars, 0.36, color=C2, label="Characters correct (%)")
ax.bar_label(b1, fmt="%.1f", fontsize=8.5); ax.bar_label(b2, fmt="%.1f", fontsize=8.5)
ax.set_xticks(list(xs), labels); ax.set_ylim(0, 110); ax.set_ylabel("Percent"); ax.legend(loc="upper left", frameon=False)
ax.set_title("Plate reading on 46 real plate photographs", fontsize=11)
save(fig, "plates_before_after")

# 2. API latency under load
fig, ax = plt.subplots(figsize=(7.5, 3.6))
for f, lab, col in (("api_load_w1_think2.json", "1 worker process", C2), ("api_load_w4_think2.json", "4 worker processes", C1)):
    lv = json.load(open(R / f))["levels"]
    ax.plot([l["concurrent_users"] for l in lv], [l["p95_ms"] for l in lv], "o-", color=col, label=lab)
    for l in lv:
        ax.annotate(f'{l["p95_ms"]:.0f} ms', (l["concurrent_users"], l["p95_ms"]), textcoords="offset points", xytext=(6, 4), fontsize=8.5)
ax.axhline(500, color="#999", ls="--", lw=1); ax.text(110, 520, "SR-09 target: 500 ms", fontsize=8.5, color="#666")
ax.set_xlabel("Concurrent users (2 s think time)"); ax.set_ylabel("95th percentile latency (ms)"); ax.legend(frameon=False)
ax.set_title("API response time under load", fontsize=11)
save(fig, "api_load")

# 3. database queries before / after indexing
b = json.load(open(R / "db_scale_before.json")); a = json.load(open(R / "db_scale_after.json"))
def med(d):
    q = d["endpoints"]
    return {k: (v["median_ms"] if isinstance(v, dict) else v) for k, v in q.items() if isinstance(v, (dict, int, float))}
mb, ma = med(b), med(a)
keys = [k for k in mb if k in ma]
fig, ax = plt.subplots(figsize=(7.5, 3.9))
ys = range(len(keys))
ax.barh([y + 0.2 for y in ys], [mb[k] for k in keys], 0.4, color=C2, label="Before indexing")
ax.barh([y - 0.2 for y in ys], [ma[k] for k in keys], 0.4, color=C1, label="After indexing")
ax.set_xscale("log"); ax.set_yticks(list(ys), [k.replace("GET ", "") for k in keys], fontsize=8); ax.invert_yaxis()
ax.axvline(500, color="#999", ls="--", lw=1); ax.set_xlabel("Median time (ms, log scale)"); ax.legend(frameon=False, loc="lower right")
ax.set_title("Queries on 10 million detections", fontsize=11)
save(fig, "db_scale")

# 4. vision pipeline stage timings
v = json.load(open(R / "vision_timing.json"))
print(json.dumps(v)[:600])
