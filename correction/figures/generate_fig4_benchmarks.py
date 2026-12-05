#!/usr/bin/env python3
"""
Generate Fig. 4: Two-panel IEEE experimental results plot directly from saved JSON benchmarks:
  (a) Paillier aggregation and decryption time across N = 100..50,000
  (b) Pooled confirmation latency distributions by submission batch size C
"""

import json
import os
import statistics
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT_DIR = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(ROOT, "backend/benchmarks/tally_benchmark_results.json")) as f:
    tally_data = json.load(f)

runs = []
for trial in (1, 2, 3):
    with open(os.path.join(ROOT, f"backend/benchmarks/fabric-live-local-trial-{trial}.json")) as f:
        runs.append(json.load(f)["fabric_throughput"])

plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Helvetica"]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 4.4))
fig.subplots_adjust(wspace=0.28)

# Panel (a): Paillier aggregation and decryption
voters = [d["voters"] for d in tally_data]
paillier = [d["paillier_tally_ms"] for d in tally_data]

ax1.plot(voters, paillier, marker="o", lw=2.2, ms=6.5, color="#1D4E89")

ax1.set_xscale("log")
ax1.set_xticks(voters)
ax1.set_xticklabels(["100", "500", "1k", "5k", "10k", "25k", "50k"], fontsize=8.8)
ax1.set_ylim(0, 1650)
ax1.set_xlabel("Electorate Size (N, log scale)", fontsize=10, fontweight="bold", color="#1E293B")
ax1.set_ylabel("Aggregation and Decryption (ms)", fontsize=10, fontweight="bold", color="#1E293B")
ax1.set_title("(a) Homomorphic Tally Scaling (K = 1 Binary)", fontsize=10.8, fontweight="bold", color="#1E293B", pad=10)
ax1.grid(True, which="both", linestyle="--", alpha=0.35)
ax1.spines["top"].set_visible(False)
ax1.spines["right"].set_visible(False)

# Panel (b): Pooled confirmation latency from all three Fabric trials
batch_sizes = [row["c"] for row in runs[0]]
batches = list(zip(*runs, strict=True))
assert all(all(row["c"] == size for row in batch)
           for size, batch in zip(batch_sizes, batches))
samples = [[ms / 1000 for row in batch for ms in row["raw_latencies_ms"]]
           for batch in batches]
positions = list(range(1, len(batch_sizes) + 1))
p95 = [statistics.quantiles(group, n=20, method="inclusive")[18] for group in samples]

ax2.boxplot(
    samples, positions=positions, widths=0.52, patch_artist=True,
    boxprops={"facecolor": "#DBEAFE", "edgecolor": "#1D4E89", "linewidth": 1.4},
    whiskerprops={"color": "#1D4E89"},
    capprops={"color": "#1D4E89"},
    medianprops={"color": "#172554", "linewidth": 1.8},
    flierprops={"marker": "o", "markerfacecolor": "none", "markeredgecolor": "#64748B",
                "markersize": 3, "alpha": 0.7},
)
ax2.scatter([x + 0.19 for x in positions], p95, s=33, marker="D",
            color="#B45309", edgecolors="white", linewidths=0.5, zorder=4, label="P95")
ax2.set_xticks(positions)
ax2.set_xticklabels([f"{size}\n(n = {len(group)})" for size, group in zip(batch_sizes, samples)],
                   fontsize=9.2)
ax2.set_xlabel("Submission Batch Size (C)", fontsize=10, fontweight="bold", color="#1E293B")
ax2.set_ylabel("Confirmation Latency (s)", fontsize=10, fontweight="bold", color="#1E293B")
ax2.margins(y=0.12)
ax2.grid(axis="y", linestyle="--", alpha=0.35)
ax2.spines["top"].set_visible(False)
ax2.spines["right"].set_visible(False)
ax2.legend(frameon=False, loc="upper left", fontsize=9)
ax2.set_title("(b) Live Fabric Confirmation Latency", fontsize=10.8,
              fontweight="bold", color="#1E293B", pad=10)

pdf_path = os.path.join(OUT_DIR, "fig4-benchmarks.pdf")
png_path = os.path.join(OUT_DIR, "fig4-benchmarks.png")
fig.savefig(pdf_path, bbox_inches="tight", pad_inches=0.08, facecolor="white")
fig.savefig(png_path, dpi=300, bbox_inches="tight", pad_inches=0.08, facecolor="white")
plt.close(fig)
print(f"Saved {pdf_path} and {png_path}")
