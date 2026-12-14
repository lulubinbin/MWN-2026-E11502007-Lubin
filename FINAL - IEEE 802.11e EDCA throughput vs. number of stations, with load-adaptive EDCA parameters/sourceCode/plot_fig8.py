import argparse
import csv
import math
import os
import re
import secrets
import statistics
import subprocess
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import matplotlib.pyplot as plt

# X-axis ticks visible in Figure 8 (offered traffic per AC in Mb/s)
OFFERED_RATES = [0.0, 1.5, 3.0, 4.5, 6.0, 7.5, 9.0, 12.0, 15.0, 18.0, 24.0, 30.0]
ACS = ["AC_VO", "AC_VI", "AC_BE", "AC_BK"]
LABELS = {
    "AC_VO": "AC_VO (voice)",
    "AC_VI": "AC_VI (video)",
    "AC_BE": "AC_BE (best effort)",
    "AC_BK": "AC_BK (background)",
}
MARKERS = {
    "AC_VO": "x",
    "AC_VI": "o",
    "AC_BE": "+",
    "AC_BK": "d",
}
COLORS = {
    "AC_VO": "#1f77b4",
    "AC_VI": "#ff7f0e",
    "AC_BE": "#2ca02c",
    "AC_BK": "#d62728",
}

NS3_DIR = Path("/opt/homebrew/Cellar/ns-allinone-3.48/ns-3.48")
LINE_RE = re.compile(r"^\s*(AC_(?:VO|VI|BE|BK))\s+throughput:\s+([0-9]+(?:\.[0-9]+)?)\s+Mb/s\s*$")


def generate_random_seeds(num_runs: int) -> list[int]:
    seeds: set[int] = set()
    while len(seeds) < num_runs:
        seeds.add(secrets.randbelow(2**31 - 1) + 1)
    return list(seeds)


