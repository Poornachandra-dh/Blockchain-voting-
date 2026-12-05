import { readFileSync } from "node:fs";
import { performance } from "node:perf_hooks";
import { ClientCrypto } from "../src/services/crypto.ts";

const [iterations, warmup] = process.argv.slice(2).map(Number);
const { electionId, modulus, vector } = JSON.parse(readFileSync(0, "utf8"));
const samples = [];
const proofs = [];
const warmupProofs = [];
for (let i = 0; i < warmup + iterations; i++) {
  const secret = ClientCrypto.generateRandomHex(32);
  const start = performance.now();
  const commitment = await ClientCrypto.ballotCommitment(electionId, modulus, vector);
  const proof = await ClientCrypto.generateBindingProof(secret, electionId, commitment);
  if (i >= warmup) {
    samples.push(performance.now() - start);
    proofs.push(proof);
  } else {
    warmupProofs.push(proof);
  }
}
console.log(JSON.stringify({ runtime: process.version, samples, proofs, warmupProofs }));
