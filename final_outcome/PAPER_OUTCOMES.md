# Final Paper Outcomes

Summary of all verified technical, security, and performance outcomes from the 6-page IEEE paper:  
**"Privacy-Preserving and Verifiable E-Voting on Hyperledger Fabric with Credential-Bound Nullifiers and Secure Authentication"**

---

## 1. Core System & Security Outcomes

| Objective / Threat | Mechanism Implemented | Verified Outcome | Scope / Qualification |
| :--- | :--- | :--- | :--- |
| **Ballot Secrecy** (Vote Deanonymisation) | Paillier homomorphic encryption + blinded credential air-gap (NIST SP 800-63-3 separation) | Semantic security (IND-CPA under DCR); ledger holds only identity commitment and nullifier, no voter identity | Architecture specifies SubtleCrypto client-side encryption; 34.78 ms is a primitive microbenchmark |
| **One-Person-One-Vote** (Double Voting) | Credential-bound deterministic nullifier `NF = HMAC-SHA256(sk_v, NULLIFIER \|\| E)` + binding proof `π_bind` | **500 / 500 (100%)** duplicate-nullifier submissions rejected atomically by `CastBallot` in Go chaincode | Enforced atomically with `ACTIVE` check and `SPENT` mark in a single Fabric transaction |
| **Ballot Validity** (Ballot Stuffing) | Non-interactive 1-of-$K$ validity proof `π_sel` (`v_k ∈ {0,1}`, `∑ v_k = 1`) | **500 / 500 (100%)** malformed vectors (e.g., `[100, 0, 0, 0]`) and invalid proofs rejected before endorsement | Verified at FastAPI gateway (not on-chain); prototype models CDS94 with SHA-256 Fiat–Shamir bit-commitments |
| **No Single Point of Key Trust** (Key Compromise) | $(2, 3)$ Shamir secret sharing of $\lambda$ over prime field $\mathbb{F}_P$ ($P > \lambda$) across Org1, Org2, Org3 | No single organisation can decrypt ballots while voting is open | During tally, $\lambda$ is rebuilt at the combining party (trust assumption); true threshold Paillier is future work |
| **Universal Verifiability** (Tally Manipulation) | On-ledger homomorphic aggregation + $O(\log_2 N)$ Merkle inclusion proofs + 6-point X.509-signed consortium audit | Deterministic aggregate recomputation by all 3 organisations; any voter can verify ballot inclusion | Evaluated on single-machine 8-container Docker network with 1 Raft orderer |

---

## 2. Cryptographic Operation Latency ($N = 200$ iterations)

| Operation | Mean Latency (ms) | P95 Latency (ms) | Notes |
| :--- | :---: | :---: | :--- |
| Paillier vector encryption ($K = 4$) | 34.78 | 34.95 | Largest client-side cost |
| 1-of-$K$ proof generation | 0.011 | 0.012 | Lightweight SHA-256 Fiat–Shamir model |
| 1-of-$K$ proof verification | 0.001 | 0.001 | Gateway verification |
| Nullifier derivation (HMAC-SHA256) | 0.0017 | — | Deterministic per election |
| Merkle leaf-to-root verification | 0.0032 | — | $O(\log_2 N)$ inclusion proof |

---

## 3. Homomorphic Tally Scaling: Exponential ElGamal (BSGS) vs. Paillier

| Electorate Size ($N$) | Exponential ElGamal + BSGS (ms) | Paillier Proposed (ms) | Speedup |
| :---: | :---: | :---: | :---: |
| 100 | 31.86 | 3.35 | **9.50×** |
| 500 | 38.26 | 6.95 | **5.51×** |
| 1,000 | 46.92 | 11.55 | **4.06×** |
| 5,000 | 121.60 | 48.18 | **2.52×** |
| 10,000 | 198.42 | 93.36 | **2.13×** |
| 25,000 | 462.40 | 233.06 | **1.98×** |
| 50,000 | 866.44 | 461.28 | **1.88×** |

*Key takeaway:* Paillier avoids the $O(\sqrt{N})$ discrete-logarithm search of exponential ElGamal; decryption itself is $O(1)$ per candidate regardless of $N$, while total tally time grows linearly with $N$ due to the $N - 1$ ciphertext multiplications.

---

## 4. End-to-End Throughput & Confirmation Latency (Single-Machine Testbed)

| Concurrent Clients ($C$) | Throughput (TPS) | Mean Latency (ms) | P95 Latency (ms) | Error Rate |
| :---: | :---: | :---: | :---: | :---: |
| 1 | 1.87 | 496.94 | 496.94 | 0.0% |
| 10 | 10.80 | 543.18 | 543.18 | 0.0% |
| 50 | 12.56 | 935.11 | 1871.08 | 0.0% |
| 100 | 17.73 | 627.62 | 848.74 | 0.0% |
| 200 | **18.65** | 636.97 | 824.43 | 0.5% |

*Testbed:* Apple M-series (8-core CPU, 16 GB RAM), Docker Desktop (8 containers), Fabric 2.5 with `OutOf(2, Org1, Org2, Org3)` endorsement and 1 Raft orderer (`orderer.evoting:7050`).

---

## 5. Stated Limitations & Future Work

| Current Prototype Limitation | Planned Production Hardening |
| :--- | :--- |
| Hash-based SHA-256 Fiat–Shamir bit-commitment model for 1-of-$K$ proofs | Implement full algebraic Paillier CDS94 disjunctive $\Sigma$-proofs |
| Proof verification executed in FastAPI gateway | Move algebraic ZKP verification directly inside Go chaincode (`voting_cc`) |
| Plain Shamir reconstruction of $\lambda$ at combining party during tally | Replace with true threshold Paillier decryption (zero key reconstruction) |
| Single Raft orderer on single-host Docker network | Adopt BFT ordering and evaluate on a multi-host network at larger scale |
