# AegisVote: Complete End-to-End Operational & Deployment Guide

> **Official Implementation Manual for the 3-Organization Hyperledger Fabric Consortium E-Voting Network**  
> *PESCE Mandya | Final Year Engineering Project (2026–27)*

---

## 🏛️ Comprehensive Multi-Tier Architecture

```mermaid
flowchart TD
    subgraph Client["Tier 1: Client Edge (Browser WebCrypto :3000)"]
        C1[Voter Login] --> C2[Generate sk_v & Salt r]
        C2 --> C3[Identity Commitment C_id]
        C3 --> C4[Certified Anonymous Credential]
        C4 --> C5[Encode One-Hot Vector: 0, 1, 0, 0]
        C5 --> C6[Paillier Encryption: c_k]
        C6 --> C7[NIZK 1-of-K Proof CDS94]
        C7 --> C8[Deterministic Nullifier NF]
    end

    subgraph Gateway["Tier 2: API Gateway (:8000)"]
        G1[FastAPI REST Ingestion] --> G2[gRPC Dispatcher & Pool]
        G2 --> G3[Endorsement Aggregator 2-of-3]
        G3 --> G4[Raft Broadcast Client]
        G4 --> G5[Merkle Receipt Generator]
    end

    subgraph Consortium["Tier 3: Hyperledger Fabric Consortium (Docker)"]
        P1["peer0.org1.ec.gov:7051 (Org1MSP)"]
        P2["peer0.org2.observer.org:8051 (Org2MSP)"]
        P3["peer0.org3.civilsociety.ngo:9051 (Org3MSP)"]
        ORD["orderer.aegis.election:7050 (Raft Consensus)"]
        P1 & P2 & P3 --- ORD
    end

    subgraph SmartContract["Tier 4: Smart Contract Microservices (Go)"]
        CC["voting_cc:1.0 (Chaincode Lifecycle)"]
        CC --> CK1{"Nullifier Unique?"}
        CK1 -->|No| REJ["REJECT: Double Voting"]
        CK1 -->|Yes| CK2{"ZKP 1-of-K Valid?"}
        CK2 -->|No| TAM["REJECT: Tampering"]
        CK2 -->|Yes| WR["WRITE: NULLIFIER & BALLOT"]
    end

    subgraph Storage["Tier 5: Dual-Store World State & Ledger"]
        DB0["couchdb0:5984 (Org 1 State)"]
        DB1["couchdb1:6984 (Org 2 State)"]
        DB2["couchdb2:7984 (Org 3 State)"]
        BLK["LevelDB Block Store (Append-Only)"]
    end

    subgraph TallyTier["Tier 6: Threshold Decryption Ceremony"]
        HOM["Homomorphic Vector Aggregation: Prod(c_i,k)"]
        S1["Trustee 1 Decryption Share"]
        S2["Trustee 2 Decryption Share"]
        LAG["Lagrange Polynomial Reconstruction"]
        HOM --> S1 & S2 --> LAG
    end

    subgraph AuditTier["Tier 7: Universal Verifier & Independent Audit"]
        V_IND["Individual Merkle Leaf-to-Root Check"]
        V_UNI["Consortium 6-Point Independent Audit"]
    end

    Client --> Gateway
    Gateway --> Consortium
    Consortium --> SmartContract
    SmartContract --> Storage
    Storage --> TallyTier
    Storage & TallyTier --> AuditTier
```

