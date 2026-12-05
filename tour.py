"""Rayonlar turniri (oy sayin, oyning oxirgi shanbasi). Jadvalni bot o'zi yuritadi; holat to'liq bazada — restartdan keyin davom etadi.

Bosqichlar (Toshkent vaqti):
  nom   dushanba 00:00 dan  — talabanlar: rayonining Prime o'yinchilari «Talaban bolaman» bosadi (shu oyda kamida NOM_GAMES o'yin)
  vote  payshanba 00:00 dan — ovoz berish: har rayon a'zosiga 1 ovoz (shu oyda kamida VOTE_GAMES o'yin, rayoni talabanlik boshlangunicha tanlangan)
  lock  shanba 20:30 dan    — vakillar aniqlandi: «Men tayarman» bosadi; kelmasa — 2-o'rin olgan zaxira o'yinchi chiqadi
  run   shanba 21:00–24:00  — raundlar: har raundda aralashtirilib 1–2 stolga o'tqaziladi; turnir Elo'si (hamma 1000 dan, K=40)
  done / skip               — yakun (medallar, sovrinlar) / vakillar yetmadi — keyingi oyga qoldi

Bu modul faqat qoidalar va baza bilan ishlaydi; stollarni ochish, e'lonlar va xabarlar — server.py da (tick() qaytargan hodisalar bo'yicha).
O'tishlar bazada bir marta bajariladi (UPDATE … WHERE state=?), shuning uchun e'lonlar takrorlanmaydi."""
import os, time, random, datetime

import db
import elo
import regions

MIN_DISTRICTS = int(os.environ.get("TOUR_MIN_DISTRICTS", "6"))     # kamida shuncha rayondan vakil kerak
NOM_GAMES = int(os.environ.get("TOUR_NOM_GAMES", "5"))             # talaban bo'lish uchun shu oydagi reytingli o'yinlar
VOTE_GAMES = int(os.environ.get("TOUR_VOTE_GAMES", "3"))           # ovoz berish uchun
TABLE_MAX = 9                                                      # bitta stolda ko'pi bilan; ko'p bo'lsa ikki stolga bo'linadi
TABLE_MIN = 4
ROUND_GAP = float(os.environ.get("TOUR_ROUND_GAP", "60"))          # raundlar orasidagi tanaffus
LAST_ROUND = 25 * 60                                               # yakunga shuncha qolganda yangi raund boshlanmaydi
K = 40
PRIZE = {1: 500, 2: 300, 3: 150}                                   # vakilga olmos
PART_GEMS = 50                                                     # qatnashgan har vakilga
FAN_GEMS, FAN_COINS = 20, 500                                      # g'olib rayonning ovoz bergan har a'zosiga
TZ = 5 * 3600                                                      # Toshkent — UTC+5

# ---- ochiq (yakka) turnir: video + 3 savol → ariza → OPEN_NEED ta ariza to'lsa egasi sana qo'yadi → bir kecha 18:00–24:00 → 00:00 da natija
OPEN_NEED = int(os.environ.get("TOUR_OPEN_NEED", "50"))            # shuncha ariza to'lsa — sana belgilanadi (keyin ham ariza ochiq)
OPEN_MIN_GAMES = int(os.environ.get("TOUR_OPEN_MIN_GAMES", "0"))   # ariza uchun kamida shuncha hisobli o'yin (0 — shart yo'q)
OPEN_HOUR0, OPEN_HOURS = 20, 4                                     # turnir kuni: 20:00 dan 4 soat (Nauka 29.11.2026: eng gavjum vaqt; avval 18:00, 6 soat)
OPEN_CHECKIN = 30 * 60                                             # boshlanishidan shuncha oldin «Men tayarman» ochiladi
OPEN_WAIT = 30 * 60                                                # boshlanish vaqtida o'yinchi yetmasa — shuncha kutadi, keyin bekor
OPEN_LATE = 2 * 3600                                               # turnir boshlangach ham shuncha vaqt ariza qabul qilinadi
OPEN_TABLE_MAX = 10
# Ochiq turnir natijalari (ELO jadvali, o'rinlar, stoldagi ochkolar) turnir tugaguncha faqat bot egasiga ko'rinadi — 01.12.2026, Nauka:
# «1 2 3 ti kórip, baribir jete almayman dep oynamay qalıp atır». TOUR_HIDE=0 — avvalgidek hammaga ochiq.
HIDE = os.environ.get("TOUR_HIDE", "1") != "0"
OPEN_TABLE_MIN = int(os.environ.get("TOUR_OPEN_TABLE_MIN", "6"))  # ochiq turnir stolida kamida shuncha (4 kishida 1 mafiya — zaif o'yin); sinov turnirida — TABLE_MIN
HOLD_BEFORE = 10 * 60                                              # boshlanishiga shuncha qolganda «tayarman» bosganlar oddiy stolda yangi o'yinga o'tqazilmaydi
OPEN_LAST_ROUND = 30 * 60                                          # yakunga shuncha qolganda yangi raund boshlanmaydi
OPEN_GAP = float(os.environ.get("TOUR_OPEN_GAP", "75"))            # raundlar orasidagi tanaffus
CAL_GAMES, K_CAL = 3, 60                                           # kalibrovka: dastlabki 3 o'yinda ochko tezroq o'zgaradi, stollar tasodifiy
RANK_GAMES = 5                                                     # yakuniy jadvalga kirish uchun kamida shuncha o'yin
F_SPAN, F_STEP = .2, .05                                           # shaxsiy hissa: ochko o'zgarishini ±20% gacha o'zgartiradi
VIDEO_LEN = float(os.environ.get("TOUR_VIDEO_LEN", "282"))         # tanishtiruv videosi uzunligi, s (web/video/turnir.mp4)
VIDEO_FILE = "video/turnir.mp4"
QUIZ_OK = (1, 2, 0)                                                # videodan keyingi 3 savolning to'g'ri javoblari (matnlari — texts.py: tq1…tq3)
QUIZ_AT = (54, 172, 211)                                           # xato javobda videoning shu soniyasidan qayta ko'rsatiladi
OPEN_PRIZE = {1: (365, 3000), 2: (180, 1500), 3: (90, 1000)}       # o'rin → (Prime kuni, olmos)
OPEN_TOP10 = (30, 300)                                             # 4–10-o'rin
OPEN_PART = (7, 50, 500)                                           # RANK_GAMES o'yin o'ynagan har kimga: Prime kuni, olmos, tanga
NOM_GEMS = 500                                                     # nominatsiyalar: eng ko'p mafiya topgan, eng yaxshi mafiya, eng yaxshi doktor
REF_NEED, REF_BONUS, REF_TOP = 3, (50, 3), (1000, 500, 300)        # chaqirgan do'sti turnirda REF_NEED o'yin o'ynasa: olmos, Prime kuni; eng ko'p chaqirgan 3 kishiga
ONLINE = lambda uid: True                                          # server almashtiradi: o'yinchi hozir ilovadami (raundga faqat shular o'tqaziladi)
BUSY = lambda uid: False                                           # server almashtiradi: boshqa stolda tirik o'ynayaptimi (raundga o'tqazilmaydi — o'yinidan sug'urib olinmaydi)

