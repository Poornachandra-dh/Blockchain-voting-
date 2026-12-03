#!/usr/bin/env python3
"""
Generate Fig. 4: Two-panel IEEE experimental results plot directly from saved JSON benchmarks:
  (a) Paillier aggregation and decryption time across N = 100..50,000
  (b) End-to-end throughput (TPS) and mean latency (ms) by submission batch size C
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

# ── Panel (b): Live Fabric Throughput & Mean Latency vs Concurrency ───
conc = [d["c"] for d in runs[0]]
batches = list(zip(*runs, strict=True))
assert all(all(row["c"] == c for row in batch) for c, batch in zip(conc, batches))
rates = [[row["tps"] for row in batch] for batch in batches]
tps = [statistics.mean(rate) for rate in rates]
spread = [[mean - min(rate) for mean, rate in zip(tps, rates)],
          [max(rate) - mean for mean, rate in zip(tps, rates)]]
lat = [statistics.mean(value for row in batch for value in row["raw_latencies_ms"]) for batch in batches]
x_idx = range(len(conc))

l1 = ax2.errorbar(x_idx, tps, yerr=spread, capsize=4, marker="o", lw=2.2, ms=6.8, color="#15803D", label="Throughput (trial mean and range)")
ax2.set_xticks(list(x_idx))
ax2.set_xticklabels([str(c) for c in conc], fontsize=9.2)
ax2.set_xlabel("Fabric Submission Batch Size (C)", fontsize=10, fontweight="bold", color="#1E293B")
ax2.set_ylabel("Throughput (TPS)", fontsize=10, fontweight="bold", color="#15803D")
ax2.tick_params(axis="y", labelcolor="#15803D")
ax2.set_ylim(0, 4.0)
ax2.grid(True, linestyle="--", alpha=0.35)
ax2.spines["top"].set_visible(False)

for xi, t in zip(x_idx, tps):
    ax2.annotate(f"{t:.2f}", xy=(xi, t), xytext=(0, 8), textcoords="offset points",
                 ha="center", fontsize=8.2, fontweight="bold", color="#15803D")

ax2_r = ax2.twinx()
l2 = ax2_r.plot(x_idx, lat, marker="^", lw=2.0, ls="--", ms=6.5, color="#B85D19", label="Mean Latency (ms)")
ax2_r.set_ylabel("Mean Confirmation Latency (ms)", fontsize=10, fontweight="bold", color="#B85D19")
ax2_r.tick_params(axis="y", labelcolor="#B85D19")
ax2_r.set_ylim(0, 3000)
ax2_r.spines["top"].set_visible(False)

lines = [l1, *l2]
labels = [l.get_label() for l in lines]
ax2.legend(lines, labels, frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=8.6, loc="upper left")
ax2.set_title("(b) Live Fabric 2.5 Throughput & Latency", fontsize=10.8, fontweight="bold", color="#1E293B", pad=10)

pdf_path = os.path.join(OUT_DIR, "fig4-benchmarks.pdf")
png_path = os.path.join(OUT_DIR, "fig4-benchmarks.png")
fig.savefig(pdf_path, bbox_inches="tight", pad_inches=0.08, facecolor="white")
fig.savefig(png_path, dpi=300, bbox_inches="tight", pad_inches=0.08, facecolor="white")
plt.close(fig)
print(f"Saved {pdf_path} and {png_path}")
