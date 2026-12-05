"""Bot egasi uchun statistika sahifasi (brauzerda).

  /stats          — sahifa (web/stats.html; qobig'ida ma'lumot yo'q)
  /stats/in#k=…   — botdagi /stat buyrug'i bergan bir martalik havola (10 daqiqa): sahifa uni kalitga almashtiradi
  /stats/login    — bir martalik havola → 30 kunlik kalit (brauzer xotirasida turadi, har so'rovda X-Key sarlavhasida keladi)
  /stats/data     — hamma raqamlar (JSON); kalitsiz 401
  /stats/live     — jonli qism (onlayn, stollar, bugungi sonlar) — sahifa har 2 soniyada so'raydi; bazada biror narsa o'zgarsa
                    (`sig`) sahifa to'liq raqamlarni darhol qayta oladi
  /stats/out      — chiqish: hamma kalitlar va havolalar bekor bo'ladi

Cookie ishlatilmaydi: nginx /mafia/ yo'lida cookie'larni o'tkazmaydi. Sahifada ismlar va id'lar yo'q — faqat jamlangan sonlar.
"""
import os, re, time, hmac, hashlib, secrets, datetime, collections, logging, asyncio

from aiohttp import web

import db
import meta
import regions
import texts

log = logging.getLogger("stats")
LINK_TTL, KEY_TTL = 600, 30 * 86400
CACHE_TTL = 15                                  # og'ir so'rovlar natijasi shuncha soniya eslab turiladi
BUCKET = 300                                    # onlayn soni shuncha soniyalik bo'laklarda saqlanadi (bo'lakdagi eng katta qiymat)
GROUPS_EVERY = 1800                             # guruhlardagi a'zolar soni shuncha soniyada bir yangilanadi
PERIODS = (7, 30, 90)
CFG = {"token": "", "url": "", "live": None, "bot": None}
USED = {}                                       # ishlatilgan bir martalik havolalar: imzo → muddati
DIAG = collections.Counter()                    # mijoz ogohlantirishlari (server ishga tushgandan beri): (tur, platforma) → soni
DIAG_LAST = collections.deque(maxlen=40)        # oxirgilari: (vaqt, tur, matn) — kimdan kelgani yozilmaydi
GROUP_N = {}                                    # chat_id → a'zolar soni (oxirgi olingan)
_cache = {}
_secret = None
_peak = [0, 0, 0]                               # joriy bo'lak: [bo'lak boshi, eng ko'p onlayn, eng ko'p o'yinda]


def setup(token, url, live, bot=None):
    """server.py ishga tushganda: bot tokeni (imzo kaliti undan olinadi), ilova manzili, jonli holat funksiyasi, bot (yoki uni beradigan funksiya)."""
    global _secret
    CFG.update(token=token or "", url=(url or "").rstrip("/"), live=live, bot=bot)
    _secret = None


# ---------------------------------------------------------------- kirish: imzolangan havola va kalit
def _key():
    global _secret
    if _secret is None:
        _secret = hashlib.sha256(("mafia-stats:" + CFG["token"]).encode()).digest() if CFG["token"] else secrets.token_bytes(32)
    return _secret


def _gen():
    return db.setting("stats_gen", "0")


def _sig(kind, exp):
    return hmac.new(_key(), f"{kind}|{exp}|{_gen()}".encode(), hashlib.sha256).hexdigest()[:40]


def make(kind, ttl):
    exp = int(time.time()) + ttl
    return f"{exp}.{_sig(kind, exp)}"


def check(tok, kind):
    try:
        exp, sig = str(tok or "").split(".", 1)
        exp = int(exp)
    except ValueError:
        return False
    return exp > time.time() and hmac.compare_digest(sig, _sig(kind, exp))


def login_link():
    """Bir martalik havola (kalit manzilning # qismida: serverga ham, jurnallarga ham bormaydi)."""
    return f"{CFG['url']}/stats/in#k={make('l', LINK_TTL)}"


def revoke():
    """Hamma kalit va havolalarni bekor qiladi."""
    db.set_setting("stats_gen", int(_gen() or 0) + 1)
    USED.clear()


def authed(request):
    return check(request.headers.get("X-Key"), "s")


# ---------------------------------------------------------------- jonli kuzatuv: mijoz ogohlantirishlari, onlayn soni, guruhlar
_PLAT = re.compile(r"\b(android|ios|tdesktop|macos|weba|webk|web|unigram|unknown)\b")


