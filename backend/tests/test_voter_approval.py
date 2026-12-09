from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1 import voters
from app.crypto.nullifier import NullifierEngine
from app.schemas.election import ElectionStatus
from app.services.voter_service import VoterService


def test_approval_gates_credential_and_is_scoped_to_election(tmp_path, monkeypatch):
    password = "test-reviewer-password"
    monkeypatch.setenv("VOTING_ADMIN_PASSWORD", password)
    database = tmp_path / "credentials.sqlite3"
    monkeypatch.setattr(voters, "voter_service", VoterService(database))
    elections = {
        "first": SimpleNamespace(status=ElectionStatus.VOTING),
        "second": SimpleNamespace(status=ElectionStatus.REGISTRATION),
    }
    monkeypatch.setattr(voters, "election_service", SimpleNamespace(get_election=elections.get))
    app = FastAPI()
    app.include_router(voters.router)
    client = TestClient(app)

    application = {"election_id": "first", "campus_id": "10001", "full_name": "Demo Voter",
                   "password": "test-voter-password", "role": "authority"}
    registered = client.post("/voters/applications", json=application)
    assert registered.status_code == 201
    assert registered.json() == {"voter_id": "CAMPUS-10001", "status": "pending"}
    assert client.post("/voters/applications", json=application).status_code == 400

    def sign_in(account, password):
        token = client.post("/voters/login", json={"voter_id": account, "password": password})
        assert token.status_code == 200
        return token.json()["role"], {"Authorization": "Bearer " + token.json()["access_token"]}

    voter_id = registered.json()["voter_id"]
    role, voter_headers = sign_in(voter_id, application["password"])
    assert role == "voter"
    _, reviewer_headers = sign_in("ADMIN-EC-01", password)
    queue = "/voters/applications/first"
    decision = f"{queue}/{voter_id}"
    public_key = NullifierEngine.create_identity_commitment("401")
    credential = {"voter_id": voter_id, "election_id": "first", "identity_commitment": public_key}

    assert client.get(queue, headers=voter_headers).status_code == 403
    assert client.patch(decision, headers=voter_headers, json={"decision": "approved"}).status_code == 403
    assert client.post("/voters/credential", headers=voter_headers, json=credential).status_code == 400

    assert client.patch(decision, headers=reviewer_headers, json={"decision": "approved"}).status_code == 200
    assert client.patch(decision, headers=reviewer_headers, json={"decision": "rejected"}).status_code == 409
    request = client.get(queue, headers=reviewer_headers).json()[0]
    assert request["decided_by"] == "ADMIN-EC-01"
    assert request["decided_at"]
    assert request["status"] == "approved"
    assert "password_hash" not in request

    monkeypatch.setattr(voters, "voter_service", VoterService(database))
    _, voter_headers = sign_in(voter_id, application["password"])
    assert client.post("/voters/credential", headers=voter_headers, json=credential).status_code == 200
    credential["election_id"] = "second"
    assert client.post("/voters/credential", headers=voter_headers, json=credential).status_code == 400
    assert client.post("/voters/eligibility/second", headers=voter_headers).json() == {"status": "pending"}
    elections["second"].status = ElectionStatus.CLOSED
    assert client.patch(f"/voters/applications/second/{voter_id}", headers=reviewer_headers,
                        json={"decision": "approved"}).status_code == 409
