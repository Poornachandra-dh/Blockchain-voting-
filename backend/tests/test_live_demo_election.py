from unittest.mock import Mock

import pytest

from app.services.election_service import ElectionService
from app.services.fabric_service import fabric_service
from app.services.supabase_service import supabase_service
from app.services.voter_service import voter_service


def test_live_demo_initializes_fabric_with_matching_public_keys(monkeypatch):
    monkeypatch.setenv("VOTECREST_LIVE_DEMO", "1")
    monkeypatch.setattr(fabric_service, "is_network_online", lambda: True)
    monkeypatch.setattr(supabase_service, "save_or_update_election", Mock())
    ledger = {}

    def initialize(id, title, candidates, n, g, issuer):
        ledger[id] = {
            "status": "ACTIVE", "public_key_n": n, "public_key_g": g,
            "authority_pub_key": issuer, "candidates": candidates,
        }

    monkeypatch.setattr(fabric_service, "init_election", initialize)
    monkeypatch.setattr(fabric_service, "query_election", ledger.get)

    demo = ElectionService().list_elections()[0]
    assert demo.id.startswith("election-demo-")
    assert demo.status == "VOTING"
    assert ledger[demo.id]["public_key_n"] == demo.public_key["n"]
    assert ledger[demo.id]["public_key_g"] == demo.public_key["g"]
    assert ledger[demo.id]["authority_pub_key"] == voter_service.get_authority_public_key_hex()
    assert ledger[demo.id]["candidates"] == [candidate.name for candidate in demo.candidates]

    service = ElectionService()
    first = service.list_elections()[0]
    with pytest.raises(ValueError, match="finalized election"):
        service.start_next_election(first.id)
    service.get_election(first.id).status = "TALLIED"
    second = service.start_next_election(first.id)
    assert second.id != first.id
    assert second.status == "VOTING"
    assert service.get_election(second.id).requires_fabric
    assert service.start_next_election(first.id).id == second.id
    assert service.get_election(first.id).status == "TALLIED"

    monkeypatch.setattr(fabric_service, "query_election", lambda id: {**ledger[id], "public_key_n": "123"})
    with pytest.raises(RuntimeError, match="could not confirm"):
        ElectionService()
