/* Personaj chizgichi: ko'rinish (look) → SVG (stul, kiyim, bosh, soch, bezaklar).
   Holatlar CSS orqali almashadi: uxlash (ko'z yumiq), o'lik (x x), gapirish (og'iz qimirlaydi), hissiyotlar (.emo-happy / sad / fear /
   angry / wow / think — qosh, ko'z, og'iz, ter va ko'z yoshi) — style.css dagi .chr qoidalari. */
window.Char = (() => {
  const SKIN = {s1: '#f8d9bd', s2: '#eac09a', s3: '#cf9668', s4: '#a06a44', s5: '#70482c'};
  const HC = {h1: '#1c1c1c', h2: '#4a2f1b', h3: '#8a5a2b', h4: '#d8b25a', h5: '#9aa0a6', h6: '#3b82f6', h7: '#ec4899'};
  const OC = {c1: '#3b82f6', c2: '#ef4444', c3: '#10b981', c4: '#f59e0b', c5: '#8b5cf6', c6: '#475569'};
  const DEF = {skin: 's2', hair: 'short', hc: 'h1', hat: 'none', gl: 'none', beard: 'none', outfit: 'tshirt', oc: 'c1', acc: 'none', chair: 'stool', aura: 'none', frame: 'none', enter: 'none'};
  const INK = '#1f2937', BODY = 'M10 100 Q12 76 36 71 L64 71 Q88 76 90 100Z';

  function shade(hex, k) {                   // k<0 — to'qroq, k>0 — ochroq
    const n = parseInt(hex.slice(1), 16);
    const f = v => Math.max(0, Math.min(255, Math.round(k < 0 ? v * (1 + k) : v + (255 - v) * k)));
    return '#' + [n >> 16, (n >> 8) & 255, n & 255].map(v => f(v).toString(16).padStart(2, '0')).join('');
  }

  const AURA = {gold: '#facc15', neon: '#22d3ee', red: '#ef4444'};
  const aura = c => `<circle cx="50" cy="46" r="52" fill="${c}" opacity=".16"/><circle cx="50" cy="46" r="43" fill="${c}" opacity=".2"/><circle cx="50" cy="46" r="33" fill="${c}" opacity=".24"/>`;

  // qor parchasi (6 qirrali): bayram buyumlari va qor nuri uchun
  const flake = (x, y, r, d) => `<g class="au-tw" style="animation-delay:${d}s" stroke="#f0f9ff" stroke-width="${(r * .24).toFixed(2)}" stroke-linecap="round">` +
    [0, 60, 120].map(a => { const c = Math.cos(a * Math.PI / 180) * r, s2 = Math.sin(a * Math.PI / 180) * r; return `<path d="M${(x - c).toFixed(1)} ${(y - s2).toFixed(1)} L${(x + c).toFixed(1)} ${(y + s2).toFixed(1)}"/>`; }).join('') + '</g>';
  // olmosga olinadigan harakatli nurlar (harakat — style.css dagi .au-* qoidalari)
  const star4 = (x, y, r, d) => `<path class="au-tw" style="animation-delay:${d}s" d="M${x} ${y - r} q${r * .22} ${r * .78} ${r} ${r} q${-r * .78} ${r * .22} ${-r} ${r} q${-r * .22} ${-r * .78} ${-r} ${-r} q${r * .78} ${-r * .22} ${r} ${-r}Z" fill="#fde68a"/>`;
  const AURAX = {
    rays: '<circle cx="50" cy="46" r="40" fill="#facc15" opacity=".2"/><g class="au-spin" fill="#fde68a" opacity=".42">' +
      Array.from({length: 12}, (_, i) => { const a = i * Math.PI / 6, b = a + .15, f = v => v.toFixed(1); return `<path d="M50 46 L${f(50 + 58 * Math.cos(a))} ${f(46 + 58 * Math.sin(a))} L${f(50 + 58 * Math.cos(b))} ${f(46 + 58 * Math.sin(b))}Z"/>`; }).join('') + '</g>',
    fire: '<g class="au-pulse"><path d="M50 -9 Q58 6 72 12 Q70 22 86 30 Q98 52 86 96 L14 96 Q2 52 14 30 Q30 22 28 12 Q42 6 50 -9Z" fill="#f97316" opacity=".34"/>' +
      '<path d="M50 4 Q56 16 68 22 Q66 32 78 40 Q86 60 76 96 L24 96 Q14 60 22 40 Q34 32 32 22 Q44 16 50 4Z" fill="#ef4444" opacity=".34"/></g>' +
      '<path class="au-tw" d="M14 40 q-5 -10 2 -18 q1 8 6 12Z" fill="#fdba74"/><path class="au-tw" style="animation-delay:.7s" d="M86 40 q5 -10 -2 -18 q-1 8 -6 12Z" fill="#fdba74"/>',
    champion: '<circle cx="50" cy="46" r="44" fill="#fde68a" opacity=".22"/><g class="au-spin" fill="#fde68a" opacity=".5">' +
      Array.from({length: 16}, (_, i) => { const a = i * Math.PI / 8, b = a + .1, f = v => v.toFixed(1); return `<path d="M50 46 L${f(50 + 60 * Math.cos(a))} ${f(46 + 60 * Math.sin(a))} L${f(50 + 60 * Math.cos(b))} ${f(46 + 60 * Math.sin(b))}Z"/>`; }).join('') + '</g>' +
      star4(10, 14, 5, 0) + star4(90, 14, 5, .6) + star4(4, 60, 4, 1.1) + star4(96, 60, 4, .3),
    snow: '<circle cx="50" cy="46" r="46" fill="#bae6fd" opacity=".16"/><circle cx="50" cy="46" r="35" fill="#e0f2fe" opacity=".16"/>' +
      flake(10, 18, 5, 0) + flake(90, 14, 6, .6) + flake(4, 56, 4, 1.2) + flake(96, 58, 4.5, .3) + flake(24, 0, 3.5, 1.5) + flake(76, -3, 4, .9) +
      flake(93, 86, 3.5, 1.8) + flake(8, 88, 4, .4),
    stars: '<circle cx="50" cy="46" r="46" fill="#a78bfa" opacity=".16"/><circle cx="50" cy="46" r="34" fill="#c4b5fd" opacity=".16"/>' +
      star4(12, 20, 5, 0) + star4(88, 16, 6, .5) + star4(6, 58, 4, 1) + star4(95, 54, 4.5, .3) + star4(26, 2, 3.5, 1.3) + star4(72, -2, 4, .8) + star4(92, 84, 3.5, 1.6) + star4(9, 86, 3.5, .2),
  };

  const CHAIR = {
    stool: '',
    plastic: '<rect x="22" y="38" width="56" height="60" rx="12" fill="#22c55e"/><rect x="29" y="45" width="42" height="6" rx="3" fill="#15803d"/><rect x="29" y="55" width="42" height="6" rx="3" fill="#15803d"/>',
    bean: '<path d="M8 99 Q4 60 26 40 Q50 24 74 40 Q96 60 92 99Z" fill="#7c3aed"/><path d="M20 96 Q18 66 34 50" stroke="#a78bfa" stroke-width="3" fill="none" stroke-linecap="round" opacity=".6"/>',
    kilem: '<rect x="13" y="18" width="74" height="81" rx="3" fill="#991b1b"/><rect x="17" y="22" width="66" height="73" fill="none" stroke="#facc15" stroke-width="1.6"/><rect x="20.5" y="25.5" width="59" height="66" fill="none" stroke="#1e3a8a" stroke-width="1.6"/>' +
      '<g fill="#facc15"><path d="M24 36 l4.5 -6 l4.5 6 l-4.5 6Z"/><path d="M67 36 l4.5 -6 l4.5 6 l-4.5 6Z"/><path d="M24 62 l4.5 -6 l4.5 6 l-4.5 6Z"/><path d="M67 62 l4.5 -6 l4.5 6 l-4.5 6Z"/><path d="M45.5 28 l4.5 -5 l4.5 5 l-4.5 5Z"/></g>' +
      '<g fill="#f8fafc"><circle cx="28.5" cy="36" r="1.3"/><circle cx="71.5" cy="36" r="1.3"/><circle cx="28.5" cy="62" r="1.3"/><circle cx="71.5" cy="62" r="1.3"/></g>',
    khan: '<path d="M11 99 L11 30 Q11 2 50 -5 Q89 2 89 30 L89 99Z" fill="#b8860b"/><path d="M18 99 L18 32 Q18 9 50 2 Q82 9 82 32 L82 99Z" fill="#0e7490"/><path d="M18 32 Q18 9 50 2 Q82 9 82 32" fill="none" stroke="#fde68a" stroke-width="2"/>' +
      '<path d="M26 32 q24 -19 48 0" stroke="#fde68a" stroke-width="1.3" fill="none" stroke-dasharray="2 2"/><g fill="#fde68a"><circle cx="50" cy="-5" r="4.4"/><circle cx="11.5" cy="30" r="3.6"/><circle cx="88.5" cy="30" r="3.6"/></g>' +
      '<circle cx="50" cy="-5" r="2" fill="#ef4444"/><circle cx="11.5" cy="30" r="1.5" fill="#22d3ee"/><circle cx="88.5" cy="30" r="1.5" fill="#22d3ee"/>',
    sled: '<rect x="16" y="30" width="68" height="10" rx="5" fill="#a0612b"/><rect x="18" y="44" width="64" height="9" rx="4.5" fill="#b8733a"/><rect x="18" y="57" width="64" height="9" rx="4.5" fill="#a0612b"/>' +
      '<rect x="18" y="70" width="64" height="9" rx="4.5" fill="#b8733a"/><path d="M22 30 V99 M78 30 V99" stroke="#7c4a1e" stroke-width="5" stroke-linecap="round"/>' +
      '<path d="M9 99 Q3 99 3 92 Q3 86 9 87" fill="none" stroke="#dc2626" stroke-width="4.5" stroke-linecap="round"/><path d="M91 99 Q97 99 97 92 Q97 86 91 87" fill="none" stroke="#dc2626" stroke-width="4.5" stroke-linecap="round"/>' +
      '<g fill="#fde68a"><circle cx="22" cy="35" r="2.4"/><circle cx="78" cy="35" r="2.4"/></g>',
    giftbox: '<rect x="12" y="32" width="76" height="67" rx="4" fill="#dc2626"/><rect x="12" y="32" width="76" height="9" rx="3" fill="#ef4444"/><rect x="44" y="32" width="12" height="67" fill="#facc15"/>' +
      '<path d="M50 30 Q34 14 30 24 Q28 32 50 31 Q72 32 70 24 Q66 14 50 30Z" fill="#facc15" stroke="#ca8a04" stroke-width="1.2"/><circle cx="50" cy="30" r="4" fill="#eab308"/>' +
      '<g fill="#fde68a" opacity=".85"><circle cx="24" cy="58" r="2.2"/><circle cx="76" cy="52" r="2.2"/><circle cx="28" cy="84" r="2.2"/><circle cx="72" cy="82" r="2.2"/></g>',
    snowman: '<circle cx="84" cy="84" r="17" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1"/><circle cx="84" cy="52" r="12.5" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1"/>' +
      '<rect x="74.5" y="35" width="19" height="4" rx="1.5" fill="#111827"/><rect x="77.5" y="22" width="13" height="15" rx="2" fill="#111827"/><rect x="77.5" y="32" width="13" height="3" fill="#dc2626"/>' +
      '<g fill="#111827"><circle cx="80" cy="49.5" r="1.5"/><circle cx="88" cy="49.5" r="1.5"/><circle cx="84" cy="77" r="1.6"/><circle cx="84" cy="85" r="1.6"/></g>' +
      '<path d="M84 53 L95 55.5 L84 56.5Z" fill="#f97316"/><path d="M79 58.5 q5 3 10 0" stroke="#111827" stroke-width="1.2" fill="none" stroke-linecap="round"/>' +
      '<path d="M73 64 Q84 70 95 64 L95 69 Q84 75 73 69Z" fill="#dc2626"/><path d="M90 68 l3 12 l5 -1 l-3 -11Z" fill="#b91c1c"/><path d="M68 76 L58 66 M100 76 L109 64" stroke="#7c4a1e" stroke-width="2" stroke-linecap="round"/>',
    wood: '<rect x="20" y="34" width="60" height="64" rx="8" fill="#8b5a2b"/><rect x="20" y="34" width="60" height="9" rx="4.5" fill="#a87340"/>' +
      '<rect x="27" y="46" width="7" height="50" rx="3" fill="#6e4420"/><rect x="46.5" y="46" width="7" height="50" rx="3" fill="#6e4420"/><rect x="66" y="46" width="7" height="50" rx="3" fill="#6e4420"/>',
    office: '<rect x="36" y="14" width="28" height="15" rx="7" fill="#232833"/><rect x="21" y="29" width="58" height="68" rx="17" fill="#2b303b"/><rect x="27" y="35" width="46" height="24" rx="10" fill="#3b4252"/>',
    leather: '<rect x="13" y="24" width="74" height="74" rx="19" fill="#7a1f24"/><rect x="13" y="24" width="74" height="12" rx="6" fill="#96292f"/>' +
      '<g fill="#5c161a"><circle cx="26" cy="46" r="2"/><circle cx="74" cy="46" r="2"/><circle cx="22" cy="64" r="2"/><circle cx="78" cy="64" r="2"/><circle cx="26" cy="82" r="2"/><circle cx="74" cy="82" r="2"/></g>',
    gamer: '<path d="M21 98 L17 42 Q17 9 50 7 Q83 9 83 42 L79 98Z" fill="#111827"/><path d="M24 96 L21 44 Q21 20 38 13 L36 22 Q29 28 29 46 L32 96Z" fill="#ef4444"/>' +
      '<path d="M76 96 L79 44 Q79 20 62 13 L64 22 Q71 28 71 46 L68 96Z" fill="#ef4444"/><rect x="40" y="12" width="20" height="9" rx="4.5" fill="#374151"/>',
    throne: '<path d="M13 99 L13 22 L22 5 L30 20 L40 0 L50 15 L60 0 L70 20 L78 5 L87 22 L87 99Z" fill="#d4a017"/><path d="M20 99 L20 30 Q50 15 80 30 L80 99Z" fill="#9b1c2e"/>' +
      '<path d="M20 30 Q50 15 80 30" fill="none" stroke="#fde68a" stroke-width="2"/><circle cx="40" cy="6" r="3" fill="#ef4444"/><circle cx="60" cy="6" r="3" fill="#3b82f6"/><circle cx="50" cy="19" r="2.6" fill="#22c55e"/>',
  };

  function outfit(kind, oc, sk2) {
    const dk = shade(oc, -0.52), dk2 = shade(oc, -0.68), lt = shade(oc, 0.45);
    switch (kind) {
      case 'hoodie': return `<path d="${BODY}" fill="${oc}"/><path d="M29 75 Q50 55 71 75 Q50 88 29 75Z" fill="${shade(oc, -0.28)}"/><path d="M45 82 v11 M55 82 v11" stroke="#fff" stroke-width="1.7" stroke-linecap="round" opacity=".85"/>`;
      case 'suit': return `<path d="${BODY}" fill="${dk}"/><path d="M40 71 L50 93 L60 71Z" fill="#f8fafc"/><path d="M35 71 L50 96 L42 71Z" fill="${dk2}"/><path d="M65 71 L50 96 L58 71Z" fill="${dk2}"/>`;
      case 'vest': return `<path d="${BODY}" fill="#f1f5f9"/><path d="M30 73 L45 72 L50 95 L48 100 L23 100 Q24 82 30 73Z" fill="${dk}"/><path d="M70 73 L55 72 L50 95 L52 100 L77 100 Q76 82 70 73Z" fill="${dk}"/>` +
        `<circle cx="50" cy="84" r="1.3" fill="${INK}"/><circle cx="50" cy="90" r="1.3" fill="${INK}"/>`;
      case 'chapan': return `<path d="${BODY}" fill="${oc}"/><path d="M21 100 V83 M29 100 V77 M37 100 V74 M63 100 V74 M71 100 V77 M79 100 V83" stroke="${lt}" stroke-width="3"/>` +
        `<path d="M42 71 L50 85 L58 71Z" fill="#f8fafc"/><path d="M38 71 L50 91 L62 71" fill="none" stroke="#f5c451" stroke-width="4" stroke-linejoin="round"/>`;
      case 'trench': return `<path d="${BODY}" fill="#c8ad7f"/><path d="M43 71 L50 85 L57 71Z" fill="${INK}"/><path d="M33 70 L50 92 L41 66Z" fill="#b0946a"/><path d="M67 70 L50 92 L59 66Z" fill="#b0946a"/>` +
        `<g fill="#6b5536"><circle cx="43" cy="94" r="1.5"/><circle cx="57" cy="94" r="1.5"/></g>`;
      case 'white': return `<path d="${BODY}" fill="#f1f5f9"/><path d="M40 71 L50 93 L60 71Z" fill="#111827"/><path d="M35 71 L50 96 L42 71Z" fill="#cbd5e1"/><path d="M65 71 L50 96 L58 71Z" fill="#cbd5e1"/>` +
        `<path d="M47.2 72.5 L50 78.5 L52.8 72.5Z M48.6 78 L50 92 L51.4 78Z" fill="#b91c1c"/><path d="M61 80 q2.5 -3 5 0 q-2.5 2 -5 0Z" fill="#dc2626"/>`;
      case 'cloak': return `<path d="${BODY}" fill="#0b0b12"/><path d="M27 100 Q25 80 33 70 Q40 64 45 71 L50 100Z" fill="#111827"/><path d="M73 100 Q75 80 67 70 Q60 64 55 71 L50 100Z" fill="#111827"/>` +
        `<path d="M30 74 Q34 62 44 69 L36 76Z M70 74 Q66 62 56 69 L64 76Z" fill="#7f1d1d"/><path d="M44 71 L50 82 L56 71Z" fill="#f8fafc"/><circle cx="50" cy="73" r="2.2" fill="#d4a017"/>`;
      case 'tuxedo': return `<path d="${BODY}" fill="#0f172a"/><path d="M40 71 L50 95 L60 71Z" fill="#fff"/><path d="M35 71 L50 98 L42 71Z" fill="#1e293b"/><path d="M65 71 L50 98 L58 71Z" fill="#1e293b"/>` +
        `<circle cx="50" cy="84" r="1.1" fill="${INK}"/><circle cx="50" cy="89" r="1.1" fill="${INK}"/>`;
      case 'jersey': return `<path d="${BODY}" fill="${oc}"/><path d="M40 71 Q50 81 60 71Z" fill="${sk2}"/><path d="M38.5 71 Q50 84 61.5 71" fill="none" stroke="#fff" stroke-width="2"/>` +
        `<path d="M17 100 Q18 85 25 78 l5 -1 Q24 87 24 100Z M83 100 Q82 85 75 78 l-5 -1 Q76 87 76 100Z" fill="#fff" opacity=".9"/><text x="50" y="97.5" text-anchor="middle" font-size="12" font-weight="800" fill="#fff" font-family="system-ui,sans-serif">7</text>`;
      case 'jacket': return `<path d="${BODY}" fill="#1f2937"/><path d="M42 71 L50 87 L58 71Z" fill="${oc}"/><path d="M34.5 71 L47 91 L43 71Z" fill="#0b1220"/><path d="M65.5 71 L53 91 L57 71Z" fill="#0b1220"/>` +
        `<path d="M50 88 V100" stroke="#9ca3af" stroke-width="1.5" stroke-dasharray="2 1.4"/><path d="M24 88 h8 M68 88 h8" stroke="#4b5563" stroke-width="1.6" stroke-linecap="round"/>`;
      case 'shapan': return `<path d="${BODY}" fill="${dk}"/><path d="M42 71 L50 86 L58 71Z" fill="#f8fafc"/><path d="M37 71 L50 93 L63 71" fill="none" stroke="#facc15" stroke-width="5.5" stroke-linejoin="round"/>` +
        `<path d="M37 71 L50 93 L63 71" fill="none" stroke="#92400e" stroke-width="1.1" stroke-dasharray="1.4 2.2" stroke-linejoin="round"/><path d="M50 92 V100" stroke="#facc15" stroke-width="5.5"/>` +
        `<g fill="none" stroke="#facc15" stroke-width="1.5" stroke-linecap="round"><path d="M20 90 q4 -6 8 0 q-4 6 -8 0Z M24 84 v-4 M24 96 v3"/><path d="M72 90 q4 -6 8 0 q-4 6 -8 0Z M76 84 v-4 M76 96 v3"/></g>`;
      case 'koylek': return `<path d="${BODY}" fill="#1e3a8a"/><path d="M40 71 Q50 80 60 71Z" fill="${sk2}"/><path d="M38 79 H62 V100 H38Z" fill="#b91c1c"/><path d="M38 79 H62 V100 H38Z" fill="none" stroke="#facc15" stroke-width="1.4"/>` +
        `<path d="M41.5 83 l3.5 3.5 l-3.5 3.5 M58.5 83 l-3.5 3.5 l3.5 3.5 M46.5 86.5 l3.5 -3.5 l3.5 3.5 l-3.5 3.5Z M41.5 95 h17" stroke="#facc15" stroke-width="1.3" fill="none" stroke-linejoin="round"/>` +
        `<path d="M14 100 Q15 88 20 82 M86 100 Q85 88 80 82" stroke="#b91c1c" stroke-width="2.6" fill="none"/>`;
      case 'santa': return `<path d="${BODY}" fill="#dc2626"/><path d="M14 92 Q15 82 22 77" stroke="#b91c1c" stroke-width="3" fill="none"/><path d="M86 92 Q85 82 78 77" stroke="#b91c1c" stroke-width="3" fill="none"/>` +
        `<path d="M45 71 H55 V100 H45Z" fill="#f8fafc"/><path d="M36 71 Q50 81 64 71 L64 75 Q50 86 36 75Z" fill="#f8fafc"/><rect x="11" y="88" width="78" height="6.5" fill="#111827"/>` +
        `<rect x="44.5" y="87" width="11" height="8.5" rx="1.5" fill="none" stroke="#facc15" stroke-width="2"/><g fill="#e2e8f0"><circle cx="42" cy="75" r="1.4"/><circle cx="58" cy="75" r="1.4"/><circle cx="47" cy="81" r="1.2"/><circle cx="53" cy="97" r="1.2"/></g>`;
      case 'sweater': return `<path d="${BODY}" fill="#b91c1c"/><path d="M40 71 Q50 80 60 71 L61 74 Q50 84 39 74Z" fill="#15803d"/>` +
        `<path d="M13 84 L18 80 L23 84 L28 80 L33 84 L38 80 L43 84 L48 80 L53 84 L58 80 L63 84 L68 80 L73 84 L78 80 L83 84 L88 80" fill="none" stroke="#f8fafc" stroke-width="2" stroke-linejoin="round"/>` +
        `<path d="M11 95 h78" stroke="#15803d" stroke-width="3"/><g fill="#f8fafc"><circle cx="20" cy="90" r="1.3"/><circle cx="35" cy="90" r="1.3"/><circle cx="65" cy="90" r="1.3"/><circle cx="80" cy="90" r="1.3"/></g>` +
        `<g stroke="#f8fafc" stroke-width="1.5" stroke-linecap="round"><path d="M50 85 v10 M45.7 87.5 l8.6 5 M45.7 92.5 l8.6 -5"/></g>`;
      case 'ayazton': return `<path d="${BODY}" fill="#1d4ed8"/><path d="M45 71 H55 V100 H45Z" fill="#f8fafc"/><path d="M33 71 Q50 83 67 71 L67 76 Q50 89 33 76Z" fill="#f8fafc"/>` +
        `<path d="M11 96 Q50 90 89 96 L90 100 H10Z" fill="#f8fafc"/><g stroke="#bfdbfe" stroke-width="1.3" stroke-linecap="round" fill="none">` +
        `<path d="M24 84 v7 M20.9 85.7 l6.2 3.6 M20.9 89.3 l6.2 -3.6"/><path d="M76 84 v7 M72.9 85.7 l6.2 3.6 M72.9 89.3 l6.2 -3.6"/><path d="M33 92 v4 M31.2 93 l3.6 2 M31.2 95 l3.6 -2"/><path d="M67 92 v4 M65.2 93 l3.6 2 M65.2 95 l3.6 -2"/></g>` +
        `<g fill="#e0e7ff"><circle cx="40" cy="78" r="1.3"/><circle cx="60" cy="78" r="1.3"/></g>`;
      default: return `<path d="${BODY}" fill="${oc}"/><path d="M40 71 Q50 82 60 71Z" fill="${sk2}"/>`;
    }
  }

  const TOP = 'M30 40 Q27 17 50 17 Q73 17 70 40 Q66 27 50 27 Q34 27 30 40Z';
  const HAIR_BACK = {
    long: 'M27 42 Q24 14 50 14 Q76 14 73 42 L75 70 Q66 77 62 64 L38 64 Q34 77 25 70Z',
    pony: 'M67 25 Q89 29 83 62 Q76 51 69 38Z',
    bob: 'M27.5 44 Q24 14 50 14 Q76 14 72.5 44 L74 59 Q66 64 63 55 L37 55 Q34 64 26 59Z',
  };
  function hairFront(kind, hc) {
    switch (kind) {
      case 'none': return '';
      case 'side': return `<path d="M29 42 Q25 16 52 16 Q75 17 71 42 Q68 30 58 26 Q44 31 33 26 Q30 33 29 42Z" fill="${hc}"/>`;
      case 'curly': return `<g fill="${hc}"><circle cx="33" cy="31" r="7.5"/><circle cx="38" cy="22" r="7.5"/><circle cx="46" cy="18" r="7.5"/><circle cx="54" cy="18" r="7.5"/><circle cx="62" cy="22" r="7.5"/><circle cx="67" cy="31" r="7.5"/><circle cx="50" cy="23" r="9"/></g>`;
      case 'afro': return `<path d="M31 39 Q32 22 50 22 Q68 22 69 39 Q60 30 50 30 Q40 30 31 39Z" fill="${hc}"/>`;
      case 'braids': return `<path d="${TOP}" fill="${hc}"/><g fill="${hc}"><path d="M30.5 40 Q24.5 60 27 86 Q31 90 34.5 86 Q33 62 35.5 47Z"/><path d="M69.5 40 Q75.5 60 73 86 Q69 90 65.5 86 Q67 62 64.5 47Z"/></g>` +
        `<g stroke="${shade(hc, 0.3)}" stroke-width="1.1" fill="none" opacity=".8"><path d="M27 56 l7 3 M26.5 65 l7.5 3 M27 74 l7 3"/><path d="M73 56 l-7 3 M73.5 65 l-7.5 3 M73 74 l-7 3"/></g><rect x="26.5" y="80.5" width="8.5" height="3.4" rx="1.7" fill="#ef4444"/><rect x="65" y="80.5" width="8.5" height="3.4" rx="1.7" fill="#ef4444"/>`;
      case 'mohawk': return `<path d="${TOP}" fill="${hc}" opacity=".3"/><path d="M44.5 31 Q43 5 50 0 Q57 5 55.5 31Z" fill="${hc}"/>`;
      default: return `<path d="${TOP}" fill="${hc}"/>`;
    }
  }
  function beard(kind, hc) {
    const mu = `<path d="M41 52.5 Q46 49 50 52 Q54 49 59 52.5 Q54 56 50 53.5 Q46 56 41 52.5Z" fill="${hc}"/>`;
    switch (kind) {
      case 'mustache': return mu;
      case 'handlebar': return `<path d="M37.5 49.5 Q40 55 46 53 Q49 52 50 53 Q51 52 54 53 Q60 55 62.5 49.5 Q62 58.5 53 55.5 L50 54.5 L47 55.5 Q38 58.5 37.5 49.5Z" fill="${hc}"/>`;
      case 'goatee': return mu + `<path d="M44.5 59.5 Q50 70 55.5 59.5 Q50 62.5 44.5 59.5Z" fill="${hc}"/>`;
      case 'full': return `<path d="M30.5 46 Q31 68.5 50 68.5 Q69 68.5 69.5 46 Q66 58 57 58.5 Q50 55 43 58.5 Q34 58 30.5 46Z" fill="${hc}"/>` + mu;
      case 'ayaz': return `<path d="M29.5 43 Q27 66 36 78 Q43 88 50 90 Q57 88 64 78 Q73 66 70.5 43 Q66 57 57 58.5 Q50 55.5 43 58.5 Q34 57 29.5 43Z" fill="#f8fafc"/>` +
        `<path d="M36 66 q3 6 1 12 M44 70 q2 7 0 13 M56 70 q-2 7 0 13 M64 66 q-3 6 -1 12" stroke="#dbe3ee" stroke-width="1.4" fill="none" stroke-linecap="round"/>` +
        `<path d="M39 53 Q44.5 48.5 50 52 Q55.5 48.5 61 53 Q56 58 50 54.5 Q44 58 39 53Z" fill="#f1f5f9" stroke="#cbd5e1" stroke-width=".6"/>`;
      default: return '';
    }
  }
  const GL = {
    round: `<g fill="rgba(255,255,255,.2)" stroke="${INK}" stroke-width="1.8"><circle cx="42" cy="43" r="6.5"/><circle cx="58" cy="43" r="6.5"/></g><path d="M48.5 43 h3 M35.5 42 l-5 -1.5 M64.5 42 l5 -1.5" stroke="${INK}" stroke-width="1.8"/>`,
    sun: `<rect x="34.5" y="38.5" width="13.5" height="9.5" rx="3.6" fill="#0b1020"/><rect x="52" y="38.5" width="13.5" height="9.5" rx="3.6" fill="#0b1020"/><path d="M48 41 h4 M34.5 41 l-4.5 -1 M65.5 41 l4.5 -1" stroke="#0b1020" stroke-width="2"/><path d="M37 40.5 l4 0 M54.5 40.5 l4 0" stroke="#fff" stroke-width="1.2" opacity=".5" stroke-linecap="round"/>`,
    aviator: `<g fill="#374151" stroke="#d4a017" stroke-width="1.4"><path d="M35 39 h13.5 q1 9.5 -6.7 10 q-7.8 -.5 -6.8 -10Z"/><path d="M51.5 39 h13.5 q1 9.5 -6.8 10 q-7.7 -.5 -6.7 -10Z"/></g><path d="M48.5 40 h3 M35 40 l-5 -1 M65 40 l5 -1" stroke="#d4a017" stroke-width="1.4"/>`,
    monocle: `<circle cx="58" cy="43" r="7" fill="rgba(255,255,255,.22)" stroke="#d4a017" stroke-width="1.9"/><path d="M63.5 48 q4 11 1 21" stroke="#d4a017" stroke-width="1" fill="none"/>`,
    square: `<g fill="rgba(255,255,255,.18)" stroke="${INK}" stroke-width="2"><rect x="35" y="38" width="13" height="10" rx="2.2"/><rect x="52" y="38" width="13" height="10" rx="2.2"/></g><path d="M48 42 h4 M35 41 l-5 -1 M65 41 l5 -1" stroke="${INK}" stroke-width="2"/>`,
    heart: `<g fill="#ec4899" stroke="#be185d" stroke-width="1"><path d="M42 50 q-8.5 -5 -7 -10 q1.6 -3.6 7 -.4 q5.4 -3.2 7 .4 q1.5 5 -7 10Z"/><path d="M58 50 q-8.5 -5 -7 -10 q1.6 -3.6 7 -.4 q5.4 -3.2 7 .4 q1.5 5 -7 10Z"/></g><path d="M49 42 h2 M35 41 l-5 -1 M65 41 l5 -1" stroke="#be185d" stroke-width="1.6"/><path d="M38 41.5 l2 -1 M54 41.5 l2 -1" stroke="#fff" stroke-width="1.2" stroke-linecap="round" opacity=".8"/>`,
    patch: `<path d="M30 33 L70 40" stroke="#111" stroke-width="1.7"/><path d="M36 38.5 q6 -3.5 12 0 q0 9.5 -6 10.5 q-6 -1 -6 -10.5Z" fill="#111"/>`,
    stargl: `<g fill="rgba(244,114,182,.35)" stroke="#facc15" stroke-width="1.6" stroke-linejoin="round">${[42, 58].map(x => `<path d="M${x} 35.5 l2.3 4.7 l5.2 .8 l-3.8 3.6 l.9 5.2 l-4.6 -2.4 l-4.6 2.4 l.9 -5.2 l-3.8 -3.6 l5.2 -.8Z"/>`).join('')}</g>` +
      `<path d="M48.6 43 h2.8 M34.5 41.5 l-4.5 -1.5 M65.5 41.5 l4.5 -1.5" stroke="#facc15" stroke-width="1.6"/><g fill="#fff"><circle cx="40" cy="40" r=".9"/><circle cx="56" cy="40" r=".9"/></g>`,
    mask: `<path fill-rule="evenodd" fill="#111827" d="M31 38 Q50 32 69 38 Q70 46 62 49 Q54 50 50 45 Q46 50 38 49 Q30 46 31 38Z M38 42.8 a4 3.5 0 1 0 8 0 a4 3.5 0 1 0 -8 0Z M54 42.8 a4 3.5 0 1 0 8 0 a4 3.5 0 1 0 -8 0Z"/>`,
  };
  const HAT = {
    cap: '<path d="M30 30 Q29 9 50 9 Q71 9 70 30Z" fill="#dc2626"/><path d="M30 30 Q16 30 10 35.5 Q28 37.5 47 31Z" fill="#991b1b"/><circle cx="50" cy="9.5" r="2.2" fill="#991b1b"/>',
    beanie: '<path d="M29.5 31 Q27 7 50 7 Q73 7 70.5 31Z" fill="#0ea5e9"/><rect x="28" y="26" width="44" height="8" rx="4" fill="#0369a1"/><circle cx="50" cy="6" r="4.6" fill="#e0f2fe"/>',
    doppi: '<path d="M31 27.5 L35 11 L65 11 L69 27.5Z" fill="#111827"/><path d="M31.5 25 L68.5 25" stroke="#f8fafc" stroke-width="1.3"/><g fill="#f8fafc"><path d="M39 22 q2.2 -7 4.4 0 q-2.2 2 -4.4 0Z"/><path d="M47.8 20.5 q2.2 -7 4.4 0 q-2.2 2 -4.4 0Z"/><path d="M56.6 22 q2.2 -7 4.4 0 q-2.2 2 -4.4 0Z"/></g>',
    qalpaq: '<path d="M32 28 Q36 3 50 -5 Q64 3 68 28Z" fill="#f8fafc"/><path d="M50 -4 V17 M41 9 Q50 15 59 9" stroke="#111827" stroke-width="1.2" fill="none"/><path d="M25 31 Q50 15 75 31 Q72 22 65 22.5 Q50 13.5 35 22.5 Q28 22 25 31Z" fill="#111827"/>',
    cowboy: '<path d="M7 27 Q28 36.5 50 29 Q72 36.5 93 27 Q77 20 66 22 Q62 4 50 8.5 Q38 4 34 22 Q23 20 7 27Z" fill="#92602f"/><path d="M34.6 19.5 Q50 24.5 65.4 19.5 L66 23 Q50 28.5 34 23Z" fill="#3f2a12"/>',
    fedora: '<ellipse cx="50" cy="25" rx="31" ry="6.5" fill="#1f2937"/><path d="M32 25 Q30 5 44 6 Q50 10 56 6 Q70 5 68 25 Q50 30 32 25Z" fill="#374151"/><path d="M32 21.5 Q50 26.5 68 21.5 L68 25.5 Q50 30.5 32 25.5Z" fill="#b91c1c"/>',
    police: '<path d="M27 27 Q29 7 50 6 Q71 7 73 27Z" fill="#1e3a8a"/><rect x="28" y="23.5" width="44" height="6" fill="#0f172a"/><path d="M29 29.5 Q50 39 71 29.5 Q50 33 29 29.5Z" fill="#0f172a"/><circle cx="50" cy="16" r="4" fill="#facc15"/>',
    phones: '<path d="M29 45 Q27 12 50 12 Q73 12 71 45" fill="none" stroke="#111827" stroke-width="4.2"/><rect x="23.5" y="37" width="9.5" height="16" rx="4.5" fill="#ef4444"/><rect x="67" y="37" width="9.5" height="16" rx="4.5" fill="#ef4444"/>',
    don: '<ellipse cx="50" cy="25" rx="32" ry="6.8" fill="#0b0b10"/><path d="M32 25 Q30 4 44 5 Q50 9 56 5 Q70 4 68 25 Q50 30 32 25Z" fill="#18181f"/>' +
      '<path d="M32 21.3 Q50 26.3 68 21.3 L68 25.5 Q50 30.5 32 25.5Z" fill="#d4a017"/><path d="M61.5 21.5 Q67 12 64 4 Q60.5 12 59 21Z" fill="#b91c1c"/><path d="M62.5 20 Q64.6 13 63.6 7" stroke="#7f1d1d" stroke-width=".8" fill="none"/>',
    tophat: '<ellipse cx="50" cy="25" rx="27" ry="5.5" fill="#111827"/><path d="M35 25 L36 -4 Q50 -8 64 -4 L65 25 Q50 29 35 25Z" fill="#1f2937"/><path d="M35.2 19 Q50 23 64.8 19 L65 25 Q50 29 35 25Z" fill="#b91c1c"/>',
    halo: '<ellipse cx="50" cy="7" rx="18" ry="5.2" fill="none" stroke="#fde047" stroke-width="6" opacity=".3"/><ellipse cx="50" cy="7" rx="18" ry="5.2" fill="none" stroke="#fde047" stroke-width="3"/>',
    horns: '<path d="M33 25 Q23 14 27 2 Q34 12 41 19Z" fill="#dc2626"/><path d="M67 25 Q77 14 73 2 Q66 12 59 19Z" fill="#dc2626"/>',
    band: '<path d="M30.3 32.5 Q50 23.5 69.7 32.5 L69.9 27.8 Q50 18.8 30.1 27.8Z" fill="#ef4444"/><path d="M34 27.4 Q50 20.4 66 27.4" stroke="#fff" stroke-width="1.2" fill="none" opacity=".7"/><path d="M69.5 29 l7 -3 l-1.5 5.5Z M69.5 30.5 l6 5 l-5.5 0Z" fill="#b91c1c"/>',
    beret: '<path d="M27 27.5 Q24 7 53 8.5 Q80 11 72.5 28 Q50 20 27 27.5Z" fill="#7f1d1d"/><path d="M28.5 28 Q50 20 71.5 28 L71.5 31 Q50 23.5 28.5 31Z" fill="#450a0a"/><path d="M53 8.5 q1 -5 4.5 -5.5" stroke="#450a0a" stroke-width="1.9" fill="none" stroke-linecap="round"/>',
    straw: '<ellipse cx="50" cy="26" rx="39" ry="7.5" fill="#e3c06a"/><path d="M33 25 Q32 6 50 6 Q68 6 67 25 Q50 30 33 25Z" fill="#f2d98a"/><path d="M33 20.5 Q50 25.5 67 20.5 L67 25 Q50 30 33 25Z" fill="#7c4a1e"/><path d="M38 12 q12 -4 24 0 M36 16.5 q14 -4 28 0" stroke="#d4b25a" stroke-width="1" fill="none"/>',
    chef: '<path d="M35 27 L34 13 Q24.5 10 28.5 2 Q33.5 -6 42 -1 Q50 -8 58 -1 Q66.5 -6 71.5 2 Q75.5 10 66 13 L65 27Z" fill="#f8fafc"/><path d="M34.3 20.5 H65.7 L65 28 H35Z" fill="#e2e8f0"/><path d="M42 12 v7 M50 10 v9 M58 12 v7" stroke="#e2e8f0" stroke-width="1.4"/>',
    qaraqalpaq: '<path d="M29 29 Q24.5 3 50 1 Q75.5 3 71 29 Q50 21 29 29Z" fill="#0f172a"/><g fill="#1e293b"><circle cx="32" cy="27" r="4.6"/><circle cx="39.5" cy="24.4" r="4.6"/><circle cx="47" cy="23.2" r="4.6"/><circle cx="54.5" cy="23.4" r="4.6"/><circle cx="62" cy="24.8" r="4.6"/><circle cx="68.5" cy="27.4" r="4.4"/></g>' +
      '<g fill="#334155"><circle cx="36" cy="15" r="2.2"/><circle cx="46" cy="9" r="2.2"/><circle cx="57" cy="10" r="2.2"/><circle cx="65" cy="17" r="2.2"/><circle cx="51" cy="16" r="2.2"/><circle cx="42" cy="18" r="1.8"/><circle cx="60" cy="18" r="1.8"/></g>',
    telpek: '<path d="M28 31 Q25.5 7 50 6 Q74.5 7 72 31 Q50 23 28 31Z" fill="#8b5a2b"/><path d="M26.5 30 Q50 19.5 73.5 30 L74.5 36.5 Q50 26 25.5 36.5Z" fill="#e7d3ae"/><path d="M25.8 35 q-3.2 12 2 21 q4.2 -8.5 3.2 -20Z M74.2 35 q3.2 12 -2 21 q-4.2 -8.5 -3.2 -20Z" fill="#8b5a2b"/>' +
      '<path d="M30 33 l1.5 -3.4 M37 30.2 l1.2 -3.4 M44 28.6 l.8 -3.5 M51 28.2 l0 -3.5 M58 28.8 l-.8 -3.5 M65 30.6 l-1.2 -3.4" stroke="#c9b086" stroke-width="1.2" stroke-linecap="round"/>',
    kiymeshek: '<path fill-rule="evenodd" fill="#b91c1c" d="M22 76 Q19 8 50 8 Q81 8 78 76 Q64 84 50 84 Q36 84 22 76Z M32 44 Q32 22.5 50 22.5 Q68 22.5 68 44 Q68 63 50 66.5 Q32 63 32 44Z"/>' +
      '<path d="M32 44 Q32 22.5 50 22.5 Q68 22.5 68 44 Q68 63 50 66.5 Q32 63 32 44Z" fill="none" stroke="#facc15" stroke-width="2.2" stroke-dasharray="2.6 1.6"/><path d="M26 74 Q50 86 74 74" fill="none" stroke="#facc15" stroke-width="1.6"/>' +
      '<g fill="#facc15"><path d="M47 73 l3 -4 l3 4 l-3 4Z"/><circle cx="38" cy="73.5" r="1.4"/><circle cx="62" cy="73.5" r="1.4"/></g><path d="M26.5 27 Q29 1 50 1 Q71 1 73.5 27 Q50 14 26.5 27Z" fill="#f8fafc"/><path d="M30 19 Q50 7 70 19 M34 11.5 Q50 3 66 11.5" stroke="#dbe3ee" stroke-width="1.8" fill="none"/>',
    sawkele: '<path d="M30 30 Q29.5 11 40 3 L50 -8 L60 3 Q70.5 11 70 30 Q50 22 30 30Z" fill="#b91c1c"/><path d="M30 30 Q50 22 70 30 L70 24.6 Q50 16.6 30 24.6Z" fill="#facc15"/><path d="M40 3 L50 -8 L60 3" fill="none" stroke="#facc15" stroke-width="1.8" stroke-linejoin="round"/>' +
      '<circle cx="50" cy="11.5" r="3.6" fill="#22d3ee" stroke="#facc15" stroke-width="1.4"/><g fill="#facc15"><circle cx="40" cy="16.5" r="2.1"/><circle cx="60" cy="16.5" r="2.1"/><circle cx="50" cy="2" r="1.8"/><circle cx="50" cy="-8" r="2.5"/></g>' +
      '<g fill="#ef4444"><circle cx="38" cy="26" r="1.3"/><circle cx="46" cy="24.3" r="1.3"/><circle cx="54" cy="24.3" r="1.3"/><circle cx="62" cy="26" r="1.3"/></g><path d="M29.5 31 v15 M70.5 31 v15" stroke="#facc15" stroke-width="1.7" stroke-dasharray="2.2 1.5"/><circle cx="29.5" cy="48.5" r="2.3" fill="#ef4444" stroke="#facc15" stroke-width=".8"/><circle cx="70.5" cy="48.5" r="2.3" fill="#ef4444" stroke="#facc15" stroke-width=".8"/>',
    champion: '<path d="M27 28 L24 3 L37 15 L50 -6 L63 15 L76 3 L73 28Z" fill="#facc15" stroke="#b45309" stroke-width="1.2" stroke-linejoin="round"/><rect x="27" y="22.5" width="46" height="6.5" rx="1.5" fill="#b91c1c"/>' +
      '<g fill="#fde68a"><circle cx="24" cy="3" r="2.6"/><circle cx="76" cy="3" r="2.6"/><circle cx="50" cy="-6" r="3"/></g><circle cx="50" cy="12" r="3.6" fill="#22d3ee" stroke="#fff" stroke-width=".9"/><circle cx="38" cy="18.5" r="2" fill="#ef4444"/><circle cx="62" cy="18.5" r="2" fill="#22c55e"/>' +
      '<g fill="#fde68a"><circle cx="34" cy="25.7" r="1.2"/><circle cx="42" cy="25.7" r="1.2"/><circle cx="50" cy="25.7" r="1.2"/><circle cx="58" cy="25.7" r="1.2"/><circle cx="66" cy="25.7" r="1.2"/></g>',
    santa: '<path d="M28.5 29 Q29 9 50 6.5 Q68 5 78 18 Q83 25 82.5 35 Q78 26 71.5 22.5 Q72.5 26.5 71.5 29Z" fill="#dc2626"/><path d="M50 6.5 Q68 5 78 18 Q70 11 58 11Z" fill="#ef4444" opacity=".7"/>' +
      '<path d="M71.5 22.5 Q78 26 82.5 35" stroke="#991b1b" stroke-width="1.2" fill="none"/><rect x="25.5" y="24" width="49" height="10" rx="5" fill="#f8fafc"/><path d="M29 27.5 h42" stroke="#e2e8f0" stroke-width="1.4" stroke-dasharray="2.2 2.4" stroke-linecap="round"/>' +
      '<circle cx="82" cy="36.5" r="5.4" fill="#f8fafc"/><circle cx="80.5" cy="35" r="1.8" fill="#fff"/>',
    elf: '<path d="M29 30 Q31 12 47 8 Q62 4 75 -4 Q70 12 71 30Z" fill="#16a34a"/><path d="M47 8 Q62 4 75 -4 Q66 8 58 12Z" fill="#22c55e" opacity=".7"/>' +
      '<path d="M27 26 L73 26 L73 33 L27 33Z" fill="#dc2626"/><path d="M27 26 h46" stroke="#f8fafc" stroke-width="1.6"/><path d="M30 29.5 l3.5 3.5 l3.5 -3.5 l3.5 3.5 l3.5 -3.5 l3.5 3.5 l3.5 -3.5 l3.5 3.5 l3.5 -3.5 l3.5 3.5 l3.5 -3.5 l3.5 3.5" fill="none" stroke="#facc15" stroke-width="1.1"/>' +
      '<circle cx="75.5" cy="-4.5" r="3.6" fill="#facc15" stroke="#ca8a04" stroke-width=".9"/><path d="M74.2 -3.5 h2.6" stroke="#92400e" stroke-width=".9"/>',
    antlers: '<g fill="none" stroke="#92400e" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><path d="M37 22 Q33 10 27 1 M32 12 Q25 11 21 6 M29.5 6 Q30 0 34 -5"/>' +
      '<path d="M63 22 Q67 10 73 1 M68 12 Q75 11 79 6 M70.5 6 Q70 0 66 -5"/></g><g stroke="#b45309" stroke-width="1.2" fill="none" stroke-linecap="round" opacity=".7"><path d="M36 19 Q33 10 28.5 3"/><path d="M64 19 Q67 10 71.5 3"/></g>' +
      '<path d="M30 30 Q29 16 50 15 Q71 16 70 30 L66.5 30 Q66 19.5 50 19 Q34 19.5 33.5 30Z" fill="#b91c1c"/><g fill="#facc15" stroke="#ca8a04" stroke-width=".7"><circle cx="35.5" cy="23" r="2.4"/><circle cx="64.5" cy="23" r="2.4"/></g>',
    snowmaiden: '<path d="M29 30 Q26 14 36 6 Q43 0 50 -3 Q57 0 64 6 Q74 14 71 30 Q50 22 29 30Z" fill="#7dd3fc"/><path d="M29 30 Q26 14 36 6 Q43 0 50 -3 Q57 0 64 6 Q74 14 71 30" fill="none" stroke="#f0f9ff" stroke-width="2.4"/>' +
      '<path d="M32 29 Q50 21 68 29 L68 25.6 Q50 17.6 32 25.6Z" fill="#e0f2fe"/><g fill="#f8fafc"><circle cx="35" cy="26.5" r="1.3"/><circle cx="41" cy="24.3" r="1.3"/><circle cx="47" cy="23.4" r="1.3"/><circle cx="53" cy="23.4" r="1.3"/><circle cx="59" cy="24.3" r="1.3"/><circle cx="65" cy="26.5" r="1.3"/></g>' +
      '<g stroke="#f8fafc" stroke-width="1.7" stroke-linecap="round"><path d="M50 4 v13 M44.4 7.3 l11.2 6.4 M44.4 13.7 l11.2 -6.4"/></g><circle cx="50" cy="10.5" r="2" fill="#bae6fd" stroke="#fff" stroke-width=".8"/>' +
      '<g fill="#e0f2fe"><circle cx="36" cy="14" r="1.4"/><circle cx="64" cy="14" r="1.4"/></g><path d="M29.5 31 Q27 48 30.5 62 M70.5 31 Q73 48 69.5 62" stroke="#bae6fd" stroke-width="1.6" fill="none" stroke-dasharray="1.6 1.6" stroke-linecap="round"/>',
    ayaz: '<path d="M30.5 28 Q29 8 50 6 Q71 8 69.5 28Z" fill="#1d4ed8"/><path d="M38 9.5 Q50 6.5 62 9.5 Q55 8 50 14 Q45 8 38 9.5Z" fill="#3b82f6" opacity=".6"/>' +
      '<g stroke="#e0f2fe" stroke-width="1.5" stroke-linecap="round"><path d="M50 10 v11 M45.2 12.7 l9.6 5.6 M45.2 18.3 l9.6 -5.6"/></g>' +
      '<rect x="26" y="22.5" width="48" height="11" rx="5.5" fill="#f8fafc"/><g fill="#e2e8f0"><circle cx="31" cy="27" r="1.6"/><circle cx="38" cy="29.5" r="1.6"/><circle cx="45" cy="26.5" r="1.6"/><circle cx="52" cy="29.5" r="1.6"/><circle cx="59" cy="26.5" r="1.6"/><circle cx="66" cy="29.5" r="1.6"/><circle cx="71" cy="26.5" r="1.3"/></g>',
    crown: '<path d="M30 27 L28 6 L39 16 L50 1 L61 16 L72 6 L70 27Z" fill="#facc15"/><rect x="30" y="22.5" width="40" height="5.5" fill="#eab308"/><circle cx="50" cy="13.5" r="2.7" fill="#ef4444"/><circle cx="38" cy="19.5" r="1.9" fill="#3b82f6"/><circle cx="62" cy="19.5" r="1.9" fill="#22c55e"/>',
  };
  const ACC = {
    tie: '<path d="M47.5 73 h5 l1.5 4 l-2 3 l2.5 13 l-4.5 5 l-4.5 -5 l2.5 -13 l-2 -3Z" fill="#dc2626"/>',
    bow: '<path d="M50 76.5 L40.5 71 V82Z M50 76.5 L59.5 71 V82Z" fill="#dc2626"/><circle cx="50" cy="76.5" r="2.4" fill="#991b1b"/>',
    scarf: '<path d="M34 65.5 Q50 78 66 65.5 L68 75 Q50 88 32 75Z" fill="#f97316"/><path d="M56 79 l8.5 -1 l1.5 17 l-8.5 1.5Z" fill="#ea580c"/><path d="M57.5 88 l8 -1" stroke="#fed7aa" stroke-width="1.6"/>',
    earring: '<circle cx="29.5" cy="51.5" r="2.6" fill="none" stroke="#facc15" stroke-width="1.7"/>',
    rose: '<path d="M63 89 q-4 2 -6 -1 q4 -3 6 1Z" fill="#16a34a"/><circle cx="66" cy="85" r="4.4" fill="#e11d48"/><path d="M63.5 85 q2.5 -3 5 0 q-2.5 3 -5 0Z" fill="#9f1239"/>',
    medal: '<path d="M60 76 l4 10 l4 -10Z" fill="#1d4ed8"/><circle cx="64" cy="90" r="4.4" fill="#facc15" stroke="#ca8a04" stroke-width="1"/>',
    star: '<path d="M35 80.5 l2 4.1 l4.5 .6 l-3.3 3.2 l.8 4.5 l-4 -2.1 l-4 2.1 l.8 -4.5 l-3.3 -3.2 l4.5 -.6Z" fill="#facc15" stroke="#ca8a04" stroke-width=".9" stroke-linejoin="round"/><circle cx="35" cy="87.6" r="1.2" fill="#ca8a04"/>',
    haykel: '<path d="M36 72 Q50 91 64 72" fill="none" stroke="#e5e7eb" stroke-width="2.2"/><path d="M41.5 82 h17 l-2.2 12.5 h-12.6Z" fill="#e5e7eb" stroke="#9ca3af" stroke-width=".9" stroke-linejoin="round"/><circle cx="50" cy="88" r="2.8" fill="#ef4444" stroke="#9ca3af" stroke-width=".6"/>' +
      '<circle cx="45" cy="85" r="1.2" fill="#22d3ee"/><circle cx="55" cy="85" r="1.2" fill="#22d3ee"/><path d="M45 94.5 v4 M50 94.5 v5 M55 94.5 v4" stroke="#e5e7eb" stroke-width="1.3" stroke-linecap="round"/>',
    dutar: '<path d="M63 72 L88 43" stroke="#8b5a2b" stroke-width="3.4" stroke-linecap="round"/><ellipse cx="57" cy="82" rx="9.5" ry="13.5" transform="rotate(41 57 82)" fill="#c08a2e" stroke="#7c4a1e" stroke-width="1.3"/><circle cx="57" cy="82" r="2.1" fill="#5b3310"/>' +
      '<path d="M52.5 87 L87 42.5 M54.5 89 L89 44.5" stroke="#f8fafc" stroke-width=".7"/><path d="M85 41 l4.5 -1.2 M87.5 45.5 l4.5 -1.2" stroke="#5b3310" stroke-width="1.8" stroke-linecap="round"/>',
    garland: '<path d="M33 71 Q50 92 67 71" fill="none" stroke="#14532d" stroke-width="1.6"/>' +
      [[35.5, 75.5, '#ef4444'], [40, 80.5, '#facc15'], [45, 83.6, '#22c55e'], [50, 84.6, '#3b82f6'], [55, 83.6, '#ec4899'], [60, 80.5, '#facc15'], [64.5, 75.5, '#ef4444']]
        .map(([x, y, c], i) => `<ellipse class="au-tw" style="animation-delay:${(i * .27).toFixed(2)}s" cx="${x}" cy="${y + 1.6}" rx="1.9" ry="2.6" fill="${c}"/>`).join(''),
    gift: '<rect x="60" y="83" width="19" height="16" rx="1.5" fill="#2563eb"/><rect x="58.5" y="80" width="22" height="5" rx="1.2" fill="#3b82f6"/><path d="M69.5 80 V99" stroke="#facc15" stroke-width="3"/>' +
      '<path d="M69.5 80 Q63 72 61.5 76 Q61 80 69.5 80 Q78 80 77.5 76 Q76 72 69.5 80Z" fill="#facc15" stroke="#ca8a04" stroke-width=".8"/>',
    candy: '<path d="M66 99 V80 Q66 72 72 72 Q78 72 78 79" fill="none" stroke="#f8fafc" stroke-width="4.6" stroke-linecap="round"/>' +
      '<path d="M66 99 V80 Q66 72 72 72 Q78 72 78 79" fill="none" stroke="#dc2626" stroke-width="4.6" stroke-dasharray="2.6 2.6" stroke-linecap="butt"/>',
    bell: '<path d="M43 71 Q50 79 57 71" fill="none" stroke="#dc2626" stroke-width="2.4"/><path d="M50 76.5 Q44.5 77 44 84 L43 87 H57 L56 84 Q55.5 77 50 76.5Z" fill="#facc15" stroke="#ca8a04" stroke-width=".9"/>' +
      '<circle cx="50" cy="88.3" r="1.8" fill="#ca8a04"/><path d="M47 80 q-1.2 2 -1 4.5" stroke="#fef9c3" stroke-width="1" fill="none" stroke-linecap="round"/>',
    mandarin: '<circle cx="69" cy="89" r="7.6" fill="#f97316"/><circle cx="66.5" cy="86.5" r="2.2" fill="#fdba74" opacity=".7"/><path d="M69 81.6 q1.5 -2.5 4.5 -2.6 q-.8 3.2 -4.5 2.6Z" fill="#16a34a"/><circle cx="69" cy="81.8" r=".9" fill="#14532d"/>',
    chain: '<path d="M38 72 Q50 93 62 72" fill="none" stroke="#facc15" stroke-width="2.8" stroke-dasharray="3.2 1.5"/><circle cx="50" cy="84.5" r="3.6" fill="#facc15" stroke="#ca8a04" stroke-width=".8"/>',
  };

  // ko'z: oqi, qorachig'i, yaltirog'i va qovoq chizig'i (hissiyotda CSS orqali kattalashadi/qisiladi)
  const eye = x => `<g class="eye"><ellipse cx="${x}" cy="43.2" rx="4.1" ry="3.5" fill="#fff"/><g class="gz"><circle class="iris" cx="${x}" cy="43.4" r="2.5" fill="#3a2717"/>` +
    `<circle class="iris" cx="${x}" cy="43.4" r="1.15" fill="#0b0b0f"/><circle cx="${x + 0.9}" cy="42.4" r=".8" fill="#fff"/></g>` +
    `<path d="M${x - 4.3} 42.3 q4.3 -3.5 8.6 0" stroke="${INK}" stroke-width="1.25" fill="none" stroke-linecap="round"/></g>`;

  function svg(look, raw) {
    const L = Object.assign({}, DEF, look || {});
    if (api.ny && !raw && (!L.hat || L.hat === 'none')) L.hat = 'santa';      // bayram: qalpoqsiz o'yinchiga Ayaz ata qalpog'i (faqat ko'rinish)
    const sk = SKIN[L.skin] || SKIN.s2, sk2 = shade(sk, -0.14), sk3 = shade(sk, -0.3), skl = shade(sk, 0.2), hc = HC[L.hc] || HC.h1, oc = OC[L.oc] || OC.c1;
    let s = '';
    if (AURA[L.aura]) s += aura(AURA[L.aura]);
    else if (AURAX[L.aura]) s += AURAX[L.aura];
    s += CHAIR[L.chair] || '';
    if (HAIR_BACK[L.hair]) s += `<path d="${HAIR_BACK[L.hair]}" fill="${hc}"/>`;
    if (L.hair === 'afro') s += `<circle cx="50" cy="30" r="28" fill="${hc}"/>`;
    if (L.hair === 'bun') s += `<circle cx="50" cy="12.5" r="8" fill="${hc}"/>`;
    s += outfit(L.outfit, oc, sk2);
    s += `<rect x="43" y="59" width="14" height="15" rx="5" fill="${sk2}"/><path d="M43 62.5 q7 6 14 0 v3.6 q-7 3.6 -14 0Z" fill="${sk3}" opacity=".5"/>`;      // bo'yin va iyak soyasi
    s += `<circle cx="30.5" cy="45" r="4.3" fill="${sk}"/><circle cx="69.5" cy="45" r="4.3" fill="${sk}"/><circle cx="30.9" cy="45.3" r="2" fill="${sk2}"/><circle cx="69.1" cy="45.3" r="2" fill="${sk2}"/>`;
    s += `<ellipse cx="50" cy="42" rx="20" ry="23" fill="${sk}"/>`;
    s += `<ellipse cx="43.5" cy="33.5" rx="11" ry="8.5" fill="${skl}" opacity=".42"/>`;                                    // peshonadagi yorug'lik
    s += `<path d="M31 48 Q35.5 62.5 50 65 Q64.5 62.5 69 48 Q64 58.5 50 60 Q36 58.5 31 48Z" fill="${sk2}" opacity=".55"/>`;  // jag' soyasi
    s += `<ellipse class="cheek" cx="36.6" cy="50.6" rx="3.9" ry="2.4" fill="#f87171" opacity=".2"/><ellipse class="cheek" cx="63.4" cy="50.6" rx="3.9" ry="2.4" fill="#f87171" opacity=".2"/>`;
    s += hairFront(L.hair, hc);
    s += `<g stroke="${shade(hc, -0.25)}" stroke-width="2.1" fill="none" stroke-linecap="round"><path class="br br-l" d="M37 37.4 q4.5 -3 9 0"/><path class="br br-r" d="M54 37.4 q4.5 -3 9 0"/></g>`;
    s += `<path d="M50 45.5 q-2.6 5 .2 6" stroke="${sk3}" stroke-width="1.4" fill="none" stroke-linecap="round"/><path d="M48.3 52 q1.8 1 3.6 0" stroke="${sk3}" stroke-width="1" fill="none" stroke-linecap="round" opacity=".6"/>`;
    s += beard(L.beard, hc);
    // og'iz: odatiy, gapirish va hissiyotlar (style.css .emo-* qoidalari qaysi biri ko'rinishini tanlaydi)
    s += `<path class="m-idle" d="M44.5 55 q5.5 4.5 11 0" stroke="#7c2d12" stroke-width="2" fill="none" stroke-linecap="round"/><ellipse class="m-talk" cx="50" cy="56.5" rx="4.3" ry="3.5" fill="#5b1a1a"/>`;
    s += `<g class="m-happy"><path d="M43 54 Q50 65 57 54Z" fill="#6b1d1d"/><path d="M44.5 54.7 Q50 57.8 55.5 54.7" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round"/><path d="M47 60 q3 1.6 6 0" stroke="#f87171" stroke-width="1.6" fill="none" stroke-linecap="round"/></g>`;
    s += `<path class="m-sad" d="M45 58.2 q5 -4.4 10 0" stroke="#7c2d12" stroke-width="2" fill="none" stroke-linecap="round"/>`;
    s += `<g class="m-fear"><ellipse cx="50" cy="57" rx="3.7" ry="2.7" fill="#5b1a1a"/><path d="M47.2 56 h5.6" stroke="#fff" stroke-width="1.2" stroke-linecap="round"/></g>`;
    s += `<path class="m-angry" d="M44.5 58.4 q5.5 -4.4 11 0 q-5.5 -1.4 -11 0Z" fill="#5b1a1a" stroke="#5b1a1a" stroke-width="1.7" stroke-linejoin="round"/>`;
    s += `<ellipse class="m-wow" cx="50" cy="57.2" rx="3.1" ry="4.1" fill="#5b1a1a"/>`;
    s += `<path class="m-think" d="M45.5 57.2 q4 -1.8 9 .5" stroke="#7c2d12" stroke-width="2" fill="none" stroke-linecap="round"/>`;
    s += `<g class="e-open">${eye(42)}${eye(58)}</g>`;
    s += `<path class="e-closed" d="M38.5 43.5 q3.5 3 7 0 M54.5 43.5 q3.5 3 7 0" stroke="${INK}" stroke-width="1.8" fill="none" stroke-linecap="round"/>`;
    s += `<path class="e-dead" d="M39 40.5 l6 6 m0 -6 l-6 6 M55 40.5 l6 6 m0 -6 l-6 6" stroke="${INK}" stroke-width="1.9" fill="none" stroke-linecap="round"/>`;
    s += `<path class="x-tear" d="M38.6 47.6 q2.1 3.6 0 5.2 q-2.1 -1.6 0 -5.2Z" fill="#7dd3fc"/>`;
    s += GL[L.gl] || '';
    s += HAT[L.hat] || '';
    s += ACC[L.acc] || '';
    s += `<path class="x-sweat" d="M72.5 30 q3.3 5.4 0 7.9 q-3.3 -2.5 0 -7.9Z" fill="#7dd3fc" stroke="#38bdf8" stroke-width=".5"/>`;
    s += `<g class="x-anger" stroke="#ef4444" stroke-width="1.9" fill="none" stroke-linecap="round"><path d="M70 23.5 q2.6 1.4 2.2 4.2 M74.6 22 q.8 2.8 3.6 2.6 M76 28.4 q-2.6 .8 -2.4 3.6 M70.2 30.4 q1.8 -2 0 -4"/></g>`;
    return `<svg class="chr" viewBox="-5 -10 110 110" xmlns="http://www.w3.org/2000/svg">${s}</svg>`;
  }
  const api = {svg, DEF, ny: false};
  return api;
})();
