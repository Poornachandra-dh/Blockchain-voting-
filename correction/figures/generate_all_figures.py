#!/usr/bin/env python3
"""
Generate wide, IEEE-proportioned vector PDF and 300-DPI PNG figures:
  - fig1-architecture.pdf / .png  (16 x 11.2 — fills full two-column width cleanly)
  - fig2-sequence.pdf / .png      (16 x 12.2 — dedicated phase rail, zero text overlap)
  - fig3-threats.pdf / .png       (16 x 9.2  — compact, high-contrast IEEE typography)
"""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Helvetica"]


def save_both(fig, stem):
    pdf_path = os.path.join(OUT_DIR, f"{stem}.pdf")
    png_path = os.path.join(OUT_DIR, f"{stem}.png")
    fig.savefig(pdf_path, bbox_inches="tight", pad_inches=0.08, facecolor="white", edgecolor="none")
    fig.savefig(png_path, dpi=300, bbox_inches="tight", pad_inches=0.08, facecolor="white", edgecolor="none")
    plt.close(fig)
    print(f"Saved {pdf_path} and {png_path}")


def make_fig1():
    FIG_W, FIG_H = 16.0, 11.2
    COLORS = {
        "tier1": "#EBF3FA", "border1": "#1D4E89",
        "tier2": "#FFF4E6", "border2": "#B85D19",
        "tier3": "#EAF6EE", "border3": "#226B3A",
        "tier4": "#F3EDF8", "border4": "#5E358E",
        "tier5": "#FDF8E1", "border5": "#9E780E",
        "tier6": "#FCECEF", "border6": "#A3243B",
        "tier7": "#E6F6F5", "border7": "#0E6B64",
        "arrow": "#334155", "text": "#1E293B", "subtext": "#475569",
    }

    fig, ax = plt.subplots(1, 1, figsize=(FIG_W, FIG_H))
    ax.set_xlim(0, FIG_W)
    ax.set_ylim(0.2, FIG_H)
    ax.set_aspect("equal")
    ax.axis("off")

    ax.add_patch(FancyBboxPatch((5.3, 10.35), 5.4, 0.52,
                                boxstyle="round,pad=0.06", linewidth=1.4,
                                edgecolor="#64748B", facecolor="#F1F5F9", zorder=3))
    ax.text(8.0, 10.61, "Voters (Browser Clients)", fontsize=10.5, fontweight="bold",
            ha="center", va="center", color=COLORS["text"], zorder=4)

    def draw_tier(y_center, tier_num, title, components, bg, border):
        h = 1.06
        x_left = 0.25
        badge_w = 2.45
        ax.add_patch(FancyBboxPatch((x_left, y_center - h / 2), badge_w, h,
                                    boxstyle="round,pad=0.06", linewidth=1.8,
                                    edgecolor=border, facecolor=border, zorder=2))
        ax.text(x_left + badge_w / 2, y_center + 0.16, f"TIER {tier_num}",
                fontsize=8.5, fontweight="bold", color="#E2E8F0",
                ha="center", va="center", zorder=3)
        ax.text(x_left + badge_w / 2, y_center - 0.16, title,
                fontsize=9.5, fontweight="bold", color="white",
                ha="center", va="center", zorder=3, linespacing=1.15)

        main_x = x_left + badge_w + 0.12
        main_w = FIG_W - main_x - 0.25
        ax.add_patch(FancyBboxPatch((main_x, y_center - h / 2), main_w, h,
                                    boxstyle="round,pad=0.06", linewidth=1.6,
                                    edgecolor=border, facecolor=bg, zorder=2))

        n = len(components)
        pad_x, gap = 0.18, 0.18
        comp_w = (main_w - 2 * pad_x - (n - 1) * gap) / n
        comp_h = 0.78
        comp_y = y_center - comp_h / 2
        for i, (cname, cdetail) in enumerate(components):
            cx = main_x + pad_x + i * (comp_w + gap)
            ax.add_patch(FancyBboxPatch((cx, comp_y), comp_w, comp_h,
                                        boxstyle="round,pad=0.04", linewidth=1.0,
                                        edgecolor=border, facecolor="white", zorder=3))
            ax.text(cx + comp_w / 2, comp_y + comp_h * 0.64, cname,
                    fontsize=9.2, fontweight="bold", color=COLORS["text"],
                    ha="center", va="center", zorder=4)
            ax.text(cx + comp_w / 2, comp_y + comp_h * 0.26, cdetail,
                    fontsize=7.8, color=COLORS["subtext"],
                    ha="center", va="center", zorder=4)

    y_pos = [9.45, 8.0, 6.55, 5.1, 3.65, 2.2, 0.75]

    ax.annotate("", xy=(8.0, y_pos[0] + 0.56), xytext=(8.0, 10.32),
                arrowprops=dict(arrowstyle="-|>", color=COLORS["arrow"], lw=1.8, mutation_scale=14), zorder=5)

    draw_tier(y_pos[0], 1, "Client Edge",
              [("React / Vite SPA", "Browser Interface"),
               ("Web Crypto CSPRNG", "crypto.getRandomValues()"),
               ("Paillier Encryption", "2048-bit E(vₖ, rₖ)"),
               ("NIZK & DLEQ Gen", "CDS94 π_sel & DLEQ π_bind")],
              COLORS["tier1"], COLORS["border1"])

    draw_tier(y_pos[1], 2, "Gateway\nDispatcher",
              [("FastAPI (Async)", "REST API Ingestion"),
               ("Payload Validator", "Schema + Verify π_sel, π_bind"),
               ("Fabric CLI Bridge", "peer chaincode invoke"),
               ("Credential Service", "Ed25519 Token Issuance")],
              COLORS["tier2"], COLORS["border2"])

    draw_tier(y_pos[2], 3, "Consortium\n(Fabric 2.5)",
              [("Org1: Election Comm.", "peer0.org1:7051"),
               ("Org2: Party Observer", "peer0.org2:8051"),
               ("Org3: Civil Society", "peer0.org3:9051"),
               ("Raft Orderer", "orderer.evoting:7050")],
              COLORS["tier3"], COLORS["border3"])

    draw_tier(y_pos[3], 4, "Chaincode\nExecution",
              [("voting_cc:2.1", "Go Smart Contract"),
               ("On-Chain Verification", "Ed25519 + DLEQ + CDS94"),
               ("Ballot & Tally State", "MVCC-Free + FinalizeTally"),
               ("Endorsement Policy", "OutOf(2, Org1–Org3)")],
              COLORS["tier4"], COLORS["border4"])

    draw_tier(y_pos[4], 5, "Dual-Store\nState",
              [("File Block Ledger", "Append-Only Blocks"),
               ("CouchDB₀ :5984", "Org1 World State"),
               ("CouchDB₁ :6984", "Org2 World State"),
               ("CouchDB₂ :7984", "Org3 World State")],
              COLORS["tier5"], COLORS["border5"])

    draw_tier(y_pos[5], 6, "Tally\nCeremony",
              [("Homomorphic Aggregation", "C_agg[k] = ∏ cᵢ,ₖ mod n²"),
               ("Shamir (2,3) Reconstruction", "λ = 2s₁ − s₂ mod P"),
               ("Paillier O(1) Decryption", "Tₖ + n-th Root Tally ZKP")],
              COLORS["tier6"], COLORS["border6"])

    draw_tier(y_pos[6], 7, "Universal\nVerifier",
              [("Merkle Proof Verification", "O(log₂ N) Inclusion Proofs"),
               ("6-Point Consortium Audit", "SHA-256 Signed Findings"),
               ("Public Audit Dashboard", "Open to Any Observer")],
              COLORS["tier7"], COLORS["border7"])

    arrow_labels = ["HTTPS / REST", "CLI Subprocess / TLS", "Endorsement Proposal",
                    "Read/Write Set", "Aggregated Ciphertexts", "Merkle Leaves"]
    arrow_x = 9.35
    for i, lbl in enumerate(arrow_labels):
        y_top = y_pos[i] - 0.55
        y_bot = y_pos[i + 1] + 0.55
        ax.annotate("", xy=(arrow_x, y_bot), xytext=(arrow_x, y_top),
                    arrowprops=dict(arrowstyle="-|>", color=COLORS["arrow"], lw=1.8, mutation_scale=14), zorder=5)
        ax.text(arrow_x + 0.18, (y_top + y_bot) / 2, lbl, fontsize=8.0, fontweight="bold",
                color=COLORS["arrow"], ha="left", va="center", zorder=6,
                bbox=dict(boxstyle="round,pad=0.1", facecolor="white", edgecolor="none", alpha=0.9))

    save_both(fig, "fig1-architecture")


