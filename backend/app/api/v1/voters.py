from fastapi import APIRouter, Depends, HTTPException, status
from app.schemas.voter import VoterRegister, VoterLogin, CredentialRequest, AnonymousCredentialOut
from app.services.voter_service import voter_service
from app.services.election_service import election_service
from app.schemas.election import ElectionStatus
from app.core.security import create_access_token, get_current_user

router = APIRouter(prefix="/voters", tags=["Voters & Credentials"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_voter(data: VoterRegister):
    """Register a demo account without adding it to the electoral roll."""
    try:
        voter = voter_service.register_voter(data)
        return {
            "status": "REGISTERED",
            "voter_id": voter.voter_id,
            "district": voter.district,
            "national_id_hash": voter.national_id_hash
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/login")
def login_voter(data: VoterLogin):
    """Authenticate voter and issue session JWT."""
    voter = voter_service.authenticate_voter(data.voter_id, data.password)
    if not voter:
        raise HTTPException(status_code=401, detail="Invalid voter credentials.")
    token = create_access_token(voter.voter_id, role=voter.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "voter_id": voter.voter_id,
        "role": voter.role,
        "full_name": voter.full_name,
        "district": voter.district
    }


@router.post("/credential", response_model=AnonymousCredentialOut)
def request_anonymous_credential(
    data: CredentialRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Issue an election-specific anonymous credential.
    Requires authenticated voter session matching data.voter_id.
    """
    if current_user["sub"] != data.voter_id:
        raise HTTPException(status_code=403, detail="Cannot request a credential for another voter.")
    election = election_service.get_election(data.election_id)
    if election is None:
        raise HTTPException(status_code=404, detail="Election not found.")
    if election.status not in (ElectionStatus.REGISTRATION, ElectionStatus.VOTING):
        raise HTTPException(status_code=409, detail="Credential issuance is closed for this election.")
    try:
        return voter_service.issue_anonymous_credential(
            voter_id=data.voter_id,
            election_id=data.election_id,
            identity_commitment=data.identity_commitment
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

