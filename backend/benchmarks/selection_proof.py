"""Time nullifier-bound Paillier selection proof generation and verification."""
import argparse
import json
import platform
import time
from pathlib import Path

from phe.paillier import generate_paillier_keypair

from app.crypto.paillier import PaillierCrypto
from app.crypto.zkp import ZKPBallotVerifier
from credential_binding import summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--samples", type=int, default=20)
    args = parser.parse_args()
    if args.samples < 2:
        parser.error("At least two measured samples are required.")

    public_key, _ = generate_paillier_keypair(n_length=2048)
    modulus = str(public_key.n)
    choice = [0, 1, 0, 0]
    election_id = "selection-proof-timing"
    nullifier = "01" * 32
    generation, verification = [], []
    for _ in range(args.samples + 2):
        vector, randomness = PaillierCrypto.encrypt_vector_with_randomness(public_key, choice)
        start = time.perf_counter_ns()
        proof = ZKPBallotVerifier.generate_ballot_validity_proof(
            choice, vector, modulus, election_id, randomness, nullifier=nullifier,
        )
        done = time.perf_counter_ns()
        valid = ZKPBallotVerifier.verify_ballot_validity_proof(
            proof, vector, modulus, election_id, nullifier=nullifier,
        )
        checked = time.perf_counter_ns()
        if not valid:
            raise RuntimeError("Generated nullifier-bound selection proof failed verification.")
        generation.append((done - start) / 1e6)
        verification.append((checked - done) / 1e6)

    result = {
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "candidate_count": len(choice),
        "modulus_bits": public_key.n.bit_length(),
        "proof_type": proof["type"],
        "generation": summary(generation[2:]),
        "verification": summary(verification[2:]),
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
