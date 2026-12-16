"""Tiny drawing kit for report diagrams (matplotlib only, no Graphviz/Mermaid needed)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Ellipse  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "diagrams"

INK = "#1f2933"
MUTED = "#52606d"
LINE = "#3e4c59"
# fills by role, kept light so black text stays readable when printed
FILL = {
    "client": "#e3f0ff", "api": "#e6f6ec", "ai": "#fff3df", "data": "#f1e8ff", "ext": "#f5f7fa",
    "edge": "#ffe8e8", "note": "#fffbea", "plain": "#ffffff",
}
EDGE = {
    "client": "#2f6fb3", "api": "#2f8a57", "ai": "#c27c0e", "data": "#7044b8", "ext": "#7b8794",
    "edge": "#c0392b", "note": "#b7950b", "plain": "#3e4c59",
}

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "savefig.dpi": 200})


def canvas(w: float, h: float, title: str | None = None):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    if title:
        ax.text(w / 2, h - 0.25, title, ha="center", va="top", fontsize=13, fontweight="bold", color=INK)
    return fig, ax


def box(ax, x, y, w, h, text, kind="plain", size=9.5, bold_first=True, align="center", radius=0.08, lw=1.3):
    """Rounded box with (x, y) as the bottom-left corner. First line bold."""
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={radius}",
                                fc=FILL[kind], ec=EDGE[kind], lw=lw, zorder=2))
    lines = text.split("\n")
    if align == "center":
        tx, ha = x + w / 2, "center"
    else:
        tx, ha = x + 0.12, "left"
    n = len(lines)
    step = min(0.24, (h - 0.12) / max(n, 1))
    top = y + h / 2 + step * (n - 1) / 2
    for i, line in enumerate(lines):
        ax.text(tx, top - i * step, line, ha=ha, va="center", fontsize=size if i else size + 0.5,
                fontweight="bold" if (i == 0 and bold_first) else "normal",
                color=INK if (i == 0 or not bold_first) else MUTED, zorder=3)
    return (x, y, w, h)


def center(b):
    x, y, w, h = b
    return x + w / 2, y + h / 2


def side(b, where):
    x, y, w, h = b
    return {"top": (x + w / 2, y + h), "bottom": (x + w / 2, y), "left": (x, y + h / 2),
            "right": (x + w, y + h / 2)}[where]


def arrow(ax, p1, p2, label=None, color=LINE, style="-|>", lw=1.2, ls="-", rad=0.0, size=8, label_pos=0.5,
          offset=(0, 0.1), both=False):
    a = FancyArrowPatch(p1, p2, arrowstyle=("<|-|>" if both else style), mutation_scale=11, color=color, lw=lw,
                        linestyle=ls, connectionstyle=f"arc3,rad={rad}", zorder=1, shrinkA=2, shrinkB=2)
    ax.add_patch(a)
    if label:
        mx = p1[0] + (p2[0] - p1[0]) * label_pos + offset[0]
        my = p1[1] + (p2[1] - p1[1]) * label_pos + offset[1]
        ax.text(mx, my, label, ha="center", va="center", fontsize=size, color=INK, zorder=4,
                bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.9))


def group(ax, x, y, w, h, label, color="#9aa5b1"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.12", fc="none", ec=color,
                                lw=1.1, ls=(0, (4, 3)), zorder=0))
    ax.text(x + 0.12, y + h - 0.08, label, ha="left", va="top", fontsize=9, color=MUTED, style="italic")


def cylinder(ax, x, y, w, h, text, kind="data"):
    ax.add_patch(FancyBboxPatch((x, y), w, h - 0.12, boxstyle="square,pad=0", fc=FILL[kind], ec=EDGE[kind], lw=1.3,
                                zorder=2))
    ax.add_patch(Ellipse((x + w / 2, y + h - 0.12), w, 0.24, fc=FILL[kind], ec=EDGE[kind], lw=1.3, zorder=3))
    ax.add_patch(Ellipse((x + w / 2, y), w, 0.24, fc=FILL[kind], ec=EDGE[kind], lw=1.3, zorder=1))
    lines = text.split("\n")
    for i, line in enumerate(lines):
        ax.text(x + w / 2, y + h / 2 - 0.05 - (i - (len(lines) - 1) / 2) * 0.22, line, ha="center", va="center",
                fontsize=9.5 if i else 10, fontweight="bold" if i == 0 else "normal",
                color=INK if i == 0 else MUTED, zorder=4)
    return (x, y, w, h)


def save(fig, name: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.png"
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", path.relative_to(OUT.parents[2]))
    return path
