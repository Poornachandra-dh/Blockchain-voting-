import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ClientCrypto } from '../src/services/crypto.ts';

test('ballot commitment matches the Python and Go transcript', async () => {
  const vector = [{ ciphertext: '123', exponent: 0 }, { ciphertext: '456', exponent: 0 }];
  const digest = await ClientCrypto.ballotCommitment('é|1', '77', vector);
  assert.equal(digest, '5b26918a7601c3c2499bf149f11f2b9662de7bccb4c097d778dcd1b556a2083a');
  assert.notEqual(await ClientCrypto.ballotCommitment('é|1', '77', [...vector].reverse()), digest);
});
