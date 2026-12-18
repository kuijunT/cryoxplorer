"""Plot the six benchmark comparisons using real records, with no interpolated observations."""

import csv
import statistics

import matplotlib.pyplot as plt
import numpy as np

from scripts.benchmark_compute_stages import SIZES

BLUE = "#2756a6"
JADE = "#087e72"
AMBER = "#c65d2d"
INK = "#192d42"
GOLD = "#c39524"
DEVICES = ("cpu", "cuda")
LABELS = ["1–4 atoms", "16 atoms", "64 atoms"]


def _canvas(title, note, count=1):
    fig, axes = plt.subplots(1, count, figsize=(10.4, 4.7), squeeze=False)
    fig.subplots_adjust(left=0.095, right=0.97, top=0.75, bottom=0.2, wspace=0.28)
    fig.text(0.063, 0.893, title, fontsize=17, weight="bold", color=INK)
    fig.text(0.064, 0.82, note, fontsize=10.4, color="#4b6076")
    for ax in axes[0]:
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=9, colors=INK, length=0, pad=7)
        ax.grid(axis="y", linewidth=0.8, color="#e1e8ef")
        ax.spines[:].set_visible(False)
    return fig, axes[0]


def _finish(fig, folder, name, labels):
    fig.legend(
        handles=labels, loc="lower center", ncols=len(labels), frameon=False, fontsize=9, bbox_to_anchor=(0.52, 0.025)
    )
    fig.savefig(folder / f"{name}.png", dpi=150, facecolor="white")
    plt.close(fig)


def _bars(ax, values, names, colors, labels, decimals=2):
    pos = np.arange(len(labels))
    handles = []
    width = 0.76 / len(names)
    for i, (series, name, color) in enumerate(zip(values, names, colors, strict=True)):
        bars = ax.bar(pos + (i - (len(names) - 1) / 2) * width, series, width * 0.91, color=color, label=name)
        ax.bar_label(bars, fmt=f"%.{decimals}f", padding=4, fontsize=8.5, color=INK)
        handles.append(bars)
    ax.set_xticks(pos, labels)
    ax.set_ylim(0, np.max(values) * 1.16)
    return handles


