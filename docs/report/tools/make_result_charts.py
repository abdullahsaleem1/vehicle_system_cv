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
labels = ["EasyOCR only\n(first version)", "Trained recogniser\nonly", "Two readers\n(second version)", "Three readers vote\n(final)"]
exact = [45.7, 60.9, 95.7, 93.5]; chars = [68.1, 71.6, 99.1, 96.9]
xs = range(4)
b1 = ax.bar([x - 0.18 for x in xs], exact, 0.36, color=C1, label="Exact plate match (%)")
b2 = ax.bar([x + 0.18 for x in xs], chars, 0.36, color=C2, label="Characters correct (%)")
ax.bar_label(b1, fmt="%.1f", fontsize=8.5); ax.bar_label(b2, fmt="%.1f", fontsize=8.5)
ax.set_xticks(list(xs), labels); ax.set_ylim(0, 128); ax.set_ylabel("Percent"); ax.legend(loc="upper left", frameon=False)
ax.set_title("Plate reading on 46 real plate photographs", fontsize=11)
save(fig, "plates_before_after")

# 1b. plates of passing vehicles, on the stretch of video not used for tuning
live = json.load(open(R / "plate_video_accuracy.json"))["live_pipeline_150s_at_5fps"]["seconds 700-850 (not used while tuning the live pipeline)"]
final = [json.load(open(R / f"plates_live_camera_{n}.json"))["all"] for n in (1, 2)]
rows = [("Second version", [live["before"][c]["right"] for c in ("Camera1", "Camera2")]),
        ("Three readers, new\ntracking and timing", [live["after"][c]["right"] for c in ("Camera1", "Camera2")]),
        ("Final version", [f["right"] for f in final])]
fig, ax = plt.subplots(figsize=(7.5, 3.2))
for i, (c, col) in enumerate((("Camera 1 (41 vehicles)", C1), ("Camera 2 (24 vehicles)", C2))):
    b = ax.bar([x + (i - 0.5) * 0.36 for x in range(3)], [r[1][i] for r in rows], 0.34, color=col, label=c)
    ax.bar_label(b, fontsize=8.5)
ax.set_xticks(range(3), [r[0] for r in rows]); ax.set_ylabel("Plates read correctly"); ax.set_ylim(0, 48)
ax.legend(loc="upper left", frameon=False); ax.set_title("Plates of passing vehicles in live video (150 s, two cameras)", fontsize=11)
save(fig, "plates_live")

# 2. API latency under load
fig, ax = plt.subplots(figsize=(7.5, 3.6))
for f, lab, col in (("api_load_w1_think2.json", "laptop, 1 process", C2), ("api_load_w4_think2.json", "laptop, 4 processes", C1),
                    ("api_load_w4_think2_cloud.json", "final version, server, 4 processes", C3)):
    lv = json.load(open(R / f))["levels"]
    ax.plot([l["concurrent_users"] for l in lv], [l["p95_ms"] for l in lv], "o-", color=col, label=lab)
    for l in lv[-1:]:
        ax.annotate(f'{l["p95_ms"]:.0f} ms', (l["concurrent_users"], l["p95_ms"]), textcoords="offset points", xytext=(6, -11 if "cloud" in f else 5), fontsize=8.5)
ax.axhline(500, color="#999", ls="--", lw=1); ax.text(110, 520, "SR-09 target: 500 ms", fontsize=8.5, color="#666")
ax.set_xlim(70, 580); ax.set_xlabel("Concurrent users (2 s think time)"); ax.set_ylabel("95th percentile latency (ms)"); ax.legend(frameon=False)
ax.set_title("API response time under load", fontsize=11)
save(fig, "api_load")

# 3. database queries before / after indexing
b, a, z = (json.load(open(R / f"db_scale_{n}.json")) for n in ("before", "after", "full"))
def med(d):
    q = d["endpoints"]
    return {k: (v["median_ms"] if isinstance(v, dict) else v) for k, v in q.items() if isinstance(v, (dict, int, float))}
mb, ma, mz = med(b), med(a), med(z)
keys = [k for k in mb if k in ma and k in mz]
fig, ax = plt.subplots(figsize=(7.5, 4.6))
ys = range(len(keys))
for off, m, col, lab in ((-0.27, mb, C2, "Before indexing (laptop)"), (0, ma, C1, "After indexing (laptop)"), (0.27, mz, C3, "Final version (server)")):
    ax.barh([y + off for y in ys], [m[k] for k in keys], 0.26, color=col, label=lab)
ax.set_xscale("log"); ax.set_yticks(list(ys), [k.replace("GET ", "") for k in keys], fontsize=8); ax.invert_yaxis()
ax.axvline(500, color="#999", ls="--", lw=1); ax.set_xlabel("Median time (ms, log scale)"); ax.legend(frameon=False, loc="lower right")
ax.set_title("Queries on 10 million detections", fontsize=11)
save(fig, "db_scale")
