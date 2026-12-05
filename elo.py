"""Elo hisobi — toza funksiyalar (bazasiz, serversiz): sinash va simulyatsiya qilish oson bo'lsin.

G'oya (jamoaviy, tomonlar teng bo'lmagan o'yin uchun):
  1. Tomonlar: tinch aholi, mafiya, manyak (yolg'iz), diywana (yolg'iz). Tomon kuchi — a'zolarining o'rtacha Elo'si.
  2. Kutilgan g'alaba: E_s = p_s·10^(R_s/400) / Σ p·10^(R/400); p_s — shu tomonning shu stol hajmidagi odatdagi g'alaba ulushi
     (avval simulyatsiyadan, keyin haqiqiy o'yinlardan tuzatilib boradi). Og'ir tomonda yutgan ko'proq oladi.
  3. O'zgarish: Δ = K·(natija − E); K — 48 (1–10-o'yin), 32 (11–30), 24 (keyin); yolg'iz tomon uchun K 32 dan oshmaydi.
  4. Shaxsiy hissa f (0,9…1,1): yutgan Δ·f, yutqazgan Δ·(2−f) oladi; jamoa ichida o'rtachasi 1. APPLY_F o'chiq bo'lsa faqat yozib boriladi.
  5. Durang — hech kimda o'zgarmaydi. Tashlab ketgan: mag'lubiyat + QUIT_PENALTY; uning jamoasi yutqazsa — sheriklariga yarmi.
"""
START = 1000
CALIBRATION = 10                 # shuncha o'yingacha Elo o'yinchiga ko'rsatilmaydi
QUIT_PENALTY = 10
APPLY_F = False                  # shaxsiy hissa hozircha faqat yozib boriladi (to'g'ri ishlashi ko'rilgach yoqiladi)
PRIOR_WEIGHT = 30                # boshlang'ich ulush shuncha o'yinga teng «ishonch» bilan olinadi

SIDES = ("civ", "mafia", "maniac", "jester")
EVIL_ROLES = {"don", "mafia", "lawyer", "spy"}
# Stol hajmi bo'yicha boshlang'ich g'alaba ulushlari (tools/sim_balance.py va jonli o'yinlardan; 18.11.2026): {hajm: (tinch, mafiya)}
BASE = {4: (.50, .50), 5: (.62, .38), 6: (.62, .38), 7: (.58, .42), 8: (.50, .50), 9: (.50, .50), 10: (.50, .50),
        11: (.52, .48), 12: (.36, .64), 13: (.40, .60), 14: (.42, .58), 15: (.42, .58), 16: (.42, .58)}
SOLO = {"maniac": .14, "jester": .08}      # yolg'iz tomon o'yinda bo'lsa — uning ulushi (qolgani tinch va mafiya o'rtasida bo'linadi)
# Elo ranglari (CS2 dagidek): shu qiymatdan boshlab
COLORS = ((1900, "gold"), (1700, "red"), (1500, "pink"), (1300, "violet"), (1100, "blue"), (900, "sky"), (0, "gray"))


def side_of(role):
    return "mafia" if role in EVIL_ROLES else role if role in ("maniac", "jester") else "civ"


def color(elo):
    return next(c for lim, c in COLORS if elo >= lim)


def k_factor(games, solo=False):
    k = 48 if games < CALIBRATION else 32 if games < 30 else 24
    return min(k, 32) if solo else k


def priors(size, sides, learned=None):
    """Shu o'yindagi tomonlarning odatdagi g'alaba ulushlari: {tomon: p}, yig'indisi 1.
    learned: {tomon: (o'yinlar, g'alabalar, BOSHLANG'ICH ulush bilan kutilgan g'alabalar yig'indisi)} — shu hajmdagi o'yinlar. Ulush shunday
    tuzatiladiki, kutilgan g'alabalar haqiqiylariga tenglashsin (aks holda tomonlar soni teng bo'lmagani uchun o'rtacha Elo siljiydi)."""
    civ, maf = BASE.get(max(4, min(16, size)), (.5, .5))
    solo = {s: SOLO[s] for s in sides if s in SOLO}
    rest = 1 - sum(solo.values())
    p = {"civ": civ * rest, "mafia": maf * rest, **solo}
    p = {s: p.get(s, 0.0) for s in sides}
    for s, row in (learned or {}).items():
        g, w, x = (tuple(row) + (None,))[:3]
        if s in p and g > 0:
            m = p[s] * PRIOR_WEIGHT
            p[s] *= (m + w) / (m + (x if x is not None else g * p[s]))
    tot = sum(p.values()) or 1
    return {s: max(.02, v / tot) for s, v in p.items()}


