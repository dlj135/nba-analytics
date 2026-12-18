"""
court.py - reusable court drawing + shot chart helpers.

Use from a notebook in notebooks/:
    import sys; sys.path.append("..")
    from court import draw_court, shot_chart

Coordinates are NBA.com's: tenths of a foot, hoop at (0, 0).
"""
import matplotlib.pyplot as plt
from matplotlib.patches import Arc, Circle, Rectangle


def draw_court(ax=None, color="black", lw=1.5):
    """Draw an NBA half court in shot-chart coordinates."""
    ax = ax or plt.gca()
    parts = [
        Circle((0, 0), radius=7.5, linewidth=lw, color=color, fill=False),        # hoop
        Rectangle((-30, -7.5), 60, -1, linewidth=lw, color=color),                # backboard
        Rectangle((-80, -47.5), 160, 190, linewidth=lw, color=color, fill=False), # paint
        Rectangle((-60, -47.5), 120, 190, linewidth=lw, color=color, fill=False), # inner paint
        Arc((0, 142.5), 120, 120, theta1=0, theta2=180, linewidth=lw, color=color),  # free throw circle
        Arc((0, 0), 80, 80, theta1=0, theta2=180, linewidth=lw, color=color),        # restricted area
        Rectangle((-220, -47.5), 0, 140, linewidth=lw, color=color),              # corner three
        Rectangle((220, -47.5), 0, 140, linewidth=lw, color=color),               # corner three
        Arc((0, 0), 475, 475, theta1=22, theta2=158, linewidth=lw, color=color),  # three-point arc
        Arc((0, 422.5), 120, 120, theta1=180, theta2=0, linewidth=lw, color=color),  # center circle
        Rectangle((-250, -47.5), 500, 470, linewidth=lw, color=color, fill=False),   # boundary
    ]
    for p in parts:
        ax.add_patch(p)
    ax.set_xlim(-250, 250)
    ax.set_ylim(-47.5, 422.5)
    ax.set_aspect("equal")
    ax.axis("off")
    return ax


def shot_chart(df, title, ax=None):
    """Green dot = make, red x = miss."""
    if ax is None:
        _, ax = plt.subplots(figsize=(6, 5.6))
    made = df[df["SHOT_MADE_FLAG"] == 1]
    missed = df[df["SHOT_MADE_FLAG"] == 0]
    ax.scatter(missed["LOC_X"], missed["LOC_Y"], marker="x", s=12, c="#d1495b", alpha=0.5, label="Miss")
    ax.scatter(made["LOC_X"], made["LOC_Y"], marker="o", s=12, c="#2a9d8f", alpha=0.6, label="Make")
    draw_court(ax)
    pct = df["SHOT_MADE_FLAG"].mean() if len(df) else 0
    ax.set_title(f"{title}\n{len(made)}/{len(df)} ({pct:.1%})")
    ax.legend(loc="upper left", frameon=False)
    return ax
