"""
QoR Regression Detector
Loads last 2 run JSONs, flags metrics degraded >5%
"""
import json, os, glob, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def load_last_runs(n=2):
    files = sorted(glob.glob("db/qor_*.json"), key=os.path.getmtime)
    runs = []
    for f in files[-n:]:
        with open(f) as fp:
            runs.append(json.load(fp))
    return runs

def compare_runs(runs):
    if len(runs) < 2:
        print("Need at least 2 runs to compare.")
        return True

    prev, curr = runs[0], runs[1]
    print(f"\nComparing runs:")
    print(f"  Prev: {prev['run_id'][:8]} @ {prev['timestamp'][:19]}")
    print(f"  Curr: {curr['run_id'][:8]} @ {curr['timestamp'][:19]}")
    print()

    metrics = {
        "cells":   {"higher_is_bad": True,  "threshold": 5.0},
        "wns":     {"higher_is_bad": False, "threshold": 5.0},  # more negative = worse
        "power_W": {"higher_is_bad": True,  "threshold": 5.0},
    }

    regressions = []
    for metric, cfg in metrics.items():
        if metric not in prev or metric not in curr:
            print(f"  {metric:12s}: N/A (missing in one run)")
            continue

        p_val = prev[metric]
        c_val = curr[metric]

        if p_val == 0:
            pct = 0.0
        else:
            pct = (c_val - p_val) / abs(p_val) * 100

        # Determine if regression
        if cfg["higher_is_bad"]:
            regressed = pct > cfg["threshold"]
        else:
            regressed = pct < -cfg["threshold"]

        status = "❌ REGRESSION" if regressed else "✅ OK"
        print(f"  {metric:12s}: {p_val:.4f} → {c_val:.4f} ({pct:+.1f}%) {status}")

        if regressed:
            regressions.append(metric)

    print()
    if regressions:
        print(f"REGRESSIONS DETECTED: {regressions}")
        return False
    else:
        print("No regressions detected!")
        return True

def plot_trends():
    """Plot QoR trends over all runs"""
    files = sorted(glob.glob("db/qor_*.json"), key=os.path.getmtime)
    if len(files) < 2:
        print("Not enough runs to plot trends.")
        return

    runs, cells_list, wns_list, power_list = [], [], [], []
    for f in files:
        with open(f) as fp:
            d = json.load(fp)
        runs.append(d['run_id'][:8])
        cells_list.append(d.get('cells', 0))
        wns_list.append(d.get('wns', 0))
        power_list.append(d.get('power_W', 0) * 1000)  # mW

    fig, axes = plt.subplots(3, 1, figsize=(10, 8))
    fig.suptitle('QoR Trends Across Runs', fontsize=14, fontweight='bold')

    axes[0].plot(runs, cells_list, 'bo-', linewidth=2, markersize=8)
    axes[0].set_ylabel('Cell Count')
    axes[0].set_title('Area (cells)')
    axes[0].grid(True, alpha=0.3)

    axes[1].plot(runs, wns_list, 'go-', linewidth=2, markersize=8)
    axes[1].axhline(y=0, color='r', linestyle='--', alpha=0.5, label='Timing boundary')
    axes[1].set_ylabel('WNS (ns)')
    axes[1].set_title('Timing (WNS)')
    axes[1].legend()
    axes[1].grid(True, alpha=0.3)

    axes[2].plot(runs, power_list, 'ro-', linewidth=2, markersize=8)
    axes[2].set_ylabel('Power (mW)')
    axes[2].set_title('Power')
    axes[2].grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig('db/qor_trends.png', dpi=150, bbox_inches='tight')
    print("Trend plot saved: db/qor_trends.png")

if __name__ == "__main__":
    runs = load_last_runs(2)
    ok = compare_runs(runs)
    plot_trends()
    sys.exit(0 if ok else 1)
