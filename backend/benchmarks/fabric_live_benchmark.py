"""
Live Hyperledger Fabric 2.5 Consortium Verification & Benchmark Suite
Tests directly against peer0.org1.ec.gov + peer0.org2.observer.org + orderer.aegis.election:
1. On-chain Ed25519 credential, Chaum-Pedersen DLEQ, algebraic CDS94 ZKP, and nullifier enforcement.
2. Live Fabric throughput (TPS), confirmation latency (mean, P50, P95), and error rate.
3. On-chain FinalizeTally commit + Docker container CPU/RAM footprint.
"""

import concurrent.futures
import json
import os
from pathlib import Path
import statistics
import subprocess
import time
import uuid
from datetime import datetime, timezone

from app.crypto.merkle import MerkleTree
from app.crypto.nullifier import NullifierEngine
from app.crypto.paillier import PaillierCrypto
from app.crypto.zkp import ZKPBallotVerifier
from app.services.fabric_service import fabric_service
from app.services.voter_service import voter_service


def sign_commitment(election_id: str, commitment_id: str) -> str:
    payload = f"CREDENTIAL:{election_id}:{commitment_id.lower()}".encode("utf-8")
    return voter_service._authority_signing_key.sign(payload).hex()


def make_ballot(pub_key, election_id: str, candidate_idx: int = 1):
    sk, salt = NullifierEngine.generate_voter_keypair()
    c_id = NullifierEngine.create_identity_commitment(sk, salt)
    cred_sig = sign_commitment(election_id, c_id)
    nf = NullifierEngine.derive_nullifier(sk, election_id)
    vec = [0, 0, 0, 0]
    vec[candidate_idx] = 1
    enc_v, rnd = PaillierCrypto.encrypt_vector_with_randomness(pub_key, vec)
    pub_n = str(pub_key.n)
    zkp = ZKPBallotVerifier.generate_ballot_validity_proof(vec, enc_v, pub_n, election_id, rnd, nullifier=nf)
    bp = NullifierEngine.generate_binding_proof(sk, salt, election_id, NullifierEngine.ballot_commitment(election_id, pub_n, enc_v))
    return nf, enc_v, zkp, bp, cred_sig


def capture_docker_stats():
    res = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    stats = []
    for line in res.stdout.strip().splitlines():
        parts = line.split("|")
        if len(parts) == 3:
            stats.append({"container": parts[0], "cpu": parts[1], "mem": parts[2]})
    return stats


