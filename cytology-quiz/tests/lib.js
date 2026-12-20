// Shared helpers for the tests: load cases.js and unscramble the answer halves exactly as the page does.
const fs = require('fs'), vm = require('vm');
function loadCases(file) {
  const w = {}; vm.runInNewContext(fs.readFileSync(file, 'utf8'), { window: w });
  return w;
}
function unseal(c) {
  if (c.o) return c.o;
  const raw = Buffer.from(c.z, 'base64'), n = raw.length, out = Buffer.alloc(n);
  let x = 2166136261;
  for (const b of Buffer.from(c.id, 'utf8')) x = Math.imul(x ^ b, 16777619) >>> 0;
  x = x || 0x9E3779B9;
  for (let i = 0; i < n; i += 4) {
    x ^= x << 13; x ^= x >>> 17; x ^= x << 5; x >>>= 0;
    for (let k = 0; k < 4 && i + k < n; k++) out[i + k] = raw[i + k] ^ (x >>> 8 * k & 255);
  }
  return JSON.parse(out.toString('utf8'));
}
module.exports = { loadCases, unseal };
