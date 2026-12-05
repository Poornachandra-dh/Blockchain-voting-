"""
Comprehensive Cryptographic & Voting Pipeline Test Suite
Tests:
1. Paillier Homomorphic Vector Aggregation & Decryption
2. Credential-Bound Nullifier Derivation & Zero-Knowledge Binding
3. Zero-Knowledge 1-of-K Ballot Validity Proofs
4. Merkle Tree Root Calculation & Inclusion Proofs
5. 2-of-3 Threshold Decryption Ceremony
6. End-to-End Election Cycle (Register -> Credential -> Vote -> Tally -> 3-Org Audit)
7. Security: Duplicate-Vote Nullifier Attack Interception
"""

import json

import pytest
from app.crypto.paillier import PaillierCrypto
from app.crypto.nullifier import NullifierEngine
from app.crypto.zkp import ZKPBallotVerifier
from app.crypto.merkle import MerkleTree
from app.crypto.threshold import ThresholdDecryptionAuthority, ThresholdCoordinator
from app.services.election_service import election_service
from app.services.voter_service import voter_service
from app.services.voting_service import voting_service
from app.services.tally_service import tally_service
from app.services.audit_service import audit_service
from app.schemas.ballot import BallotSubmission
from app.schemas.voter import VoterRegister


def test_paillier_homomorphic_tally():
    """Verify that multiplying Paillier ciphertexts sums the underlying votes."""
    pub_key, priv_key = PaillierCrypto.generate_keypair(n_length=1024)

    # 3 voters:
    # Voter 1 votes for Candidate 1: [0, 1, 0]
    # Voter 2 votes for Candidate 1: [0, 1, 0]
    # Voter 3 votes for Candidate 0: [1, 0, 0]
    # Expected totals: Candidate 0 = 1, Candidate 1 = 2, Candidate 2 = 0
    b1 = PaillierCrypto.encrypt_vector(pub_key, [0, 1, 0])
    b2 = PaillierCrypto.encrypt_vector(pub_key, [0, 1, 0])
    b3 = PaillierCrypto.encrypt_vector(pub_key, [1, 0, 0])

    # Homomorphic aggregation
    agg_vector = PaillierCrypto.aggregate_ciphertexts(pub_key, [b1, b2, b3])

    # Controlled decryption
    decrypted_totals = PaillierCrypto.decrypt_vector(priv_key, agg_vector)
    assert decrypted_totals == [1, 2, 0]


def test_credential_bound_nullifier():
    """Verify nullifier determinism and zero-knowledge binding proof."""
    secret, salt = NullifierEngine.generate_voter_keypair()
    election_id = "test-election-2026"

    # Commitment for registration (2048-bit MODP public key hex)
    c_id = NullifierEngine.create_identity_commitment(secret, salt)
    assert len(c_id) >= 256

    # Derive nullifier
    nf1 = NullifierEngine.derive_nullifier(secret, election_id)
    nf2 = NullifierEngine.derive_nullifier(secret, election_id)
    # Must be deterministic
    assert nf1 == nf2

    # Different election ID must yield a different nullifier
    nf_other_election = NullifierEngine.derive_nullifier(secret, "another-election-2027")
    assert nf1 != nf_other_election

    # Generate and verify DLEQ binding proof
    proof = NullifierEngine.generate_binding_proof(
        voter_secret=secret,
        blinding_factor=salt,
        election_id=election_id,
        ballot_commitment="dummy-ballot-commitment"
    )
    assert NullifierEngine.verify_binding_proof(proof) is True

    # Adversarial check: swapping to a different voter_secret's nullifier must fail DLEQ
    other_secret, _ = NullifierEngine.generate_voter_keypair()
    tampered = dict(proof)
    tampered["nf_point"] = NullifierEngine.derive_nullifier_point(other_secret, election_id)
    tampered["nullifier"] = NullifierEngine.derive_nullifier(other_secret, election_id)
    assert NullifierEngine.verify_binding_proof(tampered) is False


