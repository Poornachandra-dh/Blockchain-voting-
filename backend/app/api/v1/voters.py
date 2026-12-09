import os

from fastapi import APIRouter, Depends, HTTPException, status
from app.schemas.voter import VoterRegister, VoterLogin, CredentialRequest, AnonymousCredentialOut, VoterApplication, EligibilityDecision
from app.services.voter_service import voter_service
from app.services.election_service import election_service
from app.schemas.election import ElectionStatus
from app.core.security import create_access_token, get_current_user, require_authority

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



def require_election(election_id: str, *, open_for_requests: bool = False):
    election = election_service.get_election(election_id)
    if election is None:
        raise HTTPException(status_code=404, detail="Election not found.")
    if open_for_requests and election.status not in (ElectionStatus.REGISTRATION, ElectionStatus.VOTING):
        raise HTTPException(status_code=409, detail="Eligibility review is closed for this election.")
    return election


def require_configured_reviewer(user: dict = Depends(require_authority)):
    # The shared demo authority password must never authorize changes to the voter roll.
    password = os.getenv("VOTING_ADMIN_PASSWORD", "")
    if len(password) < 12 or password == "admin123":
        raise HTTPException(status_code=403, detail="Set a private VOTING_ADMIN_PASSWORD before reviewing requests.")
    return user


@router.post("/applications", status_code=201)
def register_application(data: VoterApplication):
    require_election(data.election_id, open_for_requests=True)
    try:
        voter_id = voter_service.register_applicant(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"voter_id": voter_id, "status": "pending"}


@router.get("/eligibility/{election_id}")
def read_eligibility(election_id: str, user: dict = Depends(get_current_user)):
    require_election(election_id)
    return {"status": voter_service.eligibility_status(user["sub"], election_id)}


@router.post("/eligibility/{election_id}")
def request_eligibility(election_id: str, user: dict = Depends(get_current_user)):
    require_election(election_id, open_for_requests=True)
    try:
        request_status = voter_service.request_eligibility(user["sub"], election_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": request_status}


@router.get("/applications/{election_id}")
def list_applications(election_id: str, _: dict = Depends(require_configured_reviewer)):
    require_election(election_id)
    return voter_service.eligibility_requests(election_id)


@router.patch("/applications/{election_id}/{voter_id}")
def decide_application(
    election_id: str, voter_id: str, data: EligibilityDecision,
    reviewer: dict = Depends(require_configured_reviewer),
):
    require_election(election_id, open_for_requests=True)
    if reviewer["sub"] == voter_id:
        raise HTTPException(status_code=403, detail="You cannot review your own request.")
    if not voter_service.decide_eligibility(election_id, voter_id, reviewer["sub"], data.decision):
        raise HTTPException(status_code=409, detail="This request is missing or has already been decided.")
    return {"status": data.decision}