def make_fig2():
    FIG_W, FIG_H = 16.0, 12.2
    C = {
        "voter": "#1D4E89", "gateway": "#B85D19", "fabric": "#226B3A", "tally": "#A3243B",
        "phase_bg": ["#EBF3FA", "#FFF4E6", "#EAF6EE", "#FCECEF", "#E6F6F5"],
        "phase_bd": ["#1D4E89", "#B85D19", "#226B3A", "#A3243B", "#0E6B64"],
        "text": "#1E293B", "gray": "#94A3B8", "msg": "#334155",
    }

    ACTORS = [
        ("Voter\n(Browser)", C["voter"], 4.0),
        ("FastAPI\nGateway", C["gateway"], 7.4),
        ("Fabric\nConsortium", C["fabric"], 10.8),
        ("Tally\nCeremony", C["tally"], 14.2),
    ]

    PHASES = [
        ("Phase 1:\nRegistration", 10.95, 9.45),
        ("Phase 2:\nEncryption &\nProofs", 9.30, 7.20),
        ("Phase 3:\nSubmission &\nConsensus", 7.05, 4.45),
        ("Phase 4:\nHomomorphic\nTally", 4.30, 2.20),
        ("Phase 5:\nAudit", 2.05, 0.35),
    ]

    MESSAGES = [
        (0, 1, 10.60, "1. POST /register + pk_v = g^{sk_v} mod p", "solid"),
        (1, 1, 10.15, "2. Sign CREDENTIAL:{E}:{pk_v} with Ed25519", "self"),
        (1, 0, 9.70,  "3. Return Ed25519 credential signature", "dashed"),

        (0, 0, 8.95, "4. Draw CSPRNG rₖ ∈ ℤ*ₙ (Web Crypto)", "self"),
        (0, 0, 8.45, "5. Encrypt ballot: cₖ = g^vₖ · rₖⁿ mod n²", "self"),
        (0, 0, 7.95, "6. Build CDS94 π_sel & DLEQ π_bind", "self"),
        (0, 0, 7.45, "7. Derive NF = SHA256(h_E^{sk_v} mod p)", "self"),

        (0, 1, 6.65, "8. POST /submit {ballot[], π_sel, NF, π_bind, sig}", "solid"),
        (1, 1, 6.15, "9. Validate schema + verify Ed25519, π_sel, π_bind", "self"),
        (1, 2, 5.60, "10. Invoke('CastBallot', ballot, zkp, dleq, sig)", "solid"),
        (2, 2, 5.10, "11. Verify Ed25519, DLEQ, CDS94;\n     check NF; persist ballot", "self"),
        (2, 1, 4.65, "12. 2-of-3 endorsement → Raft order → commit", "dashed"),

        (1, 3, 3.95, "13. Read accepted ciphertexts from ledger/store", "solid"),
        (3, 3, 3.45, "14. Aggregate: C_agg[k] = ∏ᵢ cᵢ,ₖ mod n²", "self"),
        (3, 3, 2.95, "15. 2-of-3 Shamir shares → rebuild λ mod P", "self"),
        (3, 3, 2.45, "16. Decrypt Tₖ (O(1)) & build n-th root Tally ZKP", "self"),

        (3, 1, 1.65, "17. FinalizeTally(Tₖ, MerkleRoot) on-chain", "solid"),
        (1, 1, 1.15, "18. Six-point consortium audit + Tally ZKP check", "self"),
        (1, 0, 0.60, "19. Return Merkle inclusion proof π_merkle", "dashed"),
    ]

    fig, ax = plt.subplots(1, 1, figsize=(FIG_W, FIG_H))
    ax.set_xlim(0, FIG_W)
    ax.set_ylim(0.2, FIG_H)
    ax.set_aspect("equal")
    ax.axis("off")

    for i, (pname, y_top, y_bot) in enumerate(PHASES):
        ax.add_patch(FancyBboxPatch((2.75, y_bot), FIG_W - 3.0, y_top - y_bot,
                                    boxstyle="round,pad=0.05", linewidth=0.8,
                                    edgecolor=C["phase_bd"][i], facecolor=C["phase_bg"][i],
                                    alpha=0.55, zorder=0))
        ax.add_patch(FancyBboxPatch((0.25, y_bot), 2.35, y_top - y_bot,
                                    boxstyle="round,pad=0.05", linewidth=1.2,
                                    edgecolor=C["phase_bd"][i], facecolor=C["phase_bg"][i],
                                    alpha=0.95, zorder=1))
        ax.text(1.425, (y_top + y_bot) / 2, pname, fontsize=9.2, fontweight="bold",
                color=C["phase_bd"][i], ha="center", va="center", zorder=2, linespacing=1.2)

    for name, color, x in ACTORS:
        ax.add_patch(FancyBboxPatch((x - 1.05, 11.15), 2.1, 0.8,
                                    boxstyle="round,pad=0.06", linewidth=2.0,
                                    edgecolor=color, facecolor="white", zorder=10))
        ax.text(x, 11.55, name, fontsize=10.2, fontweight="bold", color=color,
                ha="center", va="center", zorder=11, linespacing=1.15)
        ax.plot([x, x], [11.15, 0.40], linestyle="--", color=C["gray"], linewidth=1.3, zorder=1)

    for frm, to, y, label, style in MESSAGES:
        x_from, x_to = ACTORS[frm][2], ACTORS[to][2]
        if style == "self":
            loop_w = 0.75
            ax.plot([x_from, x_from + loop_w], [y + 0.12, y + 0.12], color=C["msg"], lw=1.6, zorder=5)
            ax.plot([x_from + loop_w, x_from + loop_w], [y + 0.12, y - 0.12], color=C["msg"], lw=1.6, zorder=5)
            ax.annotate("", xy=(x_from, y - 0.12), xytext=(x_from + loop_w, y - 0.12),
                        arrowprops=dict(arrowstyle="-|>", color=C["msg"], lw=1.6, mutation_scale=12), zorder=5)
            if frm == 3:
                ax.text(x_from - 0.15, y, label, fontsize=8.4, fontweight="bold", color=C["msg"],
                        ha="right", va="center", zorder=6,
                        bbox=dict(boxstyle="round,pad=0.08", facecolor="white", edgecolor="none", alpha=0.88))
            else:
                ax.text(x_from + loop_w + 0.14, y, label, fontsize=8.4, fontweight="bold", color=C["msg"],
                        ha="left", va="center", zorder=6,
                        bbox=dict(boxstyle="round,pad=0.08", facecolor="white", edgecolor="none", alpha=0.88))
        else:
            ls = "-" if style == "solid" else "--"
            ax.annotate("", xy=(x_to, y), xytext=(x_from, y),
                        arrowprops=dict(arrowstyle="-|>", color=C["msg"], lw=1.8,
                                        linestyle=ls, mutation_scale=13), zorder=5)
            ax.text((x_from + x_to) / 2, y + 0.13, label, fontsize=8.4, fontweight="bold",
                    color=C["msg"], ha="center", va="bottom", zorder=6,
                    bbox=dict(boxstyle="round,pad=0.08", facecolor="white", edgecolor="none", alpha=0.9))

    save_both(fig, "fig2-sequence")