def test_zkp_ballot_validity():
    """Verify algebraic CDS94 1-of-K selection proof passes for valid vote and rejects ballot stuffing."""
    pub_key, _ = PaillierCrypto.generate_keypair(n_length=1024)
    pk_dict = PaillierCrypto.serialize_public_key(pub_key)
    election_id = "election-zkp-test"

    valid_vote = [0, 1, 0, 0]
    encrypted_vote, randomness = PaillierCrypto.encrypt_vector_with_randomness(pub_key, valid_vote)

    proof = ZKPBallotVerifier.generate_ballot_validity_proof(
        vote_vector=valid_vote,
        encrypted_vector=encrypted_vote,
        public_key_n=pk_dict["n"],
        election_id=election_id,
        randomness=randomness,
    )

    assert ZKPBallotVerifier.verify_ballot_validity_proof(
        proof=proof,
        encrypted_vector=encrypted_vote,
        public_key_n=pk_dict["n"],
        election_id=election_id,
    ) is True

    # Adversarial check: ballot stuffing [100, 0, 0, 0] with a valid proof from [0, 1, 0, 0] must fail
    stuffed_vote, _ = PaillierCrypto.encrypt_vector_with_randomness(pub_key, [100, 0, 0, 0])
    assert ZKPBallotVerifier.verify_ballot_validity_proof(
        proof=proof,
        encrypted_vector=stuffed_vote,
        public_key_n=pk_dict["n"],
        election_id=election_id,
    ) is False


def test_merkle_tree_and_inclusion_receipt():
    """Verify Merkle tree construction and voter inclusion proof."""
    leaves = [
        "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90",
        "b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90a1",
        "c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2",
        "d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3"
    ]
    tree = MerkleTree(leaves)
    root = tree.root
    assert len(root) == 64

    # Get inclusion proof for leaf 2
    proof = tree.get_inclusion_proof(2)
    assert MerkleTree.verify_inclusion_proof(leaves[2], proof, root) is True


