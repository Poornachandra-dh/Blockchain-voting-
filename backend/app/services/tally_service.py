"""
AegisVote Tally & Threshold Decryption Ceremony Service
Handles:
1. Homomorphic vector aggregation across all accepted encrypted ballots.
2. 3-Authority Threshold Decryption ceremony (2-of-3 threshold).
3. Candidate results computation.
"""

from typing import Dict, Any, List
import json
import os
from app.crypto.paillier import PaillierCrypto
from app.crypto.threshold import ThresholdCoordinator
from app.schemas.election import ElectionStatus
from app.schemas.audit import CandidateResult
from app.services.election_service import election_service
from app.services.fabric_service import fabric_service
from app.verify_fabric_tally import verify_fabric_tally


class TallyService:
    def execute_tally_ceremony(self, election_id: str) -> Dict[str, Any]:
        election = election_service.get_election(election_id)
        if not election:
            raise ValueError(f"Election '{election_id}' not found.")

        if not election.accepted_ballots:
            raise ValueError("Cannot tally an election with zero accepted ballots.")

        # Close voting window if still open
        election.status = ElectionStatus.CLOSED

        # 1. Homomorphic Aggregation (fail closed; no plaintext fallback)
        all_encrypted_vectors = [b["encrypted_vector"] for b in election.accepted_ballots]
        aggregate_vector = PaillierCrypto.aggregate_ciphertexts(
            public_key=election.public_key,
            ciphertexts=all_encrypted_vectors
        )

        # 2. 2-of-3 Shamir Threshold Decryption Ceremony (each authority holds only its share)
        shares = []
        for auth in election.authorities.values():
            share = auth.submit_key_share(election_id=election_id)
            if ThresholdCoordinator.verify_partial_share(share, election_id):
                shares.append(share)

        if len(shares) < 2:
            raise RuntimeError("Threshold decryption failed: Insufficient valid authority shares.")

        # 3. Reconstruct lambda over F_P from 2 shares, decrypt aggregate, and generate public tally ZKP
        final_totals = ThresholdCoordinator.combine_shares_and_finalize_tally(
            shares=shares,
            public_key=election.public_key,
            prime_p=election.shamir_prime,
            encrypted_aggregate_vector=aggregate_vector,
            threshold=2,
        )
        tally_proof = ThresholdCoordinator.generate_tally_decryption_proof(
            shares=shares,
            public_key=election.public_key,
            prime_p=election.shamir_prime,
            encrypted_aggregate_vector=aggregate_vector,
            totals=final_totals,
            election_id=election_id,
            threshold=2,
        )
        if not ThresholdCoordinator.verify_tally_decryption_proof(
            proofs=tally_proof,
            public_key=election.public_key,
            encrypted_aggregate_vector=aggregate_vector,
            totals=final_totals,
            election_id=election_id,
        ):
            raise RuntimeError("Tally decryption proof self-check failed.")

        # Commit tally & Merkle root to Fabric BEFORE publishing local TALLIED state
        fabric_committed = False
        if fabric_service.is_network_online():
            peer_election = fabric_service.query_election(election_id)
            if peer_election is None or peer_election.get("status") not in {"ACTIVE", "TALLIED"}:
                raise RuntimeError("Expected an active or finalized election on the selected Fabric peer.")
            already_finalized = peer_election["status"] == "TALLIED"
            if already_finalized and (
                peer_election.get("merkle_root") != election.merkle_root
                or peer_election.get("tally_results") != final_totals
            ):
                raise RuntimeError("Fabric already contains a different finalized tally.")
            # Validate the proposed result against peer records before submitting it.
            verify_fabric_tally(
                election_id,
                {
                    **peer_election,
                    "status": "TALLIED",
                    "ballot_count": (
                        peer_election.get("ballot_count")
                        if already_finalized else len(all_encrypted_vectors)
                    ),
                    "tally_results": final_totals,
                },
                fabric_service.query_ballots(election_id),
                tally_proof,
            )
            if not already_finalized:
                fabric_service.finalize_tally(
                    election_id=election_id,
                    merkle_root=election.merkle_root,
                    tally_results_json=json.dumps(final_totals),
                )
            fabric_committed = True
        elif getattr(election, "requires_fabric", False) or os.getenv("VOTECREST_LIVE_DEMO") == "1" or os.getenv("REQUIRE_FABRIC", "false").lower() == "true":
            raise RuntimeError("Fabric network unavailable: fail-closed mode rejects local-only tally finalization.")

        election.final_tally = final_totals
        election.tally_proof = tally_proof
        election.fabric_tally_committed = fabric_committed
        election.status = ElectionStatus.TALLIED

        # 4. Map Totals to Candidates
        total_votes = sum(final_totals)
        candidate_results = []
        winner_name = None
        max_votes = -1

        for idx, candidate in enumerate(election.candidates):
            votes = final_totals[idx] if idx < len(final_totals) else 0
            pct = round((votes / total_votes * 100), 2) if total_votes > 0 else 0.0
            candidate_results.append(CandidateResult(
                candidate_id=candidate.id,
                name=candidate.name,
                party=candidate.party or "Independent",
                votes=votes,
                percentage=pct
            ))
            if votes > max_votes and candidate.name != "NOTA (None of the Above)":
                max_votes = votes
                winner_name = candidate.name

        return {
            "election_id": election_id,
            "total_ballots": len(election.accepted_ballots),
            "fabric_tally_committed": fabric_committed,
            "aggregate_vector": aggregate_vector,
            "tally_proof": tally_proof,
            "candidate_results": [c.model_dump() for c in candidate_results],
            "winner": winner_name,
            "participating_authorities": [s["org_id"] for s in shares]
        }


tally_service = TallyService()