def figures(results, output):
    """Use synchronized traces for diagnostics and plain runs for throughput."""
    folder = output / "figures"
    folder.mkdir(exist_ok=True)

    def one(group, device, size="small", search=False):
        (row,) = [
            r
            for r in results
            if r["group"] == group
            and r["device"] == device
            and r["size"] == size
            and r["search"] == search
            and (r["profile"] == group.startswith("A"))
        ]
        return row

    def best(size):
        return max((one(g, "cpu", size) for g in ("C1", "C2", "C3", "C4")), key=lambda r: r["converged_per_hour"])

    cold = [one("A1", d) for d in DEVICES]
    with (output / "original.csv").open() as f:
        original = list(csv.DictReader(f))
    fig, axes = _canvas(
        "Where the time went",
        "Left  ·  Original Si search, seconds per AP call       Right  ·  Cold replay, share of elapsed time",
        2,
    )
    times = [float(r["elapsed_seconds"]) for r in original]
    axes[0].bar(np.arange(1, 11), times, color=[AMBER] + [BLUE] * 9)
    axes[0].set_xticks(np.arange(1, 11))
    axes[0].set_ylim(0, max(times) * 1.2)
    axes[0].text(1, max(times) + 5, f"{max(times):.2f} s", ha="center", fontsize=9)
    axes[0].text(
        6.5, max(times) * 0.48, f"Calls 2–10\nMedian {statistics.median(times[1:]):.2f} s", ha="center", color=INK
    )
    bottom = np.zeros(2)
    segments = []
    for field, label, color in (
        ("10_jit", "JIT", AMBER),
        ("08_model", "Model", GOLD),
        ("05_import", "Imports", BLUE),
        ("09_init", "Calculator", JADE),
        ("12_fire", "FIRE / runner", "#9165ab"),
        ("", "Other", "#cad5df"),
    ):
        heights = np.array([r[field] / r["elapsed_s"] * 100 for r in cold]) if field else 100 - bottom
        segments.append(axes[1].bar([0, 1], heights, 0.53, bottom=bottom, label=label, color=color))
        bottom += heights
    axes[1].set_xticks([0, 1], [f"{d.upper()}   {r['elapsed_s']:.1f} s" for d, r in zip(DEVICES, cold, strict=True)])
    axes[1].set_yticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
    _finish(fig, folder, "time-breakdown", segments)

    fig, axes = _canvas(
        "Cache state and first-candidate latency",
        "Worker loop in seconds  ·  Same frozen Si input  ·  A4 shows the median of three runs",
        2,
    )
    handles = []
    for ax, device, color in zip(axes, DEVICES, (BLUE, JADE), strict=True):
        values = [one(g, device)["loop_s"] for g in ("A1", "A2", "A3")]
        values.append(statistics.median(one("A4" + s, device)["loop_s"] for s in "abc"))
        handles += _bars(ax, [values], [device.upper()], [color], ["Neither", "Model only", "JIT only", "Both"])
    _finish(fig, folder, "cold-vs-warm", handles)

    fig, (ax,) = _canvas(
        "Larger chunks amortize AP startup",
        "Seconds for 10 attempts  ·  Warm caches, one thread  ·  Dashed series use new random inputs",
    )
    handles = []
    for device, color in zip(DEVICES, (BLUE, JADE), strict=True):
        for search, style in ((False, "-"), (True, "--")):
            y = [one(f"B{i}", device, search=search)["loop_s"] for i in range(1, 5)]
            label = f"{device.upper()}  {'AIRSS' if search else 'fixed'}"
            handles += ax.plot(
                [1, 2, 5, 10], y, ls=style, marker="s" if search else "o", label=label, color=color, lw=2
            )
    ax.set_xticks([1, 2, 5, 10], ["1 per AP", "2", "5", "10 per AP"])
    ax.set_ylim(bottom=0)
    _finish(fig, folder, "chunk-size", handles)

    fig, (ax,) = _canvas(
        "CPU scaling by structure size",
        "Speedup over one thread  ·  Warm fixed replay  ·  Labels show OpenMP / MKL threads",
    )
    values = [[one("C1", "cpu", s)["loop_s"] / one(f"C{i}", "cpu", s)["loop_s"] for s in SIZES] for i in range(1, 5)]
    handles = _bars(ax, values, ["1 / 1", "2 / 1", "4 / 1", "4 / 4"], [BLUE, JADE, AMBER, "#8856a7"], LABELS)
    ax.axhline(1, color=INK, ls=":", lw=1)
    _finish(fig, folder, "cpu-scaling", handles)

    fig, (ax,) = _canvas(
        "CPU and CUDA on identical inputs",
        "Seconds per attempt  ·  10 structures per size  ·  Warm caches, profiling disabled",
    )
    values = [
        [one("C1", "cpu", s)["seconds_per_attempt"] for s in SIZES],
        [best(s)["seconds_per_attempt"] for s in SIZES],
        [one("D", "cuda", s)["seconds_per_attempt"] for s in SIZES],
    ]
    handles = _bars(ax, values, ["CPU 1 / 1", "CPU best tested", "CUDA"], [BLUE, AMBER, JADE], LABELS)
    _finish(fig, folder, "cpu-vs-gpu", handles)

    fig, (ax,) = _canvas(
        "Sustained throughput",
        "Converged structures per hour  ·  Observed rate during repeated fixed replay  ·  One process",
    )
    values = [[one("E", d, s)["converged_per_hour"] for s in SIZES] for d in DEVICES]
    handles = _bars(ax, values, ["CPU", "CUDA"], [BLUE, JADE], LABELS, 0)
    _finish(fig, folder, "throughput", handles)
