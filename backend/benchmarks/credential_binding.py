"""Measure client DLEQ generation and gateway verification off the live network."""

import argparse
import json
from pathlib import Path
import platform
import statistics
import subprocess
import time

from app.crypto.nullifier import NullifierEngine
from app.crypto.paillier import PaillierCrypto
from phe import paillier


def summary(samples):
    return {
        "mean_ms": statistics.mean(samples),
        "median_ms": statistics.median(samples),
        "p95_ms": statistics.quantiles(samples, n=20, method="inclusive")[18],
        "stdev_ms": statistics.stdev(samples),
        "raw_ms": samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--trials", type=int, default=3)
    args = parser.parse_args()
    if args.iterations < 2 or args.warmup < 0 or args.trials < 1:
        parser.error("Use at least two samples, nonnegative warmup, and at least one trial.")

    generator = Path(__file__).resolve().parents[2] / "frontend/benchmarks/credential_binding.mjs"
    public_key, _ = paillier.generate_paillier_keypair(n_length=2048)
    vector, _ = PaillierCrypto.encrypt_vector_with_randomness(public_key, [0, 1, 0, 0])
    election_id = "binding-timing"
    modulus = str(public_key.n)
    fixture = json.dumps({"electionId": election_id, "modulus": modulus, "vector": vector})

    def verify(proof):
        commitment = NullifierEngine.ballot_commitment(election_id, modulus, vector)
        return commitment == proof["ballot_commitment"] and NullifierEngine.verify_binding_proof(proof)

    trials = []
    for _ in range(args.trials):
        run = subprocess.run(
            ["node", str(generator), str(args.iterations), str(args.warmup)],
            input=fixture, check=True, capture_output=True, text=True,
        )
        generated = json.loads(run.stdout)
        for proof in generated["warmupProofs"]:
            if not verify(proof):
                raise RuntimeError("Client proof did not verify in the Python gateway.")
        verified = []
        for proof in generated["proofs"]:
            started = time.perf_counter_ns()
            valid = verify(proof)
            verified.append((time.perf_counter_ns() - started) / 1e6)
            if not valid:
                raise RuntimeError("Client proof did not verify in the Python gateway.")
        trials.append({
            "generation": summary(generated["samples"]),
            "gateway_verification": summary(verified),
        })

    result = {
        "measurement_scope": "Full-vector commitment and DLEQ generation (Node Web Crypto) and verification (Python); four prepared 2048-bit Paillier ciphertexts",
        "platform": platform.platform(),
        "node_version": generated["runtime"],
        "python_version": platform.python_version(),
        "iterations_per_trial": args.iterations,
        "warmup_per_trial": args.warmup,
        "trials": trials,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Saved {len(trials)} trials to {args.output}")


if __name__ == "__main__":
    main()
