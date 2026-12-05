"""SQLite: til sozlamalari, statistika, /keyingi obunalari."""
import os, re, json, time, sqlite3

PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mafia.db"))
_con = None


def con():
    global _con
    if _con is None:
        _con = sqlite3.connect(PATH)
        _con.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS langs(id INTEGER PRIMARY KEY, lang TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS games(id INTEGER PRIMARY KEY, chat_id INT, ts INT, winner TEXT, n INT, days INT);
            CREATE TABLE IF NOT EXISTS parts(game_id INT, uid INT, name TEXT, role TEXT, won INT, survived INT);
            CREATE INDEX IF NOT EXISTS parts_uid ON parts(uid);
            CREATE TABLE IF NOT EXISTS subs(chat_id INT, uid INT, PRIMARY KEY(chat_id, uid));
            CREATE TABLE IF NOT EXISTS wallet(uid INTEGER PRIMARY KEY, coins INT NOT NULL DEFAULT 0, last_bonus TEXT);
            CREATE TABLE IF NOT EXISTS items(uid INT, item TEXT, qty INT NOT NULL, PRIMARY KEY(uid, item));
            CREATE TABLE IF NOT EXISTS looks(uid INTEGER PRIMARY KEY, look TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS cos(uid INT, item TEXT, ts INT, PRIMARY KEY(uid, item));
            CREATE TABLE IF NOT EXISTS pay(charge_id TEXT PRIMARY KEY, uid INT, stars INT, coins INT, ts INT, refunded INT NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS users(uid INTEGER PRIMARY KEY, name TEXT, rating INT NOT NULL DEFAULT 500, xp INT NOT NULL DEFAULT 0,
                week TEXT, wpts INT NOT NULL DEFAULT 0, streak INT NOT NULL DEFAULT 0, last_day TEXT, pro_until INT NOT NULL DEFAULT 0,
                ref INT, ref_games INT NOT NULL DEFAULT 0, ref_done INT NOT NULL DEFAULT 0, chests INT NOT NULL DEFAULT 0,
                rated INT NOT NULL DEFAULT 0, created INT);
            CREATE TABLE IF NOT EXISTS friends(uid INT, fid INT, ok INT NOT NULL DEFAULT 0, ts INT, PRIMARY KEY(uid, fid));
            CREATE TABLE IF NOT EXISTS quests(uid INT, day TEXT, q TEXT, prog INT NOT NULL DEFAULT 0, paid INT NOT NULL DEFAULT 0, PRIMARY KEY(uid, day, q));
            CREATE TABLE IF NOT EXISTS promo(uid INTEGER PRIMARY KEY, bio_on INT NOT NULL DEFAULT 0, bio_day TEXT, bio_streak INT NOT NULL DEFAULT 0,
                bio_best INT NOT NULL DEFAULT 0, bio_miss INT NOT NULL DEFAULT 0, story_n INT NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS users_rating ON users(rating DESC);
            CREATE TABLE IF NOT EXISTS bans(uid INTEGER PRIMARY KEY, ts INT, reason TEXT);
            CREATE TABLE IF NOT EXISTS survey(uid INT, sid TEXT, q TEXT, a TEXT, ts INT, PRIMARY KEY(uid, sid, q));
            CREATE TABLE IF NOT EXISTS groups(chat_id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, code0 TEXT, title TEXT NOT NULL DEFAULT '',
                district INT, official INT NOT NULL DEFAULT 0, invite TEXT, pin_id INT, active INT NOT NULL DEFAULT 1,
                note_t INT NOT NULL DEFAULT 0, note_id INT, ts INT);
            CREATE UNIQUE INDEX IF NOT EXISTS groups_official ON groups(district) WHERE official=1;
            CREATE TABLE IF NOT EXISTS group_members(code TEXT, uid INT, last_ts INT, PRIMARY KEY(code, uid));
            CREATE INDEX IF NOT EXISTS gm_uid ON group_members(uid);
            CREATE TABLE IF NOT EXISTS grants(id INTEGER PRIMARY KEY, ts INT, uid INT, kind TEXT, amount INT, note TEXT, paid INT NOT NULL DEFAULT 0,
                stars INT NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS grants_uid ON grants(uid);
            CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, ts INT, who INT, whom INT, why TEXT, lines TEXT, done INT NOT NULL DEFAULT 0);
        """)
        _con.row_factory = None
        # stol yig'ilganda botdan xabar: rozilik va oxirgi xabar vaqti; boshlovchi aytadigan ism (kirill), u olingan ism, manba
        _cols(_con, "users", {"notify": "INT NOT NULL DEFAULT 0", "notify_t": "INT NOT NULL DEFAULT 0",
                              "say_name": "TEXT", "say_raw": "TEXT", "say_src": "TEXT",
                              "district": "INT", "district_ts": "INT NOT NULL DEFAULT 0"})    # o'yinchi tanlagan rayon va tanlangan vaqt
        _cols(_con, "games", {"mode": "TEXT", "size": "INT"})            # stol turi va o'yinchilar soni (botlar bilan) — Elo va balans tahlili uchun
        _cols(_con, "parts", {"role0": "TEXT", "elo0": "INT", "elo_d": "INT", "f": "REAL"})   # boshlang'ich rol, o'yin oldidagi Elo, o'zgarishi, shaxsiy hissa
        _cols(_con, "users", {"elo": "INT NOT NULL DEFAULT 1000", "elo_n": "INT NOT NULL DEFAULT 0", "elo_peak": "INT NOT NULL DEFAULT 1000",
                              "cd_until": "INT NOT NULL DEFAULT 0"})
        _con.execute("CREATE TABLE IF NOT EXISTS priors(size INT, side TEXT, games INT NOT NULL DEFAULT 0, wins INT NOT NULL DEFAULT 0, "
                     "exp REAL NOT NULL DEFAULT 0, PRIMARY KEY(size, side))")
        _cols(_con, "games", {"code": "TEXT"})             # o'yin qaysi stolda o'tgani (rayon stoli guruhga bog'lanmagan bo'lishi mumkin)
        _cols(_con, "groups", {"note_code": "TEXT"})        # botning guruhdagi oxirgi «holat» xabaridagi tugma qaysi stolga olib boradi ('' — tugmasiz)
        _cols(_con, "pay", {"gems": "INT NOT NULL DEFAULT 0", "days": "INT NOT NULL DEFAULT 0", "kind": "TEXT"})   # to'lov nima bergani (qaytarish uchun)
        _cols(_con, "wallet", {"gems": "INT NOT NULL DEFAULT 0"})          # olmos: faqat donat (Stars yoki bot egasi beradi) va turnir sovrini
        # statistika sahifasi (stats.py): rayon/guruh sharti oldida to'xtaganlar (t0 — birinchi marta to'xtagan, t1 — shartni bajargan vaqt),
        # onlayn sonining 5 daqiqalik eng katta qiymatlari, rasmiy guruhlardagi a'zolar soni (kuniga bitta yozuv)
        _con.executescript("""
            CREATE TABLE IF NOT EXISTS gate(uid INT, need TEXT, t0 INT, t1 INT, PRIMARY KEY(uid, need));
            CREATE TABLE IF NOT EXISTS load(ts INTEGER PRIMARY KEY, online INT NOT NULL DEFAULT 0, playing INT NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS gstat(day TEXT, chat_id INT, n INT, PRIMARY KEY(day, chat_id));
            CREATE INDEX IF NOT EXISTS games_ts ON games(ts);
            CREATE INDEX IF NOT EXISTS parts_game ON parts(game_id);
        """)
        # botdagi savol-javob (faq.py): tugmalar javob bera olmagan savollar egasiga boradi; ans_by — owner (Reply) yoki draft (kompyuterdagi
        # agent loyihasi, egasi «✅ Jiberiw» bosgan). 02.12.2026
        _con.execute("CREATE TABLE IF NOT EXISTS support(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INT, ts INT, text TEXT, ans_ts INT, ans_by TEXT)")
        # reklama manbalari: havoladagi belgi (t.me/bot?start=s_<belgi> yoki ?startapp=s_<belgi>). srchit — bosishlar (odam, kun bo'yicha),
        # users.src — yangi o'yinchi birinchi marta qaysi manbadan kelgani (bir marta yoziladi)
        _cols(_con, "users", {"src": "TEXT"})
        # Instagram (02.12.2026): ig_ok — o'yinchi «meni @the_mafiakk da ko'rsatinglar» deganmi (NULL — so'ralmagan, 1 — ha, 0 — yo'q);
        # outclick — ilovadagi tashqi tugmalar (kuniga bir odam bir marta). Obuna uchun sovg'a YO'Q — Meta qoidasi taqiqlaydi
        _cols(_con, "users", {"ig_ok": "INT"})
        _con.execute("CREATE TABLE IF NOT EXISTS outclick(day TEXT, what TEXT, uid INT, PRIMARY KEY(day, what, uid))")
        _con.execute("CREATE TABLE IF NOT EXISTS srchit(src TEXT, uid INT, day TEXT, n INT NOT NULL DEFAULT 1, ts INT, PRIMARY KEY(src, uid, day))")
        # kunlik o'yin vaqti cheklovi (bot egasi alohida o'yinchiga qo'yadi): limits — kuniga necha daqiqa va sababi ('cert' — sertifikatga
        # tayyorgarlik); playtime — o'yinchining stolda o'tkazgan vaqti, kun bo'yicha (faqat cheklov qo'yilganlar uchun yoziladi)
        _con.execute("CREATE TABLE IF NOT EXISTS limits(uid INTEGER PRIMARY KEY, mins INT NOT NULL, why TEXT NOT NULL DEFAULT '', ts INT)")
        _con.execute("CREATE TABLE IF NOT EXISTS playtime(uid INT, day TEXT, secs REAL NOT NULL DEFAULT 0, PRIMARY KEY(uid, day))")
        # guruhdagi a'zo tegi (Bot API 9.5): bot oxirgi marta qo'ygan teg; top — haftalik o'rin (0 — o'rin tegi emas)
        _con.execute("CREATE TABLE IF NOT EXISTS tags(chat_id INT, uid INT, tag TEXT NOT NULL DEFAULT '', top INT NOT NULL DEFAULT 0, ts INT, PRIMARY KEY(chat_id, uid))")
        _cols(_con, "users", {"ref_ts": "INT"})            # chaqirilgan do'st kerakli o'yinlarni o'ynab bo'lgan vaqt (haftalik do'st chaqirish musobaqasi)
        _cols(_con, "bans", {"until": "INT NOT NULL DEFAULT 0"})            # muddatli chetlatish (ovoz tekshiruvidan): 0 — butunlay
        _cols(_con, "promo", {"ck_day": "TEXT", "ck_n": "INT NOT NULL DEFAULT 0", "ck_ok": "INT NOT NULL DEFAULT 0"})
        _cols(_con, "promo", {"story_ts": "INT NOT NULL DEFAULT 0", "story_nt": "INT NOT NULL DEFAULT 0"})   # oxirgi story vaqti; «story o'chdi» xabari vaqti   # bio: bugungi tasodifiy tekshiruvlar (o'tgani / bor chiqqani)
        _cols(_con, "users", {"pm": "INT"})                # bot shu odamga shaxsiy xabar yoza oladimi: 1 — ha, 0 — yo'q, NULL — hali tekshirilmagan
        # mukofotli viktorina: bot yuborgan so'rovnoma (qaysi savol, qaysi guruh) va kim mukofot olgani (bir odam — bir marta)
        _con.execute("CREATE TABLE IF NOT EXISTS quiz_polls(poll_id TEXT PRIMARY KEY, i INT, chat_id INT, ts INT)")
        _con.execute("CREATE TABLE IF NOT EXISTS quiz_wins(poll_id TEXT, uid INT, ts INT, PRIMARY KEY(poll_id, uid))")
        _cols(_con, "users", {"ny_picks": "INT NOT NULL DEFAULT 0"})   # aksiya: bayram kiyimini o'zi tanlab olish huquqi (nechta qoldi)
        # bayram sovg'asi (season.py): kuniga bitta — nima chiqqani ('coins:120' yoki 'acc:bell')
        _con.execute("CREATE TABLE IF NOT EXISTS nygift(uid INT, day TEXT, res TEXT, ts INT, PRIMARY KEY(uid, day))")
        # mektep rejimi (02.12.2026, Nauka: «maktab o'quvchilari /Мактаб yozib ma'lumotini to'ldiradi — 3 oy Prime, 1000 tanga, 100 olmos;
        # dars vaqtida va kechki 20:00 dan keyin o'ynay olmasin»; faqat o'z maktabi). mk_cls — sinflar va kirish kodi (sinf rahbari beradi);
        # mk — o'quvchilar: act — rejimda (0 — egasi chiqargan), months — necha oylik Prime berilgan, gift — tanga va olmos berilganmi
        _con.execute("CREATE TABLE IF NOT EXISTS mk_cls(name TEXT PRIMARY KEY, code TEXT UNIQUE NOT NULL, ts INT)")
        _con.execute("CREATE TABLE IF NOT EXISTS mk(uid INTEGER PRIMARY KEY, cls TEXT NOT NULL, name TEXT NOT NULL, ts INT NOT NULL, "
                     "act INT NOT NULL DEFAULT 1, months INT NOT NULL DEFAULT 0, gift INT NOT NULL DEFAULT 0, out_ts INT)")
        if "donated" in _cols(_con, "users", {"donated": "INT NOT NULL DEFAULT 0", "username": "TEXT"}):   # jami donat (Stars hisobida)
            _con.execute("UPDATE users SET donated = (SELECT COALESCE(SUM(stars), 0) FROM pay WHERE pay.uid = users.uid AND refunded = 0)")
        # kirish jurnali (05.12.2026, Nauka: «bot IP va qurilmani ham saqlasin» — chetlatilgan o'quvchi boshqa akkaunt ochib o'ynagan):
        # o'yinchi qaysi IP va qurilmadan (telefon modeli + Android + Telegram versiyasi, UA'dan) ilovaga ulangani. Bir juftlik — bir qator:
        # birinchi/oxirgi vaqt va necha marta; banned — chetlatilgan paytida ulanmoqchi bo'lgan urinishlar soni. LOGIN_DAYS dan eskisi o'chadi
        _con.execute("CREATE TABLE IF NOT EXISTS logins(uid INT, ip TEXT NOT NULL, dev TEXT NOT NULL, first INT, last INT, "
                     "n INT NOT NULL DEFAULT 1, banned INT NOT NULL DEFAULT 0, PRIMARY KEY(uid, ip, dev))")
        _con.execute("CREATE INDEX IF NOT EXISTS logins_ip ON logins(ip)")
        _con.execute("CREATE INDEX IF NOT EXISTS logins_dev ON logins(dev)")
        _con.execute("DELETE FROM logins WHERE last < ?", (int(time.time()) - LOGIN_DAYS * 86400,))
        _con.commit()
    return _con


def _cols(c, table, cols):
    """Jadvalga yetishmayotgan ustunlarni qo'shadi (ishga tushganda; bor bo'lsa tegmaydi). cols: {ustun: turi}.
    Yangi ustunga indeks kerak bo'lsa — shundan KEYIN alohida yaratiladi (executescript ichida emas: jonli bazada ustun hali yo'q bo'ladi)."""
    have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
    added = []
    for col, decl in cols.items():
        if col not in have:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            added.append(col)
    return added                                            # hozir qo'shilgan ustunlar (bir martalik to'ldirish uchun)


def get_say(uid):
    """(aytiladigan ism, u olingan ko'rinadigan ism, manba: rule | ai | user) yoki None."""
    r = con().execute("SELECT say_name, say_raw, say_src FROM users WHERE uid=?", (uid,)).fetchone()
    return (r[0] or "", r[1] or "", r[2]) if r and r[2] else None


def set_say(uid, name, raw, src):
    with con():
        con().execute("UPDATE users SET say_name=?, say_raw=?, say_src=? WHERE uid=?", (name, raw, src, uid))


def get_lang(chat_id, default):
    r = con().execute("SELECT lang FROM langs WHERE id=?", (chat_id,)).fetchone()
    return r[0] if r else default


def set_lang(chat_id, lang):
    with con():
        con().execute("INSERT OR REPLACE INTO langs(id, lang) VALUES(?,?)", (chat_id, lang))


def save_game(chat_id, winner, days, players, code="", mode="", size=0):
    """players: [(uid, name, role, won, survived)]; code — stol kodi; mode — stol turi; size — o'yinchilar soni (botlar bilan).
    O'yin raqamini qaytaradi."""
    with con():
        cur = con().execute("INSERT INTO games(chat_id, ts, winner, n, days, code, mode, size) VALUES(?,?,?,?,?,?,?,?)",
                            (chat_id, int(time.time()), winner, len(players), days, code or None, mode or None, size or len(players)))
        con().executemany("INSERT INTO parts(game_id, uid, name, role, won, survived) VALUES(?,?,?,?,?,?)",
                          [(cur.lastrowid, *p) for p in players])
        return cur.lastrowid


def elo_of(ids):
    """{uid: (Elo, Elo-o'yinlari soni)} — bazada yo'qlar tushib qoladi."""
    ids = list(ids)
    if not ids:
        return {}
    return {r[0]: (r[1], r[2]) for r in con().execute(f"SELECT uid, elo, elo_n FROM users WHERE uid IN ({','.join('?' * len(ids))})", ids)}


def priors_of(size):
    """Shu hajmdagi stolda tomonlarning natijalari: {tomon: (o'yinlar, g'alabalar, kutilgan g'alabalar yig'indisi)}."""
    return {r[0]: (r[1], r[2], r[3]) for r in con().execute("SELECT side, games, wins, exp FROM priors WHERE size=?", (size,))}


def apply_elo(game_id, rows, size, sides, winner):
    """O'yin Elo natijasini bitta tranzaksiyada yozadi. rows: [(uid, boshlang'ich rol, oldingi Elo, o'zgarish, hissa)];
    sides — {o'yinda bo'lgan tomon: kutilgan g'alaba ehtimoli} (shu hajmdagi g'alaba ulushi shundan tuzatib boriladi)."""
    with con():
        for uid, role0, elo0, d, f in rows:
            con().execute("UPDATE parts SET role0=?, elo0=?, elo_d=?, f=? WHERE game_id=? AND uid=?", (role0, elo0, d, f, game_id, uid))
            con().execute("UPDATE users SET elo = MAX(100, elo + ?), elo_n = elo_n + 1, elo_peak = MAX(elo_peak, elo + ?) WHERE uid=?", (d, d, uid))
        for s, e in sides.items():
            con().execute("INSERT INTO priors(size, side, games, wins, exp) VALUES(?,?,1,?,?) ON CONFLICT(size, side) DO UPDATE SET "
                          "games = games + 1, wins = wins + excluded.wins, exp = exp + excluded.exp", (size, s, int(s == winner), e))


def elo_reset():
    """Prime rejimi ochilishi: hamma 1000 dan boshlaydi (yashirin sinov davridagi hisob va ulushlar o'chiriladi)."""
    with con():
        con().execute("UPDATE users SET elo=1000, elo_n=0, elo_peak=1000, cd_until=0")
        con().execute("UPDATE parts SET elo0=NULL, elo_d=NULL WHERE elo_d IS NOT NULL")
        con().execute("DELETE FROM priors")


def set_cd(uid, until):
    """Prime rejimiga kirish taqiqi (o'yinni tashlab ketgan yoki qatnashmagan) — shu vaqtgacha."""
    with con():
        con().execute("UPDATE users SET cd_until=? WHERE uid=?", (int(until), uid))


def top_elo(cal, limit=50):
    """Prime reytingi: kalibrovkadan o'tgan, hozir Prime bo'lgan o'yinchilar — Elo bo'yicha. [(uid, ism, reyting, xp, wpts, elo)]."""
    return con().execute("SELECT uid, name, rating, xp, wpts, elo FROM users WHERE elo_n >= ? AND pro_until > ? ORDER BY elo DESC, uid LIMIT ?",
                         (cal, int(time.time()), limit)).fetchall()


def prime_notify_take(before, skip, limit):
    """«Prime stoli yig'ilyapti» xabari kimlarga: Prime, xabarga rozi, `before` dan beri xabar olmagan, onlayn emas, taqiqda emas."""
    with con():
        t = int(time.time())
        rows = con().execute("SELECT uid FROM users WHERE notify=1 AND notify_t < ? AND pro_until > ? AND cd_until < ? ORDER BY last_day DESC, uid",
                             (before, t, t)).fetchall()
        uids = [r[0] for r in rows if r[0] not in skip][:limit]
        con().executemany("UPDATE users SET notify_t=? WHERE uid=?", [(t, u) for u in uids])
        return uids


def elo_summary():
    """Bot egasi uchun: (Elo-o'yini bor o'yinchilar soni, o'rtacha Elo, eng past, eng yuqori)."""
    r = con().execute("SELECT COUNT(*), AVG(elo), MIN(elo), MAX(elo) FROM users WHERE elo_n > 0").fetchone()
    return r[0], round(r[1] or 1000), r[2] or 1000, r[3] or 1000


def user_stats(uid):
    c = con()
    g, w, s = c.execute("SELECT COUNT(*), COALESCE(SUM(won),0), COALESCE(SUM(survived),0) FROM parts WHERE uid=?",
                        (uid,)).fetchone()
    roles = c.execute("SELECT role, COUNT(*), SUM(won) FROM parts WHERE uid=? GROUP BY role ORDER BY 2 DESC",
                      (uid,)).fetchall()
    return g, w, s, roles


def chat_top(chat_id, limit=10):
    return con().execute("""
        SELECT p.uid, (SELECT name FROM parts q WHERE q.uid=p.uid ORDER BY rowid DESC LIMIT 1),
               SUM(p.won), COUNT(*)
        FROM parts p JOIN games g ON g.id=p.game_id
        WHERE g.chat_id=? GROUP BY p.uid ORDER BY 3 DESC, 4 ASC LIMIT ?""", (chat_id, limit)).fetchall()


def add_sub(chat_id, uid):
    with con():
        con().execute("INSERT OR IGNORE INTO subs(chat_id, uid) VALUES(?,?)", (chat_id, uid))


def pop_subs(chat_id):
    with con():
        rows = [r[0] for r in con().execute("SELECT uid FROM subs WHERE chat_id=?", (chat_id,))]
        con().execute("DELETE FROM subs WHERE chat_id=?", (chat_id,))
    return rows


# ---------------------------------------------------------------- pul va buyumlar
def coins(uid):
    r = con().execute("SELECT coins FROM wallet WHERE uid=?", (uid,)).fetchone()
    return r[0] if r else 0


def add_coins(uid, n):
    with con():
        con().execute("INSERT INTO wallet(uid, coins) VALUES(?, ?) "
                      "ON CONFLICT(uid) DO UPDATE SET coins = coins + excluded.coins", (uid, n))


def gems(uid):
    r = con().execute("SELECT gems FROM wallet WHERE uid=?", (uid,)).fetchone()
    return r[0] if r else 0


def add_gems(uid, n):
    """Olmos qo'shadi (manfiy — qaytarib oladi; noldan pastga tushmaydi). Yangi qoldiqni qaytaradi."""
    with con():
        con().execute("INSERT INTO wallet(uid, coins, gems) VALUES(?, 0, MAX(0, ?)) "
                      "ON CONFLICT(uid) DO UPDATE SET gems = MAX(0, gems + ?)", (uid, n, n))
        return gems(uid)


def spend(uid, n):
    """n tanga yechadi; yetmasa False."""
    with con():
        cur = con().execute("UPDATE wallet SET coins = coins - ? WHERE uid=? AND coins >= ?", (n, uid, n))
        return cur.rowcount == 1


def transfer(a, b, n):
    with con():
        cur = con().execute("UPDATE wallet SET coins = coins - ? WHERE uid=? AND coins >= ?", (n, a, n))
        if cur.rowcount != 1:
            return False
        con().execute("INSERT INTO wallet(uid, coins) VALUES(?, ?) "
                      "ON CONFLICT(uid) DO UPDATE SET coins = coins + excluded.coins", (b, n))
        return True


def claim_bonus(uid, today, n):
    with con():
        con().execute("INSERT OR IGNORE INTO wallet(uid, coins) VALUES(?, 0)", (uid,))
        cur = con().execute("UPDATE wallet SET coins = coins + ?, last_bonus = ? "
                            "WHERE uid=? AND (last_bonus IS NULL OR last_bonus <> ?)", (n, today, uid, today))
        return cur.rowcount == 1


def items_of(uid):
    return dict(con().execute("SELECT item, qty FROM items WHERE uid=? AND qty > 0", (uid,)).fetchall())


def buy(uid, item, price, max_qty):
    """'ok' | 'poor' | 'max'"""
    with con():
        q = con().execute("SELECT qty FROM items WHERE uid=? AND item=?", (uid, item)).fetchone()
        if q and q[0] >= max_qty:
            return "max"
        cur = con().execute("UPDATE wallet SET coins = coins - ? WHERE uid=? AND coins >= ?", (price, uid, price))
        if cur.rowcount != 1:
            return "poor"
        con().execute("INSERT INTO items(uid, item, qty) VALUES(?, ?, 1) ON CONFLICT(uid, item) DO UPDATE SET qty = qty + 1",
                      (uid, item))
        return "ok"


def use_item(uid, item):
    with con():
        cur = con().execute("UPDATE items SET qty = qty - 1 WHERE uid=? AND item=? AND qty > 0", (uid, item))
        return cur.rowcount == 1


def has_item(uid, item):
    r = con().execute("SELECT qty FROM items WHERE uid=? AND item=?", (uid, item)).fetchone()
    return bool(r and r[0] > 0)


def bonus_ready(uid, today):
    r = con().execute("SELECT last_bonus FROM wallet WHERE uid=?", (uid,)).fetchone()
    return not r or r[0] != today


def ny_picks(uid):
    r = con().execute("SELECT ny_picks FROM users WHERE uid=?", (uid,)).fetchone()
    return (r[0] or 0) if r else 0


def add_ny_picks(uid, n):
    with con():
        con().execute("UPDATE users SET ny_picks = MAX(0, ny_picks + ?) WHERE uid=?", (n, uid))


def ny_pick(uid, item):
    """Bitta tanlash huquqi evaziga bayram buyumini beradi: 'ok' | 'have' (buyum bor — huquq sarflanmaydi) | 'none' (huquq qolmagan)."""
    with con():
        if con().execute("SELECT 1 FROM cos WHERE uid=? AND item=?", (uid, item)).fetchone():
            return "have"
        if con().execute("UPDATE users SET ny_picks = ny_picks - 1 WHERE uid=? AND ny_picks > 0", (uid,)).rowcount != 1:
            return "none"
        con().execute("INSERT INTO cos(uid, item, ts) VALUES(?,?,?)", (uid, item, int(time.time())))
        return "ok"


def ny_gift_ready(uid, day):
    return not con().execute("SELECT 1 FROM nygift WHERE uid=? AND day=?", (uid, day)).fetchone()


def ny_gift_take(uid, day, res):
    """Bugungi bayram sovg'asini band qiladi: True — birinchi marta (sovg'a beriladi), False — bugun olingan."""
    with con():
        return con().execute("INSERT OR IGNORE INTO nygift(uid, day, res, ts) VALUES(?,?,?,?)", (uid, day, res, int(time.time()))).rowcount == 1


# ---------------------------------------------------------------- personaj, bezaklar, to'lovlar
def get_look(uid):
    r = con().execute("SELECT look FROM looks WHERE uid=?", (uid,)).fetchone()
    try:
        return json.loads(r[0]) if r else None
    except ValueError:
        return None


def set_look(uid, look):
    with con():
        con().execute("INSERT OR REPLACE INTO looks(uid, look) VALUES(?,?)", (uid, json.dumps(look, separators=(",", ":"))))


COS_TTL = {"hat:champion": 30 * 86400, "aura:champion": 30 * 86400}     # muddatli buyumlar: chempion toji va nuri — g'alabadan keyin 1 oy


def owned_cos(uid):
    """O'yinchining bezaklari (muddati o'tgan muddatli buyum — chempion toji — hisobga kirmaydi)."""
    now = time.time()
    return {r[0] for r in con().execute("SELECT item, ts FROM cos WHERE uid=?", (uid,)) if r[0] not in COS_TTL or (r[1] or 0) + COS_TTL[r[0]] > now}


def wearable_cos(uid):
    """Kiyish mumkin bo'lgan bezaklar: Prime buyumi faqat Prime vaqtida (yoki Prime qoidasidan oldin olingan bo'lsa) — cosmetics.wearable."""
    import cosmetics
    now = time.time()
    rows = [r for r in con().execute("SELECT item, ts FROM cos WHERE uid=?", (uid,)) if r[0] not in COS_TTL or (r[1] or 0) + COS_TTL[r[0]] > now]
    u = con().execute("SELECT pro_until FROM users WHERE uid=?", (uid,)).fetchone()
    return cosmetics.wearable(rows, bool(u and (u[0] or 0) > now))


def buy_cos(uid, item, price, cur="coins"):
    """'ok' | 'poor' | 'have'. cur — qaysi valyutaga: 'coins' (tanga) yoki 'gems' (olmos)."""
    col = "gems" if cur == "gems" else "coins"
    with con():
        if con().execute("SELECT 1 FROM cos WHERE uid=? AND item=?", (uid, item)).fetchone():
            return "have"
        cur = con().execute(f"UPDATE wallet SET {col} = {col} - ? WHERE uid=? AND {col} >= ?", (price, uid, price))
        if cur.rowcount != 1:
            return "poor"
        con().execute("INSERT INTO cos(uid, item, ts) VALUES(?,?,?)", (uid, item, int(time.time())))
        return "ok"


def add_payment(charge_id, uid, stars, coins, gems=0, days=0, kind=""):
    """To'lovni yozadi, tanga va olmosni qo'shadi — bitta tranzaksiyada. Shu to'lov avval yozilgan bo'lsa False (ikki marta berilmaydi).
    days — shu to'lov bergan Prime kunlari (o'zi meta.grant da qo'shiladi; bu yerda qaytarish uchun yoziladi)."""
    with con():
        cur = con().execute("INSERT OR IGNORE INTO pay(charge_id, uid, stars, coins, ts, gems, days, kind) VALUES(?,?,?,?,?,?,?,?)",
                            (charge_id, uid, stars, coins, int(time.time()), gems, days, kind))
        if cur.rowcount != 1:
            return False
        con().execute("INSERT INTO wallet(uid, coins, gems) VALUES(?, ?, ?) ON CONFLICT(uid) DO UPDATE SET coins = coins + excluded.coins, "
                      "gems = gems + excluded.gems", (uid, coins, gems))
        con().execute("UPDATE users SET donated = donated + ? WHERE uid=?", (stars, uid))     # jami donat — qo'llab-quvvatlovchi darajasi uchun
        return True


def get_payment(charge_id):
    return con().execute("SELECT uid, stars, coins, refunded FROM pay WHERE charge_id=?", (charge_id,)).fetchone()


def refund_payment(charge_id):
    """Qaytarilgan deb belgilaydi; tanga, olmos (borini) va shu to'lov bergan Prime kunlarini qaytarib oladi. Avval qaytarilgan bo'lsa False."""
    with con():
        r = con().execute("SELECT uid, coins, stars, gems, days FROM pay WHERE charge_id=? AND refunded=0", (charge_id,)).fetchone()
        if not r:
            return False
        con().execute("UPDATE pay SET refunded=1 WHERE charge_id=?", (charge_id,))
        con().execute("UPDATE wallet SET coins = MAX(0, coins - ?), gems = MAX(0, gems - ?) WHERE uid=?", (r[1], r[3], r[0]))
        if r[4]:
            con().execute("UPDATE users SET pro_until = MAX(0, pro_until - ?) WHERE uid=?", (r[4] * 86400, r[0]))
        con().execute("UPDATE users SET donated = MAX(0, donated - ?) WHERE uid=?", (r[2], r[0]))
        return True


def pay_totals():
    return con().execute("SELECT COUNT(*), COALESCE(SUM(stars),0) FROM pay WHERE refunded=0").fetchone()


# ---------------------------------------------------------------- o'yinchi profili: reyting, XP, ketma-ket kunlar, PRO
UCOLS = ("uid", "name", "rating", "xp", "week", "wpts", "streak", "last_day", "pro_until", "ref", "ref_games", "ref_done", "chests", "rated",
         "created", "notify", "district", "district_ts", "donated", "username", "elo", "elo_n", "elo_peak", "cd_until", "src", "pm", "ig_ok")


def get_user(uid):
    r = con().execute(f"SELECT {','.join(UCOLS)} FROM users WHERE uid=?", (uid,)).fetchone()
    return dict(zip(UCOLS, r)) if r else None


def set_pm(uid, ok):
    """Bot shu odamga shaxsiy xabar yoza oladimi (Start bosgan / ilovadagi so'rovga rozi bo'lgan — 1; bloklagan yoki hali ruxsat bermagan — 0).
    Qiymat o'zgargan bo'lsa True."""
    v = 1 if ok else 0
    with con():
        return con().execute("UPDATE users SET pm=? WHERE uid=? AND COALESCE(pm, -1) != ?", (v, uid, v)).rowcount > 0


def bc_uids(skip=0):
    """/reklama uchun: bot yoza olishi mumkin bo'lgan hamma o'yinchilar (bloklagani aniq — pm=0 — tashlab ketiladi; tekshirilmaganlar kiradi)."""
    return [r[0] for r in con().execute("SELECT uid FROM users WHERE uid > 0 AND uid != ? AND COALESCE(pm, 1) != 0 ORDER BY uid", (skip,))]


def pm_counts():
    """(jami o'yinchi, bot yoza oladiganlar, yoza olmaydiganlar) — qolganlari hali tekshirilmagan."""
    r = con().execute("SELECT COUNT(*), COALESCE(SUM(pm = 1), 0), COALESCE(SUM(pm = 0), 0) FROM users WHERE uid > 0").fetchone()
    return int(r[0]), int(r[1]), int(r[2])


def districts_of(uids):
    """Berilgan o'yinchilarning rayonlari: {uid: rayon raqami} (tanlamaganlar — 0). Statistika sahifasidagi «kim onlayn» ro'yxati uchun."""
    out, uids = {}, list(uids)
    for i in range(0, len(uids), 500):
        part = uids[i:i + 500]
        out.update(con().execute(f"SELECT uid, COALESCE(district, 0) FROM users WHERE uid IN ({','.join('?' * len(part))})", part))
    return out


def touch_user(uid, name, today, yesterday):
    """Kirishda chaqiriladi: yozuvni yaratadi/yangilaydi, ketma-ket kunlarni hisoblaydi. (foydalanuvchi, yangi_kunmi) qaytaradi."""
    with con():
        u = get_user(uid)
        if not u:
            g, w, s = con().execute("SELECT COUNT(*), COALESCE(SUM(won),0), COALESCE(SUM(survived),0) FROM parts WHERE uid=?", (uid,)).fetchone()
            con().execute("INSERT INTO users(uid, name, xp, streak, last_day, created) VALUES(?,?,?,?,?,?)",
                          (uid, name, g * 20 + w * 25 + s * 10, 1, today, int(time.time())))
            return get_user(uid), True
        new_day = u["last_day"] != today
        if new_day:
            streak = u["streak"] + 1 if u["last_day"] == yesterday else 1
            con().execute("UPDATE users SET name=?, streak=?, last_day=? WHERE uid=?", (name, streak, today, uid))
        elif u["name"] != name:
            con().execute("UPDATE users SET name=? WHERE uid=?", (name, uid))
        return get_user(uid), new_day


def add_progress(uid, d_rating, d_xp, week, wpts):
    with con():
        con().execute("""UPDATE users SET rating = MAX(0, rating + ?), xp = xp + ?, rated = rated + 1,
                         wpts = CASE WHEN week IS ? THEN wpts + ? ELSE ? END, week = ? WHERE uid=?""",
                      (d_rating, d_xp, week, wpts, wpts, week, uid))


def add_xp(uid, n):
    with con():
        con().execute("UPDATE users SET xp = xp + ? WHERE uid=?", (n, uid))


def set_ref(uid, ref):
    """Taklif qilgan odamni yozadi (faqat bir marta, o'zini emas)."""
    with con():
        cur = con().execute("UPDATE users SET ref=? WHERE uid=? AND ref IS NULL AND uid<>? AND rated=0 "
                            "AND EXISTS(SELECT 1 FROM users WHERE uid=?)", (ref, uid, ref, ref))
        return cur.rowcount == 1


def src_hit(src, uid, day, gap=600):
    """Reklama havolasi bosildi. Bir odamning bir manbadan `gap` soniya ichidagi takrori sanalmaydi (qayta ulanish, ikki marta bosish).
    Sanalgan bo'lsa True."""
    now = int(time.time())
    with con():
        r = con().execute("SELECT ts FROM srchit WHERE src=? AND uid=? AND day=?", (src, uid, day)).fetchone()
        if r and now - (r[0] or 0) < gap:
            return False
        last = con().execute("SELECT MAX(ts) FROM srchit WHERE src=? AND uid=?", (src, uid)).fetchone()[0]
        if last and now - last < gap:                       # yarim tun atrofida: kechagi yozuv ham shu bosish
            return False
        con().execute("INSERT INTO srchit(src, uid, day, n, ts) VALUES(?,?,?,1,?) "
                      "ON CONFLICT(src, uid, day) DO UPDATE SET n = n + 1, ts = excluded.ts", (src, uid, day, now))
        return True


def src_last(uid, since):
    """Odam oxirgi marta qaysi reklama havolasini bosgani (`since` dan keyin), bo'lmasa None."""
    r = con().execute("SELECT src FROM srchit WHERE uid=? AND ts>=? ORDER BY ts DESC LIMIT 1", (uid, int(since))).fetchone()
    return r[0] if r else None


def set_src(uid, src, fresh):
    """Yangi o'yinchining manbasini yozadi: faqat bir marta, faqat `fresh` dan keyin ro'yxatdan o'tgan va hali o'yin o'ynamagan odamga."""
    with con():
        cur = con().execute("UPDATE users SET src=? WHERE uid=? AND src IS NULL AND created>=? "
                            "AND NOT EXISTS(SELECT 1 FROM parts WHERE uid=?)", (src, uid, int(fresh), uid))
        return cur.rowcount == 1


def ref_game(uid, need):
    """Taklif qilingan o'yinchi o'yin o'ynadi. Kerakli songa yetsa — taklif qilganning uid'i (bir marta), aks holda None."""
    with con():
        u = get_user(uid)
        if not u or not u["ref"] or u["ref_done"]:
            return None
        if u["ref_games"] + 1 < need:
            con().execute("UPDATE users SET ref_games = ref_games + 1 WHERE uid=?", (uid,))
            return None
        con().execute("UPDATE users SET ref_games = ref_games + 1, ref_done = 1, ref_ts = ? WHERE uid=?", (int(time.time()), uid))
        return u["ref"]


def ref_week(since, until, limit=5):
    """Haftalik do'st chaqirish musobaqasi: shu oraliqda nechta do'sti kerakli o'yinlarni o'ynab bo'lgani bo'yicha — [(uid, ism, soni)].
    Teng bo'lsa — oldin yetgan yuqorida."""
    return con().execute("""SELECT f.ref, (SELECT name FROM users WHERE uid = f.ref), COUNT(*) n FROM users f
                            WHERE f.ref_done = 1 AND f.ref_ts >= ? AND f.ref_ts < ? AND f.ref IS NOT NULL
                            GROUP BY f.ref ORDER BY n DESC, MAX(f.ref_ts), f.ref LIMIT ?""", (int(since), int(until), limit)).fetchall()


def ref_week_of(uid, since, until):
    return con().execute("SELECT COUNT(*) FROM users WHERE ref=? AND ref_done=1 AND ref_ts>=? AND ref_ts<?", (uid, int(since), int(until))).fetchone()[0]


def week_top_rows(d, week, limit=3):
    """Rayonning shu haftadagi eng yaxshilari ism va ochko bilan: [(uid, ism, ochko)] (haftalik yakun uchun)."""
    return con().execute("SELECT uid, name, wpts FROM users WHERE district=? AND week=? AND wpts > 0 ORDER BY wpts DESC, uid LIMIT ?",
                         (d, week, limit)).fetchall()


def quiz_poll_add(poll_id, i, chat_id):
    with con():
        con().execute("INSERT OR REPLACE INTO quiz_polls(poll_id, i, chat_id, ts) VALUES(?,?,?,?)", (str(poll_id), i, chat_id, int(time.time())))


def quiz_poll(poll_id):
    """Bot yuborgan viktorina: (savol raqami, guruh, yuborilgan vaqt) yoki None."""
    return con().execute("SELECT i, chat_id, ts FROM quiz_polls WHERE poll_id=?", (str(poll_id),)).fetchone()


def quiz_win(poll_id, uid):
    """To'g'ri javob mukofoti berilganini yozadi. True — birinchi marta (mukofot berilsin)."""
    with con():
        cur = con().execute("INSERT OR IGNORE INTO quiz_wins(poll_id, uid, ts) VALUES(?,?,?)", (str(poll_id), uid, int(time.time())))
        return cur.rowcount == 1


def add_pro(uid, days):
    with con():
        now = int(time.time())
        con().execute("UPDATE users SET pro_until = MAX(pro_until, ?) + ? WHERE uid=?", (now, days * 86400, uid))


def set_pro(uid, days):
    """Prime muddatini qo'shadi yoki (manfiy kun) qisqartiradi; 0 — darhol tugatadi. Yangi tugash vaqtini qaytaradi."""
    with con():
        now = int(time.time())
        r = con().execute("SELECT pro_until FROM users WHERE uid=?", (uid,)).fetchone()
        if not r:
            return 0
        until = (max(r[0], now) + days * 86400) if days > 0 else (max(now, r[0] + days * 86400) if days < 0 else now)
        con().execute("UPDATE users SET pro_until=? WHERE uid=?", (until, uid))
        return until


def set_username(uid, username):
    with con():
        con().execute("UPDATE users SET username=? WHERE uid=? AND username IS NOT ?", (username or None, uid, username or None))


def add_donated(uid, stars):
    """Jami donat hisobi (Stars; qo'lda sotilgani — Stars hisobida). Manfiy — qaytarilgan to'lov."""
    with con():
        con().execute("UPDATE users SET donated = MAX(0, donated + ?) WHERE uid=?", (stars, uid))


def add_chest(uid, n=1):
    with con():
        con().execute("UPDATE users SET chests = chests + ? WHERE uid=?", (n, uid))


def take_chest(uid):
    with con():
        return con().execute("UPDATE users SET chests = chests - 1 WHERE uid=? AND chests > 0", (uid,)).rowcount == 1


def grant_cos(uid, item):
    """Buyumni sovg'a qiladi. Muddatli buyum (chempion toji) qayta berilsa — muddati yangidan boshlanadi."""
    with con():
        how = "REPLACE" if item in COS_TTL else "IGNORE"
        return con().execute(f"INSERT OR {how} INTO cos(uid, item, ts) VALUES(?,?,?)", (uid, item, int(time.time()))).rowcount == 1


def top_rating(limit=50):
    return con().execute("SELECT uid, name, rating, xp, wpts FROM users WHERE rated > 0 ORDER BY rating DESC, uid LIMIT ?", (limit,)).fetchall()


def top_week(week, limit=50):
    return con().execute("SELECT uid, name, rating, xp, wpts FROM users WHERE week=? AND wpts > 0 ORDER BY wpts DESC, uid LIMIT ?",
                         (week, limit)).fetchall()


def users_by_ids(ids):
    ids = list(ids)
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return con().execute(f"SELECT uid, name, rating, xp, wpts FROM users WHERE uid IN ({q})", ids).fetchall()


def rank_rating(uid):
    r = con().execute("SELECT rating, rated FROM users WHERE uid=?", (uid,)).fetchone()
    if not r or not r[1]:
        return 0
    return 1 + con().execute("SELECT COUNT(*) FROM users WHERE rated > 0 AND rating > ?", (r[0],)).fetchone()[0]


def looks_of(ids):
    ids = list(ids)
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    out = {}
    for uid, look in con().execute(f"SELECT uid, look FROM looks WHERE uid IN ({q})", ids):
        try:
            out[uid] = json.loads(look)
        except ValueError:
            pass
    return out


# ---------------------------------------------------------------- do'stlar
def friend_request(a, b):
    """a → b ga so'rov. 'friends' (b avval so'ragan edi yoki allaqachon do'st) | 'sent' | 'self'."""
    if a == b:
        return "self"
    with con():
        mine = con().execute("SELECT ok FROM friends WHERE uid=? AND fid=?", (a, b)).fetchone()
        if mine and mine[0]:
            return "friends"
        theirs = con().execute("SELECT ok FROM friends WHERE uid=? AND fid=?", (b, a)).fetchone()
        ts = int(time.time())
        if theirs:                                           # ular ham so'ragan — do'st bo'lamiz
            con().execute("INSERT OR REPLACE INTO friends(uid, fid, ok, ts) VALUES(?,?,1,?)", (a, b, ts))
            con().execute("UPDATE friends SET ok=1 WHERE uid=? AND fid=?", (b, a))
            return "friends"
        con().execute("INSERT OR IGNORE INTO friends(uid, fid, ok, ts) VALUES(?,?,0,?)", (a, b, ts))
        return "sent"


def friend_remove(a, b):
    with con():
        con().execute("DELETE FROM friends WHERE (uid=? AND fid=?) OR (uid=? AND fid=?)", (a, b, b, a))


def friends_of(uid):
    return [r[0] for r in con().execute("SELECT fid FROM friends WHERE uid=? AND ok=1", (uid,))]


def friend_requests(uid):
    return [r[0] for r in con().execute("SELECT uid FROM friends WHERE fid=? AND ok=0 ORDER BY ts DESC LIMIT 30", (uid,))]


# ---------------------------------------------------------------- kunlik vazifalar
def quest_add(uid, day, q, n=1):
    with con():
        con().execute("INSERT INTO quests(uid, day, q, prog) VALUES(?,?,?,?) ON CONFLICT(uid, day, q) DO UPDATE SET prog = prog + excluded.prog",
                      (uid, day, q, n))
        return con().execute("SELECT prog, paid FROM quests WHERE uid=? AND day=? AND q=?", (uid, day, q)).fetchone()


def quest_pay(uid, day, q):
    with con():
        con().execute("INSERT OR IGNORE INTO quests(uid, day, q) VALUES(?,?,?)", (uid, day, q))
        return con().execute("UPDATE quests SET paid=1 WHERE uid=? AND day=? AND q=? AND paid=0", (uid, day, q)).rowcount == 1


def quests_of(uid, day):
    return {q: (prog, paid) for q, prog, paid in con().execute("SELECT q, prog, paid FROM quests WHERE uid=? AND day=?", (uid, day))}


# ---------------------------------------------------------------- reklama topshiriqlari (bio, story): holat
PROMO_COLS = ("bio_on", "bio_day", "bio_streak", "bio_best", "bio_miss", "story_n", "ck_day", "ck_n", "ck_ok", "story_ts", "story_nt")


def promo(uid):
    r = con().execute("SELECT " + ", ".join(PROMO_COLS) + " FROM promo WHERE uid=?", (uid,)).fetchone()
    return dict(zip(PROMO_COLS, r)) if r else {"bio_on": 0, "bio_day": None, "bio_streak": 0, "bio_best": 0, "bio_miss": 0, "story_n": 0,
                                 "ck_day": None, "ck_n": 0, "ck_ok": 0, "story_ts": 0, "story_nt": 0}


def promo_set(uid, **kw):
    kw = {k: v for k, v in kw.items() if k in PROMO_COLS}
    with con():
        con().execute("INSERT OR IGNORE INTO promo(uid) VALUES(?)", (uid,))
        con().execute("UPDATE promo SET " + ", ".join(f"{k}=?" for k in kw) + " WHERE uid=?", (*kw.values(), uid))


def bio_watch():
    """Bio'si kuzatiladiganlar (kuniga meta.BIO_CHECKS marta tasodifiy vaqtda tekshiriladi)."""
    return [r[0] for r in con().execute("SELECT uid FROM promo WHERE bio_on=1")]


def bio_cands(min_games):
    """Bio'si hali kuzatilmayotgan, topshiriqlari ochiq odamlar (havolani o'zi qo'ygan bo'lsa — bot tasodifiy tekshiruvda topadi):
    [(uid, {'bio_on', 'ck_day', 'ck_n'})]."""
    rows = con().execute("SELECT p.uid, COALESCE(pr.bio_on, 0), pr.ck_day, COALESCE(pr.ck_n, 0) FROM (SELECT uid FROM parts WHERE uid > 0 "
                         "GROUP BY uid HAVING COUNT(*) >= ?) p LEFT JOIN promo pr ON pr.uid = p.uid WHERE COALESCE(pr.bio_on, 0) = 0", (min_games,))
    return [(r[0], {"bio_on": r[1], "ck_day": r[2], "ck_n": r[3]}) for r in rows]


def story_gone(before):
    """Story qo'yganiga `before` dan ko'p vaqt o'tgan (story o'chgan) va hali xabar olmaganlar."""
    return [r[0] for r in con().execute("SELECT uid FROM promo WHERE story_ts > 0 AND story_ts <= ? AND story_nt < story_ts", (before,))]


def ref_counts(uid):
    """Shu odamning havolasi bilan kelganlar: (kelgan, 3 o'yin o'ynab mukofot olingan)."""
    r = con().execute("SELECT COUNT(*), COALESCE(SUM(ref_done > 0), 0) FROM users WHERE ref=?", (uid,)).fetchone()
    return r[0] or 0, r[1] or 0


# ---------------------------------------------------------------- «stol yig'ilyapti» xabarlari (faqat rozilik berganlarga)
def set_ig_ok(uid, on):
    with con():
        con().execute("UPDATE users SET ig_ok=? WHERE uid=?", (1 if on else 0, uid))


def outclick(what, uid, day):
    with con():
        con().execute("INSERT OR IGNORE INTO outclick(day, what, uid) VALUES(?,?,?)", (day, what, uid))


def set_notify(uid, on):
    with con():
        con().execute("UPDATE users SET notify=? WHERE uid=?", (1 if on else 0, uid))


def notify_take(before, skip, limit, code=None, district=0, common=False):
    """Xabar yuboriladiganlar: rozilik bergan, `before` dan beri xabar olmagan, `skip` da yo'q (onlayn). Vaqti darhol belgilanadi.
    code berilsa — faqat shu stolda o'ynaganlar (group_members) va shu rayonni tanlaganlar (district); common — umumiy stol:
    rayon tanlamaganlar va «boshqa hudud»dagilar."""
    with con():
        if code:
            rows = con().execute("""SELECT uid FROM users WHERE notify=1 AND notify_t < ?
                                    AND (uid IN (SELECT uid FROM group_members WHERE code=?) OR (? > 0 AND district = ?)
                                         OR (? AND (district IS NULL OR district NOT BETWEEN 1 AND 98)))
                                    ORDER BY last_day DESC, uid""", (before, code, district, district, int(bool(common)))).fetchall()
        else:
            rows = con().execute("SELECT uid FROM users WHERE notify=1 AND notify_t < ? ORDER BY last_day DESC, uid", (before,)).fetchall()
        uids = [r[0] for r in rows if r[0] not in skip][:limit]
        con().executemany("UPDATE users SET notify_t=? WHERE uid=?", [(int(time.time()), u) for u in uids])
        return uids


# ---------------------------------------------------------------- chetlatish va bot egasi uchun hisobot
def ban(uid, reason="", days=0):
    """Chetlatish; days > 0 — shuncha kunga (muddat tugagach o'zi qaytadi), 0 — butunlay."""
    now = int(time.time())
    with con():
        con().execute("INSERT OR REPLACE INTO bans(uid, ts, reason, until) VALUES(?,?,?,?)", (uid, now, reason[:200], now + int(days * 86400) if days else 0))


def unban(uid):
    with con():
        return con().execute("DELETE FROM bans WHERE uid=?", (uid,)).rowcount == 1


LOGIN_DAYS = 90                                             # kirish jurnali shuncha kun saqlanadi


def login_note(uid, ip, dev, banned=False):
    """Ilovaga ulanish: (uid, IP, qurilma) qatorini yangilaydi."""
    now = int(time.time())
    with con():
        con().execute("INSERT INTO logins(uid, ip, dev, first, last, n, banned) VALUES(?,?,?,?,?,1,?) "
                      "ON CONFLICT(uid, ip, dev) DO UPDATE SET last = excluded.last, n = n + 1, banned = banned + excluded.banned",
                      (uid, (ip or "")[:45], (dev or "")[:80], now, now, int(bool(banned))))


def logins_of(uid):
    """[(ip, qurilma, birinchi, oxirgi, necha marta, chetlatilgan paytdagi urinishlar)] — oxirgisi birinchi."""
    return con().execute("SELECT ip, dev, first, last, n, banned FROM logins WHERE uid=? ORDER BY last DESC", (uid,)).fetchall()


def logins_same(uid, field):
    """uid kirgan IP (field='ip') yoki qurilmadan (field='dev') kirgan boshqa akkauntlar:
    [(qiymat, boshqa uid, birinchi, oxirgi, necha marta)] — oxirgisi birinchi."""
    assert field in ("ip", "dev")
    return con().execute(f"SELECT o.{field}, o.uid, MIN(o.first), MAX(o.last), SUM(o.n) FROM logins o "
                         f"WHERE o.{field} IN (SELECT {field} FROM logins WHERE uid=? AND {field} != '') AND o.uid != ? "
                         f"GROUP BY o.{field}, o.uid ORDER BY MAX(o.last) DESC", (uid, uid)).fetchall()


def card(uid):
    """O'yinchi kartasi uchun (tgbot.user_card): profil, o'yinlar, chaqiruvlar, ban, shikoyatlar, hamyon. Bazada yo'q bo'lsa — None."""
    c = con()
    u = c.execute("SELECT name, username, created, last_day, district, ref, pro_until, src FROM users WHERE uid=?", (uid,)).fetchone()
    if not u:
        return None
    g = c.execute("SELECT COUNT(*), COALESCE(SUM(p.won), 0), MIN(g.ts), MAX(g.ts) FROM parts p JOIN games g ON g.id = p.game_id "
                  "WHERE p.uid=?", (uid,)).fetchone()
    refs = c.execute("SELECT COUNT(*), COALESCE(SUM(ref_done), 0) FROM users WHERE ref=?", (uid,)).fetchone()
    ban = c.execute("SELECT ts, reason, until FROM bans WHERE uid=?", (uid,)).fetchone()
    w = c.execute("SELECT coins, gems FROM wallet WHERE uid=?", (uid,)).fetchone()
    rep = c.execute("SELECT COUNT(*), COUNT(DISTINCT who) FROM reports WHERE whom=?", (uid,)).fetchone()
    return {"name": u[0] or "", "username": u[1] or "", "created": u[2], "last_day": u[3] or "", "district": u[4] or 0, "ref": u[5],
            "pro_until": u[6] or 0, "src": u[7] or "", "games": g[0], "wins": g[1], "g_first": g[2], "g_last": g[3],
            "refs": refs[0], "refs_done": refs[1], "ban": ban, "coins": w[0] if w else 0, "gems": w[1] if w else 0,
            "reports": rep[0], "reporters": rep[1]}


def is_banned(uid):
    return con().execute("SELECT 1 FROM bans WHERE uid=? AND (until = 0 OR until > ?)", (uid, int(time.time()))).fetchone() is not None


def ban_until(uid):
    """Chetlatish muddati: None — chetlatilmagan, 0 — butunlay, aks holda tugash vaqti."""
    r = con().execute("SELECT until FROM bans WHERE uid=? AND (until = 0 OR until > ?)", (uid, int(time.time()))).fetchone()
    return r[0] if r else None


# ---------------------------------------------------------------- kunlik o'yin vaqti cheklovi
def limits_all():
    return {uid: (mins, why or "") for uid, mins, why in con().execute("SELECT uid, mins, why FROM limits")}


def set_limit(uid, mins, why=""):
    """Kuniga `mins` daqiqa (0 — cheklov olib tashlanadi)."""
    with con():
        if mins > 0:
            con().execute("INSERT OR REPLACE INTO limits(uid, mins, why, ts) VALUES(?,?,?,?)", (uid, int(mins), str(why)[:40], int(time.time())))
        else:
            con().execute("DELETE FROM limits WHERE uid=?", (uid,))


def play_used(uid, day):
    r = con().execute("SELECT secs FROM playtime WHERE uid=? AND day=?", (uid, day)).fetchone()
    return float(r[0]) if r else 0.0


def play_add(uid, day, secs):
    with con():
        con().execute("INSERT INTO playtime(uid, day, secs) VALUES(?,?,?) ON CONFLICT(uid, day) DO UPDATE SET secs = secs + excluded.secs",
                      (uid, day, float(secs)))
    return play_used(uid, day)


# ---------------------------------------------------------------- mektep rejimi: sinflar (kirish kodi bilan) va o'quvchilar
def mk_classes():
    """[(sinf, kod, rejimdagi o'quvchilar soni)] — sinf nomi bo'yicha (raqami bo'yicha to'g'ri tartibda: 5-A, 10-A emas)."""
    rows = con().execute("SELECT c.name, c.code, (SELECT COUNT(*) FROM mk WHERE mk.cls = c.name AND mk.act = 1) FROM mk_cls c").fetchall()
    key = lambda r: (int(re.match(r"\d*", r[0]).group() or 0), r[0])
    return sorted(rows, key=key)


def mk_class(name):
    r = con().execute("SELECT name, code FROM mk_cls WHERE name=?", (name,)).fetchone()
    return r and {"name": r[0], "code": r[1]}


def mk_class_by_code(code):
    r = con().execute("SELECT name FROM mk_cls WHERE code=?", (str(code),)).fetchone()
    return r[0] if r else None


def mk_class_add(name, code):
    """Yangi sinf (kod — noyob). Sinf bor bo'lsa — o'zgarmaydi. Sinfning kodi qaytariladi (kod band bo'lsa — None)."""
    with con():
        old = mk_class(name)
        if old:
            return old["code"]
        if mk_class_by_code(code):
            return None
        con().execute("INSERT INTO mk_cls(name, code, ts) VALUES(?,?,?)", (name, str(code), int(time.time())))
        return str(code)


def mk_class_del(name):
    """Bo'sh sinfni o'chiradi (unda hech qachon o'quvchi bo'lmagan bo'lsa). True — o'chirildi."""
    with con():
        if con().execute("SELECT 1 FROM mk WHERE cls=? LIMIT 1", (name,)).fetchone():
            return False
        return con().execute("DELETE FROM mk_cls WHERE name=?", (name,)).rowcount == 1


def mk_get(uid):
    r = con().execute("SELECT uid, cls, name, ts, act, months, gift, out_ts FROM mk WHERE uid=?", (uid,)).fetchone()
    return dict(zip(("uid", "cls", "name", "ts", "act", "months", "gift", "out_ts"), r)) if r else None


def mk_join(uid, cls, name, ts=None):
    """O'quvchi rejimga kiradi (avval chiqarilgan bo'lsa — qaytadan, Prime oylari va sovg'a belgisi saqlanadi)."""
    ts = int(time.time() if ts is None else ts)
    with con():
        con().execute("INSERT INTO mk(uid, cls, name, ts) VALUES(?,?,?,?) "
                      "ON CONFLICT(uid) DO UPDATE SET cls=excluded.cls, name=excluded.name, act=1, out_ts=NULL", (uid, cls, name, ts))
    return mk_get(uid)


def mk_leave(uid):
    """Rejimdan chiqarish (bot egasi). True — rejimda edi."""
    with con():
        return con().execute("UPDATE mk SET act=0, out_ts=? WHERE uid=? AND act=1", (int(time.time()), uid)).rowcount == 1


def mk_active():
    """{uid: sinf} — rejimdagi o'quvchilar."""
    return dict(con().execute("SELECT uid, cls FROM mk WHERE act=1").fetchall())


def mk_members(cls):
    return [dict(zip(("uid", "name", "ts", "act", "months"), r)) for r in
            con().execute("SELECT uid, name, ts, act, months FROM mk WHERE cls=? ORDER BY act DESC, name COLLATE NOCASE", (cls,))]


def mk_count(cls):
    return con().execute("SELECT COUNT(*) FROM mk WHERE cls=? AND act=1", (cls,)).fetchone()[0]


def mk_take_gift(uid):
    """Tanga va olmos bir marta beriladi: True — hozir belgilandi (oldin berilmagan)."""
    with con():
        return con().execute("UPDATE mk SET gift=1 WHERE uid=? AND gift=0", (uid,)).rowcount == 1


def mk_due(now, period, months):
    """Navbatdagi oylik Prime vaqti kelgan (rejimdagi) o'quvchilar: berilgan oylar < months va kirganiga berilgan oylar × period o'tgan."""
    return [r[0] for r in con().execute("SELECT uid FROM mk WHERE act=1 AND months < ? AND ts + months * ? <= ?", (months, int(period), int(now)))]


def mk_take_month(uid, months):
    """Navbatdagi oyni belgilaydi (ikki marta berilmasin): yangi oylar soni yoki None (allaqachon months ga yetgan)."""
    with con():
        if con().execute("UPDATE mk SET months = months + 1 WHERE uid=? AND months < ?", (uid, months)).rowcount != 1:
            return None
        return con().execute("SELECT months FROM mk WHERE uid=?", (uid,)).fetchone()[0]


def tag_get(chat_id, uid):
    """Bot shu guruhda shu odamga oxirgi qo'ygan teg (hech qachon qo'ymagan bo'lsa None)."""
    r = con().execute("SELECT tag FROM tags WHERE chat_id=? AND uid=?", (chat_id, uid)).fetchone()
    return r[0] if r else None


def tag_set(chat_id, uid, tag, top=0):
    with con():
        con().execute("""INSERT INTO tags(chat_id, uid, tag, top, ts) VALUES(?,?,?,?,?)
                         ON CONFLICT(chat_id, uid) DO UPDATE SET tag=excluded.tag, top=excluded.top, ts=excluded.ts""",
                      (chat_id, uid, tag, top, int(time.time())))


def tag_tops(chat_id):
    """Shu guruhda hozir «hafta o'rni» tegi turgan o'yinchilar — o'rnidan tushganda tegi almashtiriladi."""
    return [r[0] for r in con().execute("SELECT uid FROM tags WHERE chat_id=? AND top > 0", (chat_id,))]


def week_top(d, week, limit=3):
    """Rayonning shu haftadagi eng yaxshi o'yinchilari (haftalik ochko bo'yicha): [uid]."""
    return [r[0] for r in con().execute("SELECT uid FROM users WHERE district=? AND week=? AND wpts > 0 ORDER BY wpts DESC, uid LIMIT ?",
                                        (d, week, limit))]


def tag_backlog(limit=20):
    """Rasmiy guruhi bor rayonni tanlagan, hisobga olingan o'yini bor, lekin bot hali teg qo'yib ko'rmagan o'yinchilar: [uid]."""
    return [r[0] for r in con().execute("""SELECT u.uid FROM users u JOIN groups g ON g.district = u.district AND g.official = 1 AND g.active = 1
                                           LEFT JOIN tags t ON t.chat_id = g.chat_id AND t.uid = u.uid
                                           WHERE u.rated > 0 AND t.uid IS NULL ORDER BY RANDOM() LIMIT ?""", (limit,))]


def admin_stats(today, since):
    """Jami foydalanuvchilar, bugun kirganlar, bugun qo'shilganlar, jami/bugungi reytingli o'yinlar, xabarga rozilar, chetlatilganlar."""
    q = lambda sql, *a: con().execute(sql, a).fetchone()[0] or 0
    return {"users": q("SELECT COUNT(*) FROM users"), "today": q("SELECT COUNT(*) FROM users WHERE last_day=?", today),
            "new": q("SELECT COUNT(*) FROM users WHERE created>=?", since), "games": q("SELECT COUNT(*) FROM games"),
            "games_today": q("SELECT COUNT(*) FROM games WHERE ts>=?", since), "notify": q("SELECT COUNT(*) FROM users WHERE notify=1"),
            "bans": q("SELECT COUNT(*) FROM bans WHERE until = 0 OR until > CAST(strftime('%s','now') AS INTEGER)")}


def find_user(text, limit=6):
    """Bot egasi uchun qidiruv: raqam (uid), @username yoki ism bo'lagi bo'yicha foydalanuvchilar [(uid, ism)]."""
    t = str(text).strip()
    if t.lstrip("-").isdigit():
        return con().execute("SELECT uid, name FROM users WHERE uid=?", (int(t),)).fetchall()
    if t.startswith("@"):
        return con().execute("SELECT uid, name FROM users WHERE username = ? COLLATE NOCASE", (t[1:],)).fetchall()
    return con().execute("SELECT uid, name FROM users WHERE name LIKE ? OR username LIKE ? ORDER BY last_day DESC LIMIT ?",
                         (f"%{t}%", f"%{t}%", limit)).fetchall()


# ---------------- bot egasi qo'lda bergan Prime va olmos: jurnal, ro'yxatlar
def add_grant(uid, kind, amount, note="", paid=False, stars=0):
    with con():
        con().execute("INSERT INTO grants(ts, uid, kind, amount, note, paid, stars) VALUES(?,?,?,?,?,?,?)",
                      (int(time.time()), uid, kind, amount, (note or "")[:120], int(bool(paid)), stars))


def grants_list(limit=50, uid=None):
    """Oxirgi berilganlar: [(vaqt, uid, ism, tur, miqdor, belgi, sotilganmi, yulduz)]."""
    q = "SELECT g.ts, g.uid, u.name, g.kind, g.amount, g.note, g.paid, g.stars FROM grants g LEFT JOIN users u ON u.uid = g.uid"
    return con().execute(q + (" WHERE g.uid=?" if uid else "") + " ORDER BY g.id DESC LIMIT ?", ((uid, limit) if uid else (limit,))).fetchall()


def income(since):
    """Shu vaqtdan beri: (Stars to'lovlari soni, Stars jami, qo'lda sotilganlar soni, ularning Stars hisobidagi jami, sovg'alar soni)."""
    a = con().execute("SELECT COUNT(*), COALESCE(SUM(stars), 0) FROM pay WHERE refunded=0 AND ts>=?", (since,)).fetchone()
    b = con().execute("SELECT COALESCE(SUM(paid), 0), COALESCE(SUM(CASE WHEN paid=1 THEN stars ELSE 0 END), 0), "
                      "COALESCE(SUM(paid=0 AND amount>0), 0) FROM grants WHERE ts>=?", (since,)).fetchone()
    return a[0], a[1], b[0], b[1], b[2]


def prime_list(until_before=None, limit=200):
    """Hozir Prime bo'lganlar: [(uid, ism, tugash vaqti)] — tez tugaydigani birinchi. until_before — faqat shu vaqtgacha tugaydiganlar."""
    now = int(time.time())
    q, a = "SELECT uid, name, pro_until FROM users WHERE pro_until > ?", [now]
    if until_before:
        q += " AND pro_until < ?"
        a.append(until_before)
    return con().execute(q + " ORDER BY pro_until LIMIT ?", (*a, limit)).fetchall()


def supporters(limit=5):
    """Eng ko'p qo'llab-quvvatlaganlar: [(uid, ism, donat, Prime tugash vaqti)]."""
    return con().execute("SELECT uid, name, donated, pro_until FROM users WHERE donated > 0 ORDER BY donated DESC, uid LIMIT ?", (limit,)).fetchall()


def badges_of(ids):
    """{uid: (Prime tugash vaqti, jami donat)} — ro'yxatlarda belgilarni ko'rsatish uchun."""
    ids = list(ids)
    if not ids:
        return {}
    return {r[0]: (r[1], r[2]) for r in con().execute(f"SELECT uid, pro_until, donated FROM users WHERE uid IN ({','.join('?' * len(ids))})", ids)}


def last_games(uid, limit=5):
    """O'yinchining oxirgi o'yinlari: [(vaqt, rol, yutdimi, tirik qoldimi, g'olib tomon)]."""
    return con().execute("SELECT g.ts, p.role, p.won, p.survived, g.winner FROM parts p JOIN games g ON g.id = p.game_id "
                         "WHERE p.uid=? ORDER BY g.id DESC LIMIT ?", (uid, limit)).fetchall()


def game_days(since, lo, hi):
    """Ochiq stollardagi o'yinlar necha kun davom etgani: {kun: o'yinlar soni} — stol hajmi lo..hi, since dan beri
    (tomoshabinga «o'yin taxminan qachon tugaydi» uchun)."""
    return dict(con().execute("SELECT days, COUNT(*) FROM games WHERE mode='group' AND ts>=? AND size BETWEEN ? AND ? GROUP BY days",
                              (int(since), lo, hi)).fetchall())


def setting(k, default=None):
    r = con().execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
    return r[0] if r else default


def set_setting(k, v):
    with con():
        con().execute("INSERT INTO settings(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


def add_report(who, whom, why, lines):
    with con():
        con().execute("INSERT INTO reports(ts, who, whom, why, lines) VALUES(?,?,?,?,?)", (int(time.time()), who, whom, why, "\n".join(lines)[:1500]))


def reports_list(limit=30):
    """Oxirgi shikoyatlar: [(id, vaqt, kim, kimning ustidan, uning ismi, sabab, yozganlari, ko'rilganmi, shu odamga jami shikoyat, chetlatilganmi)]."""
    return con().execute("""SELECT r.id, r.ts, a.name, r.whom, b.name, r.why, r.lines, r.done,
                                   (SELECT COUNT(*) FROM reports x WHERE x.whom = r.whom),
                                   EXISTS(SELECT 1 FROM bans WHERE bans.uid = r.whom AND (bans.until = 0 OR bans.until > CAST(strftime('%s','now') AS INTEGER)))
                            FROM reports r LEFT JOIN users a ON a.uid = r.who LEFT JOIN users b ON b.uid = r.whom
                            ORDER BY r.id DESC LIMIT ?""", (limit,)).fetchall()


def report_done(rid):
    with con():
        con().execute("UPDATE reports SET done=1 WHERE id=?", (rid,))


# ---------------- so'rovnoma (ilova ichida): javoblar va natijalar
def survey_done(uid, sid):
    return con().execute("SELECT 1 FROM survey WHERE uid=? AND sid=? LIMIT 1", (uid, sid)).fetchone() is not None


def survey_save(uid, sid, answers, text=""):
    """answers: {savol: javob}; text — erkin taklif. Avval javob bergan bo'lsa False."""
    with con():
        if survey_done(uid, sid):
            return False
        now = int(time.time())
        rows = [(uid, sid, q, a, now) for q, a in answers.items()] + ([(uid, sid, "_text", text[:300], now)] if text else [])
        con().executemany("INSERT INTO survey(uid, sid, q, a, ts) VALUES(?,?,?,?,?)", rows)
        return True


def survey_stats(sid):
    """(javob berganlar soni, {savol: {javob: son}}, [(ism, erkin matn)])."""
    n = con().execute("SELECT COUNT(DISTINCT uid) FROM survey WHERE sid=?", (sid,)).fetchone()[0]
    out = {}
    for q, a, c in con().execute("SELECT q, a, COUNT(*) FROM survey WHERE sid=? AND q<>'_text' GROUP BY q, a", (sid,)):
        out.setdefault(q, {})[a] = c
    texts = con().execute("SELECT COALESCE(u.name, s.uid), s.a FROM survey s LEFT JOIN users u ON u.uid=s.uid "
                          "WHERE s.sid=? AND s.q='_text' ORDER BY s.ts DESC LIMIT 20", (sid,)).fetchall()
    return n, out, texts


def survey_rows(sid):
    """Har bir javob bergan odam (eng yangisi birinchi): [(uid, ism, {savol: javob, '_text': matn})] — bot egasi uchun ro'yxat."""
    out = {}
    for uid, name, q, a in con().execute("SELECT s.uid, u.name, s.q, s.a FROM survey s LEFT JOIN users u ON u.uid = s.uid "
                                         "WHERE s.sid=? ORDER BY s.ts DESC, s.rowid", (sid,)):
        out.setdefault(uid, [name or str(uid), {}])[1][q] = a
    return [(u, v[0], v[1]) for u, v in out.items()]


# ---------------------------------------------------------------- guruhlar, rayonlar
GCOLS = ("chat_id", "code", "code0", "title", "district", "official", "invite", "pin_id", "active", "note_t", "note_id", "ts", "note_code")
_GABC = "ABCDEFGHJKMNPQSTUVWXYZ23456789"                    # R harfisiz: rayon kodlari (R01…) bilan hech qachon to'qnashmaydi


def _group(row):
    return dict(zip(GCOLS, row)) if row else None


def group_by_chat(chat_id):
    return _group(con().execute(f"SELECT {','.join(GCOLS)} FROM groups WHERE chat_id=?", (chat_id,)).fetchone())


def group_by_code(code):
    """Guruh stol kodi bo'yicha (rayonga bog'langan guruhning avvalgi kodi ham tanilanadi — eski tugmalar ishlayveradi)."""
    return _group(con().execute(f"SELECT {','.join(GCOLS)} FROM groups WHERE code=? OR code0=? ORDER BY code=? DESC LIMIT 1",
                                (code, code, code)).fetchone())


def group_touch(chat_id, title=""):
    """Guruhni ro'yxatga oladi (bo'lmasa — doimiy 6 belgili stol kodi bilan yaratadi), nomini yangilaydi, faol deb belgilaydi."""
    import random
    with con():
        g = group_by_chat(chat_id)
        if not g:
            while True:
                code = "".join(random.choice(_GABC) for _ in range(6))
                if not con().execute("SELECT 1 FROM groups WHERE code=? OR code0=?", (code, code)).fetchone():
                    break
            con().execute("INSERT INTO groups(chat_id, code, title, ts) VALUES(?,?,?,?)", (chat_id, code, (title or "")[:80], int(time.time())))
        elif (title and title[:80] != g["title"]) or not g["active"]:
            con().execute("UPDATE groups SET title=?, active=1 WHERE chat_id=?", ((title or g["title"])[:80], chat_id))
        return group_by_chat(chat_id)


def group_bind(chat_id, district, code):
    """Guruhni rayonning rasmiy guruhi qiladi: stol kodi rayon kodiga (R05) o'tadi, avvalgi kod code0 da qoladi.
    Shu rayonga avval bog'langan boshqa guruh bo'lsa — u oddiy guruhga qaytadi (o'z eski kodi bilan)."""
    with con():
        old = con().execute("SELECT chat_id, code0 FROM groups WHERE official=1 AND district=? AND chat_id<>?", (district, chat_id)).fetchone()
        if old:                                             # a'zolar ro'yxati ham guruh bilan birga eski kodiga qaytadi
            con().execute("UPDATE groups SET official=0, district=NULL, code=COALESCE(code0, code), code0=NULL WHERE chat_id=?", (old[0],))
            if old[1]:
                _members_move(code, old[1])
        g = group_by_chat(chat_id)
        keep = g["code0"] if g["official"] else g["code"]   # qayta bog'lanayotgan bo'lsa, asl kod saqlanadi
        con().execute("UPDATE groups SET official=1, district=?, code=?, code0=? WHERE chat_id=?", (district, code, keep, chat_id))
        _members_move(g["code"], code)
        return group_by_chat(chat_id)


def _members_move(old, new):
    """Guruh stolining kodi o'zgardi — «mening stollarim» yozuvlari yangi kodga o'tadi."""
    if old and new and old != new:
        con().execute("UPDATE OR REPLACE group_members SET code=? WHERE code=?", (new, old))


def group_set(chat_id, **kw):
    """invite, pin_id, note_t, note_id, active — alohida maydonlarni yangilaydi."""
    ok = {k: v for k, v in kw.items() if k in ("invite", "pin_id", "note_t", "note_id", "note_code", "active", "title")}
    if ok:
        with con():
            con().execute(f"UPDATE groups SET {', '.join(k + '=?' for k in ok)} WHERE chat_id=?", (*ok.values(), chat_id))


def group_migrate(old, new):
    """Guruh superguruhga aylandi: chat id o'zgaradi, qolgan hammasi (kod, rayon, o'yinlar) saqlanadi."""
    with con():
        if not group_by_chat(new):
            con().execute("UPDATE groups SET chat_id=? WHERE chat_id=?", (new, old))
        con().execute("UPDATE games SET chat_id=? WHERE chat_id=?", (new, old))
        con().execute("UPDATE langs SET id=? WHERE id=? AND NOT EXISTS(SELECT 1 FROM langs WHERE id=?)", (new, old, new))


def groups_all(official=None):
    q = f"SELECT {','.join(GCOLS)} FROM groups WHERE active=1"
    if official is not None:
        q += " AND official=%d" % (1 if official else 0)
    return [_group(r) for r in con().execute(q + " ORDER BY district, ts")]


def district_group(d):
    """Rayonning rasmiy guruhi (bog'lanmagan bo'lsa None)."""
    return _group(con().execute(f"SELECT {','.join(GCOLS)} FROM groups WHERE official=1 AND active=1 AND district=?", (d,)).fetchone())


def member_touch(code, uid):
    """O'yinchi shu stolga o'tirdi: «mening stollarim» va shu stol xabarlari uchun yoziladi."""
    with con():
        con().execute("INSERT INTO group_members(code, uid, last_ts) VALUES(?,?,?) ON CONFLICT(code, uid) DO UPDATE SET last_ts=excluded.last_ts",
                      (code, uid, int(time.time())))


def my_tables(uid, limit=6):
    """O'yinchi o'ynagan guruh stollari: [(kod, guruh nomi)] — oxirgi o'ynagani birinchi."""
    return con().execute("""SELECT m.code, g.title FROM group_members m JOIN groups g ON g.code = m.code AND g.active = 1
                            WHERE m.uid=? ORDER BY m.last_ts DESC LIMIT ?""", (uid, limit)).fetchall()


def set_district(uid, d, min_gap, now=None):
    """Rayonni tanlaydi. Birinchi tanlov erkin; keyin min_gap soniyada bir marta. (bajarildimi, keyingi o'zgartirishgacha qolgan soniya)."""
    now = int(now or time.time())
    with con():
        r = con().execute("SELECT district, district_ts FROM users WHERE uid=?", (uid,)).fetchone()
        if not r:
            return False, 0
        if r[0] == d:
            return True, 0
        if r[0] and now - (r[1] or 0) < min_gap:
            return False, min_gap - (now - (r[1] or 0))
        con().execute("UPDATE users SET district=?, district_ts=? WHERE uid=?", (d, now, uid))
        return True, 0


def district_rank(since):
    """Rayonlar reytingi: {rayon: (faol o'yinchilar, o'yinlar, g'alabalar)} — shu vaqtdan beri hisobga olingan o'yinlar bo'yicha
    (o'yinchining HOZIRGI rayoni bo'yicha)."""
    q = """SELECT u.district, COUNT(DISTINCT p.uid), COUNT(*), COALESCE(SUM(p.won), 0)
           FROM parts p JOIN games g ON g.id = p.game_id JOIN users u ON u.uid = p.uid
           WHERE g.ts >= ? AND u.district BETWEEN 1 AND 98 GROUP BY u.district"""
    return {r[0]: (r[1], r[2], r[3]) for r in con().execute(q, (since,))}


# ---------------------------------------------------------------- statistika sahifasi uchun yozuvlar
_gate = None                                                # {(uid, shart): bajarilganmi} — bazaga har safar yozmaslik uchun


def _gates():
    global _gate
    if _gate is None:
        _gate = {(u, n): t1 is not None for u, n, t1 in con().execute("SELECT uid, need, t1 FROM gate")}
    return _gate


def gate_stop(uid, need):
    """O'yinchi shart («rayon tanlang» / «guruhga qo'shiling») oldida to'xtadi — birinchi martasi yoziladi."""
    if (uid, need) not in _gates():
        with con():
            con().execute("INSERT OR IGNORE INTO gate(uid, need, t0) VALUES(?,?,?)", (uid, need, int(time.time())))
        _gates()[(uid, need)] = False


def gate_pass(uid, need):
    """To'xtatilgan o'yinchi shartni bajardi (rayon tanladi / guruhga a'zo ekani tasdiqlandi)."""
    if _gates().get((uid, need)) is False:
        with con():
            con().execute("UPDATE gate SET t1=? WHERE uid=? AND need=? AND t1 IS NULL", (int(time.time()), uid, need))
        _gates()[(uid, need)] = True


def load_add(ts, online, playing):
    with con():
        con().execute("INSERT INTO load(ts, online, playing) VALUES(?,?,?) ON CONFLICT(ts) DO UPDATE SET "
                      "online=MAX(online, excluded.online), playing=MAX(playing, excluded.playing)", (int(ts), int(online), int(playing)))


def gstat_set(day, chat_id, n):
    with con():
        con().execute("INSERT INTO gstat(day, chat_id, n) VALUES(?,?,?) ON CONFLICT(day, chat_id) DO UPDATE SET n=excluded.n", (day, chat_id, int(n)))


def district_top(d, since, limit=10):
    """Rayonning shu davrdagi eng yaxshi o'yinchilari: [(uid, ism, g'alabalar, o'yinlar)]."""
    return con().execute("""SELECT u.uid, u.name, COALESCE(SUM(p.won), 0) w, COUNT(*) n
                            FROM parts p JOIN games g ON g.id = p.game_id JOIN users u ON u.uid = p.uid
                            WHERE g.ts >= ? AND u.district = ? GROUP BY u.uid ORDER BY w DESC, n DESC, u.uid LIMIT ?""", (since, d, limit)).fetchall()


def district_counts():
    """{rayon: o'yinchilar soni} — bot egasi uchun (stollarni ajratishdan oldin qaraladi)."""
    return dict(con().execute("SELECT district, COUNT(*) FROM users WHERE district IS NOT NULL GROUP BY district").fetchall())


def table_top(code, chat_id=0, limit=10):
    """Stol reytingi (g'alabalar): shu stol kodi yoki shu guruhda o'tgan o'yinlar bo'yicha."""
    return con().execute("""
        SELECT p.uid, (SELECT name FROM parts q WHERE q.uid=p.uid ORDER BY rowid DESC LIMIT 1), SUM(p.won), COUNT(*)
        FROM parts p JOIN games g ON g.id=p.game_id
        WHERE (g.code=? AND ? <> '') OR (g.chat_id=? AND ? <> 0) GROUP BY p.uid ORDER BY 3 DESC, 4 ASC LIMIT ?""",
                         (code, code, chat_id, chat_id, limit)).fetchall()


def support_add(uid, text):
    with con():
        return con().execute("INSERT INTO support(uid, ts, text) VALUES(?,?,?)", (int(uid), int(time.time()), str(text)[:2000])).lastrowid


def support_get(qid):
    r = con().execute("SELECT id, uid, ts, text, ans_ts, ans_by FROM support WHERE id=?", (int(qid),)).fetchone()
    return dict(zip(("id", "uid", "ts", "text", "ans_ts", "ans_by"), r)) if r else None


def support_done(qid, by):
    with con():
        con().execute("UPDATE support SET ans_ts=?, ans_by=? WHERE id=?", (int(time.time()), by, int(qid)))
