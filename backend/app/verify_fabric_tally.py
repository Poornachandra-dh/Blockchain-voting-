"""Check a published decryption proof using ballots from a selected Fabric peer."""

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List

from phe.paillier import PaillierPublicKey

from app.crypto.paillier import PaillierCrypto
from app.crypto.threshold import ThresholdCoordinator
from app.crypto.zkp import ZKPBallotVerifier
from app.services.fabric_service import FabricService


def verify_fabric_tally(
    election_id: str,
    election: Dict[str, Any],
    ballots: List[Dict[str, Any]],
    tally_proof: List[Dict[str, str]],
) -> List[int]:
    """Return verified totals or raise ValueError for inconsistent evidence."""
    if election.get("election_id") != election_id or election.get("status") != "TALLIED":
        raise ValueError("Expected a finalized election matching the requested ID.")

    count = election.get("ballot_count")
    if type(count) is not int or count <= 0 or count != len(ballots):
        raise ValueError("Committed ballot count does not match the retrieved ballot list.")

    candidates = election.get("candidates")
    totals = election.get("tally_results")
    if (
        not isinstance(candidates, list)
        or not candidates
        or not isinstance(totals, list)
        or len(totals) != len(candidates)
        or any(type(total) is not int or not 0 <= total <= count for total in totals)
        or sum(totals) != count
    ):
        raise ValueError("Published totals do not match the candidate list and ballot count.")

    try:
        modulus = int(election["public_key_n"])
        generator = int(election["public_key_g"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Invalid Paillier public key in the election record.") from exc
    if modulus <= count or generator != modulus + 1:
        raise ValueError("Invalid Paillier public key or tally bound.")
    public_key = PaillierPublicKey(modulus)

    seen = set()
    vectors = []
    for ballot in ballots:
        if not isinstance(ballot, dict) or ballot.get("election_id") != election_id:
            raise ValueError("Retrieved ballot belongs to a different election or is malformed.")

        nullifier = ballot.get("nullifier")
        if not isinstance(nullifier, str) or not nullifier or nullifier in seen:
            raise ValueError("Missing or duplicate ballot nullifier.")
        seen.add(nullifier)

        try:
            vector = json.loads(ballot["encrypted_vector"])
            proof = json.loads(ballot["zkp_proof"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Cannot decode a committed ballot or its proof.") from exc
        if not isinstance(proof, dict):
            raise ValueError("Committed ballot validity proof is malformed.")
        if not isinstance(vector, list) or len(vector) != len(candidates):
            raise ValueError("Committed ballot has the wrong candidate count.")
        if not ZKPBallotVerifier.verify_ballot_validity_proof(
            proof=proof,
            encrypted_vector=vector,
            public_key_n=str(modulus),
            election_id=election_id,
            nullifier=nullifier if proof.get("type") != "PAILLIER_CDS94_NIZK" else None,
        ):
            raise ValueError("Committed ballot validity proof failed.")
        vectors.append(vector)

    aggregate = PaillierCrypto.aggregate_ciphertexts(public_key, vectors)
    if not ThresholdCoordinator.verify_tally_decryption_proof(
        proofs=tally_proof,
        public_key=public_key,
        encrypted_aggregate_vector=aggregate,
        totals=totals,
        election_id=election_id,
    ):
        raise ValueError("Tally proof did not verify against the committed ballots.")
    return totals


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("election_id")
    parser.add_argument("results_file", type=Path, help="JSON saved from the tally results endpoint")
    parser.add_argument("--cli-container", default="aegis_cli", help="CLI configured for the peer to query")
    args = parser.parse_args()

    try:
        results = json.loads(args.results_file.read_text())
        if results.get("election_id") != args.election_id:
            raise ValueError("Proof file does not match the requested election.")
        fabric = FabricService(cli_container=args.cli_container)
        election = fabric.query_election(args.election_id)
        if election is None:
            raise ValueError("Could not read the election from Fabric.")
        totals = verify_fabric_tally(
            args.election_id, election, fabric.query_ballots(args.election_id), results["tally_proof"]
        )
    except (AttributeError, KeyError, OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
        parser.exit(1, f"Tally verification failed: {exc}\n")

    print(json.dumps({"election_id": args.election_id, "verified_totals": totals}))


if __name__ == "__main__":
    main()
