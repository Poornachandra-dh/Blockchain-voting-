"""Exercise the public verifier with real proofs and deliberately inconsistent records."""

import copy
import json

import pytest

from app.crypto.paillier import PaillierCrypto
from app.crypto.threshold import ThresholdCoordinator, split_paillier_lambda
from app.crypto.zkp import ZKPBallotVerifier
from app.verify_fabric_tally import verify_fabric_tally


@pytest.fixture(scope="module")
def election_evidence():
    election_id = "verify-tally-test"
    public_key, private_key = PaillierCrypto.generate_keypair(n_length=512)
    prime, shares = split_paillier_lambda(private_key, total_shares=3, threshold=2)
    ballots, vectors = [], []
    for idx, choice in enumerate(([1, 0], [0, 1], [1, 0])):
        vector, randomness = PaillierCrypto.encrypt_vector_with_randomness(public_key, choice)
        proof = ZKPBallotVerifier.generate_ballot_validity_proof(
            choice, vector, str(public_key.n), election_id, randomness
        )
        vectors.append(vector)
        ballots.append({
            "election_id": election_id,
            "nullifier": str(idx),
            "encrypted_vector": json.dumps(vector),
            "zkp_proof": json.dumps(proof),
        })

    totals = [2, 1]
    tally_proof = ThresholdCoordinator.generate_tally_decryption_proof(
        shares=[{"share_index": idx, "key_share": shares[idx]} for idx in (1, 2)],
        public_key=public_key,
        prime_p=prime,
        encrypted_aggregate_vector=PaillierCrypto.aggregate_ciphertexts(public_key, vectors),
        totals=totals,
        election_id=election_id,
    )
    election = {
        "election_id": election_id,
        "status": "TALLIED",
        "ballot_count": len(ballots),
        "candidates": ["A", "B"],
        "public_key_n": str(public_key.n),
        "public_key_g": str(public_key.g),
        "tally_results": totals,
    }
    return election_id, election, ballots, tally_proof


def test_verifies_committed_ballots_and_published_totals(election_evidence):
    assert verify_fabric_tally(*election_evidence) == [2, 1]


@pytest.mark.parametrize(
    ("alteration", "error"),
    [
        ("missing", "ballot count"),
        ("duplicate", "duplicate ballot nullifier"),
        ("ciphertext", "ballot validity proof"),
        ("total", "Tally proof"),
        ("proof", "Tally proof"),
    ],
)
def test_rejects_inconsistent_election_evidence(election_evidence, alteration, error):
    election_id, election, ballots, tally_proof = copy.deepcopy(election_evidence)
    if alteration == "missing":
        ballots.pop()
    elif alteration == "duplicate":
        ballots[1] = ballots[0]
    elif alteration == "ciphertext":
        vector = json.loads(ballots[0]["encrypted_vector"])
        vector[0]["ciphertext"] = "1"
        ballots[0]["encrypted_vector"] = json.dumps(vector)
    elif alteration == "total":
        election["tally_results"] = [1, 2]
    else:
        tally_proof[0]["z"] = "0"

    with pytest.raises(ValueError, match=error):
        verify_fabric_tally(election_id, election, ballots, tally_proof)