def run_single_simulation(
    offered_mbps: float,
    seed: int,
    run: int,
    sim_time: float,
    warmup_time: float,
    use_adaptive_edca: bool,
) -> tuple[float, int, int, dict[str, float]]:
    adaptive_str = "true" if use_adaptive_edca else "false"
    cmd = [
        "./ns3",
        "run",
        "--no-build",
        (
            f"fig8-edca-throughput --offeredPerAcMbps={offered_mbps} "
            f"--simTime={sim_time} --warmupTime={warmup_time} --seed={seed} --run={run} "
            f"--useAdaptiveEdca={adaptive_str}"
        ),
    ]
    try:
        proc = subprocess.run(cmd, cwd=NS3_DIR, text=True, capture_output=True, check=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"ns-3 failed ({exc.returncode}) for offeredPerAcMbps={offered_mbps}, seed={seed}, run={run}\n"
            f"STDOUT:\n{exc.stdout}\nSTDERR:\n{exc.stderr}"
        ) from exc

    results = {
        m.group(1): float(m.group(2))
        for line in proc.stdout.splitlines()
        if (m := LINE_RE.match(line))
    }
    if len(results) != len(ACS):
        raise RuntimeError(
            f"Unexpected output for offeredPerAcMbps={offered_mbps}, seed={seed}, run={run}:\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    return offered_mbps, seed, run, results


def compute_stats(values: list[float]) -> tuple[float, float, float]:
    n = len(values)
    mean_val = statistics.fmean(values)
    if n < 2:
        return mean_val, 0.0, 0.0
    std_val = statistics.stdev(values)
    ci95 = 1.96 * (std_val / math.sqrt(n))
    return mean_val, std_val, ci95


def load_summary_csv(csv_path: Path) -> dict[float, dict[str, tuple[float, float]]]:
    loaded: dict[float, dict[str, tuple[float, float]]] = {}
    with csv_path.open("r", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rate = float(row["offered_per_ac_mbps"])
            loaded[rate] = {}
            for ac in ACS:
                mean_val = float(row[f"{ac}_mean"])
                ci95_val = float(row[f"{ac}_ci95"])
                loaded[rate][ac] = (mean_val, ci95_val)
    return dict(sorted(loaded.items()))


def plot_comparison(
    csv_paths: list[Path],
    series_labels: list[str],
    ac: str,
    out_png: Path,
) -> None:
    if len(series_labels) != len(csv_paths):
        series_labels = [p.stem for p in csv_paths]

    plt.figure(figsize=(8.0, 5.6))
    plt.plot(
        OFFERED_RATES,
        OFFERED_RATES,
        linestyle="--",
        color="black",
        linewidth=1.0,
        label="Total offer per AC",
    )

    palette = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd"]
    markers = ["o", "s", "^", "D"]

    for idx, (csv_path, lbl) in enumerate(zip(csv_paths, series_labels)):
        data = load_summary_csv(csv_path)
        xs = sorted(data.keys())
        ys = [data[r][ac][0] for r in xs]
        cis = [data[r][ac][1] for r in xs]
        y_low = [max(0.0, m - c) for m, c in zip(ys, cis)]
        y_high = [m + c for m, c in zip(ys, cis)]

        color = palette[idx % len(palette)]
        marker = markers[idx % len(markers)]
        plt.plot(xs, ys, marker=marker, color=color, linewidth=1.6, label=lbl)
        plt.fill_between(xs, y_low, y_high, color=color, alpha=0.16)

    plt.title(f"Figure 8 — {ac} Comparison across Runs (Mean ± 95% CI)")
    plt.xlabel("Offered traffic per AC (3 streams each) (Mb/s)")
    plt.ylabel(f"{ac} Throughput (Mb/s)")
    plt.xticks([0, 3, 6, 9, 12, 15, 18, 24, 30])
    plt.xlim(0, 30)
    plt.ylim(0, 14)
    plt.grid(True, linestyle=":", alpha=0.6)
    plt.legend(loc="best")
    plt.tight_layout()
    plt.savefig(out_png, dpi=300)
    print(f"Saved comparison plot to {out_png.resolve()}")
    plt.show()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run N>=100 random-seed replications of IEEE 802.11e Figure 8 in ns-3."
    )
    parser.add_argument("--runs", type=int, default=100, help="Runs per offered rate (minimum 100).")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 1), help="Parallel workers.")
    parser.add_argument("--sim-time", type=float, default=10.0, help="Simulation duration (s).")
    parser.add_argument("--warmup-time", type=float, default=1.0, help="Warmup duration (s).")
    parser.add_argument("--use-adaptive-edca", action="store_true", help="Enable station-count-adaptive EDCA.")
    parser.add_argument("--prefix", type=str, default="fig8_baseline", help="Output filename prefix.")
    parser.add_argument("--out", type=str, default="", help="Optional output PNG path.")
    parser.add_argument("--compare", nargs="+", type=Path, help="Two or more *_summary.csv files to plot together.")
    parser.add_argument("--labels", nargs="+", type=str, default=[], help="Legend labels for --compare files.")
    parser.add_argument("--ac", type=str, default="AC_VO", choices=ACS, help="AC to plot in --compare mode.")
    args = parser.parse_args()

    if args.compare:
        out_path = Path(args.out) if args.out else Path(f"fig8_compare_{args.ac.lower()}.png")
        plot_comparison(args.compare, args.labels, args.ac, out_path)
        return

    if args.runs < 100:
        raise ValueError(f"--runs must be at least 100 (got {args.runs}).")

    print("Building fig8-edca-throughput in ns-3...")
    subprocess.run(["./ns3", "build", "fig8-edca-throughput"], cwd=NS3_DIR, check=True)

    seeds = generate_random_seeds(args.runs)
    raw_data: dict[float, dict[str, list[float]]] = {
        rate: {ac: [] for ac in ACS} for rate in OFFERED_RATES
    }
    raw_rows: list[list[object]] = []

    total_jobs = len(OFFERED_RATES) * args.runs
    print(
        f"Launching {total_jobs} simulations ({args.runs} random seeds x {len(OFFERED_RATES)} offered rates) "
        f"using {args.workers} workers..."
    )

    completed = 0
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [
            executor.submit(
                run_single_simulation,
                offered_mbps=rate,
                seed=seeds[idx],
                run=idx + 1,
                sim_time=args.sim_time,
                warmup_time=args.warmup_time,
                use_adaptive_edca=args.use_adaptive_edca,
            )
            for rate in OFFERED_RATES
            for idx in range(args.runs)
        ]

        for future in as_completed(futures):
            rate, seed, run, res = future.result()
            completed += 1
            raw_rows.append([rate, run, seed, *(res[ac] for ac in ACS)])
            for ac in ACS:
                raw_data[rate][ac].append(res[ac])

            if completed % 100 == 0 or completed == total_jobs:
                print(f"Progress: {completed}/{total_jobs} simulations completed")

    raw_rows.sort(key=lambda r: (float(r[0]), int(r[1])))
    raw_csv_path = Path(f"{args.prefix}_raw_runs.csv")
    with raw_csv_path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["offered_per_ac_mbps", "run", "random_seed", *ACS])
        writer.writerows(raw_rows)
    print(f"Saved all {len(raw_rows)} individual runs to {raw_csv_path.resolve()}")

    means = {ac: [] for ac in ACS}
    cis = {ac: [] for ac in ACS}

    summary_csv_path = Path(f"{args.prefix}_summary.csv")
    with summary_csv_path.open("w", newline="") as f:
        writer = csv.writer(f)
        header = ["offered_per_ac_mbps", "num_runs"]
        for ac in ACS:
            header.extend([f"{ac}_mean", f"{ac}_std", f"{ac}_ci95"])
        writer.writerow(header)

        print(f"\n--- Aggregated Results (Mean ± 95% CI over {args.runs} random seeds) ---")
        for rate in OFFERED_RATES:
            row: list[object] = [rate, args.runs]
            summary_parts = []
            for ac in ACS:
                mean_val, std_val, ci95 = compute_stats(raw_data[rate][ac])
                means[ac].append(mean_val)
                cis[ac].append(ci95)
                row.extend([f"{mean_val:.6f}", f"{std_val:.6f}", f"{ci95:.6f}"])
                summary_parts.append(f"{ac}={mean_val:.3f}±{ci95:.3f}")
            writer.writerow(row)
            print(f"Offered={rate:4.1f} Mb/s -> " + ", ".join(summary_parts))

    print(f"Saved summary statistics to {summary_csv_path.resolve()}")

    plt.figure(figsize=(8.0, 5.6))
    plt.plot(
        OFFERED_RATES,
        OFFERED_RATES,
        linestyle="--",
        color="black",
        linewidth=1.0,
        label="Total offer per AC",
    )

    for ac in ACS:
        y_mean = means[ac]
        y_ci = cis[ac]
        y_low = [max(0.0, m - c) for m, c in zip(y_mean, y_ci)]
        y_high = [m + c for m, c in zip(y_mean, y_ci)]

        plt.plot(
            OFFERED_RATES,
            y_mean,
            marker=MARKERS[ac],
            color=COLORS[ac],
            linestyle="-",
            linewidth=1.6,
            label=LABELS[ac],
        )
        plt.fill_between(
            OFFERED_RATES,
            y_low,
            y_high,
            color=COLORS[ac],
            alpha=0.18,
        )

    plt.title(
        f"Throughput per AC (802.11a EDCA, 1 AP -> 3 STAs, 24 Mb/s Data / 6 Mb/s Ctrl)\n"
        f"Mean ± 95% CI across {args.runs} Random-Seed Replications"
    )
    plt.xlabel("Offered traffic per AC (3 streams each) (Mb/s)")
    plt.ylabel("Throughput per AC (3 streams each) (Mb/s)")
    plt.xticks([0, 3, 6, 9, 12, 15, 18, 24, 30])
    plt.xlim(0, 30)
    plt.ylim(0, 14)
    plt.grid(True, linestyle=":", alpha=0.6)
    plt.legend(loc="upper left")
    plt.tight_layout()

    out_png = Path(args.out) if args.out else Path(f"{args.prefix}_edca_throughput.png")
    plt.savefig(out_png, dpi=300)
    print(f"Saved plot to {out_png.resolve()}")
    plt.show()


if __name__ == "__main__":
    main()