def test_end_to_end_voting_and_audit(monkeypatch):
    """
    Executes the complete 10-stage election workflow:
    1. Register voter
    2. Request anonymous credential
    3. Generate client-side vote & proofs
    4. Cast ballot on ledger
    5. Execute 2-of-3 threshold homomorphic tally
    6. Run 3-Authority independent 6-check audit
    """
    import uuid
    from app.schemas.election import Candidate, ElectionCreate, ElectionStatus
    from app.services.fabric_service import fabric_service

    created = election_service.create_election(
        ElectionCreate(
            title=f"E2E Audit Test {uuid.uuid4().hex[:6]}",
            description="End-to-end cryptographic pipeline test",
            candidates=[
                Candidate(id=0, name="Dr. A. Sharma", party="Progressive Alliance"),
                Candidate(id=1, name="Prof. B. Rao", party="Tech & Integrity Forum"),
                Candidate(id=2, name="Ms. C. Patel", party="Democratic Youth Front"),
                Candidate(id=3, name="NOTA (None of the Above)", party="Independent"),
            ],
        )
    )
    election = election_service.get_election(created.id)
    assert election is not None
    election.status = ElectionStatus.VOTING
    if fabric_service.is_network_online():
        fabric_service.init_election(
            election_id=election.id,
            title=election.title,
            candidates=[c.name for c in election.candidates],
            pub_key_n=str(election.public_key.n),
            pub_key_g=str(election.public_key.g),
            authority_pub_key_hex=voter_service.get_authority_public_key_hex(),
        )

    # Step 1 & 2: Voter generates secret and requests credential
    voter_secret, salt = NullifierEngine.generate_voter_keypair()
    c_id = NullifierEngine.create_identity_commitment(voter_secret, salt)

    cred = voter_service.issue_anonymous_credential(
        voter_id="VOTER-001",
        election_id=election.id,
        identity_commitment=c_id
    )
    assert cred.status == "VALID"

    # Step 3: Prepare ballot for candidate 1 (Prof. B. Rao)
    vote_vec = [0, 1, 0, 0]
    enc_vector, randomness = PaillierCrypto.encrypt_vector_with_randomness(election.public_key, vote_vec)
    pk_dict = PaillierCrypto.serialize_public_key(election.public_key)

    # Derivations & Proofs
    nullifier = NullifierEngine.derive_nullifier(voter_secret, election.id)
    zkp_proof = ZKPBallotVerifier.generate_ballot_validity_proof(
        vote_vector=vote_vec,
        encrypted_vector=enc_vector,
        public_key_n=pk_dict["n"],
        election_id=election.id,
        randomness=randomness,
        nullifier=nullifier,
    )
    assert ZKPBallotVerifier.verify_ballot_validity_proof(
        zkp_proof, enc_vector, pk_dict["n"], election.id, nullifier=nullifier
    )
    other_nullifier = ("0" if nullifier[0] != "0" else "1") + nullifier[1:]
    assert not ZKPBallotVerifier.verify_ballot_validity_proof(
        zkp_proof, enc_vector, pk_dict["n"], election.id, nullifier=other_nullifier
    )
    assert not ZKPBallotVerifier.verify_ballot_validity_proof(
        {**zkp_proof, "type": "PAILLIER_CDS94_NIZK"},
        enc_vector, pk_dict["n"], election.id, nullifier=nullifier,
    )
    binding_proof = NullifierEngine.generate_binding_proof(
        voter_secret=voter_secret,
        blinding_factor=salt,
        election_id=election.id,
        ballot_commitment=NullifierEngine.ballot_commitment(election.id, pk_dict["n"], enc_vector)
    )

    # Step 4: Cast Ballot (forged credential signature must be rejected)
    forged_submission = BallotSubmission(
        election_id=election.id,
        nullifier=nullifier,
        encrypted_vector=enc_vector,
        zkp_proof=zkp_proof,
        binding_proof=binding_proof,
        credential_signature="00" * 64,
    )
    with pytest.raises(ValueError, match="Ed25519"):
        voting_service.submit_ballot(forged_submission)

    submission = BallotSubmission(
        election_id=election.id,
        nullifier=nullifier,
        encrypted_vector=enc_vector,
        zkp_proof=zkp_proof,
        binding_proof=binding_proof,
        credential_signature=cred.authority_signature,
    )
    other_choice = [1, 0, 0, 0]
    other_vector, other_randomness = PaillierCrypto.encrypt_vector_with_randomness(
        election.public_key, other_choice
    )
    other_proof = ZKPBallotVerifier.generate_ballot_validity_proof(
        other_choice, other_vector, pk_dict["n"], election.id, other_randomness, nullifier=nullifier
    )
    assert ZKPBallotVerifier.verify_ballot_validity_proof(
        other_proof, other_vector, pk_dict["n"], election.id, nullifier=nullifier
    )
    mismatched = submission.model_copy(update={
        "encrypted_vector": other_vector, "zkp_proof": other_proof,
    })
    with pytest.raises(ValueError, match="does not match the encrypted ballot"):
        voting_service.submit_ballot(mismatched)
    assert nullifier not in election.nullifiers_set

    receipt = voting_service.submit_ballot(submission)
    assert receipt.tx_id.startswith("tx-")
    assert receipt.merkle_root == election.merkle_root

    # Step 5: Duplicate Vote Attack Prevention
    with pytest.raises(ValueError, match="Double Voting Rejected"):
        voting_service.submit_ballot(submission)

    # A failed Fabric finalization must leave the tally unpublished and retryable.
    def fail_finalization(**_kwargs):
        raise RuntimeError("Fabric finalization failed")

    with monkeypatch.context() as patch:
        patch.setattr(fabric_service, "is_network_online", lambda: True)
        patch.setattr(fabric_service, "query_election", lambda _: {
            "election_id": election.id, "status": "ACTIVE",
            "candidates": [c.name for c in election.candidates],
            "public_key_n": str(election.public_key.n),
            "public_key_g": str(election.public_key.g),
        })
        patch.setattr(fabric_service, "query_ballots", lambda _: [])
        with pytest.raises(ValueError, match="ballot count"):
            tally_service.execute_tally_ceremony(election.id)
        patch.setattr(fabric_service, "query_ballots", lambda _: [{
            "election_id": election.id, "nullifier": nullifier,
            "encrypted_vector": json.dumps(enc_vector),
            "zkp_proof": json.dumps(zkp_proof),
        }])
        patch.setattr(fabric_service, "finalize_tally", fail_finalization)
        with pytest.raises(RuntimeError, match="Fabric finalization failed"):
            tally_service.execute_tally_ceremony(election.id)

    assert election.status == ElectionStatus.CLOSED
    assert election.final_tally is None
    assert election.tally_proof is None

    # Step 6: Tally & 2-of-3 Threshold Ceremony
    tally_result = tally_service.execute_tally_ceremony(election.id)
    assert tally_result["total_ballots"] >= 1
    assert "participating_authorities" in tally_result

    # Step 7: 3-Authority Independent Audit (6 checks)
    audit_report = audit_service.run_full_consortium_audit(election.id)
    assert audit_report.universal_verifiability_status == "VERIFIED"
    assert len(audit_report.authority_audits) == 3
    for auth_check in audit_report.authority_audits:
        assert auth_check.ballot_validity_passed is True
        assert auth_check.nullifier_uniqueness_passed is True
        assert auth_check.accepted_ballot_count_matched is True
        assert auth_check.ledger_integrity_verified is True
        assert auth_check.zkp_proofs_valid is True
        assert auth_check.tally_consistency_confirmed is True


