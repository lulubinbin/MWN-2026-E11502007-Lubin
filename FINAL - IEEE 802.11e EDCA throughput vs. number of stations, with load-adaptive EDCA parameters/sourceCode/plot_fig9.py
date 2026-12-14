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

STATION_COUNTS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16]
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
    n_stas: int,
    seed: int,
    run: int,
    per_stream_kbps: float,
    sim_time: float,
    warmup_time: float,
    use_adaptive_edca: bool,
) -> tuple[int, int, int, dict[str, float]]:
    adaptive_str = "true" if use_adaptive_edca else "false"
    cmd = [
        "./ns3",
        "run",
        "--no-build",
        (
            f"fig9-edca-throughput --nStas={n_stas} --perStreamKbps={per_stream_kbps} "
            f"--simTime={sim_time} --warmupTime={warmup_time} --seed={seed} --run={run} "
            f"--useAdaptiveEdca={adaptive_str}"
        ),
    ]
    try:
        proc = subprocess.run(cmd, cwd=NS3_DIR, text=True, capture_output=True, check=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"ns-3 failed ({exc.returncode}) for nStas={n_stas}, seed={seed}, run={run}\n"
            f"STDOUT:\n{exc.stdout}\nSTDERR:\n{exc.stderr}"
        ) from exc

    results = {
        m.group(1): float(m.group(2))
        for line in proc.stdout.splitlines()
        if (m := LINE_RE.match(line))
    }
    if len(results) != len(ACS):
        raise RuntimeError(
            f"Unexpected output for nStas={n_stas}, seed={seed}, run={run}:\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    return n_stas, seed, run, results


def compute_stats(values: list[float]) -> tuple[float, float, float]:
    n = len(values)
    mean_val = statistics.fmean(values)
    if n < 2:
        return mean_val, 0.0, 0.0
    std_val = statistics.stdev(values)
    ci95 = 1.96 * (std_val / math.sqrt(n))
    return mean_val, std_val, ci95


def load_summary_csv(csv_path: Path) -> dict[int, dict[str, tuple[float, float]]]:
    loaded: dict[int, dict[str, tuple[float, float]]] = {}
    with csv_path.open("r", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            n = int(row["n_stas"])
            loaded[n] = {}
            for ac in ACS:
                mean_val = float(row[f"{ac}_mean"])
                ci95_val = float(row[f"{ac}_ci95"])
                loaded[n][ac] = (mean_val, ci95_val)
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
    x_vals = STATION_COUNTS
    offered_line = [n * 1.0 for n in x_vals]
    plt.plot(x_vals, offered_line, linestyle="--", color="black", linewidth=1.0, label="Total offer per AC (1 Mb/s x N)")

    palette = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd"]
    markers = ["o", "s", "^", "D"]

    for idx, (csv_path, lbl) in enumerate(zip(csv_paths, series_labels)):
        data = load_summary_csv(csv_path)
        xs = sorted(data.keys())
        ys = [data[n][ac][0] for n in xs]
        cis = [data[n][ac][1] for n in xs]
        y_low = [max(0.0, m - c) for m, c in zip(ys, cis)]
        y_high = [m + c for m, c in zip(ys, cis)]

        color = palette[idx % len(palette)]
        marker = markers[idx % len(markers)]
        plt.plot(xs, ys, marker=marker, color=color, linewidth=1.6, label=lbl)
        plt.fill_between(xs, y_low, y_high, color=color, alpha=0.16)

    plt.title(f"{ac} Comparison across Runs (Mean ± 95% CI)")
    plt.xlabel("Number of transmitting stations, each offering 4 x 1 Mb/s (4 Mb/s)")
    plt.ylabel(f"{ac} Throughput (Mb/s)")
    plt.xticks(x_vals)
    plt.xlim(0.5, 16.5)
    plt.ylim(bottom=0)
    plt.grid(True, linestyle=":", alpha=0.6)
    plt.legend(loc="best")
    plt.tight_layout()
    plt.savefig(out_png, dpi=300)
    print(f"Saved comparison plot to {out_png.resolve()}")
    plt.show()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run N>=100 random-seed replications of IEEE 802.11e Figure 9 in ns-3."
    )
    parser.add_argument("--runs", type=int, default=100, help="Runs per station count (minimum 100).")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 1), help="Parallel workers.")
    parser.add_argument("--per-stream-kbps", type=float, default=1000.0, help="Offered rate per AC per STA in kb/s.")
    parser.add_argument("--sim-time", type=float, default=10.0, help="Simulation duration (s).")
    parser.add_argument("--warmup-time", type=float, default=1.0, help="Warmup duration (s).")
    parser.add_argument("--use-adaptive-edca", action="store_true", help="Enable station-count-adaptive EDCA.")
    parser.add_argument("--prefix", type=str, default="fig9", help="Output filename prefix (default: fig9).")
    parser.add_argument("--out", type=str, default="", help="Optional output PNG path.")
    parser.add_argument("--compare", nargs="+", type=Path, help="Two or more *_summary.csv files to plot together.")
    parser.add_argument("--labels", nargs="+", type=str, default=[], help="Legend labels for --compare files.")
    parser.add_argument("--ac", type=str, default="AC_VO", choices=ACS, help="AC to plot in --compare mode.")
    args = parser.parse_args()

    if args.compare:
        out_path = Path(args.out) if args.out else Path(f"compare_{args.ac.lower()}.png")
        plot_comparison(args.compare, args.labels, args.ac, out_path)
        return

    if args.runs < 100:
        raise ValueError(f"--runs must be at least 100 (got {args.runs}).")

    print("Building fig9-edca-throughput in ns-3...")
    subprocess.run(["./ns3", "build", "fig9-edca-throughput"], cwd=NS3_DIR, check=True)

    seeds = generate_random_seeds(args.runs)
    raw_data: dict[int, dict[str, list[float]]] = {
        n: {ac: [] for ac in ACS} for n in STATION_COUNTS
    }
    raw_rows: list[list[object]] = []

    total_jobs = len(STATION_COUNTS) * args.runs
    print(f"Launching {total_jobs} simulations ({args.runs} random seeds x {len(STATION_COUNTS)} station counts) using {args.workers} workers...")

    completed = 0
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [
            executor.submit(
                run_single_simulation,
                n_stas=n,
                seed=seeds[idx],
                run=idx + 1,
                per_stream_kbps=args.per_stream_kbps,
                sim_time=args.sim_time,
                warmup_time=args.warmup_time,
                use_adaptive_edca=args.use_adaptive_edca,
            )
            for n in STATION_COUNTS
            for idx in range(args.runs)
        ]

        for future in as_completed(futures):
            n_stas, seed, run, res = future.result()
            completed += 1
            offered_mbps = n_stas * (args.per_stream_kbps / 1000.0)
            raw_rows.append([n_stas, run, seed, offered_mbps, *(res[ac] for ac in ACS)])
            for ac in ACS:
                raw_data[n_stas][ac].append(res[ac])

            if completed % 100 == 0 or completed == total_jobs:
                print(f"Progress: {completed}/{total_jobs} simulations completed")

    raw_rows.sort(key=lambda r: (int(r[0]), int(r[1])))
    raw_csv_path = Path(f"{args.prefix}_raw_runs.csv")
    with raw_csv_path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["n_stas", "run", "random_seed", "offered_per_ac_mbps", *ACS])
        writer.writerows(raw_rows)
    print(f"Saved all {len(raw_rows)} individual runs to {raw_csv_path.resolve()}")

    means = {ac: [] for ac in ACS}
    cis = {ac: [] for ac in ACS}

    summary_csv_path = Path(f"{args.prefix}_summary.csv")
    with summary_csv_path.open("w", newline="") as f:
        writer = csv.writer(f)
        header = ["n_stas", "num_runs", "offered_per_ac_mbps"]
        for ac in ACS:
            header.extend([f"{ac}_mean", f"{ac}_std", f"{ac}_ci95"])
        writer.writerow(header)

        print(f"\n--- Aggregated Results (Mean ± 95% CI over {args.runs} random seeds) ---")
        for n in STATION_COUNTS:
            offered_mbps = n * (args.per_stream_kbps / 1000.0)
            row: list[object] = [n, args.runs, offered_mbps]
            summary_parts = []
            for ac in ACS:
                mean_val, std_val, ci95 = compute_stats(raw_data[n][ac])
                means[ac].append(mean_val)
                cis[ac].append(ci95)
                row.extend([f"{mean_val:.6f}", f"{std_val:.6f}", f"{ci95:.6f}"])
                summary_parts.append(f"{ac}={mean_val:.3f}±{ci95:.3f}")
            writer.writerow(row)
            print(f"nStas={n:2d} (offer={offered_mbps:5.2f} Mb/s) -> " + ", ".join(summary_parts))

    print(f"Saved summary statistics to {summary_csv_path.resolve()}")

    plt.figure(figsize=(8.0, 5.6))
    offered_line = [n * (args.per_stream_kbps / 1000.0) for n in STATION_COUNTS]
    plt.plot(
        STATION_COUNTS,
        offered_line,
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
            STATION_COUNTS,
            y_mean,
            marker=MARKERS[ac],
            color=COLORS[ac],
            linestyle="-",
            linewidth=1.6,
            label=LABELS[ac],
        )
        plt.fill_between(
            STATION_COUNTS,
            y_low,
            y_high,
            color=COLORS[ac],
            alpha=0.18,
        )

    plt.title(
        f"Throughput per AC vs. Number of Stations (802.11a EDCA, 24 Mb/s Data / 6 Mb/s Ctrl)\n"
        f"Mean ± 95% CI across {args.runs} Random-Seed Replications"
    )
    plt.xlabel("Number of transmitting stations, each offering 4 x 1 Mb/s (4 Mb/s)")
    plt.ylabel("Throughput per AC (Mb/s)")
    plt.xticks(STATION_COUNTS)
    plt.xlim(0.5, 16.5)
    plt.ylim(bottom=0)
    plt.grid(True, linestyle=":", alpha=0.6)
    plt.legend(loc="upper left")
    plt.tight_layout()

    out_png = Path(args.out) if args.out else Path(f"{args.prefix}_edca_throughput.png")
    plt.savefig(out_png, dpi=300)
    print(f"Saved plot to {out_png.resolve()}")
    plt.show()


if __name__ == "__main__":
    main()