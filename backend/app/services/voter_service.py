"""Authenticate accounts and issue election-scoped credentials to the synthetic roll."""

import hashlib
import os
from pathlib import Path
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional
from cryptography.exceptions import InvalidSignature
from app.crypto.nullifier import NullifierEngine
from app.services.credential_store import CredentialStore
from app.core.security import get_password_hash, verify_password
from app.schemas.voter import VoterRegister, VoterApplication, AnonymousCredentialOut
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


class VoterService:
    def __init__(self, credential_database: Optional[Path] = None):
        default_db = Path(__file__).resolve().parents[2] / ".voting-state" / "credentials.sqlite3"
        database = credential_database or Path(os.getenv("VOTING_CREDENTIAL_DB", str(default_db)))
        self._credential_store = CredentialStore(database)
        self._authority_signing_key = self._credential_store.authority_key()
        self._authority_public_key = self._authority_signing_key.public_key()
        self._voters: Dict[str, VoterEntity] = {}
        self._seed_synthetic_voters()
        self._eligible_voter_ids = frozenset(
            voter_id for voter_id, voter in self._voters.items() if voter.role == "voter"
        )

    def get_authority_public_key_hex(self) -> str:
        return self._authority_public_key.public_bytes_raw().hex()

    def verify_credential_signature(self, election_id: str, identity_commitment: str, signature_hex: str) -> bool:
        try:
            payload = f"CREDENTIAL:{election_id}:{identity_commitment.lower()}".encode("utf-8")
            self._authority_public_key.verify(bytes.fromhex(signature_hex), payload)
            return True
        except (InvalidSignature, ValueError):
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
            password_hash=get_password_hash(os.getenv("VOTING_ADMIN_PASSWORD") or "admin123"),
            role="authority",
        )

    def register_voter(self, data: VoterRegister) -> VoterEntity:
        if data.voter_id.upper().startswith("CAMPUS-"):
            raise ValueError("Use the election application form for campus accounts.")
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

    def register_applicant(self, data: VoterApplication) -> str:
        voter_id = f"CAMPUS-{data.campus_id.upper()}"
        name = data.full_name.strip()
        if len(name) < 2:
            raise ValueError("Enter your full name.")
        self._credential_store.register_applicant(voter_id, name, get_password_hash(data.password), data.election_id)
        return voter_id

    def eligibility_status(self, voter_id: str, election_id: str) -> str:
        if voter_id in self._eligible_voter_ids:
            return "approved"
        return self._credential_store.eligibility(voter_id, election_id)

    def request_eligibility(self, voter_id: str, election_id: str) -> str:
        if not self._credential_store.applicant(voter_id):
            raise ValueError("A campus account is required to submit an eligibility request.")
        self._credential_store.request_eligibility(voter_id, election_id)
        return self.eligibility_status(voter_id, election_id)

    def eligibility_requests(self, election_id: str) -> list[dict]:
        return self._credential_store.list_requests(election_id)

    def decide_eligibility(self, election_id: str, voter_id: str, reviewer: str, decision: str) -> bool:
        return self._credential_store.decide(election_id, voter_id, reviewer, decision)

    def authenticate_voter(self, voter_id: str, plain_password: str) -> Optional[VoterEntity]:
        # Keep synthetic roll credentials separate from externally authenticated accounts.
        if voter_id.upper().startswith("CAMPUS-"):
            account = self._credential_store.applicant(voter_id.upper())
            if account and verify_password(plain_password, account[1]):
                return VoterEntity(voter_id.upper(), account[0], voter_id.upper(), "Campus", account[1])
            return None
        if voter_id in self._eligible_voter_ids or voter_id == "ADMIN-EC-01":
            voter = self._voters[voter_id]
            return voter if verify_password(plain_password, voter.password_hash) else None

        # Check Supabase for other accounts.
        sb_voter = supabase_service.get_voter(voter_id)
        if sb_voter and sb_voter.get("voter_id") == voter_id:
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
        """Issue or replay the credential for an approved account and election key."""
        if self.eligibility_status(voter_id, election_id) != "approved":
            raise ValueError("Voter account is not eligible for this election.")

        if not 1 <= len(identity_commitment) <= 512:
            raise ValueError("Invalid credential public key.")
        try:
            point = int(identity_commitment, 16)
        except ValueError as exc:
            raise ValueError("Invalid credential public key.") from exc
        if (
            format(point, "x") != identity_commitment
            or not 1 < point < NullifierEngine.P
            or pow(point, NullifierEngine.Q, NullifierEngine.P) != 1
        ):
            raise ValueError("Invalid credential public key.")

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
        return self._credential_store.issue(voter_id, credential)


voter_service = VoterService()

