"""O'yindan tashqari rivojlanish: reyting va ligalar, XP va darajalar, kunlik vazifalar, sandiq, yutuqlar, PRO, do'st taklifi."""
import os
import time, random, datetime, json, re

import db
import cosmetics
import season
import elo

START_RATING = 500
LEAGUES = [(0, "bronze"), (600, "silver"), (750, "gold"), (900, "plat"), (1100, "diamond")]
XP_PLAY, XP_WIN, XP_ALIVE = 20, 25, 10
PAY_PLAY, PAY_WIN, PAY_ALIVE, PAY_BONUS = 10, 30, 10, 50
REF_GAMES = 3                                              # taklif qilingan do'st shuncha (hisobga olinadigan) o'yin o'ynasa — mukofot beriladi
REF_COINS, REF_GEMS, REF_PRIME = 100, 10, 1                # chaqirgan odamga, HAR BIR do'st uchun: tanga, olmos, Prime kuni (Nauka 20.11.2026)
REF_FRIEND = 100                                           # kelgan do'stning o'ziga: shuncha tanga va bitta sandiq
# Haftalik do'st chaqirish musobaqasi: hafta ichida eng ko'p do'sti REF_GAMES o'yin o'ynagan 3 kishiga (Prime kuni, olmos); kamida 1 do'st
REF_WEEK_PRIZES = [(14, 200), (7, 100), (3, 50)]
QUIZ_COINS = int(os.environ.get("QUIZ_COINS", "20"))        # guruhdagi viktorinaga to'g'ri javob uchun tanga (bir savolga bir marta)
PRO_PACKS = [("pro7", 50, 7), ("pro30", 150, 30)]           # ESKI (id, yulduz, kun): faqat yo'lda qolgan to'lov uchun; yangi sotuv — PRIME_PLANS
# Telegram Stars faqat ikki narsaga ketadi: Prime va olmos. Narxlarni (yulduz) bot egasi paneldan o'zgartira oladi (settings: 'prices').
PRIME_PLANS = [("w", 50, 7, 0), ("m", 150, 30, 50), ("y", 1200, 365, 700)]          # (id, yulduz, kun, sovg'a olmos)
GEM_PACKS = [("g50", 50, 50), ("g100", 100, 110), ("g250", 250, 290), ("g500", 500, 600), ("g1000", 1000, 1300)]   # (id, yulduz, olmos)
GEM_TEST = ("g1", 1, 1)                                     # faqat bot egasi ko'radi — to'lovni sinash uchun
STAR_RATE = 10                                             # bezakni to'g'ridan-to'g'ri Stars'ga olish: 10 tanga = 1 yulduz
# reklama manbasi belgisi: t.me/<bot>?start=s_<belgi> yoki ?startapp=s_<belgi> (kichik lotin harflari, raqam, _; 24 belgigacha)
SRC_PREFIX = "s_"
SRC_RE = re.compile(r"^[a-z0-9_]{1,24}$")
SRC_FRESH = 86400                                          # ro'yxatdan o'tganiga shuncha soniyadan oshmagan odamgina «yangi o'yinchi» sanaladi
SRC_WINDOW = 7 * 86400                                     # botdagi «Start» bosilgandan keyin ilova shuncha vaqt ichida ochilsa — o'sha manbaga yoziladi


def src_code(arg):
    """Havola parametri → manba belgisi ('' — bu reklama havolasi emas)."""
    arg = str(arg or "")
    code = arg[len(SRC_PREFIX):].lower() if arg[:len(SRC_PREFIX)].lower() == SRC_PREFIX else ""
    return code if SRC_RE.match(code) else ""


# kunlik vazifalar: (kalit, tur, maqsad, mukofot)
QUEST_SETS = [[("play", 2, 30), ("win", 1, 50), ("survive", 1, 40)], [("play", 3, 40), ("win", 1, 50), ("survive", 2, 60)],
              [("play", 4, 60), ("win", 2, 90), ("survive", 1, 40)]]


# ilova ichidagi so'rovnoma: (savol, [javob variantlari]); matnlar texts.APP da (sv_q_<savol>, sv_<savol>_<javob>)
# So'rovnomalar. Savol: (kalit, [javoblar]) yoki (kalit, [javoblar], (boshqa savol, javobi)) — uchinchisi shart: faqat o'sha savolga shu
# javob berilgan bo'lsa so'raladi. text: (kalit, shart) — oxiridagi erkin matn ('text' — taklif, 'nick' — Instagram niki); all — hali
# o'ynamaganlarga ham ko'rsatiladi; link — javobdan keyin taklif qilinadigan havola. Bir vaqtda bittasi faol (SURVEY muhit o'zgaruvchisi).
INSTA_URL = os.environ.get("INSTA_URL", "https://www.instagram.com/the_mafiakk")
SURVEYS = {
    "s1": {"id": "s1", "reward": 100, "text": ("text", None), "qs": [
        ("like", ["5", "4", "3", "2"]),
        ("want", ["tables", "friends", "tourn", "roles", "items", "voice"]),
        ("bad", ["wait", "fast", "voice", "bots", "rude", "rules", "none"]),
    ]},
    # Instagram orqali o'sish (25.11.2026): kim yordam bera oladi — Instagrami, obunachilari, Stories, Collab; niki (ixtiyoriy)
    "s2": {"id": "s2", "reward": 100, "all": True, "link": INSTA_URL, "text": ("nick", ("ig", "yes")), "qs": [
        ("help", ["yes", "some", "no"]),
        ("ig", ["yes", "no"]),
        ("fol", ["a", "b", "c", "d", "e"], ("ig", "yes")),
        ("story", ["yes", "no"], ("ig", "yes")),
        ("collab", ["yes", "maybe", "no"], ("ig", "yes")),
    ]},
}
SURVEY = SURVEYS.get(os.environ.get("SURVEY", "s2"))
NICK_RE = re.compile(r"[A-Za-z0-9._]{1,30}")


def clean_nick(text):
    """Instagram niki: @ va havola qismi olib tashlanadi; faqat ruxsat etilgan belgilar (lotin harf, raqam, nuqta, pastki chiziq), 30 gacha."""
    t = str(text or "").strip()
    t = re.sub(r"(?i)^(https?://)?(www\.)?instagram\.com/", "", t).split("?")[0].strip("/ ").lstrip("@")
    return t if NICK_RE.fullmatch(t) else str(text or "").strip()[:40]      # qoidaga sig'masa — yozilgani (40 belgigacha), egasi o'zi ko'radi


def _sv_ok(cond, ans):
    return not cond or ans.get(cond[0]) == cond[1]


def survey_for(uid):
    """Hali javob bermagan odam uchun faol so'rovnoma (javob bergan bo'lsa None)."""
    sv = SURVEY
    if not sv or db.survey_done(uid, sv["id"]):
        return None
    out = {"id": sv["id"], "reward": sv["reward"], "qs": [[q[0], q[1]] + ([list(q[2])] if len(q) > 2 else []) for q in sv["qs"]]}
    tx = sv.get("text")
    out["text"] = {"key": tx[0], "cond": list(tx[1]) if tx[1] else None} if tx else None
    for k in ("all", "link"):
        if sv.get(k):
            out[k] = sv[k]
    return out


