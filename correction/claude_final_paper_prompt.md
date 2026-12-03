# Copy-Paste Prompt for Claude to Produce the Final IEEE Paper

Copy everything inside the code block below and paste it into Claude along with your **6-page Paper 2 `.tex` source** (and optionally the 3 figure files).

```text
You are a senior IEEE academic editor and applied cryptography researcher. I am attaching my 6-page IEEEtran LaTeX research paper draft ("Privacy-Preserving and Verifiable E-Voting on Hyperledger Fabric with Credential-Bound Nullifiers and Secure Authentication").

Rewrite and polish this into a **final, camera-ready, publication-grade IEEE two-column LaTeX manuscript** (`IEEEtran`). Follow EVERY rule and fix below strictly—do not skip any item.

=====================================================================
1. STRICT NAMING & STYLE RULES
=====================================================================
- NEVER mention any project brand or codename anywhere in the title, text, equations, code identifiers, figures, or captions. Refer to the system purely in neutral academic language (e.g., "our proposed framework", "the voting system", `orderer.evoting:7050`, `voting_cc`).
- Write in crisp, formal, authoritative IEEE academic prose. Avoid marketing buzzwords ("institutional-grade", "revolutionary", "unconditional" where "semantically secure" is meant, etc.). Keep the honest, scientific tone.
- Ensure every acronym is defined on first use (DLT, NIZK, HMAC, SPoF, BSGS, DCR, MSP, Raft, BFT).

=====================================================================
2. MANDATORY TECHNICAL & CONSISTENCY CORRECTIONS
=====================================================================

[FIX 1 — Resolve Internal Contradiction: Chaincode vs. Gateway ZKP Verification]
- Currently, Section IV (Tier 4) says the Go chaincode "checks the 1-of-K proof, confirms the nullifier is unused...", whereas Section V (Submission) says the FastAPI gateway checks the payload and $\pi_{\text{sel}}$, and the chaincode checks the nullifier.
- In our actual Go smart contract (`voting_contract.go`), `CastBallot` atomically checks nullifier uniqueness (`NULLIFIER_<electionID>_<nullifier>`) and election status (`ACTIVE`), marks the nullifier `SPENT`, and persists the ballot and `zkpProofJSON` on the ledger. The FastAPI gateway performs schema validation and verifies $\pi_{\text{sel}}$ and $\pi_{\text{bind}}$ before submitting the endorsement proposal to Fabric.
- Fix Section IV (Tier 4), Section V, and the caption/description of Fig. 1 so they are 100% consistent with this exact division of responsibility. Explicitly note in Section VIII (Future Work) that moving algebraic ZKP verification directly inside Go chaincode is a planned enhancement so endorsement peers verify ballot validity without trusting the gateway.

[FIX 2 — Clarify the ZKP & Threshold Implementation Scope Honestly]
- Be completely transparent about what the prototype implements vs. the formal cryptographic specification so cryptography reviewers do not flag the sub-millisecond ZKP timings:
  1) **1-of-K Validity Proof**: Explain that the protocol specifies a disjunctive CDS94 $\Sigma$-protocol [15] made non-interactive via Fiat-Shamir. In our benchmarked prototype, the proof module models non-interactive 1-of-$K$ validation using a lightweight SHA-256 Fiat-Shamir bit-commitment check (yielding 0.011 ms generation and 0.001 ms verification), while full algebraic Paillier modular-exponentiation CDS94 proofs are left for the production hardening pass.
  2) **Threshold Key Sharing**: Keep the mathematically correct Shamir $(2,3)$ sharing over prime field $\mathbb{F}_P$ ($P > \lambda$) in Section III-E (`f(x) = \lambda + a_1 x \bmod P`, `2s_1 - s_2 \bmod P`). Explicitly state in Section VII-A that in our single-machine prototype evaluation, the 2-of-3 ceremony was emulated with authority-signed partial decryption shares, and retain the honest discussion in Sections VI and VIII that reconstructing $\lambda$ at the combining party is a trust assumption to be replaced by true threshold Paillier decryption [8], [9].
  3) **Client-Side Encryption**: State clearly that the architecture specifies browser-side Paillier encryption via `SubtleCrypto` randomness, and note in Section VII-A that the 34.78 ms Paillier vector encryption microbenchmark measures the Paillier encryption primitive directly.

[FIX 3 — Align Benchmark Tables with Exact Measured JSON Data]
Lock all benchmark numbers to our exact recorded experimental results:
- **Table II (Cryptographic Primitives Latency, N = 200 iterations)**:
  * Paillier vector encryption ($K = 4$): Mean = `34.78 ms`, P95 = `34.95 ms`
  * 1-of-$K$ proof generation: Mean = `0.011 ms`, P95 = `0.012 ms`
  * 1-of-$K$ proof verification: Mean = `0.001 ms`, P95 = `0.001 ms`
  * Nullifier derivation (HMAC-SHA256): Mean = `0.0017 ms`, P95 = `0.0017 ms` (or omit P95 if not logged / mark `—`)
  * Merkle leaf-to-root verification: Mean = `0.0032 ms`, P95 = `0.0032 ms` (or mark `—`)
  (Update the prose in Section VII-B to match `34.78 ms` and these exact figures.)
- **Table III (Tally Time: Exponential ElGamal BSGS vs. Paillier)** — keep exact values:
  * N=100: 31.86 ms vs 3.35 ms (9.50x)
  * N=500: 38.26 ms vs 6.95 ms (5.51x)
  * N=1,000: 46.92 ms vs 11.55 ms (4.06x)
  * N=5,000: 121.60 ms vs 48.18 ms (2.52x)
  * N=10,000: 198.42 ms vs 93.36 ms (2.13x)
  * N=25,000: 462.40 ms vs 233.06 ms (1.98x)
  * N=50,000: 866.44 ms vs 461.28 ms (1.88x)
- **Table IV (End-to-End Throughput and Latency)** — keep exact values:
  * C=1: 1.87 TPS, Mean 496.94 ms, P95 496.94 ms, 0.0% errors
  * C=10: 10.80 TPS, Mean 543.18 ms, P95 543.18 ms, 0.0% errors
  * C=50: 12.56 TPS, Mean 935.11 ms, P95 1871.08 ms, 0.0% errors
  * C=100: 17.73 TPS, Mean 627.62 ms, P95 848.74 ms, 0.0% errors
  * C=200: 18.65 TPS, Mean 636.97 ms, P95 824.43 ms, 0.5% errors
- **Attack Resilience**: 500/500 double-voting attempts rejected (100%); 500/500 ballot-stuffing attempts rejected (100%).

=====================================================================
3. LATEX FORMATTING & TYPOGRAPHY FIXES
=====================================================================
- **Fix Duplicate References Heading**: Remove the duplicate `REFERENCES` heading on Page 6! Ensure `\bibliographystyle{IEEEtran}` / `\begin{thebibliography}{17}` prints `REFERENCES` only once.
- **Fix Equation Parentheses & Spacing**:
  * In Eq. (1) and Eq. (4), replace `\left(` and `\right)` around `L(...)` with `\bigl(` and `\bigr)` for clean IEEE two-column sizing, and write $L(u) = (u - 1)/n$ cleanly.
  * Ensure all equations are properly punctuated (commas/periods at the end of display equations) and every equation is referenced in the text (`(1)`–`(7)`).
- **Table & Figure Placement**:
  * Use `[t]` or `[htbp]` with `booktabs` (`\toprule`, `\midrule`, `\bottomrule`) or clean IEEE `tabular` so NO table overlaps text or clips at column edges.
  * Ensure Fig. 1, Fig. 2, and Fig. 3 are cleanly placed using `\begin{figure*}[t]` for wide diagrams so all text inside the figures remains sharp and readable.
- **Verify Metadata Placeholders**:
  * Keep clean author blocks and add a `% VERIFY:` LaTeX comment above the Author block, Acknowledgment, and Ref [2] (Jung et al. 2026: ePrint 2026/1176 vs Applied Sciences 2026) reminding me to double-check final author order, affiliations, and HoD/guide names before PDF export.

=====================================================================
4. OUTPUT REQUIREMENTS
=====================================================================
1. Output the **complete, ready-to-compile LaTeX code** in a single clean code block (from `\documentclass[conference]{IEEEtran}` or `\documentclass[journal]{IEEEtran}` through `\end{document}`), with zero missing packages or undefined references.
2. Below the code block, provide a brief **Verification Checklist** confirming every fix applied.
```
