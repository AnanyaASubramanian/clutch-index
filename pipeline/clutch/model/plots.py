"""Report figures for model validation (light theme, PNG).

Palette: the first three slots of a CVD-validated categorical palette (blue, orange,
aqua). Every series also has its own marker shape and a legend entry, so identity
never depends on color alone.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

SERIES = ["#257de0", "#f47230", "#00b894"]
MARKERS = ["o", "s", "^"]
TEXT = "#191919"
TEXT_MUTED = "#666666"
GRID = "#e6e6e6"
REFERENCE = "#9c9c9c"

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.size": 10,
        "text.color": TEXT,
        "axes.labelcolor": TEXT_MUTED,
        "axes.edgecolor": GRID,
        "axes.linewidth": 1,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 1,
        "xtick.color": TEXT_MUTED,
        "ytick.color": TEXT_MUTED,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
        "figure.dpi": 150,
    }
)


def reliability_panels(
    panels: list[tuple[str, dict[str, pd.DataFrame]]], path: Path, suptitle: str
) -> None:
    """One panel per (title, {series name: reliability table})."""
    fig, axes = plt.subplots(1, len(panels), figsize=(4.6 * len(panels), 4.6), squeeze=False)
    for ax, (title, series) in zip(axes[0], panels, strict=True):
        ax.plot([0, 1], [0, 1], color=REFERENCE, lw=1, zorder=1, label="Perfect calibration")
        for i, (name, table) in enumerate(series.items()):
            ax.plot(
                table.predicted,
                table.observed,
                color=SERIES[i],
                lw=2,
                marker=MARKERS[i],
                ms=6,
                mec="white",
                mew=1.5,
                label=name,
                zorder=3,
            )
        ax.set(
            xlim=(0, 1), ylim=(0, 1), xlabel="Predicted win probability", ylabel="Observed win rate"
        )
        ax.set_aspect("equal")
        ax.set_title(title, loc="left", fontsize=11, fontweight="bold", pad=10)
        ax.legend(loc="upper left", fontsize=8.5)
    fig.suptitle(suptitle, x=0.01, ha="left", fontsize=12.5, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def wp_curves(games: list[dict], path: Path, suptitle: str) -> None:
    """Small multiples: win probability of the team batting first across a match.

    Each game dict: title, subtitle, team_first, team_second, x (overs elapsed, 0-40),
    wp (team batting first), innings_break (x of the break).
    """
    cols = 2
    rows = (len(games) + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(11, 3.3 * rows), squeeze=False)
    for ax, g in zip(axes.flat, games, strict=False):
        ax.axhline(0.5, color=REFERENCE, lw=1, zorder=1)
        ax.axvline(g["innings_break"], color=REFERENCE, lw=1, zorder=1)
        ax.plot(g["x"], g["wp"], color=SERIES[0], lw=2, solid_joinstyle="round", zorder=3)
        ax.plot(g["x"][-1], g["wp"][-1], "o", color=SERIES[0], ms=7, mec="white", mew=1.5, zorder=4)
        ax.set(ylim=(-0.02, 1.02), xlim=(0, max(40, g["x"][-1])))
        ax.set_yticks([0, 0.25, 0.5, 0.75, 1], ["0%", "25%", "50%", "75%", "100%"])
        ax.set_xticks([0, 10, 20, 30, 40], ["0", "10", "20 | 0", "10", "20"])
        ax.text(
            0,
            1.13,
            g["title"],
            transform=ax.transAxes,
            fontsize=10.5,
            fontweight="bold",
            va="bottom",
        )
        ax.text(
            0,
            1.03,
            g["subtitle"],
            transform=ax.transAxes,
            fontsize=8.5,
            color=TEXT_MUTED,
            va="bottom",
        )
        ax.text(
            0.01,
            0.97,
            f"↑ {g['team_first']} (batting first)",
            transform=ax.transAxes,
            fontsize=8,
            color=TEXT_MUTED,
            va="top",
        )
        ax.text(
            0.01,
            0.03,
            f"↓ {g['team_second']}",
            transform=ax.transAxes,
            fontsize=8,
            color=TEXT_MUTED,
            va="bottom",
        )
        ax.set_xlabel("Overs (1st innings | 2nd innings)")
    for ax in list(axes.flat)[len(games) :]:
        ax.set_visible(False)
    fig.suptitle(suptitle, x=0.01, ha="left", fontsize=12.5, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