def survey_answer(uid, sid, answers, text):
    """Javoblarni tekshirib saqlaydi va mukofot beradi: 'ok' | 'done' | 'bad'. Shartli savolga javob faqat sharti bajarilganda kutiladi."""
    sv = SURVEY
    if not sv or sid != sv["id"] or not isinstance(answers, dict):
        return "bad"
    ans = {str(k): str(v) for k, v in answers.items()}
    need = {q[0]: q[1] for q in sv["qs"] if _sv_ok(q[2] if len(q) > 2 else None, ans)}
    if set(ans) != set(need) or any(ans[q] not in need[q] for q in need):
        return "bad"
    tx = sv.get("text")
    text = str(text or "").strip() if tx and _sv_ok(tx[1], ans) else ""
    if tx and tx[0] == "nick":
        text = clean_nick(text)
    if not db.survey_save(uid, sid, ans, text):
        return "done"
    db.add_coins(uid, sv["reward"])
    return "ok"


def today():
    return datetime.date.today().isoformat()


def yesterday():
    return (datetime.date.today() - datetime.timedelta(days=1)).isoformat()


def week_id(d=None):
    y, w, _ = (d or datetime.date.today()).isocalendar()
    return f"{y}-W{w:02d}"


def week_left():
    """Hafta oxirigacha (dushanba 00:00) qolgan soniyalar."""
    n = datetime.datetime.now()
    nxt = (n + datetime.timedelta(days=7 - n.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((nxt - n).total_seconds())


def week_start(ts=None):
    """Shu vaqt kirgan haftaning boshi (dushanba 00:00, server vaqti — Toshkent) — soniyalarda."""
    d = datetime.datetime.fromtimestamp(ts if ts is not None else time.time())
    return int((d - datetime.timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())


def ref_week_view(uid=0, now=None):
    """Haftalik do'st chaqirish musobaqasi (ilova uchun): shu haftaning beshligi, o'zining natijasi, sovrinlar, qolgan vaqt."""
    a = week_start(now)
    b = a + 7 * 86400
    return {"top": [[n or str(u), k] for u, n, k in db.ref_week(a, b, 5)], "me": db.ref_week_of(uid, a, b) if uid else 0,
            "prizes": REF_WEEK_PRIZES, "left": max(0, b - int(now if now is not None else time.time())), "need": REF_GAMES}


def ref_week_close(prev_start):
    """Hafta tugadi: o'tgan haftaning (prev_start dan boshlangan) g'oliblariga sovrin beriladi. Natija: [(uid, ism, do'stlar soni, o'rin, kun, olmos)].
    Takror chaqirilmasligi chaqiruvchining zimmasida (server.week_roll sozlamada belgilaydi)."""
    out = []
    for place, ((uid, name, n), (days, gems)) in enumerate(zip(db.ref_week(prev_start, prev_start + 7 * 86400, len(REF_WEEK_PRIZES)), REF_WEEK_PRIZES), 1):
        if not db.get_user(uid):
            continue
        db.set_pro(uid, days)
        db.add_gems(uid, gems)
        db.add_grant(uid, "prime", days, "refweek")
        db.add_grant(uid, "gems", gems, "refweek")
        out.append((uid, name or str(uid), n, place, days, gems))
    return out


def league(rating):
    return [name for lo, name in LEAGUES if rating >= lo][-1]


def lvl_info(xp):
    """(daraja, shu darajadagi XP, keyingi darajagacha kerak XP)."""
    lvl, need = 1, 100
    while xp >= need:
        xp -= need
        lvl += 1
        need = 100 + 60 * (lvl - 1)
    return lvl, xp, need


def is_pro(u):
    return bool(u) and u["pro_until"] > time.time()


# Qo'llab-quvvatlovchi darajasi — jami donat bo'yicha (Stars hisobida; summa hech qayerda ko'rsatilmaydi): 1 bronza … 4 olmos
TIERS = (50, 500, 2000, 5000)


def tier(donated):
    return sum(1 for x in TIERS if (donated or 0) >= x)


def badge(u):
    """O'yinchining ko'rinadigan belgilari: (Prime'mi, qo'llab-quvvatlovchi darajasi 0…4)."""
    return (is_pro(u), tier(u.get("donated"))) if u else (False, 0)


def star_value(kind, amount):
    """Qo'lda sotilgan Prime/olmos/tanganing Stars hisobidagi qiymati (donat hisobiga qo'shiladi): hafta 50⭐, oy 150⭐, yil 1200⭐; olmos 1⭐;
    tanga — do'kondagi kurs bo'yicha (STAR_RATE tanga = 1⭐)."""
    if amount <= 0:
        return 0
    if kind == "gems":
        return amount
    if kind == "coins":
        return star_price(amount)
    if amount >= 365:
        return round(amount * 1200 / 365)
    return round(amount * 5) if amount >= 30 else round(amount * 50 / 7)


def give(uid, kind, amount, note="", paid=False):
    """Bot egasi qo'lda beradi (yoki qaytarib oladi): kind 'prime' — kun, 'gems' — olmos, 'coins' — tanga. paid — sotilgan (donat hisobiga
    yoziladi), aks holda sovg'a. Qaytarib olishda olmos va tanga noldan pastga tushmaydi.
    Natija: {'pro': Prime'ning qolgan soniyasi, 'gems': olmos qoldig'i, 'coins': tanga qoldig'i} yoki None (bunday o'yinchi yo'q / noto'g'ri so'rov)."""
    if kind not in ("prime", "gems", "coins") or not isinstance(amount, int) or abs(amount) > 100000 or not db.get_user(uid):
        return None
    if kind == "coins" and not amount:                         # 0 faqat Prime uchun ma'noli (to'xtatish)
        return None
    stars = star_value(kind, amount) if paid else 0
    if kind == "prime":
        db.set_pro(uid, amount)
    elif kind == "gems":
        db.add_gems(uid, amount)
    else:
        db.add_coins(uid, max(amount, -db.coins(uid)))
    if stars:
        db.add_donated(uid, stars)
    db.add_grant(uid, kind, amount, note, paid and amount > 0, stars)
    return {"pro": max(0, int(db.get_user(uid)["pro_until"] - time.time())), "gems": db.gems(uid), "coins": db.coins(uid)}


def star_price(coins):
    return max(1, -(-coins // STAR_RATE))


def quests_today(uid, day=None):
    day = day or today()
    qs = QUEST_SETS[datetime.date.fromisoformat(day).toordinal() % len(QUEST_SETS)]
    have = db.quests_of(uid, day)
    return [{"key": k, "goal": g, "reward": r, "prog": min(g, have.get(k, (0, 0))[0]), "done": bool(have.get(k, (0, 0))[1])} for k, g, r in qs]


def achievements(uid, u=None):
    u = u or db.get_user(uid) or {"xp": 0, "rating": START_RATING}
    g, w, s, roles = db.user_stats(uid)
    evil_w = sum(rw or 0 for r, _, rw in roles if r in ("don", "mafia", "lawyer", "spy"))
    have = {"first_game": g >= 1, "first_win": w >= 1, "games_10": g >= 10, "games_50": g >= 50, "wins_10": w >= 10,
            "mafia_win": evil_w >= 1, "survivor_10": s >= 10, "style_5": len(db.owned_cos(uid)) >= 5,
            "lvl_5": lvl_info(u["xp"])[0] >= 5, "gold": u["rating"] >= 750}
    return [k for k, v in have.items() if v]


ACH_ALL = ["first_game", "first_win", "games_10", "games_50", "wins_10", "mafia_win", "survivor_10", "style_5", "lvl_5", "gold"]


def apply_game(players, practice, draw=False):
    """O'yin yakuni. players: [(uid, g'olibmi, tirikmi)] — faqat odamlar. Har biriga natija: tanga, reyting, XP, vazifalar, sandiq.
    draw — durang (hech kim tirik qolmadi): g'olib yo'q, reyting hech kimda o'zgarmaydi (tanga va XP qatnashgani uchun beriladi)."""
    out = {}
    users = {uid: db.get_user(uid) for uid, _, _ in players}
    wins = [uid for uid, won, _ in players if won]
    loses = [uid for uid, won, _ in players if not won]
    avg = lambda ids: sum((users[i] or {}).get("rating", START_RATING) for i in ids) / len(ids) if ids else START_RATING
    exp = 1 / (1 + 10 ** ((avg(loses) - avg(wins)) / 400))
    gain = max(8, min(24, round(24 * (1 - exp) * 2)))       # kuchli raqibni yutgan ko'proq oladi
    loss = max(5, round(gain * 0.7))
    day, wk = today(), week_id()
    for uid, won, alive in players:
        u = users[uid]
        r = {"coins": 0, "rating": 0, "xp": 0, "quests": [], "lvl_up": 0, "chest": 0, "pro": is_pro(u), "new_rating": (u or {}).get("rating", START_RATING)}
        out[uid] = r
        if practice or not u:
            continue
        r["coins"] = (PAY_PLAY + PAY_WIN * won + PAY_ALIVE * alive) * (2 if r["pro"] else 1)
        r["rating"] = 0 if draw else (gain if won else -min(loss, u["rating"]))
        r["xp"] = XP_PLAY + XP_WIN * won + XP_ALIVE * alive
        lvl0 = lvl_info(u["xp"])[0]
        db.add_progress(uid, r["rating"], r["xp"], wk, (gain if won else 0) + 5)
        r["new_rating"] = u["rating"] + r["rating"]
        if lvl_info(u["xp"] + r["xp"])[0] > lvl0:           # yangi daraja — sandiq
            r["lvl_up"] = lvl_info(u["xp"] + r["xp"])[0]
            r["chest"] += 1
        for q in quests_today(uid, day):                    # kunlik vazifalar
            inc = 1 if q["key"] == "play" or (q["key"] == "win" and won) or (q["key"] == "survive" and alive) else 0
            if inc:
                prog, _ = db.quest_add(uid, day, q["key"])
                if prog >= q["goal"] and db.quest_pay(uid, day, q["key"]):
                    r["coins"] += q["reward"]
                    r["quests"].append(q["key"])
        qs = quests_today(uid, day)
        if all(q["done"] for q in qs) and db.quest_pay(uid, day, "_all"):
            r["chest"] += 1                                 # hammasi bajarildi — sandiq
        if r["chest"]:
            db.add_chest(uid, r["chest"])
        db.add_coins(uid, r["coins"])
        ref = db.ref_game(uid, REF_GAMES)                   # taklif mukofoti
        if ref:
            db.add_coins(uid, REF_FRIEND)                   # kelgan do'stga: tanga va sandiq
            db.add_chest(uid, 1)
            r["ref_coins"] = REF_FRIEND
            if ref_reward(ref):                             # chaqirgan odamga: tanga, olmos, Prime kuni (server unga xabar beradi)
                r["ref_to"] = ref
    return out


def ref_reward(uid):
    """Do'st chaqirgan odamga mukofot (har bir do'st uchun bir marta — db.ref_game kafolatlaydi): tanga, olmos, Prime kuni.
    Sovg'a sifatida yoziladi (grants, belgi 'ref'): donat hisobiga va qo'llab-quvvatlovchi darajasiga kirmaydi. Bunday o'yinchi yo'q — False."""
    if not db.get_user(uid):
        return False
    db.add_coins(uid, REF_COINS)
    db.add_gems(uid, REF_GEMS)
    db.set_pro(uid, REF_PRIME)
    db.add_grant(uid, "gems", REF_GEMS, "ref")
    db.add_grant(uid, "prime", REF_PRIME, "ref")
    return True


def apply_elo(game_id, players, winner, size):
    """O'yindan keyin Elo (hozircha YASHIRIN: o'yinchiga ko'rsatilmaydi, formulani haqiqiy o'yinlarda tekshirish uchun).
    players: [{'uid', 'role0', 'bot', 'quit', 'track'}] — stoldagi hamma (botlar tomon kuchini hisoblashda 1000 bilan qatnashadi).
    Durang va uzilgan o'yinda hech narsa o'zgarmaydi. Natija: {uid: o'zgarish}."""
    if winner not in elo.SIDES:
        return {}
    have = db.elo_of(p["uid"] for p in players if not p["bot"])
    rows = [{"uid": p["uid"], "side": elo.side_of(p["role0"]), "elo": have.get(p["uid"], (elo.START, 0))[0], "n": have.get(p["uid"], (elo.START, 0))[1],
             "rated": not p["bot"] and p["uid"] in have, "quit": p.get("quit"), "track": p.get("track")} for p in players]
    learned = db.priors_of(size)
    res = elo.elo_deltas(rows, winner, size, learned)
    role0 = {p["uid"]: p["role0"] for p in players}
    exp = elo.side_expected(rows, size)                    # BOSHLANG'ICH ulush bilan kutilgani: tuzatish shunga nisbatan hisoblanadi
    db.apply_elo(game_id, [(uid, role0[uid], have[uid][0], r["d"], r["f"]) for uid, r in res.items()], size, exp, winner)
    return {uid: r["d"] for uid, r in res.items()}


def open_chest(uid, rnd=random):
    """Sandiqni ochadi: {'coins': n} yoki {'item': 'hat:cap'}; sandiq yo'q bo'lsa None."""
    if not db.take_chest(uid):
        return None
    x = rnd.random()
    if x < 0.1:
        owned = db.owned_cos(uid)
        pool = [f"{part}:{v}" for part, vs in cosmetics.CATALOG.items() for v, pr in vs.items() if 0 < pr <= cosmetics.CHEST_MAX and f"{part}:{v}" not in owned
                and f"{part}:{v}" not in cosmetics.PRIME | cosmetics.hidden()]
        if pool:
            item = rnd.choice(pool)
            db.grant_cos(uid, item)
            return {"item": item}
    n = rnd.randint(150, 300) if x < 0.3 else rnd.randint(40, 120)
    db.add_coins(uid, n)
    return {"coins": n}


# Qaraqalpaq tili bayramı aksiyası (01.12.2026, Nauka: «búgin Qaraqalpaq tili bayramı menen aksiya: 9999 sum — 1 ay Prime, 9999 teńge,
# 99 almaz, 9 túrli jańa jıl kiyimi óziń saylap alasań; aksiya 20:00 den 23:59 ǵa shekem bas bette úlken bolıp kórinip tursın»).
# To'lov — Prime kabi bot egasiga (ilovadagi tugma chatni tayyor xabar bilan ochadi); to'lovdan keyin egasi /aksiya <id> yoki paneldagi
# tugma bilan beradi (aksiya_give). Tugagach ham berish mumkin (vaqtida to'laganlarga) — vaqt faqat ko'rinishni boshqaradi.
# 01.12.2026 18:50 Nauka: «aksiya erteń keshke shekem dawam etsin» — 2-dekabr 23:59:59 gacha.
AKSIYA = {"id": "kaa-til-2026", "from": datetime.datetime(2026, 12, 1, 20, 0), "to": datetime.datetime(2026, 12, 3, 0, 0),
          "som": 9999, "days": 30, "coins": 9999, "gems": 99, "picks": 9}
AKS_SHOW_BEFORE = 12 * 3600                                    # mijoz shuncha oldin biladi (o'zi 20:00 da ko'rsatadi, 23:59:59 da yashiradi)
# 02.12.2026 Nauka: «Aksiya — <karta>. Ótkerip chegin jibersin, keyin men botтan kórip Prime beremen»: kartaga o'tkazadi, chek rasmini botga
# yuboradi — bot egasiga «🎉 Aksiya beriw» tugmasi bilan uzatadi (tgbot.on_receipt). Karta raqami — .env AKSIYA_CARD (bo'sh — eski yo'l: egasi chati).
AKS_CARD = re.sub(r"\D", "", os.environ.get("AKSIYA_CARD", ""))
AKS_GRACE = 2 * 86400                                          # aksiya tugagandan keyin ham shuncha vaqt kelgan chek ostida «Aksiya beriw» tugmasi bor


def aksiya_view(now=None):
    """Mijozga: aksiya bugun bo'lsa — vaqtlari (unix, server soati) va tarkibi; aks holda None. Mijoz server vaqti bilan o'zi sanaydi."""
    now = time.time() if now is None else now
    a = AKSIYA
    t0, t1 = int(a["from"].timestamp()), int(a["to"].timestamp())
    if not (t0 - AKS_SHOW_BEFORE <= now < t1):
        return None
    last = a["to"] - datetime.timedelta(seconds=1)                 # oxirgi daqiqa (mijozda: «2-dekabr 23:59 ǵa shekem»)
    return {"id": a["id"], "from": t0, "to": t1, "now": int(now), "day": last.day, "card": AKS_CARD,
            **{k: a[k] for k in ("som", "days", "coins", "gems", "picks")}}


def aksiya_on(now=None):
    a, now = AKSIYA, time.time() if now is None else now
    return a["from"].timestamp() <= now < a["to"].timestamp()


def aksiya_live(now=None):
    """Chek ostida «Aksiya beriw» tugmasi: aksiya vaqtida va tugaganidan keyin AKS_GRACE ichida (oxirgi daqiqada to'laganlar uchun)."""
    a, now = AKSIYA, time.time() if now is None else now
    return a["from"].timestamp() <= now < a["to"].timestamp() + AKS_GRACE


def aksiya_given(uid):
    """Bu odamga aksiya to'plami necha marta berilgan (shu aksiya davrida; aksiya_give yozgan «aksiya …» belgili Prime)."""
    a = AKSIYA
    return db.con().execute("SELECT COUNT(*) FROM grants WHERE uid=? AND kind='prime' AND note LIKE 'aksiya%' AND ts>=?",
                            (uid, int(a["from"].timestamp()) - 86400)).fetchone()[0]


def aksiya_give(uid, note=""):
    """Aksiya to'plamini beradi: Prime (sotilgan — donat hisobiga), tanga, olmos va bayram kiyimini tanlash huquqi.
    Natija: give() kabi {'pro', 'gems', 'coins'} + 'picks'; bunday o'yinchi yo'q — None."""
    a = AKSIYA
    if not db.get_user(uid):
        return None
    note = (f"aksiya: {note}" if note and not note.startswith("aksiya") else note or f"aksiya {a['som']} sum")[:120]   # aksiya_given sanashi uchun
    give(uid, "prime", a["days"], note, True)
    give(uid, "coins", a["coins"], note, False)
    res = give(uid, "gems", a["gems"], note, False)
    db.add_ny_picks(uid, a["picks"])
    return dict(res, picks=db.ny_picks(uid))


NY_GIFT_CHANCE = 0.05          # 01.12.2026 Nauka «Ауа»: oddiy kunlarda buyum chiqishi 12% → 5% (bayram to'plami tekinga tarqalib ketmasin)
NY_GIFT_MAX = 3000             # sovg'adan faqat shu narxgacha bo'lgan (arzon) bayram buyumlari chiqadi; qimmatlari — faqat sotib olinadi


def ny_gift(uid, rnd=random, now=None):
    """Bayram sovg'asi — mavsumda kuniga bitta (season.py): {'coins': n} yoki {'item': 'acc:bell'}; bugun olingan yoki mavsum emas — None.
    31-dekabr va 1-yanvarda — kafolatli bayram buyumi (arzonlari hammasi bor bo'lsa 300–500 tanga), boshqa kunlari NY_GIFT_CHANCE buyum,
    qolgani tanga. Buyum faqat NY_GIFT_MAX tangagacha bo'lganlardan (Prime/olmos buyumlari chiqmaydi)."""
    if not season.on(now):
        return None
    kind = season.day_kind(now)
    owned = db.owned_cos(uid)
    pool = sorted(it for it in cosmetics.NY if it not in owned and it not in cosmetics.PRIME and 0 < (cosmetics.price(it) or 0) <= NY_GIFT_MAX)
    item = rnd.choice(pool) if pool and (kind == "eve" or rnd.random() < NY_GIFT_CHANCE) else None
    coins = 0 if item else rnd.randint(300, 500) if kind == "eve" else rnd.randint(60, 150) if kind == "dec" else rnd.randint(40, 100)
    if not db.ny_gift_take(uid, today(), item or f"coins:{coins}"):
        return None
    if item:
        db.grant_cos(uid, item)
        return {"item": item}
    db.add_coins(uid, coins)
    return {"coins": coins}


def prices():
    """Bot egasi o'zgartirgan Stars narxlari: {reja yoki to'plam id: yulduz}."""
    try:
        d = json.loads(db.setting("prices") or "{}")
        return {k: int(v) for k, v in d.items() if isinstance(v, int) and 1 <= v <= 100000}
    except (ValueError, TypeError, AttributeError):
        return {}


def prime_plans():
    pr = prices()
    return [(i, pr.get(i, s), d, g) for i, s, d, g in PRIME_PLANS]


def gem_packs(admin=False):
    pr = prices()
    return ([GEM_TEST] if admin else []) + [(i, pr.get(i, s), g) for i, s, g in GEM_PACKS]


def set_price(pid, stars):
    """Bitta reja yoki to'plam narxini o'zgartiradi (1…100000 yulduz). Noto'g'ri bo'lsa False."""
    if pid not in {p[0] for p in PRIME_PLANS + GEM_PACKS} or not isinstance(stars, int) or not 1 <= stars <= 100000:
        return False
    pr = prices()
    pr[pid] = stars
    db.set_setting("prices", json.dumps(pr))
    return True


def purchase(kind, arg, uid, admin=False):
    """Telegram Stars'ga sotiladigan narsa: (yulduz, nima beriladi) yoki None. Narx va mukofot faqat shu yerda belgilanadi.
    Yangi sotuv: 'prime' va 'gems'. 'coins', 'pro', 'cos' — eski turlar, faqat yo'lda qolgan to'lov yo'qolmasligi uchun."""
    if kind == "prime":
        pk = next((p for p in prime_plans() if p[0] == arg), None)
        return (pk[1], dict({"pro": pk[2]}, **({"gems": pk[3]} if pk[3] else {}))) if pk else None
    if kind == "gems":
        pk = next((p for p in gem_packs(admin) if p[0] == arg), None)
        return (pk[1], {"gems": pk[2]}) if pk else None
    if kind == "coins":
        pk = cosmetics.pack(arg, admin=admin)
        return (pk[1], {"coins": pk[2]}) if pk else None
    if kind == "pro":
        pk = next((p for p in PRO_PACKS if p[0] == arg), None)
        return (pk[1], {"pro": pk[2]}) if pk else None
    if kind == "cos":
        pr = cosmetics.price(arg)
        if pr and arg not in db.owned_cos(uid) and (arg not in cosmetics.PRIME or is_pro(db.get_user(uid))):
            return star_price(pr), {"item": arg}
    return None


def grant(uid, g):
    """To'lovdan keyin mukofotni beradi (tanga db.add_payment ichida qo'shiladi)."""
    if "pro" in g:
        db.add_pro(uid, g["pro"])
    if "item" in g:
        db.grant_cos(uid, g["item"])


# ---------------------------------------------------------------- reklama topshiriqlari (28.11.2026, Nauka: «odam tortish uchun Topshiriqlar
# bo'limi: bio'ga matn — har kuni olmos, story uchun chiroyli maqtanadigan rasm»). 1 olmos ≈ 1 ⭐ — shuning uchun tekshirib bo'lmaydigan
# ishga kichik, haqiqatan odam olib kelganiga (havola orqali kelib 3 o'yin o'ynagan do'st — REF_*) katta mukofot.
TASK_MIN_GAMES = 3                                         # topshiriqlar shuncha reytingli o'yindan keyin ochiladi (bir kunlik akkauntlarga qarshi)
BIO_GEMS, BIO_STREAK, BIO_STREAK_GEMS = 2, 7, 10           # bio'da havola turgan har kun uchun; har 7 kun uzluksiz — qo'shimcha
BIO_MISS_OFF = 3                                           # kunlik tekshiruvda ketma-ket shuncha marta topilmasa — kuzatish to'xtaydi
STORY_GEMS = 3                                             # story tugmasi (kuniga bir marta; bot story qo'yilganini ko'ra olmaydi)
STORY_LIFE = 24 * 3600                                     # Telegram story'si shuncha vaqtda o'chadi — keyin «story'ingiz o'chdi» xabari (bir marta)
CARD_COINS = 50                                            # taklif kartasini chatga yuborish (kuniga bir marta)
BIO_TPL = ("🎭 Mafiyada meni jeńip kór 👉 {link}", "🕵️ Mafiya oynayman, qosıl 👉 {link}")


def bio_texts(link):
    """Bio uchun tayyor matnlar (70 belgigacha — oddiy akkaunt chegarasi)."""
    link = re.sub(r"^https?://", "", link or "")
    return [t.format(link=link) for t in BIO_TPL if len(t.format(link=link)) <= 70] if link else []


def bio_has(bio, uid, bot):
    """Bio'da shu odamning shaxsiy havolasi bormi (t.me/<bot>?start=ref<uid> yoki startapp=…)."""
    return bool(bio and bot and re.search(rf"{re.escape(bot)}\?start(app)?=ref{uid}(?!\d)", bio, re.I))


def tasks_ok(uid):
    return db.user_stats(uid)[0] >= TASK_MIN_GAMES


# 30.11.2026, Nauka: «bot kuniga tasodifiy 3 marta tekshirsin, uchalasida ham bo'lsa — sovg'a, bo'lmasa — «siz o'chirib tashlagansiz» deb xabar».
BIO_WIN = tuple(tuple(int(h) * 60 for h in w.split("-")) for w in os.environ.get("BIO_WIN", "9-13,13-18,18-23").split(","))   # oynalar (Toshkent, soat)
BIO_CHECKS = len(BIO_WIN)                                  # har oynada bitta tasodifiy tekshiruv
BIO_LATE = 10                                              # server o'chiq paytda shuncha daqiqadan ko'proq o'tib ketgan tekshiruv — o'tgan deb hisoblanadi


def bio_times(uid, day):
    """Shu odamning shu kungi tekshiruv vaqtlari (kun boshidan daqiqa; har oynadan bittadan). Tuz bazada — vaqtni oldindan bilib bo'lmaydi."""
    salt = db.setting("bio_salt")
    if not salt:
        salt = "%016x" % random.SystemRandom().getrandbits(64)
        db.set_setting("bio_salt", salt)
    r = random.Random(f"{salt}|{uid}|{day}")
    return [r.randrange(a, b) for a, b in BIO_WIN]


def bio_today(uid, day):
    """Bugungi tekshiruvlar: (o'tkazilgani, bio'da havola chiqqani)."""
    p = db.promo(uid)
    return (p["ck_n"], p["ck_ok"]) if p["ck_day"] == day else (0, 0)


def bio_enroll(uid, found, mins, day=None):
    """«✅ Tekshirish» tugmasi: o'zi sovg'a bermaydi — kuzatishni yoqadi va bugungi holatni aytadi (aks holda bir daqiqaga qo'yib,
    tugmani bosib, o'chirib qo'yish mumkin edi). Bugungi tekshiruvlardan biri o'tib ketgan bo'lsa — bugun sovg'a yo'q (late).
    Qaytaradi {'ok', 'new', 'late', 'n', 'k', 'paid', 'streak'}."""
    day = day or today()
    if not found:
        return {"ok": False}
    p = db.promo(uid)
    n, k = bio_today(uid, day)
    paid = bool(db.quests_of(uid, day).get("t_bio", (0, 0))[1])
    new = not p["bio_on"]
    if new:
        n = sum(t <= mins for t in bio_times(uid, day))
        k = 0
        db.promo_set(uid, bio_on=1, bio_miss=0, ck_day=day, ck_n=n, ck_ok=k)
    return {"ok": True, "new": new, "late": n > k, "n": n, "k": k, "paid": paid, "streak": p["bio_streak"] if p["bio_day"] == day else 0}


def bio_due(uid, day, mins):
    """Shu daqiqada bu odamning bio'sini tekshirish kerakmi. Kunning birinchi qarashida server o'chiq paytda (deploy) BIO_LATE daqiqadan
    ko'proq o'tib ketgan tekshiruvlar o'tgan deb hisoblanadi (oxirgisi doim haqiqiy tekshiriladi)."""
    p = db.promo(uid)
    if not p["bio_on"]:
        return False
    times = bio_times(uid, day)
    if p["ck_day"] != day:
        n = k = min(sum(t + BIO_LATE <= mins for t in times), len(times) - 1)
        db.promo_set(uid, ck_day=day, ck_n=n, ck_ok=k)
    else:
        n, k = p["ck_n"], p["ck_ok"]
    return n == k and n < len(times) and times[n] <= mins


def bio_scan_due(p, uid, day, mins):
    """Bio'si hali kuzatilmayotgan odam (30.11.2026, Nauka: «Tekshirish tugmasi kerak emas»): bugungi tasodifiy vaqtlardan yangisi keldimi.
    p — db.bio_cands qatori. Server o'chiq bo'lib bir nechtasi o'tib ketgan bo'lsa — bitta tekshiruv hammasi o'rniga."""
    done = p["ck_n"] if p["ck_day"] == day else 0
    return sum(t <= mins for t in bio_times(uid, day)) > done


def bio_scan(uid, found, day, mins):
    """Kuzatilmayotgan odamning tasodifiy tekshiruvi. Havola topilsa — kuzatish o'zi yoqiladi: kunning birinchi tekshiruvi bo'lsa bugun ham
    sovg'a mumkin (bu tekshiruv sanaladi), aks holda ertadan. Topilmasa — hech narsa (xabar ham yo'q). Qaytaradi {'ev': 'on', 'late'} yoki None."""
    passed = max(1, sum(t <= mins for t in bio_times(uid, day)))
    if not found:
        db.promo_set(uid, ck_day=day, ck_n=passed, ck_ok=0)
        return None
    first = passed == 1
    db.promo_set(uid, bio_on=1, bio_miss=0, ck_day=day, ck_n=passed, ck_ok=1 if first else 0)
    return {"ev": "on", "late": not first}


def bio_mark(uid, found, day=None):
    """Tasodifiy tekshiruv natijasi. Qaytaradi {'ev': 'ok'} (bor, hali oxirgisi emas), {'ev': 'paid', 'paid', 'bonus', 'streak'}
    (hammasida bor edi) yoki {'ev': 'bad', 'off'} (topilmadi: bugungi sovg'a yo'q, uzluksiz sanoq uziladi; BIO_MISS_OFF kun
    ketma-ket topilmasa — kuzatish to'xtaydi)."""
    day = day or today()
    n, k = bio_today(uid, day)
    if found:
        db.promo_set(uid, ck_day=day, ck_n=n + 1, ck_ok=k + 1)
        return {"ev": "paid", **bio_pay(uid, day)} if k + 1 >= BIO_CHECKS else {"ev": "ok", "n": n + 1}
    miss = db.promo(uid)["bio_miss"] + 1
    db.promo_set(uid, ck_day=day, ck_n=n + 1, ck_ok=k, bio_streak=0, bio_miss=miss, bio_on=int(miss < BIO_MISS_OFF))
    return {"ev": "bad", "off": miss >= BIO_MISS_OFF}


def bio_pay(uid, day):
    """Kunning hamma tekshiruvida havola bor edi: BIO_GEMS olmos (kuniga bir marta), har BIO_STREAK kun uzluksiz — yana BIO_STREAK_GEMS."""
    p = db.promo(uid)
    prev = (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()
    streak = p["bio_streak"] if p["bio_day"] == day else p["bio_streak"] + 1 if p["bio_day"] == prev and p["bio_streak"] else 1
    paid = bonus = 0
    if db.quest_pay(uid, day, "t_bio"):
        paid = BIO_GEMS
        db.add_gems(uid, BIO_GEMS)
        db.add_grant(uid, "gems", BIO_GEMS, "bio")
        if streak % BIO_STREAK == 0:
            bonus = BIO_STREAK_GEMS
            db.add_gems(uid, BIO_STREAK_GEMS)
            db.add_grant(uid, "gems", BIO_STREAK_GEMS, f"bio {streak} kun")
    db.promo_set(uid, bio_day=day, bio_streak=streak, bio_best=max(streak, p["bio_best"]), bio_miss=0)
    return {"paid": paid, "bonus": bonus, "streak": streak}


def story_claim(uid, day=None):
    """Story tugmasi: kuniga bir marta STORY_GEMS olmos (topshiriqlar ochilgan bo'lsa). Berilgan olmos soni."""
    day = day or today()
    p = db.promo(uid)
    db.promo_set(uid, story_n=p["story_n"] + 1)
    if not tasks_ok(uid):
        return 0
    db.promo_set(uid, story_ts=int(time.time()))            # oxirgi story — 24 soatdan keyin «o'chdi» xabari (yangisi qo'yilmasa)
    if not db.quest_pay(uid, day, "t_story"):
        return 0
    db.add_gems(uid, STORY_GEMS)
    db.add_grant(uid, "gems", STORY_GEMS, "story")
    return STORY_GEMS


def card_claim(uid, day=None):
    """Taklif kartasini yuborish: kuniga bir marta CARD_COINS tanga. Berilgan tanga soni."""
    day = day or today()
    if not tasks_ok(uid) or not db.quest_pay(uid, day, "t_card"):
        return 0
    db.add_coins(uid, CARD_COINS)
    return CARD_COINS


def tasks_view(uid, day=None):
    day = day or today()
    g, w, *_ = db.user_stats(uid)
    p, have, (came, done) = db.promo(uid), db.quests_of(uid, day), db.ref_counts(uid)
    ck = bio_today(uid, day)
    paid = lambda k: bool(have.get(k, (0, 0))[1])
    prev = (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()
    streak = p["bio_streak"] if p["bio_day"] in (day, prev) else 0
    n, k = ck
    if paid("t_bio"):
        st, marks = "done", ["ok"] * BIO_CHECKS
    elif not p["bio_on"]:
        st, marks = "off" if p["bio_miss"] >= BIO_MISS_OFF else "none", []
    elif n > k:                                            # bugun o'tmadi: havola yo'qolgan (miss) yoki kun o'rtasida topilgan (sovg'a ertadan)
        st = "fail" if p["bio_miss"] else "late"
        marks = ["ok"] * k + (["no"] if st == "fail" else []) + ["-"] * BIO_CHECKS
    else:
        st, marks = "wait", ["ok"] * k + ["wait"] * BIO_CHECKS
    return {"ok": g >= TASK_MIN_GAMES, "need": TASK_MIN_GAMES, "games": g, "wins": w,
            "bio": {"on": bool(p["bio_on"]), "today": paid("t_bio"), "streak": streak, "best": p["bio_best"], "gems": BIO_GEMS,
                    "every": BIO_STREAK, "bonus": BIO_STREAK_GEMS, "ck": ck[1], "of": BIO_CHECKS, "lost": ck[0] > ck[1],
                    "st": st, "marks": marks[:BIO_CHECKS], "win": [f"{a // 60}–{b // 60}" for a, b in BIO_WIN], "off": BIO_MISS_OFF},
            "story": {"today": paid("t_story"), "gems": STORY_GEMS}, "card": {"today": paid("t_card"), "coins": CARD_COINS},
            "ref": {"came": came, "done": done, "gems": REF_GEMS, "coins": REF_COINS, "prime": REF_PRIME}}


# ---------------------------------------------------------------- Prime do'koni (28.11.2026): olmosni Prime'ga almashtirish, so'mdagi narxlar
GEM_PRIME = (150, 7)                                       # 150 olmos = 7 kun Prime (topshiriqlar bilan bog'liq: faol reklamachi oyiga ~1 hafta)
PRIME_SOM = {"w": 7000, "m": 20000, "y": 150000}           # ilovada ko'rsatiladigan narx (so'm); bot egasi /primebaha bilan o'zgartiradi


def prime_som():
    try:
        d = json.loads(db.setting("prime_som") or "{}")
    except ValueError:
        d = {}
    return {k: int(d.get(k, v)) for k, v in PRIME_SOM.items()}


def set_prime_som(w, m, y):
    if not all(isinstance(x, int) and 0 < x <= 10 ** 8 for x in (w, m, y)):
        return False
    db.set_setting("prime_som", json.dumps({"w": w, "m": m, "y": y}))
    return True


def gem_prime(uid):
    """150 olmos → 7 kun Prime. True — almashtirildi, False — olmos yetmaydi."""
    n, days = GEM_PRIME
    with db.con():
        cur = db.con().execute("UPDATE wallet SET gems = gems - ? WHERE uid=? AND gems >= ?", (n, uid, n))
        if cur.rowcount != 1:
            return False
    db.add_pro(uid, days)
    db.add_grant(uid, "prime", days, f"{n} almaz")
    return True


# ---------------------------------------------------------------- mektep rejimi (02.12.2026)
# Nauka: «maktab o'quvchilarini yig'ib, ularga kunlik limit qo'ymoqchiman: /Мактаб deb botga yozib ma'lumotlarini to'ldiradi, 3 oy Prime,
# 1000 tanga va 100 olmos oladi»; «faqat o'z maktabim»; «dars vaqtida o'ynay olmasin va kechasi 20:00 dan keyin o'ynay olmasin».
# Shart oldindan ochiq aytiladi (o'quvchi «Kelisemen» bosadi); Prime oyma-oy beriladi — rejimda qolsa 3 oygacha (egasi chiqarsa to'xtaydi);
# sinfga kirish — sinf rahbari beradigan kod bilan (begona va soxta akkauntlar kirmasin). Cheklovni server.py (limit_of) qo'llaydi.
MK_MONTHS, MK_DAYS = 3, 30                                 # Prime: shuncha oy, har biri shuncha kun (rejimda qolsa — har oy yangilanadi)
MK_COINS, MK_GEMS = 1000, 100                              # kirganda bir marta
MK_CAP = 45                                                # bir sinfda ko'pi bilan shuncha o'quvchi (kod tarqalib ketsa — begonalar to'lib ketmasin)
MK_TZ = 5 * 3600                                           # Toshkent vaqti
# sukut: dars dushanba–shanba 08:00–14:00; kechki yopiq vaqt 20:00–08:00 (har kuni); ta'til yo'q. Bot egasi /sabaq bilan o'zgartiradi
MK_CFG = {"days": [0, 1, 2, 3, 4, 5], "les": [480, 840], "night": [1200, 480], "kan": 0}


def hm(m):
    """Daqiqa → «HH:MM»."""
    m = int(m) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def parse_hm(s):
    """«8:00» / «08.30» → daqiqa (noto'g'ri — None)."""
    m = re.match(r"^(\d{1,2})[:.](\d{2})$", str(s).strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def mk_cfg():
    try:
        d = json.loads(db.setting("mk_cfg") or "{}")
    except ValueError:
        d = {}
    return dict(MK_CFG, **{k: v for k, v in d.items() if k in MK_CFG})


def mk_set(**kw):
    cfg = mk_cfg()
    cfg.update({k: v for k, v in kw.items() if k in MK_CFG})
    db.set_setting("mk_cfg", json.dumps(cfg))
    return cfg


def _mk_local(ts):
    """ts → (mahalliy daqiqa, hafta kuni 0=dushanba, mahalliy sana)."""
    lt = time.gmtime(ts + MK_TZ)
    return lt.tm_hour * 60 + lt.tm_min, lt.tm_wday, (lt.tm_year, lt.tm_yday)


def mk_block(ts=None, cfg=None):
    """Mektep rejimidagi o'quvchi shu paytda o'ynay oladimi: None — ha; 'night' — kechki yopiq vaqt; 'lesson' — dars vaqti."""
    cfg = cfg or mk_cfg()
    m, wd, _ = _mk_local(time.time() if ts is None else ts)
    n0, n1 = cfg["night"]
    if n0 != n1 and ((n0 <= m or m < n1) if n0 > n1 else n0 <= m < n1):
        return "night"
    l0, l1 = cfg["les"]
    if not cfg["kan"] and wd in cfg["days"] and l0 <= m < l1:
        return "lesson"
    return None


def _mk_edges(ts, mins, days=8):
    """ts kunidan boshlab `days` kun ichidagi har kunning `mins` daqiqalari (UTC ts, o'sish tartibida)."""
    base = int(ts + MK_TZ) // 86400 * 86400 - MK_TZ
    return sorted(base + d * 86400 + m * 60 for d in range(-1, days) for m in mins)


def mk_open_at(ts=None, cfg=None):
    """Yopiq bo'lsa — qachon ochiladi (ts; topilmasa None); ochiq bo'lsa — ts ning o'zi."""
    cfg, ts = cfg or mk_cfg(), time.time() if ts is None else ts
    if not mk_block(ts, cfg):
        return ts
    return next((e for e in _mk_edges(ts, (cfg["night"][1], cfg["les"][1])) if e > ts and not mk_block(e, cfg)), None)


def mk_close_at(ts=None, cfg=None):
    """Ochiq bo'lsa — qachon yopiladi (ts; topilmasa None); yopiq bo'lsa — ts ning o'zi."""
    cfg, ts = cfg or mk_cfg(), time.time() if ts is None else ts
    if mk_block(ts, cfg):
        return ts
    return next((e for e in _mk_edges(ts, (cfg["night"][0], cfg["les"][0])) if e > ts and mk_block(e, cfg)), None)


def mk_opened_at(ts=None, cfg=None):
    """Ochiq bo'lsa — hozirgi o'yin oynasi qachon ochilgan (ts; topilmasa None)."""
    cfg, ts = cfg or mk_cfg(), time.time() if ts is None else ts
    return next((e for e in reversed(_mk_edges(ts - 2 * 86400, (cfg["night"][1], cfg["les"][1]), 3))
                 if e <= ts and not mk_block(e, cfg) and mk_block(e - 60, cfg)), None)


def mk_view(cls, ts=None, cfg=None):
    """Ilova uchun holat: blk — '' (o'ynay oladi) | 'lesson' | 'night'; yopiq bo'lsa open — qachon ochiladi (tmr — ertaga);
    ochiq bo'lsa a–b — bugungi o'yin oynasi; night — kechki yopilish vaqti."""
    cfg, ts = cfg or mk_cfg(), time.time() if ts is None else ts
    blk = mk_block(ts, cfg)
    v = {"cls": cls, "blk": blk or "", "night": hm(cfg["night"][0])}
    if blk:
        o = mk_open_at(ts, cfg)
        v.update(open=hm(_mk_local(o)[0]) if o else "", tmr=bool(o) and _mk_local(o)[2] != _mk_local(ts)[2])
    else:
        a, b = mk_opened_at(ts, cfg), mk_close_at(ts, cfg)
        v.update(a=hm(_mk_local(a)[0]) if a else "", b=hm(_mk_local(b)[0]) if b else "")
    return v


def mk_sched(cfg=None):
    """Bot matnlari uchun: l — dars vaqti, a–b — dars kunlaridagi o'yin vaqti, c–b — boshqa kunlar (ta'tilda ham), kan — ta'til."""
    cfg = cfg or mk_cfg()
    (l0, l1), (n0, n1) = cfg["les"], cfg["night"]
    return {"l": f"{hm(l0)}–{hm(l1)}", "a": hm(max(l1, n1)), "b": hm(n0), "c": hm(n1), "kan": bool(cfg["kan"]), "days": list(cfg["days"])}


_MK_CYR = dict(zip("АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЭЮЯЎҚҒҲ", ["A", "B", "V", "G", "D", "E", "YO", "J", "Z", "I", "Y", "K", "L", "M", "N", "O", "P",
                                                           "R", "S", "T", "U", "F", "X", "TS", "CH", "SH", "E", "YU", "YA", "O'", "Q", "G'", "H"]))


def mk_cls_name(s):
    """Sinf nomi: «7a», «7-A», «7 «А»» → «7-A» (1–11-sinf; harf lotin yoki kirill). Noto'g'ri — None."""
    s = re.sub(r"[«»\"'`]", "", str(s or "")).strip().upper()
    m = re.match(r"^(\d{1,2})\s*[-–—/.]?\s*([^\W\d_]{1,2})$", s)
    if not m or not 1 <= int(m.group(1)) <= 11:
        return None
    lat = "".join(_MK_CYR.get(ch, ch) for ch in m.group(2))     # 7-«А» va 7-A — bitta sinf (kirill harfi lotinga)
    return f"{int(m.group(1))}-{lat}"


def mk_name_ok(s):
    """O'quvchi yozgan ism-familiya: harflar (qoraqalpoq/o'zbek, lotin/kirill), probel, tutuq belgisi, chiziqcha; 3–40 belgi.
    To'g'ri bo'lsa — tozalangan ism, aks holda None."""
    import unicodedata
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if not 3 <= len(s) <= 40:
        return None
    if not all(ch.isalpha() or unicodedata.category(ch) == "Mn" or ch in " -'‘’ʻʼ`" for ch in s):
        return None
    return s if sum(ch.isalpha() for ch in s) >= 3 else None


def mk_class_new(name):
    """Bot egasi sinf qo'shadi: noyob 5 xonali kirish kodi bilan. Natija — kod (sinf bor bo'lsa — eski kodi)."""
    rnd = random.SystemRandom()
    for _ in range(50):
        code = db.mk_class_add(name, str(rnd.randint(10000, 99999)))
        if code:
            return code
    return None


def school_join(uid, cls, name):
    """O'quvchi mektep rejimiga kirdi (shartga rozi bo'lib). Birinchi marta — tanga, olmos va 1-oy Prime; qaytib kirsa — sovg'asiz.
    Natija: {'first', 'months', 'pro', 'gems', 'coins'} yoki None (o'yinchi ilovaga hali kirmagan)."""
    if not db.get_user(uid):
        return None
    db.mk_join(uid, cls, name)
    first = db.mk_take_gift(uid)
    if first:
        give(uid, "coins", MK_COINS, f"mektep {cls}")
        give(uid, "gems", MK_GEMS, f"mektep {cls}")
    if db.mk_take_month(uid, 1) is not None:              # 1-oy Prime (faqat bir marta)
        give(uid, "prime", MK_DAYS, f"mektep {cls} 1/{MK_MONTHS}")
    u = db.get_user(uid)
    return {"first": first, "months": db.mk_get(uid)["months"], "pro": max(0, int(u["pro_until"] - time.time())),
            "gems": db.gems(uid), "coins": db.coins(uid)}


def school_due(now=None):
    """Navbatdagi oylik Prime vaqti kelgan o'quvchilar."""
    return db.mk_due(time.time() if now is None else now, MK_DAYS * 86400, MK_MONTHS)


def school_month(uid):
    """Navbatdagi oy Prime'ni beradi: (nechanchi oy, give() natijasi) yoki None (berib bo'lingan / rejimda emas)."""
    r = db.mk_get(uid)
    if not r or not r["act"]:
        return None
    m = db.mk_take_month(uid, MK_MONTHS)
    if m is None:
        return None
    return m, give(uid, "prime", MK_DAYS, f"mektep {r['cls']} {m}/{MK_MONTHS}")


# ---------------------------------------------------------------- yordamchilar (02.12.2026, Nauka: «ban beradigan funksiya qo'sh, yordamchimning
# id sini beraman, shunga ulaysan: 1 kun, 1 hafta, 1 oy»). Bot egasi /yordamchi bilan qo'shadi/olib tashlaydi (settings: 'mods').
# Yordamchi o'yinchini faqat 1, 7 yoki 30 kunga chetlata oladi (butunlay — faqat egasi); egasini, boshqa yordamchini chetlata olmaydi.
MOD_DAYS = (1, 7, 30)
MOD_MAX_H = 20                                             # bir yordamchi soatiga ko'pi bilan shuncha chetlatish (xato yoki suiiste'mol bo'lmasin)
MOD_MAX_DAYS, OWNER_MAX_DAYS = 30, 3650                     # muddat chegarasi (03.12.2026: daqiqa, soat, yil ham): yordamchi — 1 oygacha, egasi — 10 yilgacha


def mods():
    try:
        return {int(x) for x in json.loads(db.setting("mods") or "[]")}
    except (ValueError, TypeError):
        return set()


def mod_set(uid, on):
    """Yordamchini qo'shish/olib tashlash. True — o'zgardi."""
    cur = mods()
    if (uid in cur) == bool(on):
        return False
    cur = cur | {uid} if on else cur - {uid}
    db.set_setting("mods", json.dumps(sorted(cur)))
    return True
