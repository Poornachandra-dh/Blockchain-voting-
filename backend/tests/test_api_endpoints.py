from fastapi.testclient import TestClient
from main import app
from app.crypto.nullifier import NullifierEngine
from app.crypto.paillier import PaillierCrypto
from app.crypto.zkp import ZKPBallotVerifier

client = TestClient(app)


def test_health_check_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "OPERATIONAL"
    assert len(data["consortium_orgs"]) == 3


def test_elections_endpoints():
    response = client.get("/api/v1/elections")
    assert response.status_code == 200
    elections = response.json()
    assert len(elections) >= 1
    assert elections[0]["id"] == "election-pesce-2026"


def test_voter_auth_and_credential_issuance():
    # Login as synthetic voter
    login_resp = client.post("/api/v1/voters/login", json={
        "voter_id": "VOTER-002",
        "password": "password123"
    })
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    # Generate commitment
    secret, salt = NullifierEngine.generate_voter_keypair()
    c_id = NullifierEngine.create_identity_commitment(secret, salt)

    # Unauthenticated request must fail with 401
    unauth_resp = client.post("/api/v1/voters/credential", json={
        "voter_id": "VOTER-002",
        "election_id": "election-pesce-2026",
        "identity_commitment": c_id
    })
    assert unauth_resp.status_code == 401

    # Authenticated voter request succeeds
    cred_resp = client.post(
        "/api/v1/voters/credential",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "voter_id": "VOTER-002",
            "election_id": "election-pesce-2026",
            "identity_commitment": c_id
        },
    )
    assert cred_resp.status_code == 200
    assert cred_resp.json()["status"] == "VALID"

    # Voter role must be forbidden from authority routes (403)
    tally_forbidden = client.post(
        "/api/v1/tally/election-pesce-2026/execute",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert tally_forbidden.status_code == 403

    # Authority role can access protected reset route
    admin_login = client.post("/api/v1/voters/login", json={
        "voter_id": "ADMIN-EC-01",
        "password": "admin123"
    })
    assert admin_login.status_code == 200
    admin_token = admin_login.json()["access_token"]
    reset_ok = client.post(
        "/api/v1/elections/election-pesce-2026/reset",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert reset_ok.status_code == 200

    # Resetting the local demo view must not allow a second credential.
    retry = client.post(
        "/api/v1/voters/credential",
        headers={"Authorization": f"Bearer {token}"},
        json={"voter_id": "VOTER-002", "election_id": "election-pesce-2026", "identity_commitment": c_id},
    )
    assert retry.json() == cred_resp.json()


def test_chaos_simulation_endpoint():
    chaos_resp = client.post("/api/v1/chaos/simulate", json={
        "election_id": "election-pesce-2026",
        "attack_type": "DOUBLE_VOTE_REPLAY"
    })
    assert chaos_resp.status_code == 200
    data = chaos_resp.json()
    assert data["attack_prevented"] is True
    assert data["resilience_rating"] == "100% SECURE"


def test_telemetry_endpoint():
    resp = client.get("/api/v1/telemetry/election-pesce-2026")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["consortium_nodes"]) == 3
    assert data["ai_threat_intelligence"]["risk_level"] in ("LOW", "NORMAL", "MEDIUM")



def test_registration_does_not_grant_voting_eligibility():
    data = {
        "voter_id": "SELF-REGISTERED",
        "full_name": "Synthetic Self-Registered Account",
        "national_id": "DEMO-NOT-ON-ROLL",
        "district": "Test district",
        "password": "synthetic-password",
    }
    assert client.post("/api/v1/voters/register", json=data).status_code == 201
    login = client.post("/api/v1/voters/login", json={
        "voter_id": data["voter_id"], "password": data["password"]
    })
    assert login.status_code == 200
    response = client.post(
        "/api/v1/voters/credential",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        json={
            "voter_id": data["voter_id"],
            "election_id": "election-pesce-2026",
            "identity_commitment": NullifierEngine.create_identity_commitment("401"),
        },
    )
    assert response.status_code == 400
    assert "not eligible" in response.json()["detail"]
