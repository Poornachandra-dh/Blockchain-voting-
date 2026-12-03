"""
Live Integration Test: Hyperledger Fabric 3-Organization Consortium
Tests:
1. Consortium Peer & Orderer Connectivity
2. Smart Contract (voting_cc) World State Query
3. End-to-End Ballot Casting with 2-of-3 Endorsement (Ed25519 + DLEQ + CDS94)
4. Double-Voting Rejection Enforced by Blockchain Nullifier State
"""

import subprocess
import sys
import uuid
from app.services.fabric_service import fabric_service
from app.services.election_service import election_service
from app.services.voter_service import voter_service
from app.services.voting_service import voting_service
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

    # Step 1: Generate voter secret & signed Ed25519 credential
    voter_secret, salt = NullifierEngine.generate_voter_keypair()
    c_id = NullifierEngine.create_identity_commitment(voter_secret, salt)
    cred_sig = voter_service._authority_signing_key.sign(
        f"CREDENTIAL:{election.id}:{c_id.lower()}".encode("utf-8")
    ).hex()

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
    )
    binding_proof = NullifierEngine.generate_binding_proof(
        voter_secret=voter_secret,
        blinding_factor=salt,
        election_id=election.id,
        ballot_commitment=enc_vector[0]["ciphertext"][:16],
    )

    submission = BallotSubmission(
        election_id=election.id,
        nullifier=nullifier,
        binding_proof=binding_proof,
        encrypted_vector=enc_vector,
        zkp_proof=zkp_proof,
        credential_signature=cred_sig,
    )

    # 1. Cast first ballot -> MUST SUCCEED on Fabric
    receipt = voting_service.submit_ballot(submission)
    assert receipt is not None
    assert receipt.tx_id is not None
    assert "ENDORSED_ON_CHAIN" in receipt.endorsements[0]

    # 2. Attempt double voting with SAME nullifier at gateway -> MUST BE REJECTED
    import json, pytest
    from datetime import datetime, timezone
    with pytest.raises(ValueError) as excinfo:
        voting_service.submit_ballot(submission)
    assert "Double Voting" in str(excinfo.value) or "already" in str(excinfo.value)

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

    # Verify the published proof using fresh queries to the Fabric peer.
    from app.api.v1.tally import get_election_results
    from app.services.tally_service import tally_service

    tally_service.execute_tally_ceremony(election.id)
    results = get_election_results(election.id)
    assert results["fabric_tally_committed"]
    proof_file = tmp_path / "tally-results.json"
    proof_file.write_text(json.dumps(results))
    verifier = subprocess.run(
        [sys.executable, "-m", "app.verify_fabric_tally", election.id, str(proof_file)],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert json.loads(verifier.stdout)["verified_totals"] == vote_vec