def make_fig3():
    FIG_W, FIG_H = 16.0, 9.2
    C = {
        "red": "#B91C1C", "red_bg": "#FEF2F2",
        "blue": "#1D4E89", "blue_bg": "#EFF6FF",
        "green": "#15803D", "green_bg": "#F0FDF4",
        "purple": "#6B21A8", "purple_bg": "#FAF5FF",
        "text": "#1E293B", "sub": "#475569",
    }

    THREATS = [
        ("T1: Double Voting", "Malicious voter submits\nmultiple ballots",
         "Ed25519 + DLEQ Credential-Bound Nullifier\nNF = SHA256(h_E^{sk_v} mod p)",
         "100% Rejection\n(On-chain DOUBLE_VOTING_ERROR)"),
        ("T2: Ballot Stuffing", "Out-of-range vector\ne.g., [100, 0, 0, 0]",
         "Algebraic Paillier CDS94 1-of-K + Sum ZKP\n∀k: vₖ ∈ {0, 1}, ∑ vₖ = 1",
         "100% Rejection\n(Rejected at gateway & peers)"),
        ("T3: Vote Deanonymisation", "Link encrypted ballot\nto voter identity",
         "2048-bit Paillier Encryption\n+ Blinded Credential Air-Gap",
         "Semantic Security\n(IND-CPA under DCR)"),
        ("T4: Key Compromise", "Single authority decrypts\nballots during voting",
         "Shamir (2,3) Sharing over 𝔽_P\nacross 3 Sovereign Organisations",
         "No single party holds key\n(while voting is open)"),
        ("T5: Tally Manipulation", "Alter vote counts during\ntally aggregation",
         "Homomorphic Aggregation + Tally ZKP\n+ FinalizeTally + 6-Point Audit",
         "O(log₂ N) verifiable\nOn-chain root & 3-org audit"),
    ]

    fig, ax = plt.subplots(1, 1, figsize=(FIG_W, FIG_H))
    ax.set_xlim(0, FIG_W)
    ax.set_ylim(0.1, FIG_H)
    ax.set_aspect("equal")
    ax.axis("off")

    cols = [
        ("ATTACK VECTOR", 2.35, 4.2, C["red"]),
        ("CRYPTOGRAPHIC COUNTERMEASURE", 8.0, 5.4, C["blue"]),
        ("SECURITY OUTCOME", 13.65, 4.2, C["green"]),
    ]
    for title, cx, cw, col in cols:
        ax.add_patch(FancyBboxPatch((cx - cw / 2, 8.35), cw, 0.62,
                                    boxstyle="round,pad=0.05", linewidth=2.0,
                                    edgecolor=col, facecolor=col, zorder=5))
        ax.text(cx, 8.66, title, fontsize=10.5, fontweight="bold", color="white",
                ha="center", va="center", zorder=6)

    y_rows = [7.45, 6.0, 4.55, 3.1, 1.65]
    row_h = 1.15
    for idx, (t_name, t_desc, mit, res) in enumerate(THREATS):
        y = y_rows[idx]

        ax.add_patch(FancyBboxPatch((0.25, y - row_h / 2), 4.2, row_h,
                                    boxstyle="round,pad=0.06", linewidth=1.6,
                                    edgecolor=C["red"], facecolor=C["red_bg"], zorder=3))
        ax.text(2.35, y + 0.24, t_name, fontsize=9.8, fontweight="bold", color=C["red"],
                ha="center", va="center", zorder=4)
        ax.text(2.35, y - 0.20, t_desc, fontsize=8.4, color=C["sub"],
                ha="center", va="center", zorder=4, linespacing=1.2)

        ax.add_patch(FancyBboxPatch((5.3, y - row_h / 2), 5.4, row_h,
                                    boxstyle="round,pad=0.06", linewidth=1.6,
                                    edgecolor=C["blue"], facecolor=C["blue_bg"], zorder=3))
        ax.text(8.0, y, mit, fontsize=9.0, fontweight="bold", color=C["blue"],
                ha="center", va="center", zorder=4, linespacing=1.3)

        ax.add_patch(FancyBboxPatch((11.55, y - row_h / 2), 4.2, row_h,
                                    boxstyle="round,pad=0.06", linewidth=1.6,
                                    edgecolor=C["green"], facecolor=C["green_bg"], zorder=3))
        ax.text(13.65, y, res, fontsize=9.0, fontweight="bold", color=C["green"],
                ha="center", va="center", zorder=4, linespacing=1.3)

        ax.annotate("", xy=(5.25, y), xytext=(4.5, y),
                    arrowprops=dict(arrowstyle="-|>", color=C["red"], lw=1.8, mutation_scale=13), zorder=5)
        ax.annotate("", xy=(11.5, y), xytext=(10.75, y),
                    arrowprops=dict(arrowstyle="-|>", color=C["green"], lw=1.8, mutation_scale=13), zorder=5)

    ax.add_patch(FancyBboxPatch((0.25, 0.25), 15.5, 0.62,
                                boxstyle="round,pad=0.06", linewidth=1.6,
                                edgecolor=C["purple"], facecolor=C["purple_bg"], zorder=3))
    ax.text(8.0, 0.56,
            "Adversary Model: Active adversary across 3 sovereign organisations  |  "
            "One honest-but-curious or malicious org  |  "
            "Network eavesdroppers on gRPC/HTTP  |  "
            "2-of-3 threshold for state & key",
            fontsize=7.9, fontweight="bold", color=C["purple"],
            ha="center", va="center", zorder=4)

    save_both(fig, "fig3-threats")


if __name__ == "__main__":
    make_fig1()
    make_fig2()
    make_fig3()
