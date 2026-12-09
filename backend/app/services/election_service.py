"""
AegisVote Election Service
Manages election lifecycles, key ceremonies, and consortium state.
"""

import os
import uuid
from threading import Lock
from datetime import datetime, timezone
from typing import Dict, List, Optional
from app.crypto.paillier import PaillierCrypto
from app.crypto.threshold import split_paillier_lambda, ThresholdDecryptionAuthority
from app.schemas.election import ElectionCreate, ElectionOut, ElectionStatus, Candidate


class ElectionRecord:
    def __init__(self, election_id: str, title: str, description: str, candidates: List[Candidate]):
        self.id = election_id
        self.title = title
        self.description = description
        self.candidates = candidates
        self.status = ElectionStatus.SETUP
        self.requires_fabric = False
        self.created_at = datetime.now(timezone.utc).isoformat()
        
        # Paillier 2048-bit public key + (2,3) Shamir shares of lambda over F_P (raw private key discarded)
        self.public_key, private_key = PaillierCrypto.generate_keypair(n_length=2048)
        self.shamir_prime, shares_map = split_paillier_lambda(private_key, total_shares=3, threshold=2)
        del private_key

        # Distribute shares to 3 isolated consortium authority instances
        self.authorities = {
            "EC_ORG1": ThresholdDecryptionAuthority(org_id="EC_ORG1", share_index=1, key_share=shares_map[1]),
            "OBSERVER_ORG2": ThresholdDecryptionAuthority(org_id="OBSERVER_ORG2", share_index=2, key_share=shares_map[2]),
            "CIVIL_SOCIETY_ORG3": ThresholdDecryptionAuthority(org_id="CIVIL_SOCIETY_ORG3", share_index=3, key_share=shares_map[3]),
        }
        del shares_map

        # Accepted Ballots & State
        self.accepted_ballots: List[Dict] = []
        self.nullifiers_set: set = set()
        self.merkle_root: str = "0000000000000000000000000000000000000000000000000000000000000000"

        # 3-Authority Partial Decryption Shares & Tally ZKP
        self.authority_shares: List[Dict] = []
        self.final_tally: Optional[List[int]] = None
        self.tally_proof: Optional[List[Dict[str, str]]] = None
        self.audit_report: Optional[Dict] = None

    def to_out_schema(self) -> ElectionOut:
        return ElectionOut(
            id=self.id,
            title=self.title,
            description=self.description,
            candidates=self.candidates,
            status=self.status,
            public_key=PaillierCrypto.serialize_public_key(self.public_key),
            accepted_ballot_count=len(self.accepted_ballots),
            merkle_root=self.merkle_root,
            created_at=self.created_at
        )


