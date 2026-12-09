import subprocess

from app.services.fabric_service import FabricService


def test_finalize_tally_uses_dedicated_finalizer_msp(monkeypatch):
    captured = {}

    def fake_run(cmd, capture_output=True, text=True, timeout=15):
        captured["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="status:200")

    monkeypatch.setattr(subprocess, "run", fake_run)
    svc = FabricService()
    res = svc.finalize_tally("el-1", "a" * 64, "[1, 0]")
    assert res == {"status": "TALLIED_ON_CHAIN", "election_id": "el-1"}

    cmd = captured["cmd"]
    assert "CORE_PEER_LOCALMSPID=Org1MSP" in cmd
    assert any(
        arg.startswith("CORE_PEER_MSPCONFIGPATH=") and "Finalizer@org1.ec.gov/msp" in arg
        for arg in cmd
    )


def test_cast_ballot_captures_transaction_id_from_valid_commit_event(monkeypatch):
    tx_id = "b" * 64
    def fake_run(cmd, **kwargs):
        assert "--waitForEvent" in cmd
        return subprocess.CompletedProcess(
            cmd, 0, stdout="", stderr=f"txid [{tx_id}] committed with status (VALID) at peer0.org1.ec.gov:7051"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    receipt = FabricService().cast_ballot("el-1", "a" * 64, "[]", "{}", "{}", "00", "timestamp")
    assert receipt["fabric_tx_id"] == tx_id
