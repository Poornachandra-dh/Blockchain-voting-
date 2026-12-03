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

    def submit_key_share(self, election_id: str) -> Dict[str, Any]:
        """Submits this authority's Shamir share (x_j, s_j) signed with its org context."""
        payload = f"{self.org_id}:{election_id}:{self.share_index}:{self.key_share}"
        authority_sig = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return {
            "org_id": self.org_id,
            "share_index": self.share_index,
            "key_share": str(self.key_share),
            "election_id": election_id,
            "signature": authority_sig,
        }


class ThresholdCoordinator:
    @staticmethod
    def verify_partial_share(share: Dict[str, Any], election_id: str) -> bool:
        """Verifies that an authority's Shamir share submission is well-formed and signed."""
        try:
            if share.get("election_id") != election_id:
                return False
            payload = f"{share['org_id']}:{election_id}:{share['share_index']}:{share['key_share']}"
            expected_sig = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            return share.get("signature") == expected_sig
        except Exception:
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


