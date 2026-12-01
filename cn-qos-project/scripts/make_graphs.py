#!/usr/bin/env python3
"""Create all report graphs from the measured CSV files in results/.

Usage:  python3 scripts/make_graphs.py        (needs: pip install matplotlib)
Output: results/graphs/*.png
"""
import csv
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.environ.get("QOS_RES", os.path.join(ROOT, "results"))
OUT = os.path.join(RES, "graphs")
CLASSES = ["High", "Medium", "Low"]
COL = {"Baseline": "#9aa5b1", "QoS Enabled": "#1f77b4"}


def read(name):
    path = os.path.join(RES, name)
    return list(csv.DictReader(open(path))) if os.path.exists(path) else None


def num(x):
    f = float(x)
    return int(f) if f == int(f) else f


def primary_load(rows):
    loads = sorted({num(r["offered_per_class_mbps"]) for r in rows})
    return loads[len(loads) // 2]


def grouped_bars(plt, rows, value_key, ylabel, title, fname, log=False, offered=None):
    scen = [s for s in ("Baseline", "QoS Enabled") if any(r["scenario"] == s for r in rows)]
    width = 0.8 / len(scen)
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    for i, s in enumerate(scen):
        vals = [float(next(r[value_key] for r in rows if r["scenario"] == s and r["traffic_class"] == c))
                for c in CLASSES]
        xs = [j + (i - (len(scen) - 1) / 2) * width for j in range(len(CLASSES))]
        bars = ax.bar(xs, vals, width, label=s, color=COL[s])
        for b, v in zip(bars, vals):
            ax.annotate(f"{v:.2f}", (b.get_x() + b.get_width() / 2, b.get_height()),
                        ha="center", va="bottom", fontsize=8)
    if offered:
        ax.axhline(offered, color="red", linestyle="--", linewidth=1, label=f"Offered per class ({offered:g} Mbps)")
    if log:
        ax.set_yscale("log")
    ax.set_xticks(range(len(CLASSES)))
    ax.set_xticklabels([f"{c}\n(UDP {5001 + i})" for i, c in enumerate(CLASSES)])
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(axis="y", alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, fname), dpi=150)
    plt.close(fig)
    print("  wrote", fname)


def timeline_axes(ax, tl, title):
    xs = [int(r["second"]) for r in tl]
    for key, lab in (("high_mbps", "High (UDP 5001)"), ("medium_mbps", "Medium (UDP 5002)"),
                     ("low_mbps", "Low (UDP 5003)")):
        ax.plot(xs, [float(r[key]) for r in tl], marker="o", markersize=3, label=lab)
    ax.set_ylabel("Received Mbps")
    ax.set_title(title, fontsize=10)
    ax.grid(alpha=0.3)


