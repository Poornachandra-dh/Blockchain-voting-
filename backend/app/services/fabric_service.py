"""
AegisVote Hyperledger Fabric Integration Service
Executes transactions and queries against the 3-Organization Consortium Network
using the configured Aegis CLI and Endorsement Policies.
"""

import json
import logging
import os
import re
import subprocess
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


class FabricService:
    def __init__(self, cli_container: str = "aegis_cli"):
        self.cli_container = cli_container
        self.channel_name = "votingchannel"
        self.chaincode_name = "voting_cc"
        self.orderer_ca = "/opt/gopath/src/github.com/hyperledger/fabric/peer/crypto/ordererOrganizations/aegis.election/orderers/orderer.aegis.election/tls/ca.crt"
        self.peer1_tls = "/opt/gopath/src/github.com/hyperledger/fabric/peer/crypto/peerOrganizations/org1.ec.gov/peers/peer0.org1.ec.gov/tls/ca.crt"
        self.peer2_tls = "/opt/gopath/src/github.com/hyperledger/fabric/peer/crypto/peerOrganizations/org2.observer.org/peers/peer0.org2.observer.org/tls/ca.crt"
        self.finalizer_msp_id = os.getenv("FABRIC_FINALIZER_MSPID", "Org1MSP")
        self.finalizer_msp_path = os.getenv(
            "FABRIC_FINALIZER_MSPCONFIGPATH",
            "/opt/gopath/src/github.com/hyperledger/fabric/peer/crypto/peerOrganizations/org1.ec.gov/users/Finalizer@org1.ec.gov/msp",
        )

    def is_network_online(self) -> bool:
        """Check if aegis_cli container is running and healthy."""
        try:
            res = subprocess.run(
                ["docker", "inspect", "-f", "{{.State.Running}}", self.cli_container],
                capture_output=True,
                text=True,
                timeout=5
            )
            return res.stdout.strip() == "true"
        except Exception as e:
            logger.warning(f"Fabric network health check failed: {e}")
            return False

    def init_election(self, election_id: str, title: str, candidates: list, pub_key_n: str, pub_key_g: str, authority_pub_key_hex: str = "") -> Dict[str, Any]:
        """Initialize an election on the Fabric ledger with 2-of-3 endorsement."""
        cmd = [
            "docker", "exec", self.cli_container,
            "peer", "chaincode", "invoke",
            "--waitForEvent",
            "-o", "orderer.aegis.election:7050",
            "--ordererTLSHostnameOverride", "orderer.aegis.election",
            "--tls", "--cafile", self.orderer_ca,
            "-C", self.channel_name,
            "-n", self.chaincode_name,
            "--peerAddresses", "peer0.org1.ec.gov:7051", "--tlsRootCertFiles", self.peer1_tls,
            "--peerAddresses", "peer0.org2.observer.org:8051", "--tlsRootCertFiles", self.peer2_tls,
            "-c", json.dumps({"function": "InitElection", "Args": [election_id, title, json.dumps(candidates), pub_key_n, pub_key_g, authority_pub_key_hex]})
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if res.returncode != 0:
            raise RuntimeError(f"Fabric InitElection Failed: {res.stderr}")
        return {"status": "SUCCESS", "election_id": election_id}

    def cast_ballot(
        self,
        election_id: str,
        nullifier: str,
        encrypted_vector_json: str,
        zkp_proof_json: str,
        binding_proof_json: str,
        credential_sig_hex: str,
        timestamp: str,
    ) -> Dict[str, Any]:
        """
        Submits ballot to Org1 and Org2 peers for 2-of-3 endorsement.
        Enforces Ed25519 credential, DLEQ binding, algebraic 1-of-K ZKP, and nullifier uniqueness in chaincode.
        """
        cmd = [
            "docker", "exec", self.cli_container,
            "peer", "chaincode", "invoke",
            "--waitForEvent",
            "-o", "orderer.aegis.election:7050",
            "--ordererTLSHostnameOverride", "orderer.aegis.election",
            "--tls", "--cafile", self.orderer_ca,
            "-C", self.channel_name,
            "-n", self.chaincode_name,
            "--peerAddresses", "peer0.org1.ec.gov:7051", "--tlsRootCertFiles", self.peer1_tls,
            "--peerAddresses", "peer0.org2.observer.org:8051", "--tlsRootCertFiles", self.peer2_tls,
            "-c", json.dumps({
                "function": "CastBallot",
                "Args": [
                    election_id,
                    nullifier,
                    encrypted_vector_json,
                    zkp_proof_json,
                    binding_proof_json,
                    credential_sig_hex,
                    timestamp,
                ]
            })
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if res.returncode != 0:
            err_msg = res.stderr or res.stdout
            if "DOUBLE_VOTING_ERROR" in err_msg:
                raise ValueError(f"Fabric Consensus Rejection: Double voting detected! Nullifier '{nullifier}' already spent.")
            raise RuntimeError(f"Fabric CastBallot invocation failed: {err_msg}")
        output = (res.stdout or "") + (res.stderr or "")
        match = re.search(r"txid\s*\[([0-9a-f]{64})\]\s+committed with status\s*\(VALID\)", output, re.IGNORECASE)
        return {"status": "COMMITTED", "nullifier": nullifier,
                "fabric_tx_id": match.group(1).lower() if match else None}

    def query_election(self, election_id: str) -> Optional[Dict[str, Any]]:
        """Queries election metadata from the world state."""
        try:
            result = self._query("QueryElection", election_id)
        except (RuntimeError, json.JSONDecodeError):
            return None
        return result if isinstance(result, dict) else None

    def query_ballots(self, election_id: str) -> list:
        """Returns the ballot records visible to the selected peer."""
        result = self._query("QueryAllBallots", election_id)
        if not isinstance(result, list):
            raise RuntimeError("Fabric did not return a ballot list.")
        return result

    def _query(self, function: str, election_id: str) -> Any:
        cmd = [
            "docker", "exec", self.cli_container,
            "peer", "chaincode", "query",
            "-C", self.channel_name,
            "-n", self.chaincode_name,
            "-c", json.dumps({"function": function, "Args": [election_id]})
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if res.returncode != 0:
            raise RuntimeError(f"Fabric {function} failed: {res.stderr.strip()}")
        return json.loads(res.stdout)

    def finalize_tally(self, election_id: str, merkle_root: str, tally_results_json: str) -> Dict[str, Any]:
        """Commits the Merkle root and final tally results on-chain under 2-of-3 endorsement using the authorized finalizer MSP identity."""
        cmd = [
            "docker", "exec",
            "-e", f"CORE_PEER_LOCALMSPID={self.finalizer_msp_id}",
            "-e", f"CORE_PEER_MSPCONFIGPATH={self.finalizer_msp_path}",
            self.cli_container,
            "peer", "chaincode", "invoke",
            "--waitForEvent",
            "-o", "orderer.aegis.election:7050",
            "--ordererTLSHostnameOverride", "orderer.aegis.election",
            "--tls", "--cafile", self.orderer_ca,
            "-C", self.channel_name,
            "-n", self.chaincode_name,
            "--peerAddresses", "peer0.org1.ec.gov:7051", "--tlsRootCertFiles", self.peer1_tls,
            "--peerAddresses", "peer0.org2.observer.org:8051", "--tlsRootCertFiles", self.peer2_tls,
            "-c", json.dumps({
                "function": "FinalizeTally",
                "Args": [election_id, merkle_root, tally_results_json]
            })
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if res.returncode != 0:
            raise RuntimeError(f"Fabric FinalizeTally failed: {res.stderr}")
        return {"status": "TALLIED_ON_CHAIN", "election_id": election_id}


fabric_service = FabricService()

