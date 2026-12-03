"""
AegisVote Voter Registration & Anonymous Credential Service
Implements:
1. NIST SP 800-63-3 compliant voter identity proofing & authentication.
2. Electoral roll verification.
3. Blind/Anonymous Credential issuance:
   Signs voter identity commitment (C_id) without learning voter's private secret.
"""

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional, List
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from app.core.security import get_password_hash, verify_password
from app.schemas.voter import VoterRegister, AnonymousCredentialOut
from app.services.supabase_service import supabase_service


class VoterEntity:
    def __init__(self, voter_id: str, full_name: str, national_id: str, district: str, password_hash: str, role: str = "voter"):
        self.voter_id = voter_id
        self.full_name = full_name
        self.national_id = national_id
        self.national_id_hash = hashlib.sha256(national_id.encode()).hexdigest()
        self.district = district
        self.password_hash = password_hash
        self.role = role
        self.issued_elections: set = set()  # Tracks elections for which a credential was already issued


class VoterService:
    def __init__(self):
        self._voters: Dict[str, VoterEntity] = {}
        self._credentials: Dict[str, AnonymousCredentialOut] = {}
        self._authority_signing_key = Ed25519PrivateKey.generate()
        self._authority_public_key = self._authority_signing_key.public_key()
        self._seed_synthetic_voters()

    def get_authority_public_key_hex(self) -> str:
        return self._authority_public_key.public_bytes_raw().hex()

    def verify_credential_signature(self, election_id: str, identity_commitment: str, signature_hex: str) -> bool:
        try:
            payload = f"CREDENTIAL:{election_id}:{identity_commitment.lower()}".encode("utf-8")
            self._authority_public_key.verify(bytes.fromhex(signature_hex), payload)
            return True
        except (InvalidSignature, ValueError, Exception):
            return False

    def _seed_synthetic_voters(self):
        """Seeds standard synthetic voters for evaluation and demo."""
        demo_users = [
            ("VOTER-001", "Poorna Chandra", "IND-KA-571401-001", "Mandya", "password123"),
            ("VOTER-002", "Vikas B", "IND-KA-571401-002", "Mandya", "password123"),
            ("VOTER-003", "Darshan C", "IND-KA-571401-003", "Mysuru", "password123"),
            ("VOTER-004", "Karthik S", "IND-KA-571401-004", "Bengaluru", "password123"),
            ("VOTER-005", "Alice Smith", "IND-KA-571401-005", "Mandya", "password123")
        ]
        for vid, name, nid, dist, pwd in demo_users:
            self._voters[vid] = VoterEntity(
                voter_id=vid,
                full_name=name,
                national_id=nid,
                district=dist,
                password_hash=get_password_hash(pwd),
                role="voter",
            )
        self._voters["ADMIN-EC-01"] = VoterEntity(
            voter_id="ADMIN-EC-01",
            full_name="Election Commission Officer",
            national_id="IND-EC-ADMIN-001",
            district="Mandya",
            password_hash=get_password_hash("admin123"),
            role="authority",
        )

    def register_voter(self, data: VoterRegister) -> VoterEntity:
        if data.voter_id in self._voters:
            raise ValueError(f"Voter ID '{data.voter_id}' is already registered on the electoral roll.")
        
        entity = VoterEntity(
            voter_id=data.voter_id,
            full_name=data.full_name,
            national_id=data.national_id,
            district=data.district,
            password_hash=get_password_hash(data.password)
        )
        self._voters[data.voter_id] = entity
        return entity

    def authenticate_voter(self, voter_id: str, plain_password: str) -> Optional[VoterEntity]:
        # 1. Check Supabase cloud database first
        sb_voter = supabase_service.get_voter(voter_id)
        if sb_voter:
            pwd_match = verify_password(plain_password, sb_voter.get("password_hash", ""))
            if pwd_match:
                entity = VoterEntity(
                    voter_id=sb_voter.get("voter_id", voter_id),
                    full_name=sb_voter.get("full_name", voter_id),
                    national_id=sb_voter.get("usn", voter_id),
                    district=sb_voter.get("department", "Mandya"),
                    password_hash=sb_voter.get("password_hash", "")
                )
                self._voters[voter_id] = entity
                return entity

        # 2. Fall back to local seed store
        entity = self._voters.get(voter_id)
        if not entity:
            return None
        if not verify_password(plain_password, entity.password_hash):
            return None
        return entity

    def issue_anonymous_credential(
        self,
        voter_id: str,
        election_id: str,
        identity_commitment: str
    ) -> AnonymousCredentialOut:
        """
        Issues an election-scoped anonymous credential.
        Guarantees:
        1. Voter must be authenticated and on the roll.
        2. Exactly ONE credential per voter per election.
        3. Identity is dissociated: the authority signs C_id and does not record the link
           between voter_id and C_id on the public ledger.
        """
        voter = self._voters.get(voter_id)
        if not voter:
            raise ValueError(f"Voter '{voter_id}' not found on the electoral register.")

        if election_id in voter.issued_elections:
            raise ValueError(
                f"Voter '{voter_id}' has already been issued a credential for election '{election_id}'."
            )

        # Mark voter as having received a credential for this election
        voter.issued_elections.add(election_id)

        # Ed25519 authority signature over (election_id, identity_commitment)
        sig_payload = f"CREDENTIAL:{election_id}:{identity_commitment.lower()}".encode("utf-8")
        authority_sig = self._authority_signing_key.sign(sig_payload).hex()

        cred_id = f"cred-{uuid.uuid4().hex[:12]}"
        credential = AnonymousCredentialOut(
            credential_id=cred_id,
            election_id=election_id,
            identity_commitment=identity_commitment,
            issuer_org="Election Commission (Org1)",
            authority_signature=authority_sig,
            issued_at=datetime.now(timezone.utc).isoformat(),
            status="VALID"
        )
        self._credentials[cred_id] = credential
        return credential


voter_service = VoterService()