*(For the complete mathematical formulations and data schemas, see the primary [README.md](file:///Users/poorna-yashas/Documents/voting-blockchain/README.md).)*

---

## 📋 Prerequisites & Environment Setup

Ensure the following tools are installed on your Mac or Linux workstation:
- **Docker Desktop** (Engine 20.10+ / 24+ / 29+)
- **Go** (v1.20+)
- **Node.js** (v18+)
- **Python** (v3.9+)

---

## 🚀 Complete Commands: From Start to Finish

### 1. Blockchain Network Deployment (Docker)

#### 1.1 Generate Cryptographic Certificates & Channel Genesis (Only needed once or on clean reset)
```bash
./blockchain/network/scripts/generate_artifacts.sh
```
*Generates MSP certificates for OrdererOrg, Org1MSP, Org2MSP, Org3MSP and builds `genesis.block` and `votingchannel.tx`.*

#### 1.2 Start Consortium Docker Containers
```bash
cd blockchain/network
docker compose -f docker-compose-consortium.yaml up -d
cd ../..
```
*Spins up 1 Raft Orderer, 3 Org Peers, 3 CouchDB instances, and 1 Admin CLI container.*

#### 1.3 Verify All Containers are Running
```bash
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```
*You should see 8 running containers (`orderer`, `peer0.org1`, `peer0.org2`, `peer0.org3`, `couchdb0`, `couchdb1`, `couchdb2`, `aegis_cli`).*

#### 1.4 Create & Join Consortium Channel (`votingchannel`)
```bash
docker exec aegis_cli /bin/bash /opt/gopath/src/github.com/hyperledger/fabric/peer/scripts/create_and_join_channel.sh
```
*Creates `votingchannel` on Raft orderer and joins all 3 organization peers.*

#### 1.5 Deploy & Commit Smart Contract (`voting_cc`)
```bash
docker exec aegis_cli /bin/bash /opt/gopath/src/github.com/hyperledger/fabric/peer/scripts/deploy_chaincode.sh
```
*Packages Go chaincode, installs it on all 3 peers, collects 2-of-3 endorsement approval, commits definition on channel, and initializes the election on ledger.*

---

### Live Fabric benchmark

Run the benchmark from the repository root after the three peers have joined
`votingchannel` and `voting_cc` v2.4 is committed. For a **new channel** with no
chaincode definition, deploy v2.4 at sequence 1:

```bash
docker exec -e CC_SEQUENCE=1 aegis_cli /bin/bash /opt/gopath/src/github.com/hyperledger/fabric/peer/scripts/deploy_chaincode.sh
```

Skip deployment if v2.4 is already committed. For an upgrade, set
`CC_SEQUENCE` to one more than the current committed sequence. The benchmark
creates a new election each run.

With the backend requirements installed in the active Python environment,
run the live integration tests and capture the benchmark in a separate file:

```bash
(cd backend && python -m pytest -q tests/test_fabric_consortium_live.py)
PYTHONPATH=backend FABRIC_BENCHMARK_OUTPUT=fabric_live_local.json \
  python backend/benchmarks/fabric_live_benchmark.py
```

The JSON includes raw ballot latencies and the queried Fabric tally. The suite
fails if the ledger reports a different ballot count, root, or tally from the
benchmark workload.

### Credential-binding experiment

Run each command from the repository root with the backend Python environment
active. Node.js 24 or newer runs the same TypeScript DLEQ generator used by
the browser. This is an offline Node Web Crypto measurement of that client
code and a separate Python DLEQ verification measurement. It excludes ballot
encryption, signing, HTTP, and Fabric confirmation.

```bash
PYTHONPATH=backend python backend/benchmarks/credential_binding.py binding-local.json
```

The timing output retains raw samples and mean, median, P95, and sample
standard deviation for each trial. Run the live workload separately with the
existing Fabric network and chaincode checks enabled. Each trial creates a
fresh synthetic election and saves transaction and batch timing data:

```bash
FABRIC_BENCHMARK_TRIALS=3 FABRIC_BENCHMARK_OUTPUT=fabric-live-local.json \
  PYTHONPATH=backend python backend/benchmarks/fabric_live_benchmark.py
```

To test the complete voting path, run the live test suite in the backend
directory. The test database is isolated. The test submits competing keys
for one eligible account, replays the winning request in a fresh issuer
process, casts the encrypted ballot, finalises the tally, and invokes the
verifier in a separate process.

```bash
(cd backend && python -m pytest -q tests/test_fabric_consortium_live.py)
```

### Synthetic electoral roll and durable credentials

The seeded synthetic voter accounts are the eligible roll. Public
self-registration and other authenticated accounts do not add eligibility.
The gateway issues credentials only for known elections in registration or
voting. A private SQLite database stores the authority signing key and
enforces a unique voter/election pair. Retrying with the same public key
returns the stored credential. A different public key is rejected, even
after an application restart or a local demo reset.

The default database is `backend/.voting-state/credentials.sqlite3`; set
`VOTING_CREDENTIAL_DB` to an absolute path to use a different persistent
location. Use the same private database across backend workers on one host.
Keep it private: it contains the signing key and the voter-to-credential
association. A first deployment of this change generates a new issuer key
if no database exists. Use it for a fresh Fabric election configured with
that key; this change does not migrate already-issued credentials or recover
election Paillier keys and local ballot state across restarts.

The browser retains its credential secret in session storage for retries
and reloads in the same tab. Closing the tab or clearing storage can make
that credential unusable. Key recovery and cross-device voting are outside
the demo workflow.

### Verify a published tally from Fabric

After finalizing an election through the application with Fabric online, save
the JSON response from the public `/api/v1/tally/<election_id>/results` endpoint.
Run the verifier from the repository root with the backend dependencies
installed:

```bash
PYTHONPATH=backend python -m app.verify_fabric_tally <election_id> tally-results.json
```

Use `--cli-container <container>` to select a Fabric CLI container configured for
a peer you trust. The verifier reads the finalized metadata and ballot records
from that peer, verifies each ballot's one-choice proof, recomputes the
ciphertext aggregates, and checks the published proof against the on-chain
totals. It prints the verified totals or exits with a nonzero status. It
uses no private decryption key and trusts the selected peer to return the
complete committed ballot set. Chaincode versions that do not store the
credential signature in the ballot record cannot support rechecking that
signature from this query. The benchmark's direct-decryption output does
not include an application tally proof.

### 2. Application Tier Execution (Backend & Frontend)

#### Option A: One-Click Launch (Recommended for macOS)
```bash
./start_mac.sh
```
*Automatically sets up Python virtualenv, installs frontend packages, boots FastAPI on `http://127.0.0.1:8000`, launches Vite on `http://localhost:3000`, and opens your default browser.*

#### Option B: Manual Multi-Terminal Launch

**Terminal 1 — FastAPI Backend:**
```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 main.py
```
- API Server: `http://127.0.0.1:8000`
- Interactive Swagger API Docs: `http://127.0.0.1:8000/docs`

**Terminal 2 — React Frontend:**
```bash
cd frontend
npm install
npm run dev
```
- Web Application: `http://localhost:3000`

---

## 🗳️ Step-by-Step Web Application Walkthrough

### Stage 1: Voter Login & Credential Issuance
1. Open **`http://localhost:3000`** in your browser.
2. Click **"Voter Portal"** / **"Sign In"**.
3. Use any of the pre-seeded electoral test accounts:
   - **Voter ID**: `VOTER-001` | **Password**: `password123` *(Poorna Chandra)*
   - **Voter ID**: `VOTER-002` | **Password**: `password123` *(Vikas B)*
   - **Voter ID**: `VOTER-003` | **Password**: `password123` *(Darshan C)*
   - **Voter ID**: `VOTER-004` | **Password**: `password123` *(Karthik S)*
4. The system validates identity under NIST SP 800-63-3, and your browser derives a private secret $sk_v$ and obtains an anonymous credential bound to the election.

### Stage 2: Cast Encrypted Ballot
1. Choose a candidate from the ballot list.
2. Click **"Seal & Cast Encrypted Ballot"**.
3. **What happens client-side**:
   - One-hot vector $[0, 1, 0, 0]$ is encrypted using Paillier public key $(n, g)$.
   - NIZK 1-of-K selection proof is generated.
   - Deterministic nullifier $NF = \text{HMAC-SHA256}(sk_v, \text{"NULLIFIER:election-pesce-2026"})$ is derived.
4. **On-Chain Blockchain Commit**:
   - The proposal is dispatched to `peer0.org1` and `peer0.org2`.
   - The chaincode validates nullifier uniqueness and stores the ballot in the world state.
   - You receive an immutable **Ballot Inclusion Receipt** with the transaction ID and Merkle leaf hash.

### Stage 3: Test Sybil / Double Voting Defense
1. Without logging out, or after signing in again with `VOTER-001`, attempt to vote for another candidate.
2. **Result**: The transaction fails with:
   ```
   DOUBLE_VOTING_ERROR: Nullifier has already been recorded on the ledger
   ```
   *Demonstrates complete mathematical immunity to duplicate voting.*

### Stage 4: Threshold Homomorphic Tallying
1. Navigate to the **"Consortium Console"** (`/consortium`).
2. Click **"Close Voting & Begin Tally Ceremony"**.
3. The system homomorphically multiplies all ciphertexts from the ledger:
   $$C_{\text{aggregate}}[k] = \prod_{i=1}^N c_{i, k} \pmod{n^2}$$
4. Trustees 1 and 2 submit partial decryption shares. Lagrange interpolation recovers the final plaintext candidate totals without ever exposing individual votes.

### Stage 5: Independent 3-Authority Audit
1. Navigate to the **"Universal Verifier"** (`/verifier`).
2. Enter your Transaction ID from the receipt to check your Merkle inclusion path.
3. Review the 6 independent checks conducted by Org 1, Org 2, and Org 3:
   - Ballot Validity
   - Nullifier Uniqueness
   - Accepted Ballot Count
   - Blockchain Integrity
   - Homomorphic Sum Correctness
   - Tally Consistency

---

## 🔍 Blockchain Inspection & CLI Commands

Run these commands in any terminal:

### 1. Query Election Metadata from Fabric Ledger
```bash
docker exec aegis_cli peer chaincode query \
  -C votingchannel \
  -n voting_cc \
  -c '{"function":"QueryElection","Args":["election-pesce-2026"]}'
```

### 2. View Live Peer Block & Endorsement Logs
```bash
docker logs peer0.org1.ec.gov --tail 25
```

### 3. Inspect CouchDB World State Database in Browser
- URL: **`http://localhost:5984/_utils`**
- Username: `admin` | Password: `adminpw`
- Open database: **`votingchannel_voting_cc`** to inspect the live JSON documents for ballots, election parameters, and nullifiers.

### 4. Run the Full Automated Test Suite (13 Tests)
```bash
backend/venv/bin/pytest backend/tests/ -v
```

---

## 🧹 Network Teardown & Clean Reset

- **To pause the containers**:
  ```bash
  cd blockchain/network && docker compose -f docker-compose-consortium.yaml stop
  ```
- **To resume paused containers**:
  ```bash
  cd blockchain/network && docker compose -f docker-compose-consortium.yaml start
  ```
- **To completely reset and wipe the network**:
  ```bash
  ./blockchain/network/scripts/generate_artifacts.sh
  cd blockchain/network
  docker compose -f docker-compose-consortium.yaml down -v
  docker compose -f docker-compose-consortium.yaml up -d
  sleep 3
  docker exec aegis_cli /bin/bash /opt/gopath/src/github.com/hyperledger/fabric/peer/scripts/create_and_join_channel.sh
  docker exec aegis_cli /bin/bash /opt/gopath/src/github.com/hyperledger/fabric/peer/scripts/deploy_chaincode.sh
  ```

