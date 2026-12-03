import { performance } from "node:perf_hooks";
import { ClientCrypto } from "../src/services/crypto.ts";

const [iterations, warmup] = process.argv.slice(2).map(Number);
const samples = [];
const proofs = [];
const warmupProofs = [];
for (let i = 0; i < warmup + iterations; i++) {
  const secret = ClientCrypto.generateRandomHex(32);
  const start = performance.now();
  const proof = await ClientCrypto.generateBindingProof(secret, "binding-timing", "timing-context");
  if (i >= warmup) {
    samples.push(performance.now() - start);
    proofs.push(proof);
  } else {
    warmupProofs.push(proof);
  }
}
console.log(JSON.stringify({ runtime: process.version, samples, proofs, warmupProofs }));
