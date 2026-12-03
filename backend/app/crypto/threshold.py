"""
2-of-3 Shamir Threshold Decryption Coordinator
Splits the Paillier decryption exponent lambda over prime field F_P (P > lambda)
into 3 shares (Org1, Org2, Org3) and reconstructs lambda via Lagrange interpolation
at x = 0 from any 2 valid shares during the tally ceremony.
"""

import hashlib
import json
import math
import secrets
from typing import List, Dict, Any, Tuple
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
import phe.paillier as paillier
from app.crypto.paillier import PaillierCrypto


def _is_probable_prime(n: int, rounds: int = 24) -> bool:
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n == p:
            return True
        if n % p == 0:
            return False
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for _ in range(rounds):
        a = secrets.randbelow(n - 3) + 2
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _next_prime_above(val: int) -> int:
    candidate = val + 1 if val % 2 == 0 else val + 2
    while not _is_probable_prime(candidate):
        candidate += 2
    return candidate


def split_paillier_lambda(private_key: paillier.PaillierPrivateKey, total_shares: int = 3, threshold: int = 2) -> Tuple[int, Dict[int, int]]:
    """
    Computes lambda = lcm(p-1, q-1) and splits it with a degree-(threshold-1)
    polynomial over prime field F_P (P > lambda).
    Returns (P, {1: s_1, 2: s_2, ...}).
    """
    if threshold != 2:
        raise ValueError("Only threshold=2 is supported in this coordinator.")
    p_minus_1 = private_key.p - 1
    q_minus_1 = private_key.q - 1
    lam = (p_minus_1 * q_minus_1) // math.gcd(p_minus_1, q_minus_1)
    prime_p = _next_prime_above(max(lam, private_key.public_key.n))
    a1 = secrets.randbelow(prime_p - 1) + 1
    shares = {x: (lam + a1 * x) % prime_p for x in range(1, total_shares + 1)}
    return prime_p, shares


def reconstruct_lambda(shares: List[Tuple[int, int]], prime_p: int) -> int:
    """Lagrange interpolation at x = 0 over F_P from >= 2 shares."""
    if len(shares) < 2:
        raise ValueError("Need at least 2 shares to reconstruct lambda.")
    selected = shares[:2]
    lam = 0
    for j, (xj, yj) in enumerate(selected):
        num = 1
        den = 1
        for m, (xm, _) in enumerate(selected):
            if m != j:
                num = (num * (-xm % prime_p)) % prime_p
                den = (den * ((xj - xm) % prime_p)) % prime_p
        lagrange_coeff = (num * pow(den, -1, prime_p)) % prime_p
        lam = (lam + yj * lagrange_coeff) % prime_p
    return lam


def decrypt_aggregate_with_lambda(
    public_key: paillier.PaillierPublicKey,
    lam: int,
    encrypted_aggregate_vector: List[Dict[str, Any]],
) -> List[int]:
    """Decrypts each Paillier aggregate ciphertext C_agg[k] using reconstructed lambda."""
    n = public_key.n
    n2 = n * n
    g = public_key.g
    l_g_lam = (pow(g, lam, n2) - 1) // n
    mu = pow(l_g_lam, -1, n)

    totals = []
    for enc_dict in encrypted_aggregate_vector:
        enc_num = PaillierCrypto.deserialize_ciphertext(public_key, enc_dict)
        if enc_num.exponent != 0:
            raise ValueError(f"Unsupported Paillier exponent {enc_num.exponent} in tally.")
        c_val = enc_num.ciphertext(be_secure=False)
        u = pow(c_val, lam, n2)
        l_u = (u - 1) // n
        plain = (l_u * mu) % n
        totals.append(int(plain))
    return totals


class ThresholdDecryptionAuthority:
    def __init__(self, org_id: str, share_index: int, total_shares: int = 3, threshold: int = 2, key_share: int = 0):
        self.org_id = org_id
        self.share_index = share_index
        self.total_shares = total_shares
        self.threshold = threshold
        self.key_share = key_share
        self._signing_key = Ed25519PrivateKey.generate()
        self.public_signing_key = self._signing_key.public_key()

    def submit_key_share(self, election_id: str) -> Dict[str, Any]:
        """Submits this authority's Shamir share (x_j, s_j) signed with its Ed25519 private key."""
        payload = f"{self.org_id}:{election_id}:{self.share_index}:{self.key_share}".encode("utf-8")
        authority_sig = self._signing_key.sign(payload).hex()
        pub_raw = self.public_signing_key.public_bytes_raw().hex()
        return {
            "org_id": self.org_id,
            "share_index": self.share_index,
            "key_share": str(self.key_share),
            "election_id": election_id,
            "signature": authority_sig,
            "public_key_hex": pub_raw,
        }