def test_shamir_threshold_reconstruction():
    """Verify (2,3) Shamir sharing over F_P works for any 2-of-3 shares and rejects 1 share."""
    from app.crypto.threshold import split_paillier_lambda, reconstruct_lambda, decrypt_aggregate_with_lambda

    pub, priv = PaillierCrypto.generate_keypair(n_length=1024)
    prime_p, shares = split_paillier_lambda(priv, total_shares=3, threshold=2)

    b1 = PaillierCrypto.encrypt_vector(pub, [1, 0, 0, 0])
    b2 = PaillierCrypto.encrypt_vector(pub, [0, 1, 0, 0])
    agg = PaillierCrypto.aggregate_ciphertexts(pub, [b1, b2])

    # Any 2 of 3 shares reconstruct the exact tally
    for pair in [((1, shares[1]), (2, shares[2])), ((1, shares[1]), (3, shares[3])), ((2, shares[2]), (3, shares[3]))]:
        lam = reconstruct_lambda(list(pair), prime_p)
        assert decrypt_aggregate_with_lambda(pub, lam, agg) == [1, 1, 0, 0]

    # Single share must be rejected
    with pytest.raises(ValueError):
        reconstruct_lambda([(1, shares[1])], prime_p)

    # ElectionRecord must not retain raw private_key
    election = election_service.get_election("election-pesce-2026")
    assert not hasattr(election, "private_key")




def test_ballot_commitment_transcript():
    vector = [{"ciphertext": "123", "exponent": 0}, {"ciphertext": "456", "exponent": 0}]
    digest = NullifierEngine.ballot_commitment("é|1", "77", vector)
    assert digest == "5b26918a7601c3c2499bf149f11f2b9662de7bccb4c097d778dcd1b556a2083a"
    assert NullifierEngine.ballot_commitment("é|1", "77", vector[::-1]) != digest
    assert NullifierEngine.ballot_commitment("é|2", "77", vector) != digest
    assert NullifierEngine.ballot_commitment("é|1", "79", vector) != digest
    with pytest.raises(ValueError, match="canonical positive integer"):
        NullifierEngine.ballot_commitment("é|1", "77", [{"ciphertext": "123", "exponent": 1}])
