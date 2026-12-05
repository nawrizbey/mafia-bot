/* Mafia Mini App — mijoz qismi. Holat serverdan to'liq "state" bo'lib keladi, bu yerda faqat chiziladi. */
(() => {
'use strict';
const tg = (window.Telegram && Telegram.WebApp && Telegram.WebApp.initData) ? Telegram.WebApp : null;
// Mikrofon ruxsati (03.12.2026, Nauka skrinshotlari): Telegram iOS (WebKit bug 215884) ham, Telegram Android ham (DrKLO/Telegram PR #1947 —
// har getUserMedia ga o'z oynasi) mikrofon qayta ochilganda ruxsatni QAYTA so'raydi. Shuning uchun ruxsat olingach mikrofon yopilmaydi:
// gapirilmaganda faqat o'chiriladi (track.enabled); ilova 1 daqiqadan ko'p orqa fonda qolsa yoki 10 daqiqa ishlatilmasa — telefonga qaytadi.
const MIC_IDLE = 10 * 60000, MIC_HIDDEN = 60000;
const $ = s => document.querySelector(s);
const E = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
// Bezakli harflar bilan yozilgan ismlar (𝓝𝓪𝓿𝓻𝓾𝔃 — Unicode'ning «matematik harflar» bloki) shrifti yo'q qurilmalarda to'rtburchak bo'lib
// ko'rinadi. Qurilma ularni chiza olmasa — serverdan kelgan satrlarda oddiy harfga o'giriladi (NFKC: 𝓝 → N); chiza olsa — tegilmaydi.
// Apple belgisi (U+F8FF, «shaxsiy foydalanish» sohasi) faqat Apple qurilmalarida bor — boshqalarida olib tashlanadi.
const FANCY = {apple: /iPhone|iPad|iPod|Macintosh/.test(navigator.userAgent), ok: new Map(), cx: null, none: -1, pix: null, blank: null};
try {                                        // yo'q belgilar bir xil «bo'sh katak» bilan chiziladi — eni ham, rasmi ham bir xil
  const cv = document.createElement('canvas'); cv.width = cv.height = 48;
  const cx = cv.getContext('2d', {willReadFrequently: true});
  cx.font = '32px system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';
  FANCY.none = cx.measureText('\u{1D455}').width;      // blokdagi band qilinmagan o'rin — hech bir shriftda yo'q
  FANCY.cx = cx;
  const pix = ch => { cx.clearRect(0, 0, 48, 48); cx.fillText(ch, 4, 36); return cx.getImageData(0, 0, 48, 48).data; };
  const same = (a, b) => { for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false; return true; };
  const blank = pix('\u{1D455}').slice();
  if (same(blank, pix('\u{1D49D}'))) { FANCY.blank = blank; FANCY.pix = ch => !same(blank, pix(ch)); }      // bo'sh katak hamma belgi uchun bir xil chizilsa — rasm bo'yicha ham solishtirsa bo'ladi
} catch (e) {}
const RE_MATH = /[\u{1D400}-\u{1D7FF}]/gu, RE_PUA = /[-]/g;
// Har bir harf alohida tekshiriladi: ba'zi telefonlarda blokning bir qismi bor, bir qismi yo'q (masalan nuqtasiz 𝚤 — U+1D6A4).
// Eni bo'sh katak eni bilan bir xil chiqsa — rasmi ham solishtiriladi (bor harfning eni tasodifan teng kelishi mumkin).
// Satrdagi birorta harf chizilmasa — butun satr oddiy harfga o'giriladi (yarmi bezakli, yarmi oddiy bo'lib qolmasin).
function hasGlyph(ch) {
  let v = FANCY.ok.get(ch);
  if (v === undefined) {
    v = !FANCY.cx || FANCY.cx.measureText(ch).width !== FANCY.none;
    if (!v && FANCY.pix) try { v = FANCY.pix(ch); } catch (e) {}
    FANCY.ok.set(ch, v);
  }
  return v;
}
function plainStr(s) {
  if (s.indexOf('\uD835') >= 0) { const m = s.match(RE_MATH); if (m && !m.every(hasGlyph)) s = s.replace(RE_MATH, ch => ch.normalize('NFKC')); }
  return FANCY.apple ? s : s.replace(RE_PUA, '');
}
function deFancy(o) {                         // xabar ichidagi hamma satrlar (ismlar holatda, chatda, ro'yxatlarda va tayyor jumlalarda keladi)
  if (typeof o === 'string') return plainStr(o);
  if (Array.isArray(o)) { for (let i = 0; i < o.length; i++) if (typeof o[i] === 'string' || (o[i] && typeof o[i] === 'object')) o[i] = deFancy(o[i]); return o; }
  if (o && typeof o === 'object') for (const k in o) { const v = o[k]; if (typeof v === 'string' || (v && typeof v === 'object')) o[k] = deFancy(v); }
  return o;
}
const app = $('#app'), scene = $('#scene'), seatsEl = $('#seats'), linesEl = $('#lines'), tableEl = $('#table'),
  centerEl = $('#center'), ringEl = $('#ring'), promptEl = $('#prompt'), logEl = $('#log'), inp = $('#inp'), sayEl = $('#say'),
  bMic = $('#bMic'), homeEl = $('#home'), cardEl = $('#card'), sheetEl = $('#sheet'), newsEl = $('#news'),
  toastEl = $('#toast'), connEl = $('#conn'), castEl = $('#cast'), castTipEl = $('#castTip');
const qs = new URLSearchParams(location.search);
const RING = 2 * Math.PI * 33;
const ICON = {lobby: '🪑', roles: '🎭', night: '🌙', day: '☀️', vote: '🗳', defense: '⚖️', verdict: '⚖️', hunter: '🎯', over: '🏆'};

let TX = null, ME = null, PROFILE = null, SHOP = null, S = null, ws = null, VER = '', INVITE = '';
// Jańa jıl — bayram mavsumi (season.py): server aytmaguncha (welcome.ny) telefon sanasi bo'yicha taxmin; sozlamalarda o'chiriladi (mafia_ny=0)
let NYI = null, nySkew = 0, nyOff = false;
try { nyOff = localStorage.getItem('mafia_ny') === '0'; } catch (e) {}
const nyGuess = (() => { const d = new Date(), m = d.getMonth(); return m === 11 || (m === 0 && d.getDate() <= 14); })();
const NYON = () => !nyOff && (NYI ? !!NYI.on : nyGuess);
const nyNow = () => Date.now() + nySkew;          // server vaqti (ms) — telefon soati noto'g'ri bo'lsa ham sanoq to'g'ri
// Zaif telefon (01.12.2026, Nauka «Ауа»): bezaklar yengillashadi — bitta qor qatlami, shimol yog'dusi yo'q, chiroqlar va nurlar harakatsiz.
// Belgisi: Telegram Android brauzer qatoridagi qurilma sinfi «LOW», yoki xotira ≤ 2 GB, yoki Android'da ≤ 4 yadro; ?lite=1/0 — sinov uchun.
const LITE = (() => {
  if (qs.get('lite')) return qs.get('lite') === '1' ? 'test' : '';
  const ua = navigator.userAgent || '', m = /Telegram-Android\/[^(]*\([^)]*;\s*(LOW|AVERAGE|HIGH)\)/i.exec(ua);
  if (m) return m[1].toUpperCase() === 'LOW' ? 'tg-low' : '';
  if (navigator.deviceMemory && navigator.deviceMemory <= 2) return 'mem' + navigator.deviceMemory;
  if (/Android/i.test(ua) && navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4) return 'cpu' + navigator.hardwareConcurrency;
  return '';
})();
let liteSaid = false;
let wardTab = 'hat', wardFlt = 'all', tryLook = null, pending = null;      // garderob: ochiq bo'lim, kiyib ko'rilayotgan ko'rinish, sotib olinayotgan buyum
let comMode = 'check';                            // komissar tunda: tekshirish yoki otish
let sel = 0, endAt = 0, etaAt = 0, lwAt = 0, retry = 0, fatal = false, sheetKind = '', lastBeep = 0;
const startParam = (tg && tg.initDataUnsafe && tg.initDataUnsafe.start_param) || '';
const REF = +((/^ref(\d+)$/.exec(startParam) || [])[1] || qs.get('ref') || 0);        // do'st havolasi orqali kelgan bo'lsa — kim chaqirgani
const SRC = ((/^s_([a-z0-9_]{1,24})$/i.exec(startParam) || [])[1] || qs.get('src') || '').toLowerCase();   // reklama havolasi (?startapp=s_<belgi>): qaysi manbadan kelgani
let wantRoom = ((REF || SRC ? '' : startParam) || qs.get('room') || '').replace(/[^a-z0-9]/gi, '').toUpperCase();
let DV = null;                                        // ochilgan rayon sahifasi (serverdan)
let wantTour = wantRoom === 'TOUR', TOURV = null;       // botdagi «Turnirdi ashıw» tugmasidan kelgan; turnir holati (serverdan)
if (wantTour) wantRoom = '';
let tab = 'play', topKind = 'week', TOP = null, FRIENDS = null, inviteAfter = 0, REFLINK = '';
let GATE = null;                               // stolga o'tirish sharti bajarilmagan: {need: 'district' | 'group', name, invite} (serverdan)
let TABLES = null, tblWant = false;           // «Boshqa stolga o'tish» ro'yxati (stolda turganda yangilanib turadi)
let LOBBY = null, lobbyAt = 0, QUICK = [20, 8, 30, 60, 4, 30], ONE = false, PRIV = true, ADMIN = false, MOD = false, PRIME_ON = false, PV = null;
let RTT = 0, pingAt = 0, VQ = 'hi';             // ping (ms, silliqlangan); stol ovoz sifati: 'hi' — 16 kHz, 'lo' — 8 kHz (server: kimningdir interneti sekin)   // ONE — butun ilovada bitta umumiy stol       // yig'ilayotgan stol holati (bosh sahifa), qabul qilingan vaqti; [qo'shiladigan soniya, to'liq stol]
let wantTasks = qs.get('tk') === '1';   // botdagi bio xabari tugmasidan: «Topshiriqlar» oynasi o'zi ochiladi
let wantSurvey = !!qs.get('sv') || /^sorawnama/.test(SRC);   // botdagi «Sorawnama» tugmasidan (?sv=1) yoki guruhdagi xabardan (?startapp=s_sorawnama — manba sifatida ham sanaladi) kelgan: so'rovnoma o'zi ochiladi
let panelAsked = false;                              // /panel tugmasi (?panel=1) bilan ochilgan bo'lsa, panel bir marta o'zi ochiladi
let back = '';                                        // server yangilangach sahifa qayta yuklandi — o'tirgan stoliga qaytamiz (kodi saqlanadi)
try { back = sessionStorage.getItem('mafia_back') || ''; sessionStorage.removeItem('mafia_back'); } catch (e) {}
if (/^[A-Z0-9]{3,8}$/.test(back)) wantRoom = back;
let wantQuick = !!qs.get('quick') || back === '1';            // botdagi «stol yig'ilyapti» xabaridan kelgan — darhol stolga o'tiradi
const MUTED = new Set();                              // ovozi shu qurilmada o'chirilgan o'yinchilar
try { JSON.parse(localStorage.getItem('mafia_muted') || '[]').forEach(x => MUTED.add(+x)); } catch (e) {}
function setMuted(id, on) {
  if (on) MUTED.add(id); else MUTED.delete(id);
  try { localStorage.setItem('mafia_muted', JSON.stringify([...MUTED].slice(-200))); } catch (e) {}
}
const seatEls = new Map(), pos = new Map();

// ------------------------------------------------------------ yordamchilar
const t = (k, p) => ((TX && TX.T[k]) || k).replace(/\{(\w+)\}/g, (_, x) => (p && p[x] != null) ? p[x] : '');
const roleName = r => (TX.roles[r] ? TX.icons[r] + ' ' + TX.roles[r][0] : r);
const fmt = (key, p) => { const q = Object.assign({}, p); if (q.role) q.role = roleName(q.role); if (q.res) q.res = t('res_' + q.res); return t(key, q); };
const send = o => { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); };
// Telefondagi xatolar serverga yuboriladi (sessiyada ko'pi bilan 5 ta) — aks holda qotib qolgan ekran sababini bilib bo'lmaydi
let diagN = 0;
function diag(k, m) { if (diagN++ < 5) { try { send({t: 'diag', k, m: String(m).slice(0, 300)}); } catch (e) {} } }
let lastT = '';                                // oxirgi kelgan xabar turi — xato qaysi paytda chiqqanini bilish uchun
let lastTap = '', lastTapAt = 0;                // oxirgi bosilgan narsa — «Script error» kabi izsiz xatolar nimadan keyin chiqqanini bilish uchun
const T0 = Date.now();
document.addEventListener('click', e => {
  const x = e.target && e.target.closest ? (e.target.closest('[id],button,[class]') || e.target) : null;
  if (x) { lastTap = (x.id ? '#' + x.id : (x.tagName || '').toLowerCase() + (x.className && x.className.split ? '.' + x.className.split(' ')[0] : '')).slice(0, 30); lastTapAt = Date.now(); }
}, true);
const diagCtx = () => ' | ' + (S ? S.phase : 'home') + '/' + lastT + (tg ? ' tg' + tg.version + ' ' + tg.platform : '')
  + ' t' + Math.round((Date.now() - T0) / 1000) + (document.hidden ? ' hid' : '') + (lastTap ? ' tap ' + lastTap + ' -' + Math.round((Date.now() - lastTapAt) / 1000) + 's' : '');
window.addEventListener('error', e => diag('js', (e.message || '') + ' @' + String(e.filename || '').split('/').pop() + ':' + (e.lineno || 0)
  + (e.error && e.error.stack ? ' ' + String(e.error.stack).split('\n').slice(1, 3).join(' ').replace(/https?:\/\/[^/]+\//g, '').slice(0, 120) : '') + diagCtx()));
window.addEventListener('unhandledrejection', e => diag('promise', ((e.reason && (e.reason.message || e.reason)) || '') + diagCtx()));
const color = id => `hsl(${(Math.abs(id) * 47) % 360} 58% 42%)`;
const byId = id => S && S.players.find(p => p.id === id);
const numOf = p => (p && p.no ? '№' + p.no + ' ' : '');            // stoldagi raqam (1…16): bir xil ismli o'yinchilar adashtirilmasin
const money = n => (n >= 10000 ? String(n).replace(/\B(?=(\d{3})+$)/g, ' ') : String(n));    // 20000 → «20 000» (narxlar)
const nameOf = id => { const p = byId(id); return p ? numOf(p) + p.name : ''; };
const isEvil = r => !!r && TX.evil.includes(r);
function hap(k) {
  if (!tg || !tg.HapticFeedback) return;
  try { ({ok: 'success', err: 'error', warn: 'warning'})[k] ? tg.HapticFeedback.notificationOccurred(({ok: 'success', err: 'error', warn: 'warning'})[k]) : tg.HapticFeedback.impactOccurred(k); } catch (e) {}
}
function toast(text, ms) {
  const d = E('div', null, text);
  toastEl.append(d);
  while (toastEl.children.length > 3) toastEl.firstChild.remove();
  setTimeout(() => d.remove(), ms || 2600);
}
function confirmBox(text, cb) {
  if (tg && tg.showConfirm) { try { tg.showConfirm(text, cb); return; } catch (e) {} }
  cb(window.confirm(text));
}
function avatar(p) {                         // o'yinchi personaji (stulda); qo'llab-quvvatlovchi darajasi — hoshiya rangi
  const fr = p.look && p.look.frame && p.look.frame !== 'none' ? ' fr-' + p.look.frame : '';
  const a = E('div', 'ava' + (p.tier ? ' tier' + p.tier : '') + fr);
  a.innerHTML = Char.svg(p.look);
  return a;
}
const eloTag = e => E('span', 'tag elo ' + (e.color || ''), e.v == null ? t('elo_cal', {n: e.n, c: e.cal}) : t('elo_tag', {v: e.v}));   // Elo belgisi (rangi — darajasi)
const LV_TIERS = [[1, '#cd7f32'], [10, '#cbd5e1'], [25, '#f5c451'], [50, '#7dd3fc']];      // daraja halqasi: bronza, kumush, oltin, olmos
const lvColor = lv => LV_TIERS.filter(([a]) => lv >= a).pop()[1];
const lvPct = lv => { const i = LV_TIERS.findIndex(([a]) => a > lv); if (i < 0) return 100; const lo = LV_TIERS[i - 1][0], hi = LV_TIERS[i][0]; return Math.round(12 + 88 * (lv - lo) / (hi - lo)); };
const pn = p => (p.pro ? '✦ ' : '') + p.name;        // Prime — ✦ belgisi bilan, ismi oltin (.prime)
const nameEl = (tag, cls, p, pre) => E(tag, ((cls || '') + (p.pro ? ' prime' : '')).trim(), (pre || '') + pn(p));

// ------------------------------------------------------------ ovoz: effektlar va jonli suhbat
const Voice = (() => {
  let ctx = null, out = null, stream = null, micOn = false, allowed = false, soundOn = true, hang = 0, rxN = 0;
  const hooks = {unlock: null, speech: null, mic: null, reset: null};
  let stallT = 0, stallAt = -1, stalled = false, micLost = false;     // ovoz to'xtab qolganini aniqlash (qo'ng'iroq, boshqa ilova ovozi)
  let cap = null, micGen = 0, opening = null;               // mikrofon tugunlari (src, node, mute) va ochish navbati (ochilayotganda yopilsa — eskisi tashlanadi)
  const next = {}, talkT = {}, tgt = {}, calm = {};   // tgt — har gapiruvchi uchun bufer (s), calm — oxirgi uzilish vaqti
  const est16 = {p: 0, i: 0}, est8 = {p: 0, i: 0};       // ADPCM kodlovchi holati (16 kHz va 8 kHz)
  let ptt = false;                          // 🎙 bosib turilibdi: hamma kadr ketadi (jimlik aniqlagichi past ovozni kesib qo'ymasin)
  const DEC = new Float32Array(256);
  for (let b = 0; b < 256; b++) { const v = (Math.pow(256, (b & 127) / 127) - 1) / 255; DEC[b] = (b & 128) ? -v : v; }
  const LN = Math.log(256);
  const enc = x => { const n = x < 0; x = Math.min(1, n ? -x : x); return (n ? 128 : 0) | Math.round(Math.log1p(255 * x) / LN * 127); };

  function make() {
    ctx = new (window.AudioContext || window.webkitAudioContext)(); out = ctx.createGain(); out.gain.value = soundOn ? 1 : 0; out.connect(ctx.destination);
    stallAt = -1; stalled = false;
    ctx.onstatechange = () => {              // tizim ovozni to'xtatdi (qo'ng'iroq) yoki qaytardi
      if (!ctx) return;
      if (ctx.state === 'running') { if (hooks.unlock) hooks.unlock(); }
      else if (ctx.state !== 'closed' && !document.hidden) wake();
    };
  }
  function rebuild() {                      // ovoz qurilmasi javob bermay qoldi: yangisini ochamiz (musiqa, mikrofon qayta ulanadi)
    const old = ctx;
    try { if (stream) stream.getTracks().forEach(x => x.stop()); } catch (e) {}
    micLost = micLost || micOn; stream = null; cap = null; micGen++;
    for (const k in next) delete next[k];
    try { make(); } catch (e) { ctx = old; return; }
    try { if (old && old.state !== 'closed') old.close(); } catch (e) {}
    if (hooks.reset) hooks.reset();
    diag('audio', 'rebuild');
  }
  function wake() {                         // qo'ng'iroqdan yoki boshqa ilovadan qaytganda: to'xtab qolgan ovozni davom ettirishga urinadi
    if (!ctx || ctx.state === 'running' || ctx.state === 'closed') return;
    try { Promise.resolve(ctx.resume()).catch(() => {}); } catch (e) {}
  }
  function unlock() {                       // har bosishda: ovoz ochiladi; to'xtab qolgan bo'lsa — davom ettiriladi yoki yangidan ochiladi
    try {
      if (!ctx) make();
      else if (ctx.state === 'closed' || stalled) rebuild();
      if (ctx.state !== 'running') {         // 'suspended' yoki iPhone'dagi 'interrupted' (qo'ng'iroqdan keyin)
        const c0 = ctx;
        Promise.resolve(ctx.resume()).then(() => hooks.unlock && hooks.unlock(), () => {});
        setTimeout(() => { if (ctx === c0 && ctx.state !== 'running') stalled = true; }, 900);    // davom etmadi — keyingi bosishda yangidan ochiladi
      } else if (hooks.unlock) hooks.unlock();
      if (micLost && micOn && ctx.state === 'running') { micLost = false; openMic().then(ui, () => { micOn = false; ui(); }); }
    } catch (e) {}
  }
  clearInterval(stallT);
  stallT = setInterval(() => {              // «running» deb turib, vaqti yurmayotgan ovoz qurilmasi (Android'da qo'ng'iroqdan keyin uchraydi)
    if (!ctx || ctx.state !== 'running' || document.hidden) { stallAt = -1; return; }
    if (stallAt >= 0 && ctx.currentTime === stallAt) stalled = true;
    stallAt = ctx.currentTime;
  }, 2500);
  document.addEventListener('visibilitychange', () => {
    clearTimeout(hidT);
    if (!document.hidden) { stallAt = -1; wake(); }
    else hidT = setTimeout(() => { if (document.hidden && !micOn && (stream || cap)) closeMic(); }, MIC_HIDDEN);   // ilova yopildi/orqa fonda
  });
  window.addEventListener('pageshow', wake);
  window.addEventListener('focus', wake);
  function tone(freq, dur, type, vol, when, slide) {
    if (!ctx || !soundOn || ctx.state !== 'running') return;
    const o = ctx.createOscillator(), g = ctx.createGain(), t0 = ctx.currentTime + (when || 0);
    o.type = type || 'sine'; o.frequency.setValueAtTime(freq, t0);
    if (slide) o.frequency.exponentialRampToValueAtTime(slide, t0 + dur);
    g.gain.setValueAtTime(0.0001, t0); g.gain.exponentialRampToValueAtTime(vol || 0.2, t0 + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    o.connect(g); g.connect(out); o.start(t0); o.stop(t0 + dur + 0.05);
  }
  function noise(dur, vol) {
    if (!ctx || !soundOn || ctx.state !== 'running') return;
    const n = Math.floor(ctx.sampleRate * dur), b = ctx.createBuffer(1, n, ctx.sampleRate), d = b.getChannelData(0);
    for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / n, 2.5);
    const s = ctx.createBufferSource(), g = ctx.createGain(); g.gain.value = vol; s.buffer = b; s.connect(g); g.connect(out); s.start();
  }
  const sfx = {
    night() { tone(98, 2.6, 'sine', 0.3); tone(147, 2.6, 'sine', 0.12, 0.05); tone(196, 2.2, 'triangle', 0.05, 0.1); },
    morning() { tone(523, 0.5, 'triangle', 0.16); tone(659, 0.6, 'triangle', 0.16, 0.17); tone(784, 1.0, 'triangle', 0.16, 0.34); },
    death() { noise(0.35, 0.5); tone(110, 0.7, 'sine', 0.5, 0, 38); },
    tick() { tone(990, 0.06, 'square', 0.05); },
    card() { noise(0.12, 0.12); tone(440, 0.25, 'triangle', 0.1, 0.1, 880); },
    vote() { tone(330, 0.12, 'square', 0.06); tone(440, 0.18, 'square', 0.06, 0.12); },
    gavel() { noise(0.1, 0.45); tone(180, 0.2, 'sine', 0.4, 0, 70); },
    win() { [523, 659, 784, 1047].forEach((f, i) => tone(f, 0.5, 'triangle', 0.15, i * 0.14)); },
    turn() { tone(660, 0.14, 'sine', 0.14); tone(880, 0.22, 'sine', 0.14, 0.13); },
    bday() {                                // «Happy Birthday» kuyi (≈10 s): harf — nota, son — cho'zimi
      const N = {G: 392, A: 440, B: 493.88, C: 523.25, D: 587.33, E: 659.25, F: 698.46, H: 783.99};
      let w = 0.1;
      'G.75 G.25 A1 G1 C1 B2 G.75 G.25 A1 G1 D1 C2 G.75 G.25 H1 E1 C1 B1 A2 F.75 F.25 E1 C1 D1 C2'.split(' ').forEach(x => {
        const d = +x.slice(1) * 0.4;
        tone(N[x[0]], d * 0.95, 'triangle', 0.17, w); tone(N[x[0]] * 2, d * 0.5, 'sine', 0.035, w); w += d;
      });
    },
    puff() { noise(0.45, 0.22); },
    idea() { tone(880, 0.1, 'sine', 0.12); tone(1318.5, 0.7, 'triangle', 0.17, 0.09); tone(1760, 0.9, 'sine', 0.07, 0.18); tone(2637, 0.6, 'sine', 0.03, 0.3); },   // «ding!» — chiroq yondi
    pop(i) { tone(587.33 * Math.pow(2, (i % 8) / 12 * 1.5), 0.13, 'triangle', 0.1); },      // rol belgisi uchib chiqdi (har biri biroz balandroq)
    jingle() {                              // «Jingle Bells» naqarati (≈2.6 s): qo'ng'iroqcha tembri — bayram sovg'asi, yarim tun
      const N = {C: 1046.5, D: 1174.66, E: 1318.51, G: 1567.98};
      let w = 0.05;
      'E.5 E.5 E1 E.5 E.5 E1 E.5 G.5 C.75 D.25 E2'.split(' ').forEach(x => {
        const d = +x.slice(1) * 0.2;
        tone(N[x[0]], Math.max(0.35, d * 1.8), 'sine', 0.13, w); tone(N[x[0]] * 2.76, 0.18, 'sine', 0.025, w); tone(N[x[0]] / 2, d * 0.9, 'triangle', 0.05, w); w += d;
      });
    },
  };

  function talk(id) {                       // gapirayotgan o'yinchi atrofida yashil halqa
    const s = seatEls.get(id);
    if (!s) return;
    s.classList.add('talk');
    clearTimeout(talkT[id]);
    talkT[id] = setTimeout(() => s.classList.remove('talk'), 380);
  }
  function rx(buf) {                        // kelgan ovoz kadri: [tur][o'rindiq][...] — 1: mu-law 16k (eski), 2: ADPCM 16k, 3: ADPCM 8k
    const u = new Uint8Array(buf), ty = u[0];
    if ((ty !== 1 && ty !== 2 && ty !== 3) || u.length < 6) return;
    rxN++;
    const p = S && S.players[u[1]];
    if (p && MUTED.has(p.id)) return;       // bu o'yinchining ovozi o'chirilgan
    if (p) talk(p.id);
    if (hooks.speech) hooks.speech();
    if (!ctx || !soundOn || ctx.state !== 'running') return;
    let f, sr = ty === 3 ? 8000 : 16000;
    if (ty === 1) { f = new Float32Array(u.length - 2); for (let i = 0; i < f.length; i++) f[i] = DEC[u[i + 2]]; }
    else f = ADPCM.dec(u, 2);
    const n = f.length;
    let ab;
    try { ab = ctx.createBuffer(1, n, sr); ab.getChannelData(0).set(f); }
    catch (e) {                             // eski brauzer 8/16 kHz buferni qabul qilmasa — qo'lda kengaytiramiz
      const r = ctx.sampleRate / sr, m = Math.floor(n * r); ab = ctx.createBuffer(1, m, ctx.sampleRate);
      const d = ab.getChannelData(0);
      for (let i = 0; i < m; i++) { const x = i / r, a = Math.floor(x), b = Math.min(n - 1, a + 1); d[i] = f[a] + (f[b] - f[a]) * (x - a); }
    }
    // Moslashuvchan bufer (02.12.2026): kadr kechiksa (uzilish) — shu gapiruvchi uchun bufer 60 ms oshadi (ko'pi bilan 0,6 s), 10 s tinch
    // o'tsa — 20 ms kamayadi (kamida 0,12 s). Tarmoq tiqilib, kadrlar to'dasi kelsa — ortiqchasi tashlanadi, LEKIN navbat sanog'i
    // nolga tushirilmaydi (avval tushirilardi — keyingi kadrlar oldingilari ustiga tushib, ovoz aralashib, bo'linib eshitilardi).
    const now = ctx.currentTime, k = u[1], dur = n / sr;
    if (!tgt[k]) { tgt[k] = 0.16; calm[k] = now; }
    let at = next[k] || 0;
    if (at < now + 0.02) {                  // navbat bo'shab qoldi: yangi gap yoki uzilish
      if (at && now - at < 0.5) { tgt[k] = Math.min(0.6, tgt[k] + 0.06); calm[k] = now; }   // gap o'rtasida uzildi — buferni oshiramiz
      at = now + tgt[k];
    } else if (now - calm[k] > 10 && tgt[k] > 0.12) { tgt[k] = Math.max(0.12, tgt[k] - 0.02); calm[k] = now; }
    if (at - now > tgt[k] + 0.5) return;    // juda orqada qoldik (to'da keldi) — bu kadrni tashlaymiz, kechikish ortib ketmasin
    const s = ctx.createBufferSource(); s.buffer = ab; s.connect(out); s.start(at);
    next[k] = at + dur;
  }
  function onFrame(f) {                     // mikrofondan 40 ms (640 namuna, 16 kHz)
    let sum = 0;
    for (let i = 0; i < f.length; i++) sum += f[i] * f[i];
    if (Math.sqrt(sum / f.length) > 0.014) hang = 12; else if (hang > 0) hang--;
    const tx = micOn && allowed && (ptt || hang > 0) && ws && ws.readyState === 1;
    bMic.classList.toggle('tx', !!tx);
    if (!tx) return;
    // ADPCM (web/adpcm.js): odatda 16 kHz (64 kbit/s, avvalgi mu-law'dan 2 barobar yengil); sekin internetda — 8 kHz (32 kbit/s): o'zining
    // ping'i baland yoki stoldagi kimningdir internetini server «sekin» degan bo'lsa (VQ)
    let o;
    if (VQ === 'lo' || RTT > 450) {
      const h = new Float32Array(320);
      for (let i = 0; i < 320; i++) h[i] = (f[2 * i] + f[2 * i + 1]) / 2;
      const e = ADPCM.enc(h, est8); o = new Uint8Array(e.length + 1); o[0] = 3; o.set(e, 1);
    } else {
      const e = ADPCM.enc(f, est16); o = new Uint8Array(e.length + 1); o[0] = 2; o.set(e, 1);
    }
    ws.send(o);
    if (ME) talk(ME.id);
    if (hooks.speech) hooks.speech();
  }
  function closeMic() {                     // mikrofonni telefonga to'liq qaytaradi: ochiq turgan mikrofon bilan Android o'yinni «qo'ng'iroq» deb
    micGen++;                               // hisoblaydi va +/− tugmalari o'yin ovozini emas, qo'ng'iroq ovozini o'zgartiradi (Nauka 29.11.2026)
    const s = stream, c = cap; stream = null; cap = null; micLost = false;
    try { if (c) { if (c.node.port) c.node.port.onmessage = null; else c.node.onaudioprocess = null; c.src.disconnect(); c.node.disconnect(); c.mute.disconnect(); } } catch (e) {}
    try { if (s) s.getTracks().forEach(x => x.stop()); } catch (e) {}
    bMic.classList.remove('tx');
  }
  async function openMic() {
    if (!ctx) unlock();
    if (stream && stream.getAudioTracks().every(x => x.readyState === 'live')) return;
    const gen = ++micGen;
    const st = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1}});
    if (gen !== micGen) { st.getTracks().forEach(x => x.stop()); throw new Error('mic closed'); }   // ochilguncha o'chirib qo'yildi
    stream = st;
    stream.getAudioTracks().forEach(x => { x.onended = () => { if (stream && stream.getAudioTracks().includes(x)) { stream = null; micLost = micOn; } }; });   // qo'ng'iroq mikrofonni olib qo'ydi — keyingi bosishda qayta ochiladi
    const src = ctx.createMediaStreamSource(stream), mute = ctx.createGain();
    mute.gain.value = 0; mute.connect(ctx.destination);
    if (ctx.audioWorklet) {
      await ctx.audioWorklet.addModule('worklet.js?v=' + VER);
      if (gen !== micGen) { st.getTracks().forEach(x => x.stop()); throw new Error('mic closed'); }
      const node = new AudioWorkletNode(ctx, 'cap');
      node.port.onmessage = e => onFrame(e.data);
      src.connect(node); node.connect(mute); cap = {src, node, mute};
    } else {                                // eski WebView uchun zaxira yo'l
      const sp = ctx.createScriptProcessor(4096, 1, 1), step = ctx.sampleRate / 16000, buf = new Float32Array(640);
      let acc = 0, cnt = 0, p = 0, n = 0;
      sp.onaudioprocess = e => {
        const ch = e.inputBuffer.getChannelData(0);
        for (let i = 0; i < ch.length; i++) {
          acc += ch[i]; cnt++; p++;
          if (p >= step) { p -= step; buf[n++] = acc / cnt; acc = 0; cnt = 0; if (n === 640) { onFrame(buf.slice(0)); n = 0; } }
        }
      };
      src.connect(sp); sp.connect(mute); cap = {src, node: sp, mute};
    }
  }
  function ui() {
    bMic.classList.toggle('on', micOn);
    bMic.classList.toggle('lock', !allowed);
    bMic.textContent = micOn ? (allowed ? '🎙' : '🔇') : '🎙';
    if (!micOn || !allowed) bMic.classList.remove('tx');
    if (hooks.mic) hooks.mic(micOn && allowed);
  }
  async function toggle() {
    if (micOn) { micOn = false; closeMic(); ui(); toast(t('mic_off')); return; }
    if (!allowed) { toast(t('mic_locked')); hap('warn'); return; }
    try { await openMic(); micOn = true; toast(t('mic_on')); hap('ok'); }
    catch (e) { toast(t('mic_denied')); hap('err'); }
    ui();
  }
  let holdT = 0, hidT = 0;                  // ishlatilmay turgan va orqa fondagi mikrofonni telefonga qaytarish taymerlari
  function mute(on) { try { if (stream) stream.getAudioTracks().forEach(x => { x.enabled = !on; }); } catch (e) {} }   // iPhone: yopmasdan o'chirish
  async function hold(on) {                 // 🎙 bosib turish (on) / qo'yib yuborish: faqat bosib turganda (yoki qulflanganda) ovoz ketadi
    clearTimeout(holdT);
    ptt = !!on;                             // bosib turganda — hamma kadr (qulflanganda — jimlik aniqlagichi bilan: Voice.lock)
    if (!on) {
      micOn = false; ui();
      mute(true);                           // yopilsa keyingi safar ruxsat qayta so'raladi — faqat o'chiramiz
      holdT = setTimeout(() => { if (!micOn) closeMic(); }, MIC_IDLE);   // uzoq ishlatilmasa — telefonga qaytadi
      return true;
    }
    if (!allowed) { toast(t('mic_locked')); hap('warn'); return false; }
    micOn = true; ui();
    try { await openMic(); mute(false); } catch (e) { if (micOn) { micOn = false; ui(); toast(t('mic_denied')); hap('err'); } return false; }
    return micOn;
  }
  return {
    unlock, sfx, rx, toggle, talk, hold,
    lock() { ptt = false; },                // qulflandi: qo'l bo'sh, uzoq gapiradi — jim paytlarda kadr ketmaydi (internet tejaladi)
    allow(v) {
      allowed = !!v;
      if (allowed && micOn && !stream && !opening && ctx && ctx.state === 'running') {   // stoldan chiqqanda qo'yib yuborilgan mikrofon — yangi o'yinda qayta ochiladi
        const done = () => { opening = null; };
        opening = openMic().then(() => { done(); ui(); }, e => { done(); if (!(e && e.message === 'mic closed')) { micOn = false; ui(); } });
      }
      ui();
    },
    park() { mute(true); },                 // bosh sahifa: mikrofon faqat o'chiriladi (yopilsa — keyingi o'yinda ruxsat qayta so'raladi)
    get micLive() { return !!stream && stream.getAudioTracks().some(x => x.readyState === 'live'); },
    get sound() { return soundOn; },
    setSound(v) { soundOn = v; if (out) out.gain.value = v ? 1 : 0; },
    get rxN() { return rxN; }, get micOn() { return micOn; }, get ctx() { return ctx; }, get out() { return out; }, codec: {enc, DEC}, hooks,
  };
})();
const sfx = Voice.sfx;

// ------------------------------------------------------------ musiqa (fon kuylari; kimdir gapirsa pasayadi)
const Music = (() => {
  const LOOP = {lobby: 41.7391, night: 32, day: 41.7391, tension: 32, ny_lobby: 32.0, ny_night: 34.56, ny_day: 20.8696, ny_tension: 30.0};   // halqa uzunligi (s) — tools/music/make_music.py
  const VOL = {lobby: 0.4, night: 0.6, day: 0.2, tension: 0.36, win: 0.7, lose: 0.7,   // muhokamada eng past — suhbatga xalaqit bermasin
    ny_lobby: 0.4, ny_night: 0.55, ny_day: 0.2, ny_tension: 0.36, ny_win: 0.7, ny_lose: 0.7};
  const res = n => (n && NYON() && VOL['ny_' + n]) ? 'ny_' + n : n;     // bayram mavsumida — yangi yil kuylari (music/ny_*.mp3)
  const buf = {}, loading = {}, used = [];
  let on = true, want = null, cur = null, src = null, gain = null, bus = null, duckT = 0, duckUntil = 0, duckLevel = 1, mic = false;
  try { on = localStorage.getItem('mafia_music') !== '0'; } catch (e) {}

  function ready() {
    const ctx = Voice.ctx;
    if (!ctx || ctx.state !== 'running') return null;
    if (!bus) { bus = ctx.createGain(); bus.connect(Voice.out); }
    return ctx;
  }
  function load(name) {
    if (buf[name]) return Promise.resolve(buf[name]);
    if (!loading[name]) loading[name] = fetch('music/' + name + '.mp3?v=' + VER).then(r => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
      .then(ab => new Promise((ok, bad) => { const p = Voice.ctx.decodeAudioData(ab, ok, bad); if (p && p.catch) p.catch(bad); }))
      .then(b => {
        buf[name] = b; delete loading[name];
        if (LOOP[name]) { used.push(name); while (used.length > 2) { const old = used.find(n => n !== cur && n !== name); if (!old) break; used.splice(used.indexOf(old), 1); delete buf[old]; } }
        return b;
      }, e => { delete loading[name]; throw e; });
    return loading[name];
  }
  function stop(fade) {
    if (!src) return;
    const t = Voice.ctx.currentTime;
    try { gain.gain.cancelScheduledValues(t); gain.gain.setValueAtTime(gain.gain.value, t); gain.gain.linearRampToValueAtTime(0, t + fade); src.stop(t + fade + 0.05); } catch (e) {}
    src = gain = cur = null;
  }
  function play(name) {                    // fon kuyi (null — jimlik)
    want = name;
    const ctx = ready();
    if (!ctx) return;
    if (!on || !name) { stop(0.9); return; }
    const r = res(name);
    if (cur === r) return;
    load(r).then(b => {
      if (want !== name || !on || cur === r || res(want) !== r) return;
      stop(1.3);
      const t = ctx.currentTime;
      src = ctx.createBufferSource(); gain = ctx.createGain();
      src.buffer = b; src.loop = true; src.loopStart = 0.2; src.loopEnd = 0.2 + LOOP[r];
      gain.gain.setValueAtTime(0, t); gain.gain.linearRampToValueAtTime(VOL[r], t + 1.3);
      src.connect(gain); gain.connect(bus); src.start();
      cur = r;
    }, () => {});
  }
  function sting(name) {                   // qisqa kuy (g'alaba / mag'lubiyat)
    const ctx = ready();
    if (!ctx || !on) return false;
    name = res(name);
    load(name).then(b => { const s = ctx.createBufferSource(), g = ctx.createGain(); s.buffer = b; g.gain.value = VOL[name]; s.connect(g); g.connect(bus); s.start(); }, () => {});
    return true;
  }
  function apply(tc) { if (bus) bus.gain.setTargetAtTime((mic ? 0.45 : 1) * duckLevel, Voice.ctx.currentTime, tc); }
  function duck(ms, level) {               // kimdir gapirsa musiqa deyarli o'chadi (0.07), boshlovchi gapirsa pasayadi; keyin asta qaytadi
    if (!bus) return;
    const now = performance.now(), lv = level == null ? 0.07 : level;
    if (now >= duckUntil || lv < duckLevel) { duckLevel = lv; apply(0.07); }
    duckUntil = Math.max(duckUntil, now + (ms || 2500));
    clearTimeout(duckT);
    duckT = setTimeout(() => { duckLevel = 1; apply(0.8); }, duckUntil - now);
  }
  Voice.hooks.unlock = () => { if (want && cur !== res(want)) play(want); };
  Voice.hooks.reset = () => { bus = src = gain = cur = null; };          // ovoz qurilmasi yangidan ochildi — eski tugunlar yaroqsiz
  Voice.hooks.speech = () => duck();
  Voice.hooks.mic = v => { mic = v; apply(0.3); };       // o'z mikrofoningiz yoniq bo'lsa, musiqa pastroq (aks-sado kamayadi)
  return {
    play, sting, duck, refresh() { if (want) play(want); },      // bayram yoqildi/o'chdi — kuy almashadi
    get on() { return on; }, get cur() { return cur; }, get want() { return want; },
    get level() { return [gain ? +gain.gain.value.toFixed(2) : 0, bus ? +bus.gain.value.toFixed(3) : 1]; },
    setOn(v) { on = v; try { localStorage.setItem('mafia_music', v ? '1' : '0'); } catch (e) {} if (v) play(want); else stop(0.4); },
  };
})();
const TRACK = {lobby: 'lobby', roles: 'lobby', night: 'night', hunter: 'tension', day: 'day', vote: 'tension', defense: 'tension', verdict: 'tension'};

// ------------------------------------------------------------ boshlovchi ovozi: oldindan yozilgan jumlalar (voice/*.mp3) va
// jonli yasalgan bo'laklar (tts/*.mp3 — ism qatnashgan jumlalar, botlar gapi), navbat bilan
const Narrator = (() => {
  // web/voice/<nom>.mp3 va variantlari <nom>-2.mp3, <nom>-3.mp3 (tools/voice/kaa2kk.py PACK): har safar tasodifiy, ketma-ket bir xili emas
  const VARS = {start: 3, night1: 3, night2: 3, night3: 2, death1: 3, deaths: 3, nobody: 3, day: 3, vote: 3, defense: 3, verdict: 3,
    hanged: 3, spared: 3, nohang: 3, hunter: 3, win_civ: 3, win_mafia: 3, win_maniac: 2, win_jester: 2, morning: 3, ny_start: 3, ny_midnight: 1};
  const POOL = {night: ['night2', 'night3']};                        // 2-tundan boshlab: ikkala to'plamdan (night1 — faqat birinchi tun)
  const MAJOR = /^(start|ny_start|night|death|nobody|vote|verdict|win_)/;    // yangi bosqich jumlasi: navbatda kutayotgan eskilarini siqib chiqaradi
  const NYS = {start: 'ny_start'};                                   // bayram mavsumida: «Jańa jıl keshine xosh keldińiz!…»
  const said = [], last = {};
  let buf = {}, q = [], on = true, busy = false;
  try { on = localStorage.getItem('mafia_narr') !== '0'; } catch (e) {}
  const isLive = n => n.startsWith('tts/');
  const base = n => isLive(n) ? n : n.replace(/-\d+$/, '');
  function pick(name) {                      // jumla → fayl (variant); oldingi safar aytilgani qaytarilmaydi
    const all = (POOL[name] || [name]).flatMap(n => Array.from({length: VARS[n] || 1}, (_, i) => i ? n + '-' + (i + 1) : n));
    const fresh = all.length > 1 ? all.filter(f => f !== last[name]) : all;
    return (last[name] = fresh[Math.floor(Math.random() * fresh.length)]);
  }
  function load(name) {
    if (buf[name]) return Promise.resolve(buf[name]);
    if (Object.keys(buf).length > 90) buf = {};                      // xotira: uzoq o'tirgan mijozda bo'laklar to'planib qolmasin
    return fetch(isLive(name) ? name : 'voice/' + name + '.mp3?v=' + VER).then(r => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
      .then(ab => new Promise((ok, bad) => { const p = Voice.ctx.decodeAudioData(ab, ok, bad); if (p && p.catch) p.catch(bad); }))
      .then(b => (buf[name] = b));
  }
  function play(bs, names, it, done) {       // bo'laklar ketma-ket, orasida qisqa tanaffus bilan
    const ctx = Voice.ctx;
    let at = ctx.currentTime + 0.03, total = 0, fin = false;
    const end = () => { if (!fin) { fin = true; done(); } };
    bs.forEach((b, i) => {
      const s = ctx.createBufferSource();
      s.buffer = b; s.connect(Voice.out);
      if (i === bs.length - 1) s.onended = end;
      s.start(at); at += b.duration + 0.14; total += b.duration + 0.14;
      said.push(base(names[i]));
    });
    setTimeout(end, total * 1000 + 1500);
    Music.duck(total * 1000 + 350, 0.2);
    if (it.who) { const iv = setInterval(() => Voice.talk(it.who), 300); Voice.talk(it.who); setTimeout(() => clearInterval(iv), total * 1000 - 200); }
  }
  function next() {
    if (busy) return;
    const ctx = Voice.ctx;
    if (!on || !Voice.sound || !ctx || ctx.state !== 'running') { q = []; return; }
    const now = performance.now();
    let it;
    while ((it = q.shift()) && now - it.t > it.ttl) it = null;       // kechikib qolgan jumla aytilmaydi
    if (!it) return;
    busy = true;
    const done = () => { busy = false; setTimeout(next, 200); };
    Promise.all(it.parts.map(n => load(n).catch(() => null))).then(bs => {
      if (bs.every(b => b)) return play(bs, it.parts, it, done);
      if (!it.fb) return done();              // jonli bo'lak yuklanmadi — o'rniga umumiy jumla
      load(it.fb).then(b => play([b], [it.fb], it, done), done);
    });
  }
  function push(parts, major, fb, who) {
    if (major) q = [];
    q.push({parts, fb, who, t: performance.now(), ttl: major ? 9000 : who ? 4000 : 6000});
    next();
  }
  return {
    say(name) { if (NYON() && NYS[name]) name = NYS[name]; if (on && (VARS[name] || POOL[name])) push([pick(name)], MAJOR.test(name)); },
    seq(parts, fb, major) {                    // ism bo'lagi tayyor bo'lmasa (null) — umumiy jumla (fb)
      if (!on) return;
      if (parts.some(p => !p)) { if (fb) this.say(fb); return; }
      push(parts.map(p => isLive(p) ? p : pick(p)), !!major, fb && pick(fb));
    },
    voice(who, f) { if (on && q.length < 3 && !MUTED.has(who)) push(['tts/' + f], false, null, who); },   // bot gapi
    clear() { q = []; },
    get on() { return on; }, get said() { return said; }, get state() { return {q: q.map(x => x.parts.join('+')), busy}; },
    setOn(v) { on = v; q = []; try { localStorage.setItem('mafia_narr', v ? '1' : '0'); } catch (e) {} },
  };
})();

// ------------------------------------------------------------ bezak: yulduzlar, shahar, og'ish
// Shahar — Shımbay (02.12.2026, Nauka: «Shımbaydıń belgili imaratları bar, saat hám basqası — fonǵa kirgiz, qala Shımbay bolsın»).
// Suratlar bo'yicha: Wikimedia Commons «Курант в городе Чимбай», «Тас больница (Чимбай)» (1916), kknews.uz (12.03.2026) — kirish arkasi
// «SHIMBAY». Chapda Kurant (soat minorasi, soati — hozirgi Toshkent vaqti), yonida qara uylar (Shımbay — o'tov ustalari shahri),
// o'rtada Tas bolnitsa (uzun g'isht bino, tomida mo'rilar), o'ngda kirish arkasi. Oddiy uylar — oraliqlarda va pastroq.
// Hammasi harakatsiz (soat millari daqiqada bir marta buriladi) — telefon qizimaydi.
const CITY_GAPS = [[0, 33], [119, 187], [256, 327], [387, 404]];       // oddiy uylar shu oraliqlarda (qolgan joylar — Shımbay belgilari)
const KUR = [53, 9];                                       // Kurant soatining markazi
function drawCity() {                            // shahar siluэti; bayramda — tomlarda qor, chiroqlar zanjiri va katta archa
  const ny = NYON();
  let h = '', seed = 7, k = 0;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647, f = v => v.toFixed(1);
  const win = (x, y, w = 2.6, hh = 3.6) => `<rect class="w" x="${f(x)}" y="${f(y)}" width="${w}" height="${hh}" style="transition-delay:${(rnd() * 2).toFixed(2)}s"/>`;
  const roof = (x, top, w) => {                  // bayramda: tomda qor va chiroqlar
    if (!ny) return '';
    let r = `<path class="sn" d="M${f(x - 0.5)} ${f(top + 1.4)} q0 -2.4 2.2 -2.4 h${f(w - 2.8)} q2.2 0 2.2 2.4 q-1 1.6 -2.4 .5 q-1.4 1.8 -3 .4 q-1.6 1.4 -2.6 -.2 Z"/>`;
    for (let bx = x + 2.5; bx < x + w - 1.5; bx += 3.6) r += `<circle class="gl g${k++ % 4}" cx="${f(bx)}" cy="${f(top + 3.4 + Math.sin(bx) * 0.5)}" r=".85"/>`;
    return r;
  };
  for (const [x0, x1] of CITY_GAPS) {            // oddiy uylar
    let x = x0;
    while (x < x1 - 5) {
      const w = Math.min(x1 - x, 12 + rnd() * 20), hh = 12 + rnd() * 30, top = 70 - hh;
      h += `<rect class="b" x="${f(x)}" y="${f(top)}" width="${f(w + 0.6)}" height="${f(hh)}"/>`;
      for (let wy = top + 5; wy < 64; wy += 8) for (let wx = x + 3; wx < x + w - 4; wx += 6) if (rnd() < 0.42) h += win(wx, wy);
      h += roof(x, top, w);
      x += w;
    }
  }
  // Kurant: past bino, chap tomonda egik «qanot», minora (uchi o'tkir, nayzali), romb naqsh, soat, soat ostida naqsh chizig'i
  const [cx, cy] = KUR;
  h += `<rect class="b" x="33" y="59" width="42" height="11"/><path class="b" d="M36 59 Q46.6 56.5 47 22 L47.6 59 Z"/>` +
    `<rect class="b" x="47" y="-2" width="12" height="72"/><path class="b" d="M47 -2 L53 -10.5 L59 -2 Z M52.6 -10 L53 -16 L53.4 -10 Z"/>` +
    `<path class="orn" d="M53 -0.2 l1.7 1.7 l-1.7 1.7 l-1.7 -1.7 Z"/><path class="ornl" d="M47.8 16.2 L53 19.2 L58.2 16.2 M53 19.2 V58"/>` +
    `<circle class="clkg" cx="${cx}" cy="${cy}" r="5"/><circle class="clk" cx="${cx}" cy="${cy}" r="3.7"/>` +
    `<line class="hand hh" x1="${cx}" y1="${cy}" x2="${cx}" y2="${cy - 2}"/><line class="hand hm" x1="${cx}" y1="${cy}" x2="${cx}" y2="${cy - 3}"/>`;
  for (let wx = 61; wx < 73; wx += 4.5) h += win(wx, 62.5, 2.4, 4);
  h += roof(59, 59, 16);
  // qara uylar (o'tov): devor, gumbaz, eshik (tunda yonadi), devor tepasida bezak
  [[91, 8], [108, 6.4]].forEach(([x, r]) => {
    const wall = 70 - r * 0.55;
    h += `<path class="b" d="M${x - r} 70 V${f(wall)} Q${x - r} ${f(70 - r * 1.15)} ${x} ${f(70 - r * 1.32)} Q${x + r} ${f(70 - r * 1.15)} ${x + r} ${f(wall)} V70 Z"/>` +
      `<path class="ornl" d="M${x - r} ${f(wall)} H${x + r}"/>` + win(x - 1.2, 66, 2.4, 4);
    if (ny) h += `<path class="sn" d="M${f(x - r * 0.62)} ${f(70 - r * 1.12)} Q${x} ${f(70 - r * 1.5)} ${f(x + r * 0.62)} ${f(70 - r * 1.12)} Q${x} ${f(70 - r * 1.2)} ${f(x - r * 0.62)} ${f(70 - r * 1.12)} Z"/>`;
  });
  // Tas bolnitsa (1916): uzun past g'isht bino, tomi biroz qiya, tomida mo'rilar, baland derazalar
  h += `<path class="b" d="M188 70 V58.5 L193 53.5 H250 L255 58.5 V70 Z"/>`;
  [[196, 5.5], [207.5, 4.6], [222, 5.8], [234.5, 4.8], [246, 5.4]].forEach(([mx, mh]) => { h += `<rect class="b" x="${mx}" y="${f(54 - mh)}" width="2.4" height="${mh + 0.5}"/>`; });
  for (let wx = 191.4; wx < 252; wx += 5) h += win(wx, 60.6, 2.2, 5.4);
  h += roof(192, 53.5, 59);
  // kirish arkasi «SHIMBAY»: ikki tosh ustun va ustidagi yoy, yoyda yozuv
  h += `<path class="b" d="M329 70 V52 H337 V70 Z M377 70 V52 H385 V70 Z"/>` +
    `<path id="arcp" class="arc" d="M333 53 Q357 10 381 53"/>` +
    `<text class="arct" font-size="6.4" font-weight="900" letter-spacing=".4"><textPath href="#arcp" startOffset="50%" text-anchor="middle" dominant-baseline="middle">SHIMBAY</textPath></text>`;
  if (ny) h += roof(329, 52, 8) + roof(377, 52, 8);
  if (ny) {                                      // katta archa (shahar oldida): qavatlar, yulduz, chiroqlar
    const tx = 300, T = (y, w2) => `L${tx + w2} ${y} `;
    h += `<path class="tr" d="M${tx} 14 ${T(28, 8)}${T(28, 4.5)}${T(44, 13)}${T(44, 7.5)}${T(62, 18)}L${tx - 18} 62 ${T(44, -7.5)}${T(44, -13)}${T(28, -4.5)}${T(28, -8)}Z"/>` +
      `<rect class="tk" x="${tx - 2.5}" y="62" width="5" height="8"/><path class="st" d="M${tx} 8.5 l1.6 3.4 l3.7 .5 l-2.7 2.6 l.6 3.7 l-3.2 -1.8 l-3.2 1.8 l.6 -3.7 l-2.7 -2.6 l3.7 -.5Z"/>`;
    [[0, 22], [-3, 26], [3, 25.5], [-5, 35], [2, 37], [6, 41], [-9, 41], [-2, 46], [9, 52], [-11, 55], [4, 56], [-5, 59], [13, 60], [-15, 60.5]]
      .forEach(([dx, y], i) => { h += `<circle class="gl g${i % 4}" cx="${tx + dx}" cy="${y}" r="1.15"/>`; });
  }
  $('#city').innerHTML = h;
  cityClock();
}
function cityClock() {                           // Kurant soati: hozirgi Toshkent vaqti (server soati bilan), daqiqada bir marta
  const d = new Date(nyNow() + 5 * 3600000), m = d.getUTCMinutes(), hr = d.getUTCHours() % 12 + m / 60;
  const turn = (sel, a) => { const e = document.querySelector('#city ' + sel); if (e) e.setAttribute('transform', `rotate(${a.toFixed(1)} ${KUR[0]} ${KUR[1]})`); };
  turn('.hm', m * 6); turn('.hh', hr * 30);
}
setInterval(cityClock, 60000);
(function decor() {
  let s = [];
  for (let i = 0; i < 90; i++) s.push(`${(Math.random() * 100).toFixed(1)}vw ${(Math.random() * 30).toFixed(1)}vh 0 ${Math.random() < 0.2 ? 1 : 0}px rgba(255,255,255,${(0.4 + Math.random() * 0.6).toFixed(2)})`);
  $('#stars').style.boxShadow = s.join(',');
  drawCity();
  let raf = 0;
  window.addEventListener('deviceorientation', e => {            // telefon og'ganda sahna biroz siljiydi
    if (e.gamma == null || raf) return;
    raf = requestAnimationFrame(() => {
      raf = 0;
      app.style.setProperty('--px', Math.max(-1, Math.min(1, e.gamma / 30)).toFixed(3));
      app.style.setProperty('--py', Math.max(-1, Math.min(1, (e.beta - 50) / 30)).toFixed(3));
    });
  });
})();

// ------------------------------------------------------------ Jańa jıl — bayram mavsumi (season.py; 01.12.2026, Nauka: «oyınǵa jańa jıl
// shuqın kirgiziw kerek: hámme jerde jańa jılǵa mas kiyimler, hár túrli muzıkalar, Jingle Bells… men oylamaǵan nárselerdi de»).
// Qor (3 qatlam, faqat transform — telefonga yengil), qorli shahar, chiroqlar va archa, tunda shimol yog'dusi va Ayaz ata chanasi,
// stol atrofida chiroqlar, qalpoqsiz o'yinchiga Ayaz ata qalpog'i (char.js), bayram kuylari, yangi yilgacha sanoq, yarim tunda salyut,
// kunlik sovg'a. Hammasi .ny sinfiga bog'langan — o'chirilsa (sozlamalar) iz qolmaydi.
let nyBuilt = false;
function snowTile(size, n, r0, r1, seed) {       // qor qatlamining bitta takrorlanuvchi bo'lagi (SVG): tasodifiy, lekin har safar bir xil
  let sd = seed, h = '';
  const rnd = () => (sd = (sd * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < n; i++) {
    const r = r0 + rnd() * (r1 - r0), x = r + rnd() * (size - 2 * r), y = r + rnd() * (size - 2 * r);
    h += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r.toFixed(2)}" fill="#fff" fill-opacity="${(0.55 + rnd() * 0.45).toFixed(2)}"/>`;
  }
  return `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}">${h}</svg>`)}")`;
}
function nyBuild() {                             // bir marta: qor, shimol yog'dusi, chana, stol chiroqlari
  if (nyBuilt) return;
  nyBuilt = true;
  const sn = E('div'); sn.id = 'snow';
  [[170, 7, 1.0, 1.9, 13, 3], [230, 5, 1.7, 2.8, 10, 11], [320, 3, 2.8, 4.2, 8, 29]].forEach(([sz, n, a, b, d, sd]) => {
    const i = E('i'); i.style.cssText = `--t:${sz}px;--d:${d}s;background-image:${snowTile(sz, n, a, b, sd)};background-size:${sz}px ${sz}px`; sn.append(i);
  });
  homeEl.after(sn);                              // bosh sahifa ustida, varaqlar (sheet) va karta ostida
  const au = E('div'); au.id = 'aurora';
  const sl = E('div'); sl.id = 'sleigh';
  sl.innerHTML = '<svg viewBox="0 0 140 34"><g fill="#fef3c7"><path d="M14 21 h30 q6 0 7 -7 l1 -5 h-4 l-1 5 q-1 3 -4 3 h-24 q-3 0 -4 -4 h-4 q1 8 3 8Z"/>' +
    '<path d="M10 26 h40 q5 0 7 -4" stroke="#fef3c7" stroke-width="1.6" fill="none" stroke-linecap="round"/><circle cx="34" cy="7" r="3.2"/><path d="M29 16 q0 -7 5 -7 q5 0 5 7Z"/>' +
    '<path d="M70 15 q3 -5 10 -4 q6 -1 8 3 l3 -5 l2 1 l-2 5 l3 2 l-3 1 q-2 2 -6 1 l-1 6 h-2 l-1 -6 h-6 l-1 6 h-2 l-1 -7 q-3 -1 -1 -3Z"/>' +
    '<path d="M100 15 q3 -5 10 -4 q6 -1 8 3 l3 -5 l2 1 l-2 5 l3 2 l-3 1 q-2 2 -6 1 l-1 6 h-2 l-1 -6 h-6 l-1 6 h-2 l-1 -7 q-3 -1 -1 -3Z"/></g>' +
    '<path d="M48 14 L72 15 M80 13 L102 15" stroke="#fef3c7" stroke-width=".8"/><g fill="#fde68a"><circle cx="4" cy="20" r="1.2"/><circle cx="-4" cy="17" r=".9"/><circle cx="-12" cy="21" r=".7"/></g></svg>';
  $('#moon').after(au, sl);
  const gr = E('div'); gr.id = 'garl';
  const C = ['#ef4444', '#facc15', '#22c55e', '#3b82f6', '#ec4899'];
  for (let i = 0, n = 28; i < n; i++) {
    const a = i / n * 2 * Math.PI, b = E('i');
    b.style.cssText = `left:${(50 + 51.5 * Math.cos(a)).toFixed(2)}%;top:${(50 + 51.5 * Math.sin(a)).toFixed(2)}%;--c:${C[i % C.length]};animation-delay:${(i % 4) * 0.45}s`;
    gr.append(b);
  }
  tableEl.append(gr);
}
function nyApply(fromServer) {                   // bayram ko'rinishini yoqadi/o'chiradi (server javobi, sozlama)
  const on = NYON();
  app.classList.toggle('lite', !!LITE);
  if (on) nyBuild();
  const was = app.classList.contains('ny');
  app.classList.toggle('ny', on);
  Char.ny = on;
  if (was !== on || fromServer) drawCity();
  if (was !== on) { Music.refresh(); if (S) render(); else if (TX && ME) renderHome(); }
  if (on && !was) snowShower();
}
// Qor doim yog'sa telefon qiziydi (02.12.2026, o'lchov: bosh sahifada protsessor ishining ~85% i — qor): bosh sahifa ochilganda SNOW_MS
// yog'adi va so'nadi. Stolda qor yo'q (style.css); zaif telefonda (LITE) va «kamroq harakat» sozlamasida — umuman yo'q.
const SNOW_MS = 15000;
let snowT = 0;
function snowShower() {
  clearTimeout(snowT);
  app.classList.remove('snowend');
  const calm = LITE || (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  if (!NYON() || calm || app.dataset.phase !== 'home' || document.hidden) { app.classList.remove('snowing'); return; }
  app.classList.add('snowing');
  snowT = setTimeout(() => {
    app.classList.add('snowend');
    snowT = setTimeout(() => app.classList.remove('snowing', 'snowend'), 1700);
  }, SNOW_MS);
}
function nyLeft() { return NYI ? NYI.at * 1000 - nyNow() : 0; }
function nyCdText() {                            // «🎄 Jańa jılǵa 29 kún 06:45:12» / yarim tundan keyin — «🎆 2027-jıl qutlı bolsın!»
  const ms = nyLeft();
  if (ms <= 0) return t('ny_happy', {y: NYI.year});
  const s = Math.floor(ms / 1000), d = Math.floor(s / 86400), hms = [Math.floor(s % 86400 / 3600), Math.floor(s % 3600 / 60), s % 60].map(v => String(v).padStart(2, '0')).join(':');
  return t('ny_left', {t: (d > 0 ? t('ny_days', {d}) + ' ' : '') + hms});
}
function nyCard() {                              // bosh sahifa: sanoq, bugungi sovg'a, bayram to'plami
  const pr = PROFILE || {}, c = card('c-ny'), top = E('div', 'row'), l = E('div', 'grow'), btns = E('div', 'row nybtns');
  l.append(E('b', 'nycd', nyCdText()), E('small', null, t(nyLeft() > 0 ? 'ny_sub' : 'ny_sub2')));
  top.append(E('span', 'nytree', '🎄'), l);
  const gb = act(E('button', 'btn ' + (pr.nyg ? 'gold nygb' : 'dark'), pr.nyg ? '🎁 ' + t('ny_gift_open') : '✓ ' + t('ny_gift_got')), () => { if (PROFILE && PROFILE.nyg) { PROFILE.nyg = false; send({t: 'ny_gift'}); } });
  gb.disabled = !pr.nyg;
  btns.append(gb, act(E('button', 'btn dark'), () => { wardTab = 'ny'; wardFlt = 'all'; showWard(); }));
  btns.lastChild.textContent = '🎅 ' + t('ny_shop');
  c.append(top, btns);
  return c;
}
// Qaraqalpaq tili bayramı aksiyası (meta.AKSIYA): server kunini va vaqtlarini aytadi, mijoz server soati bilan o'zi ko'rsatadi/yashiradi
const aksOn = () => { const a = PROFILE && PROFILE.aks, n = nyNow() / 1000; return !!(a && n >= a.from && n < a.to); };
function aksLeft() {                                // «1 kún 04:12:33» / «04:12:33»
  const a = PROFILE.aks, s = Math.max(0, Math.floor(a.to - nyNow() / 1000)), d = Math.floor(s / 86400);
  return (d > 0 ? t('ny_days', {d}) + ' ' : '') + [Math.floor(s % 86400 / 3600), Math.floor(s % 3600 / 60), s % 60].map(v => String(v).padStart(2, '0')).join(':');
}
function aksCard() {
  if (!aksOn()) return null;
  const a = PROFILE.aks, c = card('c-aks'), l = E('div', 'aksl');
  [['aks_prime', {d: a.days}], ['aks_coins', {n: som(a.coins)}], ['aks_gems', {n: a.gems}], ['aks_picks', {n: a.picks}, 'w']]
    .forEach(([k2, p, w]) => l.append(E('span', w || '', t(k2, p))));
  c.append(E('span', 'aksb', t('aks_badge')), E('h3', null, t('aks_title')), l, E('div', 'aksp', t('aks_price', {s: som(a.som)})),
    E('b', 'akscd', t('aks_left', {t: aksLeft(), d: a.day || ''})));
  // 02.12.2026: kartaga o'tkazadi, chek rasmini botga yuboradi — egasi botdagi tugma bilan beradi. Karta raqami bosh sahifada
  // ko'rinmaydi — «Aksiyanı alıw» bosilgandan keyin tólem oynasida (Nauka: «акцияны алыу дегенди басқаннан кейин көринсин пластик карта»)
  if (a.card) c.append(act(E('button', 'btn gold wide aksbtn', t('aks_buy')), showAks), E('small', 'aksh', t('aks_how2', {s: som(a.som)})));
  else c.append(act(E('button', 'btn gold wide aksbtn', t('aks_buy')), aksBuy), E('small', 'aksh', t('aks_how')));
  return c;
}
function showAks() {                               // tólem oynası: narx → 1) karta raqami (nusxalash) → 2) chek botqa → 3) admin beradi
  hap('medium');
  send({t: 'aks_req'});                            // egasiga xabar (server 10 daqiqada bir marta yuboradi)
  sheet('aks', () => t('aks_buy'), box => {
    const a = PROFILE.aks || {};
    if (!a.card) return;
    const k = E('div', 'akscard'), num = a.card.replace(/(\d{4})(?=\d)/g, '$1 '), cp = () => { hap('light'); copyText(a.card); };
    const [s1 = '', s2 = '', s3 = ''] = t('aks_how2', {s: som(a.som)}).split(/\s{2,}/);
    k.append(E('small', null, t('aks_card')), act(E('button', 'btn', t('aks_copy')), cp), act(E('b', 'aksnum', num), cp));   // raqamni bosish ham nusxalaydi
    box.append(card('c-aks akspay', E('div', 'aksp', t('aks_price', {s: som(a.som)})), E('div', 'akst', s1), k, E('div', 'akst', s2),
      act(E('button', 'btn gold wide aksgo', t('aks_chek')), aksChek), E('div', 'akst dim', s3),
      E('b', 'akscd', t('aks_left', {t: aksLeft(), d: a.day || ''}))));
  });
}
function aksChek() {                               // chek rasmi — bot chatiga (bot uni egasiga «Aksiya beriw» tugmasi bilan uzatadi)
  hap('medium');
  send({t: 'aks_req'});
  const b = PROFILE.aks && PROFILE.aks.bot;
  if (b) openTg('https://t.me/' + b); else toast(t('pr_noowner'));
}
function aksBuy() {                                // Prime kabi: egasiga tayyor xabar bilan chat; egasiga bot orqali ham xabar boradi
  hap('medium');
  send({t: 'aks_req'});
  const msg = t('aks_msg', {s: som(PROFILE.aks.som), id: ME.id});
  const url = SHOP.owner ? SHOP.owner + (/^https:\/\/t\.me\/[A-Za-z0-9_]+$/.test(SHOP.owner) ? '?text=' + encodeURIComponent(msg) : '') : '';
  if (url) openLink(url); else toast(t('pr_noowner'));
}
let aksWas = null;
setInterval(() => {                                // aksiya: sanoq va 20:00 / 23:59:59 da bosh sahifa o'zi yangilanadi
  if (!PROFILE || !PROFILE.aks) return;
  const on = aksOn();
  if (aksWas !== null && on !== aksWas && !S && TX && ME) renderHome();
  aksWas = on;
  if (on) document.querySelectorAll('.akscd').forEach(el => { el.textContent = t('aks_left', {t: aksLeft(), d: PROFILE.aks.day || ''}); });
}, 1000);
function nyGiftShow(res) {                       // sovg'a qutisi ochildi: tanga yoki bayram buyumi (kiyib ko'rish tugmasi bilan)
  sfx.jingle(); hap('ok');
  const it = res && res.item ? res.item.split(':') : null;
  sheet('nygift', () => '🎁 ' + t('ny_gift'), box => {
    const w = E('div', 'nygift');
    if (it) {
      const pv = E('div', 'wprev'); pv.innerHTML = Char.svg(Object.assign({}, ME.look, {[it[0]]: it[1]}), true);
      if (it[0] === 'title') pv.append(E('span', 'wttl', t('tt_' + it[1])));
      w.append(pv, E('b', null, t('ny_gift_item')));
    } else w.append(E('div', 'nycoins', '💰 +' + ((res && res.coins) || 0)), E('b', null, t('ny_gift_coins', {n: (res && res.coins) || 0})));
    w.append(E('small', null, t('ny_gift_more')));
    box.append(w);
    if (it) wide(box, t('ny_try'), 'pri', () => { closeSheet(); wardTab = 'ny'; pick(it[0], it[1]); showWard(); });
    wide(box, t('close'), '', closeSheet);
    setTimeout(() => burst(sheetEl.querySelector('.nygift'), '❄️', 'snow', 12), 80);
  });
}
function nyFireworks() {                         // yarim tun: katta «2027», salyut va Jingle Bells (hech narsani to'smaydi)
  if (document.getElementById('nyfx')) return;
  const ov = E('div'); ov.id = 'nyfx';
  ov.append(E('div', 'nyyear', String(NYI.year)), E('div', 'nysub', t('ny_midnight')));
  app.append(ov);
  sfx.jingle(); hap('heavy'); Music.sting('win'); setTimeout(() => Narrator.say('ny_midnight'), 2600);
  let n = 0;
  const iv = setInterval(() => {
    const a = E('div', 'nyshot'); a.style.left = (8 + Math.random() * 84).toFixed(1) + '%'; a.style.top = (8 + Math.random() * 55).toFixed(1) + '%';
    ov.append(a); burst(a, ['✨', '🌟', '🎉', '❄️', '💫'][n % 5], 'salute', 12); setTimeout(() => a.remove(), 1800);
    if (++n > 60) clearInterval(iv);
  }, 380);
  setTimeout(() => { ov.classList.add('out'); setTimeout(() => ov.remove(), 1200); }, 26000);
}
setInterval(() => {                              // sanoq (bosh sahifadagi karta) va yarim tun
  if (!NYI || !NYON()) return;
  const el = homeEl.querySelector('.nycd');
  if (el) el.textContent = nyCdText();
  const left = nyLeft(), key = 'mafia_nyfx_' + NYI.year;
  if (left <= 0 && left > -20 * 60000) {
    let seen = false;
    try { seen = localStorage.getItem(key) === '1'; localStorage.setItem(key, '1'); } catch (e) {}
    if (!seen) nyFireworks();
  }
}, 1000);
nyApply();                                       // yuklash ekrani: server javobigacha telefon sanasi bo'yicha

// ------------------------------------------------------------ tarmoq
function connect() {
  const u = new URL('ws', location.href);        // sahifa yo'liga nisbatan (masalan /mafia/ws) — ilova pastki yo'lda ham ishlaydi
  u.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'; u.search = ''; u.hash = '';
  ws = new WebSocket(u.href);
  ws.binaryType = 'arraybuffer';
  ws.onopen = () => {
    const h = {t: 'hello', room: (S && S.room) || wantRoom || null};
    if (REF) h.ref = REF;
    if (SRC) h.src = SRC;
    if (tg) h.initData = tg.initData;
    if (qs.get('dev')) h.dev = {uid: +qs.get('dev'), name: qs.get('name') || ('Test' + qs.get('dev'))};   // faqat sinov serveri qabul qiladi (soxta Telegram mijozi bilan ham)
    ws.send(JSON.stringify(h));
  };
  const sock = ws;
  lastRx = performance.now();
  ws.onmessage = e => { lastRx = performance.now(); if (typeof e.data === 'string') onMsg(deFancy(JSON.parse(e.data))); else Voice.rx(e.data); };
  ws.onclose = () => {
    if (ws !== sock) return;                     // eski ulanish (kuzatuvchi uzgan) — yangisi allaqachon ochilgan
    ws = null;
    if (fatal) return;
    connEl.textContent = TX ? t('reconnecting') : '…';
    connEl.classList.remove('hide');
    setTimeout(connect, Math.min(4000, 400 + retry++ * 600));
  };
}
// Ulanish kuzatuvchisi. Telefonda tarmoq jimgina uzilishi mumkin (ayniqsa iPhone'da): WebSocket «ochiq» turadi, lekin hech narsa
// kelmaydi va ekran qotib qoladi. Har 5 s serverga «ping» yuboramiz; 12 s davomida hech narsa kelmasa — ulanishni o'zimiz uzib,
// qayta ulanamiz (server stoldagi o'rnimizga qaytaradi va holatni qayta yuboradi).
let lastRx = 0, wdN = 0;
function reconnectNow(why) {
  const old = ws;
  if (!old || fatal) return;
  wdN++;
  ws = null;
  try { old.onclose = null; old.onmessage = null; old.close(); } catch (e) {}
  connEl.textContent = TX ? t('reconnecting') : '…';
  connEl.classList.remove('hide');
  wdWhy = why;
  connect();
}
let wdWhy = '';
setInterval(() => {
  if (!ws || fatal) return;
  if (ws.readyState === 1) {
    if (performance.now() - lastRx > 12000) return reconnectNow('jim');
    pingAt = performance.now();                  // pong kelguncha — ping (ms); server stol ovoz sifatini shunga qarab tanlaydi
    try { ws.send(RTT ? JSON.stringify({t: 'ping', rtt: Math.round(RTT)}) : '{"t":"ping"}'); } catch (e) {}
  } else if (ws.readyState === 0 && performance.now() - lastRx > 15000) reconnectNow('ochilmadi');
}, 5000);
document.addEventListener('visibilitychange', () => {   // ilovaga qaytganda: ulanish o'lgan bo'lsa kutib o'tirmaymiz
  if (!document.hidden && ws && ws.readyState === 1 && performance.now() - lastRx > 7000) reconnectNow('qaytdi');
  else if (!document.hidden && GATE && (GATE.need === 'group' || GATE.need === 'start')) send({t: 'gate_check', quiet: 1});   // guruhga qo'shilib (yoki botda Start bosib) qaytdi — o'zi tekshiriladi
});
function pingShow() {                           // stol tepasida: «📶 85 ms» (yashil < 150, sariq < 400, qizil); yengil ovozga o'tganda — bir marta xabar
  const ps = $('#phS');
  if (!ps || !S) return;
  let el = ps.querySelector('.png');
  if (!RTT) { if (el) el.remove(); return; }
  if (!el) { el = E('span', 'png'); ps.append(el); }
  el.className = 'png ' + (RTT < 150 ? 'ok' : RTT < 400 ? 'mid' : 'bad');
  el.textContent = ' · 📶 ' + RTT + ' ms';
}
function onMsg(d) {
  lastT = d.t === 'msg' ? (d.key || 'chat') : d.t;
  switch (d.t) {
    case 'welcome':
      if (VER && d.ver !== VER) {              // server yangilandi: yangi versiyani yuklaymiz
        try { sessionStorage.setItem('mafia_back', S ? (S.room || '1') : '0'); } catch (e) {}
        location.reload(); return;
      }
      ME = d.me; TX = d.texts; VER = d.ver;
      $('#bMenu').dataset.l = t('menu_btn'); $('#bRole').dataset.l = t('role_btn');
      DISTRICTS = d.districts || []; OTHER = d.other || 99; INVITE = d.invite || ''; SHOP = d.shop; REFLINK = d.ref || ''; retry = 0;
      if (wdWhy) { send({t: 'diag', k: 'reconnect', m: wdWhy + ' #' + wdN}); wdWhy = ''; }
      setTimeout(viewDiag, 1500);
      if (d.quick) QUICK = d.quick;
      ONE = !!d.one; PRIV = d.priv !== false; ADMIN = !!d.admin; MOD = !!d.mod; PRIME_ON = !!d.prime_on;
      NYI = d.ny || null; if (NYI && NYI.now) nySkew = NYI.now * 1000 - Date.now(); nyApply(true);
      if (LITE && !liteSaid) { liteSaid = true; diag('lite', LITE); }      // nechta o'yinchida yengil rejim (server jurnali)
      if (wantTour) { wantTour = false; setTimeout(() => { if (!S) showTour(); }, 700); }
      if (ADMIN && qs.get('panel') && !panelAsked) { panelAsked = true; setTimeout(() => { if (!S) admTab('stat'); }, 600); }
      connEl.classList.add('hide'); document.documentElement.lang = TX.lang;
      if (!S) { renderHome(); Music.play('lobby'); }
      if (wantQuick) { wantQuick = false; if (!S && !wantRoom) send({t: 'quick'}); }
      break;
    case 'lobby': LOBBY = d; lobbyAt = performance.now(); lobbyTick(); break;
    case 'gate':                                // stolga o'tirish sharti: rayon tanlash / rayon guruhiga qo'shilish ('' — bajarildi)
      GATE = d.need ? d : null;
      if (GATE) gateShow(); else if (sheetKind === 'gate' || (sheetKind === 'district' && sheetLock)) closeSheet();
      break;
    case 'tables': TABLES = d.rows || []; if (S && (tblWant || sheetKind === 'tables')) tablesSheet(); tblWant = false; if (S && (S.phase === 'lobby' || !S.me)) renderPrompt(); break;
    case 'texts': TX = d.texts; if (S) render(); else renderHome(); if (sheetKind) reopenSheet(); break;
    case 'profile':
      PROFILE = d;
      if (pending && d.owned.includes(pending)) { const [pp, pv] = pending.split(':'); pending = null; pick(pp, pv); }   // sotib olindi — darhol kiyiladi
      if (!S) renderHome();
      if (['shop', 'stats', 'ward', 'packs', 'settings', 'tasks', 'pro'].includes(sheetKind)) reopenSheet();
      if (!S && !sheetKind && d.stats && d.stats.g === 0 && !introSeen()) showIntro();   // birinchi marta kirgan odamga tanishtiruv
      else if (!S && !sheetKind && !oathSeen() && !oathAsked) showOath();                         // halol o'yin va'dasi — har kimga bir marta
      else if (!S && !sheetKind && wantTasks && d.tasks) { wantTasks = false; showTasks(); }
      else if (!S && !sheetKind && wantSurvey && d.survey) showSurvey();      // botdagi tugmadan kelgan — so'rovnoma (yopilguncha «kerak» bo'lib turadi)
      else if (!S && !sheetKind && !distAsked && !wantRoom && !wantQuick && PROFILE.district && !PROFILE.district.id) { distAsked = true; showDistrict(); }   // rayon tanlanmagan (stol havolasi bilan kelgan odamni to'xtatmaymiz)
      break;
    case 'tour': d.at = Date.now(); TOURV = d; if (PROFILE && PROFILE.tour && d.state !== PROFILE.tour.state) send({t: 'profile'}); if (sheetKind === 'tour') reopenSheet();
      if (!S && d.kind === 'open') renderHome(); break;                   // bosh sahifadagi turnir bloki — yangi holat
    case 'tour_lock': if (!S || S.phase === 'lobby' || S.phase === 'over') showTour(); break;   // turnir paytida oddiy stolga o'tirmoqchi bo'ldi
    case 'dview': DV = d; if (sheetKind === 'dist') reopenSheet(); break;
    case 'pview': PV = d; if (sheetKind === 'player') reopenSheet(); break;
    case 'adm_stat': case 'adm_list': case 'adm_user': case 'adm_log': case 'adm_reports': case 'adm_prices': case 'adm_tour': onAdm(d); break;
    case 'look': ME.look = d.look; if (!S) renderHome(); if (sheetKind === 'ward') reopenSheet(); break;
    case 'invoice':
      if (tg && tg.openInvoice) { try { tg.openInvoice(d.url, st => { if (st === 'cancelled' || st === 'failed') toast(t('pay_cancel')); }); } catch (e) { toast(t('pay_off')); } }
      else toast(d.url, 6000);
      break;
    case 'emote': onEmote(d); break;
    case 'top': TOP = d; if (!S && tab === 'top') renderHome(); break;
    case 'friends': FRIENDS = d; if (!S && tab === 'friends') renderHome(); if (sheetKind === 'over' || sheetKind === 'player') reopenSheet(); break;
    case 'chest': toast(d.res.item ? t('chest_item') : t('chest_coins', {n: d.res.coins}), 4200); sfx.win(); hap('ok'); break;
    case 'ny_gift': nyGiftShow(d.res); break;   // bayram sovg'asi ochildi
    case 'invited':
      sheet('invited', () => t('fr_invite_got', {p: d.from}), box => {
        wide(box, t('fr_join'), 'pri', () => { closeSheet(); send({t: 'join', room: d.room}); });
        wide(box, t('close'), '', closeSheet);
      });
      hap('ok'); sfx.turn();
      break;
    case 'state': onState(d); break;
    case 'hist': logEl.textContent = ''; d.items.forEach(m => addMsg(m, true)); break;
    case 'msg': addMsg(d, false); break;
    case 'toast': toast(t(d.key, d.p)); hap(d.ok === false ? 'err' : 'ok'); break;
    case 'tour_video': if (TOURV && TOURV.video) Object.assign(TOURV.video, {pos: d.pos, done: d.done, quiz: d.quiz}); break;
    case 'tour_quiz': onTourQuiz(d); break;
    case 'limit': onLimit(d); break;            // kunlik o'yin vaqti cheklovi: qancha qolgani / vaqt tugadi
    case 'idea': idea(d); break;                // «Ideya avtorı»: bot egasi o'yinga g'oya bergan o'yinchiga rahmat aytdi
    case 'bday': bday(d); break;                // tug'ilgan kun tabrigi (bot egasi stoldagi o'yinchini tabriklaydi)
    case 'tts': if (S && d.who && d.f) Narrator.voice(d.who, d.f); break;     // bot yozgan gapini ovoz bilan aytadi
    case 'pong':                                // ulanish kuzatuvchisiga javob (lastRx yangilandi) va ping o'lchovi
      if (pingAt) { const r = performance.now() - pingAt; RTT = RTT ? Math.round(RTT * 0.6 + r * 0.4) : Math.round(r); pingAt = 0; pingShow(); }
      break;
    case 'vq': if (d.v === 'lo' && VQ !== 'lo') toast(t('vq_lo'), 4500); VQ = d.v === 'lo' ? 'lo' : 'hi'; pingShow(); break;   // stoldagi kimningdir interneti sekin — hamma yengil ovozga o'tadi
    case 'share': onShare(d); break;
    case 'err':                                  // chetlatildi (stolda o'tirgan bo'lsa ham) yoki Telegram'dan tashqarida: stol yopiladi, xabar ko'rinadi
      fatal = true; S = null; homeEl.textContent = ''; homeEl.classList.add('boot'); homeEl.classList.remove('hide');
      try { closeSheet(); finClose(); cardEl.classList.add('hide'); Voice.allow(false); app.classList.remove('night'); app.dataset.phase = 'home'; } catch (e) {}
      homeEl.append(E('h1', null, 'MAFIYA'), E('p', 'err', (TX ? t(d.key) : d.key === 'err_ban' ? 'Siz oyınnan shetletilgensiz.' : 'Bul qosımshanı Telegram ishinde ashıń.'))); break;
  }
}

// ------------------------------------------------------------ holat
function onState(s) {
  const old = S;
  if (!s.room) {
    S = null; sel = 0; wantRoom = ''; logEl.textContent = ''; finClose();
    if (!['intro', 'oath', 'district', 'gate', 'limit', 'survey', 'follow'].includes(sheetKind)) closeSheet();      // birinchi kirishdagi tanishtiruv, va'da, rayon oynasi va (botdagi tugmadan ochilgan) so'rovnoma yopilib qolmasin (profil xabari holatdan oldin keladi)
    cardEl.classList.add('hide');
    app.classList.remove('night'); app.dataset.phase = 'home';
    if (old) snowShower();                        // stoldan bosh sahifaga qaytdi — qisqa qor
    Voice.allow(false); Voice.park(); pttReset();
    Narrator.clear();
    Music.play('lobby');
    seatEls.forEach(e => e.remove()); seatEls.clear(); EMO.clear();
    renderHome(); homeEl.classList.remove('hide');
    send({t: 'profile'});
    if (tg) { try { tg.BackButton.hide(); tg.disableClosingConfirmation(); } catch (e) {} }
    return;
  }
  S = s; wantRoom = s.room;
  homeEl.classList.add('hide');
  if (inviteAfter && (s.phase === 'lobby' || ONE)) { send({t: 'friend_invite', id: inviteAfter}); inviteAfter = 0; }
  endAt = s.left > 0 ? performance.now() + s.left * 1000 : 0;
  etaAt = s.eta > 0 ? performance.now() + s.eta * 1000 : 0;   // navbatdagilarga: o'yin taxminan qachon tugaydi
  lwAt = (s.me && s.me.lw > 0) ? performance.now() + s.me.lw * 1000 : 0;
  const act = s.me && s.me.act;
  if (!act || act.done || !act.targets.includes(sel)) sel = 0;
  if (!old || old.phase !== s.phase || old.day !== s.day || old.room !== s.room) onPhase(old && old.room === s.room ? old.phase : null, s.phase);
  if (act && !act.done && !(old && old.me && old.me.act && !old.me.act.done)) { sfx.turn(); hap('medium'); }
  render();
  if (sheetKind === 'over' && !['over', 'lobby'].includes(s.phase)) closeSheet();
}
function onPhase(from, to) {
  app.classList.toggle('night', to === 'night');
  comMode = 'check';
  app.dataset.phase = to;
  if (tg) {
    try {
      tg.BackButton.show();
      if (to === 'lobby' || to === 'over') tg.disableClosingConfirmation(); else tg.enableClosingConfirmation();
    } catch (e) {}
  }
  if (to !== 'over') { Music.play(TRACK[to] || null); finClose(); }
  else if (from === null) Music.play('lobby');
  if (from === null) return;                 // endi kirdik — effektlarsiz
  if (to === 'roles') { closeSheet(); showCard(); Narrator.clear(); Narrator.say('start'); }
  else if (to === 'night') {
    cardEl.classList.add('hide'); news([t('ev_night', {d: S.day})], 1900); sfx.night(); hap('heavy');
    Narrator.say(S.day <= 1 ? 'night1' : 'night');
  }
  else if (to === 'vote') { sfx.vote(); hap('medium'); Narrator.say('vote'); }
  else if (to === 'verdict') { sfx.gavel(); hap('medium'); Narrator.say('verdict'); }
  else if (to === 'hunter') Narrator.say('hunter');
  else if (to === 'over') {
    const won = S.me && S.winners.includes(S.me.id);
    Music.play(null);                        // yakuniy kuy ostida fon jim, keyin lobbi kuyi qaytadi
    if (S.winner && !Music.sting(S.me && !won ? 'lose' : 'win') && won) sfx.win();
    if (won) hap('ok');
    setTimeout(finale, 500);                 // stol o'rtasida yakun: kim yutdi, hammaning roli; 10 soniyadan keyin tugmalar
    if (S.winner) setTimeout(() => { if (S && S.phase === 'over') Narrator.say('win_' + S.winner); }, 1600);
    setTimeout(() => { if (S && S.phase === 'over') Music.play('lobby'); }, 7000);
  }
  else if (to === 'lobby') { if (sheetKind !== 'over') closeSheet(); cardEl.classList.add('hide'); Narrator.clear(); }
}

// ------------------------------------------------------------ chizish
function render() {
  if (!S) return;
  $('#phT').textContent = t('ph_' + S.phase, {d: S.day});
  const tn = S.pub ? (S.title || distName(S.dist | 0)) : '';      // guruh yoki rayon nomi (umumiy stolda — yo'q)
  $('#phS').textContent = (S.pub ? (tn ? (tn.length > 16 ? tn.slice(0, 15) + '…' : tn) + ' · ' : '') + '👥 ' + (S.phase !== 'lobby' ? S.players.filter(p => p.alive).length + '/' : '') + S.players.length
    : t('table_code') + ' ' + S.room) + (S.practice ? ' · 🤖' : '');
  if (S.vq) VQ = S.vq === 'lo' ? 'lo' : 'hi';
  pingShow();
  $('#cIcon').textContent = (NYON() && S.phase === 'lobby') ? '🎄' : ICON[S.phase] || '';
  $('#bRole').style.visibility = (S.me && S.me.role) ? 'visible' : 'hidden';
  renderCast();
  renderPrompt(); renderChat(); renderSeats(); renderLines();     // avval pastki panel: sahna balandligi unga bog'liq
}
// O'yindagi rollar tarkibi (stol tepasida): kichik belgi + shu roldan nechta borligi; bosilsa — rol nomi chiqadi.
// Kim qaysi rolda ekani ko'rsatilmaydi; son — o'yin boshidagi son (serverdan `cast`).
let castKey = '', castT = 0;
const teamCls = r => (isEvil(r) ? 'ev' : TX.solo.includes(r) ? 'so' : '');
function renderCast() {
  const cast = (S.phase !== 'lobby' && S.cast) || [], by = cast.length && S.idea || '', key = cast.join('|') + '#' + by;
  if (key === castKey) return;
  castKey = key; castEl.textContent = ''; castTipHide();
  castEl.classList.toggle('many', cast.length > 7);      // katta stol (ko'p xil rol): belgilar ixchamroq — ikki qatorga sig'sin
  cast.forEach(([r, n]) => {
    const c = E('i', teamCls(r));
    c.append(TX.icons[r] || '❔', E('b', null, n));
    castEl.append(act(c, () => castTip(c, r, teamCls(r), [E('b', null, roleName(r)), E('span', null, '× ' + n)])));
  });
  if (by) {                                    // tasmani taklif qilgan o'yinchi: oxirida 💡 — bosilsa, muallifning ismi
    const c = E('i', 'idea', '💡');
    castEl.append(act(c, () => castTip(c, '*', 'idea', [E('b', null, '💡 ' + t('idea_by', {p: by}))])));
  }
}
function castTipHide() {
  clearTimeout(castT); castTipEl.classList.add('hide'); castTipEl._r = null;
  castEl.querySelectorAll('.on').forEach(e => e.classList.remove('on'));
}
function castTip(el, r, cls, nodes) {
  if (castTipEl._r === r) return castTipHide();           // shu belgi ikkinchi marta bosildi — yopiladi
  castTipHide();
  castTipEl.textContent = ''; castTipEl.className = cls; castTipEl._r = r; el.classList.add('on');
  castTipEl.append(...nodes);
  castTipEl.style.left = '0px';
  // yozuv butun tasmaning ostida chiqadi (ikki qatorli bo'lsa pastki belgilarni yopmasin), bosilgan belgi esa yoritiladi
  const a = el.getBoundingClientRect(), box = castTipEl.parentNode.getBoundingClientRect(), w = castTipEl.offsetWidth;
  castTipEl.style.top = Math.round(castEl.getBoundingClientRect().bottom - box.top + 6) + 'px';
  castTipEl.style.left = Math.round(Math.max(8, Math.min(box.width - w - 8, a.left - box.left + a.width / 2 - w / 2))) + 'px';
  castT = setTimeout(castTipHide, cls === 'idea' ? 3600 : 2800);
}
function canVote() { const me = S.me; return me && me.alive && !me.noVote; }
function renderSeats() {
  const W = scene.clientWidth, H = scene.clientHeight, ps = S.players, n = ps.length, me = S.me, ph = S.phase;
  if (!W || !H) return;
  const myIdx = Math.max(0, ps.findIndex(p => me && p.id === me.id));
  const sz = Math.round(Math.max(42, Math.min(84, Math.min(W / 5, H / 4) * (n > 12 ? 0.74 : n > 9 ? 0.84 : n > 6 ? 0.94 : 1.05))));
  const cx = W / 2, cy = H / 2 - 8, rx = Math.min(W / 2 - sz * 0.5 - 6, 330), ry = Math.min(H / 2 - sz * 0.56 - 14, rx * 0.8);
  tableEl.classList.toggle('gold', !!(S && S.gold));
  tableEl.style.cssText = `left:${cx}px;top:${cy + 6}px;width:${2 * (rx - sz * 0.3)}px;height:${2 * (ry - sz * 0.34)}px`;
  centerEl.style.left = cx + 'px'; centerEl.style.top = cy + 'px';
  const act = me && me.act, evil = me && isEvil(me.role);
  const picks = me ? Object.values(me.picks || {}) : [];
  const seen = new Set();
  ps.forEach((p, i) => {
    seen.add(p.id);
    let s = seatEls.get(p.id);
    const key = (p.no | 0) + '|' + p.name + '|' + p.lvl + '|' + (p.pro ? 1 : 0) + (p.tier | 0) + '|' + JSON.stringify(p.look) + '|' + (p.elo == null ? '' : p.elo);
    if (!s || s._key !== key) {
      if (s) s.remove();
      s = E('div', 'seat'); s.dataset.id = p.id; s._key = key;
      s.style.setProperty('--bd', (-Math.random() * 9).toFixed(2) + 's');   // ko'z qisish har kimda o'z vaqtida
      // raqam — avatar burchagidagi medal (oddiy: kumush, Prime: oltin ✦); daraja — halqa (rangi va to'lishi) va ism yonidagi son
      const nm = E('div', 'nm' + (p.pro ? ' prime' : '')), lv = p.lvl || 1, ring = E('span', 'lvr');
      ring.style.setProperty('--c', lvColor(lv)); ring.style.setProperty('--p', lvPct(lv));
      nm.append(E('span', 'nmt', pn(p)));
      if (p.elo != null) nm.append(E('b', 'slv selo', p.elo));   // turnir stoli: daraja o'rniga turnir ochkosi (ELO)
      else if (!p.bot || lv > 1) { const b = E('b', 'slv', lv); b.style.color = lvColor(lv); nm.append(b); }
      s.append(avatar(p), E('span', 'bd b-role'), E('span', 'bd b-vote'), E('span', 'bd b-st'), nm, ring);   // tartib muhim: children[1..3] — belgilar
      if (p.no) s.append(E('span', 'sno' + (p.pro ? ' pr' : ''), p.no));
      seatEls.set(p.id, s); seatsEl.append(s);
    }
    const a = Math.PI / 2 + 2 * Math.PI * ((i - myIdx + n) % n) / n;
    const x = cx + rx * Math.cos(a), y = cy + ry * Math.sin(a), k = 0.8 + 0.2 * (Math.sin(a) + 1) / 2;
    pos.set(p.id, [x, y]);
    s.style.left = x + 'px'; s.style.top = y + 'px'; s.style.zIndex = Math.round(y);
    s.style.setProperty('--sz', sz + 'px'); s.style.setProperty('--k', k.toFixed(3));
    const mine = me && p.id === me.id, dead = !p.alive && ph !== 'lobby';
    const tgt = !!(act && !act.done && act.targets.includes(p.id)) || (ph === 'vote' && canVote() && p.alive && !mine);
    const chosen = (act && act.done && act.chosen === p.id) || (ph === 'vote' && me && S.votes[me.id] === p.id);
    const awake = mine ? !!act : (evil && isEvil(p.role));
    const c = s.classList;
    c.toggle('me', !!mine); c.toggle('dead', dead); c.toggle('off', !p.on);
    c.toggle('mate', !!(evil && !mine && isEvil(p.role) && ph !== 'over'));
    c.toggle('tgt', tgt); c.toggle('sel', p.id === sel || !!chosen);
    c.toggle('acc', S.accused === p.id && (ph === 'defense' || ph === 'verdict'));
    c.toggle('sleep', ph === 'night' && !awake);
    c.toggle('win', ph === 'over' && S.winners.includes(p.id));
    c.toggle('pro', !!p.pro); c.toggle('muted', MUTED.has(p.id));
    const emo = emoOf(p, ph, dead);
    EMOS.forEach(e => c.toggle('emo-' + e, emo === e));
    s.children[1].textContent = (p.role && (!mine || ph === 'over' || dead)) ? TX.icons[p.role] : '';
    s.children[2].textContent = S.tally[p.id] ? S.tally[p.id] : '';
    let st = '';
    if (!p.on) st = '📵';
    else if (ph === 'lobby') st = (p.id === S.host && !S.pub) ? '👑' : '';
    else if (dead) st = '';
    else if (ph === 'night') st = picks.includes(p.id) ? '🔫' : (awake ? '' : '💤');
    else if (ph === 'day') st = p.ready ? '✋' : '';
    else if (ph === 'vote') st = (p.id in S.votes) ? '✔️' : '';
    if (S.guess && S.guess === p.id && !dead) st = '🔮';      // arvohning bashorati (faqat o'ziga ko'rinadi)
    s.children[3].textContent = st;
  });
  seatEls.forEach((s, id) => { if (!seen.has(id)) { s.remove(); seatEls.delete(id); pos.delete(id); } });
}
// ------------------------------------------------------------ personaj hissiyotlari
const EMOS = ['happy', 'sad', 'fear', 'angry', 'wow', 'think'], EMO = new Map();   // EMO: o'yinchi → {cls, until} — qisqa muddatli hissiyot
function setEmo(id, cls, ms, low) {             // low — hammaga umumiy munosabat: shaxsiy holatdan (qo'rquv) past turadi
  EMO.set(id, {cls, until: performance.now() + ms, low: !!low});
  setTimeout(() => { if (S) renderSeats(); }, ms + 40);
}
function emoOf(p, ph, dead) {                    // holatga qarab: yutgan quvonadi, ayblangan qo'rqadi, ko'p ovoz olgan xavotirda
  if (dead || ph === 'night' || ph === 'lobby' && !EMO.has(p.id)) return '';
  const tr = EMO.get(p.id), on = tr && tr.until > performance.now();
  if (on && !tr.low) return tr.cls;              // o'zi bosgan reaksiya — eng ustun
  if (ph === 'over') return S.winner ? (S.winners.includes(p.id) ? 'happy' : 'sad') : '';
  if ((ph === 'defense' || ph === 'verdict') && S.accused === p.id) return 'fear';
  if (ph === 'vote') { const top = Math.max(0, ...Object.values(S.tally)); if (top >= 2 && S.tally[p.id] === top) return 'fear'; }
  return on ? tr.cls : '';
}
function emoAll(cls, ms, skip) { if (S) S.players.forEach(p => { if (p.alive && p.id !== skip) setEmo(p.id, cls, ms, true); }); if (S) renderSeats(); }
function renderLines() {
  const L = [], me = S.me, ph = S.phase;
  if (ph === 'vote') for (const [u, tg_] of Object.entries(S.votes)) if (tg_) L.push([+u, tg_, '']);
  if (ph === 'night' && me) for (const [u, tg_] of Object.entries(me.picks || {})) L.push([+u, tg_, 'pick']);
  const key = L.map(l => l.join('>')).join('|') + '|' + scene.clientWidth + 'x' + scene.clientHeight + '|' + S.players.length;
  if (linesEl._key === key) return;
  linesEl._key = key;
  const had = linesEl._had || new Set(), cur = new Set();
  linesEl.innerHTML = L.map(([a, b, cls]) => {
    cur.add(a + '>' + b);
    if (!cls && !had.has(a + '>' + b)) cls = 'new';
    const p = pos.get(a), q = pos.get(b);
    if (!p || !q) return '';
    const dx = q[0] - p[0], dy = q[1] - p[1], d = Math.hypot(dx, dy) || 1, r = 20;
    return `<line class="${cls}" x1="${(p[0] + dx / d * r).toFixed(1)}" y1="${(p[1] + dy / d * r).toFixed(1)}" x2="${(q[0] - dx / d * r).toFixed(1)}" y2="${(q[1] - dy / d * r).toFixed(1)}"/>`;
  }).join('');
  linesEl._had = cur;
}
function renderPrompt() {
  const me = S.me, ph = S.phase, P = promptEl;
  P.textContent = '';
  P.classList.toggle('col', ph === 'lobby');
  const txt = s => { if (s) P.append(E('div', 'pt', s)); };
  const btn = (label, cls, fn, dis) => { const b = E('button', 'btn ' + (cls || ''), label); b.disabled = !!dis; b.onclick = () => { Voice.unlock(); hap('light'); fn(); }; P.append(b); return b; };
  if (!me) {                                     // tomoshabin: yagona stolda navbat kutmoqda
    if (S.pub && ph === 'over' && finEl) txt(S.winner ? t('ev_win_' + S.winner) : t('ev_idle'));   // yakun oynasi ochiq — tugmalar faqat oynada (pastda takrorlanmaydi)
    else if (S.pub && ph === 'over') { txt(t('spect_over')); btn(S.mode === 'tour' ? t('tour_exit') : S.mode === 'prime' ? t('prime_again') : '▶ ' + t('quick'), 'pri', () => send({t: 'again'})); }
    else if (ph !== 'lobby' && S.mode === 'tour') { txt(t('to_spect', {d: S.day, a: S.players.filter(p => p.alive).length})); btn('📊 ' + t('th_table'), '', showTour); }   // turnir stolini tomosha
    else if (ph !== 'lobby' && etaAt) {          // navbatda: avval — qachon tugaydi, keyin — o'yin holati va «o'zingiz o'tirasiz»
      P.classList.add('col');
      txt(etaTxt((etaAt - performance.now()) / 1000, 'spect_eta', 'spect_soon'));
      P.append(E('div', 'tipl', t('spect_now', {d: S.day, a: S.players.filter(p => p.alive).length})));
      P.append(E('div', 'tipl', t('spect_auto', {q: S.queue || 1})));
    }
    else if (ph !== 'lobby') txt(t('spect_wait', {d: S.day, a: S.players.filter(p => p.alive).length, q: S.queue || 1}));
    else txt(t('spectator'));
    if (S.sw) swBtn(btn, ph === 'over' ? '' : 'pri');   // kutmasdan boshqa stolda o'ynash: o'z rayon stoli, umumiy stol, 2-/3-stol
    return;
  }
  const act = me.act;
  if (ph === 'lobby' && S.lock) {                // ochiq turnir ketyapti: bu stolda o'yin boshlanmaydi — turnirni tomosha qilish
    txt('🔒 ' + t('lk_lobby'));
    btn('🏆 ' + t('th_watch'), 'pri', showTour);
    return;
  }
  if (ph === 'lobby' && S.mode === 'prime') {    // Prime navbati: botsiz, yetarli odam yig'ilsa o'zi boshlanadi
    const hs = S.players.filter(p => p.on).length;
    txt(S.left > 0 ? t('prime_lobby_go', {k: hs}) : t('prime_lobby', {k: hs, n: S.need || 6}));
    P.append(E('div', 'tipl', '✦ ' + t('prime_tip')));
  } else if (ph === 'lobby' && S.pub) {          // tez o'yin: raqiblar kutilmoqda, o'zi boshlanadi
    const hs = S.players.filter(p => !p.bot && p.on).length;
    txt(t('searching') + ' ' + t('search_k', {k: S.players.length}));
    P.append(E('div', 'tipl', '⏱ ' + t('search_more', {n: QUICK[4] || 4, w: QUICK[5] || 30})));
    if (!P._tip || P._room !== S.room) { P._tip = 1 + Math.floor(Math.random() * 6); P._room = S.room; }
    const tip = E('div', 'tipl', '💡 ' + t('tip' + P._tip)); P.append(tip);
    btn(t('invite'), '', invite);
    if (S.paused) P.append(E('div', 'tipl', t('paused_tip', {n: S.pp || 4})));
    if (S.host === me.id && ((S.more && S.more.length) || S.paused || S.pausable)) {   // stolni boshlagan odam: +30/+20 s (2 marta) va yonida pauza
      const row = E('div', 'modes');
      const rb = (label, cls, fn) => { const b = E('button', 'btn ' + cls, label); b.onclick = () => { Voice.unlock(); hap('light'); fn(); }; row.append(b); };
      if (S.more && S.more.length) rb(t('more_time', {s: S.more[0]}), '', () => send({t: 'more'}));
      if (S.paused || S.pausable) rb(S.paused ? t('pause_off') : t('pause_on'), S.paused ? 'on' : '', () => send({t: 'pause'}));
      P.append(row);
    }
    if (hs <= 2) btn(t('go_bots'), 'pri', () => send({t: 'go'}));
    if (S.sw) swBtn(btn, '');
    if (scene.clientHeight < 300) tip.remove();   // kichik ekranda stolga joy qolsin
  } else if (ph === 'lobby') {
    const n = S.players.length, host = S.host === me.id;
    txt('🔒 ' + t('closed_table') + ' · ' + (n < S.min ? t('need', {n: S.min, k: n}) : host ? (S.practice ? t('practice') : t('closed_go')) : t('wait_host')));
    btn(t('invite'), '', invite);
    if (host) { btn(t('add_bot'), '', () => send({t: 'bot'}), n >= S.max); btn(t('start'), 'pri', () => send({t: 'start'}), n < S.min); }
  } else if (ph === 'roles') txt(t('roles_hint'));
  else if (act && !act.done) {
    const shoot = !!act.modes && comMode === 'shoot';
    if (act.modes) {                             // komissar: tekshirish yoki otish — tepada ikki bo'lakli tanlov
      const row = E('div', 'modes');
      act.modes.forEach(m => { const b = E('button', 'btn' + (comMode === m ? ' on' : ''), t('mode_' + m)); b.onclick = () => { hap('light'); comMode = m; renderPrompt(); }; row.append(b); });
      P.append(row);
    }
    txt(t(shoot ? 'act_cshoot' : 'act_' + act.type) + (sel ? '' : ' ' + t('pick_hint')));
    if (sel) btn(t(shoot ? 'confirm_shoot' : 'confirm', {t: nameOf(sel)}), 'red', () => { send(shoot ? {t: 'act', target: sel, mode: 'shoot'} : {t: 'act', target: sel}); sel = 0; });
    if (act.type !== 'shoot') btn(t('skip'), '', () => { send({t: 'act', target: 0}); sel = 0; });
  } else if (ph === 'over' && finEl) {           // yakun oynasi ochiq — «Jáne oynaw» faqat oynada (Nauka: pastda ikkinchisi kerak emas); ✕ bilan yopilsa — pastda chiqadi
    txt(S.winner ? t('ev_win_' + S.winner) : t('ev_idle'));
  } else if (ph === 'over') {
    txt(S.winner ? t('ev_win_' + S.winner) : t('ev_idle'));
    if (S.pub && S.left > 0) P.append(E('div', 'tipl', t('next_game', {s: QUICK[3] || 60})));   // yangi o'yin o'zi boshlanadi
    btn('📋', '', showOver);
    if (S.mode === 'tour') { btn(t('tour_table'), 'pri', showTour); btn(t('tour_exit'), '', () => send({t: 'again'})); }
    else if (S.mode === 'prime') btn(t('prime_again'), 'pri', () => send({t: 'again'}));     // Prime stoli qayta yig'ilmaydi — umumiy navbatga
    else if (S.host === me.id || S.pub) btn(t('again'), 'pri', () => send({t: 'again'}));
    if (S.sw) swBtn(btn, '');
  } else if (!me.alive) {
    txt(lwAt ? t('lastword', {s: Math.max(1, Math.ceil((lwAt - performance.now()) / 1000))}) : t('ghost'));
    if (!lwAt && S.guess !== undefined) {         // arvohlar bashorati: tirik o'yinchini bosib, kim mafiya ekanini aytadi (to'g'ri chiqsa — tanga)
      const g = S.guess && byId(S.guess);
      P.append(E('div', 'tipl', g && g.alive ? t('guess_set', {p: g.name}) : t('guess_hint')));
    }
  }
  else if (ph === 'night') txt(act ? t('act_done') : t('sleeping'));
  else if (ph === 'hunter') txt(t('hunter_wait'));
  else if (ph === 'day') {
    const hs = S.players.filter(p => p.alive && p.on && !p.bot), mine = byId(me.id);
    const need = hs.length >= 4 ? hs.length - 1 : hs.length;      // server bilan bir xil: 4+ odamda bittasi kutib qolsa ham o'tiladi
    txt(t('discuss') + ' · ' + t('ready_n', {k: hs.filter(p => p.ready).length, n: need}));
    btn(t('ready'), 'pri', () => send({t: 'ready'}), mine && mine.ready);
  } else if (ph === 'vote') {
    if (me.noVote) txt(t(me.frozen ? 'no_vote_frozen' : 'no_vote'));
    else {                                       // ovoz berilgach ham gumondorni o'zgartirish mumkin
      const v = S.votes[me.id];
      txt(v == null ? t('vote_hint') : t('vote_change', {p: v ? nameOf(v) : t('vote_none').replace(/^\S+\s/, '')}));
      btn(t('vote_none'), v === 0 ? 'on' : '', () => send({t: 'vote', target: 0}));
    }
  } else if (ph === 'defense') {
    if (S.accused === me.id) { txt(t('defense_me')); btn(t('done'), 'pri', () => send({t: 'done'})); }
    else txt(t('defense_other', {p: nameOf(S.accused)}));
  } else if (ph === 'verdict') {
    if (S.accused === me.id) txt(t('verdict_me'));
    else if (me.noVote) txt(t(me.frozen ? 'no_vote_frozen' : 'no_vote'));
    else {
      txt(t('verdict_q', {p: nameOf(S.accused)}));
      btn(t('yes') + ' · ' + S.verdict.y, 'red' + (me.verdict === true ? ' on' : ''), () => send({t: 'verdict', yes: true}));
      btn(t('no') + ' · ' + S.verdict.n, 'grn' + (me.verdict === false ? ' on' : ''), () => send({t: 'verdict', yes: false}));
    }
  }
}
function renderChat() {
  const me = S.me, sp = me ? me.speak : (S.phase !== 'lobby' ? 'dead' : null);   // tomoshabin — arvohlar chatida
  inp.disabled = !sp;
  inp.placeholder = sp ? t('ch_ph_' + sp) : !me ? t('spectator') : S.phase === 'night' ? t('ch_lock_night') : S.phase === 'defense' ? t('ch_lock_defense') : t('ch_lock');
  sayEl.dataset.ch = sp || 'lock';
  if (!sp && document.activeElement === inp) inp.blur();
  Voice.allow(!!sp && !!me);
}
function addMsg(m, hist) {
  const stick = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 60;
  let d;
  if (m.key) {
    d = E('div', 'm ' + (m.ch === 'dm' ? 'dm' : m.ch === 'mafia' ? 'sysm' : 'sys'), fmt(m.key, m.p));
    if (m.key === 'ev_joined' && m.p && m.p.pro) { d.classList.add('pjoin'); d.textContent = '✦ ' + d.textContent; }
    if (m.key === 'ev_joined' && m.p && m.p.uid && !hist) setTimeout(() => enterFx(m.p.uid), 450);
    if (!hist) fx(m);
  } else {
    d = E('div', 'm c-' + m.ch);
    const sp = S && S.players.find(x => x.id === m.from), b = E('b', sp && sp.pro ? 'prime' : null, numOf(sp) + (sp && sp.pro ? '✦ ' : '') + m.name + ': ');
    if (!(sp && sp.pro)) b.style.color = `hsl(${(Math.abs(m.from) * 47) % 360} 80% 76%)`;
    d.append(b, document.createTextNode(m.loc && m.say ? fmt(m.say, m.p) : m.text));   // loc — bot gapini o'z tilimizga o'giramiz (odatda bot qoraqalpoqcha yozadi)
    if (!hist && ME && m.from !== ME.id) Voice.talk(m.from);
  }
  logEl.append(d);
  while (logEl.children.length > 220) logEl.firstChild.remove();
  if (stick || hist) logEl.scrollTop = logEl.scrollHeight;
}

// ------------------------------------------------------------ effektlar
let newsT = 0;
function news(lines, ms) {
  if (finEl) return;                           // yakun animatsiyasi ochiq
  newsEl.textContent = '';
  lines.forEach(l => newsEl.append(E('div', null, l)));
  newsEl.classList.remove('hide');
  newsEl.style.animation = 'none'; void newsEl.offsetWidth; newsEl.style.animation = '';
  clearTimeout(newsT); newsT = setTimeout(() => newsEl.classList.add('hide'), ms || 3200);
}
function newsAdd(line, ms) {
  if (newsEl.classList.contains('hide')) return news([line], ms);
  newsEl.append(E('div', null, line));
  clearTimeout(newsT); newsT = setTimeout(() => newsEl.classList.add('hide'), ms || 3600);
}
function burst(el, ch, kind, n) {             // element atrofida belgilar sochiladi (stolga kirish effekti, salyut)
  if (!el || !ch) return;
  const box = E('div', 'burst b-' + (kind || 'spark'));
  for (let i = 0, k = n || 10; i < k; i++) {
    const p = E('i', null, ch), a = (i / k) * 2 * Math.PI + Math.random() * 0.4, r = 46 + Math.random() * 34;
    p.style.setProperty('--dx', Math.round(Math.cos(a) * r) + 'px'); p.style.setProperty('--dy', Math.round(Math.sin(a) * r) + 'px');
    p.style.animationDelay = Math.round(Math.random() * 180) + 'ms';
    box.append(p);
  }
  el.append(box);
  setTimeout(() => box.remove(), 1700);
}
function enterFx(uid) {                        // o'yinchi stolga o'tirdi: uning kirish effekti (olmos buyumi)
  const p = S && S.players.find(x => x.id === uid), k = p && p.look && p.look.enter;
  if (!k || !ENTER[k]) return;
  burst(seatEls.get(uid), ENTER[k], k);
}
function hitSeat(uid) {
  const s = seatEls.get(uid);
  if (!s) return;
  s.classList.remove('hit'); void s.offsetWidth; s.classList.add('hit');
  setTimeout(() => s.classList.remove('hit'), 900);
}
// Tug'ilgan kun tabrigi: sharlar ko'tariladi, konfetti yog'adi, tort o'rtada paydo bo'lib, tabriklanayotgan o'yinchining oldiga boradi,
// u shamlarni puflab o'chiradi (tutun), salyut va toj; «Happy Birthday» kuyi. Hech narsani to'smaydi (bosishlar o'tib ketadi), ≈11 s.
const CAKE = '<svg viewBox="0 0 120 120" width="120" height="120"><ellipse cx="60" cy="106" rx="54" ry="9" fill="#e9eef7"/><ellipse cx="60" cy="104" rx="48" ry="6" fill="#cfd6e6"/>' +
  '<rect x="14" y="62" width="92" height="42" rx="9" fill="#f48fb1"/><path d="M14 76q11.5 13 23 0t23 0t23 0t23 0V71a9 9 0 0 0-9-9H23a9 9 0 0 0-9 9z" fill="#fff0f6"/>' +
  '<circle cx="28" cy="92" r="3" fill="#ffd34d"/><circle cx="50" cy="94" r="3" fill="#7dd3fc"/><circle cx="72" cy="92" r="3" fill="#ffd34d"/><circle cx="93" cy="94" r="3" fill="#7dd3fc"/>' +
  '<rect x="28" y="36" width="64" height="32" rx="8" fill="#ffca6b"/><path d="M28 48q8 10 16 0t16 0t16 0t16 0V44a8 8 0 0 0-8-8H36a8 8 0 0 0-8 8z" fill="#fff"/>' +
  '<rect x="41.5" y="20" width="5" height="18" rx="2" fill="#7dd3fc"/><rect x="57.5" y="20" width="5" height="18" rx="2" fill="#ff8fab"/><rect x="73.5" y="20" width="5" height="18" rx="2" fill="#a7f3d0"/></svg>';
function bday(d) {
  document.querySelectorAll('.bday').forEach(e => e.remove());
  const L = E('div', 'bday'), W = innerWidth, H = innerHeight, rnd = (a, b) => a + Math.random() * (b - a), later = (ms, fn) => setTimeout(() => { if (L.isConnected) fn(); }, ms);
  const COL = ['#ffd34d', '#ff6b6b', '#4dd0ff', '#7dff8a', '#c58bff', '#ff9f43', '#ffffff'];
  for (let i = 0; i < 16; i++) {                 // sharlar: har xil rang, o'lcham va tezlik
    const b = E('div', 'bd-bal', '🎈');
    b.style.cssText = `left:${rnd(1, 86)}%;font-size:${rnd(36, 64)}px;animation-duration:${rnd(4.6, 7.4)}s;animation-delay:${rnd(0, 4)}s;filter:hue-rotate(${Math.floor(rnd(0, 360))}deg)`;
    L.append(b);
  }
  for (let i = 0; i < 54; i++) {                 // konfetti
    const c = E('i', 'bd-cf');
    c.style.cssText = `left:${rnd(0, 100)}%;background:${COL[i % COL.length]};animation-duration:${rnd(2.8, 5)}s;animation-delay:${rnd(0, 6)}s`;
    L.append(c);
  }
  const sparks = (x, y, n, r) => {               // salyut: nuqtadan har tomonga uchqunlar
    for (let i = 0; i < n; i++) {
      const a = 2 * Math.PI * i / n + rnd(-0.2, 0.2), k = rnd(0.55, 1) * r, e = E('i', 'bd-sp');
      e.style.cssText = `left:${x}px;top:${y}px;background:${COL[i % COL.length]};--dx:${(Math.cos(a) * k).toFixed(0)}px;--dy:${(Math.sin(a) * k).toFixed(0)}px`;
      L.append(e); setTimeout(() => e.remove(), 1300);
    }
  };
  const ban = E('div', 'bd-ban');
  ban.append(E('b', null, '🎉 ' + t('bday_title') + ' 🎉'), E('span', null, d.name || ''));
  const G = d.gift, gifts = E('div', 'bd-gifts');     // sovg'a: quti ochilgach yozuv ostida birma-bir chiqadi
  if (G) { gifts.append(E('em', null, '🎁 ' + t('bday_gift')), E('i', null, '💰 +' + G.coins), E('i', null, '💎 +' + G.gems), E('i', null, '✦ ' + t('bday_prime', {d: G.prime}))); ban.append(gifts); }
  const cake = E('div', 'bd-cake'), fl = E('div', 'bd-fl');
  cake.innerHTML = CAKE;
  for (let i = 0; i < 3; i++) fl.append(E('i'), E('u'));
  cake.append(fl);
  const put = (x, y, k) => { cake.style.transform = `translate(${x.toFixed(0)}px,${y.toFixed(0)}px) scale(${k})`; };
  const tb = (tableEl || scene).getBoundingClientRect(), mx = tb.left + tb.width / 2, my = tb.top + tb.height / 2;   // stol markazi
  ban.style.top = Math.max(60, Math.min(H - (G ? 176 : 118), tb.bottom + 86)) + 'px';     // yozuv stoldan pastda — o'rindiqlarni to'smaydi
  put(mx, my, 0.01);
  L.append(ban, cake);
  document.body.append(L);
  sfx.bday(); hap('ok');
  later(60, () => put(mx, my, 1.5));
  let cx = mx, cy = my, sx = mx, sy = my, seat = null;
  later(2400, () => {                            // tort o'yinchining oldiga boradi: o'rindiqdan stol markazi tomonga bir qadam
    seat = seatEls.get(d.uid);
    if (seat && seat.isConnected) {
      const r = seat.getBoundingClientRect();
      sx = r.left + r.width / 2; sy = r.top + r.height / 2;
      let vx = mx - sx, vy = my - sy;
      const len = Math.hypot(vx, vy) || 1, step = Math.max(r.width, r.height) * 0.62 + 54;
      if (len < step) { vx = 0; vy = 1; } else { vx /= len; vy /= len; }
      cx = Math.min(W - 44, Math.max(44, sx + vx * step)); cy = Math.min(H - 60, Math.max(60, sy + vy * step));
      const cr = E('div', 'bd-crown', '👑');
      cr.style.cssText = `left:${sx}px;top:${r.top + 20}px`;
      L.append(cr);
    }
    cake.classList.add('go'); put(cx, cy, 0.66);
  });
  later(4000, () => {                            // puflash: o'yinchidan tort tomonga shamol
    const w = E('div', 'bd-wind', '💨'), ang = Math.atan2(cy - sy, cx - sx);
    w.style.cssText = `left:${(sx + cx) / 2}px;top:${(sy + cy) / 2 - 22}px;--r:${(ang * 180 / Math.PI + 180).toFixed(0)}deg`;
    if (seat) L.append(w);
    sfx.puff();
  });
  later(4450, () => {                            // shamlar o'chdi: tutun, salyut, hamma xursand
    cake.classList.add('out'); hap('heavy');
    sparks(cx, cy - 20, 18, 120); emoAll('happy', 5200);
    if (seat) burst(seat, '🎉', 'salute', 10);
  });
  later(5300, () => sparks(W * 0.22, tb.top + 10, 16, 110));
  later(6000, () => sparks(W * 0.78, tb.top + 30, 16, 110));
  later(6800, () => sparks(mx, Math.max(70, tb.top - 30), 20, 130));
  later(7700, () => sparks(W * 0.26, tb.bottom + 10, 14, 100));
  later(8400, () => sparks(W * 0.74, tb.bottom, 14, 100));
  if (G) {                                       // sovg'a qutisi o'yinchining ustiga tushadi, silkinadi va ochiladi
    const gb = E('div', 'bd-gbox', '🎁');
    later(5600, () => { gb.style.cssText = `left:${sx}px;top:${sy}px`; L.append(gb); hap('medium'); });
    later(7100, () => { gb.classList.add('open'); sparks(sx, sy, 24, 140); hap('heavy'); ban.classList.add('g'); if (seat) burst(seat, '✨', 'salute', 10); });
    later(8900, () => sparks(mx, my, 18, 120));
  }
  later(G ? 12600 : 10200, () => L.classList.add('bye'));
  later(G ? 13400 : 11000, () => L.remove());
}
// «Ideya avtorı»: bot egasi o'yinga g'oya bergan o'yinchiga rahmat aytadi. Shu stoldagi hammada: chiroq paydo bo'lib, o'yinchining oldiga
// boradi va yonadi; undan rol belgilari uchib chiqib, tepadagi tasmaga qo'nadi (g'oyaning o'zi — shu tasma); ixtiyoriy sovg'a.
function idea(d) {
  document.querySelectorAll('.bday').forEach(e => e.remove());
  const L = E('div', 'bday idea'), W = innerWidth, H = innerHeight, rnd = (a, b) => a + Math.random() * (b - a), later = (ms, fn) => setTimeout(() => { if (L.isConnected) fn(); }, ms);
  const COL = ['#ffd34d', '#fff3b0', '#ffb347', '#ffffff', '#7dd3fc', '#ffe066'];
  const sparks = (x, y, n, r) => {
    for (let i = 0; i < n; i++) {
      const a = 2 * Math.PI * i / n + rnd(-0.2, 0.2), k = rnd(0.55, 1) * r, e = E('i', 'bd-sp');
      e.style.cssText = `left:${x}px;top:${y}px;background:${COL[i % COL.length]};--dx:${(Math.cos(a) * k).toFixed(0)}px;--dy:${(Math.sin(a) * k).toFixed(0)}px`;
      L.append(e); setTimeout(() => e.remove(), 1300);
    }
  };
  const G = d.gift, ban = E('div', 'bd-ban'), gifts = E('div', 'bd-gifts');
  ban.append(E('b', null, '💡 ' + t('idea_title') + ' 💡'), E('span', null, d.name || ''), E('small', null, t('idea_what')));
  if (G) { gifts.append(E('em', null, '🎁 ' + t('bday_gift')), E('i', null, '💰 +' + G.coins), E('i', null, '💎 +' + G.gems), E('i', null, '✦ ' + t('bday_prime', {d: G.prime}))); ban.append(gifts); }
  const bulb = E('div', 'id-bulb');
  bulb.append(E('u'), E('span', null, '💡'));
  const put = (x, y, k) => { bulb.style.transform = `translate(${x.toFixed(0)}px,${y.toFixed(0)}px) scale(${k})`; };
  const tb = (tableEl || scene).getBoundingClientRect(), mx = tb.left + tb.width / 2, my = tb.top + tb.height / 2;   // stol markazi
  ban.style.top = Math.max(60, Math.min(H - (G ? 200 : 140), tb.bottom + 86)) + 'px';      // yozuv stoldan pastda — o'rindiqlarni to'smaydi
  put(mx, my, 0.01);
  L.append(bulb);
  document.body.append(L);
  sfx.turn(); hap('ok');
  later(60, () => put(mx, my, 1.35));                    // o'chiq chiroq stol o'rtasida paydo bo'ladi
  let cx = mx, cy = my, sx = mx, sy = my, seat = null;
  later(1200, () => {                            // chiroq o'yinchining oldiga boradi: o'rindiqdan stol markazi tomonga bir qadam
    seat = seatEls.get(d.uid);
    if (seat && seat.isConnected) {
      const r = seat.getBoundingClientRect();
      sx = r.left + r.width / 2; sy = r.top + r.height / 2;
      let vx = mx - sx, vy = my - sy;
      const len = Math.hypot(vx, vy) || 1, step = Math.max(r.width, r.height) * 0.62 + 44;
      if (len < step) { vx = 0; vy = 1; } else { vx /= len; vy /= len; }
      cx = Math.min(W - 44, Math.max(44, sx + vx * step)); cy = Math.min(H - 60, Math.max(60, sy + vy * step));
    }
    bulb.classList.add('go'); put(cx, cy, 0.8);
  });
  later(2400, () => {                            // chiroq yondi: nur, uchqunlar, yozuv, hamma xursand
    bulb.classList.add('on'); L.append(ban);
    sfx.idea(); hap('heavy'); sparks(cx, cy - 14, 22, 130); emoAll('happy', 6200);
    if (seat) burst(seat, '✨', 'salute', 10);
    for (let i = 0; i < 40; i++) {
      const c = E('i', 'bd-cf');
      c.style.cssText = `left:${rnd(0, 100)}%;background:${COL[i % COL.length]};animation-duration:${rnd(2.8, 5)}s;animation-delay:${rnd(0, 4.5)}s`;
      L.append(c);
    }
  });
  let hx = W / 2, hy = 70;
  later(3300, () => {                            // rol belgilari chiroqdan birma-bir chiqib, tepadagi tasmaga uchadi (tasma yo'q bo'lsa — sarlavha ostiga)
    const chips = [...castEl.children].filter(e => !e.classList.contains('idea'));
    const icons = chips.length ? chips.map(e => e.firstChild.textContent) : ['🎩', '🔫', '🕵️', '💉', '💃', '👨‍🌾'];
    const hb = (chips.length ? castEl : $('#phase')).getBoundingClientRect(), step = Math.min(250, 2300 / icons.length);
    hx = hb.left + hb.width / 2; hy = hb.top + hb.height / 2;
    icons.forEach((ic, i) => later(i * step, () => {
      const e = E('div', 'id-ic', ic), chip = chips[i] && chips[i].isConnected ? chips[i] : null, to = chip && chip.getBoundingClientRect();
      const tx = to ? to.left + to.width / 2 : hb.left + hb.width * (i + 0.5) / icons.length, ty = to ? to.top + to.height / 2 : hb.bottom + 14;
      e.style.transform = `translate(${cx.toFixed(0)}px,${(cy - 20).toFixed(0)}px) scale(.3)`;
      L.append(e); sfx.pop(i);
      requestAnimationFrame(() => requestAnimationFrame(() => { e.style.transform = `translate(${tx.toFixed(0)}px,${ty.toFixed(0)}px) scale(1.5)`; }));
      setTimeout(() => {                         // qo'ndi: belgi tasmadagi o'rniga «singadi»
        e.classList.add('in');
        if (chip && chip.isConnected) { chip.classList.add('pop'); setTimeout(() => chip.classList.remove('pop'), 720); }
      }, 960);
      setTimeout(() => e.remove(), 1320);
    }));
  });
  later(6700, () => {                            // hammasi joyida: tasma ustida salyut, muallif belgisi (💡) yonadi
    sparks(hx, hy, 20, 110); hap('medium');
    const me = castEl.querySelector('.idea');
    if (me) { me.classList.add('pop'); setTimeout(() => me.classList.remove('pop'), 720); }
  });
  later(7400, () => sparks(W * 0.24, tb.top + 20, 14, 100));
  later(8000, () => sparks(W * 0.76, tb.top + 34, 14, 100));
  if (G) {                                       // sovg'a qutisi o'yinchining ustiga tushadi, silkinadi va ochiladi
    const gb = E('div', 'bd-gbox', '🎁');
    later(7000, () => { gb.style.cssText = `left:${sx}px;top:${sy}px`; L.append(gb); hap('medium'); });
    later(8500, () => { gb.classList.add('open'); sparks(sx, sy, 24, 140); hap('heavy'); ban.classList.add('g'); sfx.win(); if (seat) burst(seat, '✨', 'salute', 10); });
    later(10200, () => sparks(mx, my, 18, 120));
  }
  later(G ? 12600 : 9800, () => L.classList.add('bye'));
  later(G ? 13400 : 10600, () => L.remove());
}
let nightDead = [];
const live = f => f ? 'tts/' + f : null;     // server yasab bergan jonli bo'lak (ism qatnashgan jumla); yo'q bo'lsa — umumiy jumla
function fx(m) {
  const k = m.key, text = fmt(k, m.p);
  if (k === 'ev_morning') {
    news([text], 3800); sfx.morning(); hap('medium');
    nightDead = [];                           // o'limlar shu xabardan keyin darhol keladi — yig'ib, mos jumla aytiladi
    setTimeout(() => {
      if (!nightDead.length) return Narrator.say('nobody');
      // «Tań attı. Qala oyandı, biraq hámme emes.» + har biri uchun «Aybek qaza taptı. Ol doktor edi.»
      Narrator.seq(['morning', ...nightDead.map(live)], nightDead.length === 1 ? 'death1' : 'deaths', true);
    }, 350);
  } else if (k === 'ev_died' || k === 'ev_hunter_shot' || k === 'ev_hanged' || k === 'ev_left_game' || k === 'ev_gone_game') {
    newsAdd(text, 4200); hitSeat(m.p.uid); sfx.death(); hap('heavy');
    emoAll('wow', 2800, m.p.uid);              // kimdir halok bo'ldi — qolganlar hayratda
    if (k === 'ev_died') nightDead.push(m.p.tts);
    if (k === 'ev_hanged') Narrator.seq([live(m.p.tts)], 'hanged');
    if (k === 'ev_hunter_shot') Narrator.seq([live(m.p.tts)]);
  } else if (['ev_nobody', 'ev_saved', 'ev_guarded', 'ev_lucky', 'ev_shield', 'ev_spared', 'ev_nohang', 'ev_immunity', 'ev_hunter_miss', 'ev_accused'].includes(k)) {
    newsAdd(text, 3400);
    if (['ev_nobody', 'ev_saved', 'ev_guarded', 'ev_lucky', 'ev_shield'].includes(k)) emoAll('happy', 2600);
    if (k === 'ev_accused') Narrator.seq([live(m.p.tts)], 'defense');
    else if (k === 'ev_spared') Narrator.seq([live(m.p.tts)], 'spared');
    else if (k === 'ev_nohang') Narrator.say('nohang');
  } else if (k === 'ev_day') setTimeout(() => Narrator.say('day'), 800);
  else if (m.ch === 'dm') { toast(text, 5200); hap('ok'); }
}
function distName(id) { return (DISTRICTS.find(x => x[0] === id) || [])[1] || ''; }
function tableName(o) {                       // ochiq stol nomi: guruh nomi → «Shımbay stolı» → umumiy stol
  if (o && o.title) return o.title;
  const d = o && o.dist ? distName(o.dist) : '';
  return d ? t('tbl_dist', {d}) : t('quick_sub');
}
function goName(o) { return tableName(o) + (o.k > 1 ? ' · ' + o.k : ''); }   // «Shımbay stolı», «Ulıwma stol · 2»
function showTables() { tblWant = true; send({t: 'tables'}); }   // «Boshqa stolga o'tish»: ro'yxat serverdan keladi (jonli holati bilan)
function tblHint() {                          // boshqa stolda bu yerdagidan ko'proq odam kutyaptimi (tugmada ko'rsatiladi: yolg'iz o'tirib qolmasin)
  if (!S || !TABLES || !TABLES.some(r => r.cur && r.code === S.room)) return null;
  const here = S.me && S.phase === 'lobby' ? S.players.filter(p => !p.bot && p.on).length : 0;
  return TABLES.filter(r => !r.cur && r.n > here).sort((a, b) => b.n - a.n)[0] || null;
}
function etaTxt(sec, kEta, kSoon) { return sec > 60 ? t(kEta, {m: Math.ceil(sec / 60)}) : t(kSoon); }   // «taxminan 3 daqiqada» / «tez orada»
function swBtn(btn, cls) {                    // stoldagi «Boshqa stolga o'tish» tugmasi
  const h = tblHint();
  btn('🔁 ' + (h ? goName(h) + ' · ' + t('tbl_wait', {n: h.n}) : t('tbl_switch')), h ? 'pri' : cls, showTables);
}
setInterval(() => { if (S && S.sw && S.pub && (S.phase === 'lobby' || !S.me)) send({t: 'tables'}); }, 6000);   // ishora yangilanib turadi
function tablesSheet() {
  sheet('tables', () => t('tbl_pick'), box => {
    (TABLES || []).forEach(r => {
      const st = r.n ? t('tbl_wait', {n: r.n}) : r.game === 1 ? t('tbl_game', {n: r.kk}) : r.game === 2 ? t('tbl_prac', {n: r.kk}) : t('tbl_idle');
      const row = E('button', 'trow' + (r.cur ? ' cur' : r.n ? ' live' : ''));
      row.append(E('b', 'grow', (r.dist ? '📍 ' : r.title ? '👥 ' : '🌐 ') + goName(r)), E('span', null, r.cur ? t('tbl_cur') : st));
      row.disabled = !!r.cur;
      box.append(act(row, () => { closeSheet(); send({t: 'quick', room: r.code}); }));
    });
    box.append(E('p', 'note', t('tbl_pick_sub')));
  });
}
function lobbyLeft() { return (LOBBY && LOBBY.n > 0) ? Math.max(0, LOBBY.left - (performance.now() - lobbyAt) / 1000) : 0; }
function lobbyTick() {                        // bosh sahifa: «Stolda 3 kishi kutmoqda · 0:42» — jonli
  const b = homeEl.querySelector('.playbtn');
  if (S || !b || !TX) return;
  const pb = homeEl.querySelector('.primebtn'), pq = (LOBBY && LOBBY.prime) || [0, 0, 6];
  if (pb) {
    const ps = Math.ceil(pq[1] - (performance.now() - lobbyAt) / 1000);
    pb.classList.toggle('live', pq[0] > 0);
    pb.querySelector('small').textContent = pq[0] ? (pq[1] > 0 && ps > 0 ? t('prime_qgo', {n: pq[0], s: '0:' + String(ps).padStart(2, '0')}) : t('prime_q', {n: pq[0], m: pq[2]})) : t('prime_q0');
  }
  tourHomeTick();
  if (tourLocked()) {                                  // ochiq turnir ketyapti: oddiy o'yinlar yopiq — tugma turnirga olib boradi
    b.classList.remove('live', 'busy'); b.classList.add('locked', 'stk');
    b.querySelector('b').textContent = '🔒  ' + t('play_locked');
    b.querySelector('small').textContent = t('play_locked_sub');
    return;
  }
  b.classList.remove('locked');
  const left = lobbyLeft(), live = left > 0, sec = Math.ceil(left);
  const game = !live && LOBBY ? (LOBBY.game | 0) : 0;   // tugma olib boradigan stolda o'yin ketyapti: 1 — tomosha, 2 — botlar bilan mashq (kirsa, qayta yig'iladi)
  const go = (LOBBY && LOBBY.go) || {k: 1}, named = go.k > 1 || !!go.dist || !!go.title;   // umumiy stolning o'zi bo'lmasa — tugmada stol nomi yoziladi
  b.classList.toggle('live', live); b.classList.toggle('busy', game > 0); b.classList.toggle('stk', named);
  b.querySelector('b').textContent = (game === 1 ? '👀  ' : '▶  ') + (named ? goName(go) : t(game === 1 ? 'lobby_watch' : live || game ? 'lobby_join' : 'quick'));
  b.querySelector('small').textContent = live ? t('lobby_wait', {n: LOBBY.n, s: Math.floor(sec / 60) + ':' + String(sec % 60).padStart(2, '0')})
    : game === 1 && LOBBY.eta > 0 ? etaTxt(LOBBY.eta - (performance.now() - lobbyAt) / 1000, 'lobby_game_eta', 'lobby_game_soon')
    : game ? t(game === 2 ? 'lobby_prac' : 'lobby_game', {k: LOBBY.k || LOBBY.playing || 0}) : named ? t('tbl_free') : tableName(LOBBY);
  const on = homeEl.querySelector('.c-hero .on');
  if (on && LOBBY) {                                   // onlayn soni hozircha hech kimga yuborilmaydi (server sees_online) — kelmasa, yozuv yashiriladi
    on.style.display = LOBBY.online == null ? 'none' : '';
    if (LOBBY.online != null) on.textContent = '● ' + (LOBBY.playing ? t('lobby_stat', {n: LOBBY.online, k: LOBBY.playing}) : t('online', {n: LOBBY.online}));
  }
  const box = homeEl.querySelector('.mytabs'), tabs = (LOBBY && LOBBY.tabs) || [];
  if (!box) return;
  const sig = JSON.stringify(tabs);
  if (box.dataset.sig === sig) return;                 // o'zgarmagan bo'lsa qayta chizilmaydi (bosilayotgan tugma yo'qolib qolmasin)
  box.dataset.sig = sig; box.textContent = '';
  box.classList.toggle('hide', !tabs.length);
  if (!tabs.length) return;
  box.append(E('small', 'mth', t('my_tables')));
  tabs.forEach(([code, title, n, game]) => {           // o'ynagan guruh stollari: nomi, hozirgi holati; bosilsa — shu stolga o'tiradi
    const r = act(E('button', 'trow' + (n && !game ? ' live' : '')), () => send({t: 'quick', room: code}));
    r.append(E('b', 'grow', '👥 ' + title), E('span', null, game ? t('tbl_game', {n}) : n ? t('tbl_wait', {n}) : t('tbl_idle')));
    box.append(r);
  });
}
setInterval(() => {                           // taymer halqasi
  if (!S) { lobbyTick(); return; }
  const left = S.paused ? Math.max(0, S.left || 0) : endAt ? Math.max(0, (endAt - performance.now()) / 1000) : 0;   // pauza — sanoq turadi
  $('#cTime').textContent = left > 0 ? Math.ceil(left) : '';
  ringEl.style.strokeDasharray = RING;
  ringEl.style.strokeDashoffset = (S.total > 0 && left > 0) ? RING * (1 - left / S.total) : RING;
  const low = left > 0 && left <= 5;
  centerEl.classList.toggle('low', low);
  const mine = S.me && ((S.me.act && !S.me.act.done) || (S.phase === 'vote' && canVote() && !(S.me.id in S.votes)) || (S.phase === 'verdict' && S.me.verdict == null));
  if (low && mine && Math.ceil(left) !== lastBeep) { lastBeep = Math.ceil(left); sfx.tick(); }
  if (lwAt) { if (performance.now() > lwAt) lwAt = 0; renderPrompt(); }
}, 250);

// ------------------------------------------------------------ karta, varaqlar
function showCard() {
  const me = S && S.me;
  if (!me || !me.role) return;
  const r = me.role, evil = isEvil(r), solo = TX.solo.includes(r);
  cardEl.textContent = '';
  const c = E('div', 'card ' + (evil ? 'evil' : solo ? 'solo' : 'good')), f = E('div', 'f');
  f.append(E('div', 'ci', TX.icons[r]), E('div', 'cn', TX.roles[r][0]),
    E('div', 'ct', t(evil ? 'team_mafia' : solo ? 'team_solo' : 'team_civ')), E('div', 'cd', TX.roles[r][1]));
  const mates = evil ? S.players.filter(p => p.id !== me.id && isEvil(p.role)) : [];
  if (mates.length) f.append(E('div', 'cm', t('mates') + ': ' + mates.map(p => p.name + ' ' + TX.icons[p.role]).join(', ')));
  f.append(E('div', 'wm', t('card_wm', {p: (byId(me.id) || ME || {}).name || '', r: S.room || ''})));   // skrinshot kimdan chiqqani ko'rinsin
  c.append(f, E('div', 'bk', '🎭'));
  cardEl.append(c, E('div', 'ch', t('card_hint')), E('button', 'btn pri cok', t('card_ok')));
  cardEl.classList.remove('hide');
  sfx.card(); hap('medium');
}
cardEl.onclick = () => {
  cardEl.classList.add('hide');
  if (S && S.phase === 'roles') send({t: 'seen'});   // o'qib bo'ldi — hamma bosgach tun kutmasdan boshlanadi
};

let sheetFn = null, sheetLock = false;       // sheetLock — yopib bo'lmaydigan oyna (rayon tanlash / rayon guruhiga qo'shilish sharti)
function sheet(kind, title, build, lock) {
  sheetKind = kind; sheetLock = lock === true; sheetFn = () => sheet(kind, title, build, lock);
  const box = sheetEl.firstElementChild, y = box.scrollTop;
  box.textContent = '';
  const h = E('div', 'sh'); h.append(E('b', null, typeof title === 'function' ? title() : title));
  if (!sheetLock) { const x = E('button', 'x', '✕'); x.onclick = closeSheet; h.append(x); }
  box.append(h); build(box);
  sheetEl.classList.remove('hide'); box.scrollTop = y;
}
function reopenSheet() { if (sheetFn) sheetFn(); }
function closeSheet() {
  if (sheetKind === 'ward') { tryLook = null; pending = null; }
  if (sheetKind === 'survey' || sheetKind === 'follow') wantSurvey = false;      // so'rovnomaning o'zi yopildi — qayta ochilmaydi
  sheetKind = ''; sheetFn = null; sheetLock = false; sheetEl.classList.add('hide');
  if (GATE) setTimeout(() => { if (!sheetKind) gateShow(); }, 60);   // shart bajarilmagan — boshqa oyna yopilgach yana shu oyna
  else if (wantSurvey) setTimeout(() => { if (wantSurvey && !sheetKind && !S && PROFILE && PROFILE.survey) showSurvey(); }, 450);   // ?sv=1: boshqa oynalar (tanishtiruv, rayon) yopilgach — so'rovnoma
  else if (wantTasks) setTimeout(() => { if (wantTasks && !sheetKind && !S && PROFILE && PROFILE.tasks) { wantTasks = false; showTasks(); } }, 450);   // ?tk=1: boshqa oynalar yopilgach
}
sheetEl.onclick = e => { if (e.target === sheetEl && !sheetLock) closeSheet(); };
const wide = (box, label, cls, fn) => { const b = E('button', 'btn wide ' + (cls || ''), label); b.onclick = () => { Voice.unlock(); fn(); }; box.append(b); return b; };

function showShop() {
  send({t: 'profile'});
  sheet('shop', () => t('shop'), box => {
    const pr = PROFILE || {coins: 0, items: {}, bonus: false};
    box.append(E('div', 'bal', t('balance') + ': 💰 ' + pr.coins));
    wide(box, t('bonus'), 'pri', () => send({t: 'bonus'})).disabled = !pr.bonus;
    for (const [k, v] of Object.entries(TX.items)) {
      const row = E('div', 'it'), l = E('div', 'il');
      l.append(E('b', null, v[0] + ' ' + v[2]), E('small', null, v[3] + ' · ' + t('have', {n: pr.items[k] || 0})));
      const b = E('button', 'btn', '💰 ' + v[1]);
      b.disabled = pr.coins < v[1]; b.onclick = () => send({t: 'buy', item: k});
      row.append(l, b); box.append(row);
    }
  });
}
function showStats() {
  send({t: 'profile'});
  sheet('stats', () => t('stats'), box => {
    const st = (PROFILE && PROFILE.stats) || {g: 0, w: 0, s: 0, roles: []};
    if (!st.g) { box.append(E('p', 'note', t('st_none'))); return; }
    const g = E('div', 'st');
    [[st.g, 'st_games'], [st.w, 'st_wins'], [st.s, 'st_surv']].forEach(([v, k]) => { const d = E('div'); d.append(E('b', null, v), E('small', null, t(k))); g.append(d); });
    box.append(g);
    st.roles.forEach(([r, n, w]) => { const row = E('div', 'it'); row.append(E('div', 'il', roleName(r)), E('span', 'rl', `${n} · 🏆 ${w}`)); box.append(row); });
  });
}
let introI = 0;
function introSeen() { try { return localStorage.getItem('mafia_intro') === '1'; } catch (e) { return true; } }
function showIntro(from0) {                   // «Qanday o'ynaladi»: 4 qadam — yangi kelgan odamga birinchi kirishda
  if (from0 !== false) introI = 0;
  try { localStorage.setItem('mafia_intro', '1'); } catch (e) {}
  const IC = ['🎭', '🌙', '☀️', '🏆'], FACE = ['think', '', 'wow', 'happy'];
  const steps = oathSeen() ? 4 : 5;            // va'da hali berilmagan bo'lsa — u beshinchi qadam
  sheet('intro', () => t('intro_title') + ' · ' + (introI + 1) + '/' + steps, box => {
    const pic = E('div', 'intro emo-' + FACE[introI] + (introI === 1 ? ' seat sleep' : ''));
    pic.innerHTML = '<span>' + IC[introI] + '</span>' + Char.svg(ME.look);
    box.append(pic, E('div', 'svq ctr', t('intro_' + (introI + 1) + '_t')), E('p', 'rules ctr', t('intro_' + (introI + 1))));
    if (introI < 3) wide(box, t('intro_next'), 'pri', () => { hap('light'); introI++; showIntro(false); });
    else wide(box, t(steps === 5 ? 'intro_next' : 'intro_go'), 'pri', () => { if (oathSeen()) closeSheet(); else showOath(true); });
  });
}
// «mafia_oath2»: avvalgi kalit (mafia_oath) oyna ko'rsatilishi bilan yozilardi, oyna esa holat xabari kelganda darhol yopilib qolardi —
// odamlar va'dani ko'rmagan. Endi faqat «Wáde beremen» bosilganda yoziladi; sessiyada bir marta so'raladi.
let oathAsked = false;
function oathSeen() { try { return localStorage.getItem('mafia_oath2') === '1'; } catch (e) { return true; } }
function showOath(last) {                         // halol o'yin qoidalari: rolni ko'rsatmaslik, skrinshot yo'q, arvoh jim
  oathAsked = true;
  sheet('oath', () => t('oath_t') + (last === true ? ' · 5/5' : ''), box => {
    box.append(E('div', 'rules', t('oath')));
    wide(box, t('oath_ok'), 'pri', () => { try { localStorage.setItem('mafia_oath2', '1'); } catch (e) {} hap('ok'); closeSheet(); if (GATE) gateShow(); else if (!distAsked && PROFILE && PROFILE.district && !PROFILE.district.id) { distAsked = true; showDistrict(); } });
  });
}
function showRules() {
  sheet('rules', () => t('rules'), box => {
    wide(box, t('intro_btn'), '', showIntro);
    box.append(E('div', 'rules', t('rules_text')));
    Object.keys(TX.roles).forEach(r => { const row = E('div', 'it'), l = E('div', 'il'); l.append(E('b', null, roleName(r)), E('small', null, TX.roles[r][1])); row.append(l); box.append(row); });
  });
}
function nextLang() {
  const ks = Object.keys(TX.langs);
  send({t: 'lang', lang: ks[(ks.indexOf(TX.lang) + 1) % ks.length]});
}
function leave() {
  const hot = S && S.me && S.me.alive && !['lobby', 'over'].includes(S.phase) && !S.practice;   // reytingli o'yinni tashlab ketish — mag'lubiyat
  const idle = !S || ['lobby', 'over'].includes(S.phase);
  confirmBox(t(hot ? 'leave_q_rated' : idle ? 'leave_q0' : 'leave_q'), ok => { if (ok) { closeSheet(); send({t: 'leave'}); } });
}
function showMenu() {
  sheet('menu', () => t('menu'), box => {
    if (S && S.me && S.me.role) wide(box, t('my_role'), '', () => { closeSheet(); showCard(); });
    wide(box, '⚙️ ' + t('settings'), '', showSettings);
    wide(box, t('ward'), '', showWard);
    wide(box, t('shop'), '', showShop);
    wide(box, t('rules'), '', showRules);
    if (S) wide(box, t('leave'), 'red', leave);
  });
}
// ------------------------------------------------------------ yakun animatsiyasi (30.11.2026, Nauka: «o'yin tugaganda stol o'rtasida aniq
// ko'rinadigan animatsiya: yutganlar alohida, hammaning roli ko'rsatilib 10 soniya tursin, keyin «Jáne oynaw» tugmasi chiqsin»)
const FIN_HOLD = 10000;
let finEl = null, finT = 0;
function finClose() {
  clearTimeout(finT);
  if (finEl) { finEl.remove(); finEl = null; if (S && S.phase === 'over') renderPrompt(); }   // oyna yopildi — tugmalar pastda
}
function finale() {
  if (!S || S.phase !== 'over') return;
  finClose();
  const Z = S, me = Z.me, w = Z.winner, won = !!(me && w && Z.winners.includes(me.id));
  newsEl.classList.add('hide');                // «Tań attı» kabi xabarlar yakun ustida chiqmasin
  const ov = E('div', 'fin ' + (w ? 'w-' + w : 'w-none') + (won ? ' iwon' : me && w ? ' ilost' : ''));
  // 1) bayroq: qaysi tomon yutdi, o'zim yutdimmi
  const ban = E('div', 'fban');
  ban.append(E('div', 'fic', w === 'mafia' ? '🔪' : w === 'maniac' ? '🩸' : w === 'jester' ? '🤡' : w ? '🏆' : '🎭'),
    E('b', null, w ? t('fin_' + w) : t('res_end')), E('small', null, me && w ? t(won ? 'res_win' : 'res_lose') : w ? t('ev_win_' + w).replace(/^\S+\s/, '') : t('ev_idle')));
  ov.append(ban);
  // 2) o'yinchilar: avval yutganlar (toj bilan), keyin qolganlar — kartalar birin-ketin ochilib, roli ko'rinadi
  const grid = E('div', 'fgrid'), wn = Z.players.filter(p => Z.winners.includes(p.id)), ls = Z.players.filter(p => !Z.winners.includes(p.id));
  let k = 0;
  const cardOf = (p, win) => {
    const c = E('div', 'fcard' + (win ? ' fw' : ' fl') + (me && p.id === me.id ? ' fme' : '') + (p.alive ? '' : ' fdead'));
    c.style.animationDelay = (0.7 + k * 0.16).toFixed(2) + 's';
    const av = E('div', 'fav'); av.append(avatar(p)); if (win) av.append(E('i', 'fcrown', '👑'));
    const rl = E('div', 'frole', p.role ? roleName(p.role) : '?'); rl.style.animationDelay = (1.0 + k * 0.16).toFixed(2) + 's';
    c.append(av, E('div', 'fnm', numOf(p) + p.name), rl);
    k++;
    return c;
  };
  if (wn.length) { grid.append(E('div', 'fsec fsw', '👑 ' + t('winners'))); wn.forEach(p => grid.append(cardOf(p, true))); }
  if (ls.length) { grid.append(E('div', 'fsec', wn.length ? t('fin_rest') : t('fin_all'))); ls.forEach(p => grid.append(cardOf(p, false))); }
  ov.append(grid);
  // 3) o'zimning natijam (reyting, XP, tanga, turnir ochkosi)
  const r = me && me.result;
  if (r && !Z.practice) {
    const bits = [];
    if (r.tour) bits.push('ELO ' + r.tour.v + ' (' + (r.tour.d > 0 ? '+' : '') + r.tour.d + ')');
    if (r.rating) bits.push((r.rating > 0 ? '+' : '') + r.rating + ' ' + t('fin_rating'));
    if (r.xp) bits.push('+' + r.xp + ' XP');
    if (r.coins) bits.push('+' + r.coins + ' 💰');
    if (bits.length) { const fr = E('div', 'fres', bits.join(' · ')); fr.style.animationDelay = (1.2 + k * 0.16).toFixed(2) + 's'; ov.append(fr); }
  }
  // 4) 10 soniya — pastda to'lib boradigan chiziq, keyin tugmalar
  const bar = E('div', 'fbar'), fill = E('i'); fill.style.animationDuration = FIN_HOLD + 'ms'; bar.append(fill);
  const btns = E('div', 'fbtns hide'), b = (label, cls, fn) => btns.append(act(E('button', 'btn ' + (cls || ''), label), fn));
  if (Z.mode === 'tour') { b('📊 ' + t('tour_table'), 'pri', showTour); b(t('tour_exit'), '', () => send({t: 'again'})); }
  else if (me && Z.mode === 'prime') b(t('prime_again'), 'pri', () => send({t: 'again'}));
  else if (me && (Z.host === me.id || Z.pub)) b(t('again'), 'pri', () => send({t: 'again'}));
  else if (!me && Z.pub) b('▶ ' + t('quick'), 'pri', () => send({t: 'again'}));
  b(t('fin_res'), '', showOver);
  b('✕', 'ico', finClose);
  ov.append(bar, btns);
  // konfetti: yutgan tomon rangida
  if (w) for (let i = 0; i < 36; i++) {
    const f = E('i', 'fconf'); f.style.left = (Math.random() * 100).toFixed(1) + '%';
    f.style.animationDelay = (0.3 + Math.random() * 1.6).toFixed(2) + 's'; f.style.animationDuration = (2.2 + Math.random() * 1.8).toFixed(2) + 's';
    f.style.setProperty('--r', Math.round(Math.random() * 720 - 360) + 'deg'); f.style.setProperty('--x', Math.round(Math.random() * 80 - 40) + 'px');
    if (i % 3 === 0) f.classList.add('c2'); else if (i % 3 === 1) f.classList.add('c3');
    if (NYON() && i % 2 === 0) { f.className = 'fconf fsnow'; f.textContent = '❄'; }      // bayram: qor parchalari
    ov.append(f);
  }
  scene.append(ov); finEl = ov;
  renderPrompt();                              // pastdagi tugmalar ham 10 soniyadan keyin
  finT = setTimeout(() => {
    if (finEl !== ov) return;
    btns.classList.remove('hide'); bar.classList.add('hide');
  }, FIN_HOLD);
}
function showOver() {                          // yakun: natija, mukofotlar, o'yinchilar
  if (!S || S.phase !== 'over') return;
  const Z = S;                                 // o'yin tugagan paytdagi holat: oyna stol qayta yig'ilganda ham shu bilan chiziladi
  const me = Z.me, won = me && Z.winners.includes(me.id), r = (me && me.result) || null;
  if (!FRIENDS) send({t: 'friends'});
  sheet('over', () => '', box => {
    const head = E('div', 'ovh ' + (!Z.winner || !me ? 'end' : won ? 'win' : 'lose'));
    head.append(E('div', 'ovi', !Z.winner || !me ? '🎭' : won ? '🏆' : '💀'), E('div', 'ovt', !Z.winner || !me ? t('res_end') : t(won ? 'res_win' : 'res_lose')),
      E('div', 'ovs', Z.winner ? t('ev_win_' + Z.winner).replace(/^\S+\s/, '') : t('ev_idle')));
    if (Z.why && Z.why.c) head.append(E('div', 'ovw', '⚖️ ' + t('why_mafia', Z.why)));   // nega tugadi: tiriklar soni (mafiya tinchlardan kam emas)
    box.append(head);
    if (r && !Z.practice) {
      const tiles = E('div', 'tiles');
      const tile = (cls, big, small) => { const d = E('div', 'tile ' + cls); d.append(E('b', null, big), E('small', null, small)); tiles.append(d); };
      tile('t1', (r.rating > 0 ? '+' : '') + r.rating, t('res_rating', {r: r.new_rating}));
      tile('t2', '+' + r.xp, t('res_xp'));
      tile('t3', '+' + r.coins + (r.pro ? ' ×2' : ''), t('res_coins'));
      if (r.tour) tile('t4 elo', (r.tour.d > 0 ? '+' : '') + r.tour.d, t('tour_res', {v: r.tour.v}));
      if (r.elo) tile('t4 elo ' + (r.elo.color || ''), r.elo.v == null ? '✦' : (r.elo.d > 0 ? '+' : '') + r.elo.d, r.elo.v == null ? t('elo_res_cal', {n: r.elo.n, c: r.elo.cal}) : t('elo_res', {v: r.elo.v}));
      box.append(tiles);
      (r.quests || []).forEach(q => box.append(E('div', 'gain', '✅ ' + t('res_quest', {q: t('q_' + q, {n: ''}).replace(/\s+/g, ' ')}))));
      if (r.lvl_up) box.append(E('div', 'gain', t('res_lvl', {n: r.lvl_up})));
      else if (r.chest) box.append(E('div', 'gain', t('res_chest')));
      if (r.guess !== undefined) box.append(E('div', 'gain' + (r.guess ? '' : ' no'), r.guess ? t('guess_ok', {n: r.guess_coins || 0}) : t('guess_bad')));
      if (r.ref_coins) box.append(E('div', 'gain', t('res_refcoins', {n: r.ref_coins})));
    } else if (Z.practice) box.append(E('div', 'note', t('res_practice')));
    if (me && PROFILE && SHOP) wide(box, t('ward_go', {c: PROFILE.coins}), '', () => { closeSheet(); showWard(); });   // tangaga nima olish mumkin
    if (Z.pub && Z.left > 0) box.append(E('div', 'note ctr', t('next_game', {s: QUICK[3] || 60})));
    if (me && PROFILE && PROFILE.survey) wide(box, t(svKey('sv_over'), {n: PROFILE.survey.reward}), '', showSurvey);
    if (me && won && canStory()) wide(box, t('story_btn'), 'pri', shareStory);               // g'alabani Telegram Stories'ga qo'yish
    if (me && Z.winner) wide(box, t('share_game'), '', () => share(won ? 'win' : 'play'));   // do'stlarga ulashish (taklif havolasi bilan)
    if (me && PROFILE && PROFILE.can_notify && !PROFILE.notify) {       // keyingi o'yinga chaqirish uchun rozilik
      const nb = wide(box, t('notify_ask'), '', () => { send({t: 'notify', on: true}); toast(t('notify_on')); nb.remove(); });
    }
    const fr = FRIENDS ? FRIENDS.list.map(x => x.id) : [];
    Z.players.forEach(p => {
      const row = E('div', 'it' + (Z.winners.includes(p.id) ? ' w' : '') + (Z.winner ? (Z.winners.includes(p.id) ? ' emo-happy' : ' emo-sad') : '')), l = E('div', 'il');
      l.append(nameEl('b', '', p, (Z.winners.includes(p.id) ? '🏆 ' : '') + numOf(p)), E('small', null, (p.role ? roleName(p.role) : '') + (p.alive ? '' : ' ☠️')));
      row.append(avatar(p), l);
      if (!p.bot) { row.firstChild.onclick = l.onclick = () => showPlayer(p.id, p); row.classList.add('tapr'); }
      if (me && !p.bot && p.id !== me.id && !fr.includes(p.id)) {
        const b = E('button', 'btn', t('add_friend')); b.onclick = () => { hap('light'); send({t: 'friend_add', id: p.id}); b.disabled = true; };
        row.append(b);
      }
      box.append(row);
    });
    if (me && (Z.host === me.id || Z.pub)) wide(box, t('again'), 'pri', () => { if (S && S.phase === 'over') send({t: 'again'}); else closeSheet(); });
    wide(box, t('to_table'), '', closeSheet);
    wide(box, t('leave'), '', () => { closeSheet(); send({t: 'leave'}); });
  });
}
// ------------------------------------------------------------ chaqiruv va ulashish
// Yangi Telegram'da (Bot API 8.0+) — bot tayyorlagan rasmli, tugmali karta (shareMessage); bo'lmasa — oddiy havola va matn.
let shareLast = null, shareT = 0;
const canRich = () => !!(tg && tg.shareMessage && tg.isVersionAtLeast && tg.isVersionAtLeast('8.0'));
function plainShare(link, text) {
  if (!link) return;
  if (tg) { try { tg.openTelegramLink('https://t.me/share/url?url=' + encodeURIComponent(link) + '&text=' + encodeURIComponent(text)); return; } catch (e) {} }
  if (navigator.clipboard) navigator.clipboard.writeText(link).then(() => toast('🔗 ' + link), () => toast(link, 6000)); else toast(link, 6000);
}
function share(kind) {                       // kind: table (shu stolga), ref (do'stni chaqirish), win / play (natijani ulashish)
  const table = kind === 'table' && S;
  const link = table ? (INVITE || (new URL('.', location.href).href + '?room={code}')).replace('{code}', S.room) : (REFLINK || new URL('.', location.href).href);
  const text = t(table ? 'invite_text' : kind === 'win' ? 'share_win' : kind === 'play' ? 'share_play' : 'ref_text');
  shareLast = {url: link, text};
  clearTimeout(shareT);
  if (!canRich()) return plainShare(link, text);
  send({t: 'share', kind, rich: true});
  shareT = setTimeout(() => { shareT = 0; plainShare(link, text); }, 2500);       // server javob bermasa — oddiy havola
}
function onShare(d) {
  if (!shareT) return;                        // kechikkan javob: oddiy havola allaqachon ochilgan
  clearTimeout(shareT); shareT = 0;
  shareLast = {url: d.url, text: d.text};
  if (d.id && canRich()) { try { tg.shareMessage(d.id); return; } catch (e) {} }
  plainShare(d.url, d.text);
}
const invite = () => share('table');
// G'alabani Telegram Stories'ga qo'yish (Bot API 7.8+): tik rasm va matn; Premium foydalanuvchida — do'st chaqirish havolasi bilan tugma
// (havolali hikoyani faqat Premium qo'ya oladi). Telegram o'z oynasini ochadi — joylash-joylamaslikni odam o'zi hal qiladi.
const STORY_IMG = 'img/story-win.jpg?v=1';
const canStory = () => !!(tg && tg.shareToStory && tg.isVersionAtLeast && tg.isVersionAtLeast('7.8'));
function shareStory() {
  const bot = ((REFLINK || '').match(/t\.me\/([^?\/]+)/) || [])[1], u = tg.initDataUnsafe && tg.initDataUnsafe.user;
  const p = {text: t('story_text', {bot: bot ? '@' + bot : ''}).replace(/[:\s]+$/, '')};      // bot nomi noma'lum bo'lsa — oxiridagi «:» qolmaydi
  if (u && u.is_premium && REFLINK) p.widget_link = {url: REFLINK, name: t('card_btn_play').replace(/^\S+\s/, '').slice(0, 48)};
  try { tg.shareToStory(new URL(STORY_IMG, location.href).href, p); send({t: 'story'}); } catch (e) { share('win'); }
}
// Reklama topshiriqlari (28.11.2026): bio'ga shaxsiy havola (bot har kuni tekshiradi), story uchun shaxsiy rasm, taklif kartasi,
// havola orqali kelgan do'stlar. Mukofotlar va holat — PROFILE.tasks (server meta.tasks_view).
function copyText(s) {
  const ok = () => toast(t('tk_copied'));
  const old = () => { const i = E('textarea'); i.value = s; document.body.append(i); i.select(); try { document.execCommand('copy'); ok(); } catch (e) {} i.remove(); };
  try { if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(s).then(ok, old); else old(); } catch (e) { old(); }
}
function showTasks() {
  sheet('tasks', () => '🎯 ' + t('tk_title'), box => {
    const k = PROFILE && PROFILE.tasks;
    if (!k) return;
    box.append(E('p', 'note', t('tk_sub')));
    if (!k.ok) box.append(E('div', 'tklock', '🔒 ' + t('tk_locked_sub', {n: k.need, g: k.games})));
    const b = k.bio, bs = b.st || (b.today ? 'done' : b.on ? 'wait' : 'none');
    // bugungi yig'indi: qaysi kunlik topshiriq bajarildi (30.11.2026, Nauka: «orınlandı belgileri bolsın»)
    const daily = [['📝', b.today], ['📸', k.story.today], ['📨', k.card.today]], sum = E('div', 'tksum');
    sum.append(E('b', 'grow', t('tk_sum', {k: daily.filter(x => x[1]).length, n: daily.length})));
    daily.forEach(([ic, ok]) => sum.append(E('span', 'tkdot' + (ok ? ' ok' : ''), ic)));
    box.append(sum);
    const head = (ic, title, st) => { const h = E('div', 'row'); h.append(E('b', 'grow', ic + ' ' + title), E('span', 'chip tkst-' + st, t('tk_st_' + st))); return h; };
    // 1) bio: tugma yo'q — bot havolani o'zi topadi; bugungi tasodifiy tekshiruvlar belgilari
    const c1 = card('c-task tk-' + bs);
    c1.append(head('📝', t('tk_bio'), bs === 'off' ? 'none' : bs), E('small', null, t('tk_bio_sub', {n: b.gems, e: b.every, b: b.bonus})));
    const stTxt = {none: t('tk_bio_none'), off: t('tk_bio_offst', {m: b.off || 3}), late: t('tk_bio_latest'), fail: t('tk_bio_failst'),
      wait: t('tk_bio_waitst', {k: b.ck || 0, c: b.of || 3}), done: t('tk_bio_donest')}[bs];
    if (k.ok && stTxt) c1.append(E('div', 'tkstat', stTxt));
    if (b.marks && b.marks.length) {
      const row = E('div', 'tkcks');
      b.marks.forEach((m, i) => {
        const x = E('div', 'tkck ' + (m === '-' ? 'skip' : m));
        x.append(E('b', null, {ok: '✅', no: '❌', wait: '⏳', '-': '➖'}[m] || '⏳'), E('span', null, t('tk_ck', {i: i + 1})), E('small', null, (b.win || [])[i] || ''));
        row.append(x);
      });
      c1.append(row);
    }
    if (b.streak) {
      const bar = E('div', 'bar'), fill = E('i'), r = b.streak % b.every;
      fill.style.width = Math.round(100 * (r || (b.today ? b.every : 0)) / b.every) + '%'; bar.append(fill);
      c1.append(E('small', 'tkst', t('tk_streak', {d: b.streak, r: b.every - r})), bar);
    }
    const steps = E('div', 'tksteps');
    const step = (n, txt) => { const r = E('div', 'tkstep'); r.append(E('i', null, String(n)), E('span', null, txt)); steps.append(r); return r; };
    step(1, t('tk_bio_s1'));
    (b.texts || []).forEach(x => { const r = E('div', 'row tkbio'); r.append(E('code', 'grow', x), act(E('button', 'btn', t('tk_copy')), () => copyText(x))); steps.append(r); });
    step(2, t('tk_bio_s2'));
    step(3, t('tk_bio_s3'));
    c1.append(steps);
    const info = E('div', 'tkinfo');
    info.append(E('b', null, t('tk_rnd_t')), E('span', null, t('tk_rnd', {c: b.of || 3, w: (b.win || []).join(', '), n: b.gems, m: b.off || 3})));
    c1.append(info);
    // 2) story, 3) taklif kartasi, 4) do'stlar
    const c2 = card('c-task'), sb = act(E('button', 'btn wide ' + (k.story.today ? 'dark' : 'pri'), t('tk_story_btn')), storyTask);
    c2.append(head('📸', t('tk_story'), k.story.today ? 'done' : 'none'), E('small', null, t('tk_story_sub', {n: k.story.gems})), sb);
    if (!canStory()) { sb.disabled = true; c2.append(E('small', 'note', t('tk_story_old'))); }
    const c3 = card('c-task'), cb = act(E('button', 'btn wide ' + (k.card.today ? 'dark' : 'pri'), t('tk_card_btn')), () => { share('ref'); if (k.ok) send({t: 'task_card'}); });
    c3.append(head('📨', t('tk_card'), k.card.today ? 'done' : 'none'), E('small', null, t('tk_card_sub', {n: k.card.coins})), cb);
    const c4 = card('c-task'), h4 = E('div', 'row');
    h4.append(E('b', 'grow', '🤝 ' + t('tk_ref')), E('span', 'chip', '+' + k.ref.gems + ' 💎'));
    c4.append(h4, E('small', null, t('tk_ref_sub', {g: k.ref.gems, c: k.ref.coins, p: k.ref.prime})), E('b', 'tkref', t('tk_ref_row', {n: k.ref.came, m: k.ref.done})));
    if (REFLINK) c4.append(act(E('button', 'btn wide', t('ref_link_btn')), showRefLink));
    box.append(c1, c2, c3, c4);
  });
}
// Story rasmi: 1080×1920, personaj (bezaklari bilan), ism, daraja, g'alaba/o'yin/reyting va chaqiruv. Telegram yuqori va pastki
// qismlarini o'z tugmalari bilan yopadi — muhim narsalar o'rtada (y 280–1650).
function storyImage() {
  const W = 1080, H = 1920, cv = document.createElement('canvas'), x = cv.getContext('2d'), pr = PROFILE || {}, st = pr.stats || {g: 0, w: 0};
  cv.width = W; cv.height = H;
  const F = (w, px) => w + ' ' + px + 'px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
  const rr = (X, Y, w, h, r) => { x.beginPath(); x.moveTo(X + r, Y); x.arcTo(X + w, Y, X + w, Y + h, r); x.arcTo(X + w, Y + h, X, Y + h, r); x.arcTo(X, Y + h, X, Y, r); x.arcTo(X, Y, X + w, Y, r); x.closePath(); };
  let g = x.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, '#070b24'); g.addColorStop(0.5, '#1c0b35'); g.addColorStop(1, '#3b0913'); x.fillStyle = g; x.fillRect(0, 0, W, H);
  let seed = 11; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 160; i++) { x.globalAlpha = 0.3 + rnd() * 0.7; x.fillStyle = '#fff'; x.fillRect(rnd() * W, rnd() * H * 0.62, rnd() < 0.15 ? 4 : 2, rnd() < 0.15 ? 4 : 2); }
  x.globalAlpha = 1;
  g = x.createRadialGradient(860, 300, 20, 860, 300, 260); g.addColorStop(0, 'rgba(254,243,199,.95)'); g.addColorStop(0.35, 'rgba(254,243,199,.9)'); g.addColorStop(0.37, 'rgba(254,243,199,.18)'); g.addColorStop(1, 'rgba(254,243,199,0)');
  x.fillStyle = g; x.fillRect(560, 0, 520, 600);
  x.fillStyle = '#05060f';                                      // shahar
  let bx = 0; while (bx < W) { const w = 70 + rnd() * 110, h = 140 + rnd() * 260; x.fillRect(bx, 1920 - h - 120, w, h + 120); for (let wy = 1920 - h - 90; wy < 1880; wy += 46) for (let wx = bx + 14; wx < bx + w - 20; wx += 34) if (rnd() < 0.28) { x.fillStyle = 'rgba(253,224,71,.55)'; x.fillRect(wx, wy, 14, 20); x.fillStyle = '#05060f'; } bx += w + 6; }
  g = x.createRadialGradient(540, 760, 40, 540, 760, 460); g.addColorStop(0, 'rgba(220,38,38,.55)'); g.addColorStop(1, 'rgba(220,38,38,0)'); x.fillStyle = g; x.fillRect(0, 280, W, 960);
  x.textAlign = 'center';
  x.fillStyle = '#fbbf24'; x.shadowColor = 'rgba(0,0,0,.6)'; x.shadowBlur = 18; x.font = F('900', 132); x.fillText('MAFIYA', W / 2, 330);
  x.shadowBlur = 0; x.fillStyle = '#fde68a'; x.font = F('600', 44); x.fillText('Qaraqalpaqsha', W / 2, 395);
  const name = (ME && ME.name || '').slice(0, 22), bot = ((REFLINK || '').match(/t\.me\/([^?\/]+)/) || [])[1] || 'Mafiakkbot';
  const draw = img => {
    if (img) x.drawImage(img, 230, 420, 620, 620);
    x.fillStyle = '#fff'; x.font = F('800', 76); x.fillText(name, W / 2, 1125);
    x.fillStyle = '#c4b5fd'; x.font = F('600', 42); x.fillText(t('lvl', {n: pr.lvl || 1}) + ' · ' + t('league', {l: t('lg_' + (pr.league || 'bronze'))}), W / 2, 1185);
    [[st.w, t('tk_story_w')], [st.g, t('tk_story_g')], [pr.rating || 500, t('tk_story_r')]].forEach(([v, l], i) => {
      const X = 110 + i * 300; rr(X, 1235, 260, 190, 34); x.fillStyle = 'rgba(255,255,255,.1)'; x.fill(); x.strokeStyle = 'rgba(251,191,36,.6)'; x.lineWidth = 3; x.stroke();
      x.fillStyle = '#fbbf24'; x.font = F('900', 80); x.fillText(String(v), X + 130, 1345); x.fillStyle = '#e5e7eb'; x.font = F('600', 36); x.fillText(l, X + 130, 1398);
    });
    x.fillStyle = '#fff'; x.shadowColor = 'rgba(220,38,38,.9)'; x.shadowBlur = 30; x.font = F('900', 100); x.fillText(t('tk_story_call'), W / 2, 1515); x.shadowBlur = 0;
    x.fillStyle = '#cbd5e1'; x.font = F('600', 36); x.fillText(t('tk_story_find'), W / 2, 1580);
    rr(190, 1600, 700, 110, 55); x.fillStyle = '#2aabee'; x.fill();
    x.fillStyle = '#fff'; x.font = F('800', 54); x.fillText('@' + bot, W / 2, 1674);
  };
  return new Promise((ok, bad) => {
    const fin = () => cv.toBlob(b => b ? ok(b) : bad(new Error('blob')), 'image/jpeg', 0.88);
    const img = new Image();
    img.onload = () => { draw(img); fin(); };
    img.onerror = () => { draw(null); fin(); };
    const FACE = '<style>.e-closed,.e-dead,.m-talk,.m-idle,.m-sad,.m-fear,.m-angry,.m-wow,.m-think,.x-sweat,.x-anger,.x-tear{display:none}.e-open,.m-happy{display:inline}</style>';   // rasmda sahifa CSS'i yo'q — kulib turgan yuz
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(Char.svg(ME && ME.look).replace('<svg ', '<svg width="620" height="620" ').replace(/^(<svg[^>]*>)/, '$1' + FACE));
  });
}
function storyTask() {
  if (!canStory()) return toast(t('tk_story_old'));
  toast(t('tk_story_wait'), 1500);
  const h = {'Content-Type': 'image/jpeg'};
  if (tg && tg.initData && tg.initData !== 'fake') h['X-Init-Data'] = tg.initData;
  if (qs.get('dev')) h['X-Dev-Uid'] = qs.get('dev');
  storyImage().then(blob => fetch('story_up', {method: 'POST', headers: h, body: blob})).then(r => r.json()).then(d => {
    if (!d || !d.ok) throw new Error('up');
    const bot = ((REFLINK || '').match(/t\.me\/([^?\/]+)/) || [])[1], u = tg.initDataUnsafe && tg.initDataUnsafe.user;
    const p = {text: t('tk_story_text', {bot: bot ? '@' + bot : ''}).trim()};
    if (u && u.is_premium && REFLINK) p.widget_link = {url: REFLINK, name: t('card_btn_play').replace(/^\S+\s/, '').slice(0, 48)};
    tg.shareToStory(new URL(d.url, location.href).href, p);
    if (d.gems) toast(t('tk_story_ok', {n: d.gems}));
  }).catch(() => toast(t('tk_story_err')));
}
// Telefon ekraniga belgi qo'shish (Bot API 8.0+): holat Telegramdan so'raladi; qo'shilgan yoki qurilma qo'llamasa — taklif chiqmaydi.
let HS = '', hsSeen = false, hsHide = false;  // '' — hali so'ralmagan; unsupported / unknown / added / missed; hsHide — shu safar yopildi
const canHS = () => !!(tg && tg.addToHomeScreen && tg.checkHomeScreenStatus && tg.isVersionAtLeast && tg.isVersionAtLeast('8.0'));
const hsNo = () => { try { return +(localStorage.getItem('mafia_hs_no') || 0); } catch (e) { return 0; } };
function hsCheck() {
  if (!canHS()) { HS = 'unsupported'; return; }
  try { tg.checkHomeScreenStatus(st => { HS = st || 'unknown'; if (!S) renderHome(); }); } catch (e) { HS = 'unsupported'; }
}
function hsAdd() { send({t: 'hs', ev: 'tap'}); try { tg.addToHomeScreen(); } catch (e) {} }
function hsCard() {                           // bosh sahifadagi taklif: 3 ta o'yindan keyin, ko'pi bilan ikki marta yopilguncha
  const pr = PROFILE || {};
  if (hsHide || !canHS() || !(HS === 'unknown' || HS === 'missed') || !(pr.stats && pr.stats.g >= 3) || hsNo() >= 2) return null;
  if (!hsSeen) { hsSeen = true; send({t: 'hs', ev: 'shown'}); }
  const c = card('c-ntf row c-hs'), l = E('div', 'grow');
  l.append(E('b', null, t('hs_title')), E('small', null, t('hs_sub')));
  c.append(l, act(E('button', 'btn pri', t('hs_btn')), hsAdd), act(E('button', 'btn hsx', '✕'), () => { hsHide = true; try { localStorage.setItem('mafia_hs_no', hsNo() + 1); } catch (e) {} renderHome(); }));
  return c;
}
function showRefLink() {                      // do'st chaqirish havolasi nusxa olinadigan ko'rinishda (Instagram bio / Stories uchun)
  if (!REFLINK) return;
  sheet('reflink', () => '🔗 ' + t('ref_link_title'), box => {
    const inp = E('input', 'reflink'); inp.readOnly = true; inp.value = REFLINK; inp.onclick = () => inp.select();
    box.append(inp, E('p', 'note', t('ref_link_hint')));
    wide(box, t('ref_copy'), 'pri', () => {
      const ok = () => toast(t('ref_copied'));
      const old = () => { try { inp.select(); document.execCommand('copy'); ok(); } catch (e) {} };
      try { if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(REFLINK).then(ok, old); else old(); } catch (e) { old(); }
    });
  });
}
function refWeek() {                          // haftalik do'st chaqirish musobaqasi: sovrinlar, beshlik, o'zining natijasi
  const w = PROFILE && PROFILE.ref_week;
  if (!w) return null;
  const c = card('c-rw'), head = E('div', 'row'), wl = w.left || 0, pz = E('div', 'rwp'), foot = E('div', 'row rwf');
  head.append(E('b', 'grow', t('rw_title')), E('span', 'chip', t('week_left', {d: Math.floor(wl / 86400), h: Math.floor(wl % 86400 / 3600)})));
  (w.prizes || []).forEach((x, i) => pz.append(E('span', 'tag', t('rw_prize', {i: i + 1, d: x[0], g: x[1]}))));
  c.append(head, E('small', null, t('rw_sub', {n: w.need})), pz);
  if ((w.top || []).length) w.top.forEach((r, i) => {
    const row = E('div', 'rwr');
    row.append(E('span', 'pl', ['🥇', '🥈', '🥉'][i] || (i + 1) + '.'), nameEl('span', 'grow', {name: r[0]}), E('b', null, t('rw_row', {n: r[1]})));
    c.append(row);
  });
  else c.append(E('div', 'note', t('rw_empty')));
  foot.append(E('span', 'grow', t('rw_me', {n: w.me || 0})), act(E('button', 'btn pri', t('share')), shareRef));
  c.append(foot);
  return c;
}
// ------------------------------------------------------------ bosh sahifa: 5 bo'lim (O'yin, Reyting, Do'stlar, Do'kon, Profil)
const TAB_ICON = {
  play: '<path d="M4 11.5 12 4l8 7.5V20a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z"/>',
  top: '<path d="M6 20V11M12 20V4M18 20v-6"/>',
  friends: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.5-4 3-6 6.5-6s6 2 6.5 6M16 5.2a3.5 3.5 0 0 1 0 5.6M18 14.5c2 .8 3.2 2.6 3.5 5.5"/>',
  shop: '<path d="M5 8h14l-1 12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1zM9 8V6a3 3 0 0 1 6 0v2"/>',
  me: '<circle cx="12" cy="8" r="4"/><path d="M4 21c.6-4.5 3.6-7 8-7s7.4 2.5 8 7"/>',
};
const card = (cls, ...kids) => { const c = E('div', 'crd ' + cls); c.append(...kids.filter(Boolean)); return c; };
const act = (el, fn) => { el.onclick = () => { Voice.unlock(); hap('light'); fn(); }; return el; };
const shareRef = () => share('ref');
function refBanner() {
  const b = card('c-ref row'), l = E('div', 'grow');
  l.append(E('b', null, '🎁 ' + t('ref_title')), E('small', null, t('ref_sub')));
  b.append(l, act(E('button', 'btn dark', t('share')), shareRef));
  return b;
}
// Instagram (02.12.2026): @the_mafiakk ga obuna — sovg'asiz (Meta qoidasi obuna evaziga qiymatli narsa berishni taqiqlaydi);
// kamida 3 o'yin o'ynaganlardan bir marta «hafta qahramoni bo'lsangiz, ko'rsataylikmi?» so'raladi, keyin sozlamalarda o'zgartiradi
function igCard() {
  const pr = PROFILE || {}, ig = pr.ig;
  if (!ig || !ig.url) return null;
  const c = card('c-ig'), top = E('div', 'row'), l = E('div', 'grow');
  l.append(E('b', null, t('ig_title')), E('small', null, t('ig_sub')));
  top.append(E('span', 'igic', '📸'), l, act(E('button', 'btn pri', t('ig_btn')), () => { send({t: 'ig_open'}); openLink(ig.url); }));
  c.append(top);
  if (ig.ok == null && ((pr.stats || {}).g || 0) >= 3) {
    const ask = E('div', 'igask');
    ask.append(E('small', null, t('ig_ask')), act(E('button', 'btn dark', t('ig_yes')), () => setIg(true)), act(E('button', 'btn dark', t('ig_no')), () => setIg(false)));
    c.append(ask);
  }
  return c;
}
function setIg(on) { hap('light'); send({t: 'ig_ok', on}); toast(t(on ? 'ig_ok_on' : 'ig_ok_off')); }
function tabPlay(B) {
  const pr = PROFILE || {};
  const ak = aksCard();                              // aksiya: eng tepada, katta — lekin turnir paytida «Oynaw» va turnir blokidan keyin
  const tourOn = !!(TOURV && TOURV.kind === 'open' && ['reg', 'run'].includes(TOURV.state) && TOURV.start);   // (Qatnasıw / Tayarman ko'rinib tursin)
  if (ak && !tourOn) B.append(ak);
  // --- 1) o'yin zonasi: salom + onlayn, katta «Oynaw» (qayerga borishi va holati yozilgan), yonida qo'shimcha yo'llar
  const zone = card('c-hero c-play'), head = E('div', 'row'), ht = E('div', 'grow'), art = E('div', 'hart');
  const onl = E('span', 'on', pr.online == null ? '' : '● ' + t('online', {n: pr.online || 1}));
  if (pr.online == null) onl.style.display = 'none';
  ht.append(E('b', null, t('hi', {n: ME.name.split(' ')[0]})), onl);
  art.innerHTML = Char.svg(ME.look); act(art, showWard);
  head.append(ht, art);
  const play = act(E('button', 'playbtn'), () => tourLocked() ? showTour() : send({t: 'quick'}));   // bitta tugma: qaysi stolga olib borishini server tanlaydi (LOBBY.go); turnir paytida — turnir oynasi
  play.append(E('b', null, '▶  ' + t('quick')), E('small', null, t('quick_sub')));
  let pplay = null;
  if (pr.pro > 0 && PRIME_ON) {                      // faqat Prime o'yinchiga: umumiy Prime navbati (holati lobbyTick da yangilanadi)
    pplay = act(E('button', 'playbtn primebtn'), () => send({t: 'prime'}));
    pplay.append(E('b', null, t('prime_play')), E('small', null, t('prime_q0')));
  }
  const chips = E('div', 'pchips');
  const chip = (label, fn, cls) => chips.append(act(E('button', 'pchip' + (cls ? ' ' + cls : ''), label), fn));
  const dv = pr.district || {id: 0};
  if (DISTRICTS.length) chip('📍 ' + (dv.id ? (dv.other ? t('dist_other') : dv.name) : t('dist_pick_btn')), showDistrict, dv.id ? '' : 'warn');
  if (PRIV) chip('🪑 ' + t('with_friends'), () => send({t: 'create'}));        // do'stlar bilan yopiq stol
  if (pr.can_notify) chip(t(pr.notify ? 'ntf_chip_on' : 'ntf_chip_off'), () => { send({t: 'notify', on: !pr.notify}); toast(t(pr.notify ? 'notify_off' : 'notify_on')); }, pr.notify ? 'on' : '');
  chip(t('intro_btn'), showIntro);
  const lim = pr.limit;                              // kunlik o'yin vaqti cheklangan o'yinchi: bugun qancha qolgani (mektep rejimi — o'yin vaqti)
  const limEl = lim ? [E('small', 'limnote' + (lim.over ? ' over' : ''), limNote(lim))] : [];
  const tho = tourHome();                            // ochiq turnir: «Oynaw» ning yonida (pastida) — hammaga ko'rinib turadi
  zone.append(head, play, ...(tho ? [tho] : []), ...(pplay ? [pplay] : []), ...limEl, E('div', 'mytabs hide'), chips);
  B.append(zone);
  if (ak && tourOn) B.append(ak);
  if (NYON() && NYI) B.append(nyCard());
  const igc = igCard();
  if (igc) B.append(igc);
  if (pr.picks > 0) {                                // aksiya: bayram kiyimlarini tanlash huquqi qolgan
    const c = act(card('c-nys row c-picks'), () => { wardTab = 'ny'; wardFlt = 'all'; showWard(); }), l = E('div', 'grow');
    l.append(E('b', null, t('picks_title', {n: pr.picks})), E('small', null, t('picks_sub')));
    c.append(l, E('span', 'btn gold', t('picks_btn')));
    B.append(c);
  }
  // --- 2) bugun: kunlik bonus, sandiq va vazifalar bitta ixcham kartada
  const td = card('c-quest c-today'), th = E('div', 'row');
  const bn = E('button', 'btn ' + (pr.bonus ? 'pri' : 'dark'), t(pr.bonus ? 'bonus_get' : 'bonus_got'));
  bn.disabled = !pr.bonus; act(bn, () => send({t: 'bonus'}));
  th.append(E('b', 'grow', '📅 ' + t('today')), bn);
  td.append(th);
  const tk = pr.tasks;                               // reklama topshiriqlari: bugun olinmagan mukofot bo'lsa — belgi
  if (tk) { const tb = act(E('button', 'btn wide tkbtn' + (tk.ok && !(tk.bio.today && tk.story.today && tk.card.today) ? ' pri' : ''), t('tk_home')), showTasks); td.append(tb); }
  if (pr.chests) {
    const cr = E('div', 'row chestrow');
    cr.append(E('span', 'grow', '📦 ' + t('chest') + ' — ' + t('chest_sub', {n: pr.chests})), act(E('button', 'btn pri', t('chest_open')), () => send({t: 'chest'})));
    td.append(cr);
  }
  (pr.quests || []).forEach(x => {                   // kunlik vazifalar
    const r = E('div', 'q' + (x.done ? ' done' : '')), bar = E('div', 'bar'), fill = E('i');
    fill.style.width = Math.round(100 * x.prog / x.goal) + '%'; bar.append(fill);
    const top = E('div', 'row');
    top.append(E('span', 'grow', (x.done ? '✅ ' : '') + t('q_' + x.key, {n: x.goal})), E('span', 'rw2', x.done ? '' : '💰 ' + x.reward), E('span', 'pg', x.prog + '/' + x.goal));
    r.append(top, bar); td.append(r);
  });
  if (pr.quests) td.append(E('small', null, t('q_all')));
  B.append(td);
  // --- 3) aylanuvchi joy: bir vaqtda bitta karta, yon tomonga suriladi (so'rovnoma, ism, do'st taklifi, PRO)
  const promo = E('div', 'promo');
  if (DISTRICTS.length && !dv.id) {                  // rayon tanlanmagan — birinchi navbatda shu
    const c = card('c-ref row'), l = E('div', 'grow');
    l.append(E('b', null, t('dist_pick')), E('small', null, t('dist_pick_sub')));
    c.append(l, act(E('button', 'btn dark', t('dist_pick_btn')), showDistrict));
    promo.append(c);
  } else if (dv.invite) {                            // rayonning rasmiy guruhi bog'langan — qo'shilishga taklif
    const c = card('c-ref row'), l = E('div', 'grow');
    l.append(E('b', null, t('dist_join', {d: dv.name})), E('small', null, t('dist_join_sub')));
    c.append(l, act(E('button', 'btn dark', t('dist_join_btn')), () => openTg(dv.invite)));
    promo.append(c);
  }
  if (pr.survey && (pr.survey.all || (pr.stats && pr.stats.g > 0))) {     // so'rovnoma: bir marta, mukofot bilan (odatda o'ynab ko'rganlarga; «all» — hammaga, birinchi o'rinda)
    const c = card('c-chest row c-sv'), l = E('div', 'grow');
    l.append(E('b', null, t(svKey('sv_card'))), E('small', null, t(svKey('sv_card_sub'), {n: pr.survey.reward})));
    c.append(l, act(E('button', 'btn dark', t('sv_btn')), showSurvey));
    promo[pr.survey.all ? 'prepend' : 'append'](c);
  }
  if (pr.say && pr.say.on && !pr.say.name) {         // boshlovchi ismni taniy olmadi — o'yinchi o'zi yozadi (bor ism sozlamalarda tuzatiladi)
    const sc = act(card('c-ntf row'), showSayName), sl = E('div', 'grow');
    sl.append(E('b', null, t('sn_title')), E('small', null, t('sn_none')));
    sc.append(sl, E('span', 'snb', '✏️'));
    promo.append(sc);
  }
  const hs = hsCard();
  if (hs) promo.append(hs);
  const tb = pr.tour;
  if (tb && (tb.state !== 'none' || tb.soon) && !(tb.kind === 'open' && ['reg', 'run', 'done'].includes(tb.state))) {     // rayonlar turniri (ochiq turnir — yuqorida, «Oynaw» yonida)
    const c = act(card('c-tour row'), showTour), l = E('div', 'grow');
    if (tb.kind === 'open') l.append(E('b', null, t('to_title') + (tb.test ? ' 🧪' : '')), E('small', null, tb.state === 'run' ? t('to_card_run', {n: tb.round})
      : tb.start ? t('to_card_wait', {c: tb.count, t: dur(tb.left)}) : t('to_card_reg', {c: tb.count, m: tb.need})));
    else l.append(E('b', null, t('tour_title') + (tb.test ? ' 🧪' : '')), E('small', null, t('tour_card_' + tb.state, {n: tb.round}) + (tb.left ? ' · ' + t(tb.state === 'none' ? 'tour_in' : 'tour_left', {t: dur(tb.left)}) : '')));
    c.append(l, E('span', 'btn pri', t('tour_open')));
    promo[tb.state === 'none' ? 'append' : 'prepend'](c);
  }
  promo.append(refBanner());
  if ((pr.supporters || []).length) {               // o'yin rivojiga hissa qo'shganlar (summa ko'rsatilmaydi) — bosilsa profili ochiladi
    const c = card('c-sup'), l = E('div', 'suph'), row = E('div', 'suprow');
    l.append(E('b', null, t('sup_title')), E('small', null, t('sup_sub')));
    pr.supporters.forEach(x => { const a = act(E('div', 'supp'), () => showPlayer(x.id, x)); a.append(avatar(x), nameEl('small', '', x)); row.append(a); });
    c.append(l, row);
    promo.append(c);
  }
  {                                                  // Prime: holati yoki nima berishi (Stars yopiq bo'lsa — adminga yozish)
    const pro = act(card('c-pro row'), showPro), pl = E('div', 'grow');
    pl.append(E('b', null, '✦ ' + t('pro_title')), E('small', null, pr.pro > 0 ? t('pro_active', {d: Math.ceil(pr.pro / 86400)}) : t('pro_sub')));
    pro.append(pl, E('span', 'btn pri', SHOP.pay ? t('pro_from', {s: Math.min(...SHOP.plans.map(x => x[1]))}) : '›'));
    promo.append(pro);
  }
  if (promo.children.length > 1) promo.classList.add('many');
  B.append(promo);
}
function tabTop(B) {
  const pr = PROFILE || {};
  if (!TOP || TOP.kind !== topKind) send({t: 'top', kind: topKind});
  const head = E('div', 'row'), wl = (TOP && TOP.week_left) || pr.week_left || 0;
  head.append(E('h2', 'grow', t('league', {l: t('lg_' + (pr.league || 'bronze'))})), E('span', 'chip', t('week_left', {d: Math.floor(wl / 86400), h: Math.floor(wl % 86400 / 3600)})));
  const seg = E('div', 'seg');
  [['week', 'top_week'], ['friends', 'top_friends'], ['all', 'top_all'], ...(PRIME_ON ? [['prime', 'top_prime']] : []), ['dist', 'top_dist']].forEach(([k2, lab]) => seg.append(act(E('button', topKind === k2 ? 'on' : '', t(lab)), () => { topKind = k2; TOP = null; renderHome(); })));
  B.append(head, seg);
  setTimeout(() => { const on = seg.querySelector('.on'); if (on) seg.scrollLeft = on.offsetLeft - seg.offsetLeft - (seg.clientWidth - on.offsetWidth) / 2; }, 0);   // tanlangan yorliq ko'rinib tursin
  if (!TOP || TOP.kind !== topKind) return;
  if (topKind === 'dist') {                           // rayonlar reytingi: shu oyning g'alabalari bo'yicha; rayonni bossa — sahifasi ochiladi
    B.append(E('p', 'note', t('dtop_head', {t: dur(TOP.left)})));
    if (!TOP.mine || !DISTRICTS.some(x => x[0] === TOP.mine)) B.append(act(E('button', 'btn pri wide', '📍 ' + t('dtop_pick')), showDistrict));
    TOP.rows.forEach((r, i) => {
      const row = act(E('div', 'lrow tapr drow' + (r.d === TOP.mine ? ' me' : '')), () => showDist(r.d)), l = E('div', 'grow');
      l.append(E('b', null, r.name + (r.d === TOP.mine ? ' · ' + t('dtop_mine') : '')), E('small', null, t('dtop_sub', {p: r.players, g: r.games}) + (r.medals[0] + r.medals[1] + r.medals[2] ? ' · ' + '🥇'.repeat(Math.min(3, r.medals[0])) + '🥈'.repeat(Math.min(2, r.medals[1])) + '🥉'.repeat(Math.min(2, r.medals[2])) : '')));
      row.append(E('span', 'rk', ['🥇', '🥈', '🥉'][i] && r.wins ? ['🥇', '🥈', '🥉'][i] : i + 1), l, E('span', 'vl', '🏆 ' + r.wins));
      B.append(row);
    });
    return;
  }
  const val = r => topKind === 'week' ? r.wpts : topKind === 'prime' ? r.elo : r.rating, rows = TOP.rows;
  if (!rows.length) { B.append(E('p', 'empty', t(topKind === 'prime' ? 'top_prime_empty' : 'top_empty'))); return; }
  const pod = E('div', 'podium');
  [1, 0, 2].forEach(i => {                              // shohsupa: 2 — 1 — 3
    const r = rows[i], c = E('div', 'pd p' + (i + 1));
    if (r) { c.append(avatar(r), nameEl('span', 'pn', r), Object.assign(E('div', 'ps'), {innerHTML: '<b>' + (i + 1) + '</b><small>' + val(r) + '</small>'})); act(c, () => showPlayer(r.id, r)); }
    pod.append(c);
  });
  B.append(pod);
  rows.slice(3).forEach((r, i) => {
    const row = act(E('div', 'lrow tapr' + (r.id === ME.id ? ' me' : '')), () => showPlayer(r.id, r));
    row.append(E('span', 'rk', i + 4), avatar(r), nameEl('b', 'grow', r), E('span', 'lv', t('lvl', {n: r.lvl})), E('span', 'vl' + (topKind === 'prime' ? ' elo ' + r.color : ''), val(r)));
    B.append(row);
  });
  const mine = rows.findIndex(r => r.id === ME.id);
  if (mine >= 0) B.append(E('p', 'note ctr', t('your_rank', {n: mine + 1})));
}
function tabFriends(B) {
  if (!FRIENDS) { send({t: 'friends'}); }
  B.append(E('h2', null, t('tab_friends')), refBanner());
  if (REFLINK) B.append(act(E('button', 'btn wide reflinkbtn', t('ref_link_btn')), showRefLink));
  const rw = refWeek();
  if (rw) B.append(rw);
  if (!FRIENDS) return;
  const row = (f, btns) => { const r = E('div', 'lrow'), l = act(E('div', 'grow tapr'), () => showPlayer(f.id, f)); l.append(nameEl('b', '', f), E('small', f.on ? 'on' : '', t('lvl', {n: f.lvl}) + ' · ' + t(f.busy ? 'fr_busy' : f.on ? 'fr_on' : 'fr_off'))); r.append(act(avatar(f), () => showPlayer(f.id, f)), l, ...btns); return r; };
  if (FRIENDS.req.length) {
    B.append(E('h3', null, t('fr_req')));
    FRIENDS.req.forEach(f => B.append(row(f, [act(E('button', 'btn pri', t('fr_ok')), () => send({t: 'friend_add', id: f.id})), act(E('button', 'btn', '✕'), () => send({t: 'friend_del', id: f.id}))])));
  }
  if (!FRIENDS.list.length) {
    const e = E('div', 'empty');
    e.append(E('div', 'big', '🤝'), E('b', null, t('fr_empty')), E('small', null, t('fr_empty_sub')));
    B.append(e, act(E('button', 'btn pri wide', t('fr_call')), shareRef));
    return;
  }
  FRIENDS.list.forEach(f => B.append(row(f, [
    act(E('button', 'btn pri', t('fr_invite')), () => { inviteAfter = f.id; send({t: 'create'}); }),
    act(E('button', 'btn', '✕'), () => confirmBox(t('fr_del') + '?', ok => ok && send({t: 'friend_del', id: f.id}))),
  ])));
}
function tabShop(B) {
  B.append(E('h2', null, t('tab_shop')));
  const pr = PROFILE || {}, on = pr.pro > 0, pc = act(card('c-prime'), showPro), perks = E('div', 'pperks');
  (TX.T.pr_perks_short || []).forEach(x => perks.append(E('span', null, x)));
  pc.append(E('div', 'pbadge', '✦ PRIME'), E('b', null, on ? t('pro_active', {d: Math.ceil(pr.pro / 86400)}) : t('pr_head')), perks,
    E('button', 'btn gold wide', on ? t('pr_more') : t('pr_get')));
  const item = (cls, ic, a, b, fn) => { const c = act(card('row big ' + cls), fn), l = E('div', 'grow'); l.append(E('b', null, a), E('small', null, b)); c.append(E('span', 'ic', ic), l, E('span', 'go', '›')); B.append(c); };
  if (NYON() && NYI && (SHOP.ny || []).length) item('c-nys', '🎄', t('shop_ny'), t('shop_ny_sub'), () => { wardTab = 'ny'; wardFlt = 'all'; showWard(); });
  B.append(pc);
  item('c-a', '👕', t('shop_reg'), t('shop_reg_sub'), () => { wardFlt = 'coins'; showWard(); });
  item('c-pro', '✦', t('shop_prime'), t('shop_prime_sub'), () => { wardFlt = 'prime'; showWard(); });
  item('c-b', '🃏', t('shop_cards'), t('shop_cards_sub'), showShop);
  item('c-chest', '💎', t('shop_gems'), t('shop_gems_sub2'), showPacks);
}
function tabMe(B) {
  const pr = PROFILE || {stats: {g: 0, w: 0}}, st = pr.stats;
  const pc = card('c-hero prof'), art = E('div', 'hart'), l = act(E('div', 'grow'), () => showHelp('lvl')), bar = E('div', 'bar'), fill = E('i');
  art.innerHTML = Char.svg(ME.look); act(art, showWard);
  fill.style.width = Math.round(100 * (pr.xp || 0) / (pr.need || 100)) + '%'; bar.append(fill);
  l.append(E('h2', pr.pro > 0 ? 'prime' : null, (pr.pro > 0 ? '✦ ' : '') + ME.name), ...(titleOf(ME.look) ? [E('div', 'ttl', '🏷 ' + titleOf(ME.look))] : []), E('small', null, t('lvl', {n: pr.lvl || 1}) + ' · ' + t('league', {l: t('lg_' + (pr.league || 'bronze'))}) + ((pr.district && pr.district.name) ? ' · 📍 ' + pr.district.name : '')), bar, E('small', null, t('xp', {a: pr.xp || 0, b: pr.need || 100})));
  pc.append(art, l, act(E('button', 'gear', '⚙️'), showSettings));
  const tiles = E('div', 'tiles');
  [[pr.rating || 500, t('rating'), () => showHelp('rating')], [(st.g ? Math.round(100 * st.w / st.g) : 0) + '%', t('winrate'), showStats], [st.g, t('games'), showStats]]
    .forEach(([a, b, fn]) => { const d = act(E('div', 'tile tap'), fn); d.append(E('b', null, a), E('small', null, b)); tiles.append(d); });
  const tags = E('div', 'ptags left');               // maqom: Prime (necha kun qoldi), olmos, qo'llab-quvvatlovchi darajasi — har birida tushuntirish
  tags.append(act(E('span', 'tag' + (pr.pro > 0 ? ' prime' : ''), pr.pro > 0 ? t('prime_badge') + ' · ' + t('pro_pack', {d: Math.ceil(pr.pro / 86400)}) : '✦ Prime'), showPro));
  tags.append(act(E('span', 'tag gem', '💎 ' + (pr.gems || 0)), () => showHelp('gems')));
  if (pr.elo) tags.append(act(eloTag(pr.elo), () => showHelp('elo')));
  if (pr.tier) tags.append(act(E('span', 'tag t' + pr.tier, t('tier_' + pr.tier)), () => showHelp('tier')));
  B.append(pc, tags, tiles, E('h3', null, t('ach')));
  const ag = E('div', 'achs'), AI = ACH_ICON;
  (pr.ach_all || []).forEach(k2 => { const a = E('div', 'ach' + ((pr.ach || []).includes(k2) ? ' on' : '')); a.append(E('span', null, AI[k2] || '🏅'), E('small', null, t('ach_' + k2))); ag.append(a); });
  const g3 = E('div', 'grid3');
  [['⚙️ ' + t('settings'), showSettings], [t('stats'), showStats], [t('rules'), showRules]].forEach(([label, fn]) => g3.append(act(E('button', 'btn', label), fn)));
  B.append(ag, g3);
  if (ADMIN) B.append(act(E('button', 'btn pri wide', '⚙️ Iyesi paneli'), showPanel));   // faqat bot egasiga
}
// ------------------------------------------------------------ sozlamalar, tushuntirishlar
let DISTRICTS = [], OTHER = 99, distAsked = false;   // rayonlar ro'yxati (serverdan); rayon so'rovi sessiyada bir marta o'zi ochiladi
let BIG = false;                              // katta yozuv (chat, ko'rsatma, ismlar) — shu qurilmada saqlanadi
try { BIG = localStorage.getItem('mafia_big') === '1'; } catch (e) {}
app.classList.toggle('bigtxt', BIG);
function setBig(on) { BIG = on; app.classList.toggle('bigtxt', on); try { localStorage.setItem('mafia_big', on ? '1' : '0'); } catch (e) {} }
function swRow(box, label, sub2, on, fn) {    // sozlama qatori: yozuv + almashtirgich
  const r = act(E('div', 'it swrow'), fn), l = E('div', 'il');
  l.append(E('b', null, label));
  if (sub2) l.append(E('small', null, sub2));
  r.append(l, E('span', 'sw' + (on ? ' on' : '')));
  box.append(r);
}
function openTg(url) {                         // Telegram havolasi (guruh taklifi) — ilovadan chiqmasdan ochiladi
  if (tg && tg.openTelegramLink && /^https:\/\/t\.me\//.test(url)) { try { tg.openTelegramLink(url); return; } catch (e) {} }
  window.open(url, '_blank');
}
function mkOpen(mk) { return t(mk.tmr ? 'mk_open_tmr' : 'mk_open', {t: mk.open}); }
function limNote(lim) {                        // bosh sahifadagi qator: mektep rejimi (yopiq — qachon ochiladi) yoki kunlik daqiqalar
  const mk = lim.mk;
  if (mk && mk.blk) return '🏫 ' + mkOpen(mk);
  if (lim.mins) return lim.over ? t('limit_home_over') : t('limit_home', {m: Math.ceil(lim.left / 60)});
  return mk ? t('mk_home', {a: mk.a, b: mk.b}) : '';
}
function onLimit(d) {                          // kunlik o'yin vaqti cheklovi (bot egasi alohida o'yinchiga qo'yadi) va mektep rejimi: tugasa — tushuntirish oynasi
  if (PROFILE) PROFILE.limit = (d.mins || d.mk) ? d : null;
  if (!S) renderHome();
  if (!d.mins && !d.mk) { if (sheetKind === 'limit') closeSheet(); return; }
  const cert = d.why === 'cert', mk = d.mk && d.mk.blk ? d.mk : null;
  if (d.over || mk) {
    sheet('limit', () => mk ? '🏫 ' + t('mk_title') : '⏳ ' + t('limit_title'), box => {
      if (mk) box.append(E('p', 'limtxt', t(mk.blk === 'lesson' ? 'mk_lesson' : 'mk_night', {t: mk.night})), E('p', 'note ctr', mkOpen(mk)));
      else box.append(E('p', 'limtxt', t(cert ? 'limit_cert' : 'limit_plain')), E('p', 'note ctr', t('limit_over', {n: d.mins})));
      wide(box, t('limit_ok'), 'pri', closeSheet);
    });
    hap('warn');
  } else if (d.hello && d.mins) toast(t(cert ? 'limit_hello_cert' : 'limit_hello', {n: d.mins, m: Math.ceil(d.left / 60)}), 7000);
  else if (d.hello && d.mk) toast(t('mk_home', {a: d.mk.a, b: d.mk.b}), 6000);
}
let pmAsked = false;                           // «botga ruxsat» so'rovi shu kirishda o'zi bir marta ochilgan
const canAskWrite = () => !!(tg && tg.requestWriteAccess && (!tg.isVersionAtLeast || tg.isVersionAtLeast('6.9')));
const openBot = () => { if (GATE && GATE.bot) openTg('https://t.me/' + GATE.bot + '?start=pm'); };   // bot chati: Start bosilsa ham ruxsat beriladi
let pmPending = 0;                             // Telegram ruxsat oynasi ochiq (javobi kutilmoqda): ikkinchi so'rov yuborilmaydi — kutubxona xato beradi
function askWrite() {                          // Telegram'ning o'z oynasi (Bot API 6.9+): «botga xabar yuborishga ruxsat»; eski ilovada — bot chati ochiladi (Start)
  if (canAskWrite()) {
    if (Date.now() - pmPending < 15000) return;
    try {
      pmPending = Date.now();
      tg.requestWriteAccess(ok => { pmPending = 0; if (ok) send({t: 'gate_check', quiet: 1}); else toast(t('gate_pm_no')); });
      return;
    } catch (e) { pmPending = 0; }
  }
  openBot();
}
function gateShow() {                          // shart oynasi: yopib bo'lmaydi; stolda o'tirgan o'yinchiga ko'rsatilmaydi
  if (!GATE || (S && S.me) || ['intro', 'oath', 'survey', 'follow'].includes(sheetKind)) return;   // so'rovnoma ustiga chiqmaydi — u yopilgach chiqadi (closeSheet)
  if (wantSurvey && !S && PROFILE && PROFILE.survey) return showSurvey();   // botdagi «Sorawnama» tugmasidan kelgan: avval so'rovnoma (bu stolga o'tirish emas), shart oynasi — undan keyin
  if (GATE.need === 'start') {                 // bot bu odamga yoza olmaydi (Start bosilmagan): Telegram'ning o'z ruxsat oynasi so'raladi
    sheet('gate', () => t('gate_pm_title'), box => {
      box.append(E('p', 'rules', t('gate_pm_sub')));
      wide(box, t('gate_pm_allow'), 'pri', askWrite);
      if (canAskWrite() && GATE.bot) wide(box, t('gate_pm_open'), 'dark', openBot);      // Telegram oynasi chiqmasa ham yo'l bor
      wide(box, t('gate_pm_check'), '', () => send({t: 'gate_check'}));
    }, true);
    if (!pmAsked) { pmAsked = true; setTimeout(() => { if (GATE && GATE.need === 'start') askWrite(); }, 400); }   // birinchi marta o'zi so'raydi
    return;
  }
  if (GATE.need === 'district') return showDistrict(true);
  sheet('gate', () => t('gate_grp_title', {d: GATE.name}), box => {
    box.append(E('p', 'rules', t('gate_grp_sub')));
    wide(box, t('gate_grp_join'), 'pri', () => openTg(GATE.invite));
    wide(box, t('gate_grp_check'), '', () => send({t: 'gate_check'}));
    if (!(PROFILE && PROFILE.district && PROFILE.district.left > 0)) wide(box, t('gate_change'), 'dark', () => showDistrict(true));
  }, true);
}
function showDistrict(lock) {                  // rayon tanlash: birinchisi erkin, keyin 30 kunda bir marta. lock — shart rejimi (yopilmaydi)
  lock = lock === true && !!GATE;
  const dv = (PROFILE && PROFILE.district) || {id: 0, left: 0};
  if (dv.id && dv.left > 0) { toast(t('dist_wait', {n: Math.max(1, Math.round(dv.left / 86400))})); return; }
  sheet('district', () => t('dist_title'), box => {
    box.append(E('p', 'rules', t(lock && !dv.id ? 'gate_dist_sub' : 'dist_sub')));
    const g = E('div', 'dgrid'), pick = id => { send({t: 'district', id}); if (!lock) closeSheet(); };   // shart rejimida server javobi oynani o'zi almashtiradi
    DISTRICTS.forEach(([id, name]) => g.append(act(E('button', 'btn' + (dv.id === id ? ' on' : ''), name), () => pick(id))));
    g.append(act(E('button', 'btn dark' + (dv.other ? ' on' : ''), t('dist_other')), () => pick(OTHER)));
    box.append(g);
    if (lock && GATE.need === 'group') wide(box, t('close'), '', gateShow);
  }, lock);
}
function showSettings() {
  sheet('settings', () => '⚙️ ' + t('settings'), box => {
    const pr = PROFILE || {};
    swRow(box, t('set_sound'), '', Voice.sound, () => { Voice.setSound(!Voice.sound); reopenSheet(); });
    swRow(box, t('set_music'), '', Music.on, () => { Music.setOn(!Music.on); reopenSheet(); });
    swRow(box, t('set_narr'), '', Narrator.on, () => { Narrator.setOn(!Narrator.on); reopenSheet(); });
    swRow(box, t('set_big'), t('set_big_sub'), BIG, () => { setBig(!BIG); reopenSheet(); });
    if (NYI && NYI.on) swRow(box, t('set_ny'), t('set_ny_sub'), !nyOff, () => {
      nyOff = !nyOff; try { localStorage.setItem('mafia_ny', nyOff ? '0' : '1'); } catch (e) {} nyApply(); reopenSheet();
    });
    if (pr.can_notify) swRow(box, t('notify'), t('notify_sub'), !!pr.notify, () => { send({t: 'notify', on: !pr.notify}); toast(t(pr.notify ? 'notify_off' : 'notify_on')); });
    if (pr.ig) swRow(box, t('set_ig'), t('set_ig_sub'), pr.ig.ok === 1, () => setIg(pr.ig.ok !== 1));
    if (pr.say && pr.say.on) {                       // boshlovchi shu ism bilan ataydi — o'yinchi tuzatishi mumkin
      const r = act(E('div', 'it swrow'), showSayName), l = E('div', 'il');
      l.append(E('b', null, t('sn_title')), E('small', null, pr.say.name ? '«' + pr.say.name + '» · ' + t('sn_note') : t('sn_none')));
      r.append(l, E('span', 'snb', '✏️'));
      box.append(r);
    }
    if (canHS() && HS !== 'unsupported') wide(box, HS === 'added' ? t('hs_done') : t('hs_set'), '', () => { if (HS !== 'added') hsAdd(); });
    if (Object.keys(TX.langs).length > 1) wide(box, t('lang') + ': ' + TX.langs[TX.lang], '', nextLang);
  });
}
function showHelp(k2) {                        // bir gaplik tushuntirish: reyting/liga, daraja, ketma-ket kunlar…
  sheet('help', () => t('help_' + k2 + '_t'), box => {
    box.append(E('div', 'rules', t('help_' + k2)));
    wide(box, t('card_ok'), 'pri', closeSheet);
  });
}
const openLink = url => { try { if (tg && tg.openTelegramLink && /^https:\/\/t\.me\//.test(url)) tg.openTelegramLink(url); else if (tg && tg.openLink) tg.openLink(url); else window.open(url, '_blank'); } catch (e) { window.open(url, '_blank'); } };
function ownerBtn(box, key) {                  // Stars yopiq yoki olinmasa — bot egasiga yozish (ilovada narx va karta ko'rsatilmaydi)
  box.append(E('p', 'note', t(key)));
  if (SHOP.owner) wide(box, t('write_owner'), SHOP.pay ? '' : 'pri', () => openLink(SHOP.owner));
}
// Prime: solishtirish, narx (so'm), 3 qadam va «adminga yozish» (xabar tayyor yoziladi, egasiga bot orqali ham xabar boradi), olmos → Prime
const PLAN_DAYS = {w: 7, m: 30, y: 365};
const som = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
function primeBuy(plan) {
  hap('medium');
  send({t: 'prime_req', plan});
  const msg = t('pr_msg', {d: PLAN_DAYS[plan], s: som((SHOP.som || {})[plan] || 0), id: ME.id});
  const url = SHOP.owner ? SHOP.owner + (/^https:\/\/t\.me\/[A-Za-z0-9_]+$/.test(SHOP.owner) ? '?text=' + encodeURIComponent(msg) : '') : '';
  if (url) openLink(url); else toast(t('pr_noowner'));
}
function gemPrime(box) {                           // 150 💎 → 7 kun Prime (topshiriqlardan yig'ilgan olmos)
  const [n, d] = SHOP.gem_prime || [150, 7], g = PROFILE ? PROFILE.gems || 0 : 0, c = card('c-gp');
  c.append(E('b', null, t('gp_title', {n, d})), E('small', null, t('gp_sub', {g})));
  const b = act(E('button', 'btn wide ' + (g >= n ? 'pri' : 'dark'), t('gp_btn', {n, d})), () => confirmBox(t('gp_ask', {n, d}), ok => ok && send({t: 'gem_prime'})));
  b.disabled = g < n; c.append(b);
  if (g < n && PROFILE && PROFILE.tasks) c.append(act(E('button', 'btn wide', t('tk_home')), showTasks));
  box.append(c);
}
function showPro() {
  sheet('pro', () => '✦ ' + t('pro_title'), box => {
    const pr = PROFILE || {}, ak = aksCard();
    if (ak) box.append(ak);
    if (pr.pro > 0) box.append(E('div', 'gain', t('pro_active', {d: Math.ceil(pr.pro / 86400)})));
    const tb = E('table', 'cmp'), hd = E('tr');
    hd.append(E('th'), E('th', null, t('cmp_free')), E('th', 'p', '✦ Prime'));
    tb.append(hd);
    (TX.T.cmp_rows || []).forEach(([a, b, c]) => { const r = E('tr'); r.append(E('td', null, a), E('td', null, b), E('td', 'p', c)); tb.append(r); });
    box.append(tb, E('h3', null, t('pr_how')), E('div', 'steps', t('pr_steps')));
    ['w', 'm', 'y'].forEach(id => {
      const row = E('div', 'plan' + (id === 'm' ? ' best' : '')), l = E('div', 'il');
      l.append(E('b', null, t('plan_' + id) + ' · ' + t('plan_days', {d: PLAN_DAYS[id]})), E('small', null, som((SHOP.som || {})[id] || 0) + ' ' + t('som')));
      row.append(l, act(E('button', 'btn gold', t('pr_buy')), () => primeBuy(id)));
      box.append(row);
    });
    box.append(E('p', 'note', t('pr_note')));
    gemPrime(box);
    if (SHOP.pay && SHOP.plans.length) {                // Telegram Stars (yoqilgan bo'lsa) — qo'shimcha yo'l
      box.append(E('h3', null, t('pr_stars')));
      SHOP.plans.forEach(([id, stars, days, bonus]) => {
        const row = E('div', 'plan'), l = E('div', 'il');
        l.append(E('b', null, t('plan_' + id) + ' · ' + t('plan_days', {d: days})));
        if (bonus) l.append(E('small', null, t('plan_bonus', {n: bonus})));
        row.append(l, act(E('button', 'btn', t('pack_price', {s: stars})), () => send({t: 'stars', plan: id})));
        box.append(row);
      });
    }
  });
}
function renderHome() {
  if (fatal || !TX || !ME) return;
  const y = homeEl._tab === tab && homeEl.querySelector('.hbody') ? homeEl.querySelector('.hbody').scrollTop : 0;
  homeEl.textContent = ''; homeEl._tab = tab; homeEl.classList.remove('boot');
  const pr = PROFILE || {}, bar = E('div', 'hbar'), who = act(E('div', 'who'), () => { tab = 'me'; renderHome(); }), nm = E('div', 'grow');
  const meP = {name: ME.name, look: ME.look, pro: pr.pro > 0, tier: pr.tier | 0};
  who.append(avatar(meP));
  nm.append(nameEl('b', '', meP), E('small', null, t('lvl', {n: pr.lvl || ME.lvl || 1}) + (pr.pro > 0 ? ' · Prime' : '')));
  bar.append(who, nm, act(E('span', 'chip tapc', '🔥 ' + (pr.streak || 1)), () => showHelp('streak')), act(E('span', 'chip gold', '💰 ' + (pr.coins || 0)), showShop));
  if (pr.gems > 0) { bar.classList.add('g3'); bar.append(act(E('span', 'chip gem', '💎 ' + pr.gems), showPacks)); }
  const body = E('div', 'hbody');
  ({play: tabPlay, top: tabTop, friends: tabFriends, shop: tabShop, me: tabMe})[tab](body);
  const nav = E('nav', 'tabs');
  ['play', 'top', 'friends', 'shop', 'me'].forEach(k2 => {
    const b = E('button', tab === k2 ? 'on' : '');
    b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">' + TAB_ICON[k2] + '</svg>';
    b.append(E('span', null, t('tab_' + k2)));
    if (k2 === 'friends' && FRIENDS && FRIENDS.req.length) b.append(E('i', 'dot'));
    b.onclick = () => { Voice.unlock(); hap('light'); if (tab !== k2) { tab = k2; if (k2 === 'top') TOP = null; if (k2 === 'friends') send({t: 'friends'}); renderHome(); } };
    nav.append(b);
  });
  homeEl.append(bar, body, nav);
  body.scrollTop = y;
  lobbyTick();
}

// ------------------------------------------------------------ garderob (personajni bezash), tanga to'plamlari
const TABS = [['skin', 'w_face', '🧑'], ['hair', 'w_hair', '💇'], ['hat', 'w_hat', '🎩'], ['gl', 'w_gl', '🕶'], ['beard', 'w_beard', '🧔'],
  ['outfit', 'w_outfit', '👔'], ['acc', 'w_acc', '📿'], ['chair', 'w_chair', '🪑'], ['aura', 'w_aura', '✨'], ['frame', 'w_frame', '🖼'], ['enter', 'w_enter', '🚪'],
  ['title', 'w_title', '🏷']];
const ENTER = {spark: '✨', flame: '🔥', royal: '👑', snow: '❄️', firework: '🎉'};     // stolga kirish effektlari: uchadigan belgi
const SUB = {hair: 'hc', outfit: 'oc'};        // shu bo'limda rang ham tanlanadi
const owns = (part, v) => SHOP.cat[part][v] === 0 || !!(PROFILE && PROFILE.owned.includes(part + ':' + v));
const isPrime = () => !!(PROFILE && PROFILE.pro > 0);
const primeItem = (part, v) => !!(SHOP && SHOP.prime && SHOP.prime.includes(part + ':' + v));
// kiyish mumkinmi: bepul, yoki bor va (Prime buyumi bo'lsa) Prime yoqilgan (yoki Prime qoidasidan oldin olingan — server PROFILE.wear da aytadi)
const wears = (part, v) => SHOP.cat[part][v] === 0 || !!(PROFILE && (PROFILE.wear || PROFILE.owned).includes(part + ':' + v));
const titleOf = look => (look && look.title && look.title !== 'none') ? t('tt_' + look.title) : '';
function pick(part, v) {
  if (wears(part, v)) {                        // bor yoki bepul — darhol kiyiladi
    tryLook = null; pending = null;
    ME.look = Object.assign({}, ME.look, {[part]: v});
    send({t: 'look_set', look: ME.look});
  } else {                                     // yo'q — avval kiyib ko'riladi, tepada «sotib olish» tugmasi chiqadi
    tryLook = Object.assign({}, ME.look, {[part]: v}); pending = part + ':' + v;
  }
  if (sheetKind === 'ward') reopenSheet();
}
function showWard() {
  if (!SHOP) return;
  send({t: 'profile'});
  sheet('ward', () => t('ward'), box => {
    const cur = tryLook || ME.look, coins = PROFILE ? PROFILE.coins : 0, gems = PROFILE ? PROFILE.gems || 0 : 0, G = SHOP.gems || {};
    const top = E('div', 'wtop'), pv = E('div', 'wprev'), side = E('div', 'wside');
    pv.innerHTML = Char.svg(cur, true);
    if (cur.frame && cur.frame !== 'none') pv.classList.add('fr-' + cur.frame);
    if (titleOf(cur)) pv.append(E('span', 'wttl', titleOf(cur)));
    const bal = E('div', 'row');
    bal.append(E('div', 'bal', '💰 ' + coins), act(E('div', 'bal gem', '💎 ' + gems), showPacks));
    side.append(bal);
    const nyPick = pending && (SHOP.ny || []).includes(pending) && !owns(...pending.split(':')) && PROFILE && PROFILE.picks > 0;
    if (nyPick) {                                     // aksiya: bayram kiyimini tanlash huquqi evaziga (pul yechilmaydi)
      side.append(act(E('button', 'btn gold', t('w_pick', {n: PROFILE.picks})), () => { hap('medium'); send({t: 'ny_pick', item: pending}); }));
    } else if (pending && primeItem(...pending.split(':')) && !isPrime()) {      // Prime buyumi: kiyib ko'rish mumkin, olish — faqat Prime bilan
      side.append(E('div', 'note gold', t(owns(...pending.split(':')) ? 'w_prime_off' : 'w_prime_only')));
      side.append(act(E('button', 'btn gold', t('pr_get')), showPro));
    } else if (pending) {
      const [pp, pv2] = pending.split(':'), gp = G[pending], pr = gp || SHOP.cat[pp][pv2];
      const bb = E('button', 'btn grn', t(gp ? 'w_buy_gems' : 'w_buy', {n: money(pr)}));
      bb.disabled = (gp ? gems : coins) < pr; bb.onclick = () => { hap('medium'); send({t: 'cos_buy', item: pending}); };
      side.append(bb);
      if (gp && gems < pr) side.append(act(E('button', 'btn pri', t('get_gems')), showPacks));     // olmos yetmasa — qayerdan olish
    } else side.append(E('div', 'note', t('w_hint')));
    top.append(pv, side);
    const tabs = E('div', 'wtabs'), nyOwn = (SHOP.ny || []).some(k => PROFILE && PROFILE.owned.includes(k));
    const TL = (NYON() || nyOwn || (PROFILE && PROFILE.picks > 0)) && (SHOP.ny || []).length ? [['ny', 'w_ny', '🎄'], ...TABS] : TABS;
    if (wardTab === 'ny' && TL === TABS) wardTab = 'hat';
    TL.forEach(([p, k2, ic]) => { const b = E('button', 'wtab' + (p === wardTab ? ' on' : '')); b.append(E('span', null, ic), E('small', null, t(k2))); b.onclick = () => { wardTab = p; reopenSheet(); }; tabs.append(b); });
    const flt = E('div', 'wflt');                      // filtr: hammasi / tangaga / olmosga / meniki
    [['all', 'wf_all'], ['coins', 'wf_coins'], ['prime', 'wf_prime'], ['mine', 'wf_mine']].forEach(([k2, lab]) => { const b = E('button', wardFlt === k2 ? 'on' : '', t(lab)); b.onclick = () => { wardFlt = k2; reopenSheet(); }; flt.append(b); });
    box.append(top, tabs, flt);
    setTimeout(() => { const on = tabs.querySelector('.on'); if (on) tabs.scrollLeft = on.offsetLeft - tabs.offsetLeft - (tabs.clientWidth - on.offsetWidth) / 2; }, 0);
    const grid = (part, sub) => {
      // «Jańa jıl» bo'limida turli qismlar aralash: kiyib ko'rilgan buyum (tryLook) hamma rasmga tushmasin — rasmlar kiyilgan ko'rinishda turadi,
      // kiyib ko'rish faqat tepadagi katta rasmda (01.12.2026, Nauka: «kiyimler ózgerip ketip atır»)
      const g = E('div', 'wgrid'), base = part === 'ny' ? ME.look : cur;
      const order = TABS.map(x => x[0]), list = part === 'ny'
        ? (SHOP.ny || []).map(k => k.split(':')).filter(([p0, v0]) => SHOP.cat[p0] && SHOP.cat[p0][v0] != null).sort((a, b2) => order.indexOf(a[0]) - order.indexOf(b2[0]))
        : Object.keys(SHOP.cat[part]).map(v => [part, v]);
      for (const [part, v] of list) {
        const pr = SHOP.cat[part][v];
        const key = part + ':' + v, have = owns(part, v), on = ME.look[part] === v, gp = G[key], pm = primeItem(part, v), lock = pm && !wears(part, v) && !isPrime();
        if (pr >= 1e9 && !gp && !have) continue;           // sotilmaydigan sovrin buyumi (chempion toji) — faqat egasida ko'rinadi
        if ((SHOP.gone || []).includes(key) && !have) continue;      // sotuvdan olingan — faqat egasida
        if (!sub && ((wardFlt === 'coins' && (pm || pr <= 0)) || (wardFlt === 'prime' && !pm) || (wardFlt === 'mine' && !have))) continue;
        const c = E('button', 'wit ' + (pm ? 'prm' : 'r' + (pr <= 0 ? 0 : pr <= 1500 ? 1 : pr <= 3000 ? 2 : 3)) + (on ? ' on' : '') + (pending === key ? ' try' : '') + (lock ? ' lock' : ''));
        if (part === 'title') c.append(E('span', 'wtt', v === 'none' ? '—' : t('tt_' + v)));
        else c.innerHTML = Char.svg(Object.assign({}, base, {[part]: v}), true);
        if (part === 'frame' && v !== 'none') c.classList.add('fr-' + v);
        if (part === 'enter' && ENTER[v]) c.append(E('span', 'wbadge', ENTER[v]));
        if (pm) c.append(E('span', 'wpm', '✦'));
        c.append(E('span', 'wl' + (have ? '' : lock ? ' prmp' : gp ? ' gemp' : ' pay'), on ? t('w_on') : have ? (lock ? '🔒' : pr ? t('w_have') : '') : lock ? '🔒 Prime' : gp ? '💎 ' + gp : '💰 ' + money(pr)));
        c.onclick = () => { Voice.unlock(); hap('light'); pick(part, v); if (part === 'enter') setTimeout(() => burst(sheetEl.querySelector('.wprev'), ENTER[v], v), 60); };
        g.append(c);
      }
      return g;
    };
    const g1 = grid(wardTab);
    if (wardTab === 'ny') box.append(E('p', 'note nynote', PROFILE && PROFILE.picks > 0 ? t('w_pick_note', {n: PROFILE.picks}) : t(NYON() ? 'w_ny_note' : 'w_ny_off')));
    box.append(g1.children.length ? g1 : E('p', 'note ctr', t('wf_none')));
    if (SUB[wardTab]) box.append(grid(SUB[wardTab], true));
  });
}
let SV = null;                                           // so'rovnoma: qaysi savolda, tanlangan javoblar
// Savolning sharti [boshqa savol, javobi] bo'lishi mumkin: sharti bajarilmasa savol so'ralmaydi. Oxirida erkin matn (sv.text: taklif
// yoki Instagram niki). Havolali so'rovnomada (sv.link) javobdan keyin Instagram sahifasiga taklif oynasi chiqadi.
const svKey = k => { const id = PROFILE && PROFILE.survey && PROFILE.survey.id; return (id && TX && TX.T[k + '_' + id]) ? k + '_' + id : k; };
function showSurvey() {
  const sv = PROFILE && PROFILE.survey;
  if (!sv) return;
  if (!SV || SV.id !== sv.id) SV = {id: sv.id, i: 0, a: {}, text: ''};
  const ok = c => !c || SV.a[c[0]] === c[1], maybe = c => !c || SV.a[c[0]] === undefined || SV.a[c[0]] === c[1];
  while (SV.i < sv.qs.length && !ok(sv.qs[SV.i][2])) SV.i++;
  const tx = sv.text === undefined ? {key: 'text'} : sv.text, hasText = !!tx && ok(tx.cond);
  const finish = () => {
    const a = SV.a, link = sv.link;
    send({t: 'survey', id: SV.id, a, text: hasText ? SV.text.trim() : ''}); SV = null; wantSurvey = false;
    if (link) showFollow(link, a.ig === 'yes'); else closeSheet();      // oyna almashadi (yopilib-ochilmaydi): orada shart oynasi ko'rinib qolmasin
  };
  if (SV.i >= sv.qs.length && !hasText) return finish();
  const total = sv.qs.filter(x => maybe(x[2])).length + (tx && maybe(tx.cond) ? 1 : 0), cur = sv.qs.slice(0, SV.i).filter(x => ok(x[2])).length + 1;
  sheet('survey', () => t('sv_title') + ' · ' + Math.min(cur, total) + '/' + total, box => {
    if (SV.i < sv.qs.length) {
      const [q, opts] = sv.qs[SV.i];
      box.append(E('div', 'svq', t('sv_q_' + q)));
      opts.forEach(o => wide(box, t('sv_' + q + '_' + o), 'left', () => { hap('light'); SV.a[q] = o; SV.i++; showSurvey(); }));
    } else {
      const long = tx.key === 'text';
      box.append(E('div', 'svq', t('sv_q_' + tx.key)));
      if (!long) box.append(E('p', 'note', t('sv_' + tx.key + '_note')));
      const ta = E(long ? 'textarea' : 'input', 'svt' + (long ? '' : ' snin')); ta.maxLength = long ? 300 : 40; ta.placeholder = t('sv_' + tx.key + '_ph'); ta.value = SV.text; ta.oninput = () => { SV.text = ta.value; };
      box.append(ta);
      wide(box, t('sv_send'), 'pri', finish);
    }
  });
}
function showFollow(link, ig) {                // so'rovnomadan keyin: Instagram sahifasiga obuna (Instagrami yo'q odamga — do'st chaqirish)
  sheet('follow', () => t('sv_follow_title'), box => {
    box.append(E('div', 'rules', t(ig ? 'sv_follow_text' : 'sv_follow_noig')));
    if (ig) wide(box, t('sv_follow_btn'), 'pri', () => openLink(link));
    else wide(box, t('share'), 'pri', shareRef);
    wide(box, t('close'), '', closeSheet);
  });
}
function showSayName() {                    // boshlovchi aytadigan ismni tuzatish (bo'sh — ism aytilmasin)
  sheet('sayname', () => t('sn_title'), box => {
    box.append(E('p', 'note', t('sn_hint')));
    const inp = E('input', 'svt snin');
    inp.maxLength = 20; inp.value = (PROFILE && PROFILE.say && PROFILE.say.name) || '';
    box.append(inp);
    wide(box, t('sn_save'), 'pri', () => { send({t: 'say_name', name: inp.value.trim()}); closeSheet(); });
  });
}
function showPacks() {                         // olmos: qoldiq, nima uchun kerakligi, to'plamlar (Stars) yoki adminga yozish
  if (!SHOP) return;
  sheet('packs', () => t('gems_title'), box => {
    box.append(E('div', 'bal gem', t('balance') + ': 💎 ' + (PROFILE ? PROFILE.gems || 0 : 0)), E('p', 'note', t('help_gems')));
    if (SHOP.pay && SHOP.gpacks.length) {
      SHOP.gpacks.forEach(([id, stars, n]) => {
        const row = E('div', 'it'), l = E('div', 'il');
        l.append(E('b', null, t('gem_row', {n})));
        const b = E('button', 'btn pri', t('pack_price', {s: stars}));
        b.onclick = () => { hap('medium'); send({t: 'stars', gems: id}); };
        row.append(l, b); box.append(row);
      });
      box.append(E('p', 'note', t('gems_note')));
    }
    ownerBtn(box, 'gems_nopay');
    gemPrime(box);
    wide(box, t('shop_prime'), '', () => { wardFlt = 'prime'; closeSheet(); showWard(); });
  });
}

// ------------------------------------------------------------ reaksiyalar va otish
const ACH_ICON = {first_game: '🎲', first_win: '🏆', games_10: '🔟', games_50: '🎖', wins_10: '⭐', mafia_win: '🔫', survivor_10: '❤️', style_5: '🎩', lvl_5: '🚀', gold: '🥇'};
function showPlayer(id, base) {                // o'yinchi profili: stolda, reytingda, do'stlar va natijalar ro'yxatida bosilganda ochiladi
  const seat = S ? byId(id) : null, p = seat || base;
  if (!p || !SHOP) return;
  const mine = !!ME && id === ME.id;
  if (!FRIENDS) send({t: 'friends'});
  if (!p.bot && (!PV || PV.id !== id)) { PV = null; send({t: 'profile_of', id}); }     // to'liq ma'lumot serverdan keladi (pview)
  sheet('player', () => pn(p), box => {
    const v = (PV && PV.id === id) ? PV : null, q = v || p;
    const card = E('div', 'pcard'), tags = E('div', 'ptags');
    if (q.pro) tags.append(act(E('span', 'tag prime', t('prime_badge')), showPro));
    if (titleOf(q.look)) tags.append(E('span', 'tag ttl', '🏷 ' + titleOf(q.look)));
    if (v && v.elo) tags.append(act(eloTag(v.elo), () => showHelp('elo')));
    if (q.tier) tags.append(act(E('span', 'tag t' + q.tier, t('tier_' + q.tier)), () => showHelp('tier')));
    if (v && v.district) tags.append(E('span', 'tag', '📍 ' + v.district));
    card.append(avatar(q), tags, E('div', 'note', p.bot ? '🤖' : t('lvl', {n: q.lvl || 1}) + (v ? ' · ' + t('league', {l: t('lg_' + v.league)}) + (v.on ? ' · ' + t('pv_on') : '') : '')));
    box.append(card);
    if (v && !v.stats.g) box.append(E('p', 'note ctr', t('pv_none')));
    else if (v) {
      const st = v.stats, g = E('div', 'st');
      [[v.rating, 'rating'], [st.g, 'st_games'], [Math.round(100 * st.w / st.g) + '%', 'winrate']].forEach(([a, k]) => { const d = E('div'); d.append(E('b', null, a), E('small', null, t(k))); g.append(d); });
      box.append(g);
      if (st.roles.length) {
        box.append(E('div', 'wname', t('pv_roles')));
        st.roles.forEach(([r, n, w]) => { const row = E('div', 'it'); row.append(E('div', 'il', TX.icons[r] + ' ' + roleName(r)), E('span', 'rl', `${n} · 🏆 ${w}`)); box.append(row); });
      }
      if (v.last.length) {
        const lg = E('div', 'lastg');
        v.last.forEach(([, r, won]) => lg.append(E('span', won ? 'w' : 'l', (TX.icons[r] || '🎭') + ' ' + t(won ? 'pv_won' : 'pv_lost'))));
        box.append(E('div', 'wname', t('pv_last')), lg);
      }
      if ((v.medals || []).length) {
        const mg = E('div', 'lastg');
        v.medals.forEach(pl => mg.append(E('span', null, ['🥇', '🥈', '🥉'][pl - 1] || '🏅')));
        box.append(E('div', 'wname', t('pv_medals')), mg);
      }
      if (v.ach.length) {
        const ag = E('div', 'lastg');
        v.ach.forEach(k2 => ag.append(E('span', null, (ACH_ICON[k2] || '🏅') + ' ' + t('ach_' + k2))));
        box.append(E('div', 'wname', t('pv_ach')), ag);
      }
    }
    if (!p.bot && !mine) {
      if ((v && v.friend) || (FRIENDS && FRIENDS.list.some(x => x.id === id))) box.append(E('div', 'note ctr', t('fr_is')));
      else wide(box, t('fr_add'), '', () => { send({t: 'friend_add', id}); closeSheet(); });
    }
    if (ADMIN && S && !p.bot && (seat || !S.me || mine)) {       // bot egasi: tug'ilgan kun tabrigi (stoldagi hamma ko'radi), sovg'a bilan yoki sovg'asiz
      wide(box, '🎂🎁 ' + t('bday_btn_gift', {c: 100, g: 100, d: 7}), 'pri', () => { send({t: 'adm_bday', id, gift: true}); closeSheet(); });
      wide(box, '🎂 ' + t('bday_btn'), '', () => { send({t: 'adm_bday', id}); closeSheet(); });
      wide(box, '💡🎁 ' + t('idea_btn_gift', {c: 100, g: 100, d: 7}), '', () => { send({t: 'adm_idea', id, gift: true}); closeSheet(); });
      wide(box, '💡 ' + t('idea_btn'), '', () => { send({t: 'adm_idea', id}); closeSheet(); });
    }
    if (MOD && !p.bot && !mine) {                    // yordamchi (va egasi): 1 kun / 1 hafta / 1 oyga chetlatish (server.mod_ban tekshiradi)
      box.append(E('div', 'wname', t('mod_t')));
      const row = E('div', 'row modrow');
      [1, 7, 30].forEach(dd => row.append(act(E('button', 'btn dark', t('mod_d' + dd)),
        () => confirmBox(t('mod_sure', {p: pn(p), d: t('mod_w' + dd)}), ok => { if (ok) { send({t: 'mod_ban', id, days: dd}); closeSheet(); } }))));
      box.append(row);
    }
    if (seat && !p.bot && !mine) {
      const m = MUTED.has(id);                       // faqat shu qurilmada: boshqalar eshitaveradi
      wide(box, t(m ? 'unmute' : 'mute'), m ? 'pri' : '', () => { setMuted(id, !m); toast(t(m ? 'unmuted' : 'muted', {p: p.name})); if (S) renderSeats(); closeSheet(); });
      box.append(E('div', 'note ctr', t('mute_note')));
      wide(box, t('report'), '', () => sheet('report', () => t('rep_t', {p: p.name}), b => {   // sababi bilan — bot egasiga boradi
        TX.repWhy.forEach(k => wide(b, t('rep_' + k), '', () => { send({t: 'report', id, why: k}); closeSheet(); }));
        if (TX.vc) b.append(E('small', 'note', t('rep_vc')));      // shikoyatdan keyin ovoz tekshirilishi haqida ochiq aytiladi
      }));
    }
    if (seat && !mine) {
      box.append(E('div', 'wname', t('throw_at', {p: p.name})));
      const row = E('div', 'erow');
      for (const [k2, [ch, pr]] of Object.entries(SHOP.throw)) {
        const lock = (SHOP.throw_prime || []).includes(k2) && !isPrime();       // Prime otishlari: 💐 💸 👑
        const b = E('button', 'btn' + (lock ? ' lock' : ''), ch); b.append(E('small', null, lock ? '✦ Prime' : '💰 ' + pr));
        b.onclick = () => { hap('medium'); if (lock) { showPro(); return; } send({t: 'emote', kind: k2, to: id}); closeSheet(); };
        row.append(b);
      }
      box.append(row);
    }
    if (seat && !mine && S.me && !S.me.alive && S.guess !== undefined && seat.alive) wide(box, t(S.guess === id ? 'guess_mine' : 'guess_btn'), S.guess === id ? '' : 'pri', () => { send({t: 'guess', target: id}); closeSheet(); });
    if (ADMIN && !p.bot) wide(box, '⚙️ Panelde ashıw', '', () => admUser(id));
  });
}
// ------------------------------------------------------------ bot egasi paneli (faqat egasiga; server har so'rovda tekshiradi)
const ADM = {tab: 'find', q: '', list: null, miss: [], user: null, log: null, reports: null, stat: null, sel: new Set(), paid: false, note: ''};
const admDate = ts => { const d = new Date(ts * 1000), z = n => String(n).padStart(2, '0'); return z(d.getDate()) + '.' + z(d.getMonth() + 1) + ' ' + z(d.getHours()) + ':' + z(d.getMinutes()); };
const admDays = sec => sec > 0 ? '✦ ' + Math.ceil(sec / 86400) + ' kún' : '';
const admWhat = (kind, n) => (kind === 'prime' ? (n ? 'Prime ' + (n > 0 ? '+' : '') + n + ' kún' : 'Prime toqtatıldı') : (kind === 'coins' ? '💰 ' : '💎 ') + (n > 0 ? '+' : '') + n);
function onAdm(d) {
  if (d.t === 'adm_stat') ADM.stat = d;
  else if (d.t === 'adm_list') { ADM.list = d.rows; ADM.miss = d.miss || []; ADM.kind = d.kind; ADM.sel.clear(); }
  else if (d.t === 'adm_user') { ADM.user = d.u; if (d.u && ADM.list) { const r = ADM.list.find(x => x.id === d.u.id); if (r) Object.assign(r, {pro: d.u.pro, gems: d.u.gems, tier: d.u.tier}); } }
  else if (d.t === 'adm_log') ADM.log = d;
  else if (d.t === 'adm_reports') ADM.reports = d.rows;
  else if (d.t === 'adm_prices') ADM.prices = d;
  else if (d.t === 'adm_tour') ADM.tour = d;
  if (sheetKind === 'panel') reopenSheet();
}
function admUser(id) { ADM.user = null; ADM.tab = 'user'; ADM.uid = id; send({t: 'adm_user', id}); showPanel(); }
function admTab(k2) {
  ADM.tab = k2;
  if (k2 === 'prime') { ADM.list = null; send({t: 'adm_prime'}); }
  else if (k2 === 'find') { ADM.list = null; ADM.miss = []; if (ADM.q) send({t: 'adm_find', q: ADM.q}); }
  else if (k2 === 'log') send({t: 'adm_log'});
  else if (k2 === 'rep') send({t: 'adm_reports'});
  else if (k2 === 'stat') send({t: 'adm_stat'});
  else if (k2 === 'price') send({t: 'adm_prices'});
  else if (k2 === 'tour') send({t: 'adm_tour'});
  showPanel();
}
function admGive(ids, kind, amount) {              // berish yoki qaytarib olish; bir nechta odamga yoki qaytarib olishda — avval so'raladi
  const go = () => {
    send({t: 'adm_give', ids, kind, amount, paid: ADM.paid && amount > 0, note: ADM.note});
    if (ADM.tab === 'prime') send({t: 'adm_prime'}); else if (ADM.tab === 'find' && ADM.q) send({t: 'adm_find', q: ADM.q});   // ro'yxat yangi holati bilan
  };
  if (ids.length > 1 || amount <= 0) confirmBox((ids.length > 1 ? ids.length + ' adamǵa: ' : '') + admWhat(kind, amount) + ' — tastıyıqlaysız ba?', ok => { if (ok) go(); });
  else go();
}
function admGiveBox(box, ids) {                    // «sawǵa / satıldı», belgi va tez tugmalar
  const seg = E('div', 'seg');
  [[false, '🎁 Sawǵa'], [true, '💵 Satıldı']].forEach(([v, label]) => { const b = E('button', ADM.paid === v ? 'on' : '', label); b.onclick = () => { ADM.paid = v; reopenSheet(); }; seg.append(b); });
  const note = E('input', 'admin'); note.placeholder = 'Belgi (mısalı: Click, 24 000)'; note.maxLength = 120; note.value = ADM.note; note.oninput = () => { ADM.note = note.value; };
  box.append(seg, note);
  const rowP = E('div', 'admrow'), rowG = E('div', 'admrow'), rowC = E('div', 'admrow');
  rowP.append(E('span', 'tag prime', '✦ Prime'));
  [7, 30, 365].forEach(n => rowP.append(act(E('button', 'btn', '+' + n), () => admGive(ids, 'prime', n))));
  rowG.append(E('span', 'tag gem', '💎 Almaz'));
  [50, 100, 500].forEach(n => rowG.append(act(E('button', 'btn', '+' + n), () => admGive(ids, 'gems', n))));
  rowC.append(E('span', 'tag coin', '💰 Teńge'));
  [100, 500, 1000].forEach(n => rowC.append(act(E('button', 'btn', '+' + n), () => admGive(ids, 'coins', n))));
  box.append(rowP, rowG, rowC);
  const f = E('form', 'jr admf'), num = E('input'), sel = E('select'), ok = E('button', 'btn pri', 'Beriw');
  num.type = 'number'; num.placeholder = 'Basqa san (− qaytarıp alıw)'; num.inputMode = 'numeric';
  [['gems', '💎'], ['coins', '💰'], ['prime', '✦ kún']].forEach(([v, label]) => { const o = E('option', null, label); o.value = v; sel.append(o); });
  f.append(num, sel, ok);
  f.onsubmit = e => { e.preventDefault(); const n = parseInt(num.value, 10); if (n) admGive(ids, sel.value, n); };
  box.append(f);
}
function admRow(u, pick) {                         // ro'yxat qatori: belgilash katakchasi, ism, @username, Prime muddati, olmos
  const row = E('div', 'lrow adm'), l = act(E('div', 'grow tapr'), () => admUser(u.id));
  if (pick) { const cb = E('input'); cb.type = 'checkbox'; cb.checked = ADM.sel.has(u.id); cb.onchange = () => { cb.checked ? ADM.sel.add(u.id) : ADM.sel.delete(u.id); reopenSheet(); }; row.append(cb); }
  l.append(nameEl('b', '', {name: u.name, pro: u.pro > 0}), E('small', u.on ? 'on' : '', [u.username ? '@' + u.username : 'id ' + u.id, admDays(u.pro), u.gems ? '💎 ' + u.gems : ''].filter(Boolean).join(' · ')));
  row.append(l, E('span', 'lv', '›'));
  return row;
}
function showPanel() {
  if (!ADMIN) return;
  if (!ADM.stat && ADM.tab === 'stat') send({t: 'adm_stat'});
  sheet('panel', () => '⚙️ Iyesi paneli', box => {
    const seg = E('div', 'seg admseg');
    [['find', '🔎 Izlew'], ['prime', '✦ Prime'], ['log', '📒 Jurnal'], ['rep', '🚩 Shaǵım'], ['stat', '📊 Jaǵday'], ['price', '⭐ Bahalar'], ['tour', '🏆 Turnir']].forEach(([k2, label]) => {
      const b = E('button', (ADM.tab === k2 || (ADM.tab === 'user' && k2 === (ADM.kind === 'prime' ? 'prime' : 'find'))) ? 'on' : '', label); b.onclick = () => admTab(k2); seg.append(b);
    });
    box.append(seg);
    if (ADM.tab === 'user') {
      const u = ADM.user;
      box.append(act(E('button', 'btn admback', '‹ Dizimge qaytıw'), () => { ADM.tab = ADM.kind === 'prime' ? 'prime' : 'find'; showPanel(); }));
      if (!u) { box.append(E('p', 'note ctr', '…')); return; }
      const h = E('div', 'admu');
      h.append(nameEl('h3', '', {name: u.name, pro: u.pro > 0}), E('small', null, [u.username ? '@' + u.username : '', 'id ' + u.id, u.on ? '● onlayn' : (u.last_day ? 'sońǵı kiriw: ' + u.last_day : '')].filter(Boolean).join(' · ')));
      const g = E('div', 'st');
      [[u.pro > 0 ? Math.ceil(u.pro / 86400) + ' kún' : 'joq', '✦ Prime'], [u.gems, '💎 Almaz'], [u.coins, '💰 Teńge'], [u.donated + '⭐', 'Donat'], [u.rating, 'Reyting'], [u.wins + '/' + u.games, 'Jeńis/oyın'], [u.elo, 'ELO (jasırın)'], [u.elo_n, 'ELO oyınları']]
        .forEach(([a, b]) => { const d = E('div'); d.append(E('b', null, a), E('small', null, b)); g.append(d); });
      box.append(h, g, E('small', 'note', '📍 ' + (u.district || 'rayon tańlanbaǵan') + (u.banned ? ' · 🚫 shetletilgen' : '')));
      admGiveBox(box, [u.id]);
      wide(box, '🎉 Aksiya berildi (9 999 sum: Prime, teńge, almaz, 9 kiyim)', 'gold', () => confirmBox(u.name + ' — aksiya toplamı berilsin be? (tólegen bolsa)', ok => { if (ok) send({t: 'adm_aksiya', id: u.id}); }));
      if (u.pro > 0) wide(box, '✦ Prime di toqtatıw', '', () => admGive([u.id], 'prime', 0));
      wide(box, u.banned ? '✅ Shetletiwdi alıp taslaw' : '🚫 Shetletiw', '', () => confirmBox(u.name + (u.banned ? ' — qaytarılsın ba?' : ' — shetletilsin be?'), ok => { if (ok) send({t: 'adm_ban', id: u.id, on: !u.banned}); }));
      const lm = u.limit, setLim = why => confirmBox(u.name + ' — kúnine 1 saat ǵana oynasın ba?', ok => { if (ok) send({t: 'adm_limit', id: u.id, mins: 60, why}); });
      if (lm && lm.mk) {                             // mektep rejimi: sinfi va holati; rejimdan chiqarish
        box.append(E('small', 'note', '🏫 Mektep rejimi: ' + lm.mk.cls + (lm.mk.blk ? ' · házir jabıq (' + (lm.mk.blk === 'lesson' ? 'sabaq' : 'keshki') + ')' : ' · házir ashıq')));
        wide(box, '🏫 Mektep rejiminen shıǵarıw', '', () => confirmBox(u.name + ' — mektep rejiminen shıǵarılsın ba? (keyingi aylar Prime berilmeydi)', ok => { if (ok) send({t: 'adm_mk_out', id: u.id}); }));
      }
      if (lm && lm.mins) {                           // kunlik o'yin vaqti cheklovi: holati va olib tashlash
        box.append(E('small', 'note', '⏳ Kúnlik limit: ' + lm.mins + ' min' + (lm.why === 'cert' ? ' (sertifikatqa tayarlıq)' : '') + ' · búgin oynadı: ' + Math.round(lm.used / 60) + ' min'));
        wide(box, '⏳ Limitti alıp taslaw', '', () => confirmBox(u.name + ' — limit alıp taslansın ba?', ok => { if (ok) send({t: 'adm_limit', id: u.id, mins: 0}); }));
      } else {
        wide(box, '⏳📚 Kúnine 1 saat (sertifikatqa tayarlıq)', '', () => setLim('cert'));
        wide(box, '⏳ Kúnine 1 saat (sebebi aytılmaydı)', '', () => setLim(''));
      }
      if (u.log.length) {
        box.append(E('div', 'wname', 'Berilgenler'));
        u.log.forEach(([ts, kind, n, note, paid]) => { const r = E('div', 'it'), l = E('div', 'il'); l.append(E('b', null, admWhat(kind, n) + (paid ? ' · 💵' : '')), E('small', null, admDate(ts) + (note ? ' · ' + note : ''))); r.append(l); box.append(r); });
      }
    } else if (ADM.tab === 'find' || ADM.tab === 'prime') {
      if (ADM.tab === 'find') {
        const f = E('form', 'jr admf'), q = E('input'), b = E('button', 'btn pri', 'Izlew');
        q.placeholder = 'At, id yamasa @username (bir neshe: útir menen)'; q.value = ADM.q; q.autocomplete = 'off';
        f.append(q, b);
        f.onsubmit = e => { e.preventDefault(); ADM.q = q.value.trim(); if (ADM.q) { ADM.list = null; send({t: 'adm_find', q: ADM.q}); reopenSheet(); } };
        box.append(f);
        if (!ADM.q) box.append(E('p', 'note', 'Oyınshını tabıń — Prime, almaz yamasa teńge beriń. Kóp adamǵa birden beriw ushın id yamasa @username lerdi útir menen jazıń, keyin belgilep «Tańlanǵanlarǵa» basıń.'));
      }
      const rows = ADM.list;
      if (!rows) { if (ADM.tab === 'prime' || ADM.q) box.append(E('p', 'note ctr', '…')); return; }
      if (ADM.miss.length) box.append(E('p', 'note', 'Tabılmadı (botqa ele kirmegen): ' + ADM.miss.join(', ')));
      if (!rows.length) box.append(E('p', 'note ctr', ADM.tab === 'prime' ? 'Házir Prime oyınshı joq' : 'Hesh kim tabılmadı'));
      else {
        const all = rows.length > 1 && act(E('button', 'btn admback', ADM.sel.size === rows.length ? '☐ Belgilerdi alıp taslaw' : '☑ Hámmesin belgilew (' + rows.length + ')'), () => { if (ADM.sel.size === rows.length) ADM.sel.clear(); else rows.forEach(r => ADM.sel.add(r.id)); reopenSheet(); });
        if (all) box.append(all);
        rows.forEach(u => box.append(admRow(u, rows.length > 1)));
        if (ADM.sel.size) { box.append(E('div', 'wname', 'Tańlanǵanlarǵa (' + ADM.sel.size + ' adam)')); admGiveBox(box, [...ADM.sel]); }
      }
    } else if (ADM.tab === 'log') {
      const L = ADM.log;
      if (!L) { box.append(E('p', 'note ctr', '…')); return; }
      const i = L.income, g = E('div', 'st');
      [[i.stars + '⭐', 'Stars (' + i.pay_n + ')'], [i.sold + '⭐', 'Qoldan satıldı (' + i.sold_n + ')'], [i.gifts, 'Sawǵalar']].forEach(([a, b]) => { const d = E('div'); d.append(E('b', null, a), E('small', null, b)); g.append(d); });
      box.append(E('div', 'wname', 'Usı ay'), g);
      if (!L.rows.length) box.append(E('p', 'note ctr', 'Ele hesh nárse berilmegen'));
      L.rows.forEach(([ts, uid, name, kind, n, note, paid]) => { const r = act(E('div', 'it tapr'), () => admUser(uid)), l = E('div', 'il'); l.append(E('b', null, name), E('small', null, admDate(ts) + (note ? ' · ' + note : ''))); r.append(l, E('span', 'rl', admWhat(kind, n) + (paid ? ' 💵' : ''))); box.append(r); });
    } else if (ADM.tab === 'rep') {
      const R = ADM.reports;
      if (!R) { box.append(E('p', 'note ctr', '…')); return; }
      if (!R.length) box.append(E('p', 'note ctr', 'Shaǵım joq'));
      R.forEach(([rid, ts, who, whom, name, why, lines, done, n, ban]) => {
        const c = E('div', 'admrep' + (done ? ' done' : '')), h = act(E('div', 'tapr'), () => admUser(whom));
        h.append(E('b', null, name + (ban ? ' 🚫' : '') + (n > 1 ? ' · ' + n + ' shaǵım' : '')), E('small', null, admDate(ts) + ' · ' + (TX.repWhy.includes(why) ? t('rep_' + why) : why) + (who ? ' · jazǵan: ' + who : '')));
        c.append(h);
        if (lines) c.append(E('pre', null, lines));
        if (!done) {
          const row = E('div', 'admrow');
          if (!ban) row.append(act(E('button', 'btn', '🚫 Shetletiw'), () => confirmBox(name + ' — shetletilsin be?', ok => { if (ok) { send({t: 'adm_ban', id: whom, on: true, rid, note: 'shaǵım: ' + why}); send({t: 'adm_reports'}); } })));
          row.append(act(E('button', 'btn', '✓ Kórildi'), () => { send({t: 'adm_rdone', rid}); send({t: 'adm_reports'}); }));
          c.append(row);
        }
        box.append(c);
      });
    } else if (ADM.tab === 'tour') {
      const T2 = ADM.tour;
      if (!T2) { box.append(E('p', 'note ctr', '…')); return; }
      const testForm = () => {                          // ochiq turnirning qisqa sinovi (haqiqiy turnirning ariza paytida ham)
        const f2 = E('form', 'jr admf'), mk2 = (ph, v) => { const i = E('input'); i.type = 'number'; i.inputMode = 'numeric'; i.placeholder = ph; i.value = v; return i; };
        const l1 = mk2('baslanıwına, s', 120), r1 = mk2('dawamı, s', 1800), bt = mk2('bot sanı', 15), b1 = E('button', 'btn', '🧪 Sınaw');
        const lk = E('label', 'admchk'), lc = E('input'); lc.type = 'checkbox'; lk.append(lc, E('span', null, '🔒 Sınaw waqtında ápiwayı oyınlardı da jabıw (haqıyqıy turnirde ózi jabıladı)'));
        f2.append(l1, r1, bt, b1);
        f2.onsubmit = e => { e.preventDefault(); const nb = Math.max(0, +bt.value || 0);
          confirmBox('Ashıq turnirdiń qısqa sınawı baslansın ba?' + (nb ? ' ' + nb + ' bot qatnasadı — ózińiz jalǵız sınap kóre alasız.' : '') + (lc.checked ? ' Sınaw waqtında ápiwayı oyınlar jabıladı!' : '') + ' Gruppalarǵa xabar barmaydı, sıylıq berilmeydi.',
            ok => { if (ok) send({t: 'adm_tour', op: 'open_test', lead: +l1.value, run: +r1.value, bots: nb, lock: lc.checked}); }); };
        box.append(E('small', 'note', 'Qısqa sınaw: neshe sekundtan keyin baslanadı · neshe sekund dawam etedi · neshe bot (0 — tek adamlar)'), f2, lk);
      };
      const tt = T2.tour, live = tt && ['nom', 'vote', 'lock', 'run', 'reg'].includes(tt.state), isOpen = tt && tt.kind === 'open';
      const names = {nom: 'talabanlar qabılı', vote: 'dawıs beriw', lock: 'wákiller tayarlıǵı', run: 'turnir ketip atır', done: 'juwmaqlandı', skip: 'ótkerilmedi / toqtatıldı'};
      box.append(E('p', 'note', 'Aylıq turnir: ' + (T2.auto ? 'keste boyınsha ózi ashıladı (aydıń aqırǵı shembisi 21:00)' : 'óshirilgen (TOUR=0)') + '.'));
      if (tt && !isOpen) {
        const g = E('div', 'st');
        [[names[tt.state] || tt.state, (tt.test ? '🧪 ' : '') + tt.month], [tt.round, 'Raund'], [T2.cands, 'Talaban'], [T2.parts.filter(p => !p.reserve).length, 'Wákil'], [T2.parts.filter(p => p.checked).length, 'Tayar'], [T2.parts.filter(p => p.active).length, 'Oynaydı']]
          .forEach(([a, b]) => { const d = E('div'); d.append(E('b', a.length > 8 ? 'sm' : null, a), E('small', null, b)); g.append(d); });
        box.append(g);
        T2.parts.filter(p => !p.reserve || p.active).forEach(p => { const r = act(E('div', 'it tapr'), () => admUser(p.uid)), l = E('div', 'il'); l.append(E('b', null, p.name), E('small', null, '📍 ' + ((DISTRICTS.find(x => x[0] === p.district) || [0, '?'])[1]) + (p.checked ? ' · ✓ tayar' : ''))); r.append(l, E('span', 'rl', p.elo + ' · ' + p.games + ' oyın')); box.append(r); });
      }
      if (live && isOpen) {                             // ochiq turnir: ariza soni, sana qo'yish
        const g2 = E('div', 'st');
        [[T2.parts.length + ' / ' + tt.need, (tt.test ? '🧪 ' : '') + 'Arza'], [T2.ready, 'Tayar (onlayn)'], [tt.state === 'run' ? tt.round + '-raund' : tt.t_start ? tdate(tt.t_start) + ' ' + tclock(tt.t_start) : 'belgilenbegen', tt.state === 'run' ? 'Turnir ketip atır' : 'Sáne']]
          .forEach(([a, b]) => { const d = E('div'); d.append(E('b', String(a).length > 8 ? 'sm' : null, a), E('small', null, b)); g2.append(d); });
        box.append(g2);
        if (tt.state === 'reg' && !tt.test) {
          const f = E('form', 'jr admf'), inp = E('input'), ok = E('button', 'btn pri', 'Sáneni belgilew'), loc = ts => { const d = tzd(ts), z = n => String(n).padStart(2, '0'); return d.getUTCFullYear() + '-' + z(d.getUTCMonth() + 1) + '-' + z(d.getUTCDate()) + 'T' + z(d.getUTCHours()) + ':' + z(d.getUTCMinutes()); };
          inp.type = 'datetime-local'; inp.value = loc(tt.t_start || T2.suggest);
          f.append(inp, ok);
          f.onsubmit = e => { e.preventDefault(); const m = /^(\d+)-(\d+)-(\d+)T(\d+):(\d+)/.exec(inp.value); if (!m) return; const ts = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) / 1000 - 5 * 3600;
            confirmBox('Turnir: ' + tdate(ts) + ', saat ' + tclock(ts) + ' (' + (T2.hours || 4) + ' saat). Arza bergenlerge hám rayon gruppalarına xabar baradı. Tastıyıqlaysız ba?', ok2 => { if (ok2) send({t: 'adm_tour', op: 'date', ts}); }); };
          box.append(E('small', 'note', 'Turnir waqtı (Tashkent). Usınıs — eń jaqın shembi, ' + tclock(T2.suggest) + ', ' + (T2.hours || 4) + ' saat. Ózgertiwge de boladı.'), f);
          box.append(E('div', 'wname', '🧪 Arza waqtında adamlar menen mashq (sıylıqsız, gruppalarǵa xabar barmaydı; arza bergenler bir basıw menen qatnasadı)'));
          testForm();
        }
      }
      if (live) wide(box, '⛔ Turnirdi toqtatıw', '', () => confirmBox('Turnir toqtatılsın ba? Sıylıqlar berilmeydi.', ok => { if (ok) send({t: 'adm_tour', op: 'stop'}); }));
      else {
        box.append(E('div', 'wname', '🏆 Úlken (ashıq) turnir: video + 3 soraw → arza → ' + T2.need + ' arza tolsa sáne qoyıladı'));
        wide(box, '🏆 Arza qabılın ashıw', 'pri', () => confirmBox('Úlken turnirge arza qabılı ashılsın ba? Rayon gruppalarına xabar baradı.', ok => { if (ok) send({t: 'adm_tour', op: 'open'}); }));
        testForm();
        box.append(E('div', 'wname', '🧪 Qısqa sınaw turniri (talaplar jeńilletiledi: oyın sanı sorалmaydı, 2 rayon jetkilikli)'.replace('sorалmaydı', 'soralmaydı')));
        const f = E('form', 'jr admf'), mk = (ph, v) => { const i = E('input'); i.type = 'number'; i.inputMode = 'numeric'; i.placeholder = ph; i.value = v; return i; };
        const a = mk('talaban, s', 120), b = mk('dawıs, s', 120), c2 = mk('tayarlıq, s', 60), d2 = mk('turnir, s', 1200);
        f.append(a, b, c2, d2);
        box.append(E('small', 'note', 'Basqıshlar sekundlarda: talabanlar · dawıs beriw · tayarlıq · turnir'), f);
        wide(box, '🧪 Sınaw turnirin baslaw', 'pri', () => confirmBox('Sınaw turniri baslansın ba? Rayon gruppalarına «🧪» belgisi menen xabar baradı.', ok => { if (ok) send({t: 'adm_tour', op: 'test', nom: +a.value, vote: +b.value, lock: +c2.value, run: +d2.value}); }));
      }
      wide(box, '🏆 Turnir aynasın ashıw', '', showTour);
    } else if (ADM.tab === 'price') {
      const P2 = ADM.prices;
      if (!P2) { box.append(E('p', 'note ctr', '…')); return; }
      box.append(E('p', 'note', 'Telegram Stars bahaları. Ózgertilse dárhál kúshke kiredi (deploysız). Tólem rejimi: ' + (P2.pay === 'on' ? 'hámmege ashıq' : P2.pay === 'admin' ? 'tek sizge (sınaw)' : 'jabıq') + '.'));
      const line = (id, label) => {
        const f = E('form', 'jr admf'), n = E('input'), b = E('button', 'btn', 'Saqlaw'), cur = [...P2.plans, ...P2.packs].find(x => x[0] === id)[1];
        n.type = 'number'; n.inputMode = 'numeric'; n.value = cur; n.min = 1;
        f.append(E('span', 'plab', label), n, E('span', 'plab s', '⭐'), b);
        f.onsubmit = e => { e.preventDefault(); const v = parseInt(n.value, 10); if (v > 0 && v !== cur) send({t: 'adm_price', id, stars: v}); };
        box.append(f);
      };
      box.append(E('div', 'wname', '✦ Prime'));
      P2.plans.forEach(([id, , days, bonus]) => line(id, t('plan_' + id) + ' · ' + days + ' kún' + (bonus ? ' · +' + bonus + '💎' : '')));
      box.append(E('div', 'wname', '💎 Almaz toplamları'));
      P2.packs.forEach(([id, , n]) => line(id, '💎 ' + n));
    } else {
      const s2 = ADM.stat;
      if (!s2) { send({t: 'adm_stat'}); box.append(E('p', 'note ctr', '…')); return; }
      const g = E('div', 'st');
      [[s2.online, 'Onlayn'], [s2.users, 'Oyınshı'], [s2.prime, '✦ Prime'], [s2.soon, '7 kúnde tamam'], [s2.reports, 'Jańa shaǵım'], [s2.groups[0] + ' + ' + s2.groups[1], 'Rayon + basqa gruppa']]
        .forEach(([a, b]) => { const d = E('div'); d.append(E('b', null, a), E('small', null, b)); g.append(d); });
      box.append(g);
      if (s2.soon) wide(box, '🔔 Prime ı tamam bolatuǵınlarǵa eskertiw (' + s2.soon + ')', '', () => confirmBox(s2.soon + ' adamǵa bottan xabar jiberilsin be?', ok => { if (ok) send({t: 'adm_remind'}); }));
      if (s2.elo && s2.elo[0]) box.append(E('div', 'wname', 'Jasırın ELO: ' + s2.elo[0] + ' oyınshı · ortasha ' + s2.elo[1] + ' · ' + s2.elo[2] + '…' + s2.elo[3]));
      const i = s2.income;
      box.append(E('div', 'wname', 'Usı ay: Stars ' + i.stars + '⭐ (' + i.pay_n + ') · qoldan satıldı ' + i.sold + '⭐ (' + i.sold_n + ') · sawǵa ' + i.gifts));
      box.append(E('div', 'wname', 'Rayonlar boyınsha oyınshılar'));
      s2.districts.sort((a, b) => b[1] - a[1]).forEach(([n, k2]) => { const r = E('div', 'it'); r.append(E('div', 'il', '📍 ' + n), E('span', 'rl', k2)); box.append(r); });
      if (s2.nodist) { const r = E('div', 'it'); r.append(E('div', 'il', 'Rayon tańlamaǵan'), E('span', 'rl', s2.nodist)); box.append(r); }
    }
  });
}
// ------------------------------------------------------------ rayonlar turniri
const dur = s => { s = Math.max(0, s | 0); const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.max(1, Math.ceil(s % 3600 / 60)); return d ? t('tour_d', {d, h}) : h ? t('tour_h', {h, m}) : t('tour_m', {m}); };
const dName = id => (DISTRICTS.find(x => x[0] === id) || [0, ''])[1];
function showDist(d) {                         // rayon sahifasi: a'zolar, medallar, shu oyning eng yaxshi o'yinchilari
  if (!DV || DV.d !== d) DV = null;
  send({t: 'dist_top', d});
  sheet('dist', () => '📍 ' + dName(d), box => {
    const V = DV && DV.d === d ? DV : null;
    if (!V) { box.append(E('p', 'note ctr', '…')); return; }
    const g = E('div', 'st');
    [[V.members, t('dv_members')], [V.stat[0], t('dv_active')], [V.stat[2], t('dv_wins')]].forEach(([a, b]) => { const x = E('div'); x.append(E('b', null, a), E('small', null, b)); g.append(x); });
    box.append(g);
    if (V.medals[0] + V.medals[1] + V.medals[2]) box.append(E('div', 'tst', t('tour_medals') + ': 🥇 ' + V.medals[0] + '  🥈 ' + V.medals[1] + '  🥉 ' + V.medals[2]));
    box.append(E('div', 'wname', t('dv_best')));
    if (!V.rows.length) box.append(E('p', 'note ctr', t('dv_none')));
    V.rows.forEach((r, i) => {
      const row = act(E('div', 'lrow tapr' + (ME && r.id === ME.id ? ' me' : '')), () => showPlayer(r.id, r));
      row.append(E('span', 'rk', i + 1), avatar(r), nameEl('b', 'grow', r), E('span', 'lv', t('tour_games', {n: r.games})), E('span', 'vl', '🏆 ' + r.wins));
      box.append(row);
    });
    if (V.invite) wide(box, t('dv_join'), 'pri', () => openLink(V.invite));
  });
}
// ------------------------------------------------------------ ochiq (yakka) turnir: video → 3 savol → ariza → tayyorlik → jadval
const tdays = d => d >= 365 ? t('to_d_year') : d >= 30 ? t('to_d_months', {n: Math.round(d / 30)}) : t('to_d_days', {n: d});
const tzd = ts => new Date((ts + 5 * 3600) * 1000);                       // Toshkent vaqti (UTC+5)
const tclock = ts => { const d = tzd(ts); return String(d.getUTCHours()).padStart(2, '0') + ':' + String(d.getUTCMinutes()).padStart(2, '0'); };
const tdate = ts => { const d = tzd(ts); return d.getUTCDate() + '-' + t('cal_months').split(',')[d.getUTCMonth()] + ', ' + t('cal_wdays').split(',')[(d.getUTCDay() + 6) % 7]; };
let TVID = null, TQ = {a: [], bad: null};
const tnow = V => V.now + Math.round((Date.now() - (V.at || Date.now())) / 1000);   // server vaqti (soniya)
const clk = s => { s = Math.max(0, s | 0); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60, z = n => String(n).padStart(2, '0');
  return s >= 86400 ? dur(s) : h ? h + ':' + z(m) + ':' + z(x) : m + ':' + z(x); };
function tourLocked() {                            // ochiq turnir: oddiy o'yinlar yopiqmi (server ham tekshiradi — bu faqat ko'rinish)
  const V = TOURV;
  if (!V || V.kind !== 'open' || !V.lockall) return false;
  return !!V.locked || V.state === 'run' || (V.state === 'reg' && !!V.start && tnow(V) >= V.lock_at);
}
function tourPill(V, st) {                         // holat belgisi: jonli / sana / ariza / yakun
  return st === 'run' ? ['live', '🔴 ' + t('th_live')] : st === 'done' ? ['done', '✅ ' + t('th_done')] : st === 'skip' ? ['done', t('th_skip')]
    : (V && V.start) ? ['date', '🗓 ' + tclock(V.start)] : ['reg', t('th_reg')];
}
function tourLine(V, st) {                         // asosiy qator: nima bo'lyapti (har soniyada yangilanadi)
  const n2 = tnow(V), nx = (V.next_round || 0) - Math.round((Date.now() - (V.at || Date.now())) / 1000);
  if (st === 'run') return V.live && V.live.length ? t('th_run', {n: V.round, k: V.live.length}) : nx > 0 ? t('th_break', {n: V.round, s: clk(nx)}) : t('th_final');
  if (st === 'done') return t('th_done_sub');
  if (st === 'skip') return t('to_st_skip');
  if (V.start) return n2 < V.start ? t('th_in', {t: clk(V.start - n2)}) : t('th_wait_pl');
  return V.bots ? t('th_count', {c: V.count}) : t('to_count', {c: V.count, m: V.need});
}
function tourSub(V, st) {                          // ikkinchi qator: qachon (yakunga qancha / sana)
  if (st === 'run') return t('th_end', {t: clk(V.end - tnow(V))});
  if (st === 'reg') return V.start ? tdate(V.start) + ', ' + tclock(V.start) + '–' + tclock(V.end - 60) : t('to_date_none', {m: V.need});
  return '';
}
function tourBest(V) {                             // tomosha uchun eng qiziq stol: o'zi o'tirgan bo'lsa — o'sha, aks holda eng ko'p tirik o'yinchili
  const ts = (V.tables || []).filter(x => x.phase !== 'over');
  return (ts.find(x => x.me) || ts.sort((a, b) => (b.alive || 0) - (a.alive || 0))[0] || {}).code || (V.live || [])[0];
}
function tourGo(V, code) {                         // stolga: o'zining stoli bo'lsa — o'yinga qaytadi, aks holda tomosha
  closeSheet();
  if (V.my_table && (!code || code === V.my_table)) send({t: 'tour_watch', code: V.my_table});   // server o'yinchini o'z stoliga qaytaradi
  else send({t: 'tour_watch', code: code || tourBest(V)});
}
let tourAsked = 0;
function tourHome() {                              // bosh sahifa: ochiq turnir bloki («Oynaw» tugmasi ostida)
  const tb = (PROFILE || {}).tour;
  if (!tb || tb.kind !== 'open' || !['reg', 'run', 'done'].includes(tb.state)) return null;
  const V = TOURV && TOURV.kind === 'open' ? TOURV : null;
  if (!V) { if (Date.now() - tourAsked > 5000) { tourAsked = Date.now(); send({t: 'tour'}); } return null; }
  const st = V.state, me = V.me, n2 = tnow(V), c = E('div', 'thome ' + st), top = act(E('div', 'thr'), showTour), mid = E('div', 'grow');
  const pill = tourPill(V, st);
  mid.append(E('b', null, t('to_title') + (V.test ? ' 🧪' : '')), E('small', 'tcd', tourLine(V, st)));
  if (tourSub(V, st)) mid.append(E('small', 'tsub', tourSub(V, st)));
  top.append(E('div', 'thi', '🏆'), mid, E('span', 'tpill ' + pill[0], pill[1]));
  c.append(top);
  if (st === 'reg' && !V.start) { const bar = E('div', 'tbar'), f = E('i'); f.style.width = Math.min(100, Math.round(V.count * 100 / Math.max(1, V.need))) + '%'; bar.append(f); c.append(bar); }
  if (me && (st !== 'reg' || me.games)) {          // o'z natijasi: o'rin, ochko (oxirgi o'zgarish bilan), o'yinlar, g'alabalar
    const g = E('div', 'tmes' + (V.hide ? ' c3' : ''));
    const d = me.d ? E('i', me.d > 0 ? 'up' : 'dn', (me.d > 0 ? '+' : '') + me.d) : null;
    [...(V.hide ? [] : [[me.place ? '#' + me.place : '—', t('th_place')]]), [me.elo, 'ELO', d], [me.games, t('th_games')], [me.wins, t('th_wins')]].forEach(([x, l, extra]) => {
      const k = E('div'), bb = E('b', null, String(x)); if (extra) bb.append(extra); k.append(bb, E('small', null, l)); g.append(k);
    });
    c.append(g);
  }
  if (V.hide && st === 'run') c.append(E('div', 'tlock thid', '🔒 ' + t('to_hide', {t: tclock(V.reveal)})));   // natijalar yakungacha yashirin
  if ((st === 'run' || st === 'done') && V.table.length) {   // kuchli uchlik — ochkosi bilan
    const tl = E('div', 'tmini');
    V.table.slice(0, 3).forEach((p, i) => { const r = E('div', 'tmr' + (ME && p.id === ME.id ? ' me' : '')); r.append(E('span', null, ['🥇', '🥈', '🥉'][i]), E('span', 'grow', p.name), E('b', null, p.elo)); tl.append(r); });
    c.append(tl);
  }
  const ready = me && st !== 'done' && V.start && n2 >= V.checkin;
  let status = '';
  if (me && st === 'run') status = V.my_table ? t('to_status_play') : me.checked ? t('to_ready_on') : t('to_status_rest');
  else if (me && st === 'reg') status = ready ? (me.checked ? t('to_ready_on') : t('th_ready_ask')) : V.start ? t('to_checkin_at', {t: tclock(V.checkin)}) : t('to_reg_done');
  if (status) c.append(E('div', 'tstat', status));
  if (tourLocked()) c.append(E('div', 'tlock', '🔒 ' + t('to_lock_now')));
  const row = E('div', 'tbtns'), b = (label, cls, fn) => row.append(act(E('button', 'btn ' + (cls || ''), label), fn));
  const watch = st === 'run' && (V.live || []).length && !V.my_table;
  if (st === 'run' && V.my_table) b(t('to_mytable'), 'pri', () => tourGo(V, V.my_table));
  else if (watch && !(me && ready && !me.checked)) b('👁 ' + t('th_watch'), 'pri', () => tourGo(V));   // turnir ketyapti — avvalo tomosha
  else if (!me && (st === 'reg' || st === 'run') && V.can_reg !== 'tour_closed') b(t('th_join'), 'pri', showTour);
  else if (ready && !me.checked) { b(t('to_ready_btn'), 'pri', () => send({t: 'tour_ready'})); if (watch) b('👁', 'ico', () => tourGo(V)); }
  if (st === 'done') b('🏆 ' + t('th_results'), '', showTour);
  else b(row.children.length > 1 ? '📊' : '📊 ' + t('th_table'), row.children.length > 1 ? 'ico' : '', showTour);
  c.append(row);
  return c;
}
function tourHomeTick() {                          // har soniyada: blokdagi va turnir oynasidagi qolgan vaqt
  const V = TOURV;
  if (!V || V.kind !== 'open') return;
  document.querySelectorAll('.thome .tcd, .thero .tcd').forEach(el => { el.textContent = tourLine(V, V.state); });
  document.querySelectorAll('.thome .tsub, .thero .tsub').forEach(el => { el.textContent = tourSub(V, V.state); });
}
function tourOpen(box, V) {
  const st = V.state, n2 = tnow(V), me = V.me, vid = V.video, live = st === 'reg' || st === 'run';
  // 1) bosh qism: holat, vaqt, sana
  const hero = E('div', 'thero ' + st), pill = tourPill(V, st), hm = E('div', 'grow');
  hm.append(E('b', 'tcd', tourLine(V, st)), E('small', 'tsub', tourSub(V, st)));
  const hr = E('div', 'thr'); hr.append(E('div', 'thi', '🏆'), hm, E('span', 'tpill ' + pill[0], pill[1]));
  hero.append(hr);
  if (st === 'reg') {
    const bar = E('div', 'tbar'), fill = E('i');
    fill.style.width = Math.min(100, Math.round(V.count * 100 / Math.max(1, V.need))) + '%'; bar.append(fill);
    hero.append(bar, E('small', 'tcnt', (V.bots ? t('th_count', {c: V.count}) : t('to_count', {c: V.count, m: V.need})) + (V.start ? ' · ' + t('to_ready_n', {n: V.ready}) : '')));
  }
  box.append(hero);
  if (V.test) box.append(E('div', 'gain', t('tour_test') + (V.bots ? ' · ' + t('to_bots', {n: V.bots}) : '')));
  if (V.lockall && live && V.start) box.append(E('div', 'tlock', '🔒 ' + (tourLocked() ? t('to_lock_now') : t('to_lock_at', {t: tclock(V.lock_at)}))));
  // 2) o'zim: o'rin, ochko, o'yinlar, holat va tugmalar
  if (me) {
    const mc = E('div', 'tme'), g = E('div', 'tmes' + (V.hide ? ' c3' : ''));
    const d = me.d ? E('i', me.d > 0 ? 'up' : 'dn', (me.d > 0 ? '+' : '') + me.d) : null;
    [...(V.hide ? [] : [[me.place ? '#' + me.place : '—', t('th_place')]]), [me.elo, 'ELO', d], [me.games + (me.games < V.rules.rank ? '/' + V.rules.rank : ''), t('th_games')], [me.wins, t('th_wins')]].forEach(([x, l, extra]) => {
      const k = E('div'), bb = E('b', null, String(x)); if (extra) bb.append(extra); k.append(bb, E('small', null, l)); g.append(k);
    });
    mc.append(E('div', 'wname', t('to_my')), g);
    if (me.games && me.games < V.rules.rank) mc.append(E('small', 'note', t('to_me_cal', {e: me.elo, g: me.games, m: V.rules.rank})));
    if (live && V.start) {
      if (n2 >= V.checkin) {
        if (st === 'run' && V.my_table) { mc.append(E('div', 'gain', t('to_status_play'))); wide(mc, t('to_mytable'), 'pri', () => tourGo(V, V.my_table)); }
        else if (me.checked) { mc.append(E('div', 'gain', t('to_ready_on'))); wide(mc, t('to_rest_btn'), '', () => send({t: 'tour_ready', on: false})); }
        else { if (st === 'run') mc.append(E('div', 'gain no', t('to_status_rest'))); wide(mc, t('to_ready_btn'), 'pri', () => send({t: 'tour_ready'})); }
      } else mc.append(E('p', 'note', t('to_checkin_at', {t: tclock(V.checkin)})));
    } else if (live) mc.append(E('div', 'gain', t('to_reg_done')));
    if (st === 'reg') wide(mc, t('to_share'), '', shareRef);
    box.append(mc);
  }
  // 3) hali ariza bermagan: uch qadam va hozirgi qadamning tugmasi (turnir ketayotganda — stollar va jadvaldan keyin)
  const steps = () => {
    if (me || !live || V.can_reg === 'tour_closed') return;
    box.append(E('div', 'wname', st === 'run' ? t('to_steps_late') : t('to_steps')));
    [[t('to_s1'), vid.done], [t('to_s2'), vid.quiz], [t('to_s3'), false]].forEach(([label, ok], i) => { const r = E('div', 'it tstep' + (ok ? ' ok' : '')); r.append(E('div', 'il', (ok ? '✓ ' : (i + 1) + '. ') + label)); box.append(r); });
    if (V.test && V.bots) wide(box, t('to_reg_btn'), 'pri', () => send({t: 'tour_reg'}));          // botlar bilan sinov — video va savolsiz
    else if (!vid.done) wide(box, vid.pos > 5 ? t('to_watch_more', {p: Math.min(99, Math.round(vid.pos * 100 / vid.len))}) : t('to_watch', {m: Math.max(1, Math.round(vid.len / 60))}), 'pri', () => tourVideo());
    else if (!vid.quiz) { wide(box, t('to_quiz_btn'), 'pri', showTourQuiz); wide(box, t('to_watch', {m: Math.max(1, Math.round(vid.len / 60))}), '', () => tourVideo(0)); }
    else if (!V.can_reg) wide(box, t('to_reg_btn'), 'pri', () => send({t: 'tour_reg'}));
    else box.append(E('p', 'note', t(V.can_reg, {n: V.rules.min_games})));
  };
  if (st !== 'run') steps();
  // 4) jonli stollar: har biri — kimlar, nechta tirik, qaysi bosqich; tomosha qilish
  if (st === 'run') {
    box.append(E('div', 'wname', (V.live.length ? '🔴 ' : '⏸ ') + t('to_live_tables', {n: V.round})));
    if (!V.live.length) box.append(E('div', 'tbreak', t('tour_next_round', {s: Math.max(0, V.next_round - Math.round((Date.now() - V.at) / 1000))})));
    (V.tables || []).forEach((x, i) => {
      const r = E('div', 'ttbl' + (x.me ? ' me' : '')), l = E('div', 'grow');
      const ph = !x.phase ? '' : x.phase === 'night' ? '🌙 ' + t('to_ph_night', {d: x.day}) : x.phase === 'day' || x.phase === 'vote' || x.phase === 'defense' || x.phase === 'verdict' ? '☀️ ' + t('to_ph_day', {d: x.day}) : x.phase === 'over' ? '🏁 ' + t('to_ph_over') : '🃏 ' + t('to_ph_start');
      l.append(E('b', null, t('to_tbl', {i: i + 1}) + (x.me ? ' · ' + t('to_tbl_me') : '')), E('small', null, [ph, t('to_tbl_sub', {n: x.n || 0, a: x.alive || 0}), x.watch ? '👁 ' + x.watch : ''].filter(Boolean).join(' · ')));
      if (x.top && x.top.length) l.append(E('small', 'ttop', x.top.map(([nm, e]) => nm + (e != null ? ' ' + e : '')).join(' · ')));
      r.append(l, act(E('button', 'btn ' + (x.me ? 'pri' : ''), x.me ? '▶' : '👁'), () => tourGo(V, x.code)));
      box.append(r);
    });
  }
  // 5) ochko jadvali (ELO): o'rin, ism, rayon, o'yinlar/g'alabalar, ochko va oxirgi o'zgarish. Yashirin bo'lsa — yakungacha faqat e'lon
  if (V.hide) {
    box.append(E('div', 'wname', '📊 ' + t('to_elo_title')), E('div', 'tlock thid', '🔒 ' + t('to_hide', {t: tclock(V.reveal)})), E('p', 'note', t('to_hide_sub')));
  } else if ((st === 'run' || st === 'done') && (V.table.length || (V.cal_list || []).length)) {
    box.append(E('div', 'wname', '📊 ' + t('to_elo_title')));
    if (V.hide_admin) box.append(E('p', 'note gold', t('to_hide_admin')));
    const head = E('div', 'telo th'); head.append(E('span', 'rk', '#'), E('span', 'grow', t('to_col_pl')), E('span', 'tg', t('to_col_g')), E('span', 'te', 'ELO')); box.append(head);
    const rowOf = (p, rk) => {
      const r = E('div', 'telo' + (ME && p.id === ME.id ? ' me' : '') + (p.bot ? ' bot' : '')), l = E('div', 'grow');
      l.append(E('b', null, p.name), E('small', null, [dName(p.district), p.ready && st === 'run' && !p.bot ? '✋ ' + t('th_rd') : ''].filter(Boolean).join(' · ')));
      const e = E('span', 'te'); e.append(E('b', null, p.elo)); if (p.d) e.append(E('i', p.d > 0 ? 'up' : 'dn', (p.d > 0 ? '+' : '') + p.d));
      r.append(E('span', 'rk', rk), l, E('span', 'tg', p.games + ' / ' + p.wins), e);
      if (!p.bot) act(r, () => showPlayer(p.id, {id: p.id, name: p.name, look: {}}));
      box.append(r);
    };
    V.table.forEach((p, i) => rowOf(p, ['🥇', '🥈', '🥉'][i] || i + 1));
    if ((V.cal_list || []).length) { box.append(E('div', 'wname tcal', '⏳ ' + t('to_cal_list', {r: V.rules.rank}))); V.cal_list.forEach(p => rowOf(p, '·')); }
    if (V.rest > (V.cal_list || []).length) box.append(E('p', 'note', t('to_rest', {n: V.rest, m: V.rules.rank})));
  } else if (st === 'reg' && V.count) box.append(E('p', 'note', t('to_elo_soon')));
  if (st === 'run') steps();
  // 6) ochko qanday hisoblanadi
  const how = E('details', 'thow'); how.append(E('summary', null, '❓ ' + t('to_elo_how')), E('p', 'perks', t('to_elo_text', {c: V.rules.cal, r: V.rules.rank, m: V.rules.max})));
  if (st === 'run') how.open = false; box.append(how);
  // 7) sovrinlar
  const P2 = V.prizes, pz = E('details', 'thow'), pl = E('p', 'perks');
  pl.textContent = P2.top.map(([i, d, g]) => ['🥇', '🥈', '🥉'][i - 1] + ' ' + t('to_p_top', {i, d: tdays(d), g}) + (i === 1 ? t('to_p_crown') : '')).join('\n') + '\n' + t('to_p10', {d: tdays(P2.top10[0]), g: P2.top10[1]})
    + '\n' + t('to_ppart', {n: V.rules.rank, d: tdays(P2.part[0]), g: P2.part[1], c: P2.part[2]}) + '\n' + t('to_pnom', {g: P2.nom})
    + '\n\n' + t('to_pref', {n: P2.ref_need, g: P2.ref[0], d: P2.ref[1], a: P2.ref_top[0], b: P2.ref_top[1], c: P2.ref_top[2]});
  pz.append(E('summary', null, '🎁 ' + t('to_prizes')), pl);
  pz.open = st === 'reg';
  box.append(pz);
  box.append(E('p', 'note', (V.start ? '' : t('to_sub') + ' ') + t('to_rules', {c: V.rules.cal, r: V.rules.rank})));
  if (me && st === 'reg') box.append(act(E('button', 'btn admback', t('to_unreg')), () => confirmBox(t('to_unreg') + '?', ok => { if (ok) send({t: 'tour_unreg'}); })));
}
function tourVideo(from) {                         // to'liq ekranli vertikal video; oldinga o'tkazib bo'lmaydi (ko'rilgan joygacha — mumkin)
  const V = TOURV;
  if (!V || !V.video || TVID) return;
  closeSheet();
  const vd = V.video, ov = E('div', 'tvid'), v = E('video'), bar = E('div', 'tvbar'), fill = E('i'), x = E('button', 'tvx', '✕'), tap = E('div', 'tvtap', t('to_v_tap')), msg = E('div', 'tvmsg');
  let maxPos = vd.done ? vd.len : vd.pos, last = 0, sent = maxPos, closed = false;
  v.src = vd.src + '?v=' + (VER || ''); v.playsInline = true; v.setAttribute('playsinline', ''); v.setAttribute('webkit-playsinline', ''); v.preload = 'auto'; v.controls = false;
  bar.append(fill); ov.append(v, tap, msg, bar, x); document.body.append(ov);
  Music.play(null);
  const ping = force => { if (force || maxPos - sent >= 5) { sent = maxPos; send({t: 'tour_video', pos: Math.round(maxPos * 10) / 10}); } };
  send({t: 'tour_video', pos: Math.min(maxPos, vd.pos)});   // ochilish: server vaqt hisobini shu paytdan boshlaydi
  v.onloadedmetadata = () => { const s0 = from != null ? from : vd.done ? 0 : Math.max(0, maxPos - 3); try { v.currentTime = Math.min(s0, Math.max(0, v.duration - 1)); last = v.currentTime; } catch (e) {} };
  v.ontimeupdate = () => {
    if (v.currentTime - last > 1.5 && v.currentTime > maxPos + 1.5) { v.currentTime = maxPos; toast(t('to_v_noskip')); }
    else maxPos = Math.max(maxPos, v.currentTime);
    last = v.currentTime;
    fill.style.width = (v.duration ? v.currentTime * 100 / v.duration : 0) + '%';
    ping();
  };
  function close(done) {
    if (closed) return;
    closed = true; ping(true);
    try { v.pause(); } catch (e) {}
    ov.remove(); TVID = null;
    if (!S) Music.play('lobby');
    setTimeout(() => { if (done && TOURV && TOURV.video && !TOURV.video.quiz) showTourQuiz(); else showTour(); }, 300);
  }
  v.onended = () => { maxPos = Math.max(maxPos, v.duration || vd.len); ping(true); msg.textContent = t('to_v_done'); msg.classList.add('on'); setTimeout(close, 1800, true); };
  v.onclick = tap.onclick = () => { if (v.paused) { v.play().catch(() => {}); tap.classList.add('hide'); } else { v.pause(); tap.classList.remove('hide'); } };
  x.onclick = () => close(false);
  TVID = {close, v};
  v.play().then(() => tap.classList.add('hide')).catch(() => {});      // o'zi boshlanmasa — «bosıń» yozuvi qoladi
}
function showTourQuiz() {
  const V = TOURV;
  if (!V) return;
  sheet('tquiz', () => t('to_quiz_title'), box => {
    [[3, 'tq1'], [3, 'tq2'], [2, 'tq3']].forEach(([n, k], i) => {
      box.append(E('div', 'wname tqq' + (TQ.bad && TQ.bad.includes(i) ? ' bad' : ''), (i + 1) + '. ' + t(k)));
      const seg = E('div', 'seg tqa');
      for (let j = 0; j < n; j++) { const b = E('button', TQ.a[i] === j ? 'on' : '', t(k + '_' + j)); b.onclick = () => { TQ.a[i] = j; reopenSheet(); }; seg.append(b); }
      box.append(seg);
    });
    if (TQ.bad && TQ.bad.length) { box.append(E('p', 'note', t('to_quiz_bad'))); wide(box, t('to_quiz_rewatch'), '', () => tourVideo(V.video.at[TQ.bad[0]])); }
    const b = wide(box, t('to_quiz_send'), 'pri', () => send({t: 'tour_quiz', a: [0, 1, 2].map(i => TQ.a[i] == null ? -1 : TQ.a[i])}));
    b.disabled = [0, 1, 2].some(i => TQ.a[i] == null);
  });
}
function onTourQuiz(d) {
  if (d.ok) { TQ = {a: [], bad: null}; hap('ok'); showTour(); }
  else if (!d.bad) { toast(t('tour_need_video')); showTour(); }
  else { TQ.bad = d.bad; d.bad.forEach(i => { TQ.a[i] = null; }); hap('err'); if (sheetKind === 'tquiz') reopenSheet(); else showTourQuiz(); }
}
function showTour() {
  send({t: 'tour'});
  sheet('tour', () => t(TOURV && TOURV.kind === 'open' ? 'to_title' : 'tour_title'), box => {
    const V = TOURV;
    if (!V) { box.append(E('p', 'note ctr', '…')); return; }
    if (V.kind === 'open') return tourOpen(box, V);
    if (V.test) box.append(E('div', 'gain', t('tour_test')));
    const st = V.state;
    if (st === 'none') {
      box.append(E('div', 'tst', t(V.next_nom ? 'tour_next_nom' : 'tour_next', {t: t('tour_in', {t: dur(V.next)})})));
      box.append(E('p', 'perks', t('tour_about', {n: V.nom_games, v: V.vote_games})));
    } else box.append(E('div', 'tst', t('tour_st_' + st, {t: dur(V.left), n: V.round})));
    if (st === 'nom' || st === 'vote') {
      if (!V.district) { box.append(E('p', 'note', t('tour_need_district'))); wide(box, t('dist_pick_btn'), 'pri', showDistrict); }
      else {
        box.append(E('div', 'wname', t('tour_my_d', {d: dName(V.district)}) + ' · ' + t('tour_cands')));
        if (!V.cands.length) box.append(E('p', 'note ctr', t('tour_cands_none')));
        V.cands.forEach(c => {
          const row = E('div', 'it'), l = act(E('div', 'il tapr'), () => showPlayer(c.id, {id: c.id, name: c.name, look: {}}));
          l.append(E('b', null, c.name), E('small', null, t('tour_votes', {n: c.votes})));
          row.append(l);
          if (st === 'vote') {
            if (V.voted === c.id) row.append(E('span', 'rl', t('tour_voted')));
            else if (!V.can_vote) row.append(act(E('button', 'btn pri', t('tour_vote_btn')), () => send({t: 'tour_vote', id: c.id})));
          }
          box.append(row);
        });
        if (st === 'nom') {
          if (V.mine) wide(box, t('tour_unbe'), '', () => send({t: 'tour_nom', on: false}));
          else if (!V.can_nom) wide(box, t('tour_be'), 'pri', () => send({t: 'tour_nom'}));
          else box.append(E('p', 'note', t(V.can_nom, {n: V.nom_games, v: V.vote_games})));
        } else if (V.can_vote && V.can_vote !== 'tour_closed') box.append(E('p', 'note', t(V.can_vote, {n: V.nom_games, v: V.vote_games})));
      }
      box.append(E('p', 'note', t('tour_dcount', {n: V.districts, m: V.min})));
      box.append(E('p', 'perks', t('tour_about', {n: V.nom_games, v: V.vote_games})));
    } else if (st === 'lock' || st === 'run' || st === 'done') {
      if (st === 'lock' && V.me) {
        if (V.me.reserve) box.append(E('p', 'note', t('tour_reserve')));
        if (V.me.checked) box.append(E('div', 'gain', t('tour_ready_done')));
        else wide(box, t('tour_ready_btn'), 'pri', () => send({t: 'tour_ready'}));
      }
      if (st === 'run' && V.live.length) {
        box.append(E('div', 'wname', t('tour_live')));
        const row = E('div', 'admrow');
        V.live.forEach((code, i) => row.append(act(E('button', 'btn', t('tour_watch') + (V.live.length > 1 ? ' ' + (i + 1) : '')), () => { closeSheet(); send({t: 'tour_watch', code}); })));
        box.append(row);
      } else if (st === 'run' && V.next_round) box.append(E('p', 'note', t('tour_next_round', {s: V.next_round})));
      box.append(E('div', 'wname', t(st === 'lock' ? 'tour_reps' : 'tour_table')));
      V.table.forEach((p, i) => {
        const row = act(E('div', 'it tapr' + (ME && p.id === ME.id ? ' w' : '')), () => showPlayer(p.id, {id: p.id, name: p.name, look: {}})), l = E('div', 'il');
        l.append(E('b', null, (st === 'lock' ? '' : (['🥇', '🥈', '🥉'][i] || (i + 1) + '.') + ' ') + dName(p.district)), E('small', null, p.name + (st === 'lock' ? (p.checked ? ' · ✓' : '') : ' · ' + t('tour_games', {n: p.games}))));
        row.append(l);
        if (st !== 'lock') row.append(E('span', 'rl', p.elo));
        box.append(row);
      });
    }
    if ((V.medals || []).length) {
      box.append(E('div', 'wname', t('tour_medals')));
      V.medals.forEach(([d, g, s2, b]) => { const row = E('div', 'it'); row.append(E('div', 'il', dName(d)), E('span', 'rl', '🥇 ' + g + '  🥈 ' + s2 + '  🥉 ' + b)); box.append(row); });
    }
  });
}
function showReact() {
  if (!SHOP) return;
  sheet('react', () => t('react'), box => {
    const row = E('div', 'erow');
    for (const [k2, ch] of Object.entries(SHOP.react)) {
      const b = E('button', 'btn', ch);
      b.onclick = () => { hap('light'); send({t: 'emote', kind: k2}); closeSheet(); };
      row.append(b);
    }
    box.append(row);
  });
}
function onEmote(d) {                          // emoji o'rindiqdan ko'tariladi yoki boshqa o'yinchiga uchib boradi
  if (!S || !SHOP) return;
  const ch = SHOP.react[d.kind] || (SHOP.throw[d.kind] || [])[0], a = pos.get(d.from), b = d.to ? pos.get(d.to) : null;
  if (!ch || !a) return;
  const face = {like: 'happy', clap: 'happy', laugh: 'happy', wow: 'wow', think: 'think', angry: 'angry', tree: 'happy', santa: 'happy'}[d.kind];
  if (face) { setEmo(d.from, face, 2600); renderSeats(); }
  if (b) setTimeout(() => { if (S) { setEmo(d.to, ['rose', 'kiss', 'salute', 'gift', 'mandarin'].includes(d.kind) ? 'happy' : d.kind === 'snowball' ? 'wow' : 'angry', 2600); renderSeats(); } }, 640);
  const e = E('div', 'emo', ch);
  e.style.left = a[0] + 'px'; e.style.top = (a[1] - 10) + 'px';
  $('#rig').append(e);
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if (b) {
      e.classList.add('fly'); e.style.left = b[0] + 'px'; e.style.top = b[1] + 'px';
      setTimeout(() => { e.classList.add('hit'); hitSeat(d.to); if (ME && d.to === ME.id) hap('heavy'); if (d.kind === 'salute') ['🎆', '✨', '🎇'].forEach((c2, i) => setTimeout(() => burst(seatEls.get(d.to), c2, 'salute', 9), i * 220));
        if (d.kind === 'snowball') burst(seatEls.get(d.to), '❄️', 'snow', 10);
        if (d.kind === 'gift') burst(seatEls.get(d.to), '✨', 'spark', 8); }, 620);
    } else { e.classList.add('up'); e.style.top = (a[1] - 90) + 'px'; }
  }));
  setTimeout(() => e.remove(), b ? 1100 : 1800);
}

// ------------------------------------------------------------ boshqaruv
seatsEl.addEventListener('click', e => {
  const s = e.target.closest('.seat');
  if (!s || !S) return;
  Voice.unlock();
  const id = +s.dataset.id, me = S.me, p = byId(id);
  if (!me || !p) return;
  const act = me.act;
  if (act && !act.done && act.targets.includes(id)) { sel = id; hap('light'); render(); return; }
  if (S.phase === 'vote' && canVote() && p.alive && id !== me.id) { send({t: 'vote', target: id}); hap('medium'); return; }
  if (id === me.id) { if (me.role) showCard(); else showWard(); return; }
  if (S.phase === 'lobby' && S.host === me.id && p.bot) { confirmBox(t('kick_bot'), ok => ok && send({t: 'kick', target: id})); return; }
  showPlayer(id);
});
$('#bEmo').onclick = () => { Voice.unlock(); showReact(); };
sayEl.addEventListener('submit', e => {
  e.preventDefault(); Voice.unlock();
  const v = inp.value.trim();
  if (v && !inp.disabled) { send({t: 'chat', text: v}); inp.value = ''; }
  sayEl.classList.toggle('has', !!inp.value.trim());
});
inp.addEventListener('input', () => sayEl.classList.toggle('has', !!inp.value.trim()));   // yozuv bor — ➤, yo'q — 🎙 (Telegram'dagidek)
// 🎙 — Telegram'dagidek (02.12.2026, Nauka): bosib turib gapiriladi, qo'yib yuborilsa to'xtaydi; bosib turib yuqoriga tortilsa — qulflanadi
// (qo'l bo'shaydi), qulflangan mikrofon 🎙 ni yana bosganda to'xtaydi. Qisqa bosish — qanday ishlatish haqida eslatma.
let pttY = null, pttT0 = 0, pttLock = false, pttId = null;
function pttUi() {                             // mikrofon hali ochilmagan bo'lsa (birinchi bosish, ~0,5 s) — «ulanmoqda», ochilgach — qizil
  const wait = (pttY !== null || pttLock) && !Voice.micLive;
  sayEl.classList.toggle('rec', pttY !== null && !pttLock);
  sayEl.classList.toggle('lockd', pttLock);
  sayEl.classList.toggle('wait', wait);
  $('#rec').textContent = wait ? t('mic_wait') : pttLock ? t('mic_lockd') : pttY !== null ? t('mic_hold') : '';
}
function pttReset() { if (pttLock || pttY !== null) { pttLock = false; pttY = null; Voice.hold(false); } pttUi(); }
bMic.addEventListener('pointerdown', e => {
  e.preventDefault();
  Voice.unlock();
  if (pttLock) { pttReset(); hap('light'); return; }       // qulflangan — bosilsa to'xtaydi
  pttY = e.clientY; pttT0 = performance.now(); pttId = e.pointerId;
  try { bMic.setPointerCapture(e.pointerId); } catch (x) {}
  pttUi();
  Voice.hold(true).then(ok => { if (!ok && !pttLock) pttY = null; else if (ok) hap('light'); pttUi(); });   // tayyor — titraydi
});
bMic.addEventListener('pointermove', e => {
  if (pttY === null || pttLock || e.pointerId !== pttId) return;
  if (pttY - e.clientY > 56) { pttLock = true; pttY = null; Voice.lock(); pttUi(); hap('medium'); }
});
function pttEnd(e) {
  if (pttY === null || e.pointerId !== pttId) return;
  const quick = performance.now() - pttT0 < 280;
  pttY = null; Voice.hold(false); pttUi();
  if (quick) toast(t('mic_hint'), 4500);
}
bMic.addEventListener('pointerup', pttEnd);
bMic.addEventListener('pointercancel', pttEnd);
bMic.addEventListener('contextmenu', e => e.preventDefault());
$('#bMenu').onclick = () => { Voice.unlock(); showMenu(); };
$('#bRole').onclick = () => { Voice.unlock(); showCard(); };
window.addEventListener('resize', () => { if (S) render(); });
if (window.ResizeObserver) new ResizeObserver(() => { if (S) { renderSeats(); renderLines(); } }).observe(scene);   // sahna o'lchami o'zgarsa — stol qayta joylashadi
document.addEventListener('pointerdown', () => Voice.unlock(), {passive: true});
inp.addEventListener('focus', () => { app.classList.add('typing'); setTimeout(() => { fitKb(); if (S) render(); logEl.scrollTop = logEl.scrollHeight; }, 350); });
inp.addEventListener('blur', () => { app.classList.remove('typing'); setTimeout(() => { fitKb(); if (S) render(); }, 150); });
// Yozish paytida klaviatura (02.12.2026, Nauka: «yozayotganda chat tepaga ko'tarilib, stol qisilib qolyapti»): chat ixcham (style.css .typing),
// iPhone'da esa ilova ko'rinadigan qismga joylashadi — iOS klaviatura ochilganda butun sahifani yuqoriga surib yubormasin.
const VV = window.visualViewport;
function fitKb() {
  if (!VV) return;
  const kb = app.classList.contains('typing') && VV.height < innerHeight - 80;
  if (kb) { app.style.height = Math.round(VV.height) + 'px'; app.style.top = Math.round(VV.offsetTop) + 'px'; }
  else if (app.style.top) { app.style.top = ''; app.style.height = ''; fitH(); }
}
if (VV) { VV.addEventListener('resize', fitKb); VV.addEventListener('scroll', fitKb); }

// Kompyuterdagi Telegram havola orqali ilovani to'liq ekranda ochadi (botda shunday sozlangan — telefon uchun). Kompyuterda bu kerak emas
// (ilova telefon ko'rinishida), ustiga ba'zi mijozlarda (Linux, ikkinchi monitor — Nauka 20.11.2026) veb-oyna to'liq ekranda ekrandan
// tashqariga joylashib, bo'm-bo'sh ko'rinadi. Shuning uchun kompyuterda ilova ochilishi bilan to'liq ekrandan o'zi chiqadi (oddiy oyna).
// Balandlik ham kompyuterda Telegram xabaridan emas, oynaning o'zidan olinadi; telefonda Telegram bergan balandlik yaroqsiz (juda
// kichik) bo'lsa — oynaning o'zidan.
const DESK = !!tg && !/android|ios/.test(tg.platform || '');
let fsAtStart = false;
function deskWindowed() {
  if (!DESK || !tg.exitFullscreen || !(tg.isVersionAtLeast && tg.isVersionAtLeast('8.0'))) return;
  const t0 = performance.now();
  const out = () => { if (tg.isFullscreen && performance.now() - t0 < 5000) { fsAtStart = true; try { tg.exitFullscreen(); } catch (e) {} } };
  out(); tg.onEvent('fullscreenChanged', out);   // faqat ochilish paytida: keyin foydalanuvchi o'zi to'liq ekran qilsa — tegilmaydi
}
function fitH() {
  let h = 0;
  try { h = +tg.viewportHeight || 0; } catch (e) {}
  const own = DESK || h < 120;
  app.style.height = own ? ((window.CSS && CSS.supports && CSS.supports('height', '100dvh')) ? '100dvh' : '100vh') : '';
  return h;
}
let viewSaid = false;
function viewDiag() {                          // g'alati holat (balandlik yo'q yoki kompyuterda to'liq ekran) — bir marta server jurnaliga
  if (!tg || viewSaid) return;
  const h = fitH();
  if (h >= 120 && !fsAtStart && !(DESK && tg.isFullscreen)) return;
  viewSaid = true;
  send({t: 'diag', k: 'view', m: [tg.platform, tg.version, innerWidth + 'x' + innerHeight, 'tg=' + h, 'fs0=' + (fsAtStart ? 1 : 0), 'fs=' + (tg.isFullscreen ? 1 : 0), 'exp=' + (tg.isExpanded ? 1 : 0)].join(' ')});
}
if (tg) {
  try {
    tg.ready(); tg.expand(); fitH(); deskWindowed();
    window.addEventListener('resize', fitH);
    tg.onEvent('viewportChanged', fitH);
    if (tg.setHeaderColor) tg.setHeaderColor('#070b1d');
    if (tg.setBackgroundColor) tg.setBackgroundColor('#070b1d');
    if (tg.disableVerticalSwipes) tg.disableVerticalSwipes();
    if (tg.isVersionAtLeast && tg.isVersionAtLeast('8.0') && /android|ios/.test(tg.platform || '') && tg.requestFullscreen) tg.requestFullscreen();
    tg.BackButton.onClick(() => { if (!sheetEl.classList.contains('hide')) closeSheet(); else if (!cardEl.classList.contains('hide')) cardEl.classList.add('hide'); else if (S) leave(); });
    tg.onEvent('viewportChanged', () => { if (S) render(); });
    tg.onEvent('homeScreenAdded', () => { HS = 'added'; send({t: 'hs', ev: 'added'}); toast(t('hs_done')); if (!S) renderHome(); });
    hsCheck();
    tg.onEvent('shareMessageFailed', e => { if (shareLast && (!e || e.error !== 'USER_DECLINED')) plainShare(shareLast.url, shareLast.text); });   // karta yuborilmadi — oddiy havola
  } catch (e) {}
} else if (!qs.get('dev')) {
  fatal = true; $('#boot').textContent = 'Bul qosımshanı Telegram ishinde ashıń.'; $('#boot').className = 'err';
}
if (!fatal) connect();

// faqat sinov uchun (Telegramdan tashqarida): ?dev=1&auto=7 — botlar bilan avtomatik boshlash, ?mic=1 — mikrofon
if (qs.get('dev') && (!tg || tg.initData === 'fake')) {   // 'fake' — brauzer sinovidagi soxta Telegram mijozi (tools/s55.mjs)
  window.__mafia = {canStory, shareStory, storyImage, showTasks, showPro, renderHome, showSettings, get HS() { return HS; }, setRef(v) { REFLINK = v; }, get wantSurvey() { return wantSurvey; }, get sheetKind() { return sheetKind; }, FANCY, get ws() { return ws; }, get wd() { return [wdN, Math.round(performance.now() - lastRx)]; }, get S() { return S; }, get ME() { return ME; }, get PROFILE() { return PROFILE; }, get SHOP() { return SHOP; }, get LOBBY() { return LOBBY; }, MUTED, Voice, Music, Narrator, send, render, admUser, nyFireworks, nyApply, get NYI() { return NYI; }, set nyOff(v) { nyOff = v; }};
  let did = false;
  setInterval(() => {
    if (qs.get('auto') && !did && ME) {
      if (!S && !wantRoom) { did = true; send({t: 'create'}); for (let i = 0; i < +qs.get('auto'); i++) send({t: 'bot'}); setTimeout(() => send({t: 'start'}), 600); }
    }
    if (qs.get('mic') && S && !Voice.micOn && !window.__micTry) { window.__micTry = 1; Voice.toggle(); }
    if (qs.get('mic') && S) send({t: 'dbg', v: {rx: Voice.rxN, mic: Voice.micOn}});
  }, 1000);
}
})();