class ThresholdCoordinator:
    @staticmethod
    def verify_partial_share(share: Dict[str, Any], election_id: str) -> bool:
        """Verifies an authority's Ed25519 signature over its Shamir share submission."""
        try:
            if share.get("election_id") != election_id:
                return False
            pub_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(share["public_key_hex"]))
            payload = f"{share['org_id']}:{election_id}:{share['share_index']}:{share['key_share']}".encode("utf-8")
            pub_key.verify(bytes.fromhex(share["signature"]), payload)
            return True
        except (InvalidSignature, Exception):
            return False

    @staticmethod
    def combine_shares_and_finalize_tally(
        shares: List[Dict[str, Any]],
        public_key: paillier.PaillierPublicKey,
        prime_p: int,
        encrypted_aggregate_vector: List[Dict[str, Any]],
        threshold: int = 2,
    ) -> List[int]:
        """
        Reconstructs lambda via Lagrange interpolation over F_P from >= threshold
        Shamir shares and decrypts the homomorphic aggregate vector.
        """
        if len(shares) < threshold:
            raise ValueError(f"Insufficient threshold shares: require {threshold}, got {len(shares)}.")

        points = [(int(s["share_index"]), int(s["key_share"])) for s in shares]
        lam = reconstruct_lambda(points, prime_p)
        return decrypt_aggregate_with_lambda(public_key, lam, encrypted_aggregate_vector)

    @staticmethod
    def generate_tally_decryption_proof(
        shares: List[Dict[str, Any]],
        public_key: paillier.PaillierPublicKey,
        prime_p: int,
        encrypted_aggregate_vector: List[Dict[str, Any]],
        totals: List[int],
        election_id: str,
        threshold: int = 2,
    ) -> List[Dict[str, str]]:
        """
        Generates a non-interactive zero-knowledge proof for each candidate k that
        C_agg[k] * g^{-T_k} is an n-th power mod n^2 (proving T_k is the true decryption
        of C_agg[k] without revealing lambda).
        """
        if len(shares) < threshold:
            raise ValueError("Insufficient shares to generate tally proof.")
        points = [(int(s["share_index"]), int(s["key_share"])) for s in shares]
        lam = reconstruct_lambda(points, prime_p)

        n = public_key.n
        n2 = n * n
        g_inv = (n2 - n + 1) % n2
        d_n = pow(n, -1, lam)

        proofs: List[Dict[str, str]] = []
        for idx, (enc_dict, t_k) in enumerate(zip(encrypted_aggregate_vector, totals)):
            c_agg = int(enc_dict["ciphertext"]) % n2
            g_neg_t = pow(g_inv, t_k, n2)
            y_k = (c_agg * g_neg_t) % n2
            # Recover randomness R_k = y_k^(n^-1 mod lam) mod n
            r_k = pow(y_k, d_n, n)
            while True:
                w = secrets.randbelow(n2 - 2) + 2
                if math.gcd(w, n) == 1:
                    break
            a_k = pow(w, n, n2)
            e_hex = hashlib.sha256(
                f"AEGIS-TALLY-PROOF|{election_id}|{idx}|{n}|{c_agg}|{t_k}|{a_k}".encode("utf-8")
            ).hexdigest()[:32]
            e_k = int(e_hex, 16)
            z_k = (w * pow(r_k, e_k, n2)) % n2
            proofs.append({
                "candidate_index": str(idx),
                "a": str(a_k),
                "e": str(e_k),
                "z": str(z_k),
            })
        return proofs

    @staticmethod
    def verify_tally_decryption_proof(
        proofs: List[Dict[str, str]],
        public_key: paillier.PaillierPublicKey,
        encrypted_aggregate_vector: List[Dict[str, Any]],
        totals: List[int],
        election_id: str,
    ) -> bool:
        """Publicly verifies that each claimed total T_k matches C_agg[k] without lambda."""
        try:
            if len(proofs) != len(encrypted_aggregate_vector) or len(proofs) != len(totals):
                return False
            n = public_key.n
            n2 = n * n
            g_inv = (n2 - n + 1) % n2
            for idx, (p_item, enc_dict, t_k) in enumerate(zip(proofs, encrypted_aggregate_vector, totals)):
                c_agg = int(enc_dict["ciphertext"]) % n2
                a_k = int(p_item["a"])
                e_k = int(p_item["e"])
                z_k = int(p_item["z"])
                if not (0 < a_k < n2 and 0 < z_k < n2):
                    return False
                if math.gcd(a_k, n) != 1 or math.gcd(z_k, n) != 1:
                    return False
                expected_e = int(
                    hashlib.sha256(
                        f"AEGIS-TALLY-PROOF|{election_id}|{idx}|{n}|{c_agg}|{t_k}|{a_k}".encode("utf-8")
                    ).hexdigest()[:32],
                    16,
                )
                if e_k != expected_e:
                    return False
                y_k = (c_agg * pow(g_inv, t_k, n2)) % n2
                if pow(z_k, n, n2) != (a_k * pow(y_k, e_k, n2)) % n2:
                    return False
            return True
        except Exception:
            return False