class ElectionService:
    def __init__(self):
        self._elections: Dict[str, ElectionRecord] = {}
        self._successors: dict[str, str] = {}
        self._successor_lock = Lock()
        self._init_default_election()

    def _init_default_election(self):
        """Creates an initial demo election so the system is ready immediately."""
        live_demo = os.getenv("VOTECREST_LIVE_DEMO") == "1"
        default_id = f"election-demo-{uuid.uuid4().hex}" if live_demo else "election-pesce-2026"
        candidates = [
            Candidate(id=0, name="Dr. A. Sharma", party="Progressive Alliance", avatar="/avatars/cand1.png"),
            Candidate(id=1, name="Prof. B. Rao", party="Tech & Integrity Forum", avatar="/avatars/cand2.png"),
            Candidate(id=2, name="Ms. C. Patel", party="Democratic Youth Front", avatar="/avatars/cand3.png"),
            Candidate(id=3, name="NOTA (None of the Above)", party="Independent", avatar="/avatars/nota.png")
        ]
        rec = ElectionRecord(
            election_id=default_id,
            title="Votecrest Live Demo" if live_demo else "PESCE Annual Consortium Election 2026",
            description="Privacy-Preserving & Verifiable Student Senate Remote Ballot on Hyperledger Fabric",
            candidates=candidates
        )
        if live_demo:
            self._initialize_live_record(rec)
        rec.status = ElectionStatus.VOTING  # Open for immediate interactive voting
        self._elections[default_id] = rec
        if live_demo:
            return

        try:
            from app.services.supabase_service import supabase_service
            supabase_service.save_or_update_election(
                election_id=default_id,
                title=rec.title,
                description=rec.description,
                status=rec.status.value if hasattr(rec.status, "value") else str(rec.status),
                public_key_n=str(rec.public_key.n)
            )
        except Exception:
            pass

    @staticmethod
    def _initialize_live_record(rec: ElectionRecord) -> None:
        from app.services.fabric_service import fabric_service
        from app.services.voter_service import voter_service

        if not fabric_service.is_network_online():
            raise RuntimeError("Start the Fabric consortium before launching the Votecrest live demo.")

        key = PaillierCrypto.serialize_public_key(rec.public_key)
        authority_key = voter_service.get_authority_public_key_hex()
        fabric_service.init_election(
            rec.id, rec.title, [candidate.name for candidate in rec.candidates],
            key["n"], key["g"], authority_key,
        )
        active_election = fabric_service.query_election(rec.id)
        if (
            not active_election
            or active_election.get("status") != "ACTIVE"
            or active_election.get("public_key_n") != key["n"]
            or active_election.get("public_key_g") != key["g"]
            or active_election.get("authority_pub_key") != authority_key
        ):
            raise RuntimeError("Fabric could not confirm the new Votecrest demo election and its public keys.")

        rec.requires_fabric = True

    def start_next_election(self, previous_id: str) -> ElectionOut:
        """Open a successor to a finalized election and keep the original in this session."""
        with self._successor_lock:
            previous = self.get_election(previous_id)
            if not previous or previous.status not in (ElectionStatus.TALLIED, ElectionStatus.VERIFIED):
                raise ValueError("Select a finalized election before starting its successor.")
            existing = self._successors.get(previous_id)
            if existing:
                return self._elections[existing].to_out_schema()

            record = ElectionRecord(
                f"election-demo-{uuid.uuid4().hex}",
                f"{previous.title} · Next round",
                previous.description,
                previous.candidates,
            )
            self._initialize_live_record(record)
            record.status = ElectionStatus.VOTING
            self._elections[record.id] = record
            self._successors[previous_id] = record.id
            return record.to_out_schema()

    def create_election(self, data: ElectionCreate) -> ElectionOut:
        election_id = f"election-{uuid.uuid4().hex[:8]}"
        rec = ElectionRecord(
            election_id=election_id,
            title=data.title,
            description=data.description,
            candidates=data.candidates
        )
        self._elections[election_id] = rec
        return rec.to_out_schema()

    def get_election(self, election_id: str) -> Optional[ElectionRecord]:
        return self._elections.get(election_id)

    def list_elections(self) -> List[ElectionOut]:
        return [rec.to_out_schema() for rec in self._elections.values()]

    def update_status(self, election_id: str, new_status: ElectionStatus) -> ElectionOut:
        rec = self.get_election(election_id)
        if not rec:
            raise ValueError(f"Election {election_id} not found.")
        rec.status = new_status
        return rec.to_out_schema()

    def reset_election(self, election_id: str) -> ElectionOut:
        rec = self.get_election(election_id)
        if not rec:
            raise ValueError(f"Election {election_id} not found.")
        rec.accepted_ballots = []
        rec.nullifiers_set = set()
        rec.merkle_root = "0000000000000000000000000000000000000000000000000000000000000000"
        rec.final_tally = None
        rec.tally_proof = None
        rec.authority_shares = []
        rec.status = ElectionStatus.VOTING

        # Clear Merkle tree in voting service
        from app.services.voting_service import voting_service
        if election_id in voting_service._merkle_trees:
            from app.crypto.merkle import MerkleTree
            voting_service._merkle_trees[election_id] = MerkleTree()

        return rec.to_out_schema()


election_service = ElectionService()

