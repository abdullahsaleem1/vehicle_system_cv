"""Per-requirement diagrams for the final report, generated from fr_spec.py.

    yolo_env\\Scripts\\python.exe docs\\report\\tools\\make_fr_diagrams.py

For every FR-nn it writes, into docs/report/diagrams/fr/:
    uc_nn.png  use case diagram       (UC-nn)
    ad_nn.png  activity diagram       (AD-nn)
    sd_nn.png  sequence diagram       (SD-nn)
    cd_nn.png  collaboration diagram  (CD-nn)
and uc_all.png, the aggregated use case diagram of the whole system.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Ellipse, FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from diagram_kit import EDGE, FILL, INK, LINE, MUTED  # noqa: E402
from fr_spec import FRS, HUMANS  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "diagrams" / "fr"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "savefig.dpi": 170})

SYSTEM_ACTORS = {"AI Engine", "Edge Device"}


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight", facecolor="white", pad_inches=0.12)
    plt.close(fig)


def wrap(text, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + (1 if cur else 0) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        lines.append(cur)
    return "\n".join(lines)


def stick(ax, x, y, label, system=False):
    """Actor: a stick figure, or a «system» box for non-human actors."""
    if system:
        ax.add_patch(FancyBboxPatch((x - 0.75, y - 0.35), 1.5, 0.7, boxstyle="round,pad=0,rounding_size=0.06",
                                    fc=FILL["ai"], ec=EDGE["ai"], lw=1.2, zorder=3))
        ax.text(x, y + 0.1, "«system»", ha="center", va="center", fontsize=7, color=MUTED, zorder=4)
        ax.text(x, y - 0.12, label, ha="center", va="center", fontsize=8.5, fontweight="bold", color=INK, zorder=4)
        return
    ax.add_patch(Circle((x, y + 0.42), 0.13, fc="white", ec=INK, lw=1.3, zorder=3))
    ax.plot([x, x], [y + 0.29, y - 0.05], color=INK, lw=1.3, zorder=3)
    ax.plot([x - 0.25, x + 0.25], [y + 0.18, y + 0.18], color=INK, lw=1.3, zorder=3)
    ax.plot([x, x - 0.2], [y - 0.05, y - 0.38], color=INK, lw=1.3, zorder=3)
    ax.plot([x, x + 0.2], [y - 0.05, y - 0.38], color=INK, lw=1.3, zorder=3)
    ax.text(x, y - 0.55, label, ha="center", va="top", fontsize=8.5, fontweight="bold", color=INK, zorder=4)


def arrow(ax, p1, p2, label=None, ls="-", head="-|>", color=LINE, size=7.5, rad=0.0, lw=1.1):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle=head, mutation_scale=10, color=color, lw=lw, linestyle=ls,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=1, shrinkB=1, zorder=2))
    if label:
        ax.text((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2, label, ha="center", va="center", fontsize=size,
                color=INK, zorder=5, bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.95))


# =================================================================================== use case
def use_case(fr):
    cases, actors = fr["uc_cases"], fr["actors"]
    n = len(cases)
    h = max(3.6, 1.05 * n + 1.3)
    fig, ax = plt.subplots(figsize=(9.2, h))
    ax.set_xlim(0, 9.2), ax.set_ylim(0, h), ax.axis("off")
    bx, bw = 2.3, 4.6
    ax.add_patch(Rectangle((bx, 0.2), bw, h - 0.45, fc="#fbfcfe", ec=INK, lw=1.3, zorder=0))
    ax.text(bx + bw / 2, h - 0.42, f"IVVSP  (UC-{fr['id']})", ha="center", va="center", fontsize=9.5,
            fontweight="bold", color=INK)
    ys = [h - 1.15 - i * (h - 1.9) / max(n - 1, 1) for i in range(n)] if n > 1 else [h / 2]
    cx = bx + bw / 2
    pos = []
    for i, (c, y) in enumerate(zip(cases, ys)):
        main = i == 0
        ax.add_patch(Ellipse((cx, y), 3.4, 0.72, fc=FILL["api"] if main else "white", ec=EDGE["api"], lw=1.3, zorder=2))
        ax.text(cx, y, wrap(c, 30), ha="center", va="center", fontsize=8.6, fontweight="bold" if main else "normal",
                color=INK, zorder=3)
        pos.append((cx, y))
    left = [a for a in actors if a not in SYSTEM_ACTORS]
    right = [a for a in actors if a in SYSTEM_ACTORS]
    if len(left) > 2 and not right:          # balance: put the last human actors on the right
        right, left = left[2:], left[:2]
    apos = {}
    for side_actors, x in ((left, 1.1), (right, 8.1)):
        k = len(side_actors)
        for j, a in enumerate(side_actors):
            y = h / 2 + (k - 1) / 2 * 1.6 - j * 1.6 if k > 1 else h / 2
            stick(ax, x, y, a, system=a in SYSTEM_ACTORS)
            apos[a] = (x, y)
    for a, idxs in fr["uc_links"].items():
        if a not in apos:
            continue
        ax0, ay0 = apos[a]
        for i in idxs:
            ex, ey = pos[i]
            tx = ex - 1.7 if ax0 < ex else ex + 1.7
            ax.plot([ax0 + (0.3 if ax0 < ex else -0.6), tx], [ay0 + 0.1, ey], color=LINE, lw=1.0, zorder=1)
    for a_i, b_i, kind in fr["uc_include"]:
        (x1, y1), (x2, y2) = pos[a_i], pos[b_i]
        if kind == "extend":          # the extending case points at the base case
            (x1, y1), (x2, y2) = (x2, y2), (x1, y1)
        down = y1 > y2
        p1 = (x1 + 1.25, y1 + (-0.27 if down else 0.27))
        p2 = (x2 + 1.25, y2 + (0.27 if down else -0.27))
        rad = 0.55 if down else -0.55
        arrow(ax, p1, p2, None, ls=(0, (4, 3)), head="->", rad=rad)
        span = abs(p1[1] - p2[1])
        ax.text(p1[0] + rad * span / 2 * (1 if down else -1) + 0.05, (p1[1] + p2[1]) / 2, f"«{kind}»", ha="left",
                va="center", fontsize=7.5, color=INK, zorder=5,
                bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.95))
    save(fig, f"uc_{fr['id']}")


# =================================================================================== activity
def activity(fr):
    steps = fr["ad"]
    n = len(steps)
    step_h = 0.95
    h = n * step_h + 1.6
    fig, ax = plt.subplots(figsize=(8.2, h * 0.82))
    ax.set_xlim(0, 10), ax.set_ylim(0, h), ax.axis("off")
    ax.text(0.1, h - 0.2, f"AD-{fr['id']}", fontsize=9, color=MUTED, va="top")
    x = 3.8
    y = h - 0.45
    ax.add_patch(Circle((x, y), 0.17, fc=INK, ec=INK, zorder=3))
    prev = (x, y - 0.17)
    for s in steps:
        y -= step_h
        if isinstance(s, tuple):
            _, q, other = s
            dw, dh = 2.9, 0.72
            ax.add_patch(Polygon([(x, y + dh / 2), (x + dw / 2, y), (x, y - dh / 2), (x - dw / 2, y)],
                                 closed=True, fc=FILL["note"], ec=EDGE["note"], lw=1.2, zorder=3))
            ax.text(x, y, wrap(q, 26), ha="center", va="center", fontsize=8, color=INK, zorder=4)
            arrow(ax, prev, (x, y + dh / 2))
            # the "no" branch
            bx = x + dw / 2 + 1.0
            ax.add_patch(FancyBboxPatch((bx, y - 0.3), 3.1, 0.6, boxstyle="round,pad=0,rounding_size=0.15",
                                        fc="white", ec=EDGE["edge"], lw=1.1, zorder=3))
            ax.text(bx + 1.55, y, wrap(other, 30), ha="center", va="center", fontsize=7.8, color=INK, zorder=4)
            arrow(ax, (x + dw / 2, y), (bx, y))
            ax.text(x + dw / 2 + 0.5, y + 0.13, "[no]", fontsize=7.5, color=MUTED, ha="center")
            fx, fy = bx + 1.55, y - 0.62
            arrow(ax, (fx, y - 0.3), (fx, fy + 0.13))
            ax.add_patch(Circle((fx, fy), 0.13, fc="white", ec=INK, lw=1.2, zorder=3))
            ax.plot([fx - 0.09, fx + 0.09], [fy - 0.09, fy + 0.09], color=INK, lw=1.1, zorder=4)
            ax.plot([fx - 0.09, fx + 0.09], [fy + 0.09, fy - 0.09], color=INK, lw=1.1, zorder=4)
            ax.text(x + 0.25, y - dh / 2 - 0.12, "[yes]", fontsize=7.5, color=MUTED, ha="left")
            prev = (x, y - dh / 2)
        else:
            bw, bh = 3.6, 0.58
            ax.add_patch(FancyBboxPatch((x - bw / 2, y - bh / 2), bw, bh, boxstyle="round,pad=0,rounding_size=0.2",
                                        fc=FILL["api"], ec=EDGE["api"], lw=1.2, zorder=3))
            ax.text(x, y, wrap(s, 36), ha="center", va="center", fontsize=8.2, color=INK, zorder=4)
            arrow(ax, prev, (x, y + bh / 2))
            prev = (x, y - bh / 2)
    y -= 0.75
    arrow(ax, prev, (x, y + 0.2))
    ax.add_patch(Circle((x, y), 0.2, fc="white", ec=INK, lw=1.3, zorder=3))
    ax.add_patch(Circle((x, y), 0.12, fc=INK, ec=INK, zorder=4))
    save(fig, f"ad_{fr['id']}")


# =================================================================================== sequence
def sequence(fr):
    parts, msgs = fr["sd_parts"], fr["sd"]
    n = len(parts)
    gap = 2.35
    w = gap * (n - 1) + 2.4
    h = 0.62 * len(msgs) + 2.0
    fig, ax = plt.subplots(figsize=(w * 0.78, h * 0.78))
    ax.set_xlim(0, w), ax.set_ylim(0, h), ax.axis("off")
    ax.text(0.05, h - 0.05, f"SD-{fr['id']}", fontsize=9, color=MUTED, va="top")
    xs = {p: 1.2 + i * gap for i, p in enumerate(parts)}
    top = h - 0.65
    for p, x in xs.items():
        human = p in HUMANS
        ax.add_patch(FancyBboxPatch((x - 1.0, top - 0.28), 2.0, 0.56, boxstyle="round,pad=0,rounding_size=0.06",
                                    fc=FILL["client"] if human else FILL["api"], ec=EDGE["client"] if human else EDGE["api"],
                                    lw=1.2, zorder=3))
        ax.text(x, top, wrap(p, 16), ha="center", va="center", fontsize=8.2, fontweight="bold", color=INK, zorder=4)
        ax.plot([x, x], [top - 0.28, 0.25], color=MUTED, lw=0.9, ls=(0, (4, 3)), zorder=1)
    y = top - 0.75
    for i, m in enumerate(msgs, 1):
        src, dst, text = m[0], m[1], m[2]
        reply = len(m) > 3 and m[3] == "r"
        x1, x2 = xs[src], xs[dst]
        label = f"{i}: {text}"
        if src == dst:
            ax.add_patch(FancyArrowPatch((x1 + 0.05, y + 0.12), (x1 + 0.05, y - 0.18), connectionstyle="arc3,rad=-1.2",
                                         arrowstyle="-|>", mutation_scale=9, color=LINE, lw=1.0, zorder=2))
            ax.text(x1 + 0.45, y - 0.03, label, fontsize=7.6, color=INK, va="center", ha="left")
        else:
            ax.add_patch(FancyArrowPatch((x1, y), (x2, y), arrowstyle="-|>" if not reply else "->", mutation_scale=10,
                                         color=LINE, lw=1.0, linestyle=(0, (4, 2)) if reply else "-", zorder=2,
                                         shrinkA=0, shrinkB=0))
            ax.text((x1 + x2) / 2, y + 0.13, label, fontsize=7.6, color=INK, ha="center", va="bottom",
                    bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.9), zorder=3)
        y -= 0.62
    save(fig, f"sd_{fr['id']}")


# =================================================================================== collaboration
def collaboration(fr):
    parts, msgs = fr["sd_parts"], fr["sd"]
    n = len(parts)
    w, h = 10.5, 6.4
    fig, ax = plt.subplots(figsize=(w * 0.8, h * 0.8))
    ax.set_xlim(0, w), ax.set_ylim(0, h), ax.axis("off")
    ax.text(0.05, h - 0.05, f"CD-{fr['id']}", fontsize=9, color=MUTED, va="top")
    cx, cy, rx, ry = w / 2, h / 2 - 0.15, 3.8, 2.25
    pos = {}
    for i, p in enumerate(parts):
        a = math.pi / 2 + 2 * math.pi * i / n
        pos[p] = (cx + rx * math.cos(a), cy + ry * math.sin(a))
    # group messages per unordered pair
    pairs: dict[tuple, list] = {}
    for i, m in enumerate(msgs, 1):
        if m[0] == m[1]:
            pairs.setdefault((m[0], m[0]), []).append((i, m))
            continue
        key = tuple(sorted((m[0], m[1])))
        pairs.setdefault(key, []).append((i, m))
    for (a, b), items in pairs.items():
        (x1, y1), (x2, y2) = pos[a], pos[b]
        if a == b:
            lines = [f"{i}: {m[2]}  (self)" for i, m in items]
            ax.text(x1, y1 - 0.55, "\n".join(lines), ha="center", va="top", fontsize=7.2, color=INK, zorder=5,
                    bbox=dict(boxstyle="round,pad=0.12", fc=FILL["note"], ec=EDGE["note"], lw=0.7))
            continue
        ax.plot([x1, x2], [y1, y2], color=LINE, lw=1.1, zorder=1)
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        lines = []
        for i, m in items:
            (sx, sy), (dx, dy) = pos[m[0]], pos[m[1]]
            ddx, ddy = dx - sx, dy - sy
            ch = ("→" if ddx > 0 else "←") if abs(ddx) >= abs(ddy) else ("↑" if ddy > 0 else "↓")
            lines.append(f"{ch} {i}: {m[2]}")
        ax.text(mx, my, "\n".join(wrap(l, 34) for l in lines), ha="center", va="center", fontsize=7.2, color=INK,
                zorder=4, bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="#c3cad3", lw=0.6, alpha=0.96))
    for p, (x, y) in pos.items():
        human = p in HUMANS
        ax.add_patch(FancyBboxPatch((x - 0.95, y - 0.28), 1.9, 0.56, boxstyle="round,pad=0,rounding_size=0.06",
                                    fc=FILL["client"] if human else FILL["api"], ec=EDGE["client"] if human else EDGE["api"],
                                    lw=1.2, zorder=3))
        ax.text(x, y, wrap(":" + p, 18), ha="center", va="center", fontsize=8.2, fontweight="bold", color=INK, zorder=4)
    save(fig, f"cd_{fr['id']}")


# =================================================================================== aggregated
def aggregated():
    staff_side = [fr for fr in FRS if fr["id"] <= "09" or fr["id"] in ("20", "22", "23", "24", "25", "28")]
    w, h = 15, 19.8
    fig, ax = plt.subplots(figsize=(w * 0.72, h * 0.72))
    ax.set_xlim(0, w), ax.set_ylim(0, h), ax.axis("off")
    bx, bw = 3.0, 9.0
    ax.add_patch(Rectangle((bx, 0.2), bw, h - 0.5, fc="#fbfcfe", ec=INK, lw=1.4))
    ax.text(bx + bw / 2, h - 0.55, "IVVSP system boundary",
            ha="center", fontsize=10, fontweight="bold", color=INK)
    cols = [bx + 2.3, bx + bw - 2.3]
    pos = {}
    for fr in FRS:
        col = 0 if fr in staff_side else 1
        row = staff_side.index(fr) if fr in staff_side else [f for f in FRS if f not in staff_side].index(fr)
        y = h - 1.45 - row * 1.2
        x = cols[col]
        ax.add_patch(Ellipse((x, y), 4.1, 0.85, fc="white", ec=EDGE["api"], lw=1.2, zorder=2))
        ax.text(x, y, wrap(f"UC-{fr['id']} {fr['name']}", 30), ha="center", va="center", fontsize=7.4, color=INK, zorder=3)
        pos[fr["id"]] = (x, y)
    actors = {"Super Admin": (1.2, 16.4), "Zone Admin": (1.2, 13.4), "Officer": (1.2, 10.4), "Society Admin": (1.2, 7.4),
              "Guard": (1.2, 4.6), "Operator": (1.2, 2.0),
              "Citizen": (13.8, 13.0), "AI Engine": (13.8, 7.4), "Edge Device": (13.8, 4.6)}
    for a, (x, y) in actors.items():
        stick(ax, x, y, a, system=a in SYSTEM_ACTORS)
    for fr in FRS:
        for a in fr["actors"]:
            if a not in actors:
                continue
            ax0, ay0 = actors[a]
            ex, ey = pos[fr["id"]]
            if (ax0 < ex) != (fr in staff_side):      # keep each column linked to its own side (secondary actors: UC-nn diagrams)
                continue
            tx = ex - 2.05 if ax0 < ex else ex + 2.05
            ax.plot([ax0 + (0.3 if ax0 < ex else -0.6), tx], [ay0 + 0.1, ey], color=LINE, lw=0.6, alpha=0.75, zorder=1)
    save(fig, "uc_all")


if __name__ == "__main__":
    for fr in FRS:
        use_case(fr)
        activity(fr)
        sequence(fr)
        collaboration(fr)
    aggregated()
    print("wrote", len(list(OUT.glob("*.png"))), "diagrams to", OUT)
