/**
 * Client-Side Cryptographic Engine
 * Implements:
 * 1. Browser-side Paillier homomorphic encryption (BigInt + Web Crypto CSPRNG).
 * 2. Algebraic Paillier CDS94 1-of-K disjunctive ZKP + Sum-to-1 proof (PAILLIER_CDS94_NIZK).
 * 3. RFC 3526 2048-bit MODP public credential key + Chaum-Pedersen DLEQ nullifier binding proof.
 * Plaintext choices and voterSecret NEVER leave the browser.
 */

const RFC3526_P_HEX =
  'FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1' +
  '29024E088A67CC74020BBEA63B139B22514A08798E3404DD' +
  'EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245' +
  'E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED' +
  'EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D' +
  'C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F' +
  '83655D23DCA3AD961C62F356208552BB9ED529077096966D' +
  '670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B' +
  'E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9' +
  'DE2BCBF6955817183995497CEA956AE515D2261898FA0510' +
  '15728E5A8AACAA68FFFFFFFFFFFFFFFF';

const MODP_P = BigInt('0x' + RFC3526_P_HEX);
const MODP_Q = (MODP_P - 1n) / 2n;
const MODP_G = 2n;
const CHALLENGE_MOD = 1n << 128n;

export class ClientCrypto {
  private static async sha256(message: string): Promise<string> {
    const msgBuffer = new TextEncoder().encode(message);
    const hashBuffer = await crypto.subtle.digest('SHA-256', msgBuffer);
    const hashArray = Array.from(new Uint8Array(hashBuffer));
    return hashArray.map((b) => b.toString(16).padStart(2, '0')).join('');
  }

  private static modPow(base: bigint, exp: bigint, mod: bigint): bigint {
    let result = 1n;
    let b = ((base % mod) + mod) % mod;
    let e = exp;
    while (e > 0n) {
      if ((e & 1n) === 1n) {
        result = (result * b) % mod;
      }
      b = (b * b) % mod;
      e >>= 1n;
    }
    return result;
  }

  private static gcd(a: bigint, b: bigint): bigint {
    let x = a < 0n ? -a : a;
    let y = b < 0n ? -b : b;
    while (y !== 0n) {
      const t = x % y;
      x = y;
      y = t;
    }
    return x;
  }

  private static modInverse(a: bigint, m: bigint): bigint {
    let m0 = m;
    let x0 = 0n;
    let x1 = 1n;
    let aa = ((a % m) + m) % m;
    if (m === 1n) return 0n;
    while (aa > 1n) {
      const q = aa / m;
      let t = m;
      m = aa % m;
      aa = t;
      t = x0;
      x0 = x1 - q * x0;
      x1 = t;
    }
    if (x1 < 0n) x1 += m0;
    return x1;
  }

  private static randomBelow(bound: bigint): bigint {
    const byteLen = Math.ceil(bound.toString(16).length / 2) + 8;
    const bytes = new Uint8Array(byteLen);
    crypto.getRandomValues(bytes);
    const hex = Array.from(bytes)
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('');
    return BigInt('0x' + hex) % bound;
  }

  private static randomCoprimeBelow(n: bigint, modLimit: bigint): bigint {
    while (true) {
      const r = this.randomBelow(modLimit - 2n) + 2n;
      if (this.gcd(r, n) === 1n) {
        return r;
      }
    }
  }

  public static generateRandomHex(byteLength: number = 32): string {
    const array = new Uint8Array(byteLength);
    crypto.getRandomValues(array);
    return Array.from(array)
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('');
  }

  public static getElectionCredentialSecret(voterId: string, electionId: string): string {
    const key = JSON.stringify(['voting-credential', voterId, electionId]);
    const existing = sessionStorage.getItem(key);
    if (existing) return existing;

    const secret = this.generateRandomHex(32);
    sessionStorage.setItem(key, secret);
    return secret;
  }

  private static secretInt(voterSecret: string): bigint {
    return (BigInt('0x' + voterSecret) % (MODP_Q - 2n)) + 2n;
  }

  private static async electionGenerator(electionId: string): Promise<bigint> {
    const digest = await this.sha256(`AEGIS-NULLIFIER-GEN:${electionId}`);
    const base = (BigInt('0x' + digest) % (MODP_P - 4n)) + 2n;
    let hE = this.modPow(base, 2n, MODP_P);
    if (hE <= 1n) {
      hE = this.modPow(3n, 2n, MODP_P);
    }
    return hE;
  }

