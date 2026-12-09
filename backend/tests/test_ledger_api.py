import base64
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1 import ledger


def test_block_summary_reports_peer_status_and_filters_payload(monkeypatch):
    identity = base64.b64encode(b"\x0a\x07Org1MSP\x12\x0bcertificate").decode()
    tx_id = "a" * 64
    tx = {"payload": {
        "header": {"channel_header": {"type": 3, "tx_id": tx_id}},
        "data": {"actions": [{"payload": {
            "chaincode_proposal_payload": {"input": {"chaincode_spec": {
                "chaincode_id": {"name": "voting_cc"},
                "input": {"args": ["Q2FzdEJhbGxvdA==", "dW5kaXNjbG9zZWQ="]},
            }}},
            "action": {"endorsements": [
                {"endorser": identity}, {"endorser": {"mspid": "Org2MSP"}},
            ]},
        }}]},
    }}
    decoded = {
        "header": {"number": "622", "previous_hash": "aiUhYPJWvlx4tLizc7qHjHtuJk4mQD5uoW0EhTFvZMo=", "data_hash": "YJqUT8k6+6I3vh1vBicaEdUo0bpqX9slF05YQ9Cjhpo="},
        "data": {"data": [tx, tx]},
        "metadata": {"metadata": [None, None, base64.b64encode(bytes([0, 11])).decode()]},
    }

    def read_cli(*args, data=None):
        if args[:3] == ("peer", "channel", "getinfo"):
            return b'Blockchain info: {"height":623,"currentBlockHash":"current","previousBlockHash":"previous"}'
        if args[:3] == ("peer", "chaincode", "query"):
            assert "--hex" in args
            operation, channel, identifier = json.loads(args[-1])["Args"]
            assert channel == "votingchannel"
            assert (operation, identifier) in {("GetBlockByNumber", "622"), ("GetBlockByTxID", tx_id)}
            return b"Query Result: 0102\n"
        assert args == ("configtxlator", "proto_decode", "--type", "common.Block")
        assert data == b"\x01\x02"
        return json.dumps(decoded).encode()

    monkeypatch.setattr(ledger, "read_cli", read_cli)
    app = FastAPI()
    app.include_router(ledger.router)
    client = TestClient(app)
    assert client.get("/ledger").json()["height"] == 623
    response = client.get("/ledger/blocks/622")
    assert response.status_code == 200
    summary = response.json()
    assert summary["previous_hash"] == decoded["header"]["previous_hash"]
    assert summary["block_hash"] == "2JeispnwVw/d2RB1WaU7PZG5O2l/rav9M13vJZ3YzGU="
    assert [item["validation_code"] for item in summary["transactions"]] == [0, 11]
    assert summary["transactions"][0] == {
        "id": tx_id, "type": "CastBallot", "timestamp": None,
        "validation_code": 0, "endorsers": ["Org1MSP", "Org2MSP"],
    }
    assert "dW5kaXNjbG9zZWQ=" not in response.text
    assert client.get("/ledger/blocks/-1").status_code == 422
    assert client.get("/ledger/transactions/" + tx_id).json() == summary
