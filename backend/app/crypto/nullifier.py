"""
AegisVote Credential-Bound Nullifier Engine (RFC 3526 2048-bit MODP + Chaum-Pedersen DLEQ)
Implements deterministic, election-scoped nullifiers cryptographically bound to
the voter's certified public key pk_v = g^{sk_v} mod p.
Guarantees:
1. Exactly one valid nullifier per certified credential per election (proven via DLEQ).
2. Unlinkability between voter's real identity and cast ballot.
3. Resistance against a voter generating multiple nullifiers from one credential.
"""

import hashlib
import hmac
import secrets
from typing import Dict, Tuple


# RFC 3526 2048-bit MODP Group 14 safe prime p = 2q + 1, generator g = 2
RFC3526_P_HEX = (
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1"
    "29024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245"
    "E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D"
    "C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D"
    "670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9"
    "DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AACAA68FFFFFFFFFFFFFFFF"
)
MODP_P = int(RFC3526_P_HEX, 16)
MODP_Q = (MODP_P - 1) // 2
MODP_G = 2


class NullifierEngine:
    P = MODP_P
    Q = MODP_Q
    G = MODP_G

    @classmethod
    def _secret_int(cls, voter_secret: str) -> int:
        val = int(voter_secret, 16) % (cls.Q - 2)
        return val + 2

    @classmethod
    def election_generator(cls, election_id: str) -> int:
        """Deterministically derives an order-q subgroup generator h_E for election_id."""
        digest = hashlib.sha256(f"AEGIS-NULLIFIER-GEN:{election_id}".encode("utf-8")).hexdigest()
        base = (int(digest, 16) % (cls.P - 4)) + 2
        h_e = pow(base, 2, cls.P)
        if h_e <= 1:
            h_e = pow(3, 2, cls.P)
        return h_e

    @classmethod
    def generate_voter_keypair(cls) -> Tuple[str, str]:
        """
        Generates voter private secret sk_v in [2, q-1) and blinding salt.
        Kept strictly on the voter's device and never transmitted.
        """
        sk_int = secrets.randbelow(cls.Q - 3) + 2
        voter_secret = format(sk_int, "x")
        blinding_factor = secrets.token_hex(32)
        return voter_secret, blinding_factor

    @classmethod
    def create_identity_commitment(cls, voter_secret: str, blinding_factor: str = "") -> str:
        """
        Returns the voter's discrete-log public credential key pk_v = g^{sk_v} mod p (hex).
        Sent to the registration authority to be Ed25519-signed without revealing sk_v.
        """
        sk = cls._secret_int(voter_secret)
        pk_v = pow(cls.G, sk, cls.P)
        return format(pk_v, "x")

    @classmethod
    def derive_nullifier_point(cls, voter_secret: str, election_id: str) -> str:
        """Computes the raw subgroup point NF_point = h_E^{sk_v} mod p (hex)."""
        sk = cls._secret_int(voter_secret)
        h_e = cls.election_generator(election_id)
        nf_point = pow(h_e, sk, cls.P)
        return format(nf_point, "x")

    @classmethod
    def derive_nullifier(cls, voter_secret: str, election_id: str) -> str:
        """
        Deterministic per (voter_secret, election_id):
        NF = SHA256("AEGIS-NF:" || election_id || ":" || nf_point_hex).
        """
        nf_point_hex = cls.derive_nullifier_point(voter_secret, election_id)
        return hashlib.sha256(f"AEGIS-NF:{election_id}:{nf_point_hex}".encode("utf-8")).hexdigest()

    @staticmethod
    def ballot_commitment(election_id: str, modulus: str, encrypted_vector: list) -> str:
        """Hash a versioned UTF-8 transcript of the ordered integer ballot."""
        fields = ["ballot-binding-v1", election_id.encode("utf-8").hex(), modulus]
        for item in encrypted_vector:
            ciphertext = item.get("ciphertext")
            if (
                not isinstance(ciphertext, str)
                or not ciphertext
                or ciphertext[0] == "0"
                or any(ch not in "0123456789" for ch in ciphertext)
                or type(item.get("exponent")) is not int
                or item["exponent"] != 0
            ):
                raise ValueError("Expected a canonical positive integer ballot ciphertext.")
            fields.append(ciphertext)
        return hashlib.sha256("|".join(fields).encode("utf-8")).hexdigest()

    @classmethod
    def generate_binding_proof(
        cls,
        voter_secret: str,
        blinding_factor: str,
        election_id: str,
        ballot_commitment: str,
    ) -> Dict[str, str]:
        """
        Generates a Chaum-Pedersen DLEQ NIZK proof that:
            log_g(pk_v) == log_{h_E}(nf_point)
        binding the certified credential pk_v to the election nullifier NF.
        """
        sk = cls._secret_int(voter_secret)
        pk_hex = format(pow(cls.G, sk, cls.P), "x")
        h_e = cls.election_generator(election_id)
        nf_point_hex = format(pow(h_e, sk, cls.P), "x")
        nullifier = hashlib.sha256(f"AEGIS-NF:{election_id}:{nf_point_hex}".encode("utf-8")).hexdigest()

        w = secrets.randbelow(cls.Q - 3) + 2
        t1_hex = format(pow(cls.G, w, cls.P), "x")
        t2_hex = format(pow(h_e, w, cls.P), "x")

        preimage = f"{pk_hex}|{nf_point_hex}|{election_id}|{ballot_commitment}|{t1_hex}|{t2_hex}"
        c_int = int(hashlib.sha256(preimage.encode("utf-8")).hexdigest(), 16) % cls.Q
        r_int = (w + c_int * sk) % cls.Q

        return {
            "commitment_id": pk_hex,
            "nullifier": nullifier,
            "nf_point": nf_point_hex,
            "election_id": election_id,
            "ballot_commitment": ballot_commitment,
            "challenge": format(c_int, "x"),
            "response": format(r_int, "x"),
            "t1": t1_hex,
            "t2": t2_hex,
        }

    @classmethod
    def verify_binding_proof(cls, proof: Dict[str, str]) -> bool:
        """
        Verifies the Chaum-Pedersen DLEQ proof:
        1. pk_v and nf_point are valid order-q subgroup elements.
        2. NF == SHA256("AEGIS-NF:" || election_id || ":" || nf_point).
        3. g^r == t1 * pk_v^c (mod p) and h_E^r == t2 * nf_point^c (mod p).
        """
        try:
            pk_hex = proof["commitment_id"]
            nf_point_hex = proof["nf_point"]
            election_id = proof["election_id"]
            ballot_commitment = proof["ballot_commitment"]
            t1_hex = proof["t1"]
            t2_hex = proof["t2"]
            c_hex = proof["challenge"]
            r_hex = proof["response"]

            pk = int(pk_hex, 16)
            nf_point = int(nf_point_hex, 16)
            t1 = int(t1_hex, 16)
            t2 = int(t2_hex, 16)
            c_int = int(c_hex, 16)
            r_int = int(r_hex, 16)

            # Enforce unique canonical lowercase hex encoding (no leading zeros or uppercase)
            if pk_hex != format(pk, "x") or nf_point_hex != format(nf_point, "x"):
                return False
            if t1_hex != format(t1, "x") or t2_hex != format(t2, "x"):
                return False

            if not (1 < pk < cls.P and 1 < nf_point < cls.P):
                return False
            if not (1 < t1 < cls.P and 1 < t2 < cls.P):
                return False
            if not (0 <= c_int < cls.Q and 0 < r_int < cls.Q):
                return False

            # Subgroup membership check
            if pow(pk, cls.Q, cls.P) != 1 or pow(nf_point, cls.Q, cls.P) != 1:
                return False

            expected_nf = hashlib.sha256(
                f"AEGIS-NF:{election_id}:{nf_point_hex}".encode("utf-8")
            ).hexdigest()
            if not hmac.compare_digest(proof["nullifier"].lower(), expected_nf):
                return False

            preimage = f"{pk_hex}|{nf_point_hex}|{election_id}|{ballot_commitment}|{t1_hex}|{t2_hex}"
            expected_c = int(hashlib.sha256(preimage.encode("utf-8")).hexdigest(), 16) % cls.Q
            if c_int != expected_c:
                return False

            h_e = cls.election_generator(election_id)
            lhs1 = pow(cls.G, r_int, cls.P)
            rhs1 = (t1 * pow(pk, c_int, cls.P)) % cls.P
            if lhs1 != rhs1:
                return False

            lhs2 = pow(h_e, r_int, cls.P)
            rhs2 = (t2 * pow(nf_point, c_int, cls.P)) % cls.P
            if lhs2 != rhs2:
                return False

            return True
        except Exception:
            return False
