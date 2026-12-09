from pydantic import BaseModel, Field
from typing import Literal


class VoterRegister(BaseModel):
    voter_id: str = Field(..., json_schema_extra={"example": "VOTER-2026-9041"})
    full_name: str = Field(..., json_schema_extra={"example": "Poorna Chandra"})
    national_id: str = Field(..., json_schema_extra={"example": "IND-KA-571401-9988"})
    district: str = Field(..., json_schema_extra={"example": "Mandya"})
    password: str = Field(..., min_length=6)


class VoterLogin(BaseModel):
    voter_id: str
    password: str


class CredentialRequest(BaseModel):
    voter_id: str
    election_id: str
    identity_commitment: str = Field(..., description="Canonical lowercase hexadecimal public key in the voting subgroup")


class AnonymousCredentialOut(BaseModel):
    credential_id: str
    election_id: str
    identity_commitment: str
    issuer_org: str
    authority_signature: str
    issued_at: str
    status: str = "VALID"


class VoterApplication(BaseModel):
    election_id: str
    campus_id: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9-]+$")
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=128)


class EligibilityDecision(BaseModel):
    decision: Literal["approved", "rejected"]
