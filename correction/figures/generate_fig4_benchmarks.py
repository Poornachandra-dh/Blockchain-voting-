#!/usr/bin/env python3
"""
Generate Fig. 4: Two-panel IEEE experimental results plot directly from saved JSON benchmarks:
  (a) Tally decryption time: Exponential ElGamal (BSGS) vs. Paillier across N = 100..50,000
  (b) End-to-end throughput (TPS) and mean latency (ms) across concurrency C = 1..200
"""

import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT_DIR = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(ROOT, "backend/benchmarks/tally_benchmark_results.json")) as f:
    tally_data = json.load(f)

with open(os.path.join(ROOT, "backend/benchmarks/system_benchmark_results.json")) as f:
    sys_data = json.load(f)["throughput_evaluation"]

plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Helvetica"]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 4.4))
fig.subplots_adjust(wspace=0.28)

# ── Panel (a): ElGamal vs Paillier Tally Time ─────────────────────────
voters = [d["voters"] for d in tally_data]
elgamal = [d["elgamal_tally_ms"] for d in tally_data]
paillier = [d["paillier_tally_ms"] for d in tally_data]
speedup = [d["speedup_factor"] for d in tally_data]

ax1.plot(voters, elgamal, marker="s", lw=2.2, ms=6.5, color="#B91C1C", label="Exponential ElGamal (BSGS)")
ax1.plot(voters, paillier, marker="o", lw=2.2, ms=6.5, color="#1D4E89", label="Paillier (Proposed)")

for x, y_e, y_p, sp in zip(voters, elgamal, paillier, speedup):
    if x in (100, 10000, 50000):
        ax1.annotate(f"{sp:.2f}×", xy=(x, y_p), xytext=(0, -14), textcoords="offset points",
                     ha="center", fontsize=8.2, fontweight="bold", color="#1D4E89")

ax1.set_xscale("log")
ax1.set_xticks(voters)
ax1.set_xticklabels(["100", "500", "1k", "5k", "10k", "25k", "50k"], fontsize=8.8)
ax1.set_ylim(-55, 930)
ax1.set_xlabel("Electorate Size (N, log scale)", fontsize=10, fontweight="bold", color="#1E293B")
ax1.set_ylabel("Tally Decryption Time (ms)", fontsize=10, fontweight="bold", color="#1E293B")
ax1.set_title("(a) Homomorphic Tally Scaling (K = 1 Binary)", fontsize=10.8, fontweight="bold", color="#1E293B", pad=10)
ax1.grid(True, which="both", linestyle="--", alpha=0.35)
ax1.spines["top"].set_visible(False)
ax1.spines["right"].set_visible(False)
ax1.legend(frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=8.8, loc="upper left")

# ── Panel (b): Throughput & Mean Latency vs Concurrency ───────────────
conc = [d["concurrent_voters"] for d in sys_data]
tps = [d["tps"] for d in sys_data]
lat = [d["mean_latency_ms"] for d in sys_data]
x_idx = range(len(conc))

l1 = ax2.plot(x_idx, tps, marker="o", lw=2.2, ms=6.8, color="#15803D", label="Throughput (TPS)")
ax2.set_xticks(list(x_idx))
ax2.set_xticklabels([str(c) for c in conc], fontsize=9.2)
ax2.set_xlabel("Submitted Service Tasks (C)", fontsize=10, fontweight="bold", color="#1E293B")
ax2.set_ylabel("Throughput (TPS)", fontsize=10, fontweight="bold", color="#15803D")
ax2.tick_params(axis="y", labelcolor="#15803D")
ax2.set_ylim(0, 22)
ax2.grid(True, linestyle="--", alpha=0.35)
ax2.spines["top"].set_visible(False)

for xi, t in zip(x_idx, tps):
    ax2.annotate(f"{t:.2f}", xy=(xi, t), xytext=(0, 8), textcoords="offset points",
                 ha="center", fontsize=8.2, fontweight="bold", color="#15803D")

ax2_r = ax2.twinx()
l2 = ax2_r.plot(x_idx, lat, marker="^", lw=2.0, ls="--", ms=6.5, color="#B85D19", label="Mean Latency (ms)")
ax2_r.set_ylabel("Mean Confirmation Latency (ms)", fontsize=10, fontweight="bold", color="#B85D19")
ax2_r.tick_params(axis="y", labelcolor="#B85D19")
ax2_r.set_ylim(0, 1150)
ax2_r.spines["top"].set_visible(False)

lines = l1 + l2
labels = [l.get_label() for l in lines]
ax2.legend(lines, labels, frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=8.6, loc="upper left")
ax2.set_title("(b) End-to-End Throughput & Latency vs. Tasks", fontsize=10.8, fontweight="bold", color="#1E293B", pad=10)

pdf_path = os.path.join(OUT_DIR, "fig4-benchmarks.pdf")
png_path = os.path.join(OUT_DIR, "fig4-benchmarks.png")
fig.savefig(pdf_path, bbox_inches="tight", pad_inches=0.08, facecolor="white")
fig.savefig(png_path, dpi=300, bbox_inches="tight", pad_inches=0.08, facecolor="white")
plt.close(fig)
print(f"Saved {pdf_path} and {png_path}")