def run_live_fabric_suite(output_path: Path):
    assert fabric_service.is_network_online(), "Fabric CLI container is offline!"
    election_id = f"live-eval-{uuid.uuid4().hex[:8]}"
    pub_key, priv_key = PaillierCrypto.generate_keypair(n_length=2048)
    auth_pub_hex = voter_service.get_authority_public_key_hex()

    print(f"=== 1. Initializing Election {election_id} on Fabric ===")
    t0 = time.perf_counter()
    fabric_service.init_election(
        election_id=election_id,
        title="Live Fabric 2.5 On-Chain ZKP Evaluation",
        candidates=["Cand0", "Cand1", "Cand2", "NOTA"],
        pub_key_n=str(pub_key.n),
        pub_key_g=str(pub_key.g),
        authority_pub_key_hex=auth_pub_hex,
    )
    print(f"  InitElection committed in {(time.perf_counter() - t0)*1000:.1f} ms")

    print("\n=== 2. Testing On-Chain Security Enforcement (Go Chaincode voting_cc) ===")
    nf, enc_v, zkp, bp, cred_sig = make_ballot(pub_key, election_id, 1)
    ts = datetime.now(timezone.utc).isoformat()

    # 2a. Valid ballot
    t0 = time.perf_counter()
    res = fabric_service.cast_ballot(
        election_id, nf, json.dumps(enc_v), json.dumps(zkp), json.dumps(bp), cred_sig, ts
    )
    assert res["status"] == "COMMITTED"
    print(f"  [PASS] Valid 2048-bit ballot committed on-chain in {(time.perf_counter() - t0)*1000:.1f} ms")

    # 2b. Double-voting rejection on-chain
    try:
        fabric_service.cast_ballot(
            election_id, nf, json.dumps(enc_v), json.dumps(zkp), json.dumps(bp), cred_sig, ts
        )
        raise AssertionError("Duplicate nullifier should have been rejected on-chain!")
    except Exception as e:
        assert "Double voting" in str(e) or "DOUBLE_VOTING_ERROR" in str(e)
        print("  [PASS] Duplicate nullifier rejected on-chain (DOUBLE_VOTING_ERROR)")

    # 2c. Reject a ciphertext vector that differs from the credential proof commitment.
    nf2, _, zkp2, bp2, sig2 = make_ballot(pub_key, election_id, 0)
    stuffed_enc, _ = PaillierCrypto.encrypt_vector_with_randomness(pub_key, [100, 0, 0, 0])
    try:
        fabric_service.cast_ballot(
            election_id, nf2, json.dumps(stuffed_enc), json.dumps(zkp2), json.dumps(bp2), sig2, ts
        )
        raise AssertionError("Stuffed ballot [100,0,0,0] should have been rejected on-chain!")
    except Exception as e:
        if "binding proof does not match the encrypted ballot" not in str(e):
            raise
        print("  [PASS] Modified ciphertext vector rejected by the ballot commitment check")

    # 2d. Forged Ed25519 credential signature rejection on-chain
    nf3, enc3, zkp3, bp3, _ = make_ballot(pub_key, election_id, 2)
    try:
        fabric_service.cast_ballot(
            election_id, nf3, json.dumps(enc3), json.dumps(zkp3), json.dumps(bp3), "00" * 64, ts
        )
        raise AssertionError("Forged credential signature should have been rejected on-chain!")
    except Exception as e:
        assert "CREDENTIAL_BINDING_ERROR" in str(e)
        print("  [PASS] Forged Ed25519 credential rejected on-chain (CREDENTIAL_BINDING_ERROR)")

    # 2e. Swapped DLEQ nullifier rejection on-chain
    other_sk, _ = NullifierEngine.generate_voter_keypair()
    tampered_bp = dict(bp3)
    tampered_bp["nf_point"] = NullifierEngine.derive_nullifier_point(other_sk, election_id)
    tampered_nf = NullifierEngine.derive_nullifier(other_sk, election_id)
    tampered_bp["nullifier"] = tampered_nf
    try:
        fabric_service.cast_ballot(
            election_id, tampered_nf, json.dumps(enc3), json.dumps(zkp3), json.dumps(tampered_bp),
            sign_commitment(election_id, bp3["commitment_id"]), ts
        )
        raise AssertionError("Swapped DLEQ nullifier should have been rejected on-chain!")
    except Exception as e:
        assert "CREDENTIAL_BINDING_ERROR" in str(e)
        print("  [PASS] Swapped DLEQ nullifier rejected on-chain (CREDENTIAL_BINDING_ERROR)")

    print("\n=== 3. Live Fabric End-to-End Throughput & Latency (Go Chaincode 2-of-3 Endorsement) ===")
    fabric_tput = []
    accepted_vectors = [enc_v]
    merkle = MerkleTree([nf])

    for c in [1, 10, 25, 50]:
        # Repeat C=1 (20 sequential rounds) and C=10 (2x10 batches) so P95 has >= 20 samples
        repeats = 20 if c == 1 else (2 if c == 10 else 1)
        latencies = []
        tps_runs = []
        batches = []
        errors = 0

        for _ in range(repeats):
            prepared = [make_ballot(pub_key, election_id, i % 4) for i in range(c)]

            def submit_tx(item):
                b_nf, b_enc, b_zkp, b_bp, b_sig = item
                b_ts = datetime.now(timezone.utc).isoformat()
                t_s = time.perf_counter()
                fabric_service.cast_ballot(
                    election_id, b_nf, json.dumps(b_enc), json.dumps(b_zkp), json.dumps(b_bp), b_sig, b_ts
                )
                return (time.perf_counter() - t_s) * 1000, b_nf, b_enc

            t_wall0 = time.perf_counter()
            succeeded = 0
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(c, 8)) as ex:
                futs = [ex.submit(submit_tx, item) for item in prepared]
                for fut in concurrent.futures.as_completed(futs):
                    try:
                        lat, s_nf, s_enc = fut.result()
                        latencies.append(lat)
                        accepted_vectors.append(s_enc)
                        merkle.add_leaf(s_nf)
                        succeeded += 1
                    except Exception as exc:
                        errors += 1
                        print(f"    [WARN] tx error at C={c}: {exc}")
            wall = time.perf_counter() - t_wall0
            tps_runs.append(succeeded / max(wall, 1e-4))
            batches.append({"submitted": c, "committed": succeeded, "elapsed_seconds": wall})

        tps = round(statistics.mean(tps_runs), 2)
        mean_ms = round(statistics.mean(latencies), 2) if latencies else 0.0
        p50_ms = round(statistics.median(latencies), 2) if latencies else 0.0
        p95_ms = round(statistics.quantiles(latencies, n=20)[18], 2) if len(latencies) >= 20 else None
        err_pct = round((errors / (c * repeats)) * 100.0, 2)
        print(f"  C={c:<3} | TPS: {tps:<6.2f} | Mean: {mean_ms:<7.2f} ms | P50: {p50_ms:<7.2f} ms | P95: {p95_ms} | Errors: {err_pct}%")
        fabric_tput.append({
            "c": c, "tps": tps, "mean_ms": mean_ms, "p50_ms": p50_ms, "p95_ms": p95_ms,
            "errors_pct": err_pct, "raw_latencies_ms": latencies, "batches": batches,
        })

    docker_stats = capture_docker_stats()
    print("\n=== 4. Committing FinalizeTally On-Chain ===")
    agg = PaillierCrypto.aggregate_ciphertexts(pub_key, accepted_vectors)
    totals = PaillierCrypto.decrypt_vector(priv_key, agg)
    fabric_service.finalize_tally(election_id, merkle.root, json.dumps(totals))
    on_chain_meta = fabric_service.query_election(election_id)
    if (
        not on_chain_meta
        or on_chain_meta["status"] != "TALLIED"
        or on_chain_meta["ballot_count"] != len(accepted_vectors)
        or on_chain_meta["tally_results"] != totals
        or on_chain_meta["merkle_root"] != merkle.root
    ):
        raise RuntimeError("Fabric tally query does not match the committed benchmark workload.")
    print(f"  On-chain status: {on_chain_meta['status']} | BallotCount: {on_chain_meta['ballot_count']} | Tally: {on_chain_meta['tally_results']}")

    out = {
        "election_id": election_id,
        "command": "PYTHONPATH=backend ./backend/venv/bin/python3 backend/benchmarks/fabric_live_benchmark.py",
        "chaincode_version": os.getenv("FABRIC_BENCHMARK_CHAINCODE_VERSION", "unspecified"),
        "worker_cap": 8,
        "batch_sizes": [1, 10, 25, 50],
        "on_chain_checks": {
            "valid_ballot_committed": True,
            "double_voting_rejected_on_chain": True,
            "modified_ciphertext_vector_rejected_by_commitment_check": True,
            "forged_ed25519_rejected_on_chain": True,
            "swapped_dleq_rejected_on_chain": True,
            "finalize_tally_committed": True,
        },
        "fabric_throughput": fabric_tput,
        "docker_stats": docker_stats,
        "on_chain_election": on_chain_meta,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved {output_path}")


if __name__ == "__main__":
    trials = int(os.getenv("FABRIC_BENCHMARK_TRIALS", "1"))
    if trials < 1:
        raise SystemExit("FABRIC_BENCHMARK_TRIALS must be positive.")
    output = Path(os.getenv("FABRIC_BENCHMARK_OUTPUT", "backend/benchmarks/fabric_live_results.json"))
    for trial in range(1, trials + 1):
        target = output if trials == 1 else output.with_name(f"{output.stem}-trial-{trial}{output.suffix}")
        run_live_fabric_suite(target)