_ready = False


def con():
    global _ready
    c = db.con()
    if not _ready:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS tour(id INTEGER PRIMARY KEY, month TEXT UNIQUE, state TEXT, t_nom INT, t_vote INT, t_lock INT, t_start INT,
                t_end INT, round INT NOT NULL DEFAULT 0, live INT NOT NULL DEFAULT 0, next_at INT NOT NULL DEFAULT 0, test INT NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS tour_cand(tour_id INT, district INT, uid INT, ts INT, PRIMARY KEY(tour_id, uid));
            CREATE TABLE IF NOT EXISTS tour_vote(tour_id INT, uid INT, district INT, cand INT, PRIMARY KEY(tour_id, uid));
            CREATE TABLE IF NOT EXISTS tour_part(tour_id INT, district INT, uid INT, reserve INT NOT NULL DEFAULT 0, checked INT NOT NULL DEFAULT 0,
                active INT NOT NULL DEFAULT 0, elo INT NOT NULL DEFAULT 1000, games INT NOT NULL DEFAULT 0, wins INT NOT NULL DEFAULT 0,
                PRIMARY KEY(tour_id, uid));
            CREATE TABLE IF NOT EXISTS tour_video(uid INTEGER PRIMARY KEY, pos REAL NOT NULL DEFAULT 0, ts REAL NOT NULL DEFAULT 0,
                done INT NOT NULL DEFAULT 0, quiz INT NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS tour_game(tour_id INT, round INT, code TEXT, done INT NOT NULL DEFAULT 0, winner TEXT, PRIMARY KEY(tour_id, round, code));
            CREATE TABLE IF NOT EXISTS medals(id INTEGER PRIMARY KEY, tour_id INT, district INT, uid INT, place INT, ts INT);
            CREATE INDEX IF NOT EXISTS medals_d ON medals(district);
        """)
        db._cols(c, "tour", {"kind": "TEXT NOT NULL DEFAULT 'district'", "need": "INT NOT NULL DEFAULT 0", "rem": "INT NOT NULL DEFAULT 0"})
        db._cols(c, "tour_part", {k: "INT NOT NULL DEFAULT 0" for k in ("ts", "v_ok", "v_bad", "save", "find", "first", "found", "mwin", "quits")})
        db._cols(c, "tour_part", {"name": "TEXT", "last_d": "INT NOT NULL DEFAULT 0"})   # name — sinov botlari (users'da yo'q); last_d — oxirgi o'yindagi o'zgarish
        db._cols(c, "tour", {"bots": "INT NOT NULL DEFAULT 0", "lockall": "INT NOT NULL DEFAULT 0"})   # sinov: botlar soni; oddiy o'yinlarni yopish
        c.commit()
        _ready = True
    return c


COLS = ("id", "month", "state", "t_nom", "t_vote", "t_lock", "t_start", "t_end", "round", "live", "next_at", "test", "kind", "need", "rem", "bots", "lockall")
LIVE = "('nom', 'vote', 'lock', 'run', 'reg')"              # davom etayotgan turnir holatlari ('reg' — ochiq turnirga ariza qabul qilinmoqda)


def _row(r):
    return dict(zip(COLS, r)) if r else None


def get(tid):
    return _row(con().execute(f"SELECT {', '.join(COLS)} FROM tour WHERE id=?", (tid,)).fetchone())


def current():
    """Hozir davom etayotgan turnir (bo'lmasa None). Ariza paytida sinov turniri ochilgan bo'lsa — o'sha (eng yangisi)."""
    return _row(con().execute(f"SELECT {', '.join(COLS)} FROM tour WHERE state IN {LIVE} ORDER BY id DESC LIMIT 1").fetchone())


def lives():
    """Davom etayotgan hamma turnirlar (odatda bitta; ariza paytidagi sinov turniri bilan — ikkita)."""
    return [_row(r) for r in con().execute(f"SELECT {', '.join(COLS)} FROM tour WHERE state IN {LIVE} ORDER BY id")]


def base():
    """Sinov turniri ketayotganda — ariza qabul qilinayotgan asosiy (haqiqiy) ochiq turnir; aks holda None."""
    cur, t = current(), _row(con().execute(f"SELECT {', '.join(COLS)} FROM tour WHERE state IN {LIVE} AND kind='open' AND test=0 "
                                            "ORDER BY id DESC LIMIT 1").fetchone())
    return t if t and cur and cur["test"] and cur["id"] != t["id"] else None


def last():
    """Eng oxirgi turnir (yakunlangan bo'lsa ham) — natijalarni ko'rsatish uchun."""
    return _row(con().execute(f"SELECT {', '.join(COLS)} FROM tour ORDER BY id DESC LIMIT 1").fetchone())


def schedule(now=None):
    """Shu oydagi turnir vaqtlari: (oy kaliti, t_nom, t_vote, t_lock, t_start, t_end) — UTC soniyalarda."""
    d = datetime.datetime.utcfromtimestamp((now or time.time()) + TZ).date()
    nxt = (d.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
    sat = nxt - datetime.timedelta(days=1)
    while sat.weekday() != 5:                               # oyning oxirgi shanbasi
        sat -= datetime.timedelta(days=1)
    day0 = int(datetime.datetime(sat.year, sat.month, sat.day, tzinfo=datetime.timezone.utc).timestamp()) - TZ     # shanba 00:00 (Toshkent)
    start = day0 + 21 * 3600
    return d.strftime("%Y-%m"), day0 - 5 * 86400, day0 - 2 * 86400, start - 1800, start, start + 3 * 3600


def create(month, t_nom, t_vote, t_lock, t_start, t_end, test=False):
    """Yangi turnir (oyiga bitta; sinov turniri — alohida kalit bilan). Bor bo'lsa None."""
    with con():
        cur = con().execute("INSERT OR IGNORE INTO tour(month, state, t_nom, t_vote, t_lock, t_start, t_end, test) VALUES(?,?,?,?,?,?,?,?)",
                            (month, "nom", int(t_nom), int(t_vote), int(t_lock), int(t_start), int(t_end), int(bool(test))))
        return cur.lastrowid if cur.rowcount == 1 else None


def create_test(now=None, nom=120, vote=120, lock=60, run=1200):
    """Bot egasi uchun qisqa sinov turniri: bosqichlar soniyalarda. Talablar yumshatiladi (o'yinlar soni, rayonlar soni)."""
    if current():
        return None
    now = int(now or time.time())
    a, b, c = now + nom, now + nom + vote, now + nom + vote + lock
    return create("sinov-" + str(now), now, a, b, c, c + run, test=True)


def stop(tid):
    """Turnirni to'xtatadi (bot egasi): sovrinlar berilmaydi."""
    with con():
        return con().execute(f"UPDATE tour SET state='skip', live=0 WHERE id=? AND state IN {LIVE}", (tid,)).rowcount == 1


def _move(tid, frm, to, **kw):
    """Holat o'tishi — faqat bir marta bajariladi."""
    sets = "".join(f", {k}=?" for k in kw)
    with con():
        return con().execute(f"UPDATE tour SET state=?{sets} WHERE id=? AND state=?", (to, *kw.values(), tid, frm)).rowcount == 1


def month_games(uid, since):
    return con().execute("SELECT COUNT(*) FROM parts p JOIN games g ON g.id = p.game_id WHERE p.uid=? AND g.ts>=?", (uid, since)).fetchone()[0]


def _month_start(t):
    d = datetime.datetime.utcfromtimestamp(t["t_start"] + TZ)
    return int(datetime.datetime(d.year, d.month, 1, tzinfo=datetime.timezone.utc).timestamp()) - TZ


# ---------------------------------------------------------------- talabanlar va ovoz berish
def can_nominate(t, u, pro):
    """'' — mumkin; aks holda sabab kaliti."""
    d = (u or {}).get("district") or 0
    if not t or t["state"] != "nom":
        return "tour_closed"
    if d not in regions.DISTRICTS:
        return "tour_need_district"
    if not pro:
        return "tour_need_prime"
    if not t["test"] and month_games(u["uid"], _month_start(t)) < NOM_GAMES:
        return "tour_need_games"
    return ""


def nominate(t, u, pro):
    why = can_nominate(t, u, pro)
    if why:
        return why
    with con():
        con().execute("INSERT OR IGNORE INTO tour_cand(tour_id, district, uid, ts) VALUES(?,?,?,?)", (t["id"], u["district"], u["uid"], int(time.time())))
    return ""


def unnominate(t, uid):
    if t and t["state"] == "nom":
        with con():
            con().execute("DELETE FROM tour_cand WHERE tour_id=? AND uid=?", (t["id"], uid))


def candidates(tid, district=None):
    """[(uid, ism, rayon, ovozlar, asosiy Elo, vaqt)] — ko'p ovoz olgani birinchi; teng bo'lsa Elo'si yuqori, so'ng oldin yozilgani."""
    q = """SELECT c.uid, u.name, c.district, (SELECT COUNT(*) FROM tour_vote v WHERE v.tour_id = c.tour_id AND v.cand = c.uid), u.elo, c.ts
           FROM tour_cand c JOIN users u ON u.uid = c.uid WHERE c.tour_id=?"""
    rows = con().execute(q + (" AND c.district=?" if district else ""), (tid, district) if district else (tid,)).fetchall()
    return sorted(rows, key=lambda r: (r[2], -r[3], -(r[4] or 0), r[5]))


def can_vote(t, u):
    d = (u or {}).get("district") or 0
    if not t or t["state"] != "vote":
        return "tour_closed"
    if d not in regions.DISTRICTS:
        return "tour_need_district"
    if not t["test"]:
        if (u.get("district_ts") or 0) >= t["t_nom"]:
            return "tour_late_district"
        if month_games(u["uid"], _month_start(t)) < VOTE_GAMES:
            return "tour_need_games_v"
    return ""


def vote(t, u, cand):
    why = can_vote(t, u)
    if why:
        return why
    with con():
        ok = con().execute("SELECT 1 FROM tour_cand WHERE tour_id=? AND uid=? AND district=?", (t["id"], cand, u["district"])).fetchone()
        if not ok:
            return "tour_closed"
        con().execute("INSERT OR REPLACE INTO tour_vote(tour_id, uid, district, cand) VALUES(?,?,?,?)", (t["id"], u["uid"], u["district"], cand))
    return ""


def voted(tid, uid):
    r = con().execute("SELECT cand FROM tour_vote WHERE tour_id=? AND uid=?", (tid, uid)).fetchone()
    return r[0] if r else 0


# ---------------------------------------------------------------- vakillar
PART_COLS = ("uid", "name", "district", "reserve", "checked", "active", "elo", "games", "wins", "last_d")


def parts(tid, active=None):
    """[{uid, name, district, reserve, checked, active, elo, games, wins, last_d}] — turnir Elo'si bo'yicha. Sinov botlari: uid < 0 (users'da yo'q)."""
    q = ("SELECT p.uid, COALESCE(u.name, p.name), p.district, p.reserve, p.checked, p.active, p.elo, p.games, p.wins, p.last_d FROM tour_part p "
         "LEFT JOIN users u ON u.uid = p.uid WHERE p.tour_id=? AND (u.uid IS NOT NULL OR p.uid < 0)")
    rows = con().execute(q + (" AND p.active=1" if active else "") + " ORDER BY p.elo DESC, p.wins DESC, p.games DESC, p.uid", (tid,)).fetchall()
    return [dict(zip(PART_COLS, r)) for r in rows]


def humans(ps):
    """Haqiqiy odamlar (sinov botlarisiz) — xabar yuborish uchun."""
    return [p for p in ps if p["uid"] > 0]


def _pick_reps(tid):
    """Ovoz berish yakuni: har rayondan eng ko'p ovoz olgani — vakil, ikkinchisi — zaxira. Vakilli rayonlar sonini qaytaradi."""
    by = {}
    for uid, _, d, _, _, _ in candidates(tid):
        by.setdefault(d, []).append(uid)
    with con():
        for d, uids in by.items():
            for i, uid in enumerate(uids[:2]):
                con().execute("INSERT OR IGNORE INTO tour_part(tour_id, district, uid, reserve) VALUES(?,?,?,?)", (tid, d, uid, i))
    return len(by)


def check_in(t, uid):
    """«Men tayarman». Vakil yoki zaxira bo'lmasa False."""
    if not t or t["state"] != "lock":
        return False
    with con():
        return con().execute("UPDATE tour_part SET checked=1 WHERE tour_id=? AND uid=?", (t["id"], uid)).rowcount == 1


def _lineup(tid):
    """Start oldidan: vakil tayyor bo'lsa — u, bo'lmasa tayyor zaxira o'ynaydi. O'ynaydigan rayonlar sonini qaytaradi."""
    by = {}
    for p in parts(tid):
        by.setdefault(p["district"], []).append(p)
    n = 0
    with con():
        for ps in by.values():
            ps.sort(key=lambda p: p["reserve"])
            who = next((p for p in ps if p["checked"]), None)
            if who:
                con().execute("UPDATE tour_part SET active=1 WHERE tour_id=? AND uid=?", (tid, who["uid"]))
                n += 1
    return n


def min_districts(t):
    return 2 if t["test"] else MIN_DISTRICTS


# ---------------------------------------------------------------- jadval: tick
def tick(now=None, auto=True):
    """Vaqt bo'yicha o'tishlar. Hodisalar ro'yxatini qaytaradi: [(tur, turnir)] — 'nom', 'vote', 'lock', 'skip', 'start', 'round', 'finish'.
    auto — oyning turnirini o'zi ochadi (sinovlarda o'chiriladi). 'round' va 'finish' ni server bajaradi (round_begin / finish)."""
    now = int(now or time.time())
    out = []
    t = current()
    if t is not None and t["kind"] == "open":                # ariza paytidagi sinov turniri bilan — ikkalasi ham
        return [ev for x in lives() if x["kind"] == "open" for ev in _tick_open(x, now)]
    if t is None and auto:
        month, t_nom, t_vote, t_lock, t_start, t_end = schedule(now)
        if t_nom <= now < t_lock and create(month, t_nom, t_vote, t_lock, t_start, t_end):
            t = current()
            out.append(("nom", t))
    if t is None:
        return out
    tid = t["id"]
    if t["state"] == "nom" and now >= t["t_vote"] and _move(tid, "nom", "vote"):
        t = get(tid)
        out.append(("vote", t))
    if t["state"] == "vote" and now >= t["t_lock"]:
        n = _pick_reps(tid)
        if n < min_districts(t):
            if _move(tid, "vote", "skip"):
                out.append(("skip", get(tid)))
            return out
        if _move(tid, "vote", "lock"):
            t = get(tid)
            out.append(("lock", t))
    if t["state"] == "lock" and now >= t["t_start"]:
        n = _lineup(tid)
        if n < min_districts(t) or n < TABLE_MIN:
            if _move(tid, "lock", "skip"):
                out.append(("skip", get(tid)))
            return out
        if _move(tid, "lock", "run", next_at=now):
            t = get(tid)
            out.append(("start", t))
    if t["state"] == "run" and not t["live"] and now >= t["next_at"]:
        cut = t["t_end"] - min(LAST_ROUND, (t["t_end"] - t["t_start"]) // 5)     # shundan keyin yangi raund boshlanmaydi (qisqa sinov turnirida — beshdan biri)
        if now < cut and len(parts(tid, active=True)) >= TABLE_MIN:
            out.append(("round", t))
        else:
            out.append(("finish", t))
    return out


def recover():
    """Server qayta ishga tushdi: uzilgan raund hisoblanmaydi (stollar yo'q) — navbatdagi raund tick() da boshlanadi."""
    t = current()
    if t and t["state"] == "run" and t["live"]:
        with con():
            con().execute("DELETE FROM tour_game WHERE tour_id=? AND round=? AND done=0", (t["id"], t["round"]))
            con().execute("UPDATE tour SET live=0, next_at=? WHERE id=?", (int(time.time()) + 20, t["id"]))
        return True
    return False


# ---------------------------------------------------------------- raundlar
def seating(uids, rnd=random):
    """O'yinchilarni aralashtirib stollarga bo'ladi: 9 tagacha — bitta stol, ko'p bo'lsa — teng ikki stol (17 → 9 + 8)."""
    uids = list(uids)
    rnd.shuffle(uids)
    if len(uids) <= TABLE_MAX:
        return [uids]
    k = -(-len(uids) // TABLE_MAX)
    size = -(-len(uids) // k)
    return [uids[i:i + size] for i in range(0, len(uids), size)]


def round_begin(tid, codes_for):
    """Yangi raundni ochadi (faqat bir marta): codes_for(stollar) → har stolga kod. [(kod, [uid…])] yoki None."""
    with con():
        if con().execute("UPDATE tour SET round = round + 1, live = 1 WHERE id=? AND state='run' AND live=0", (tid,)).rowcount != 1:
            return None
    t = get(tid)
    tables = seating_open(ready(tid), t["round"], lo=table_min(t)) if t["kind"] == "open" else seating([p["uid"] for p in parts(tid, active=True)])
    codes = codes_for(tables)
    with con():
        for code in codes:
            con().execute("INSERT OR IGNORE INTO tour_game(tour_id, round, code) VALUES(?,?,?)", (tid, t["round"], code))
    return list(zip(codes, tables))


def game_done(tid, code, players, winner, now=None):
    """Turnir stolidagi o'yin tugadi. players: [{'uid', 'role0', 'quit', 'track'}]. Turnir Elo'sini yangilaydi.
    Natija: ({uid: o'zgarish}, raund tugadimi). winner None/'draw' — o'zgarishsiz."""
    t = get(tid)
    if not t:
        return {}, False
    g = con().execute("SELECT done FROM tour_game WHERE tour_id=? AND round=? AND code=?", (tid, t["round"], code)).fetchone()
    if not g or g[0]:
        return {}, False
    cur = {p["uid"]: p for p in parts(tid)}
    rows = [{"uid": p["uid"], "side": elo.side_of(p["role0"]), "elo": cur.get(p["uid"], {}).get("elo", elo.START), "n": 99,
             "rated": p["uid"] in cur, "quit": p.get("quit"), "track": p.get("track")} for p in players]
    is_open = t["kind"] == "open"
    if winner not in elo.SIDES:
        res = {}
    elif is_open:                                           # ochiq turnir: kalibrovkada K kattaroq, shaxsiy hissa hisobga olinadi
        ks = {r["uid"]: K_CAL if cur.get(r["uid"], {}).get("games", 0) < CAL_GAMES else K for r in rows}
        res = elo.elo_deltas(rows, winner, len(rows), k=ks, apply_f=True, f_span=F_SPAN, f_step=F_STEP)
    else:
        res = elo.elo_deltas(rows, winner, len(rows), k=K)
    won = {r["uid"] for r in rows if r["side"] == winner and not r["quit"]}
    with con():
        for uid, r in res.items():
            con().execute("UPDATE tour_part SET elo = elo + ?, games = games + 1, wins = wins + ?, last_d = ? WHERE tour_id=? AND uid=?",
                          (r["d"], int(uid in won), r["d"], tid, uid))
        for r in rows if is_open and res else ():           # nominatsiyalar uchun yig'indilar; tashlab ketgan keyingi raundga o'zi qo'shilmaydi
            tr, civ = r["track"] or {}, r["side"] == "civ"
            con().execute("UPDATE tour_part SET v_ok = v_ok + ?, v_bad = v_bad + ?, save = save + ?, find = find + ?, first = first + ?, found = found + ?, "
                          "mwin = mwin + ?, quits = quits + ?, checked = CASE WHEN ? THEN 0 ELSE checked END WHERE tour_id=? AND uid=?",
                          (tr.get("v_ok", 0), tr.get("v_bad", 0), tr.get("save", 0), tr.get("find", 0), tr.get("first", 0), tr.get("v_ok", 0) if civ else 0,
                           int(r["side"] == "mafia" and r["uid"] in won), int(bool(r["quit"])), int(bool(r["quit"])), tid, r["uid"]))
        con().execute("UPDATE tour_game SET done=1, winner=? WHERE tour_id=? AND round=? AND code=?", (winner, tid, t["round"], code))
        left = con().execute("SELECT COUNT(*) FROM tour_game WHERE tour_id=? AND round=? AND done=0", (tid, t["round"])).fetchone()[0]
        if not left:
            con().execute("UPDATE tour SET live=0, next_at=? WHERE id=?", (int((now or time.time()) + (OPEN_GAP if is_open else ROUND_GAP)), tid))
    return {uid: r["d"] for uid, r in res.items()}, not left


def live_games(tid):
    t = get(tid)
    return [r[0] for r in con().execute("SELECT code FROM tour_game WHERE tour_id=? AND round=? AND done=0", (tid, t["round"]))] if t and t["live"] else []


def finish(tid):
    """Yakun (bir marta): o'rinlar, medallar, sovrinlar. Natija: [{place, district, uid, name, elo, games, gems}] yoki None."""
    t = get(tid)
    if t and t["kind"] == "open":
        return finish_open(tid)
    if not t or not _move(tid, "run", "done", live=0):
        return None
    table = [p for p in parts(tid, active=True)]
    out, now = [], int(time.time())
    with con():
        for i, p in enumerate(table, 1):
            gems = (PRIZE.get(i, 0) + PART_GEMS) if p["games"] else 0
            if i <= 3 and p["games"]:
                con().execute("INSERT INTO medals(tour_id, district, uid, place, ts) VALUES(?,?,?,?,?)", (tid, p["district"], p["uid"], i, now))
            out.append({"place": i, "district": p["district"], "uid": p["uid"], "name": p["name"], "elo": p["elo"], "games": p["games"], "gems": gems})
    if out and out[0]["games"]:                             # chempionga: toj va nur (sotilmaydi — faqat turnir g'olibida bo'ladi)
        for item in ("hat:champion", "aura:champion"):
            db.grant_cos(out[0]["uid"], item)
    for r in out:
        if r["gems"]:
            db.add_gems(r["uid"], r["gems"])
            db.add_grant(r["uid"], "gems", r["gems"], f"turnir {t['month']}: {r['place']}-orın")
    fans = []
    if out and out[0]["games"]:
        fans = [r[0] for r in con().execute("SELECT uid FROM tour_vote WHERE tour_id=? AND district=? AND uid != ?", (tid, out[0]["district"], out[0]["uid"]))]
        for uid in fans:
            db.add_gems(uid, FAN_GEMS)
            db.add_coins(uid, FAN_COINS)
    return {"table": out, "fans": fans}


# ---------------------------------------------------------------- ko'rinish
def champion_district():
    """Oxirgi (sinov bo'lmagan) turnir g'olibi rayoni — keyingi turnirgacha stoli oltin rangda; yo'q bo'lsa 0."""
    r = con().execute("SELECT m.district FROM medals m JOIN tour t ON t.id = m.tour_id WHERE m.place = 1 AND t.test = 0 ORDER BY m.id DESC LIMIT 1").fetchone()
    return r[0] if r else 0


def medals(district=None):
    """Medallar jadvali: {rayon: [oltin, kumush, bronza]}; district berilsa — faqat shu rayonniki."""
    out = {}
    for d, place, n in con().execute("SELECT district, place, COUNT(*) FROM medals GROUP BY district, place"):
        out.setdefault(d, [0, 0, 0])[place - 1] = n
    return out.get(district, [0, 0, 0]) if district else out


def medals_of(uid):
    return [r[0] for r in con().execute("SELECT place FROM medals WHERE uid=? ORDER BY id DESC", (uid,))]


def shown(now=None):
    """Ilovada ko'rsatiladigan turnir: davom etayotgani yoki oxirgisi. Haqiqiy turnirning ariza paytida o'tkazilgan sinov endigina tugagan
    bo'lsa (1 soat ichida) — sinov natijasi ko'rinib turadi."""
    now = int(now or time.time())
    t, lt = current(), last()
    if lt and lt["test"] and lt["kind"] == "open" and lt["state"] == "done" and t and t["id"] != lt["id"] and t["state"] == "reg" \
            and now - (lt["t_end"] or 0) < 3600 and not (t["t_start"] and t["t_start"] - now < 3600):
        return lt
    return t or lt


def view(u, pro, now=None, full=False):
    """Ilovadagi «Turnir» oynasi uchun holat (o'yinchining o'ziga qarab). full — bot egasi: ochiq turnir natijalari yashirin paytda ham ko'rinadi."""
    now = int(now or time.time())
    t = shown(now)
    if t and t["kind"] == "open" and not (t["state"] in ("done", "skip") and (now - t["t_end"] > 7 * 86400 or t["test"] and t["state"] == "skip")):
        return view_open(t, u, now, full)
    month, t_nom, t_vote, t_lock, t_start, t_end = schedule(now)
    md = medals()
    base = {"t": "tour", "state": "none", "next": max(0, (t_nom if now < t_nom else t_start) - now), "next_nom": now < t_nom,
            "start": t_start, "medals": sorted(([d, *m] for d, m in md.items()), key=lambda r: (-r[1], -r[2], -r[3]))[:17],
            "min": MIN_DISTRICTS, "nom_games": NOM_GAMES, "vote_games": VOTE_GAMES}
    if not t or (t["state"] in ("done", "skip") and now - t["t_end"] > 7 * 86400 and not t["test"]) or (t["state"] == "skip" and t["test"]):
        return base
    tid, d, uid = t["id"], (u or {}).get("district") or 0, (u or {}).get("uid") or 0
    nxt = {"nom": t["t_vote"], "vote": t["t_lock"], "lock": t["t_start"], "run": t["t_end"]}.get(t["state"], 0)
    v = dict(base, state=t["state"], test=bool(t["test"]), left=max(0, nxt - now), round=t["round"], district=d if d in regions.DISTRICTS else 0,
             min=min_districts(t))
    if t["state"] in ("nom", "vote"):
        cs = candidates(tid, d) if d in regions.DISTRICTS else []
        v["cands"] = [{"id": c[0], "name": c[1] or str(c[0]), "votes": c[3]} for c in cs]
        v["mine"] = any(c[0] == uid for c in cs)
        v["can_nom"] = can_nominate(t, u, pro) if t["state"] == "nom" else "tour_closed"
        v["can_vote"] = can_vote(t, u) if t["state"] == "vote" else "tour_closed"
        v["voted"] = voted(tid, uid)
        v["districts"] = len({c[2] for c in candidates(tid)})
    else:
        ps = parts(tid)
        act = [p for p in ps if p["active"]] if t["state"] in ("run", "done") else [p for p in ps if not p["reserve"]]
        v["table"] = [{"id": p["uid"], "name": p["name"] or str(p["uid"]), "district": p["district"], "elo": p["elo"], "games": p["games"],
                       "wins": p["wins"], "checked": bool(p["checked"])} for p in act]
        me = next((p for p in ps if p["uid"] == uid), None)
        v["me"] = {"reserve": bool(me["reserve"]), "checked": bool(me["checked"]), "active": bool(me["active"])} if me else None
        v["live"] = live_games(tid) if t["state"] == "run" else []
        v["next_round"] = max(0, t["next_at"] - now) if t["state"] == "run" and not t["live"] else 0
    return v


# ================================================================ ochiq (yakka) turnir
BOT_NAMES = ("Aybek", "Gúlnara", "Azamat", "Ayzada", "Dáwlet", "Sárbinaz", "Berdaq", "Ayjamal", "Erjan", "Nazlı", "Ruslan", "Zamira",
             "Baxıt", "Aysulıw", "Marat", "Gúljan", "Timur", "Aruwxan", "Sanjar", "Dilnaz", "Qayrat", "Mádina", "Ilyas", "Jansaya")


def bot_uid(tid, i):
    """Sinov botining turnirdagi doimiy uid'i (manfiy; oddiy stol botlari -1, -2, … bilan to'qnashmaydi)."""
    return -(9_000_000 + tid * 100 + i)


def open_create(need=None, test=False, now=None, bots=0, lockall=False):
    """Ochiq turnirga ariza qabulini ochadi (bot egasi). Davom etayotgan turnir bo'lsa — None (faqat sinov turnirini haqiqiy turnirning
    ariza bosqichida ham ochish mumkin — odamlar bilan mashq uchun). Sana keyin qo'yiladi (set_date).
    Sinovda: bots — shuncha bot ishtirokchi (har raundda stollarni to'ldiradi, ochkosi ham hisoblanadi; bitta odam bilan ham sinab ko'rish
    uchun); lockall — sinov paytida ham oddiy o'yinlar yopiladi (haqiqiy turnirda doim yopiladi)."""
    cur = current()
    if cur and not (test and cur["kind"] == "open" and cur["state"] == "reg" and not cur["test"]):
        return None
    now, bots = int(now or time.time()), max(0, min(60, int(bots or 0))) if test else 0
    with con():
        cur = con().execute("INSERT OR IGNORE INTO tour(month, state, t_nom, t_vote, t_lock, t_start, t_end, test, kind, need, bots, lockall) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (("sinov-ashiq-" if test else "ashiq-") + f"{now}-{time.time_ns() % 1000000}", "reg", now, 0, 0, 0, 0, int(bool(test)), "open",
                             int(need or OPEN_NEED), bots, int(bool(lockall and test))))
        if cur.rowcount != 1:
            return None
        tid = cur.lastrowid
        for i in range(bots):
            con().execute("INSERT INTO tour_part(tour_id, district, uid, active, checked, ts, name) VALUES(?,0,?,1,1,?,?)",
                          (tid, bot_uid(tid, i), now, "🤖 " + BOT_NAMES[i % len(BOT_NAMES)] + (f" {i // len(BOT_NAMES) + 1}" if i >= len(BOT_NAMES) else "")))
        return tid


def suggest_date(now=None, gap_days=3):
    """Taklif qilinadigan sana: kamida gap_days kundan keyingi eng yaqin shanba, 18:00 (Toshkent) — UTC soniya."""
    d = datetime.datetime.utcfromtimestamp((now or time.time()) + TZ).date() + datetime.timedelta(days=gap_days)
    while d.weekday() != 5:
        d += datetime.timedelta(days=1)
    return int(datetime.datetime(d.year, d.month, d.day, tzinfo=datetime.timezone.utc).timestamp()) - TZ + OPEN_HOUR0 * 3600


def set_date(tid, t_start, hours=None, now=None):
    """Turnir vaqtini qo'yadi yoki o'zgartiradi (faqat ariza bosqichida, kelajakdagi vaqt). Eslatmalar qaytadan yuboriladi."""
    t, now = get(tid), int(now or time.time())
    t_start = int(t_start)
    if not t or t["kind"] != "open" or t["state"] != "reg" or t_start <= now:
        return False
    span = int((hours or OPEN_HOURS) * 3600)
    with con():
        con().execute("UPDATE tour SET t_start=?, t_end=?, t_lock=?, rem = rem & 1 WHERE id=?", (t_start, t_start + span, t_start - min(OPEN_CHECKIN, span // 4), tid))
    return True


def _bit(tid, bit):
    """Bir martalik belgi (eslatma yuborildi, «to'ldi» xabari ketdi): hali qo'yilmagan bo'lsa qo'yadi va True qaytaradi."""
    with con():
        return con().execute("UPDATE tour SET rem = rem | ? WHERE id=? AND rem & ? = 0", (bit, tid, bit)).rowcount == 1


def video_state(uid):
    """{'pos': ko'rilgan joy (s), 'done': to'liq ko'rildi, 'quiz': savollardan o'tdi}."""
    r = con().execute("SELECT pos, done, quiz FROM tour_video WHERE uid=?", (uid,)).fetchone()
    return {"pos": round(r[0], 1), "done": bool(r[1]), "quiz": bool(r[2])} if r else {"pos": 0, "done": False, "quiz": False}


def video_ping(uid, pos, now=None):
    """Mijoz videoni ko'rayotganda bir necha soniyada bir marta ko'rilgan joyni yuboradi. Oldinga sakrab bo'lmaydi: qabul qilinadigan
    eng katta joy — avvalgisi + o'tgan haqiqiy vaqt (ozgina zaxira bilan). Oxiriga yetsa — «ko'rildi». Yangi holatni qaytaradi."""
    now = now or time.time()
    try:
        pos = float(pos)
    except (TypeError, ValueError):
        pos = 0.0
    with con():
        r = con().execute("SELECT pos, ts, done FROM tour_video WHERE uid=?", (uid,)).fetchone()
        if not r:
            con().execute("INSERT INTO tour_video(uid, pos, ts) VALUES(?, 0, ?)", (uid, now))
        else:
            new = max(r[0], min(pos, r[0] + max(0.0, now - r[1]) * 1.15 + 2.0, VIDEO_LEN))
            done = r[2] or (int(now) if new >= VIDEO_LEN - 4 else 0)
            con().execute("UPDATE tour_video SET pos=?, ts=?, done=? WHERE uid=?", (new, now, done, uid))
    return video_state(uid)


def quiz_check(uid, answers, now=None):
    """Videodan keyingi savollar. Natija: [] — hammasi to'g'ri (belgilab qo'yiladi); aks holda xato savollar raqamlari; None — video hali ko'rilmagan."""
    if not video_state(uid)["done"]:
        return None
    a = list(answers) if isinstance(answers, (list, tuple)) else []
    bad = [i for i, ok in enumerate(QUIZ_OK) if i >= len(a) or a[i] != ok]
    if not bad:
        with con():
            con().execute("UPDATE tour_video SET quiz=? WHERE uid=? AND quiz=0", (int(now or time.time()), uid))
    return bad


def can_register(t, u, now=None):
    """'' — ariza bera oladi; aks holda sabab kaliti."""
    now = int(now or time.time())
    if not t or t["kind"] != "open" or not (t["state"] == "reg" or (t["state"] == "run" and now < t["t_start"] + min(OPEN_LATE, (t["t_end"] - t["t_start"]) // 3))):
        return "tour_closed"
    if not u:
        return "tour_closed"
    v = video_state(u["uid"])
    if t["test"] and t["bots"]:                              # botlar bilan sinov — video va savolsiz (egasi o'zi tez sinab ko'rishi uchun)
        return ""
    if not v["done"]:
        return "tour_need_video"
    if not v["quiz"]:
        return "tour_need_quiz"
    if OPEN_MIN_GAMES and not t["test"] and (u.get("rated") or 0) < OPEN_MIN_GAMES:
        return "tour_need_games_o"
    return ""


def register(t, u, now=None):
    """Ariza. Natija: (sabab yoki '', ariza soni, hozirgina OPEN_NEED ga yetdimi)."""
    why = can_register(t, u, now)
    if why:
        return why, 0, False
    with con():
        con().execute("INSERT OR IGNORE INTO tour_part(tour_id, district, uid, active, ts) VALUES(?,?,?,1,?)",
                      (t["id"], u.get("district") or 0, u["uid"], int(now or time.time())))
        n = con().execute("SELECT COUNT(*) FROM tour_part WHERE tour_id=?", (t["id"],)).fetchone()[0]
    return "", n, n >= t["need"] and _bit(t["id"], 1)


def unregister(t, uid):
    """Arizani qaytarib olish — faqat turnir boshlanguncha."""
    if not t or t["kind"] != "open" or t["state"] != "reg":
        return False
    with con():
        return con().execute("DELETE FROM tour_part WHERE tour_id=? AND uid=?", (t["id"], uid)).rowcount == 1


def set_ready(t, uid, on=True, now=None):
    """«Men tayarman» / «Dem alaman»: keyingi raundga o'tqazilsinmi. Tayyorlik boshlanishidan OPEN_CHECKIN oldin ochiladi."""
    now = int(now or time.time())
    if not t or t["kind"] != "open" or t["state"] not in ("reg", "run") or not t["t_start"] or now < t["t_lock"]:
        return False
    with con():
        return con().execute("UPDATE tour_part SET checked=? WHERE tour_id=? AND uid=?", (int(bool(on)), t["id"], uid)).rowcount == 1


def ready(tid):
    """Keyingi raundga o'tqaziladiganlar: «tayarman» bosgan, hozir ilovada va boshqa stolda tirik o'ynamayotganlar — [{uid, elo, games, …}].
    Oddiy stolda o'ynab turgan odam o'yinidan sug'urib olinmaydi: o'yini tugagach keyingi raundga o'tadi (held — u yerda yangi o'yinga o'tirmaydi)."""
    return [p for p in parts(tid) if p["checked"] and (p["uid"] < 0 or ONLINE(p["uid"]) and not BUSY(p["uid"]))]


def can_round(t, ps):
    """Raund (yoki start) uchun yetarlimi: stolga yetarli o'yinchi va kamida bitta tirik odam (sinov botlari o'zi o'ynamasin)."""
    return len(ps) >= table_min(t) and any(p["uid"] > 0 for p in ps)


def table_min(t):
    return TABLE_MIN if t["test"] else OPEN_TABLE_MIN


def held(now=None):
    """Turnir raundini kutayotganlar (uid to'plami): «tayarman» bosgan ishtirokchilar boshlanishiga HOLD_BEFORE qolgandan oxirgi raund
    boshlanishi mumkin bo'lgan vaqtgacha oddiy stolda yangi o'yinga o'tqazilmaydi (tomosha qiladi) — raund boshlanganda bo'sh bo'lsin."""
    now, out = int(now or time.time()), set()
    for t in lives():
        if t["kind"] != "open" or not t["t_start"]:
            continue
        cut = t["t_end"] - min(OPEN_LAST_ROUND, (t["t_end"] - t["t_start"]) // 5)
        if (t["state"] == "reg" and now >= t["t_start"] - HOLD_BEFORE) or (t["state"] == "run" and now < cut):
            out |= {r[0] for r in con().execute("SELECT uid FROM tour_part WHERE tour_id=? AND checked=1", (t["id"],))}
    return out


LOCK_BEFORE = 5 * 60                                               # turnir boshlanishiga shuncha qolganda oddiy stollarda yangi o'yin boshlanmaydi


def locked(now=None):
    """Oddiy o'yinlar yopiqmi (Nauka 30.11.2026: «turnir vaqtida boshqa o'yinchilar o'ynay olmasin — turnirni tomosha qilsin»): ochiq turnir
    boshlanishiga LOCK_BEFORE qolgandan yakunigacha (sinov turnirida — faqat lockall bilan). Ketayotgan o'yin oxirigacha o'ynaladi.
    Yopib turgan turnir yoki None."""
    now = int(now or time.time())
    for t in lives():
        if t["kind"] == "open" and t["t_start"] and (not t["test"] or t["lockall"]) and \
                (t["state"] == "run" or (t["state"] == "reg" and now >= t["t_start"] - LOCK_BEFORE)):
            return t
    return None


def seating_open(ps, rnd_no, rnd=random, lo=OPEN_TABLE_MIN):
    """Ochiq turnir stollari: ko'pi bilan OPEN_TABLE_MAX kishidan, teng bo'lingan, har stolda kamida lo (faqat 11 kishi — bitta stolda 11,
    aks holda 6+5 bo'lardi). Dastlabki CAL_GAMES raundda — tasodifiy;
    keyin kuchi bo'yicha (ochkosi yaqinlar bir stolga; bir xil odamlar qotib qolmasligi uchun ozgina aralashtiriladi). [[uid…]]"""
    ps = list(ps)
    if not ps:
        return []
    if rnd_no <= CAL_GAMES:
        rnd.shuffle(ps)
    else:
        ps.sort(key=lambda p: -(p["elo"] + rnd.uniform(-35, 35)))
    k = max(1, min(-(-len(ps) // OPEN_TABLE_MAX), len(ps) // max(1, lo)))
    each, extra, out, i = len(ps) // k, len(ps) % k, [], 0
    for j in range(k):
        size = each + (1 if j < extra else 0)
        out.append([p["uid"] for p in ps[i:i + size]])
        i += size
    return out


def _tick_open(t, now):
    out, tid = [], t["id"]
    if t["state"] == "reg" and t["t_start"]:
        due = [(bit, name) for bit, before, name in ((2, 86400, "day"), (4, 3600, "hour"), (8, 600, "soon")) if t["t_start"] - before <= now < t["t_start"]]
        fresh = [name for bit, name in due if _bit(tid, bit)]
        if fresh:                                           # bir nechtasi birdan to'g'ri kelsa (sana kech qo'yilgan) — faqat eng yaqini yuboriladi
            out.append(("remind_" + fresh[-1], get(tid)))
        if now >= t["t_start"]:
            if can_round(t, ready(tid)):
                if _move(tid, "reg", "run", next_at=now):
                    out.append(("start", get(tid)))
            elif now >= t["t_start"] + min(OPEN_WAIT, (t["t_end"] - t["t_start"]) // 3) and _move(tid, "reg", "skip"):
                out.append(("skip", get(tid)))
    elif t["state"] == "run" and not t["live"] and now >= t["next_at"]:
        cut = t["t_end"] - min(OPEN_LAST_ROUND, (t["t_end"] - t["t_start"]) // 5)
        if now >= t["t_end"]:
            out.append(("finish", t))                       # natijalar aynan yakun vaqtida e'lon qilinadi
        elif now < cut and can_round(t, ready(tid)):
            out.append(("round", t))
    return out


def _rank(tid, need):
    """Yakuniy tartib: kamida `need` o'yin o'ynaganlar — ochko, g'alaba, o'yinlar soni bo'yicha."""
    return [p for p in parts(tid) if p["games"] >= need]


def stats_of(tid):
    """{uid: {v_ok, v_bad, save, find, first, found, mwin, quits}} — nominatsiyalar va tahlil uchun."""
    ks = ("v_ok", "v_bad", "save", "find", "first", "found", "mwin", "quits")
    return {r[0]: dict(zip(ks, r[1:])) for r in con().execute(f"SELECT uid, {', '.join(ks)} FROM tour_part WHERE tour_id=?", (tid,))}


def finish_open(tid):
    """Ochiq turnir yakuni (bir marta): o'rinlar, medallar, sovrinlar, nominatsiyalar, do'st chaqirganlarga mukofot.
    Sinov turnirida hech narsa berilmaydi (faqat natija ko'rsatiladi). Natija:
    {'table': [{place, uid, name, district, elo, games, wins, prime, gems, coins}], 'noms': {tur: uid}, 'refs': [(uid, do'stlar soni, olmos, kun)], 'fans': []}."""
    t = get(tid)
    if not t or not _move(tid, "run", "done", live=0):
        return None
    need = 1 if t["test"] else RANK_GAMES
    ranked, st, now, give = _rank(tid, need), stats_of(tid), int(time.time()), not t["test"]
    out, prize = [], {}                                     # prize: {uid: [Prime kuni, olmos, tanga]}
    for i, p in enumerate(ranked, 1):
        d, g = OPEN_PRIZE.get(i) or (OPEN_TOP10 if i <= 10 else (0, 0))
        prize[p["uid"]] = [d + OPEN_PART[0], g + OPEN_PART[1], OPEN_PART[2]]
        out.append({"place": i, "uid": p["uid"], "name": p["name"], "district": p["district"], "elo": p["elo"], "games": p["games"], "wins": p["wins"]})
    noms = {}
    for key, col in (("found", "found"), ("mafia", "mwin"), ("doc", "save")):
        best = max(ranked, key=lambda p: (st[p["uid"]][col], p["elo"]), default=None)
        if best and st[best["uid"]][col] > 0:
            noms[key] = best["uid"]
            prize.setdefault(best["uid"], [0, 0, 0])[1] += NOM_GEMS
    played = {p["uid"] for p in parts(tid) if p["games"] >= (1 if t["test"] else REF_NEED)}
    inv = {}
    for uid in played:                                      # do'st chaqirganlar: chaqirilgan do'st turnirda yetarlicha o'ynagan bo'lsa
        ref = (db.get_user(uid) or {}).get("ref") or 0
        if ref and ref != uid and db.get_user(ref):
            inv[ref] = inv.get(ref, 0) + 1
    refs = []
    for i, (ref, n) in enumerate(sorted(inv.items(), key=lambda kv: (-kv[1], kv[0]))):
        g, d = REF_BONUS[0] * n + (REF_TOP[i] if i < len(REF_TOP) else 0), REF_BONUS[1] * n
        refs.append((ref, n, g, d))
        pz = prize.setdefault(ref, [0, 0, 0])
        pz[0] += d; pz[1] += g
    if give:
        with con():
            for r in out[:3]:
                con().execute("INSERT INTO medals(tour_id, district, uid, place, ts) VALUES(?,?,?,?,?)", (tid, r["district"], r["uid"], r["place"], now))
        if out:                                             # chempionga: toj va nur (sotilmaydi)
            for item in ("hat:champion", "aura:champion"):
                db.grant_cos(out[0]["uid"], item)
        note = f"turnir {t['month']}"
        for uid, (d, g, c) in prize.items():
            if d:
                db.set_pro(uid, d); db.add_grant(uid, "prime", d, note)
            if g:
                db.add_gems(uid, g); db.add_grant(uid, "gems", g, note)
            if c:
                db.add_coins(uid, c)
    for r in out:
        r["prime"], r["gems"], r["coins"] = prize.get(r["uid"], [0, 0, 0])
    return {"table": out, "noms": noms, "refs": refs, "fans": [], "prize": prize if give else {}}


def hidden(t, full=False):
    """Ochiq turnir natijalari hozir yashirinmi: HIDE yoqilgan, turnir hali tugamagan va ko'ruvchi bot egasi emas."""
    return bool(HIDE and t and t["kind"] == "open" and t["state"] in ("reg", "run") and not full)


def view_open(t, u, now=None, full=False):
    """Ilovadagi «Turnir» oynasi — ochiq turnir (o'yinchining o'ziga qarab). Natijalar yashirin bo'lsa (hidden) — jadval, o'rin va
    boshqalarning ochkosi yuborilmaydi; o'yinchi faqat o'z ochkosi, o'yinlari va g'alabalarini ko'radi."""
    now = int(now or time.time())
    tid, uid = t["id"], (u or {}).get("uid") or 0
    ps = parts(tid)
    me = next((p for p in ps if p["uid"] == uid), None)
    need = 1 if t["test"] else RANK_GAMES
    ranked = [p for p in ps if p["games"] >= need]
    rest = [p for p in ps if 0 < p["games"] < need]
    place = next((i for i, p in enumerate(ranked, 1) if p["uid"] == uid), 0)
    row = lambda p: {"id": p["uid"], "name": p["name"] or str(p["uid"]), "district": p["district"], "elo": p["elo"], "games": p["games"], "wins": p["wins"],
                     "d": p["last_d"], "bot": p["uid"] < 0, "ready": bool(p["checked"])}
    v = {"t": "tour", "kind": "open", "bots": t["bots"], "lockall": bool(t["lockall"] or not t["test"]), "state": t["state"], "test": bool(t["test"]), "need": t["need"], "count": len(ps), "now": now,
         "start": t["t_start"], "end": t["t_end"], "checkin": t["t_lock"] if t["t_start"] else 0, "round": t["round"],
         "video": dict(video_state(uid), len=VIDEO_LEN, src=VIDEO_FILE, at=list(QUIZ_AT)), "can_reg": can_register(t, u, now) if not me else "",
         "me": dict(row(me), checked=bool(me["checked"]), place=place) if me else None,
         "table": [row(p) for p in ranked[:50]], "rest": len(rest), "ready": sum(1 for p in ps if p["checked"]),
         "cal_list": [row(p) for p in rest[:30]], "lock_at": t["t_start"] - LOCK_BEFORE if t["t_start"] else 0,
         "live": live_games(tid) if t["state"] == "run" else [],
         "next_round": max(0, t["next_at"] - now) if t["state"] == "run" and not t["live"] else 0,
         "rules": {"rank": need, "cal": CAL_GAMES, "max": OPEN_TABLE_MAX, "min_games": 0 if t["test"] else OPEN_MIN_GAMES},
         "prizes": {"top": [[k, *v2] for k, v2 in sorted(OPEN_PRIZE.items())], "top10": list(OPEN_TOP10), "part": list(OPEN_PART), "nom": NOM_GEMS,
                    "ref": list(REF_BONUS), "ref_need": REF_NEED, "ref_top": list(REF_TOP)}}
    if hidden(t, full):                                  # natijalar yakungacha yashirin: e'lon — t_end da (finish_open)
        v.update(table=[], cal_list=[], rest=0, hide=True, reveal=t["t_end"])
        if v["me"]:
            v["me"]["place"] = 0
    elif full and hidden(t):
        v["hide_admin"] = True                            # bot egasiga eslatma: bu jadvalni o'yinchilar ko'rmaydi
    if t["state"] == "done":
        md = {m[0]: m[1] for m in con().execute("SELECT uid, place FROM medals WHERE tour_id=?", (tid,))}
        for r in v["table"]:
            r["medal"] = md.get(r["id"], 0)
    return v
