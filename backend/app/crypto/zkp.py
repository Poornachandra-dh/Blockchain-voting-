"""
AegisVote Algebraic Zero-Knowledge Proof (ZKP) Engine
Implements Non-Interactive Disjunctive Sigma-Protocol (CDS94 / Baudron et al.)
for Paillier ciphertexts over Z_{n^2}^*:
1. Disjunctive OR proof for each candidate k: c_k encrypts v_k in {0, 1}.
2. Sum-to-1 Schnorr n-th root proof: prod(c_k) / g = R^n mod n^2, proving sum(v_k) == 1.
3. Fiat-Shamir transformation using SHA-256 (128-bit challenge space),
   verifiable identically in Python, browser TypeScript, and Go chaincode.
"""

import hashlib
import math
import secrets
from typing import Optional, List, Dict, Any


CHALLENGE_BITS = 128
CHALLENGE_MOD = 1 << CHALLENGE_BITS


def _random_zn2_star(n: int, n2: int) -> int:
    while True:
        val = secrets.randbelow(n2 - 2) + 2
        if math.gcd(val, n) == 1:
            return val


def _challenge_from_ctx(h_ctx: str, label: str) -> int:
    digest = hashlib.sha256(f"{h_ctx}|{label}".encode("utf-8")).hexdigest()
    return int(digest[:32], 16)


