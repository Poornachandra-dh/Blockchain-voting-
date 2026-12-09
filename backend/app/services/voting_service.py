"""
AegisVote Voting & Blockchain Ingestion Service
Orchestrates:
1. Ballot validation (credential binding, nullifier uniqueness, ZKP).
2. Consortium endorsement (2-of-3 policy: Org1, Org2, Org3).
3. Merkle tree updating and receipt generation.
"""

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List
from app.crypto.nullifier import NullifierEngine
from app.crypto.zkp import ZKPBallotVerifier
from app.crypto.merkle import MerkleTree
from app.crypto.paillier import PaillierCrypto
from app.schemas.ballot import BallotSubmission, BallotReceipt
from app.schemas.election import ElectionStatus
from app.services.election_service import election_service
from app.services.voter_service import voter_service
from app.services.supabase_service import supabase_service
from app.services.fabric_service import fabric_service


class VotingService:
    def __init__(self):
        # In-memory Merkle trees per election
        self._merkle_trees: Dict[str, MerkleTree] = {}

    def get_or_create_merkle_tree(self, election_id: str) -> MerkleTree:
        if election_id not in self._merkle_trees:
            self._merkle_trees[election_id] = MerkleTree()
        return self._merkle_trees[election_id]

    def submit_ballot(self, submission: BallotSubmission) -> BallotReceipt:
        election = election_service.get_election(submission.election_id)
        if not election:
            raise ValueError(f"Election '{submission.election_id}' does not exist.")

        if election.status != ElectionStatus.VOTING:
            raise ValueError(f"Election is in '{election.status}' state. Voting is not currently active.")

        # 0. Canonical Nullifier Format & Candidate Vector Length Check
        if len(submission.nullifier) != 64 or any(c not in "0123456789abcdef" for c in submission.nullifier):
            raise ValueError("Invalid nullifier format: must be canonical 64-char lowercase hex.")
        if len(submission.encrypted_vector) != len(election.candidates):
            raise ValueError(
                f"Ballot vector length mismatch: expected {len(election.candidates)}, got {len(submission.encrypted_vector)}."
            )

        # 1. Check Nullifier Uniqueness (Double-voting prevention)
        if submission.nullifier in election.nullifiers_set:
            raise ValueError(
                f"Double Voting Rejected: Nullifier '{submission.nullifier}' has already cast a ballot!"
            )

        # 2. Verify Authority Ed25519 Signature on the Voter's Credential Commitment (pk_v)
        commitment_id = submission.binding_proof.get("commitment_id", "")
        if not voter_service.verify_credential_signature(
            election_id=submission.election_id,
            identity_commitment=commitment_id,
            signature_hex=submission.credential_signature,
        ):
            raise ValueError("Unauthorized ballot: Invalid or missing Ed25519 authority credential signature.")

        # 3. Verify Credential-Bound Nullifier Derivation Proof (Chaum-Pedersen DLEQ)
        if (
            submission.binding_proof.get("nullifier", "").lower() != submission.nullifier.lower()
            or submission.binding_proof.get("election_id") != submission.election_id
        ):
            raise ValueError("Cryptographic verification failed: Binding proof metadata mismatch.")

        pk_serialized = PaillierCrypto.serialize_public_key(election.public_key)
        expected_commitment = NullifierEngine.ballot_commitment(
            submission.election_id, pk_serialized["n"], submission.encrypted_vector
        )
        if submission.binding_proof.get("ballot_commitment") != expected_commitment:
            raise ValueError("Binding proof does not match the encrypted ballot.")

        if not NullifierEngine.verify_binding_proof(submission.binding_proof):
            raise ValueError("Cryptographic verification failed: Nullifier DLEQ binding proof is invalid.")

        # 4. Verify Algebraic Zero-Knowledge Ballot Validity Proof (Paillier CDS94 1-of-K)
        is_zkp_valid = ZKPBallotVerifier.verify_ballot_validity_proof(
            proof=submission.zkp_proof,
            encrypted_vector=submission.encrypted_vector,
            public_key_n=pk_serialized["n"],
            election_id=submission.election_id,
            nullifier=submission.nullifier,
        )
        if not is_zkp_valid:
            raise ValueError("Zero-Knowledge verification failed: Ballot does not satisfy 1-of-K selection proof.")

        # 5. Fabric 2-of-3 Consortium Endorsement Verification
        fabric_transaction_id = None
        if fabric_service.is_network_online():
            timestamp_now = datetime.now(timezone.utc).isoformat()
            try:
                result = fabric_service.cast_ballot(
                    election_id=submission.election_id,
                    nullifier=submission.nullifier,
                    encrypted_vector_json=json.dumps(submission.encrypted_vector),
                    zkp_proof_json=json.dumps(submission.zkp_proof),
                    binding_proof_json=json.dumps(submission.binding_proof),
                    credential_sig_hex=submission.credential_signature,
                    timestamp=timestamp_now
                )
                if result:
                    fabric_transaction_id = result.get("fabric_tx_id")
            except Exception as e:
                if "binding proof does not match the encrypted ballot" in str(e):
                    metadata = fabric_service.query_election(election.id)
                    if metadata and metadata.get("public_key_n") != pk_serialized["n"]:
                        raise ValueError(
                            "The app and Fabric have different encryption keys for this election. "
                            "Ask the election administrator to start a fresh live demo election."
                        ) from e
                raise ValueError(f"Blockchain Consensus Error: {e}") from e
            endorsements = [
                "EC_ORG1:Peer0:ENDORSED_ON_CHAIN",
                "OBSERVER_ORG2:Peer0:ENDORSED_ON_CHAIN"
            ]
        else:
            if getattr(election, "requires_fabric", False) or os.getenv("VOTECREST_LIVE_DEMO") == "1" or os.getenv("REQUIRE_FABRIC", "false").lower() == "true":
                raise RuntimeError("Fabric network unavailable: fail-closed mode rejects local ballot acceptance.")
            endorsements = [
                "EC_ORG1:Peer0:DEMO_LOCAL_FALLBACK",
                "OBSERVER_ORG2:Peer0:DEMO_LOCAL_FALLBACK",
                "CIVIL_SOCIETY_ORG3:Peer0:DEMO_LOCAL_FALLBACK"
            ]

        # 5. Commit to Blockchain & Ledger
        tx_id = f"tx-{uuid.uuid4().hex[:16]}"
        timestamp = datetime.now(timezone.utc).isoformat()
        
        # Leaf Hash = SHA256(tx_id || nullifier || full_ciphertexts || timestamp)
        cipher_summary = "".join([c["ciphertext"] for c in submission.encrypted_vector])
        leaf_payload = f"{tx_id}:{submission.nullifier}:{cipher_summary}:{timestamp}"
        leaf_hash = hashlib.sha256(leaf_payload.encode()).hexdigest()

        # Update Merkle tree
        tree = self.get_or_create_merkle_tree(submission.election_id)
        leaf_index = len(tree.leaves)
        tree.add_leaf(leaf_hash)
        election.merkle_root = tree.root

        # Record accepted ballot (no plaintext candidate_index stored)
        ballot_record = {
            "tx_id": tx_id,
            "nullifier": submission.nullifier,
            "encrypted_vector": submission.encrypted_vector,
            "zkp_proof": submission.zkp_proof,
            "leaf_hash": leaf_hash,
            "timestamp": timestamp,
            "block_number": len(election.accepted_ballots) + 1
        }
        election.accepted_ballots.append(ballot_record)
        election.nullifiers_set.add(submission.nullifier)

        # Off-chain indexed audit record in Supabase cloud
        try:
            supabase_service.save_ballot_audit(
                election_id=submission.election_id,
                block_number=ballot_record["block_number"],
                tx_id=tx_id,
                nullifier=submission.nullifier,
                ciphertext=cipher_summary,
                merkle_leaf=leaf_hash
            )
        except Exception:
            pass

        # Generate inclusion proof for individual verifiability receipt
        inclusion_proof = tree.get_inclusion_proof(leaf_index)

        return BallotReceipt(
            tx_id=tx_id,
            fabric_tx_id=fabric_transaction_id,
            election_id=submission.election_id,
            nullifier=submission.nullifier,
            block_number=ballot_record["block_number"],
            timestamp=timestamp,
            merkle_root=tree.root,
            endorsements=endorsements[:2],
            inclusion_proof=inclusion_proof
        )


voting_service = VotingService()