def expected(ratings, pri):
    """ratings: {tomon: o'rtacha Elo}; pri: {tomon: ulush}. Natija: {tomon: kutilgan g'alaba ehtimoli}, yig'indisi 1."""
    w = {s: pri.get(s, .02) * 10 ** (r / 400) for s, r in ratings.items()}
    tot = sum(w.values())
    return {s: v / tot for s, v in w.items()}


def side_expected(players, size, learned=None):
    """{tomon: kutilgan g'alaba ehtimoli} — stoldagi hamma (botlar ham) bo'yicha."""
    teams = {}
    for p in players:
        teams.setdefault(p["side"], []).append(p["elo"])
    return expected({s: sum(v) / len(v) for s, v in teams.items()}, priors(size, list(teams), learned))


def contribution(track, side):
    """Shaxsiy hissa bahosi (jamoa ichida keyin o'rtachasi 1 ga keltiriladi): to'g'ri ovoz, doktor qutqargani, komissar topgani.
    track: {'v_ok': raqibga berilgan ovozlar, 'v_bad': o'z tomoniga berilgan ovozlar, 'save': n, 'find': n,
            'first': raqibga birinchi bo'lib (ko'pchilikka ergashmay) ovoz bergan marta}."""
    t = track or {}
    return t.get("v_ok", 0) - t.get("v_bad", 0) + 2 * t.get("save", 0) + 2 * t.get("find", 0) + t.get("first", 0)


def elo_deltas(players, winner, size, learned=None, apply_f=None, k=None, f_span=.1, f_step=.03):
    """players: [{'uid', 'side', 'elo', 'n' (o'ynagan Elo-o'yinlari), 'rated' (bot bo'lsa False), 'quit', 'track'}].
    winner: 'civ' | 'mafia' | 'maniac' | 'jester' | 'draw' | None (uzilgan o'yin).
    k — hammaga bir xil K (son) yoki {uid: K} (turnir: kalibrovkadagilarga kattaroq); f_span/f_step — shaxsiy hissaning chegarasi va qadami.
    Natija: {uid: {'d': o'zgarish (butun son), 'e': tomonining kutilgan g'alabasi, 'f': shaxsiy hissa, 'k': K}} — faqat rated o'yinchilarga."""
    apply_f = APPLY_F if apply_f is None else apply_f
    rated = [p for p in players if p.get("rated", True)]
    if winner not in SIDES or not rated:
        return {p["uid"]: {"d": 0, "e": 0.0, "f": 1.0, "k": 0} for p in rated}
    teams = {}
    for p in players:
        teams.setdefault(p["side"], []).append(p)
    exp = side_expected(players, size, learned)
    out = {}
    for s, ps in teams.items():
        raw = {p["uid"]: contribution(p.get("track"), s) for p in ps}
        mean = sum(raw.values()) / len(ps)
        won = s == winner
        quitters = [p for p in ps if p.get("quit")]
        for p in ps:
            if not p.get("rated", True):
                continue
            f = max(1 - f_span, min(1 + f_span, 1 + f_step * (raw[p["uid"]] - mean)))
            kk = (k.get(p["uid"]) if isinstance(k, dict) else k) or k_factor(p.get("n", 0), solo=len(ps) == 1 and s in SOLO)   # k berilsa — turnir
            if p.get("quit"):                               # tashlab ketgan — jamoasi yutsa ham mag'lub, ustiga jarima
                d = kk * (0 - exp[s]) - QUIT_PENALTY
            else:
                d = kk * ((1 if won else 0) - exp[s])
                if apply_f:
                    d *= f if d > 0 else (2 - f)
                if not won and quitters:                    # sherigi tashlab ketgan — mag'lubiyatning yarmi
                    d /= 2
            out[p["uid"]] = {"d": int(round(d)), "e": round(exp[s], 4), "f": round(f, 3), "k": kk}
    return out
