from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.crypto.nullifier import NullifierEngine
from app.services.voter_service import VoterService


def credential_key(secret: str) -> str:
    return NullifierEngine.create_identity_commitment(secret)


def test_same_key_retries_survive_restart_and_other_keys_are_rejected(tmp_path):
    path = tmp_path / "credentials.sqlite3"
    issuer = VoterService(path)
    key = credential_key("101")
    issued = issuer.issue_anonymous_credential("VOTER-001", "test-election", key)

    restarted = VoterService(path)
    assert restarted.get_authority_public_key_hex() == issuer.get_authority_public_key_hex()
    assert restarted.issue_anonymous_credential("VOTER-001", "test-election", key) == issued
    assert restarted.verify_credential_signature("test-election", key, issued.authority_signature)
    with pytest.raises(ValueError, match="already been issued"):
        restarted.issue_anonymous_credential("VOTER-001", "test-election", credential_key("102"))

    other = restarted.issue_anonymous_credential("VOTER-001", "other-election", credential_key("102"))
    assert other.election_id == "other-election"
    assert other.credential_id != issued.credential_id


def test_only_one_key_wins_concurrent_requests_across_service_instances(tmp_path):
    path = tmp_path / "credentials.sqlite3"
    issuers = [VoterService(path), VoterService(path)]
    keys = [credential_key("201"), credential_key("202")]
    start = Barrier(2)

    def issue(index):
        start.wait(timeout=5)
        try:
            return issuers[index].issue_anonymous_credential("VOTER-001", "concurrent", keys[index])
        except ValueError as exc:
            assert "already been issued" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(issue, range(2)))
    winners = [item for item in results if item is not None]
    assert len(winners) == 1
    assert issuers[0].issue_anonymous_credential(
        "VOTER-001", "concurrent", winners[0].identity_commitment
    ) == winners[0]


def test_invalid_key_does_not_reserve_a_voters_credential(tmp_path):
    issuer = VoterService(tmp_path / "credentials.sqlite3")
    key = credential_key("301")
    with pytest.raises(ValueError, match="Invalid credential public key"):
        issuer.issue_anonymous_credential("VOTER-001", "test-election", f"0{key}")
    assert issuer.issue_anonymous_credential("VOTER-001", "test-election", key).status == "VALID"
