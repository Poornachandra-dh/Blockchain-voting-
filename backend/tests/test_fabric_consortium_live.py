"""
Live Integration Test: Hyperledger Fabric 3-Organization Consortium
Tests:
1. Consortium Peer & Orderer Connectivity
2. Smart Contract (voting_cc) World State Query
3. End-to-End Ballot Casting with 2-of-3 Endorsement (Ed25519 + DLEQ + CDS94)
4. Double-Voting Rejection Enforced by Blockchain Nullifier State
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import uuid
from threading import Barrier

from fastapi.testclient import TestClient
import pytest

from main import app
from app.services.fabric_service import fabric_service
from app.services.election_service import election_service
from app.services.voter_service import voter_service
from app.crypto.paillier import PaillierCrypto
from app.crypto.nullifier import NullifierEngine
from app.crypto.zkp import ZKPBallotVerifier
from app.schemas.ballot import BallotSubmission
from app.schemas.election import Candidate, ElectionCreate, ElectionStatus


def test_fabric_network_health():
    """Verify that aegis_cli and Fabric network are online and responsive."""
    assert fabric_service.is_network_online() is True


def test_fabric_query_election():
    """Verify smart contract InitElection and QueryElection on votingchannel."""
    import time
    eid = f"query-test-{uuid.uuid4().hex[:8]}"
    pub, _ = PaillierCrypto.generate_keypair(n_length=2048)
    fabric_service.init_election(
        election_id=eid,
        title="Query Test Election",
        candidates=["A", "B", "C", "D"],
        pub_key_n=str(pub.n),
        pub_key_g=str(pub.g),
        authority_pub_key_hex=voter_service.get_authority_public_key_hex(),
    )
    election_meta = None
    for _ in range(5):
        election_meta = fabric_service.query_election(eid)
        if election_meta is not None:
            break
        time.sleep(0.5)
    assert election_meta is not None
    assert election_meta["election_id"] == eid
    assert election_meta["status"] == "ACTIVE"


def test_live_blockchain_ballot_casting_and_double_voting(tmp_path):
    """
    Initializes a fresh election on Fabric with 2048-bit Paillier + Ed25519 keys,
    submits a real encrypted ballot with CDS94 + DLEQ proofs,
    collects 2-of-3 endorsement, commits the block,
    and asserts that re-submitting with the same nullifier is REJECTED.
    """
    created = election_service.create_election(
        ElectionCreate(
            title=f"Live Consortium Test {uuid.uuid4().hex[:6]}",
            description="Live Fabric Endorsement Test",
            candidates=[
                Candidate(id=0, name="Cand A", party="Party A"),
                Candidate(id=1, name="Cand B", party="Party B"),
                Candidate(id=2, name="Cand C", party="Party C"),
                Candidate(id=3, name="NOTA", party="Independent"),
            ],
        )
    )
    election = election_service.get_election(created.id)
    assert election is not None
    election.status = ElectionStatus.VOTING

    fabric_service.init_election(
        election_id=election.id,
        title=election.title,
        candidates=[c.name for c in election.candidates],
        pub_key_n=str(election.public_key.n),
        pub_key_g=str(election.public_key.g),
        authority_pub_key_hex=voter_service.get_authority_public_key_hex(),
    )

    client = TestClient(app)
    endpoint = "/api/v1/voters/credential"
    assert client.post("/api/v1/voters/register", json={
        "voter_id": "OUTSIDE-ROLL",
        "full_name": "Synthetic Ineligible Account",
        "national_id": "SYNTHETIC-OUTSIDE-ROLL",
        "district": "Test district",
        "password": "synthetic-password",
    }).status_code == 201

    login = client.post("/api/v1/voters/login", json={
        "voter_id": "OUTSIDE-ROLL", "password": "synthetic-password"
    })
    assert login.status_code == 200
    denied = client.post(
        endpoint,
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        json={
            "voter_id": "OUTSIDE-ROLL",
            "election_id": election.id,
            "identity_commitment": NullifierEngine.create_identity_commitment("1234"),
        },
    )
    assert denied.status_code == 400 and "not eligible" in denied.json()["detail"]

    voter_id = "VOTER-001"
    login = client.post("/api/v1/voters/login", json={"voter_id": voter_id, "password": "password123"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    choices = [NullifierEngine.generate_voter_keypair() for _ in range(2)]
    keys = [NullifierEngine.create_identity_commitment(secret, salt) for secret, salt in choices]
    barrier = Barrier(2)

    def request_credential(key):
        barrier.wait(timeout=10)
        return client.post(endpoint, headers=headers, json={
            "voter_id": voter_id, "election_id": election.id, "identity_commitment": key,
        })

    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(request_credential, keys))
    assert sorted(response.status_code for response in responses) == [200, 400]
    rejected = next(response for response in responses if response.status_code == 400)
    assert "already been issued" in rejected.json()["detail"]
    winner = next(index for index, response in enumerate(responses) if response.status_code == 200)
    credential = responses[winner].json()
    voter_secret, salt = choices[winner]
    retry = subprocess.run(
        [
            sys.executable, "-c",
            "import sys; from app.services.voter_service import voter_service; "
            "print(voter_service.issue_anonymous_credential(*sys.argv[1:]).model_dump_json())",
            voter_id, election.id, keys[winner],
        ],
        check=True, capture_output=True, text=True, timeout=60,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert json.loads(retry.stdout) == credential
    cred_sig = credential["authority_signature"]

    # Step 2: Encrypt vector (vote for Candidate 1)
    k = len(election.candidates)
    candidate_choice = 1
    vote_vec = [1 if i == candidate_choice else 0 for i in range(k)]
    enc_vector, randomness = PaillierCrypto.encrypt_vector_with_randomness(election.public_key, vote_vec)
    pk_dict = PaillierCrypto.serialize_public_key(election.public_key)

    # Step 3: Compute Nullifier, CDS94 ZKP, and DLEQ Binding Proof
    nullifier = NullifierEngine.derive_nullifier(voter_secret, election.id)
    zkp_proof = ZKPBallotVerifier.generate_ballot_validity_proof(
        vote_vector=vote_vec,
        encrypted_vector=enc_vector,
        public_key_n=pk_dict["n"],
        election_id=election.id,
        randomness=randomness,
        nullifier=nullifier,
    )
    binding_proof = NullifierEngine.generate_binding_proof(
        voter_secret=voter_secret,
        blinding_factor=salt,
        election_id=election.id,
        ballot_commitment=NullifierEngine.ballot_commitment(election.id, pk_dict["n"], enc_vector),
    )

    submission = BallotSubmission(
        election_id=election.id,
        nullifier=nullifier,
        binding_proof=binding_proof,
        encrypted_vector=enc_vector,
        zkp_proof=zkp_proof,
        credential_signature=cred_sig,
    )

    # Exercise the deployed contract's commitment check before a nullifier is spent.
    wrong_commitment = {**binding_proof, "ballot_commitment": "0" * 64}
    with pytest.raises(RuntimeError, match="binding proof does not match the encrypted ballot"):
        fabric_service.cast_ballot(
            election_id=election.id,
            nullifier=nullifier,
            encrypted_vector_json=json.dumps(enc_vector),
            zkp_proof_json=json.dumps(zkp_proof),
            binding_proof_json=json.dumps(wrong_commitment),
            credential_sig_hex=cred_sig,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    cast = client.post("/api/v1/ballots/submit", json=submission.model_dump())
    assert cast.status_code == 201, cast.text
    assert "ENDORSED_ON_CHAIN" in cast.json()["endorsements"][0]
    assert [record["nullifier"] for record in fabric_service.query_ballots(election.id)] == [nullifier]

    duplicate = client.post("/api/v1/ballots/submit", json=submission.model_dump())
    assert duplicate.status_code == 400
    assert "Double Voting" in duplicate.json()["detail"]

    # 3. Bypass gateway and submit SAME nullifier directly to Fabric chaincode -> MUST BE REJECTED on-chain
    with pytest.raises(ValueError, match="Double voting detected"):
        fabric_service.cast_ballot(
            election_id=election.id,
            nullifier=nullifier,
            encrypted_vector_json=json.dumps(enc_vector),
            zkp_proof_json=json.dumps(zkp_proof),
            binding_proof_json=json.dumps(binding_proof),
            credential_sig_hex=cred_sig,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    # Finalize through the authority API and verify via a separate process.
    admin = client.post("/api/v1/voters/login", json={
        "voter_id": "ADMIN-EC-01", "password": "admin123",
    })
    assert admin.status_code == 200
    tally = client.post(
        f"/api/v1/tally/{election.id}/execute",
        headers={"Authorization": f"Bearer {admin.json()['access_token']}"},
    )
    assert tally.status_code == 200, tally.text
    response = client.get(f"/api/v1/tally/{election.id}/results")
    assert response.status_code == 200, response.text
    results = response.json()
    assert results["fabric_tally_committed"]
    proof_file = tmp_path / "tally-results.json"
    proof_file.write_text(json.dumps(results))
    verifier = subprocess.run(
        [sys.executable, "-m", "app.verify_fabric_tally", election.id, str(proof_file)],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert json.loads(verifier.stdout)["verified_totals"] == vote_vec
