"""Durable private records for election credential issuance on one host."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3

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
            """)

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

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