  public static async createIdentityCommitment(voterSecret: string, _salt: string = ''): Promise<string> {
    const sk = this.secretInt(voterSecret);
    const pkV = this.modPow(MODP_G, sk, MODP_P);
    return pkV.toString(16);
  }

  public static async deriveNullifier(voterSecret: string, electionId: string): Promise<string> {
    const sk = this.secretInt(voterSecret);
    const hE = await this.electionGenerator(electionId);
    const nfPointHex = this.modPow(hE, sk, MODP_P).toString(16);
    return this.sha256(`AEGIS-NF:${electionId}:${nfPointHex}`);
  }

  public static encryptPaillierBitWithRandomness(
    val: number,
    publicKeyN: string
  ): { ciphertext: string; exponent: number; r: bigint } {
    if (val !== 0 && val !== 1) {
      throw new Error('Ballot entry must be 0 or 1');
    }
    const n = BigInt(publicKeyN);
    const n2 = n * n;
    const r = this.randomCoprimeBelow(n, n);
    const gm = (1n + BigInt(val) * n) % n2;
    const rn = this.modPow(r, n, n2);
    const c = (gm * rn) % n2;
    return {
      ciphertext: c.toString(),
      exponent: 0,
      r,
    };
  }

  private static async challengeFromCtx(hCtx: string, label: string): Promise<bigint> {
    const digest = await this.sha256(`${hCtx}|${label}`);
    return BigInt('0x' + digest.slice(0, 32));
  }

  public static async generateBallotPayload(
    candidateIndex: number,
    totalCandidates: number,
    voterSecret: string,
    _salt: string,
    electionId: string,
    publicKeyN: string,
    credentialSignature: string
  ) {
    // 1. Create selection vector: [0, 0, 1, 0]
    const vector: number[] = new Array(totalCandidates).fill(0);
    vector[candidateIndex] = 1;

    // 2. Real browser-side Paillier encryption with randomness capture
    const encWithR = vector.map((val) => this.encryptPaillierBitWithRandomness(val, publicKeyN));
    const encryptedVector = encWithR.map(({ ciphertext, exponent }) => ({ ciphertext, exponent }));
    const randomness = encWithR.map((x) => x.r);

    // 3. Algebraic Paillier CDS94 1-of-K ZKP + Sum-to-1 Proof
    const n = BigInt(publicKeyN);
    const n2 = n * n;
    const gInv = (n2 - n + 1n) % n2;
    const ciphertexts = encryptedVector.map((c) => BigInt(c.ciphertext) % n2);

    const aPairs: [bigint, bigint][] = [];
    const simE: bigint[] = [];
    const simZ: bigint[] = [];
    const realW: bigint[] = [];

    for (let idx = 0; idx < totalCandidates; idx++) {
      const b = vector[idx];
      const simBranch = 1 - b;
      const cK = ciphertexts[idx];
      const targetSim = simBranch === 0 ? cK : (cK * gInv) % n2;

      const eJ = this.randomBelow(CHALLENGE_MOD);
      const zJ = this.randomCoprimeBelow(n, n2);
      const yPow = this.modPow(targetSim, eJ, n2);
      const yPowInv = this.modInverse(yPow, n2);
      const aSim = (this.modPow(zJ, n, n2) * yPowInv) % n2;

      const wK = this.randomCoprimeBelow(n, n2);
      const aReal = this.modPow(wK, n, n2);

      const pair: [bigint, bigint] = [0n, 0n];
      pair[simBranch] = aSim;
      pair[b] = aReal;
      aPairs.push(pair);
      simE.push(eJ);
      simZ.push(zJ);
      realW.push(wK);
    }

    let rProd = 1n;
    for (const rK of randomness) {
      rProd = (rProd * (rK % n2)) % n2;
    }
    const wSum = this.randomCoprimeBelow(n, n2);
    const aSum = this.modPow(wSum, n, n2);

    const nullifier = await this.deriveNullifier(voterSecret, electionId);
    const ctxParts = ['paillier-selection-v2', nullifier, electionId, n.toString()];
    for (const c of ciphertexts) ctxParts.push(c.toString());
    for (const [a0, a1] of aPairs) {
      ctxParts.push(a0.toString(), a1.toString());
    }
    ctxParts.push(aSum.toString());
    const hCtx = await this.sha256(ctxParts.join('|'));

    const bitProofs = [];
    for (let idx = 0; idx < totalCandidates; idx++) {
      const b = vector[idx];
      const simBranch = 1 - b;
      const eK = await this.challengeFromCtx(hCtx, String(idx));
      const eReal = (((eK - simE[idx]) % CHALLENGE_MOD) + CHALLENGE_MOD) % CHALLENGE_MOD;
      const zReal = (realW[idx] * this.modPow(randomness[idx] % n2, eReal, n2)) % n2;

      const ePair: [bigint, bigint] = [0n, 0n];
      const zPair: [bigint, bigint] = [0n, 0n];
      ePair[simBranch] = simE[idx];
      ePair[b] = eReal;
      zPair[simBranch] = simZ[idx];
      zPair[b] = zReal;

      bitProofs.push({
        a0: aPairs[idx][0].toString(),
        a1: aPairs[idx][1].toString(),
        e0: ePair[0].toString(),
        e1: ePair[1].toString(),
        z0: zPair[0].toString(),
        z1: zPair[1].toString(),
      });
    }

    const eSum = await this.challengeFromCtx(hCtx, 'SUM');
    const zSum = (wSum * this.modPow(rProd, eSum, n2)) % n2;

    const zkpProof = {
      type: 'PAILLIER_CDS94_NULLIFIER_V2',
      k_candidates: totalCandidates,
      election_id: electionId,
      bit_proofs: bitProofs,
      sum_proof: {
        a: aSum.toString(),
        z: zSum.toString(),
      },
    };

    const bindingProof = await this.generateBindingProof(
      voterSecret, electionId, await this.ballotCommitment(electionId, publicKeyN, encryptedVector)
    );

    return {
      election_id: electionId,
      nullifier: bindingProof.nullifier,
      encrypted_vector: encryptedVector,
      zkp_proof: zkpProof,
      binding_proof: bindingProof,
      credential_signature: credentialSignature,
    };
  }