def main():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        sys.exit("matplotlib missing:  pip install matplotlib")
    os.makedirs(OUT, exist_ok=True)

    thr = read("throughput_results.csv")
    if thr:
        p = primary_load(thr)
        f = lambda rows: [r for r in rows if num(r["offered_per_class_mbps"]) == p]
        grouped_bars(plt, f(thr), "throughput_mbps", "Throughput (Mbps)",
                     f"Throughput per class at {p} Mbps offered per class", "throughput_comparison.png",
                     offered=p)
        lat = read("latency_results.csv")
        if lat:
            vals = [float(r["avg_latency_ms"]) for r in f(lat) if float(r["avg_latency_ms"]) > 0]
            log = bool(vals) and max(vals) / min(vals) > 50
            grouped_bars(plt, f(lat), "avg_latency_ms",
                         "Average one-way latency (ms)" + (" - log scale" if log else ""),
                         f"Latency per class at {p} Mbps offered per class", "latency_comparison.png", log=log)
        loss = read("packet_loss_results.csv")
        if loss:
            grouped_bars(plt, f(loss), "loss_pct", "Packet loss (%)",
                         f"Packet loss per class at {p} Mbps offered per class", "packet_loss_comparison.png")

    sweep = read("load_sweep_summary.csv")
    if sweep:
        panels = [("total_throughput_mbps", "Total delivered throughput (Mbps)", False),
                  ("high_latency_ms", "High-priority latency (ms, log)", True),
                  ("overall_loss_pct", "Overall packet loss (%)", False),
                  ("jains_index", "Jain's Fairness Index", False)]
        fig, axes = plt.subplots(2, 2, figsize=(10, 7))
        for ax, (key, lab, log) in zip(axes.flat, panels):
            for s in ("Baseline", "QoS Enabled"):
                pts = sorted((float(r["total_offered_mbps"]), float(r[key])) for r in sweep if r["scenario"] == s)
                if pts:
                    ax.plot([x for x, _ in pts], [y for _, y in pts], marker="o", label=s, color=COL[s])
            if log:
                ax.set_yscale("log")
            ax.axvline(10, color="red", linestyle=":", linewidth=1)
            ax.set_xlabel("Total offered load (Mbps)  [dotted line = 10 Mbps bottleneck]")
            ax.set_ylabel(lab)
            ax.grid(alpha=0.3)
            ax.legend(fontsize=8)
        fig.suptitle("Load sweep: Baseline vs QoS")
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, "load_sweep.png"), dpi=150)
        plt.close(fig)
        print("  wrote load_sweep.png")

    fair = read("fairness_results.csv")
    if fair:
        p = primary_load(fair) if "offered_per_class_mbps" in fair[0] else None
        rows = [r for r in fair if p is None or num(r["offered_per_class_mbps"]) == p]
        fig, ax = plt.subplots(figsize=(4.5, 4.5))
        names = [r["scenario"] for r in rows]
        vals = [float(r["jains_fairness_index"]) for r in rows]
        bars = ax.bar(names, vals, color=[COL[n] for n in names])
        for b, v in zip(bars, vals):
            ax.annotate(f"{v:.3f}", (b.get_x() + b.get_width() / 2, v), ha="center", va="bottom")
        ax.set_ylim(0, 1.1)
        ax.set_ylabel("Jain's Fairness Index (1 = equal shares)")
        ax.set_title(f"Fairness between classes ({p} Mbps/class)")
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, "fairness_index.png"), dpi=150)
        plt.close(fig)
        print("  wrote fairness_index.png")

    on, off, ev = (read("dynamic_policy_timeline.csv"), read("dynamic_policy_timeline_monitor_off.csv"),
                   read("dynamic_policy_events.csv"))
    if on:
        fig, axes = plt.subplots(2 if off else 1, 1, figsize=(10, 7 if off else 4.5), sharex=True)
        axes = list(axes) if off else [axes]
        if off:
            timeline_axes(axes[0], off, "Controller monitor OFF (static QoS only)")
        timeline_axes(axes[-1], on, "Controller monitor ON (automatic detection and reaction)")
        top = axes[-1].get_ylim()[1]
        for e in ev or []:
            t = float(e["time_s"])
            ctrl = e["source"] == "Controller"
            axes[-1].axvline(t, color="red" if ctrl else "gray", linestyle="--")
            short = ("Controller: BLOCK Low" if "BLOCK" in e["event"] else
                     "Controller: RESTORE Low" if "RESTORE" in e["event"] else
                     "Script: queue change" if "Policy" in e["event"] else e["event"][:30])
            axes[-1].text(t + 0.3, top * 0.97, short, fontsize=8, rotation=90, va="top",
                          color="red" if ctrl else "dimgray")
        axes[-1].set_xlabel("Time (s)")
        axes[0].legend(loc="center right", fontsize=8)
        fig.suptitle("Dynamic SDN test: staged traffic (Low class overloads the link at t=8 s)")
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, "dynamic_policy_timeline.png"), dpi=150)
        plt.close(fig)
        print("  wrote dynamic_policy_timeline.png")

    if not (thr or on):
        print("No result CSVs found - run scripts/run_experiments.py first.")


if __name__ == "__main__":
    main()