class ZKPBallotVerifier:
    @staticmethod
    def generate_ballot_validity_proof(
        vote_vector: List[int],
        encrypted_vector: List[Dict[str, Any]],
        public_key_n: str,
        election_id: str,
        randomness: List[int],
        nullifier: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generates an algebraic Paillier CDS94 disjunctive 1-of-K proof + sum-to-1 proof.
        Proves:
        - v_k in {0, 1} for all k in [0, K-1]
        - sum(v_k) == 1
        without revealing which candidate was selected.
        """
        k_len = len(vote_vector)
        if k_len == 0 or len(encrypted_vector) != k_len or len(randomness) != k_len:
            raise ValueError("Vector, ciphertext, and randomness lengths must match.")
        if sum(vote_vector) != 1 or any(x not in (0, 1) for x in vote_vector):
            raise ValueError("Invalid ballot vector: must be a strict 1-of-K selection.")

        n = int(public_key_n)
        n2 = n * n
        g_inv = (n2 - n + 1) % n2  # (n + 1)^(-1) mod n^2

        ciphertexts = [int(c["ciphertext"]) % n2 for c in encrypted_vector]

        # 1. Commit to each bit's 2-branch OR proof
        a_pairs: List[List[int]] = []
        sim_e: List[int] = []
        sim_z: List[int] = []
        real_w: List[int] = []

        for idx in range(k_len):
            b = vote_vector[idx]
            sim_branch = 1 - b
            c_k = ciphertexts[idx]
            target_sim = c_k if sim_branch == 0 else (c_k * g_inv) % n2

            e_j = secrets.randbelow(CHALLENGE_MOD)
            z_j = _random_zn2_star(n, n2)
            y_pow = pow(target_sim, e_j, n2)
            y_pow_inv = pow(y_pow, -1, n2)
            a_sim = (pow(z_j, n, n2) * y_pow_inv) % n2

            w_k = _random_zn2_star(n, n2)
            a_real = pow(w_k, n, n2)

            pair = [0, 0]
            pair[sim_branch] = a_sim
            pair[b] = a_real
            a_pairs.append(pair)
            sim_e.append(e_j)
            sim_z.append(z_j)
            real_w.append(w_k)

        # 2. Commit to sum-to-1 proof: prod(r_k)^n == prod(c_k) * g^(-1) mod n^2
        r_prod = 1
        for r_k in randomness:
            r_prod = (r_prod * (int(r_k) % n2)) % n2
        w_sum = _random_zn2_star(n, n2)
        a_sum = pow(w_sum, n, n2)

        # 3. Fiat-Shamir context hash
        ctx_parts = [election_id, str(n)]
        if nullifier is not None:
            ctx_parts[:0] = ["paillier-selection-v2", nullifier]
        ctx_parts.extend(str(c) for c in ciphertexts)
        for a0, a1 in a_pairs:
            ctx_parts.append(str(a0))
            ctx_parts.append(str(a1))
        ctx_parts.append(str(a_sum))
        h_ctx = hashlib.sha256("|".join(ctx_parts).encode("utf-8")).hexdigest()

        # 4. Complete real branches and sum proof
        bit_proofs = []
        for idx in range(k_len):
            b = vote_vector[idx]
            sim_branch = 1 - b
            e_k = _challenge_from_ctx(h_ctx, str(idx))
            e_real = (e_k - sim_e[idx]) % CHALLENGE_MOD
            r_k = int(randomness[idx]) % n2
            z_real = (real_w[idx] * pow(r_k, e_real, n2)) % n2

            e_pair = [0, 0]
            z_pair = [0, 0]
            e_pair[sim_branch] = sim_e[idx]
            e_pair[b] = e_real
            z_pair[sim_branch] = sim_z[idx]
            z_pair[b] = z_real

            bit_proofs.append({
                "a0": str(a_pairs[idx][0]),
                "a1": str(a_pairs[idx][1]),
                "e0": str(e_pair[0]),
                "e1": str(e_pair[1]),
                "z0": str(z_pair[0]),
                "z1": str(z_pair[1]),
            })

        e_sum = _challenge_from_ctx(h_ctx, "SUM")
        z_sum = (w_sum * pow(r_prod, e_sum, n2)) % n2

        return {
            "type": "PAILLIER_CDS94_NIZK" if nullifier is None else "PAILLIER_CDS94_NULLIFIER_V2",
            "k_candidates": k_len,
            "election_id": election_id,
            "bit_proofs": bit_proofs,
            "sum_proof": {
                "a": str(a_sum),
                "z": str(z_sum),
            },
        }

    @staticmethod
    def verify_ballot_validity_proof(
        proof: Dict[str, Any],
        encrypted_vector: List[Dict[str, Any]],
        public_key_n: str,
        election_id: str,
        nullifier: Optional[str] = None,
    ) -> bool:
        """
        Algebraically verifies:
        1. Each ciphertext c_k encrypts 0 or 1 (CDS94 OR proof over Z_{n^2}^*).
        2. The product of all ciphertexts encrypts 1 (sum-to-1 n-th root proof).
        """
        try:
            expected_type = "PAILLIER_CDS94_NIZK" if nullifier is None else "PAILLIER_CDS94_NULLIFIER_V2"
            if proof.get("type") != expected_type:
                return False
            if proof.get("election_id") != election_id:
                return False
            k_len = int(proof.get("k_candidates", -1))
            if k_len <= 0 or k_len != len(encrypted_vector):
                return False

            bit_proofs = proof.get("bit_proofs")
            sum_proof = proof.get("sum_proof")
            if not isinstance(bit_proofs, list) or len(bit_proofs) != k_len:
                return False
            if not isinstance(sum_proof, dict):
                return False

            n = int(public_key_n)
            n2 = n * n
            g_inv = (n2 - n + 1) % n2

            ciphertexts = [int(c["ciphertext"]) for c in encrypted_vector]
            for c_val in ciphertexts:
                if c_val <= 0 or c_val >= n2 or math.gcd(c_val, n) != 1:
                    return False

            a_sum = int(sum_proof["a"])
            z_sum = int(sum_proof["z"])
            if not (0 < a_sum < n2 and 0 < z_sum < n2):
                return False
            if math.gcd(a_sum, n) != 1 or math.gcd(z_sum, n) != 1:
                return False

            ctx_parts = [election_id, str(n)]
            if nullifier is not None:
                ctx_parts[:0] = ["paillier-selection-v2", nullifier]
            ctx_parts.extend(str(c) for c in ciphertexts)
            for bp in bit_proofs:
                ctx_parts.append(str(int(bp["a0"])))
                ctx_parts.append(str(int(bp["a1"])))
            ctx_parts.append(str(a_sum))
            h_ctx = hashlib.sha256("|".join(ctx_parts).encode("utf-8")).hexdigest()

            c_prod = 1
            for idx, bp in enumerate(bit_proofs):
                a0 = int(bp["a0"])
                a1 = int(bp["a1"])
                e0 = int(bp["e0"])
                e1 = int(bp["e1"])
                z0 = int(bp["z0"])
                z1 = int(bp["z1"])

                for val in (a0, a1, z0, z1):
                    if val <= 0 or val >= n2 or math.gcd(val, n) != 1:
                        return False
                if not (0 <= e0 < CHALLENGE_MOD and 0 <= e1 < CHALLENGE_MOD):
                    return False

                e_k = _challenge_from_ctx(h_ctx, str(idx))
                if (e0 + e1) % CHALLENGE_MOD != e_k:
                    return False

                c_k = ciphertexts[idx]
                c_prod = (c_prod * c_k) % n2

                # Branch 0: z0^n == a0 * c_k^e0 mod n^2
                if pow(z0, n, n2) != (a0 * pow(c_k, e0, n2)) % n2:
                    return False

                # Branch 1: z1^n == a1 * (c_k * g^(-1))^e1 mod n^2
                u_k = (c_k * g_inv) % n2
                if pow(z1, n, n2) != (a1 * pow(u_k, e1, n2)) % n2:
                    return False

            # Sum-to-1 verification: z_sum^n == a_sum * (prod(c_k) * g^(-1))^e_sum mod n^2
            e_sum = _challenge_from_ctx(h_ctx, "SUM")
            y_sum = (c_prod * g_inv) % n2
            if pow(z_sum, n, n2) != (a_sum * pow(y_sum, e_sum, n2)) % n2:
                return False

            return True
        except Exception:
            return False