  public static async ballotCommitment(
    electionId: string,
    modulus: string,
    encryptedVector: { ciphertext: string; exponent: number }[]
  ): Promise<string> {
    const electionHex = Array.from(new TextEncoder().encode(electionId), byte =>
      byte.toString(16).padStart(2, '0')
    ).join('');
    const ciphertexts = encryptedVector.map(({ ciphertext, exponent }) => {
      if (!ciphertext || ciphertext[0] === '0' || /[^0-9]/.test(ciphertext) || exponent !== 0) {
        throw new Error('Expected a canonical positive integer ballot ciphertext.');
      }
      return ciphertext;
    });
    return this.sha256(['ballot-binding-v1', electionHex, modulus, ...ciphertexts].join('|'));
  }

  public static async generateBindingProof(
    voterSecret: string,
    electionId: string,
    ballotCommitment: string,
  ) {
    const sk = this.secretInt(voterSecret);
    const pkHex = this.modPow(MODP_G, sk, MODP_P).toString(16);
    const hE = await this.electionGenerator(electionId);
    const nfPointHex = this.modPow(hE, sk, MODP_P).toString(16);
    const nullifier = await this.sha256(`AEGIS-NF:${electionId}:${nfPointHex}`);

    const w = (this.randomBelow(MODP_Q - 3n) + 2n);
    const t1Hex = this.modPow(MODP_G, w, MODP_P).toString(16);
    const t2Hex = this.modPow(hE, w, MODP_P).toString(16);

    const bindingPreimage = `${pkHex}|${nfPointHex}|${electionId}|${ballotCommitment}|${t1Hex}|${t2Hex}`;
    const cInt = BigInt('0x' + (await this.sha256(bindingPreimage))) % MODP_Q;
    const rInt = (w + cInt * sk) % MODP_Q;

    return {
      commitment_id: pkHex,
      nullifier: nullifier,
      nf_point: nfPointHex,
      election_id: electionId,
      ballot_commitment: ballotCommitment,
      challenge: cInt.toString(16),
      response: rInt.toString(16),
      t1: t1Hex,
      t2: t2Hex,
    };
  }
}