def diag(kind, msg):
    """Mijozdan kelgan ogohlantirish (xato, qayta ulanish, ...) — turlari bo'yicha sanaladi."""
    kind, msg = str(kind)[:20], str(msg)[:200].replace("\n", " ")
    m = _PLAT.search(msg)
    DIAG[(kind, m.group(1) if m else "")] += 1
    DIAG_LAST.append((int(time.time()), kind, msg))


def sample(online, playing, t=None):
    """Onlayn sonining bo'lakdagi eng katta qiymati; bo'lak almashganda bazaga yoziladi."""
    b = int((t or time.time()) // BUCKET * BUCKET)
    if _peak[0] and b != _peak[0]:
        db.load_add(*_peak)
        _peak[1] = _peak[2] = 0
    _peak[0], _peak[1], _peak[2] = b, max(_peak[1], online), max(_peak[2], playing)


def flush():
    """Server to'xtayotganda joriy bo'lak ham yoziladi."""
    if _peak[0]:
        db.load_add(*_peak)


async def groups_refresh():
    """Rasmiy rayon guruhlaridagi a'zolar soni (Telegram'dan); kunlik yozuv — o'sishni ko'rish uchun. Bot hali tayyor bo'lmasa — None."""
    bot = CFG["bot"]() if callable(CFG["bot"]) else CFG["bot"]
    if not bot:
        return None
    day, n = datetime.date.today().isoformat(), 0
    for g in db.groups_all(official=True):
        try:
            c = await asyncio.wait_for(bot.get_chat_member_count(g["chat_id"]), 10)
            GROUP_N[g["chat_id"]] = c
            db.gstat_set(day, g["chat_id"], c)
            n += 1
        except Exception as e:
            log.warning("guruh a'zolari soni %s: %s", g["chat_id"], e)
        await asyncio.sleep(0.4)
    return n


async def loop():
    """Har 30 soniyada onlayn sonini o'lchaydi; har yarim soatda guruhlardagi a'zolar sonini yangilaydi."""
    last = 0.0
    while True:
        try:
            lv = CFG["live"]() if CFG["live"] else {}
            sample(lv.get("online", 0), lv.get("playing", 0))
            if time.time() - last > GROUPS_EVERY:
                n = await groups_refresh()                  # bot hali ishga tushmagan — keyingi o'lchovda; hech biri olinmadi — 5 daqiqadan keyin
                last = time.time() - (0 if n else GROUPS_EVERY - (30 if n is None else 300))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("stats.loop")
        await asyncio.sleep(30)


# ---------------------------------------------------------------- raqamlar
def _q(sql, *a):
    return db.con().execute(sql, a).fetchall()


def _n(sql, *a):
    r = db.con().execute(sql, a).fetchone()
    return (r[0] or 0) if r else 0


DAY = "date(ts, 'unixepoch', 'localtime')"
GDAY = "date(g.ts, 'unixepoch', 'localtime')"
SIDES = ("civ", "mafia", "maniac", "jester")
SIDE_NAMES = {"civ": "Tınısh xalıq", "mafia": "Mafiya", "maniac": "Manyak", "jester": "Diywana"}
BUCKETS = ((0, 0, "Hesh oynamaǵan"), (1, 1, "1 oyın"), (2, 5, "2–5 oyın"), (6, 20, "6–20 oyın"), (21, 50, "21–50 oyın"), (51, 10 ** 9, "51+ oyın"))
SIZES = ((6, 6, "6"), (7, 7, "7"), (8, 8, "8"), (9, 9, "9"), (10, 10, "10"), (11, 12, "11–12"), (13, 99, "13+"))


def _midnight(d):
    return int(time.mktime(d.timetuple()))


def _role(r):
    return (texts.ROLES.get("kaa", {}).get(r) or texts.ROLES.get("uz", {}).get(r) or (r,))[0]


def _sv(key, default):
    return texts.APP.get("kaa", {}).get(key) or texts.APP.get("uz", {}).get(key) or default


def _today(tnow, d0):
    y0, cut = d0 - 86400, tnow - 86400                      # kecha: kun boshi va «xuddi shu vaqt»
    players = "SELECT COUNT(DISTINCT p.uid) FROM parts p JOIN games g ON g.id = p.game_id WHERE g.ts >= ? AND g.ts < ?"
    return {
        "games": _n("SELECT COUNT(*) FROM games WHERE ts >= ?", d0),
        "games_y": _n("SELECT COUNT(*) FROM games WHERE ts >= ? AND ts < ?", y0, cut),
        "games_yd": _n("SELECT COUNT(*) FROM games WHERE ts >= ? AND ts < ?", y0, d0),
        "players": _n(players, d0, tnow + 1), "players_y": _n(players, y0, cut), "players_yd": _n(players, y0, d0),
        "entered": _n("SELECT COUNT(*) FROM users WHERE last_day = ?", meta.today()),
        "new": _n("SELECT COUNT(*) FROM users WHERE created >= ?", d0),
        "new_y": _n("SELECT COUNT(*) FROM users WHERE created >= ? AND created < ?", y0, cut),
        "new_yd": _n("SELECT COUNT(*) FROM users WHERE created >= ? AND created < ?", y0, d0),
        "peak": max(_n("SELECT MAX(online) FROM load WHERE ts >= ?", d0), _peak[1] if _peak[0] >= d0 else 0),
        "peak_yd": _n("SELECT MAX(online) FROM load WHERE ts >= ? AND ts < ?", y0, d0),
    }


def _daily(days, today, since):
    g = {d: (n, p) for d, n, p in _q(f"SELECT {GDAY} d, COUNT(DISTINCT g.id), COUNT(DISTINCT p.uid) FROM games g "
                                     "LEFT JOIN parts p ON p.game_id = g.id WHERE g.ts >= ? GROUP BY d", since)}
    new = dict(_q("SELECT date(created, 'unixepoch', 'localtime') d, COUNT(*) FROM users WHERE created >= ? GROUP BY d", since))
    peak = dict(_q(f"SELECT {DAY} d, MAX(online) FROM load WHERE ts >= ? GROUP BY d", since))
    out = []
    for i in range(days - 1, -1, -1):
        d = (today - datetime.timedelta(days=i)).isoformat()
        out.append({"d": d, "games": g.get(d, (0, 0))[0], "players": g.get(d, (0, 0))[1], "new": new.get(d, 0), "peak": peak.get(d, 0)})
    return out


def _hours(since, d0):
    per = dict(_q("SELECT CAST(strftime('%H', ts, 'unixepoch', 'localtime') AS INT) h, COUNT(*) FROM games WHERE ts >= ? GROUP BY h", since))
    tod = dict(_q("SELECT CAST(strftime('%H', ts, 'unixepoch', 'localtime') AS INT) h, COUNT(*) FROM games WHERE ts >= ? GROUP BY h", d0))
    return [{"h": h, "n": per.get(h, 0), "today": tod.get(h, 0)} for h in range(24)]


def _players(tnow, since):
    act = lambda sec: _n("SELECT COUNT(DISTINCT p.uid) FROM parts p JOIN games g ON g.id = p.game_id WHERE g.ts >= ?", tnow - sec)
    per_user = dict(_q("SELECT uid, COUNT(*) FROM parts GROUP BY uid"))
    cnt = [per_user.get(u, 0) for (u,) in _q("SELECT uid FROM users")]
    new = [u for (u,) in _q("SELECT uid FROM users WHERE created >= ?", since)]
    days_of = dict(_q(f"SELECT p.uid, COUNT(DISTINCT {GDAY}) FROM parts p JOIN games g ON g.id = p.game_id "
                      "WHERE p.uid IN (SELECT uid FROM users WHERE created >= ?) GROUP BY p.uid", since))
    return {
        "total": len(cnt), "d1": act(86400), "d7": act(7 * 86400), "d30": act(30 * 86400),
        "never": sum(1 for x in cnt if x == 0),
        "notify": _n("SELECT COUNT(*) FROM users WHERE notify = 1"),
        "prime": _n("SELECT COUNT(*) FROM users WHERE pro_until > ?", tnow),
        "prime_soon": _n("SELECT COUNT(*) FROM users WHERE pro_until > ? AND pro_until < ?", tnow, tnow + 7 * 86400),
        "buckets": [{"label": lab, "n": sum(1 for x in cnt if lo <= x <= hi)} for lo, hi, lab in BUCKETS],
        "funnel": [{"label": "Dizimnen ótken", "n": len(new)},
                   {"label": "Keminde 1 oyın oynaǵan", "n": sum(1 for u in new if days_of.get(u, 0) >= 1)},
                   {"label": "Basqa kúni qaytıp oynaǵan", "n": sum(1 for u in new if days_of.get(u, 0) >= 2)}],
    }


def _table(code):
    """O'yin o'tgan stol turi: ('common' | 'district' | 'group' | 'closed' | 'old', rayon). Qo'shimcha stol (R002, R142) — asosiy stoliga qo'shiladi;
    'old' — stol kodi yozilmagan eski o'yinlar."""
    c = str(code or "")
    if not c:
        return "old", 0
    if len(c) in (3, 4) and c[0] == "R" and c[1:].isdigit():
        d = regions.of_code(c[:3])
        return ("district", d) if d else ("common", 0) if c[:3] == regions.COMMON else ("group", 0)
    return ("closed", 0) if len(c) == 5 else ("group", 0)


def _districts(tnow, since):
    users = dict(_q("SELECT COALESCE(district, 0), COUNT(*) FROM users GROUP BY 1"))
    active = dict(_q("SELECT COALESCE(u.district, 0), COUNT(DISTINCT u.uid) FROM users u JOIN parts p ON p.uid = u.uid "
                     "JOIN games g ON g.id = p.game_id WHERE g.ts >= ? GROUP BY 1", tnow - 7 * 86400))
    kinds, games = collections.Counter(), collections.Counter()    # stol turi → o'yinlar; rayon → o'z stolidagi o'yinlar
    for code, n in _q("SELECT code, COUNT(*) FROM games WHERE ts >= ? GROUP BY code", since):
        k, dd = _table(code)
        kinds[k] += n
        games[dd] += n if dd else 0
    wait = dict(_q("SELECT u.district, COUNT(*) FROM gate x JOIN users u ON u.uid = x.uid WHERE x.need = 'group' AND x.t1 IS NULL GROUP BY 1"))
    grp = {g["district"]: g for g in db.groups_all(official=True)}
    yday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    week = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    last = {}                                               # chat → {kun: son} (bugun, kecha, bir hafta oldin)
    for day, chat, n in _q("SELECT day, chat_id, n FROM gstat WHERE day IN (?, ?, ?)", datetime.date.today().isoformat(), yday, week):
        last.setdefault(chat, {})[day] = n
    rows = []
    for d, name in regions.DISTRICTS.items():
        g = grp.get(d)
        h = last.get(g["chat_id"], {}) if g else {}
        m = (GROUP_N.get(g["chat_id"]) or h.get(datetime.date.today().isoformat())) if g else None
        rows.append({"d": d, "name": name, "users": users.get(d, 0), "active": active.get(d, 0), "games": games.get(d, 0),
                     "group": bool(g), "members": m, "d1": (m - h[yday]) if m is not None and yday in h else None,
                     "d7": (m - h[week]) if m is not None and week in h else None, "wait": wait.get(d, 0)})
    none = sum(v for k, v in users.items() if not regions.valid(k))
    return {"rows": rows, "other": users.get(regions.OTHER, 0), "other_active": active.get(regions.OTHER, 0),
            "none": none, "none_active": sum(v for k, v in active.items() if not regions.valid(k)),
            "common": kinds["common"], "tables": kinds["district"], "groups": kinds["group"], "closed": kinds["closed"], "old": kinds["old"]}


def _gate(d0):
    out = {"since": _n("SELECT MIN(t0) FROM gate")}
    for need in ("district", "group", "start"):
        out[need] = {"stop": _n("SELECT COUNT(*) FROM gate WHERE need = ?", need),
                     "ok": _n("SELECT COUNT(*) FROM gate WHERE need = ? AND t1 IS NOT NULL", need),
                     "stop_today": _n("SELECT COUNT(*) FROM gate WHERE need = ? AND t0 >= ?", need, d0),
                     "ok_today": _n("SELECT COUNT(*) FROM gate WHERE need = ? AND t1 >= ?", need, d0)}
    out["group"]["other"] = _n("SELECT COUNT(*) FROM gate x JOIN users u ON u.uid = x.uid WHERE x.need = 'group' AND x.t1 IS NULL AND u.district = ?",
                               regions.OTHER)
    allu, yes, no = db.pm_counts()                          # bot kimga shaxsiy xabar yoza oladi (e'lonlar shu odamlarga yetadi)
    out["pm"] = {"all": allu, "yes": yes, "no": no}
    return out


def _balance(since):
    rows = _q("SELECT size, winner, COUNT(*) FROM games WHERE ts >= ? AND size > 0 GROUP BY size, winner", since)
    sizes = []
    for lo, hi, lab in SIZES:
        c = {s: sum(n for sz, w, n in rows if lo <= sz <= hi and w == s) for s in SIDES}
        if sum(c.values()):
            sizes.append(dict(c, label=lab, n=sum(c.values())))
    tot = {s: _n("SELECT COUNT(*) FROM games WHERE ts >= ? AND winner = ?", since, s) for s in SIDES}
    n, days, humans, seats = (_q("SELECT COUNT(*), AVG(days), AVG(n), AVG(NULLIF(size, 0)) FROM games WHERE ts >= ?", since) or [(0, 0, 0, 0)])[0]
    hs, ss = (_q("SELECT SUM(n), SUM(size) FROM games WHERE ts >= ? AND size > 0", since) or [(0, 0)])[0]
    roles = [{"role": r, "name": _role(r), "n": c, "won": w or 0}
             for r, c, w in _q("SELECT p.role, COUNT(*), SUM(p.won) FROM parts p JOIN games g ON g.id = p.game_id WHERE g.ts >= ? "
                               "GROUP BY p.role ORDER BY 2 DESC", since)]
    return {"sizes": sizes, "total": dict(tot, n=n or 0), "days": round(days or 0, 1), "humans": round(humans or 0, 1),
            "seats": round(seats or 0, 1), "bots": round(100 * (1 - hs / ss)) if ss else 0, "roles": roles,
            "sides": [{"key": s, "name": SIDE_NAMES[s]} for s in SIDES]}


def _economy(tnow, since):
    pay = lambda t: (_q("SELECT COUNT(*), COALESCE(SUM(stars), 0) FROM pay WHERE refunded = 0 AND ts >= ?", t) or [(0, 0)])[0]
    kinds = {"gems": "Almaz", "prime": "Prime (kún)", "coins": "Teńge"}
    today = meta.today()
    qn = {"play": "Oynaw", "win": "Utıw", "survive": "Aman qalıw", "_all": "Hámmesin orınlaw"}
    cat = {"hat": "Bas kiyim", "outfit": "Kiyim", "gl": "Kózáynek", "beard": "Saqal", "hair": "Shash", "hc": "Shash reńi", "skin": "Teri reńi",
           "aura": "Aura", "acc": "Bezew"}
    cos = lambda i: f"{cat.get(i.split(':')[0], i.split(':')[0])}: {i.split(':', 1)[1]}" if ":" in i else i
    item = lambda i: (texts.ITEM_TXT.get("kaa", {}).get(i) or (i,))[0]
    return {
        "coins": _n("SELECT SUM(coins) FROM wallet"), "gems": _n("SELECT SUM(gems) FROM wallet"),
        "pay": list(pay(since)), "pay_all": list(pay(0)),
        "donated": _n("SELECT SUM(donated) FROM users"), "chests": _n("SELECT SUM(chests) FROM users"),
        "grants": [{"kind": kinds.get(k, k), "paid": bool(p), "n": n, "amount": a or 0}
                   for k, p, n, a in _q("SELECT kind, paid, COUNT(*), SUM(amount) FROM grants WHERE ts >= ? GROUP BY kind, paid ORDER BY 3 DESC", since)],
        "cos_n": _n("SELECT COUNT(*) FROM cos WHERE ts >= ?", since),
        "cos": [{"item": cos(i), "n": n} for i, n in _q("SELECT item, COUNT(*) FROM cos WHERE ts >= ? GROUP BY item ORDER BY 2 DESC, 1 LIMIT 10", since)],
        "items": [{"item": item(i), "n": n or 0} for i, n in _q("SELECT item, SUM(qty) FROM items GROUP BY item ORDER BY 2 DESC")],
        "quests": [{"q": qn.get(q, q), "n": n, "done": p or 0}
                   for q, n, p in _q("SELECT q, COUNT(*), SUM(paid) FROM quests WHERE day = ? GROUP BY q ORDER BY 2 DESC", today)],
    }


def _social():
    return {"friends": _n("SELECT COUNT(*) FROM friends WHERE ok = 1") // 2, "requests": _n("SELECT COUNT(*) FROM friends WHERE ok = 0"),
            "ref": _n("SELECT COUNT(*) FROM users WHERE ref IS NOT NULL AND ref <> 0"), "ref_done": _n("SELECT COUNT(*) FROM users WHERE ref_done > 0"),
            "reports": _n("SELECT COUNT(*) FROM reports WHERE done = 0"), "reports_all": _n("SELECT COUNT(*) FROM reports"),
            "bans": _n("SELECT COUNT(*) FROM bans")}


def _sources(since):
    """Reklama manbalari (havoladagi s_<belgi>): davr ichidagi bosishlar va shu manbadan kelgan yangi o'yinchilar nima qilgani.
    Solishtirish uchun — do'st chaqiruvi bilan va boshqa yo'l bilan kelgan yangi o'yinchilar. Faqat sonlar: ism ham, id ham chiqmaydi."""
    hits = {s: (c, p, last) for s, c, p, last in _q("SELECT src, SUM(n), COUNT(DISTINCT uid), MAX(ts) FROM srchit WHERE ts >= ? GROUP BY src", since)}
    play = {u: (g, d) for u, g, d in _q(f"SELECT p.uid, COUNT(*), COUNT(DISTINCT {GDAY}) FROM parts p JOIN games g ON g.id = p.game_id "
                                         "WHERE p.uid IN (SELECT uid FROM users WHERE created >= ?) GROUP BY p.uid", since)}
    stars = dict(_q("SELECT uid, SUM(stars) FROM pay WHERE refunded = 0 GROUP BY uid"))
    zero = lambda: {"new": 0, "g1": 0, "g3": 0, "back": 0, "stars": 0}
    agg = {}
    for uid, src, ref in _q("SELECT uid, src, ref FROM users WHERE created >= ?", since):
        a = agg.setdefault(("s", src) if src else ("b", "ref" if ref else "none"), zero())
        g, d = play.get(uid, (0, 0))
        a["new"] += 1
        a["g1"] += int(g >= 1)
        a["g3"] += int(g >= 3)
        a["back"] += int(d >= 2)
        a["stars"] += stars.get(uid) or 0
    rows = []
    for s in set(hits) | {k[1] for k in agg if k[0] == "s"}:
        c, p, last = hits.get(s, (0, 0, 0))
        rows.append(dict(agg.get(("s", s)) or zero(), src=s, clicks=c or 0, people=p or 0, last=last or 0))
    rows.sort(key=lambda r: (-r["last"], r["src"]))
    base = [dict(agg.get(("b", k)) or zero(), label=lab) for k, lab in (("ref", "Dos shaqırıwı"), ("none", "Basqa jol"))]
    return {"rows": rows, "base": base, "prefix": meta.SRC_PREFIX}


def _survey():
    sv = meta.SURVEY
    if not sv:
        return None
    n, got, _ = db.survey_stats(sv["id"])
    qs = []
    for q, opts, *_ in sv["qs"]:                            # savolda uchinchi element bo'lishi mumkin: sharti (meta.SURVEYS)
        rows = [{"label": _sv(f"sv_{q}_{o}", ("⭐" * int(o)) if o.isdigit() else o), "n": got.get(q, {}).get(o, 0)} for o in opts]
        qs.append({"q": _sv(f"sv_q_{q}", q), "rows": rows})
    return {"n": n, "qs": qs}


def _load(tnow):
    """Oxirgi 24 soat: [[vaqt, onlayn, o'yinda], ...] — 5 daqiqalik bo'laklar (joriy bo'lak bilan)."""
    rows = [list(r) for r in _q("SELECT ts, online, playing FROM load WHERE ts >= ? ORDER BY ts", tnow - 86400)]
    if _peak[0] and (not rows or rows[-1][0] < _peak[0]):
        rows.append(list(_peak))
    return rows


def _tech():
    try:
        rss = int(open("/proc/self/statm").read().split()[1]) * os.sysconf("SC_PAGE_SIZE") // (1 << 20)
    except Exception:
        rss = 0
    try:
        size = os.path.getsize(db.PATH) // 1024
    except OSError:
        size = 0
    kinds, plats = collections.Counter(), collections.Counter()
    for (k, p), n in DIAG.items():
        kinds[k] += n
        plats[p or "belgisiz"] += n
    return {"rss": rss, "db_kb": size, "diag_n": sum(DIAG.values()),
            "diag": [{"label": k, "n": n} for k, n in kinds.most_common()], "plat": [{"label": k, "n": n} for k, n in plats.most_common()],
            "last": [list(x) for x in reversed(DIAG_LAST)]}


def _mark():
    """Bazadagi o'zgarish belgisi: o'yin tugasa, yangi odam kelsa, kimdir rayon tanlasa, shart oldida to'xtasa yoki uni bajarsa,
    mijozdan ogohlantirish kelsa — o'zgaradi (sahifa shunga qarab to'liq raqamlarni qayta oladi)."""
    r = db.con().execute("SELECT (SELECT COUNT(*) FROM games), (SELECT COUNT(*) FROM users), (SELECT COUNT(district) FROM users), "
                         "(SELECT COUNT(*) FROM gate), (SELECT COUNT(t1) FROM gate), "
                         "(SELECT COALESCE(SUM(n), 0) FROM srchit), (SELECT COUNT(src) FROM users)").fetchone()
    return "-".join(str(x or 0) for x in r) + f"-{sum(DIAG.values())}"


def quick():
    """Jonli qism: hozirgi holat va bugungi sonlar (yengil — har 2 soniyada so'raladi)."""
    tnow = int(time.time())
    return {"now": tnow, "live": dict(CFG["live"]() if CFG["live"] else {}), "today": _today(tnow, _midnight(datetime.date.today())), "sig": _mark()}


def collect(days=30):
    """Sahifa uchun hamma raqamlar. Og'ir qismi bazada o'zgarish bo'lmaguncha CACHE_TTL soniya eslab turiladi; jonli holat har safar yangi."""
    days = days if days in PERIODS else 30
    tnow, sig = int(time.time()), _mark()
    hit = _cache.get(days)
    if hit and hit[2] == sig and tnow - hit[0] < CACHE_TTL:
        base = hit[1]
    else:
        today = datetime.date.today()
        d0 = _midnight(today)
        since = d0 - (days - 1) * 86400
        base = {"days": days, "today": _today(tnow, d0), "daily": _daily(days, today, since), "hours": _hours(since, d0),
                "players": _players(tnow, since), "districts": _districts(tnow, since), "gate": _gate(d0), "balance": _balance(since),
                "economy": _economy(tnow, since), "social": _social(), "survey": _survey(), "sources": _sources(since)}
        _cache.clear()
        _cache[days] = (tnow, base, sig)
    live = dict(CFG["live"]() if CFG["live"] else {})
    return dict(base, now=tnow, live=live, load=_load(tnow), tech=_tech(), sig=sig)


# ---------------------------------------------------------------- HTTP
NO_STORE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}


