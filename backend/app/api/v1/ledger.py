"""Read-only summaries of the configured Fabric channel."""

import base64
import binascii
import hashlib
import json
import subprocess
from typing import Optional

from fastapi import APIRouter, HTTPException, Path

from app.services.fabric_service import fabric_service

router = APIRouter(prefix="/ledger", tags=["Fabric ledger"])

CHANNEL_TYPES = {1: "Channel configuration", 2: "Configuration update", 3: "Endorser transaction"}
VOTING_OPERATIONS = {"InitElection", "CastBallot", "FinalizeTally"}
ENDORSERS = ("Org1MSP", "Org2MSP", "Org3MSP")


def read_cli(*arguments: str, data: Optional[bytes] = None) -> bytes:
    command = ["docker", "exec"]
    if data is not None:
        command.append("-i")
    command.extend([fabric_service.cli_container, *arguments])
    return subprocess.run(command, input=data, capture_output=True, check=True, timeout=10).stdout


def endorser_organizations(endorsements: list[dict]) -> list[str]:
    organizations = set()
    for endorsement in endorsements:
        identity = endorsement.get("endorser")
        if isinstance(identity, dict):
            if identity.get("mspid") in ENDORSERS:
                organizations.add(identity["mspid"])
        elif isinstance(identity, str):
            raw = base64.b64decode(identity, validate=True)
            # SerializedIdentity starts with its length-delimited MSP ID field.
            for org in ENDORSERS:
                name = org.encode("ascii")
                if raw.startswith(bytes([0x0A, len(name)]) + name):
                    organizations.add(org)
    return sorted(organizations)


def der_element(tag: int, value: bytes) -> bytes:
    size = len(value)
    if size < 128:
        return bytes([tag, size]) + value
    length = size.to_bytes((size.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(length)]) + length + value


def block_header_hash(header: dict) -> str:
    """Match Fabric's SHA-256 of the DER-encoded BlockHeader."""
    number = int(header["number"])
    encoded_number = number.to_bytes((number.bit_length() + 8) // 8, "big")
    previous = base64.b64decode(header.get("previous_hash") or "", validate=True)
    data = base64.b64decode(header["data_hash"], validate=True)
    fields = der_element(0x02, encoded_number) + der_element(0x04, previous) + der_element(0x04, data)
    digest = hashlib.sha256(der_element(0x30, fields)).digest()
    return base64.b64encode(digest).decode("ascii")


def summarize_block(block: dict) -> dict:
    header = block["header"]
    entries = block["data"]["data"]
    metadata = block["metadata"]["metadata"]
    codes = base64.b64decode(metadata[2] or "", validate=True) if len(metadata) > 2 else b""
    transactions = []
    for index, entry in enumerate(entries):
        payload = entry["payload"]
        tx_header = payload["header"]["channel_header"]
        kind = CHANNEL_TYPES.get(tx_header.get("type"), "Fabric transaction")
        organizations: set[str] = set()
        for action in (payload.get("data") or {}).get("actions") or []:
            action_payload = action["payload"]
            spec = action_payload["chaincode_proposal_payload"]["input"]["chaincode_spec"]
            args = spec["input"].get("args") or []
            if spec["chaincode_id"].get("name") == fabric_service.chaincode_name and args:
                operation = base64.b64decode(args[0], validate=True).decode("utf-8", errors="replace")
                if operation in VOTING_OPERATIONS:
                    kind = operation
            organizations.update(endorser_organizations(action_payload["action"].get("endorsements") or []))
        transactions.append({
            "id": tx_header.get("tx_id") or None,
            "type": kind,
            "timestamp": tx_header.get("timestamp"),
            "validation_code": codes[index] if len(codes) == len(entries) else None,
            "endorsers": sorted(organizations),
        })
    return {
        "number": int(header["number"]),
        "block_hash": block_header_hash(header),
        "previous_hash": header.get("previous_hash"),
        "data_hash": header.get("data_hash"),
        "transactions": transactions,
    }


@router.get("")
def channel_summary():
    try:
        output = read_cli("peer", "channel", "getinfo", "-c", fabric_service.channel_name)
        info = json.loads(output.decode().split("Blockchain info:", 1)[1].strip())
        return {
            "channel": fabric_service.channel_name,
            "height": int(info["height"]),
            "current_hash": info.get("currentBlockHash"),
            "previous_hash": info.get("previousBlockHash"),
        }
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, KeyError, TypeError) as exc:
        raise HTTPException(503, "The Fabric channel is unavailable. Check the demo network in Docker.") from exc


@router.get("/blocks/{number}")
def block_summary(number: int = Path(ge=0, le=2**53 - 1)):
    return query_block("GetBlockByNumber", str(number))


@router.get("/transactions/{tx_id}")
def transaction_block(tx_id: str = Path(pattern=r"^[0-9a-f]{64}$")):
    return query_block("GetBlockByTxID", tx_id)


def query_block(operation: str, identifier: str) -> dict:
    try:
        args = json.dumps({"Args": [operation, fabric_service.channel_name, identifier]})
        output = read_cli("peer", "chaincode", "query", "-C", fabric_service.channel_name,
                          "-n", "qscc", "--hex", "-c", args)
        raw = bytes.fromhex(output.decode().strip().removeprefix("Query Result:").strip())
        block = json.loads(read_cli("configtxlator", "proto_decode", "--type", "common.Block", data=raw))
        summary = summarize_block(block)
        if operation == "GetBlockByNumber" and str(summary["number"]) != identifier:
            raise ValueError("Unexpected block number")
        if operation == "GetBlockByTxID" and not any(tx["id"] == identifier for tx in summary["transactions"]):
            raise ValueError("Unexpected transaction ID")
        return summary
    except subprocess.CalledProcessError as exc:
        message = (exc.stderr or b"").lower()
        if b"not found" in message or b"no such block" in message:
            raise HTTPException(404, "The requested block or transaction was not found.") from exc
        raise HTTPException(503, "Fabric could not return this block. Check the channel and block reference.") from exc
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError, binascii.Error) as exc:
        raise HTTPException(503, "The Fabric block could not be read.") from exc
