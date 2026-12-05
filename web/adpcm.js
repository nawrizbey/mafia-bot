// IMA ADPCM (4 bit) — jonli ovoz kadri uchun (02.12.2026, Nauka: «kecha turnirda birovlarning ovozlari bo'linib-bo'linib keldi»).
// Avvalgi mu-law (16 kHz, 8 bit) = 128 kbit/s har gapiruvchiga — sekin internetda tiqilib, kadrlar tashlab yuborilardi.
// 16 kHz ADPCM = 64 kbit/s (sifati deyarli o'sha), 8 kHz ADPCM = 32 kbit/s (sekin internet uchun, telefon sifati).
// Kadr: [bashorat lo][bashorat hi][qadam indeksi][4 bitli namunalar: avval kichik yarim bayt]. Har kadr o'z holatini olib yuradi —
// bitta kadr yo'qolsa ham keyingisi to'g'ri ochiladi. Serverdagi juft — voicecheck.adpcm_dec (bir xil jadval).
const ADPCM = (() => {
  const STEP = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143,
    157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707,
    1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767];
  const IDX = [-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8];
  // st — kodlovchi holati ({p, i}), kadrdan kadrga o'tadi; pcm — Float32 (-1…1); n — namunalar soni (juft). Natija: Uint8Array(3 + n/2)
  function enc(pcm, st, n = pcm.length) {
    const out = new Uint8Array(3 + (n >> 1));
    let p = st.p, i = st.i;
    out[0] = p & 255; out[1] = (p >> 8) & 255; out[2] = i;
    for (let k = 0; k < n; k++) {
      const x = Math.max(-32768, Math.min(32767, Math.round(pcm[k] * 32767)));
      let d = x - p, nib = 0;
      if (d < 0) { nib = 8; d = -d; }
      const s = STEP[i];
      let diff = s >> 3;
      if (d >= s) { nib |= 4; d -= s; diff += s; }
      if (d >= s >> 1) { nib |= 2; d -= s >> 1; diff += s >> 1; }
      if (d >= s >> 2) { nib |= 1; diff += s >> 2; }
      p = (nib & 8) ? p - diff : p + diff;
      if (p > 32767) p = 32767; else if (p < -32768) p = -32768;
      i += IDX[nib]; if (i < 0) i = 0; else if (i > 88) i = 88;
      if (k & 1) out[3 + (k >> 1)] |= nib << 4; else out[3 + (k >> 1)] = nib;
    }
    st.p = p; st.i = i;
    return out;
  }
  // b — Uint8Array (kadr sarlavhasi bilan), o — boshlanish joyi. Natija: Float32Array (-1…1)
  function dec(b, o = 0) {
    let p = (b[o] | (b[o + 1] << 8)); if (p > 32767) p -= 65536;
    let i = Math.min(88, b[o + 2]);
    const n = (b.length - o - 3) * 2, out = new Float32Array(n);
    for (let k = 0; k < n; k++) {
      const byte = b[o + 3 + (k >> 1)], nib = (k & 1) ? byte >> 4 : byte & 15, s = STEP[i];
      let diff = s >> 3;
      if (nib & 4) diff += s;
      if (nib & 2) diff += s >> 1;
      if (nib & 1) diff += s >> 2;
      p = (nib & 8) ? p - diff : p + diff;
      if (p > 32767) p = 32767; else if (p < -32768) p = -32768;
      i += IDX[nib]; if (i < 0) i = 0; else if (i > 88) i = 88;
      out[k] = p / 32768;
    }
    return out;
  }
  return {enc, dec};
})();
if (typeof module !== 'undefined') module.exports = ADPCM;