async def page(request):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "stats.html"), encoding="utf-8") as f:
        return web.Response(text=f.read(), content_type="text/html", headers=dict(NO_STORE, **{"X-Frame-Options": "DENY"}))


async def login(request):
    """Bir martalik havoladagi kalit → 30 kunlik kalit."""
    try:
        k = str((await request.json()).get("k") or "")
    except Exception:
        k = ""
    tnow = time.time()
    for s in [s for s, exp in USED.items() if exp < tnow]:
        USED.pop(s, None)
    if not check(k, "l") or k in USED:
        return web.json_response({"ok": False}, status=403, headers=NO_STORE)
    USED[k] = int(k.split(".", 1)[0])
    log.info("statistika sahifasiga kirildi")
    return web.json_response({"ok": True, "key": make("s", KEY_TTL), "ttl": KEY_TTL}, headers=NO_STORE)


async def data(request):
    if not authed(request):
        return web.json_response({"ok": False}, status=401, headers=NO_STORE)
    try:
        days = int(request.query.get("days") or 30)
    except ValueError:
        days = 30
    return web.json_response(dict(collect(days), ok=True), headers=NO_STORE)


async def live(request):
    if not authed(request):
        return web.json_response({"ok": False}, status=401, headers=NO_STORE)
    return web.json_response(dict(quick(), ok=True), headers=NO_STORE)


async def logout(request):
    if not authed(request):
        return web.json_response({"ok": False}, status=401, headers=NO_STORE)
    revoke()
    return web.json_response({"ok": True}, headers=NO_STORE)


def routes(app):
    for p in ("/stats", "/stats/", "/stats/in"):
        app.router.add_get(p, page)
    app.router.add_post("/stats/login", login)
    app.router.add_get("/stats/data", data)
    app.router.add_get("/stats/live", live)
    app.router.add_post("/stats/out", logout)
