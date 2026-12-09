"""Durable private records for election credential issuance on one host."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
from datetime import datetime, timezone

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.schemas.voter import AnonymousCredentialOut


class CredentialStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS authority_key (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    private_key BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS issued_credentials (
                    election_id TEXT NOT NULL,
                    voter_id TEXT NOT NULL,
                    credential TEXT NOT NULL,
                    PRIMARY KEY (election_id, voter_id)
                );
                CREATE TABLE IF NOT EXISTS campus_accounts (
                    voter_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS eligibility_requests (
                    election_id TEXT NOT NULL,
                    voter_id TEXT NOT NULL REFERENCES campus_accounts(voter_id),
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'approved', 'rejected')),
                    requested_at TEXT NOT NULL,
                    decided_by TEXT,
                    decided_at TEXT,
                    PRIMARY KEY (election_id, voter_id)
                );
            """)

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def register_applicant(self, voter_id: str, name: str, password_hash: str, election_id: str) -> None:
        with closing(self.connect()) as db, db:
            try:
                db.execute("INSERT INTO campus_accounts VALUES (?, ?, ?)", (voter_id, name, password_hash))
            except sqlite3.IntegrityError as exc:
                raise ValueError("That campus account already exists. Sign in to continue.") from exc
            self._request(db, voter_id, election_id)

    def applicant(self, voter_id: str):
        with closing(self.connect()) as db:
            return db.execute(
                "SELECT full_name, password_hash FROM campus_accounts WHERE voter_id = ?", (voter_id,)
            ).fetchone()

    @staticmethod
    def _request(db: sqlite3.Connection, voter_id: str, election_id: str) -> None:
        db.execute(
            """INSERT INTO eligibility_requests (election_id, voter_id, requested_at)
               VALUES (?, ?, ?) ON CONFLICT (election_id, voter_id) DO NOTHING""",
            (election_id, voter_id, datetime.now(timezone.utc).isoformat()),
        )

    def request_eligibility(self, voter_id: str, election_id: str) -> None:
        with closing(self.connect()) as db, db:
            self._request(db, voter_id, election_id)

    def eligibility(self, voter_id: str, election_id: str) -> str:
        with closing(self.connect()) as db:
            record = db.execute(
                "SELECT status FROM eligibility_requests WHERE voter_id = ? AND election_id = ?",
                (voter_id, election_id),
            ).fetchone()
            return record[0] if record else "not_requested"

    def list_requests(self, election_id: str) -> list[dict]:
        with closing(self.connect()) as db:
            db.row_factory = sqlite3.Row
            records = db.execute(
                """SELECT r.voter_id, a.full_name, r.status, r.requested_at, r.decided_by, r.decided_at
                   FROM eligibility_requests r JOIN campus_accounts a ON a.voter_id = r.voter_id
                   WHERE r.election_id = ? ORDER BY r.requested_at, r.voter_id""",
                (election_id,),
            )
            return [dict(record) for record in records]

    def decide(self, election_id: str, voter_id: str, reviewer: str, decision: str) -> bool:
        with closing(self.connect()) as db, db:
            change = db.execute(
                """UPDATE eligibility_requests SET status = ?, decided_by = ?, decided_at = ?
                   WHERE election_id = ? AND voter_id = ? AND status = 'pending'""",
                (decision, reviewer, datetime.now(timezone.utc).isoformat(), election_id, voter_id),
            )
            return change.rowcount == 1

    def authority_key(self) -> Ed25519PrivateKey:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            record = db.execute("SELECT private_key FROM authority_key WHERE id = 1").fetchone()
            if record:
                return Ed25519PrivateKey.from_private_bytes(record[0])
            key = Ed25519PrivateKey.generate()
            db.execute(
                "INSERT INTO authority_key (id, private_key) VALUES (1, ?)",
                (key.private_bytes_raw(),),
            )
            return key

    def issue(self, voter_id: str, credential: AnonymousCredentialOut) -> AnonymousCredentialOut:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT credential FROM issued_credentials WHERE election_id = ? AND voter_id = ?",
                (credential.election_id, voter_id),
            ).fetchone()
            if existing:
                issued = AnonymousCredentialOut.model_validate_json(existing[0])
                if issued.identity_commitment != credential.identity_commitment:
                    raise ValueError("A credential has already been issued for a different key in this election.")
                return issued

            db.execute(
                "INSERT INTO issued_credentials (election_id, voter_id, credential) VALUES (?, ?, ?)",
                (credential.election_id, voter_id, credential.model_dump_json()),
            )
            return credential
