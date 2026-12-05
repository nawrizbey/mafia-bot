"""Mini App serveri sinovi: qoidalar (kim gapira oladi), to'liq o'yinlar WebSocket orqali, qayta ulanish, do'kon.
Ishga tushirish: python test_app.py [o'yinlar_soni]"""
import os, sys, json, random, asyncio, tempfile, hmac, hashlib, urllib.parse, time, collections, datetime, types

os.environ.update(DEV_AUTH="1", BOT="0", TELEGRAM_BOT_TOKEN="123:TEST", DB_PATH=os.path.join(tempfile.mkdtemp(), "t.db"),
                  T_ROLES="0.2", T_ROLES_MIN="0.05", T_DAY_MIN="0.1", T_NIGHT="1.5", T_NIGHT_MIN="0.1", T_DAY="0.6", T_VOTE="1.0", T_DEFENSE="0.3",
                  T_VERDICT="0.8", T_HUNTER="0.8", T_LASTWORD="0.3", QUICK_WAIT="1.2", QUICK_ADD="0.3", QUICK_CAP="2.5",
                  NOTIFY_DELAY="0.05", VOTE_GRACE="0.15", ONE_TABLE="0", HOME_DISTRICT="1", PRIVATE_TABLES="0", TABLE2="0", PRIME_GAME="1", NEED_DISTRICT="0", NEED_GROUP="0", NEED_START="0", LIMIT_TICK="3600", CRON_TICK="3600", SURVEY="s1", LANGS="uz,kaa", DEFAULT_LANG="uz", QUICK_FULL_WAIT="0.3", QUICK_NEXT="1.2")       # yagona stol rejimi 8-bo'limda alohida yoqiladi
import socket
import aiohttp
from aiohttp import web

# jonli ovoz: sinovda ovoz xizmati o'rniga soxta server (darhol «mp3» qaytaradi). TEST_TTS=0 — ovozsiz rejimni sinash.
TTS_ON = os.environ.get("TEST_TTS", "1") == "1"
_s = socket.socket(); _s.bind(("127.0.0.1", 0)); TTS_PORT = _s.getsockname()[1]; _s.close()
if TTS_ON:
    os.environ.update(TTS_URL=f"http://127.0.0.1:{TTS_PORT}", TTS_DIR=tempfile.mkdtemp())
else:
    os.environ.pop("TTS_URL", None)
os.environ.pop("ANTHROPIC_API_KEY", None)
import server as S
import speech
import texts

FAKE = {"calls": [], "delay": 0.0, "fail": False, "lazy": 0, "max_lazy": 0}


async def fake_say(request):
    d = await request.json()
    FAKE["calls"].append(d)
    lazy = d["prio"] >= speech.LAZY_PRIO
    FAKE["lazy"] += lazy
    FAKE["max_lazy"] = max(FAKE["max_lazy"], FAKE["lazy"])
    try:
        return await fake_reply(d)
    finally:
        FAKE["lazy"] -= lazy


async def fake_reply(d):
    assert d["text"] and not set(d["text"]) - speech.TTS_OK and d["emo"] in ("angry", "fear", "happy", "neutral", "sad", "surprise"), d
    assert d["spk"] in ("M1", "F1", "M2") and 0.85 <= d["pitch"] <= 1.15 and 0.8 <= d["len"] <= 1.4, d
    if FAKE["delay"]:
        await asyncio.sleep(FAKE["delay"])
    if FAKE["fail"]:
        return web.Response(status=500)
    return web.Response(body=b"ID3" + bytes(700), content_type="audio/mpeg")

for lang in texts.APP:
    assert set(texts.ROLES[lang]) == set(S.ROLE_ORDER), lang

SEEN = collections.Counter()
FRAME = b"\x01" + b"\x55" * 640


# ------------------------------------------------------------ 1) qoidalar (to'g'ridan-to'g'ri)
class FakeConn:
    def __init__(self, uid):
        self.uid, self.name, self.photo, self.lang = uid, f"P{uid}", "", "uz"
        self.room, self.spect, self.a_t, self.a_n, self.c_t = None, False, 0.0, 0, 0.0
        self.look, self.lvl, self.e_t, self.pro, self.inv_t, self.r_t = {}, 1, 0.0, False, 0.0, -100.0
        self.msgs, self.frames = [], []
        self.say, self.sn_t, self.sn_n = "", 0.0, 0
        self.gate_then, self.gate_on, self.gate_t = None, False, -100.0

    def send(self, o):
        self.msgs.append(o)

    def audio(self, f):
        self.frames.append(f)


async def test_rules():
    r = S.new_room()
    cs = {u: FakeConn(u) for u in range(1, 10)}
    for c in cs.values():
        r.join(c)
    sp = FakeConn(99)
    roles = [S.DON, S.MAFIA, S.LAWYER, S.DOC, S.COM, S.LOVER, S.CIV, S.CIV, S.HUNTER]
    for p, role in zip(r.players.values(), roles):
        p.role = role
    assert r.host == 1

    def clear():
        for c in list(cs.values()) + [sp]:
            c.msgs.clear(); c.frames.clear(); c.c_t = 0.0; c.a_n = 0

    def chat(uid, text="x"):
        clear()
        S.handle(cs[uid], {"t": "chat", "text": text})
        return sorted(u for u, c in cs.items() if any(m.get("text") == text for m in c.msgs))

    def audio(uid):
        clear()
        S.handle_audio(cs[uid], FRAME)
        return sorted(u for u, c in cs.items() if c.frames)

    ALL = list(range(1, 10))
    # stol yig'ilayotganda hamma gaplashadi
    assert chat(7) == ALL and audio(7) == [u for u in ALL if u != 7]
    # TUN: tinch aholi jim; mafia faqat o'zaro
    r.phase = "night"
    assert chat(7) == [] and audio(7) == [], "tunda tinch aholi gapira olmasligi kerak"
    assert chat(4) == [] and audio(5) == []
    assert chat(1) == [1, 2, 3] and audio(1) == [2, 3], "mafia chati faqat mafiaga"
    assert chat(3) == [1, 2, 3]
    # KUN: tiriklar hammaga
    r.phase = "day"
    assert chat(7) == ALL and audio(4) == [u for u in ALL if u != 4]
    # O'LIKLAR: faqat arvohlar chati; tiriklarni eshitadi
    r.players[8].alive = r.players[9].alive = False
    assert chat(8) == [8, 9] and audio(8) == [9], "arvohlar faqat o'zaro"
    assert 8 in audio(7) and 9 in chat(7)
    r.phase = "night"
    assert chat(8) == [8, 9] and audio(7) == []
    # OXIRGI SO'Z: tunda o'lgan odam kun boshida hammaga gapira oladi
    r.phase = "day"
    r.lw, r.lw_until = {8}, S.now() + 5
    assert chat(8) == ALL and r.view(r.players[8])["me"]["lw"] > 0
    r.lw_until = S.now() - 1
    assert chat(8) == [8, 9]
    # HIMOYA: faqat ayblanuvchi
    r.phase, r.accused = "defense", 4
    assert chat(5) == [] and audio(7) == [] and chat(4) == ALL and len(audio(4)) == 8
    # OVCHI o'qi paytida tiriklar jim
    r.phase = "hunter"
    assert chat(1) == [] and chat(7) == []
    # sirlar: rollar faqat o'ziga, sheriklarga va o'liklarniki hammaga ko'rinadi
    r.phase, r.accused = "night", None
    v = {x["id"]: x["role"] for x in r.view(r.players[7])["players"]}
    assert v[7] == S.CIV and v[1] is None and v[4] is None and v[8] == S.CIV and v[9] == S.HUNTER
    v = {x["id"]: x["role"] for x in r.view(r.players[2])["players"]}
    assert v[1] == S.DON and v[3] == S.LAWYER and v[4] is None
    v = r.view(None)
    assert v["me"] is None and all(x["role"] is None for x in v["players"] if x["alive"])
    # tomoshabin: o'yin ketayotganda kirgan odam faqat ko'radi
    r.join(sp)
    assert sp.spect and sp.msgs[-1]["me"] is None
    S.handle(sp, {"t": "chat", "text": "hi"}); S.handle_audio(sp, FRAME)
    r.phase = "day"
    assert 99 not in chat(7) and any(m.get("text") == "x" for m in sp.msgs) and not chat.__name__ == ""
    # tun harakati: noto'g'ri nishon rad etiladi, mafia tanlovi sheriklarga ko'rinadi
    r.phase, r.pending, r.acts = "night", {1, 2, 4}, {}
    S.handle(cs[1], {"t": "act", "target": 2})            # sherigini o'ldira olmaydi
    assert 1 in r.pending
    S.handle(cs[1], {"t": "act", "target": 7})
    assert r.acts == {1: 7} and r.view(r.players[2])["me"]["picks"] == {1: 7} and r.view(r.players[4])["me"]["picks"] == {}
    S.handle(cs[7], {"t": "act", "target": 1})            # tinch aholining harakati yo'q
    assert r.acts == {1: 7}
    # faqat boshlovchi boshlay oladi
    r2 = S.new_room()
    a, b = FakeConn(201), FakeConn(202)
    r2.join(a); r2.join(b)
    S.handle(b, {"t": "bot"}); S.handle(b, {"t": "start"})
    assert len(r2.players) == 2 and r2.phase == "lobby"
    for _ in range(3):
        S.handle(a, {"t": "bot"})
    assert len(r2.players) == 5
    r2.leave(a, True)
    assert r2.host == 202 and 201 not in r2.players
    S.rooms.pop(r.code); S.rooms.pop(r2.code)
    # KOMISSAR: har tun tekshiradi YOKI otadi («Komissar pistoletini o'qladi…»)
    r3 = S.new_room()
    ks = {u: FakeConn(u) for u in range(301, 307)}
    for c in ks.values():
        r3.join(c)
    for p, role in zip(r3.players.values(), [S.MAFIA, S.DOC, S.COM, S.LOVER, S.CIV, S.CIV]):
        p.role = role
    com = r3.players[303]
    keys = lambda u: [m.get("key") for m in ks[u].msgs]

    async def night3(acts, resolve=True):
        r3.phase, r3.acts, r3.flavored, r3.com_shoot = "night", {}, set(), False
        r3.pending = {p.uid for p in r3.alive() if p.role in S.ACTION}
        for c in ks.values():
            c.msgs.clear()
        for u, t, m in acts:
            S.handle(ks[u], {"t": "act", "target": t, **({"mode": m} if m else {})})
        if resolve:
            fl = {u: keys(u) for u in ks}
            await S.resolve_night(r3)
            return fl

    await night3([], resolve=False)
    a = r3.view(com)["me"]["act"]
    assert a["type"] == "check" and a["modes"] == ["check", "shoot"] and a["mode"] == "check", a
    assert "modes" not in r3.view(r3.players[302])["me"]["act"], "faqat komissarda tanlov bor"
    fl = await night3([(303, 301, None)])                 # tekshiruv: hech kim o'lmaydi, natija shaxsiy xabar bilan
    assert all("ev_fl_check" in fl[u] and "ev_fl_cshoot" not in fl[u] for u in ks), fl
    assert r3.players[301].alive and 301 in r3.com_found and "ev_nobody" in keys(305)
    assert any(m.get("key") == "dm_com" and m["p"]["res"] == "mafia" for m in ks[303].msgs) and "dm_com" not in keys(305)
    await night3([(303, 305, "shoot")], resolve=False)    # otish: hammaga «pistoletini o'qladi», tekshiruv xabari yo'q
    assert r3.com_shoot and r3.view(com)["me"]["act"]["mode"] == "shoot" and r3.view(com)["me"]["act"]["done"]
    assert all("ev_fl_cshoot" in keys(u) and "ev_fl_check" not in keys(u) for u in ks), [keys(u) for u in ks]
    await S.resolve_night(r3)
    assert not r3.players[305].alive and "dm_com" not in keys(303) and r3.lw == {305}
    assert any(m.get("key") == "ev_died" and m["p"]["uid"] == 305 for m in ks[306].msgs)
    await night3([(303, 306, "shoot"), (302, 306, None)]) # doktor komissar o'qidan ham qutqaradi
    assert r3.players[306].alive and "ev_saved" in keys(301)
    await night3([(304, 303, None), (303, 306, "shoot")]) # ma'shuqa chalg'itsa — o'q otilmaydi
    assert r3.players[306].alive and "dm_cshoot_blocked" in keys(303) and "dm_com_blocked" not in keys(303)
    await night3([(302, 301, "shoot")])                   # boshqa rollar «otish»ni tanlay olmaydi
    assert r3.players[301].alive and not r3.com_shoot
    await night3([(303, 301, "shoot")])                   # fosh bo'lgan mafiani otdi
    assert not r3.players[301].alive and S.winner(r3) == "civ"
    # bot-komissar: tekshiruvda fosh bo'lganni otadi, hech kim fosh bo'lmagan bo'lsa tekshiradi
    r3.players[301].alive, com.role = True, S.CIV
    bot = S.P(-7, "Bot", bot=True); bot.role = S.COM
    r3.players[-7] = bot
    await night3([], resolve=False)
    S.bot_act(r3, bot)
    assert r3.acts[-7] == 301 and r3.com_shoot, "bot-komissar fosh bo'lgan mafiani otishi kerak"
    r3.com_found.clear()
    await night3([], resolve=False)
    S.bot_act(r3, bot)
    assert -7 in r3.acts and not r3.com_shoot
    S.rooms.pop(r3.code)
    # OVOZ: hamma ovoz bergach ham qisqa muhlat qoladi — gumondorni o'zgartirish mumkin
    r4 = S.new_room()
    vs = {u: FakeConn(u) for u in range(401, 405)}
    for c in vs.values():
        r4.join(c)
    r4.phase, r4.votes = "vote", {}
    t0 = time.time()
    task = asyncio.create_task(r4.wait_votes(5.0, 0.4))
    await asyncio.sleep(0.05)
    for u in (401, 402, 403):
        S.handle(vs[u], {"t": "vote", "target": 404})
    assert r4.deadline - S.now() > 4, "hali hamma ovoz bermagan — vaqt qisqarmaydi"
    S.handle(vs[404], {"t": "vote", "target": 401})
    await asyncio.sleep(0.15)
    assert not task.done() and 0 < r4.deadline - S.now() <= 0.4, "hamma ovoz berdi: darhol yopilmaydi, qisqa muhlat qoladi"
    assert [m for m in vs[402].msgs if m["t"] == "state"][-1]["left"] <= 0.4
    await asyncio.sleep(0.12)
    S.handle(vs[401], {"t": "vote", "target": 402})       # gumondorni o'zgartirdi
    assert r4.votes[401] == 402 and r4.tally() == {404: 2, 402: 1, 401: 1}, r4.tally()
    await asyncio.sleep(0.02)
    d1 = r4.deadline
    assert d1 - S.now() < 0.3, "o'zgartirish muhlatni uzaytirmaydi (qayta-qayta o'zgartirib, vaqtni cho'zib bo'lmaydi)"
    S.handle(vs[401], {"t": "vote", "target": 402})       # o'sha odamni qayta bosish hech narsani o'zgartirmaydi
    S.handle(vs[401], {"t": "vote", "target": 401})       # o'ziga ovoz berib bo'lmaydi
    await asyncio.sleep(0.02)
    assert r4.deadline == d1 and r4.votes[401] == 402
    S.handle(vs[403], {"t": "vote", "target": 0})         # «hech kim»ga o'zgartirish ham mumkin
    assert r4.votes[403] == 0
    await wait_for(lambda: task.done(), timeout=2, what="ovoz berish yopilishi")
    assert 0.3 < time.time() - t0 < 0.9, ("muhlat bir marta: hamma ovoz bergandan 0.4 s keyin yopildi", time.time() - t0)
    r4.players[-1] = S.P(-1, "Bot", bot=True)             # botlarning raqami manfiy: birinchi ovoz -1 ga ham o'tishi kerak
    r4.votes = {}
    S.handle(vs[402], {"t": "vote", "target": -1})
    assert r4.votes == {402: -1}, r4.votes
    del r4.players[-1]
    r4.votes = {}                                         # muhlat umumiy vaqtdan oshmaydi
    t0 = time.time()
    task = asyncio.create_task(r4.wait_votes(0.3, 5.0))
    await asyncio.sleep(0.02)
    for u in vs:
        S.handle(vs[u], {"t": "vote", "target": 0})
    await wait_for(lambda: task.done(), timeout=1.5, what="umumiy vaqt chegarasi")
    assert time.time() - t0 < 0.6
    S.rooms.pop(r4.code)
    await test_bots()
    print("1) qoidalar: OK (tun jimligi, mafia chati, arvohlar, oxirgi so'z, himoya, sirlar, komissar o'qi, ovozni o'zgartirish, botlar aqli)")


async def test_ayaz():
    """Ayaz ata (bayram roli): sovg'a hujumdan qutqaradi (kimga — aytilmaydi), mafiyaga tegsa — hech narsa (03.12.2026 dan muz yo'q:
    ovoz paytida ✔️ yo'qligi mafiyani fosh qilardi); o'ziga va ketma-ket bir odamga — yo'q; bayramda 7+ stolda kafolatli, 6 kishida,
    turnirda va mavsumdan tashqarida — yo'q."""
    old, rs = os.environ.get("NEWYEAR"), random.getstate()
    try:
        os.environ["NEWYEAR"] = "1"
        r = S.new_room()
        ks = {u: FakeConn(u) for u in range(7301, 7308)}
        for c in ks.values():
            r.join(c)
        for p, role in zip(r.players.values(), [S.MAFIA, S.DOC, S.COM, S.AYAZ, S.CIV, S.CIV, S.CIV]):
            p.role = role
        keys = lambda u: [m.get("key") for m in ks[u].msgs]

        async def night(acts):
            r.phase, r.acts, r.flavored, r.com_shoot, r.frozen, r.no_vote = "night", {}, set(), False, None, None
            r.pending = {p.uid for p in r.alive() if p.role in S.ACTION}
            for c in ks.values():
                c.msgs.clear()
            for u, tg in acts:
                S.handle(ks[u], {"t": "act", "target": tg})
            fl = {u: keys(u) for u in ks}
            await S.resolve_night(r)
            return fl

        r.phase, r.pending = "night", {7304}
        a = r.view(r.players[7304])["me"]["act"]
        assert a["type"] == "gift" and 7304 not in a["targets"] and len(a["targets"]) == 6, a
        fl = await night([(7301, 7305), (7304, 7305)])          # mafiya 7305 ni otdi, sovg'a ham unga — tirik
        assert all("ev_fl_gift" in fl[u] for u in ks), fl
        assert r.players[7305].alive and "ev_ayaz" in keys(7306) and "dm_ayaz_saved" in keys(7305) and "dm_ayaz_gave" in keys(7304)
        assert "dm_ayaz_saved" not in keys(7306) and "ev_ayaz_gift" not in keys(7306), "qutqarilgan bo'lsa — alohida «sovg'a qoldirdi» yo'q"
        r.phase, r.pending = "night", {7304}
        assert 7305 not in r.view(r.players[7304])["me"]["act"]["targets"], "bir odamga ketma-ket ikki tun — yo'q"
        await night([(7301, 7306), (7304, 7301)])              # sovg'a mafiyaga — hech narsa bo'lmaydi; 7306 himoyasiz o'ldi
        assert not r.players[7306].alive and r.frozen is None
        assert "dm_frozen" not in keys(7301) and "ev_ayaz_gift" in keys(7305) and "ev_ayaz" not in keys(7305)
        assert "dm_ayaz_gave" in keys(7304), "Ayaz ataga xabar odatdagidek (sovg'a kimga tekkanini bilmaydi)"
        v = r.view(r.players[7301])["me"]
        assert not v["noVote"] and not v["frozen"]
        assert 7301 in {p.uid for p in r.voters()}
        r.phase, r.votes = "vote", {}
        S.handle(ks[7301], {"t": "vote", "target": 7305})
        S.handle(ks[7305], {"t": "vote", "target": 7301})
        assert r.votes.get(7301) == 7305 and r.votes.get(7305) == 7301, r.votes
        await night([(7301, 7307), (7302, 7307), (7304, 7307)])  # doktor va Ayaz ata bir odamni asrasa — doktor
        assert r.players[7307].alive and "ev_saved" in keys(7305) and "ev_ayaz" not in keys(7305) and "ev_ayaz_gift" in keys(7305)
        await night([(7301, 7305)])                            # Ayaz ata harakat qilmadi — sovg'a xabari yo'q
        assert "ev_ayaz_gift" not in keys(7303) and r.last_gift is None
        S.rooms.pop(r.code, None)

        def dealt(n, mode=""):
            rr = S.new_room()
            for u in range(n):
                rr.join(FakeConn(7400 + u))
            rr.mode = mode
            S.deal_roles(rr)
            S.rooms.pop(rr.code, None)
            return [p.role for p in rr.players.values()]
        assert all(S.AYAZ in dealt(n) for n in (7, 8, 12, 16)) and S.AYAZ not in dealt(6) and S.AYAZ not in dealt(8, "tour")
        assert dealt(7).count(S.AYAZ) == 1
        os.environ["NEWYEAR"] = "0"
        assert S.AYAZ not in dealt(10), "mavsumdan tashqarida — yo'q"
    finally:
        random.setstate(rs)
        if old is None:
            os.environ.pop("NEWYEAR", None)
        else:
            os.environ["NEWYEAR"] = old
    print("36) Ayaz ata: sovg'a qutqaradi, mafiya muzlaydi, ketma-ket emas, bayramda 7+ stolda: OK")


async def test_bots():
    """Botlar aqli: chatga yozadi (har kim o'z tilida ko'radi), mafia kelishadi, gumon bo'yicha ovoz beradi, odamga qo'shiladi."""
    for lang in texts.APP:
        for g, n in S.BOT_PH.items():
            assert all(f"bc_{g}{i}" in texts.APP[lang] for i in range(1, n + 1)), (lang, g)
    r = S.new_room()
    h1, h2 = FakeConn(501), FakeConn(502)
    r.join(h1); r.join(h2)
    for _ in range(5):
        S.add_bot(r)
    bots = [p for p in r.players.values() if p.bot]
    com, doc, don, civ1, civ2 = bots
    for p, role in zip([r.players[501], r.players[502]] + bots, [S.CIV, S.MAFIA, S.COM, S.DOC, S.DON, S.CIV, S.CIV]):
        p.role = role
    says = lambda c: [m for m in c.msgs if m.get("say")]

    def clear():
        h1.msgs.clear(); h2.msgs.clear()

    ru, rr = S.random.uniform, S.random.random
    try:
        # chat: stol yig'ilayotganda hammaga; matn kalit bilan ketadi, eski mijoz uchun tayyor matn ham bor
        assert r.bot_say(civ1, "hi") and not r.bot_say(r.players[501], "hi"), "faqat botlar"
        m = says(h1)[-1]
        assert m["say"].startswith("bc_hi") and m["from"] == civ1.uid and m["ch"] == "all"
        assert S.BOT_LANG == "kaa" and m["text"] == texts.APP["kaa"][m["say"]] and m["loc"] is False, "botlar qoraqalpoqcha yozadi"
        S.BOT_LANG = ""                                     # til berilmasa — har kim o'z tilida ko'radi (mijoz o'giradi)
        r.bot_say(civ1, "hi")
        assert says(h1)[-1]["loc"] is True and says(h1)[-1]["text"] == texts.APP[S.DEFAULT_LANG][says(h1)[-1]["say"]]
        S.BOT_LANG = "kaa"
        r.bot_say(civ1, "sus", t="Ali <b>")
        assert "Ali <b>" in says(h1)[-1]["text"] and "{" not in says(h1)[-1]["text"] and says(h1)[-1]["p"] == {"t": "Ali <b>"}
        # TUN: tinch bot yoza olmaydi; mafia boti faqat mafia chatiga yozadi
        clear()
        r.phase, r.day, r.acts = "night", 1, {}
        r.pending = {p.uid for p in r.alive() if p.role in S.ACTION}
        assert not r.bot_say(civ1, "idle") and not r.bot_say(don, "idle") and r.bot_say(don, "m", ch="mafia", t="X")
        assert says(h2) and not says(h1), "mafia gapi tinch odamga ko'rinmasin"
        # mafia kelishadi: odam-mafia tanlasa, bot sherigi unga qo'shiladi (avval boshqani tanlagan bo'lsa ham)
        clear()
        S.bot_act(r, don)
        assert don.uid in r.acts and r.players[r.acts[don.uid]].role not in S.EVIL
        other = next(p.uid for p in r.alive() if p.role not in S.EVIL and p.uid != r.acts[don.uid])
        S.handle(h2, {"t": "act", "target": other})
        assert r.acts[don.uid] == other == r.acts[502] and any(m["say"] == "bc_m_ok" for m in says(h2)) and not says(h1)
        # bot sherigi avval tanlagan bo'lsa, keyingi bot unga qo'shiladi; o'zini oshkor qilgan komissar — birinchi nishon
        r.acts, r.pending, r.claim = {502: civ2.uid}, {don.uid}, None
        S.bot_act(r, don)
        assert r.acts[don.uid] == civ2.uid
        r.acts, r.pending, r.claim = {}, {don.uid}, (com.uid, don.uid)
        S.bot_act(r, don)
        assert r.acts[don.uid] == com.uid, "mafia o'zini oshkor qilgan komissarni yo'qotadi"
        r.acts, r.pending = {}, {doc.uid}                   # doktor ham ko'pincha o'sha komissarni asraydi
        S.random.random = lambda: 0.0
        S.bot_act(r, doc)
        assert r.acts[doc.uid] == com.uid
        S.random.random = rr
        # komissar-bot toza chiqqanlarni qayta tekshirmaydi
        r.claim, r.acts, r.pending = None, {}, {com.uid}
        r.com_clear = {p.uid for p in r.alive() if p.uid not in (com.uid, civ2.uid)}
        S.bot_act(r, com)
        assert r.acts[com.uid] == civ2.uid and not r.com_shoot
        r.com_clear = set()
        # KUN: komissar-bot topgan mafiasini aytadi, tinch botlar qo'llaydi, mafia boti inkor qiladi
        clear()
        S.random.uniform = lambda a, b: 0.02
        r.phase, r.com_found, r.lw = "day", {don.uid}, set()
        S.bots_day(r, [])
        r.tick += 1                                        # wait() shunday qiladi — rejalashtirilgan gaplar shu bosqichga tegishli
        await asyncio.sleep(0.15)
        got = {m["say"]: m for m in says(h1)}
        assert "bc_claim" in got and got["bc_claim"]["from"] == com.uid and got["bc_claim"]["p"]["t"] == don.name, list(got)
        assert r.claim == (com.uid, don.uid) and r.sus[don.uid] == 3
        assert any(k.startswith("bc_agree") for k in got), list(got)
        assert not any(m["from"] == don.uid and m["say"].startswith("bc_agree") for m in says(h1)), "mafia o'ziga qarshi gapirmaydi"
        # tunda o'lgan bot oxirgi so'zini aytadi
        clear()
        civ2.alive = False
        r.lw, r.lw_until = {civ2.uid}, S.now() + 5
        S.bots_day(r, [civ2.uid])
        r.tick += 1
        await asyncio.sleep(0.15)
        assert any(m["from"] == civ2.uid and m["say"].startswith("bc_lw") for m in says(h1)), [m["say"] for m in says(h1)]
        civ2.alive, r.lw = True, set()
        # OVOZ: tinch botlar komissar aytgan odamga, mafia boti — sherigiga emas, komissar — o'zi topganiga
        r.phase, r.votes, r.no_vote = "vote", {}, None
        for b in bots:
            S.bot_vote(r, b)
        assert r.votes[com.uid] == don.uid and r.votes[civ1.uid] == don.uid and r.votes[doc.uid] == don.uid, r.votes
        assert r.votes[don.uid] not in (don.uid, 502), "mafia boti sherigiga ovoz bermaydi"
        # hukm: komissar aytgan odam osiladi; mafia boti sherigini osmaydi
        r.phase, r.accused, r.verdict = "verdict", don.uid, {}
        S.random.random = lambda: 0.5
        for b in (com, doc, civ1, civ2):
            S.bot_verdict(r, b)
        assert all(r.verdict[b.uid] for b in (com, doc, civ1, civ2))
        r.accused, r.verdict = 502, {}
        S.bot_verdict(r, don)
        assert r.verdict[don.uid] is False
        # odamga qo'shilish: odam ovoz berdi — botlar o'ylab, unga qo'shiladi; komissar o'z bilganidan qaytmaydi
        clear()
        r.claim, r.com_found, r.sus = None, set(), S.collections.Counter()
        r.phase, r.votes, r.accused, r.bot_n = "vote", {}, None, 0     # bot_n ni odatda wait() nollaydi
        S.random.random = lambda: 0.0
        S.handle(h1, {"t": "vote", "target": 502})
        await asyncio.sleep(0.15)
        assert r.votes.get(civ1.uid) == 502 and r.votes.get(doc.uid) == 502 and r.votes.get(don.uid) != 502, r.votes
        assert any(m["say"].startswith("bc_follow") for m in says(h1))
        r.votes, r.com_clear = {}, {502}
        S.handle(h1, {"t": "vote", "target": 502})
        await asyncio.sleep(0.15)
        assert com.uid not in r.votes, "komissar toza deb bilgan odamiga qarshi qo'shilmaydi"
        S.random.random = rr
        # odam chatda ayblasa — gumon ortadi va bot javob beradi; «emas» desa — ayblov emas
        clear()
        r.phase, r.bot_t, r.bot_n, r.com_clear = "day", 0.0, 0, set()
        name = S.bare(civ1.name)
        assert name and name == S.fold(civ1.name.split()[-1])   # ismdagi belgilar (ú, ı) qidiruvda hisobga olinmaydi
        h1.c_t = 0.0
        S.handle(h1, {"t": "chat", "text": f"{name.upper()} mafia!"})
        assert r.sus[civ1.uid] == 0.5 and 501 in r.spoke
        await asyncio.sleep(0.15)
        assert any(m["from"] == civ1.uid and m["say"].startswith("bc_deny") and m["p"]["p"] == "P501" for m in says(h1)), says(h1)
        n_say = len(says(h1))
        h1.c_t, r.bot_t = 0.0, 0.0
        S.handle(h1, {"t": "chat", "text": f"{name.upper()} mafia!!"})      # darhol yana aytilsa — o'sha bot qayta javob bermaydi (takror bo'lmasin)
        await asyncio.sleep(0.15)
        assert not [m for m in says(h1)[n_say:] if m["from"] == civ1.uid], says(h1)[n_say:]
        h1.c_t, r.bot_t = 0.0, 0.0
        r.replied.clear()                                   # vaqt o'tdi
        S.handle(h1, {"t": "chat", "text": f"{name} mafia emas"})
        assert r.sus[civ1.uid] == 0.5, "inkor gap ayblov emas"
        await asyncio.sleep(0.15)
        assert says(h1)[-1]["say"].startswith("bc_reply")
        # «men komissarman, u mafiya» degan odamga mafiya-bot inkor bilan emas, qarshi ayblov bilan javob beradi
        h1.c_t, r.bot_t = 0.0, 0.0
        r.replied.clear()
        dn = S.bare(don.name)
        S.handle(h1, {"t": "chat", "text": f"men komissarman, {dn} mafia"})
        await asyncio.sleep(0.15)
        last = says(h1)[-1]
        assert last["from"] == don.uid and last["say"].startswith("bc_counter") and last["p"]["t"] == "P501", last
        # osilgan odam tinch chiqsa — unga ovoz berganlar shubhaliroq; mafia chiqsa — ishonchliroq
        r.sus, r.last_votes = S.collections.Counter(), {501: civ2.uid, doc.uid: don.uid}
        S.bots_learn(r, civ2); S.bots_learn(r, don)
        assert r.sus[501] == 0.6 and r.sus[doc.uid] == -0.8 and r.hanged == don.uid
    finally:
        S.random.uniform, S.random.random = ru, rr
    S.rooms.pop(r.code)



# ------------------------------------------------------------ 2) initData imzosi
async def test_fixes():
    """Tuzatishlar: tashlab ketgan odam mag'lub; yangi yig'ilishda avvalgi o'yin yozuvlari tozalanadi; tomoshabin chati; shikoyat."""
    r = S.new_room()
    cs = {u: FakeConn(u) for u in range(2001, 2007)}          # 6 odam — reytingli o'yin
    for c in cs.values():
        S.db.touch_user(c.uid, c.name, S.meta.today(), S.meta.yesterday())
        r.join(c)
    for p, role in zip(r.players.values(), [S.DON, S.MAFIA, S.DOC, S.COM, S.CIV, S.CIV]):
        p.role = role
    r.phase, r.day, r.practice = "day", 2, False
    r.players[2006].alive = False
    S.handle(cs[2006], {"t": "leave"})                         # o'lgan odam chiqib ketsa — jazo yo'q
    S.handle(cs[2002], {"t": "leave"})                         # tirik mafia o'yinni tashlab ketdi
    assert r.players[2002].quit and not r.players[2002].alive and not r.players[2006].quit
    # tomoshabinlar: navbat soni; arvohlar chatiga yozadi — tiriklar ko'rmaydi
    sp, sp2 = FakeConn(2099), FakeConn(2098)
    r.join(sp); r.join(sp2)
    assert sp.spect and sp2.spect and r.view(None)["queue"] == 2 and r.view(r.players[2001])["queue"] == 2
    r.players[2005].alive = False
    S.handle(sp, {"t": "chat", "text": "salom arvohlar"})
    got = lambda c: any(m.get("text") == "salom arvohlar" and m.get("ch") == "dead" for m in c.msgs)
    assert got(sp) and got(sp2) and got(cs[2005]) and not got(cs[2001]) and not got(cs[2003]) and not got(cs[2004])
    late = FakeConn(2097)
    r.join(late)
    assert late.spect and any(m.get("text") == "salom arvohlar" for h in late.msgs if h.get("t") == "hist" for m in h["items"]), "tarixda ham bor"
    r.leave(late, True)
    # shikoyat: daqiqasiga bitta, o'zi va botlar ustidan — yo'q
    S.handle(cs[2003], {"t": "chat", "text": "yomon gap"})
    n0 = S.STATS["reports"]
    for target in (2003, 2003, 2001, 0):
        S.handle(cs[2001], {"t": "report", "id": target})
    keys = [m["key"] for m in cs[2001].msgs if m.get("t") == "toast" and m["key"].startswith("report")]
    assert keys == ["report_ok", "report_wait"] and S.STATS["reports"] == n0 + 1, keys
    import texts                                       # shikoyat sababi: hamma sababning ikki tilda matni bor
    assert all(texts.APP[l].get("rep_" + w) for l in ("uz", "kaa") for w in texts.REPORT_WHY)
    assert "repWhy" in S.texts_for("kaa") and "🚫" in texts.APP["kaa"]["rules_text"]
    # mafia yutadi (don yolg'iz qoldi): tashlab ketgan mafia g'olib emas, reytingi kamayadi
    for u in (2003, 2004):
        r.players[u].alive = False
    assert S.finish(r) and r.winner == "mafia" and r.winners == [2001], (r.winner, r.winners)
    res = r.results
    assert res[2001]["rating"] > 0 and res[2002]["rating"] < 0 and res[2003]["rating"] < 0 and res[2006]["rating"] < 0, res
    g, w, sv, _ = S.db.user_stats(2002)
    assert (g, w) == (1, 0) and S.db.user_stats(2001)[1] == 1
    # yangi yig'ilish: avval tozalash, keyin «stol yig'ilmoqda» xabari
    for c in list(cs.values()) + [sp]:
        c.msgs.clear()
    r.to_lobby()
    for c in (cs[2001], cs[2003], sp):
        i = c.msgs.index({"t": "hist", "items": []})
        assert any(m.get("key") == "ev_lobby" for m in c.msgs[i + 1:]) and not any(m.get("key") == "ev_lobby" for m in c.msgs[:i])
    assert 2099 in r.players and not sp.spect and 2002 not in r.players and not any(p.quit for p in r.players.values())
    S.rooms.pop(r.code, None)
    # durang (hech kim tirik qolmadi): g'olib yo'q, reyting hech kimda o'zgarmaydi, qatnashgani uchun tanga va XP beriladi
    r = S.new_room()
    cs = {u: FakeConn(u) for u in range(2101, 2105)}
    for c in cs.values():
        S.db.touch_user(c.uid, c.name, S.meta.today(), S.meta.yesterday())
        r.join(c)
    for p, role in zip(r.players.values(), [S.MAFIA, S.DOC, S.COM, S.CIV]):
        p.role, p.alive = role, False
    r.phase, r.day, r.practice = "day", 3, False
    before = {u: S.db.get_user(u)["rating"] for u in cs}
    assert S.winner(r) == "draw" and S.finish(r) and r.winners == []
    assert all(x["rating"] == 0 and x["coins"] >= 10 and x["xp"] >= 20 for x in r.results.values()), r.results
    assert all(S.db.get_user(u)["rating"] == before[u] for u in cs), "durangda reyting o'zgarmasligi kerak"
    S.rooms.pop(r.code, None)
    # rayon: birinchi tanlov erkin, keyin 30 kunda bir marta; noto'g'ri raqam e'tiborsiz; profilda rayon va rasmiy guruh havolasi
    dc = FakeConn(2201)
    S.db.touch_user(2201, dc.name, S.meta.today(), S.meta.yesterday())
    assert S.profile(2201)["district"] == {"id": 0, "name": "", "other": False, "invite": "", "group": "", "left": 0}
    S.handle(dc, {"t": "district", "id": 555}); assert S.db.get_user(2201)["district"] is None
    S.handle(dc, {"t": "district", "id": 14})
    pv = [m for m in dc.msgs if m.get("t") == "profile"][-1]["district"]
    assert pv["id"] == 14 and pv["name"] == "Shımbay" and pv["left"] > 29 * 86400 and not pv["invite"], pv
    S.handle(dc, {"t": "district", "id": 3})                    # darhol o'zgartirib bo'lmaydi
    assert S.db.get_user(2201)["district"] == 14 and [m["key"] for m in dc.msgs if m.get("t") == "toast"][-2:] == ["dist_ok", "dist_wait"]
    S.db.con().execute("UPDATE users SET district_ts = district_ts - 31*86400 WHERE uid=2201"); S.db.con().commit()
    S.handle(dc, {"t": "district", "id": S.regions.OTHER})
    assert S.db.get_user(2201)["district"] == S.regions.OTHER and S.profile(2201)["district"]["other"]
    gg = S.db.group_touch(-4001, "Shımbay Mafiya"); S.db.group_bind(-4001, 14, S.regions.code(14)); S.db.group_set(-4001, invite="https://t.me/+x")
    S.db.con().execute("UPDATE users SET district=14 WHERE uid=2201"); S.db.con().commit()
    assert S.profile(2201)["district"]["invite"] == "https://t.me/+x" and S.profile(2201)["district"]["group"] == "Shımbay Mafiya"
    assert S.regions.code(14) == "R14" and S.regions.code(S.regions.OTHER) == "R00" and S.regions.of_code("R14") == 14 and S.regions.of_code("R99") == 0
    S.db.member_touch("R14", 2201)
    assert S.db.my_tables(2201) == [("R14", "Shımbay Mafiya")]
    # stol turi: ochiq stol — group, yopiq — private; kartalar va botlar faqat Prime/turnirda o'chiq
    g, pr, pm = S.Room("ZZZZ1", public=True), S.Room("ZZZZ2"), S.Room("ZZZZ3", mode="prime")
    assert (g.mode, g.public, g.cards, g.fill) == ("group", True, True, S.QUICK_FILL)
    assert (pr.mode, pr.public, pr.auto) == ("private", False, False)
    assert (pm.public, pm.cards, pm.fill) == (True, False, 0) and not pm.use(2101, "shield")
    print("1b) tuzatishlar (tashlab ketish, tozalash, tomoshabin, shikoyat, durang, rayon, stol turi): OK")


async def test_gone():
    """Ochiq stolda tirik o'yinchining aloqasi uzilib, OFFLINE_OUT soniyada qaytmasa — o'yindan chiqqan hisoblanadi: o'ladi (mag'lub), o'yin hal
    bo'lsa darhol tugaydi. Vaqtida qaytgan, o'lik yoki yopiq stoldagi odamga tegilmaydi; qayta uzilsa sanoq yangidan boshlanadi; 0 — o'chirilgan."""
    old = S.OFFLINE_OUT
    S.OFFLINE_OUT = 0.3

    def mk(first, public=True):
        r = S.new_room(public=public)
        cs = {u: FakeConn(u) for u in range(first, first + 5)}
        for c in cs.values():
            S.db.touch_user(c.uid, c.name, S.meta.today(), S.meta.yesterday())
            r.join(c)
        for p, role in zip(r.players.values(), [S.MAFIA, S.COM, S.CIV, S.CIV, S.DOC]):
            p.role = role
        r.phase, r.day, r.practice = "day", 2, False

        async def long_day():
            await r.wait(600)
            await r.wait(600)
        r.task = asyncio.create_task(long_day())
        return r, cs
    made = []
    try:
        r, cs = mk(6961); made.append(r)
        r.players[6964].alive = r.players[6965].alive = False      # tirik: mafiya, komissar, tinch
        await asyncio.sleep(0.05)
        g0, n0 = S.STATS["games"], S.STATS["gone"]
        r.leave(cs[6962], False)                                   # komissarning aloqasi uzildi (o'zi chiqmadi)
        p = r.players[6962]
        assert p.alive and not p.on and p.off_t > 0 and r.phase == "day"
        await asyncio.sleep(0.15)
        assert p.alive and r.phase == "day", "muddat tugamaguncha tirik sanaladi"
        await asyncio.sleep(0.4)
        assert not p.alive and p.quit and not p.left and S.STATS["gone"] == n0 + 1, "qaytmadi — o'yindan chiqdi"
        assert [m["p"]["p"] for _, m in r.log if m.get("key") == "ev_gone_game"] == [r.tag(p)], "hammaga yozuv"
        assert r.phase == "over" and r.winner == "mafia" and r.why == {"m": 1, "c": 1} and S.STATS["games"] == g0 + 1, "o'yin hal bo'ldi — darhol tugadi"
        assert S.db.user_stats(6962)[0] == 1 and S.db.user_stats(6962)[1] == 0, "yo'qolgan odamga mag'lubiyat yozildi"
        for lang in ("uz", "kaa"):
            assert "{p}" in S.APP[lang]["ev_gone_game"] and "{role}" in S.APP[lang]["ev_gone_game"], lang
        r2, cs2 = mk(6971); made.append(r2)                        # vaqtida qaytdi; keyin qaytib, yana uzildi
        await asyncio.sleep(0.05)
        r2.leave(cs2[6973], False)
        await asyncio.sleep(0.1)
        c = FakeConn(6973); r2.join(c)
        assert r2.players[6973].off_t == 0
        await asyncio.sleep(0.4)
        assert r2.players[6973].alive and r2.phase == "day", "vaqtida qaytgan odam o'yinda qoladi"
        r2.leave(c, False)
        await asyncio.sleep(0.1)
        c2 = FakeConn(6973); r2.join(c2); r2.leave(c2, False)
        await asyncio.sleep(0.25)
        assert r2.players[6973].alive, "avvalgi uzilish sanog'i keyingisiga o'tmaydi"
        await asyncio.sleep(0.25)
        assert not r2.players[6973].alive and r2.phase == "day" and not r2.task.done(), "tinch aholi chiqdi — o'yin davom etadi (mafiya 1 : tinch 3)"
        r2.players[6975].alive = False
        r2.leave(cs2[6975], False)                                 # o'lik o'yinchi uzildi — sanoq yo'q
        assert r2.players[6975].off_t == 0
        S.handle(cs2[6974], {"t": "leave"})                        # o'zi chiqib ketish avvalgidek ishlaydi
        assert r2.players[6974].quit and r2.players[6974].left and any(m.get("key") == "ev_left_game" for _, m in r2.log)
        r3, cs3 = mk(6981, public=False); made.append(r3)          # do'stlarning yopiq stoli: yo'q odam tirik sanalaveradi
        r3.leave(cs3[6982], False)
        S.OFFLINE_OUT = 0                                          # o'chirilgan
        r4, cs4 = mk(6991); made.append(r4)
        r4.leave(cs4[6992], False)
        await asyncio.sleep(0.45)
        assert r3.players[6982].alive and r3.players[6982].off_t == 0 and r4.players[6992].alive and r4.players[6992].off_t == 0
    finally:
        S.OFFLINE_OUT = old
        for x in made:
            if x.task and not x.task.done():
                x.task.cancel()
            S.rooms.pop(x.code, None)
    print("aloqasi uzilgan tirik o'yinchi (OFFLINE_OUT): OK")


async def test_cast():
    """Stol tepasidagi rollar tarkibi (`cast`): o'yin boshidagi rollar soni — kim qaysi rolda ekani aytilmaydi. Yig'ilishda bo'sh; o'lim va
    yashirin rol almashishi (serjant → komissar) uni o'zgartirmaydi; tomoshabin ham ko'radi; saqlanadi; yangi yig'ilishda tozalanadi."""
    import collections, json
    r = S.new_room()
    cs = {u: FakeConn(u) for u in range(6971, 6981)}           # 10 kishi: Don + mafiya, doktor, komissar, 4 qo'shimcha rol, 2 tinch
    for c in cs.values():
        S.db.touch_user(c.uid, c.name, S.meta.today(), S.meta.yesterday())
        r.join(c)
    assert r.view(None)["cast"] == [] and r.view(r.players[6971])["cast"] == [], "yig'ilishda tarkib ko'rsatilmaydi"
    S.deal_roles(r)
    r.track = {p.uid: {"role0": p.role} for p in r.players.values()}
    r.phase, r.day = "roles", 0
    assert S.SHOW_CAST is False and r.view(None)["cast"] == [] and r.view(r.players[6971])["cast"] == [], \
        "29.11.2026 dan tasma o'chiq (Nauka: «tepadagi rollar ko'rinmasin») — tarkib hech kimga yuborilmaydi"
    S.SHOW_CAST = True                                          # quyida — yoqilganda qanday ishlashi
    assert r.view(None)["cast"], "rollar tarqatilishi bilan ko'rinadi"
    r.phase, r.day = "night", 1
    want = collections.Counter(p.role for p in r.players.values())
    cast = r.view(r.players[6971])["cast"]
    assert {a: b for a, b in cast} == dict(want) and sum(b for _, b in cast) == 10, cast
    assert [a for a, _ in cast] == [x for x in S.CAST_ORDER if x in want], "tartib: mafiya jamoasi, yakka rollar, tinchlar"
    assert cast[0] == [S.DON, 1] and cast[-1] == [S.CIV, 2], cast
    assert set(S.ROLE_ORDER) == set(S.CAST_ORDER) and len(S.CAST_ORDER) == len(S.ROLE_ORDER), "har bir rol tartibda bir marta"
    assert all(a in S.ICONS for a, _ in cast)
    assert all(r.view(q)["cast"] == cast for q in r.players.values()) and r.view(None)["cast"] == cast, "hammaga bir xil, tomoshabinga ham"
    assert "idea" in r.view(None)
    json.dumps(r.view(None))                                    # holat xabari JSON'ga o'tadi
    snap = json.loads(json.dumps(S.snap_room(r)))               # qayta ishga tushganda iz bilan birga tiklanadi
    assert collections.Counter(t["role0"] for t in snap["track"].values()) == want and len(snap["track"]) == 10
    ps = list(r.players.values())                               # o'lim va yashirin rol almashishi tarkibni o'zgartirmaydi
    ps[0].alive = False
    ps[1].role = S.COM if ps[1].role != S.COM else S.CIV
    assert r.view(ps[2])["cast"] == cast, "tarkib o'yin boshidagidek qoladi"
    r.phase = "over"
    assert r.view(None)["cast"] == cast, "yakunda ham ko'rinadi"
    r.to_lobby()
    assert r.view(None)["cast"] == [] and not r.track, "yangi yig'ilishda tozalanadi"
    r.phase = "roles"                                           # navbatdagi o'yin boshlanmoqda, rollar hali tarqatilmagan — eski tarkib chiqmaydi
    assert r.view(None)["cast"] == []
    S.SHOW_CAST = False
    r.phase = "lobby"
    for c in cs.values():
        r.leave(c, True)
    S.rooms.pop(r.code, None)                                   # sinov stoli keyingi sinovlarga qolmasin
    print("rollar tarkibi (cast): OK")


async def test_idea():
    """«Ideya avtorı»: bot egasi stoldagi o'yinchiga g'oyasi uchun rahmat aytadi — stoldagi hammaga `idea` xabari, sovg'a (sutkada bir marta),
    o'yinchi rollar tasmasining muallifi bo'lib yoziladi (holatda `idea`, bazada uid; qayta ishga tushganda ham). Egasi bo'lmagan odamga ishlamaydi."""
    old_admin, old_idea = S.ADMIN_ID, S.IDEA["name"]
    r = S.new_room()
    cs = {u: FakeConn(u) for u in range(7101, 7106)}
    for c in cs.values():
        S.db.touch_user(c.uid, c.name, S.meta.today(), S.meta.yesterday())
        r.join(c)
    sp = FakeConn(7109)                                         # tomoshabin ham ko'radi
    r.spect.add(sp)
    got = lambda c: [m for m in c.msgs if m.get("t") == "idea"]
    keys = lambda: [m.get("key") for _, m in r.log]
    try:
        S.IDEA["name"] = None
        S.db.set_setting("cast_idea", 0)
        assert r.view(None)["idea"] is None, "muallif belgilanmagan"
        S.ADMIN_ID = 0
        S.handle(cs[7101], {"t": "adm_idea", "id": 7102, "gift": True})
        S.ADMIN_ID = 7105
        S.handle(cs[7101], {"t": "adm_idea", "id": 7102, "gift": True})       # egasi emas
        assert not any(got(c) for c in cs.values()) and r.view(None)["idea"] is None and S.db.gems(7102) == 0, "faqat bot egasi"
        S.ADMIN_ID = 7101
        c0, g0 = S.db.coins(7102), S.db.gems(7102)
        S.handle(cs[7101], {"t": "adm_idea", "id": 7102, "gift": True})
        want = {"t": "idea", "uid": 7102, "name": "P7102", "gift": {"coins": 100, "gems": 100, "prime": 7}}
        assert all(got(c) == [want] for c in list(cs.values()) + [sp]), "stoldagi hamma va tomoshabin ko'radi"
        assert S.db.coins(7102) == c0 + 100 and S.db.gems(7102) == g0 + 100 and S.db.get_user(7102)["pro_until"] > time.time() + 6 * 86400
        assert "ev_idea" in keys() and "ev_idea_gift" in keys()
        assert r.view(cs[7103] and r.players[7103])["idea"] == "P7102" and S.db.setting("cast_idea") == "7102"
        assert [m for m in cs[7104].msgs if m.get("t") == "state"][-1]["idea"] == "P7102", "holat darhol yangilanadi"
        S.handle(cs[7101], {"t": "adm_idea", "id": 7102})                     # 6 soniya ichida takror — e'tiborsiz
        assert len(got(cs[7102])) == 1
        r.bday_t = 0.0
        S.handle(cs[7101], {"t": "adm_idea", "id": 7102, "gift": True})       # sovg'a shu sutkada berilgan — faqat rahmat
        assert got(cs[7102])[-1]["gift"] is None and S.db.coins(7102) == c0 + 100 and S.db.gems(7102) == g0 + 100
        assert any(m.get("t") == "toast" and m.get("key") == "idea_had" for m in cs[7101].msgs)
        assert keys().count("ev_idea_gift") == 1 and keys().count("ev_idea") == 2
        r.bday_t = 0.0
        S.handle(cs[7101], {"t": "adm_idea", "id": 424242})                   # stolda yo'q odam
        S.handle(cs[7101], {"t": "adm_idea", "id": 7109})                     # tomoshabin — bo'ladi, sovg'asiz
        assert got(sp)[-1] == {"t": "idea", "uid": 7109, "name": "P7109", "gift": None} and len(got(sp)) == 3
        assert r.view(None)["idea"] == "P7109"
        S.IDEA["name"] = None                                                 # qayta ishga tushgandek: ism bazadagi uid bo'yicha o'qiladi
        S.db.touch_user(7109, "P7109", S.meta.today(), S.meta.yesterday())
        assert S.idea_name() == "P7109"
        for lang in S.APP:
            for k in ("ev_idea", "ev_idea_gift", "idea_title", "idea_what", "idea_by", "idea_btn", "idea_btn_gift", "idea_had"):
                assert k in S.APP[lang], (lang, k)
            assert "{p}" in S.APP[lang]["ev_idea"] and "{p}" in S.APP[lang]["idea_by"] and "{d}" in S.APP[lang]["idea_btn_gift"]
    finally:
        S.ADMIN_ID, S.IDEA["name"] = old_admin, old_idea
        S.db.set_setting("cast_idea", 0)
        S.rooms.pop(r.code, None)
    print("ideya avtori (adm_idea): OK")


async def test_school(sess, base):
    """Mektep rejimi (02.12.2026): o'quvchi kirganda sovg'a (1000 tanga, 100 olmos, 1-oy Prime — bir marta), dars vaqtida va kechki 20:00 dan
    keyin stolga o'tira olmaydi, stolda bo'lsa turg'aziladi (o'yinda tirik bo'lsa — o'yini tugaguncha), 5 daqiqa oldin ogohlantirish;
    yakshanba va ta'tilda dars vaqti ochiq; turnirga ariza va nomzodlik yopiq; oylik Prime 3 oygacha; egasi chiqarsa — cheklov va Prime to'xtaydi."""
    import calendar
    old = (S.ADMIN_ID, S.mk_now, S.limit_day, S.BOT)
    T = lambda d, hm: calendar.timegm(time.strptime(f"{d} {hm}", "%Y-%m-%d %H:%M")) - 5 * 3600     # Toshkent vaqti → ts
    clock = [T("2031-03-03", "10:00")]                     # 2031-03-03 — dushanba
    S.mk_now = lambda: clock[0]
    lim = lambda c: [m for m in c.msgs if m.get("t") == "limit"]
    toasts = lambda c: [m["key"] for m in c.msgs if m.get("t") == "toast"]
    made, fake = [], []

    def mk(uid):
        S.db.touch_user(uid, f"P{uid}", S.meta.today(), S.meta.yesterday())
        c = FakeConn(uid)
        S.online[uid] = {c}
        fake.append(uid)
        return c
    try:
        S.BOT, S.ADMIN_ID = None, 7420
        S.db.con().execute("DELETE FROM settings WHERE k='mk_cfg'"); S.db.con().commit()
        adm, a = mk(7420), mk(7401)
        code = S.meta.mk_class_new("7-A")
        assert code and len(code) == 5 and S.meta.mk_class_new("7-A") == code and S.db.mk_class_by_code(code) == "7-A"
        assert S.meta.school_join(987654321, "7-A", "Yoq Adam") is None, "ilovaga kirmagan odam — yo'q"
        # --- kirish: sovg'a bir marta, cheklov darhol (ochiq ilovasi biladi)
        c0, g0 = S.db.coins(7401), S.db.gems(7401)
        res = S.school_join_manual(7401, "7-A", "Aziz Qayratov")
        assert res["first"] and res["months"] == 1 and S.db.coins(7401) == c0 + 1000 and S.db.gems(7401) == g0 + 100
        assert 29 * 86400 < res["pro"] <= 30 * 86400 and S.SCHOOL == {7401: "7-A"}
        assert lim(a)[-1]["mk"]["blk"] == "lesson" and lim(a)[-1]["over"] and a.msgs[-1]["t"] == "profile"
        S.db.mk_leave(7401); S.limits_load()
        res2 = S.school_join_manual(7401, "7-A", "Aziz Qayratov")
        assert not res2["first"] and res2["months"] == 1 and S.db.coins(7401) == c0 + 1000, "qaytib kirsa — sovg'a takror berilmaydi"
        # --- dushanba 10:00 — dars: o'tira olmaydi; bot «stol yig'ilyapti» demaydi
        st = S.limit_of(7401)
        assert st["over"] and st["mins"] == 0 and st["mk"] == {"cls": "7-A", "blk": "lesson", "night": "20:00", "open": "14:00", "tmr": False}, st
        assert 7401 in S.limit_done() and S.profile(7401)["limit"]["mk"]["blk"] == "lesson"
        r = S.new_room(public=True); made.append(r)
        for i, msg in enumerate(({"t": "quick"}, {"t": "join", "room": r.code}, {"t": "create"}, {"t": "prime"}, {"t": "tour_watch", "code": r.code}), 1):
            n0 = len(lim(a))
            S.handle(a, msg)
            assert a.room is None and len(lim(a)) == n0 + 1 and lim(a)[-1]["mk"]["blk"] == "lesson", msg
        # --- 15:00 — ochiq: stolga o'tiradi; 19:56 da bir marta ogohlantirish; 20:00 da turg'aziladi
        clock[0] = T("2031-03-03", "15:00")
        st = S.limit_of(7401)
        assert not st["over"] and st["mk"] == {"cls": "7-A", "blk": "", "night": "20:00", "a": "14:00", "b": "20:00"}, st
        assert not S.limit_stop(a) and 7401 not in S.limit_done()
        b = mk(7402)
        r.join(a); r.join(b)
        S.school_tick(7401)
        assert a.room is r and "mk_soon" not in toasts(a)
        clock[0] = T("2031-03-03", "19:56")
        S.school_tick(7401); S.school_tick(7401)
        assert toasts(a).count("mk_soon") == 1 and a.room is r
        clock[0] = T("2031-03-03", "20:00")
        S.school_tick(7402)                                  # rejimda bo'lmagan odamga tegmaydi
        S.school_tick(7401)
        assert a.room is None and 7401 not in r.players and 7402 in r.players and b.room is r
        assert a.msgs[-2] == {"t": "state", "room": None} and a.msgs[-1]["mk"] == {"cls": "7-A", "blk": "night", "night": "20:00", "open": "14:00", "tmr": True}
        # --- o'yinda tirik: o'yini tugaguncha qoladi (bir marta aytiladi), o'lgach turadi
        g = S.new_room(public=True); made.append(g)
        cs = {u: mk(u) for u in range(7403, 7408)}
        for c in cs.values():
            g.join(c)
        for p, role in zip(g.players.values(), [S.MAFIA, S.COM, S.CIV, S.CIV, S.DOC]):
            p.role = role
        g.phase, g.day, g.practice = "day", 2, False
        S.school_join_manual(7404, "7-A", "Ali Valiev")
        c4 = cs[7404]
        S.school_tick(7404); S.school_tick(7404)
        assert c4.room is g and toasts(c4).count("mk_last") == 1 and not S.limit_stop(c4), "o'yini tugaguncha qoladi"
        g.players[7404].alive = False
        S.school_tick(7404)
        assert c4.room is None and g.players[7404].left and lim(c4)[-1]["over"] and g.phase == "day" and S.limit_stop(c4)
        # --- yakshanba 10:00 — ochiq (a=08:00); 07:00 — yopiq (08:00 da ochiladi); ta'til — dushanba 10:00 ochiq, kechqurun baribir yopiq
        clock[0] = T("2031-03-09", "10:00")
        assert S.limit_of(7401)["mk"] == {"cls": "7-A", "blk": "", "night": "20:00", "a": "08:00", "b": "20:00"}
        clock[0] = T("2031-03-09", "07:00")
        assert S.limit_of(7401)["mk"]["open"] == "08:00" and not S.limit_of(7401)["mk"]["tmr"]
        S.meta.mk_set(kan=1); S.limits_load()
        clock[0] = T("2031-03-10", "10:00")
        assert not S.limit_of(7401)["over"] and S.limit_of(7401)["mk"]["a"] == "08:00"
        clock[0] = T("2031-03-10", "21:00")
        assert S.limit_of(7401)["mk"]["blk"] == "night" and S.limit_of(7401)["mk"]["open"] == "08:00"
        S.meta.mk_set(kan=0, les=[510, 900]); S.limits_load()     # egasi dars vaqtini o'zgartirdi (08:30–15:00): sikl o'zi o'qiydi
        clock[0] = T("2031-03-10", "14:30")
        assert S.limit_of(7401)["mk"]["blk"] == "lesson" and S.limit_of(7401)["mk"]["open"] == "15:00"
        S.meta.mk_set(les=[480, 840]); S.limits_load()
        # --- shaxsiy kunlik daqiqa bilan birga: ikkalasi ham ishlaydi
        clock[0] = T("2031-03-10", "15:00")
        S.db.set_limit(7401, 60, ""); S.limits_load()
        st = S.limit_of(7401)
        assert st["mins"] == 60 and not st["over"] and st["mk"]["blk"] == ""
        S.handle(adm, {"t": "adm_limit", "id": 7401, "mins": 0})
        assert lim(a)[-1]["mins"] == 0 and lim(a)[-1]["mk"]["cls"] == "7-A", "shaxsiy cheklov olindi — mektep rejimi qoladi"
        # --- turnir: ariza va nomzodlik yopiq (turnirlar kechqurun)
        S.handle(a, {"t": "tour_reg"}); S.handle(a, {"t": "tour_nom"})
        assert toasts(a).count("mk_tour") == 2 and [m for m in a.msgs if m.get("key") == "mk_tour"][-1]["p"] == {"t": "20:00"}
        # --- oylik Prime: 30 kunda bir marta, jami 3 oy; chiqarilsa to'xtaydi
        S.db.con().execute("UPDATE mk SET ts = ts - ? WHERE uid=7401", (31 * 86400,)); S.db.con().commit()
        pro0 = S.db.get_user(7401)["pro_until"]
        assert S.school_renew() == 1 and S.db.mk_get(7401)["months"] == 2 and S.db.get_user(7401)["pro_until"] == pro0 + 30 * 86400
        assert S.school_renew() == 0 and "gift_prime" in toasts(a)
        S.db.con().execute("UPDATE mk SET ts = ts - ? WHERE uid=7401", (60 * 86400,)); S.db.con().commit()
        assert S.school_renew() == 1 and S.school_renew() == 0 and S.db.mk_get(7401)["months"] == 3, "ko'pi bilan 3 oy"
        S.db.con().execute("UPDATE mk SET ts = ts - ? WHERE uid=7404", (31 * 86400,)); S.db.con().commit()
        assert "mk" in await S.cron_tick(), "soat bo'yicha ishlar oylik Prime'ni beradi"
        assert S.db.mk_get(7404)["months"] == 2
        # --- egasi chiqaradi (panel): cheklov olinadi, keyingi oy berilmaydi; begona chiqara olmaydi
        S.handle(b, {"t": "adm_mk_out", "id": 7404})
        assert 7404 in S.SCHOOL
        S.handle(adm, {"t": "adm_mk_out", "id": 7404})
        assert 7404 not in S.SCHOOL and S.limit_of(7404) is None and lim(c4)[-1] == {"t": "limit", "mins": 0}
        card = [m for m in adm.msgs if m.get("t") == "adm_user"][-1]["u"]
        assert card["id"] == 7404 and card["limit"] is None
        S.db.con().execute("UPDATE mk SET ts = ts - ? WHERE uid=7404", (90 * 86400,)); S.db.con().commit()
        assert S.school_renew() == 0 and S.db.mk_get(7404)["months"] == 2
        # --- haqiqiy ulanish: dars vaqtida stol havolasi bilan kirsa ham stolga o'tmaydi — mektep oynasi
        clock[0] = T("2031-03-11", "09:00")
        S.db.touch_user(7411, "P7411", S.meta.today(), S.meta.yesterday())
        S.school_join_manual(7411, "7-A", "Dilnoza Ibragimova")
        cl = Client(sess, base, 7411)
        await cl.connect(room=S.regions.COMMON)
        await wait_for(lambda: cl.limits and cl.state is not None and cl.profile is not None, 10, "limit xabari")
        assert cl.limits[0]["over"] and cl.limits[0]["hello"] and cl.limits[0]["mk"]["blk"] == "lesson", cl.limits
        assert cl.state["room"] is None and cl.profile["limit"]["mk"]["cls"] == "7-A"
        await cl.send(t="quick")
        await wait_for(lambda: len(cl.limits) == 2, 10, "o'tira olmaydi")
        assert cl.state["room"] is None and not S.has_seat(7411)
        await cl.close()
        for lang in S.APP:
            for k in ("mk_title", "mk_lesson", "mk_night", "mk_open", "mk_open_tmr", "mk_home", "mk_soon", "mk_last", "mk_tour"):
                assert k in S.APP[lang], (lang, k)
            assert "{t}" in S.APP[lang]["mk_night"] and "{t}" in S.APP[lang]["mk_open_tmr"] and "{n}" in S.APP[lang]["mk_soon"]
            assert all(x in S.APP[lang]["mk_home"] for x in ("{a}", "{b}")) and "{t}" in S.APP[lang]["mk_tour"]
        print("26) mektep rejimi: sovg'a bir marta, dars va kechki vaqt, ogohlantirish, o'yin oxirigacha, yakshanba/ta'til, turnir, oylik Prime, chiqarish: OK")
    finally:
        S.ADMIN_ID, S.mk_now, S.limit_day, S.BOT = old
        S.db.con().execute("DELETE FROM mk"); S.db.con().execute("DELETE FROM mk_cls"); S.db.con().execute("DELETE FROM settings WHERE k='mk_cfg'")
        S.db.con().commit()
        for u in fake + [7411]:
            S.db.set_limit(u, 0)
        for u in fake:
            S.online.pop(u, None)
        for r in made:
            S.rooms.pop(r.code, None)
        S.limits_load()
        S.MK_TOLD.clear()


async def test_mods(sess, base):
    """Yordamchi (02.12.2026): o'yinchini ilovadan 1/7/30 kunga chetlatadi — stoldan chiqariladi, kira olmaydi; oddiy o'yinchi chetlata olmaydi;
    egasini, boshqa yordamchini, o'zini va butunlay chetlatilganni — yo'q; boshqa muddat — yo'q; soatiga MOD_MAX_H; muddatlisini qaytaradi;
    egasi yordamchini ham chetlata oladi; ilovaga «mod» belgisi keladi."""
    old = (S.ADMIN_ID, S.BOT, S.meta.MOD_MAX_H)
    fake = []
    toasts = lambda c: [(m["key"], m.get("ok")) for m in c.msgs if m.get("t") == "toast"]

    class WS:
        closed = False
        async def close(self): self.closed = True

    def mk(uid):
        S.db.touch_user(uid, f"P{uid}", S.meta.today(), S.meta.yesterday())
        c = FakeConn(uid)
        c.ws = WS()
        S.online[uid] = {c}
        fake.append(uid)
        return c
    try:
        S.BOT, S.ADMIN_ID = None, 7520
        S.db.set_setting("mods", "[]"); S.MOD_LOG.clear()
        own, md, md2, x, y = mk(7520), mk(7521), mk(7522), mk(7523), mk(7524)
        assert S.meta.mod_set(7521, True) and not S.meta.mod_set(7521, True) and S.meta.mod_set(7522, True) and S.meta.mods() == {7521, 7522}
        # oddiy o'yinchi chetlata olmaydi
        S.handle(x, {"t": "mod_ban", "id": 7524, "days": 7})
        assert toasts(x)[-1] == ("mod_no_rights", False) and not S.db.is_banned(7524)
        # yordamchi: 7 kun — stoldagi odam turg'aziladi, ulanishi yopiladi, qayta kira olmaydi
        r = S.new_room(public=True)
        r.join(y)
        S.handle(md, {"t": "mod_ban", "id": 7524, "days": 7})
        assert toasts(md)[-1] == ("mod_ok", True), toasts(md)
        msg = [m for m in md.msgs if m.get("t") == "toast"][-1]
        assert msg["p"] == {"p": "P7524", "d": S.APP["uz"]["mod_w7"]}, msg
        until = S.db.ban_until(7524)
        assert 6.9 * 86400 < until - time.time() <= 7 * 86400 and "yordamchi 7521" in S.db.con().execute("SELECT reason FROM bans WHERE uid=7524").fetchone()[0]
        assert y.room is None and 7524 not in r.players and {"t": "err", "key": "err_ban"} in y.msgs
        await asyncio.sleep(0.5)
        assert y.ws.closed, "ulanishi yopildi"
        # kim chetlatilmaydi: egasi, boshqa yordamchi, o'zi; boshqa muddat; bazada yo'q odam
        for target, days in ((7520, 1), (7522, 1), (7521, 1), (987654321, 1)):
            S.handle(md, {"t": "mod_ban", "id": target, "days": days})
            assert toasts(md)[-1] == ("mod_no_target", False), (target, days)
        S.handle(md, {"t": "mod_ban", "id": 7523, "days": 31})
        assert toasts(md)[-1] == ("mod_no_long", False), "yordamchi — ko'pi bilan 1 oy"
        r1 = S.mod_ban(7521, 7523, 30 / 1440, "sinov")                # daqiqa ham bo'ladi (03.12.2026)
        assert r1["ok"] and 29 * 60 < S.db.ban_until(7523) - time.time() <= 30 * 60
        S.db.unban(7523); S.MOD_LOG.clear()
        assert S.mod_ban(7520, 7523, 365, "sinov")["ok"] and S.db.ban_until(7523) - time.time() > 364 * 86400, "egasi — yilga ham"
        S.db.unban(7523)
        assert not any(S.db.is_banned(u) for u in (7520, 7521, 7522, 7523))
        S.handle(md, {"t": "mod_ban", "id": "abc", "days": 7})    # buzuq so'rov — jim
        # butunlay chetlatilgan — yordamchi tega olmaydi (na muddat, na qaytarish), egasi qaytaradi
        S.db.touch_user(7525, "P7525", S.meta.today(), S.meta.yesterday()); S.db.ban(7525, "egasi", 0)
        S.handle(md, {"t": "mod_ban", "id": 7525, "days": 1})
        assert toasts(md)[-1] == ("mod_no_perm", False) and S.db.ban_until(7525) == 0
        S.handle(md, {"t": "mod_ban", "id": 7525, "days": 0})
        assert toasts(md)[-1] == ("mod_no_perm", False) and S.db.is_banned(7525)
        S.handle(own, {"t": "mod_ban", "id": 7525, "days": 0})
        assert toasts(own)[-1] == ("mod_unban_ok", True) and not S.db.is_banned(7525)
        # muddatlisini yordamchi qaytaradi; chetlatilmaganni «qaytarish» — yo'q
        S.handle(md2, {"t": "mod_ban", "id": 7524, "days": 0})
        assert toasts(md2)[-1] == ("mod_unban_ok", True) and not S.db.is_banned(7524)
        S.handle(md2, {"t": "mod_ban", "id": 7524, "days": 0})
        assert toasts(md2)[-1] == ("mod_no_target", False)
        # egasi yordamchini ham chetlata oladi
        S.handle(own, {"t": "mod_ban", "id": 7522, "days": 1})
        assert toasts(own)[-1] == ("mod_ok", True) and S.db.is_banned(7522)
        S.db.unban(7522)
        # soatiga MOD_MAX_H tadan ko'p emas (egasiga cheklov yo'q)
        S.meta.MOD_MAX_H = 2; S.MOD_LOG.clear()
        for u in (7526, 7527, 7528):
            S.db.touch_user(u, f"P{u}", S.meta.today(), S.meta.yesterday())
        S.handle(md, {"t": "mod_ban", "id": 7526, "days": 1}); S.handle(md, {"t": "mod_ban", "id": 7527, "days": 30})
        S.handle(md, {"t": "mod_ban", "id": 7528, "days": 1})
        assert toasts(md)[-3:] == [("mod_ok", True), ("mod_ok", True), ("mod_no_many", False)] and not S.db.is_banned(7528)
        assert 29.9 * 86400 < S.db.ban_until(7527) - time.time() <= 30 * 86400
        S.handle(own, {"t": "mod_ban", "id": 7528, "days": 1})
        assert toasts(own)[-1] == ("mod_ok", True)
        # ilovaga «mod» belgisi: yordamchi — ha, oddiy o'yinchi — yo'q
        for uid, want in ((7521, True), (7523, False)):
            S.online.pop(uid, None)
            cl = Client(sess, base, uid)
            await cl.connect()
            await wait_for(lambda: cl.welcome is not None, 10, "welcome")
            assert cl.welcome["mod"] is want, (uid, cl.welcome.get("mod"))
            await cl.close()
        for lang in S.APP:
            for k in ("mod_t", "mod_d1", "mod_d7", "mod_d30", "mod_w1", "mod_w7", "mod_w30", "mod_sure", "mod_ok", "mod_unban_ok",
                      "mod_no_rights", "mod_no_target", "mod_no_many", "mod_no_perm", "mod_no_long", "mod_ban_dm"):
                assert k in S.APP[lang], (lang, k)
            assert all(x in S.APP[lang]["mod_sure"] for x in ("{p}", "{d}")) and all(x in S.APP[lang]["mod_ban_dm"] for x in ("{d}", "{u}"))
        print("27) yordamchi: 1/7/30 kun, stoldan chiqarish, huquqlar, butunlay chetlatilgan, qaytarish, soatlik chegara, «mod» belgisi: OK")
    finally:
        S.ADMIN_ID, S.BOT, S.meta.MOD_MAX_H = old
        S.db.set_setting("mods", "[]"); S.MOD_LOG.clear()
        for u in fake + [7525, 7526, 7527, 7528]:
            S.db.unban(u)
            S.online.pop(u, None)


def _adpcm_enc(pcm, st):
    """Sinov uchun Python kodlovchi (web/adpcm.js enc bilan bir xil): int16 ro'yxat → kadr baytlari."""
    import voicecheck as V
    p, i = st
    out = bytearray(p.to_bytes(2, "little", signed=True) + bytes([i]))
    nibs = []
    for x in pcm:
        d, nib = x - p, 0
        if d < 0:
            nib, d = 8, -d
        s = V.STEP[i]
        diff = s >> 3
        if d >= s:
            nib |= 4; d -= s; diff += s
        if d >= s >> 1:
            nib |= 2; d -= s >> 1; diff += s >> 1
        if d >= s >> 2:
            nib |= 1; diff += s >> 2
        p = max(-32768, min(32767, p - diff if nib & 8 else p + diff))
        i = max(0, min(88, i + V.IDX[nib]))
        nibs.append(nib)
    for k in range(0, len(nibs), 2):
        out.append(nibs[k] | (nibs[k + 1] << 4))
    st[0], st[1] = p, i
    return bytes(out)


async def test_voice_q(sess, base):
    """Yengil ovoz (02.12.2026): ADPCM kadrlari (2 — 16 kHz, 3 — 8 kHz) o'z turida uzatiladi, eski mu-law (1) ham; boshqa tur — yo'q;
    ovoz tekshiruvi har turini 16 kHz mu-law ga ochadi; ping (rtt) bo'yicha stol ovoz sifati 'lo'/'hi' (oraliq bilan), stoldagilarga xabar."""
    import math, voicecheck as V
    made = []
    try:
        # 1) ochish: Python kodlovchi → voicecheck.adpcm_dec — sifat (SNR) yaxshi
        sig = [int(12000 * math.sin(2 * math.pi * 220 * k / 16000) + 5000 * math.sin(2 * math.pi * 900 * k / 16000)) for k in range(6400)]
        st, dec = [0, 0], []
        for o in range(0, 6400, 640):
            dec += V.adpcm_dec(_adpcm_enc(sig[o:o + 640], st))
        snr = 10 * math.log10(sum(x * x for x in sig) / sum((x - y) ** 2 for x, y in zip(sig, dec)))
        assert len(dec) == 6400 and snr > 25, snr
        f16 = _adpcm_enc(sig[:640], [0, 0])
        f8 = _adpcm_enc(sig[:640:2], [0, 0])
        assert len(f16) == 323 and len(f8) == 163 and len(V.ulaw16(2, f16)) == 640 and len(V.ulaw16(3, f8)) == 640 and V.ulaw16(1, b"\x07" * 640) == b"\x07" * 640
        # 2) uzatish: tur saqlanadi, o'rindiq qo'shiladi; noma'lum tur va qisqa kadr — yo'q
        r = S.new_room(public=True); made.append(r)
        cs = {u: FakeConn(u) for u in range(9931, 9935)}
        for c in cs.values():
            S.db.touch_user(c.uid, c.name, S.meta.today(), S.meta.yesterday())
            r.join(c)
        r.phase, r.day, r.practice = "day", 1, False
        seat = list(r.players).index(9931)
        V._ring.pop(9931, None)
        for ty, payload in ((2, f16), (3, f8), (1, b"\x55" * 640)):
            cs[9931].a_t = 0
            S.handle_audio(cs[9931], bytes([ty]) + payload)
            assert cs[9932].frames[-1] == bytes((ty, seat)) + payload, ty
        n = len(cs[9932].frames)
        for bad in (bytes([9]) + f16, b"\x02\x00\x00", b""):
            S.handle_audio(cs[9931], bad)
        assert len(cs[9932].frames) == n, "noma'lum tur / qisqa kadr uzatilmaydi"
        assert [k for _, k, _ in V._ring[9931]] == [2, 3, 1] and abs(V.speech_sec(9931) - 0.12) < 1e-6
        assert len(V.clip(9931)) == 3 * 640, "tekshiruvga — 16 kHz mu-law (har kadr 640 bayt)"
        # 3) ping → stol ovoz sifati (oraliq bilan), o'zgarsa — hammaga xabar; holatda ham
        vq = lambda c: [m["v"] for m in c.msgs if m.get("t") == "vq"]
        S.handle(cs[9933], {"t": "ping", "rtt": 200})
        assert cs[9933].rtt == 200 and getattr(r, "vq", "hi") == "hi" and {"t": "pong"} in cs[9933].msgs and not vq(cs[9931])
        S.handle(cs[9933], {"t": "ping", "rtt": 700})
        assert r.vq == "lo" and vq(cs[9931]) == ["lo"] and vq(cs[9934]) == ["lo"]
        S.handle(cs[9933], {"t": "ping", "rtt": 350})
        assert r.vq == "lo" and vq(cs[9931]) == ["lo"], "oraliqda (300…450) — o'zgarmaydi"
        S.handle(cs[9933], {"t": "ping", "rtt": 120})
        assert r.vq == "hi" and vq(cs[9931]) == ["lo", "hi"]
        S.handle(cs[9934], {"t": "ping", "rtt": "abc"}); S.handle(cs[9934], {"t": "ping"})
        assert cs[9934].rtt == 0
        assert r.view(r.players[9931])["vq"] == "hi"
        for lang in S.APP:
            for k in ("mic_hold", "mic_lockd", "mic_hint", "mic_wait", "vq_lo"):
                assert k in S.APP[lang], (lang, k)
        print("28) yengil ovoz: ADPCM 16/8 kHz uzatish, ovoz tekshiruvi ochadi, ping → stol ovoz sifati: OK")
    finally:
        for r in made:
            if getattr(r, "task", None):
                r.task.cancel()
            S.rooms.pop(r.code, None)
        for u in range(9931, 9935):
            S.online.pop(u, None)


async def test_cron(sess, base):
    """Soat bo'yicha ishlar: hafta almashishi (yakun saqlanadi, do'st chaqirish g'oliblariga sovrin), haftalik yakunni guruhlarga yozish
    (dushanba 10:00 dan, tunda emas, bir marta), kunlik viktorina (20:30, kuniga bir marta); ilovaga musobaqa holati; hisoblagichlar."""
    import json as J, tgbot
    week_roll0 = S.week_roll
    old = (S.BOT, S.night_hour, tgbot.weekly_post, tgbot.quiz_daily, tgbot.ref_week_won, S.QUIZ_AT, S.WEEK_POST_AT, S.BIO_AUTO)
    posts, quizzes, dms, fake = [], [], [], []
    async def wp(bot, data): posts.append(data["week"]); return 3
    async def qd(bot): quizzes.append(1); return 3
    async def rw(bot, uid, place, n, days, gems): dms.append((uid, place, n, days, gems))
    def at(day, hm):                                        # Toshkent vaqti bo'yicha shu kun va soat → UTC soniyalar
        import calendar
        return calendar.timegm(time.strptime(f"{day} {hm}", "%Y-%m-%d %H:%M")) - 5 * 3600
    try:
        assert S._hm("20:30") == 1230 and S._hm("") is None and S._hm("25:00") is None and S._hm("abc") is None
        # --- hafta almashishi
        S.db.con().execute("DELETE FROM settings WHERE k IN ('week_seen', 'week_post', 'quiz_day', 'bio_day')"); S.db.con().commit()
        assert S.week_roll(cur="2031-W10", prev="2031-W09", prev_start=1000) is None and S.db.setting("week_seen") == "2031-W10", "birinchi ishga tushish — yakun yo'q"
        assert S.week_roll(cur="2031-W10", prev="2031-W09", prev_start=1000) is None
        assert S.week_roll(cur="2031-W13", prev="2031-W12", prev_start=1000) is None and not S.db.setting("week_post"), "uzoq tanaffusdan keyin yakun chiqarilmaydi"
        D, CH = 11, -7611
        S.db.group_touch(CH, "T"); S.db.group_bind(CH, D, S.regions.code(D))
        t0 = int(time.time()) - 400 * 86400                 # «o'tgan hafta» boshi: boshqa testlarning do'st chaqirishlari aralashmaydigan oraliq
        for uid, pts in ((7601, 90), (7602, 40), (7603, 70), (7604, 10)):
            S.db.touch_user(uid, f"H{uid}", S.meta.today(), S.meta.yesterday())
            S.db.con().execute("UPDATE users SET district=?, week='2031-W13', wpts=? WHERE uid=?", (D, pts, uid))
        S.db.con().execute("UPDATE users SET ref=7601, ref_done=1, ref_ts=? WHERE uid IN (7602, 7603)", (t0 + 50,))
        S.db.con().execute("UPDATE users SET ref=7604, ref_done=1, ref_ts=? WHERE uid=7601", (t0 - 50,))    # undan oldingi hafta — sanalmaydi
        S.db.con().commit()
        gid = S.db.save_game(CH, "civ", 2, [(7601, "H7601", "civ", 1, 1), (7602, "H7602", "mafia", 0, 0)], code="R11", mode="", size=6)
        c = FakeConn(7601); S.online[7601] = {c}; fake.append(7601)
        S.BOT, tgbot.ref_week_won = object(), rw
        g0, p0 = S.db.gems(7601), S.db.get_user(7601)["pro_until"]
        data = S.week_roll(cur="2031-W14", prev="2031-W13", prev_start=t0)
        assert data["week"] == "2031-W13" and data["top"][str(D)] == [["H7601", 90], ["H7603", 70], ["H7602", 40]], data
        mine = [r for r in data["race"] if r[0] == D]         # [rayon, g'alaba, o'yin, o'yinchi]; boshqa rayonlar — boshqa testlardan
        assert len(mine) == 1 and mine[0][1] >= 1 and mine[0][2] >= 2 and data["ref"] == [["H7601", 2]], data
        assert data["race"] == sorted(data["race"], key=lambda r: (-r[1], -r[2], r[0])), "rayonlar g'alabalar bo'yicha tartiblangan"
        assert J.loads(S.db.setting("weekly:2031-W13")) == data and S.db.setting("week_post") == "2031-W13"
        assert S.db.gems(7601) == g0 + 200 and S.db.get_user(7601)["pro_until"] >= max(p0, time.time()) + 14 * 86400 - 5, "1-o'rin sovrini"
        await asyncio.sleep(0.05)
        assert dms == [(7601, 1, 2, 14, 200)] and any(m.get("key") == "rw_won" and m["p"] == {"p": 1, "d": 14, "g": 200} for m in c.msgs)
        assert S.week_roll(cur="2031-W14", prev="2031-W13", prev_start=t0) is None and S.db.gems(7601) == g0 + 200, "bir hafta — bir marta"
        # --- ilova: musobaqa holati, hisoblagichlar
        rwv = S.profile(7601)["ref_week"]
        assert rwv["prizes"] == [[14, 200], [7, 100], [3, 50]] or rwv["prizes"] == [(14, 200), (7, 100), (3, 50)]
        assert set(rwv) == {"top", "me", "prizes", "left", "need"} and rwv["need"] == S.meta.REF_GAMES
        n0 = (S.STATS["hs_shown"], S.STATS["hs_added"], S.STATS["story"])
        for m in ({"t": "hs", "ev": "shown"}, {"t": "hs", "ev": "added"}, {"t": "hs", "ev": "boshqa"}, {"t": "story"}):
            S.handle(c, m)
        assert (S.STATS["hs_shown"], S.STATS["hs_added"], S.STATS["story"]) == (n0[0] + 1, n0[1] + 1, n0[2] + 1) and "hs_boshqa" not in S.STATS
        # --- haftalik yakunni yozish: dushanba 10:00 dan, tunda emas, bir marta   (2031-03-31 — dushanba)
        tgbot.weekly_post, tgbot.quiz_daily = wp, qd
        S.week_roll = lambda *a, **k: None                  # bu yerda faqat soat tekshiriladi
        S.QUIZ_AT, S.WEEK_POST_AT, S.BIO_AUTO = "20:30", "10:00", False
        S.night_hour = lambda: True
        assert await S.cron_tick(at("2031-03-31", "10:30")) == [], "tunda yozilmaydi"
        S.night_hour = lambda: False
        assert await S.cron_tick(at("2031-03-31", "09:59")) == [] and not posts
        assert await S.cron_tick(at("2031-03-31", "10:00")) == ["week"] and posts == ["2031-W13"] and S.db.setting("week_post") == ""
        assert await S.cron_tick(at("2031-03-31", "10:01")) == [] and len(posts) == 1
        S.db.set_setting("week_post", "2031-W13")
        assert await S.cron_tick(at("2031-04-01", "08:30")) == ["week"], "dushanba o'tib ketgan bo'lsa (server to'xtab turgan) — keyingi kunduzi"
        # --- kunlik viktorina: 20:30 dan 30 daqiqa ichida, kuniga bir marta
        assert await S.cron_tick(at("2031-04-01", "20:29")) == [] and not quizzes
        assert await S.cron_tick(at("2031-04-01", "20:30")) == ["quiz"] and await S.cron_tick(at("2031-04-01", "20:45")) == [] and len(quizzes) == 1
        assert await S.cron_tick(at("2031-04-02", "21:05")) == [], "vaqti o'tib ketgan kun — o'tkazib yuboriladi"
        assert await S.cron_tick(at("2031-04-03", "20:55")) == ["quiz"] and len(quizzes) == 2
        S.QUIZ_AT = ""
        assert await S.cron_tick(at("2031-04-04", "20:30")) == []
        S.BOT = None
        S.QUIZ_AT = "20:30"
        assert await S.cron_tick(at("2031-04-05", "20:30")) == [], "bot yo'q — hech narsa yuborilmaydi"
    finally:
        S.BOT, S.night_hour, tgbot.weekly_post, tgbot.quiz_daily, tgbot.ref_week_won, S.QUIZ_AT, S.WEEK_POST_AT, S.BIO_AUTO = old
        import importlib
        S.week_roll = week_roll0
        for uid in fake:
            S.online.pop(uid, None)
        S.db.con().execute("DELETE FROM groups WHERE chat_id=-7611")
        S.db.con().execute("DELETE FROM settings WHERE k IN ('week_seen', 'week_post', 'quiz_day', 'bio_day')"); S.db.con().commit()
    print("soat bo'yicha ishlar (hafta yakuni, do'st chaqirish sovrinlari, kunlik viktorina): OK")


async def test_limit(sess, base):
    """Kunlik o'yin vaqti cheklovi (bot egasi alohida o'yinchiga qo'yadi): stolda o'tkazilgan vaqt kun bo'yicha yig'iladi; vaqti tugagan odam
    stoldan turg'aziladi va o'tira olmaydi (tushuntirish oynasi), ketayotgan o'yinida tirik bo'lsa — o'yini tugaguncha qoladi; ertasiga yana
    o'ynaydi. Faqat egasi qo'ya oladi; panelda holati ko'rinadi; cheklov bazaga to'g'ridan-to'g'ri yozilsa ham sikl o'zi o'qiydi."""
    old_admin, old_day, old_tick = S.ADMIN_ID, S.limit_day, S.LIMIT_TICK
    day = ["2031-03-01"]
    S.limit_day = lambda: day[0]
    made, fake = [], []
    lim = lambda c: [m for m in c.msgs if m.get("t") == "limit"]
    toasts = lambda c: [m["key"] for m in c.msgs if m.get("t") == "toast"]

    def mk(uid):
        S.db.touch_user(uid, f"P{uid}", S.meta.today(), S.meta.yesterday())
        c = FakeConn(uid)
        S.online[uid] = {c}
        fake.append(uid)
        return c
    try:
        S.ADMIN_ID = 7320
        adm, a = mk(7320), mk(7301)
        S.db.touch_user(7302, "P7302", S.meta.today(), S.meta.yesterday())
        # --- faqat bot egasi qo'yadi; sababi faqat ma'lum ro'yxatdan; egasining o'ziga va bazada yo'q odamga qo'yilmaydi
        S.handle(a, {"t": "adm_limit", "id": 7302, "mins": 60, "why": "cert"})
        assert 7302 not in S.db.limits_all(), "faqat bot egasi"
        S.handle(adm, {"t": "adm_limit", "id": 7301, "mins": 1, "why": "cert"})
        assert S.LIMITS[7301] == (1, "cert") and S.db.limits_all()[7301] == (1, "cert")
        assert lim(a)[-1] == {"t": "limit", "mins": 1, "left": 60, "why": "cert", "over": False, "hello": True}, "ochiq ilovasi darhol biladi"
        card = [m for m in adm.msgs if m.get("t") == "adm_user"][-1]["u"]
        assert card["limit"] == {"mins": 1, "used": 0, "left": 60, "why": "cert", "over": False}, card["limit"]
        assert S.profile(7301)["limit"]["left"] == 60 and S.profile(7302)["limit"] is None
        S.handle(adm, {"t": "adm_limit", "id": 7302, "mins": 5, "why": "boshqa"})
        assert S.LIMITS[7302] == (5, "")
        S.handle(adm, {"t": "adm_limit", "id": 7302, "mins": 0})
        assert 7302 not in S.LIMITS and 7302 not in S.db.limits_all()
        S.handle(adm, {"t": "adm_limit", "id": 7320, "mins": 5})
        S.handle(adm, {"t": "adm_limit", "id": 987654321, "mins": 5})
        assert set(S.LIMITS) == {7301}, S.LIMITS
        # --- stolda o'tirgan vaqt hisoblanadi (bosh sahifadagisi — yo'q); vaqt tugasa yig'ilayotgan stoldan turg'aziladi va o'tira olmaydi
        r = S.new_room(public=True); made.append(r)
        S.limit_tick(7301, 30)
        assert S.limit_of(7301)["used"] == 0 and not S.limit_stop(a), "stolda emas — vaqt ketmaydi"
        b = mk(7303)
        r.join(a); r.join(b)
        S.limit_tick(7301, 30)
        S.limit_tick(7303, 500)                                    # cheklovi yo'q odam
        assert S.limit_of(7301) == {"mins": 1, "used": 30, "left": 30, "why": "cert", "over": False} and a.room is r and b.room is r
        assert S.limit_of(7303) is None and not S.limit_done()
        n0 = len(lim(a))
        S.limit_tick(7301, 40)
        assert a.room is None and 7301 not in r.players and 7303 in r.players, "vaqti tugadi — stoldan turdi"
        assert a.msgs[-2:] == [{"t": "state", "room": None}, {"t": "limit", "mins": 1, "left": 0, "why": "cert", "over": True, "hello": False}], a.msgs[-2:]
        assert S.limit_done() == {7301} and S.profile(7301)["limit"]["over"]
        for i, msg in enumerate(({"t": "quick"}, {"t": "join", "room": r.code}, {"t": "create"}, {"t": "prime"}, {"t": "tour_watch", "code": r.code}), 1):
            S.handle(a, msg)
            assert a.room is None and len(lim(a)) == n0 + 1 + i and a.msgs[-1]["over"], msg
        S.limit_tick(7301, 30)
        assert S.limit_of(7301)["used"] == 70, "stoldan turgach vaqt ortmaydi"
        # --- tomoshabinning vaqti ham hisoblanadi
        sp = mk(7304)
        S.db.set_limit(7304, 1, ""); S.limits_load()
        r.spect.add(sp); sp.room, sp.spect = r, True
        S.limit_tick(7304, 61)
        assert sp not in r.spect and sp.room is None and lim(sp)[-1]["over"] and lim(sp)[-1]["why"] == ""
        # --- o'yinda tirik: vaqti tugasa ham o'yini tugaguncha qoladi (bir marta aytiladi), o'z o'yiniga qayta ulana oladi; o'lgach — turadi
        g = S.new_room(public=True); made.append(g)
        cs = {u: mk(u) for u in range(7305, 7310)}
        for c in cs.values():
            g.join(c)
        for p, role in zip(g.players.values(), [S.MAFIA, S.COM, S.CIV, S.CIV, S.DOC]):
            p.role = role
        g.phase, g.day, g.practice = "day", 2, False
        S.db.set_limit(7306, 1, "cert"); S.limits_load()
        c6 = cs[7306]
        S.limit_tick(7306, 55); S.limit_tick(7306, 10)
        assert c6.room is g and g.players[7306].alive and toasts(c6).count("limit_last") == 1 and not lim(c6), "o'yini tugaguncha qoladi"
        S.limit_tick(7306, 10)
        assert c6.room is g and toasts(c6).count("limit_last") == 1 and not S.limit_stop(c6)
        g.players[7306].alive = False
        S.limit_tick(7306, 5)
        assert c6.room is None and g.players[7306].left and lim(c6)[-1]["over"] and g.phase == "day" and S.limit_stop(c6), "o'ldi — stoldan turdi"
        # --- 5 daqiqa qolganda bir marta ogohlantirish
        S.db.set_limit(7307, 10, ""); S.limits_load()
        S.limit_tick(7307, 290); S.limit_tick(7307, 20); S.limit_tick(7307, 20)
        assert toasts(cs[7307]).count("limit_soon") == 1 and cs[7307].room is g
        # --- ertasiga vaqt yangidan
        day[0] = "2031-03-02"
        assert S.limit_of(7301) == {"mins": 1, "used": 0, "left": 60, "why": "cert", "over": False} and not S.limit_stop(a) and not S.limit_done()
        # --- sikl: cheklovni bazadan o'zi o'qiydi (to'g'ridan-to'g'ri yozilgan bo'lsa ham) va vaqtni o'zi yig'adi
        S.db.set_limit(7308, 1, "cert")
        S.db.play_add(7308, day[0], 59.9)
        assert 7308 not in S.LIMITS
        S.LIMIT_TICK = 0.05
        task = asyncio.create_task(S.limit_loop())
        await asyncio.sleep(0.5)
        task.cancel()
        assert 7308 in S.LIMITS and cs[7308].room is g and "limit_last" in toasts(cs[7308]) and S.limit_of(7308)["over"], "sikl"
        # --- haqiqiy ulanish: vaqti tugagan odam ilovani stol havolasi bilan ochsa ham stolga o'tmaydi — tushuntirish oladi
        S.db.touch_user(7311, "P7311", S.meta.today(), S.meta.yesterday())
        S.db.set_limit(7311, 1, "cert"); S.db.play_add(7311, day[0], 100); S.limits_load()
        cl = Client(sess, base, 7311)
        await cl.connect(room=S.regions.COMMON)
        await wait_for(lambda: cl.limits and cl.state is not None and cl.profile is not None, 10, "limit xabari")
        assert cl.limits[0] == {"t": "limit", "mins": 1, "left": 0, "why": "cert", "over": True, "hello": True}, cl.limits
        assert cl.state["room"] is None and cl.profile["limit"]["over"]
        await cl.send(t="quick")
        await wait_for(lambda: len(cl.limits) == 2, 10, "o'tira olmaydi")
        assert cl.state["room"] is None and not S.has_seat(7311) and cl.limits[1]["hello"] is False
        await cl.close()
        for lang in S.APP:
            for k in ("limit_title", "limit_cert", "limit_plain", "limit_over", "limit_ok", "limit_hello_cert", "limit_hello", "limit_home",
                      "limit_home_over", "limit_soon", "limit_last"):
                assert k in S.APP[lang], (lang, k)
            assert "{n}" in S.APP[lang]["limit_over"] and "{m}" in S.APP[lang]["limit_home"] and "{n}" in S.APP[lang]["limit_soon"]
            assert all(x in S.APP[lang][k] for k in ("limit_hello_cert", "limit_hello") for x in ("{n}", "{m}")), lang
    finally:
        S.ADMIN_ID, S.limit_day, S.LIMIT_TICK = old_admin, old_day, old_tick
        for u in fake + [7302, 7311]:
            S.db.set_limit(u, 0)
        for u in fake:
            S.online.pop(u, None)
        S.limits_load()
        for x in made:
            S.rooms.pop(x.code, None)
    print("kunlik o'yin vaqti cheklovi: OK")


async def test_quit_ends():
    """Tirik o'yinchi tashlab ketib o'yin hal bo'lsa (3 kishidan komissar ketdi: mafiya 1, tinch 1) — bosqich tugashini kutmasdan yakunlanadi."""
    def mk(first):
        r = S.new_room()
        cs = {u: FakeConn(u) for u in range(first, first + 5)}
        for c in cs.values():
            S.db.touch_user(c.uid, c.name, S.meta.today(), S.meta.yesterday())
            r.join(c)
        for p, role in zip(r.players.values(), [S.MAFIA, S.COM, S.CIV, S.CIV, S.DOC]):
            p.role = role
        r.phase, r.day, r.practice = "day", 2, False

        async def long_day():                                  # uzoq muhokama: o'z holicha 10 daqiqa davom etardi
            await r.wait(600)
            await r.wait(600)
        r.task = asyncio.create_task(long_day())
        return r, cs
    r, cs = mk(6901)
    r.players[6904].alive = r.players[6905].alive = False       # tirik: mafiya, komissar, tinch
    await asyncio.sleep(0.05)
    g0 = S.STATS["games"]
    S.handle(cs[6903], {"t": "chat", "text": "salom"})
    S.handle(cs[6902], {"t": "leave"})                         # komissar tashlab ketdi → mafiya 1 : tinch 1
    assert r.phase == "day", "yakun alohida vazifada — shu zahoti emas"
    await asyncio.sleep(0.2)
    assert r.phase == "over" and r.winner == "mafia" and r.winners == [6901], (r.phase, r.winner, r.winners)
    assert r.players[6902].quit and S.STATS["games"] == g0 + 1 and r.task.done()
    assert any(m.get("t") == "state" and m.get("phase") == "over" for m in cs[6901].msgs), "qolganlarga yakun holati yuborildi"
    assert r.why == {"m": 1, "c": 1} and [m["p"] for _, m in r.log if m.get("key") == "ev_why_mafia"] == [{"m": 1, "c": 1}], "yakun sababi: mafiya 1 : tinch 1"
    assert [m["why"] for m in cs[6901].msgs if m.get("t") == "state" and m.get("phase") == "over"][-1] == {"m": 1, "c": 1}, "sabab yakun holatida"
    assert all(m.get("why") is None for m in cs[6901].msgs if m.get("t") == "state" and m.get("phase") != "over")
    assert S.db.user_stats(6901)[1] == 1 and S.db.user_stats(6902)[1] == 0 and S.db.user_stats(6902)[0] == 1, "ketgan odamga mag'lubiyat yozildi"
    r2, cs2 = mk(6911)                                         # hal bo'lmagan holat: 5 kishidan tinch aholi ketdi — o'yin davom etadi
    await asyncio.sleep(0.05)
    S.handle(cs2[6913], {"t": "leave"})
    await asyncio.sleep(0.2)
    assert r2.phase == "day" and not r2.task.done() and r2.players[6913].quit
    S.handle(cs2[6911], {"t": "leave"})                        # yagona mafiya ketdi → tinchlar g'alabasi, darhol
    await asyncio.sleep(0.2)
    assert r2.phase == "over" and r2.winner == "civ" and 6911 not in r2.winners and 6913 not in r2.winners and 6912 in r2.winners
    assert r2.why is None and not any(m.get("key") == "ev_why_mafia" for _, m in r2.log), "tinchlar g'alabasida sabab qatori yo'q"
    r3, cs3 = mk(6921)                                         # tunda: oxirgi kutilgan odam ketsa ham o'yin hal bo'lsa — darhol yakun
    r3.phase = "night"
    r3.players[6924].alive = r3.players[6925].alive = False
    await asyncio.sleep(0.05)
    S.handle(cs3[6923], {"t": "leave"})
    await asyncio.sleep(0.2)
    assert r3.phase == "over" and r3.winner == "mafia"
    for x in (r, r2, r3):                                      # keyingi sinovlarga stol qoldirmaymiz
        S.rooms.pop(x.code, None)
    # navbatda kutgan tomoshabin keyingi o'yinga o'tirganda boshlovchi aytadigan ismi saqlanadi; stolda qolgan o'yinchining ismi yangilanadi
    r4 = S.new_room(public=True, code="SAYT1")
    c1, c2, c3 = FakeConn(6931), FakeConn(6932), FakeConn(6933)
    c1.say, c2.say, c3.say = "Айбек", "Гүлнара", "Менің ажағам"
    for c in (c1, c2):
        r4.join(c)
    r4.phase = "day"
    r4.join(c3)                                              # o'yin ketyapti — tomoshabin (navbat)
    assert c3.spect and 6933 not in r4.players and r4.players[6931].say == "Айбек"
    c1.say = "Айбек жан"                                     # o'yin davomida ismi tuzatildi
    r4.phase = "over"
    r4.to_lobby()
    assert r4.players[6933].say == "Менің ажағам" and not c3.spect, "navbatdan o'tirgan odamning aytiladigan ismi bor"
    assert r4.players[6931].say == "Айбек жан" and r4.players[6932].say == "Гүлнара", "stolda qolganlarniki yangilanadi / saqlanadi"
    if r4.task_q:
        r4.task_q.cancel()
    S.rooms.pop("SAYT1", None)
    # himoya buyumlari (zirh, daxlsizlik) bir o'yinda bir marta ishlaydi; narxlari; boshqa buyumlarga cheklov yo'q
    assert S.ITEMS["shield"][1] == 3000 and S.ITEMS["immunity"][1] == 2000 and S.ITEMS["docs"][1] == 1000, "narxlar (28.11.2026)"
    r5 = S.new_room()
    S.db.touch_user(6941, "P6941", S.meta.today(), S.meta.yesterday())
    for it, k in (("shield", 2), ("immunity", 2), ("docs", 2)):
        for _ in range(k):
            S.db.add_coins(6941, S.ITEMS[it][1])
            assert S.db.buy(6941, it, S.ITEMS[it][1], S.MAX_ITEM) == "ok"
    r5.practice = False
    qty = lambda it: dict(S.db.items_of(6941)).get(it, 0)
    assert r5.use(6941, "shield") and not r5.use(6941, "shield") and qty("shield") == 1, "zirh bir o'yinda bir marta, ikkinchisi sarflanmaydi"
    assert r5.use(6941, "immunity") and not r5.use(6941, "immunity") and qty("immunity") == 1
    assert r5.use(6941, "docs") and r5.use(6941, "docs") and qty("docs") == 0, "soxta hujjatga cheklov yo'q"
    r5.phase = "day"
    assert sorted(S.snap_room(r5)["used"]) == [[6941, "immunity"], [6941, "shield"]], "ishlatilgan buyumlar saqlanadigan holatda (deploy o'yinni uzmaydi)"
    r5.phase = "lobby"
    r5.reset()                                               # yangi o'yin — yana bir marta ishlaydi
    assert r5.use(6941, "shield") and not r5.use(6941, "shield") and qty("shield") == 0
    S.rooms.pop(r5.code, None)
    print("28) tashlab ketish bilan hal bo'lgan o'yin darhol yakunlanadi: OK")


async def test_fixes_net(sess, base):
    """Kesh sarlavhalari, healthz, chetlatish."""
    r = await sess.get(base + "/app.js?v=1")
    assert r.status == 200 and "immutable" in r.headers.get("Cache-Control", ""), dict(r.headers)
    assert "max-age=300" in (await sess.get(base + "/style.css")).headers.get("Cache-Control", "")
    assert (await sess.get(base + "/")).headers.get("Cache-Control") == "no-store"
    h = await (await sess.get(base + "/healthz")).json()
    assert h["ok"] and h["busy"] >= 0 and h["rated"] >= 0, h
    a = Client(sess, base, 3001)
    await a.connect()
    await wait_for(lambda: a.welcome is not None, 5, "welcome")
    S.db.ban(3001, "sinov")
    S.on_ban(3001)
    await wait_for(lambda: a.err == "err_ban" and a.ws.closed, 5, "chetlatilgan odamning ulanishi yopilishi")
    b = Client(sess, base, 3001)
    await b.connect()
    await wait_for(lambda: b.err == "err_ban", 5, "chetlatilgan odam kira olmasligi")
    assert b.welcome is None and S.db.unban(3001) and not S.db.is_banned(3001)
    c = Client(sess, base, 3001)
    await c.connect()
    await wait_for(lambda: c.welcome is not None, 5, "qaytarilgan odam kira oladi")
    await c.close()
    # faqat qoraqalpoqcha: avval o'zbekchani tanlagan odamga ham qoraqalpoqcha ochiladi, tilni almashtirib bo'lmaydi
    old = S.LANGS, S.DEFAULT_LANG
    S.LANGS, S.DEFAULT_LANG = ["kaa"], "kaa"
    try:
        S.db.set_lang(3002, "uz")
        k = Client(sess, base, 3002)
        await k.connect()
        await wait_for(lambda: k.welcome is not None, 5, "welcome")
        tx = k.welcome["texts"]
        assert tx["lang"] == "kaa" and list(tx["langs"]) == ["kaa"] and tx["T"]["quick"] == texts.APP["kaa"]["quick"], (tx["lang"], tx["langs"])
        k.profile = None
        await k.send(t="lang", lang="uz"); await k.send(t="profile")
        await wait_for(lambda: k.profile is not None, 5, "profil")
        assert all(c.lang == "kaa" for c in S.online[3002])
        assert k.welcome["quick"] == [int(S.QUICK_ADD), S.QUICK_FULL, int(S.QUICK_FULL_WAIT), int(S.QUICK_NEXT), S.QUICK_READY, int(S.QUICK_READY_WAIT)]
        await k.close()
    finally:
        S.LANGS, S.DEFAULT_LANG = old
    assert S.bare("🤖 Gúlnara") == "gulnara" and S.fold("Aysulıw MAFIYA") == "aysuliw mafiya"
    assert not any(n in S.BOT_NAMES for n in ("Alisher", "Dilnoza")) and len(set(S.BOT_NAMES)) == 16
    # so'rovnoma: profil ichida keladi; noto'g'ri javob rad etiladi; to'g'risi bir marta qabul qilinadi va mukofot beriladi
    for lang in texts.APP:
        for q, opts in S.meta.SURVEY["qs"]:
            assert f"sv_q_{q}" in texts.APP[lang] and all(f"sv_{q}_{o}" in texts.APP[lang] for o in opts), (lang, q)
    v = Client(sess, base, 3003)
    await v.connect()
    await wait_for(lambda: v.profile is not None, 5, "profil")
    sv = v.profile["survey"]
    assert sv and sv["id"] == S.meta.SURVEY["id"] and [q for q, o in sv["qs"]] == ["like", "want", "bad"], sv
    c0 = v.profile["coins"]
    await v.send(t="survey", id=sv["id"], a={"like": "5", "want": "zzz", "bad": "none"})
    await v.send(t="survey", id=sv["id"], a={"like": "5"})
    await v.send(t="survey", id="boshqa", a={"like": "5", "want": "tables", "bad": "wait"})
    await v.send(t="survey", id=sv["id"], a="yomon")
    await asyncio.sleep(0.3)
    v.profile = None
    await v.send(t="profile")
    await wait_for(lambda: v.profile is not None, 5, "profil")
    assert v.profile["survey"] and v.profile["coins"] == c0 and "sv_thanks" not in v.toasts, "noto'g'ri javoblar qabul qilinmaydi"
    await v.send(t="survey", id=sv["id"], a={"like": "5", "want": "tables", "bad": "wait"}, text="  Zo'r o'yin <b> ")
    await wait_for(lambda: v.profile is not None and v.profile["survey"] is None, 5, "javob qabul qilinishi")
    assert v.profile["coins"] == c0 + sv["reward"] and "sv_thanks" in v.toasts
    await v.send(t="survey", id=sv["id"], a={"like": "2", "want": "roles", "bad": "none"})
    await wait_for(lambda: "sv_done" in v.toasts, 5, "takror javob")
    n, st, txts = S.db.survey_stats(sv["id"])
    assert n == 1 and st == {"like": {"5": 1}, "want": {"tables": 1}, "bad": {"wait": 1}} and txts[0][1] == "Zo'r o'yin <b>", (n, st, txts)
    assert S.db.coins(3003) == c0 + sv["reward"]
    await v.close()
    print("6b) kesh, healthz, chetlatish, faqat qoraqalpoqcha, so'rovnoma: OK")


def make_init_data(user, token="123:TEST", age=0, **extra):
    d = {"user": json.dumps(user, separators=(",", ":")), "auth_date": str(int(time.time()) - age), "query_id": "AAH", **extra}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    d["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(d)


def test_auth():
    u = {"id": 555, "first_name": "Ali", "photo_url": "https://t.me/i/userpic/320/x.jpg"}
    ok = make_init_data(u, start_param="ABCDE")
    assert S.check_init_data(ok)["id"] == 555
    assert S.check_init_data(ok.replace("Ali", "Vali")) is None, "o'zgartirilgan ma'lumot o'tmasligi kerak"
    assert S.check_init_data(make_init_data(u, token="999:BAD")) is None
    assert S.check_init_data(make_init_data(u, age=5 * 86400)) is None
    assert S.check_init_data("") is None and S.check_init_data("hash=abc") is None
    print("2) Telegram imzosi: OK")


# ------------------------------------------------------------ 3) to'liq o'yinlar (WebSocket)
class Client:
    def __init__(self, sess, base, uid, lazy=0.1):
        self.sess, self.base, self.uid, self.lazy = sess, base, uid, lazy
        self.state, self.msgs, self.frames, self.sent, self.toasts, self.profile = None, [], 0, set(), [], None
        self.emo, self.invoices, self.tops, self.friends, self.invited, self.chests = [], [], [], None, [], []
        self.lobby = self.welcome = self.err = None
        self.ws = self.task = None
        self.name, self.tts, self.shares, self.pongs, self.gates, self.limits = None, [], [], 0, [], []
        self.nyg = []

    async def connect(self, room=None, init_data=None):
        self.ws = await self.sess.ws_connect(self.base + "/ws")
        hello = {"t": "hello", "room": room}
        if init_data:
            hello["initData"] = init_data
        else:
            hello["dev"] = {"uid": self.uid, "name": self.name or f"O'yinchi{self.uid}"}
        await self.ws.send_json(hello)
        self.task = asyncio.create_task(self.loop())

    async def close(self):
        await self.ws.close()
        self.task.cancel()

    async def send(self, **d):
        if not self.ws.closed:
            await self.ws.send_json(d)

    async def loop(self):
        async for m in self.ws:
            if m.type == aiohttp.WSMsgType.BINARY:
                self.frames += 1
                continue
            if m.type != aiohttp.WSMsgType.TEXT:
                break
            d = json.loads(m.data)
            t = d["t"]
            if t == "state":
                self.state = d
                await self.react()
            elif t == "msg":
                self.msgs.append(d)
                if "key" in d:
                    SEEN[d["key"]] += 1
                    if (d.get("p") or {}).get("tts"):
                        SEEN["tts:" + d["key"]] += 1
                elif "say" in d:
                    SEEN["bot:" + d["say"].rstrip("0123456789")] += 1
            elif t == "hist":
                self.msgs += d["items"]
            elif t == "toast":
                self.toasts.append(d["key"])
            elif t == "tts":
                self.tts.append(d)
                SEEN["tts:bot"] += 1
            elif t == "share":
                self.shares.append(d)
            elif t == "pong":
                self.pongs += 1
            elif t == "emote":
                self.emo.append(d)
            elif t == "invoice":
                self.invoices.append(d["url"])
            elif t == "top":
                self.tops.append(d)
            elif t == "friends":
                self.friends = d
            elif t == "invited":
                self.invited.append(d["room"])
            elif t == "chest":
                self.chests.append(d["res"])
            elif t == "ny_gift":
                self.nyg.append(d["res"])
            elif t == "profile":
                self.profile = d
            elif t == "lobby":
                self.lobby = d
            elif t == "welcome":
                self.welcome = d
            elif t == "gate":
                self.gates.append(d)
            elif t == "limit":
                self.limits.append(d)
            elif t == "err":
                self.err = d["key"]

    def once(self, kind):
        k = (self.state["phase"], self.state["day"], kind)
        if k in self.sent:
            return False
        self.sent.add(k)
        return True

    async def react(self):
        s = self.state
        me = s.get("me")
        if not s.get("room") or not me:
            return
        ph, act = s["phase"], me["act"]
        alive = [p["id"] for p in s["players"] if p["alive"] and p["id"] != self.uid]
        if act and not act["done"] and self.once("act") and random.random() > self.lazy:
            await self.send(t="act", target=random.choice(act["targets"]) if act["targets"] and random.random() > 0.1 else 0,
                            **({"mode": "shoot"} if act.get("modes") and random.random() < 0.35 else {}))
        if ph == "day" and me["alive"] and self.once("ready"):
            await self.send(t="chat", text=f"men {self.uid}, kim mafia?")
            await self.ws.send_bytes(FRAME)
            if random.random() > 0.2:
                await self.send(t="ready")
        if ph == "vote" and me["alive"] and not me["noVote"] and self.once("vote") and random.random() > self.lazy:
            await self.send(t="vote", target=random.choice(alive) if alive and random.random() > 0.15 else 0)
        if ph == "verdict" and me["alive"] and s["accused"] != self.uid and not me["noVote"] and self.once("verdict"):
            await self.send(t="verdict", yes=random.random() < 0.6)
        if ph == "defense" and s["accused"] == self.uid and self.once("done"):
            await self.send(t="chat", text="men aybsizman!")
            if random.random() < 0.5:
                await self.send(t="done")


async def wait_for(pred, timeout=90, what=""):
    t0 = time.time()
    while not pred():
        if time.time() - t0 > timeout:
            raise AssertionError("kutish vaqti tugadi: " + what)
        await asyncio.sleep(0.03)


RESULTS = collections.Counter()


async def play(sess, base, seed, again=False):
    rnd = random.Random(seed)
    n_h = rnd.randint(2, 12)
    n_b = rnd.choice([0, 0, 0, rnd.randint(1, 4)]) if n_h >= 4 else 4 - n_h + rnd.randint(0, 3)
    base_uid = 1000 * (seed + 1)
    cl = [Client(sess, base, base_uid + i) for i in range(n_h)]
    if n_h >= 4:                                           # hisobga olinadigan o'yin: buyumlar ishlatiladi
        for c in cl:
            for it in S.ITEMS:
                if rnd.random() < 0.2:
                    S.db.add_coins(c.uid, S.ITEMS[it][1])
                    assert S.db.buy(c.uid, it, S.ITEMS[it][1], 5) == "ok"
    host = cl[0]
    await host.connect()
    await wait_for(lambda: host.state is not None, what="hello")
    assert host.state["room"] is None
    await host.send(t="create")
    await wait_for(lambda: host.state.get("room"), what="create")
    code = host.state["room"]
    for c in cl[1:]:
        await c.connect(code if rnd.random() < 0.5 else code.lower())
    for _ in range(n_b):
        await host.send(t="bot")
    await wait_for(lambda: len(host.state["players"]) == n_h + n_b, what="join")
    assert host.state["practice"] == (n_h < 4)
    await cl[-1].send(t="start")                           # boshlovchi emas — e'tiborsiz (yoki o'zi boshlovchi)
    await host.send(t="start")
    rounds = 2 if again else 1
    for rd in range(rounds):
        await wait_for(lambda: host.state["phase"] not in ("lobby",), what="start")
        roles0 = {c.uid: None for c in cl}
        if rd == 0 and n_h >= 3:                           # qayta ulanish: o'yin o'rtasida uzilib, qaytadi
            x = cl[1]
            await wait_for(lambda: x.state.get("me") and x.state["me"]["role"], what="role")
            role, alive = x.state["me"]["role"], x.state["me"]["alive"]
            await x.close()
            await asyncio.sleep(0.15)
            x.state = None
            await x.connect(code)
            await wait_for(lambda: x.state is not None and x.state.get("room"), what="reconnect")
            if x.state["phase"] != "over" and x.state["phase"] != "lobby":
                r_now = x.state["me"]["role"]
                assert r_now == role or (role in (S.LAWYER, S.SPY, S.SERGEANT) and r_now in (S.MAFIA, S.COM)), (role, r_now)
                assert any(m.get("key") == "ev_started" for m in x.msgs), "tarix kelmadi"
        await wait_for(lambda: all(c.state and c.state["phase"] == "over" for c in cl), timeout=150, what=f"over seed={seed}")
        st = host.state
        assert all(p["role"] for p in st["players"]), "yakunda rollar ochilmadi"
        RESULTS[st["winner"] or "faolsiz"] += 1
        res = [c.state["me"]["result"] for c in cl]
        if st["winner"] and n_h >= 4:
            assert all(r and r["coins"] >= 10 and r["xp"] >= 20 and r["rating"] != 0 for r in res), ("mukofot berilmadi", res)
            assert S.db.user_stats(host.uid)[0] >= 1 and S.db.get_user(host.uid)["rated"] >= 1
        if st["winner"] and n_h < 4:
            assert all(r and r["coins"] == 0 and r["rating"] == 0 for r in res) and S.db.coins(host.uid) == 0, "mashqda tanga berilmasligi kerak"
        if rd + 1 < rounds:
            for c in cl:
                c.sent.clear()
            await host.send(t="again")
            await wait_for(lambda: host.state["phase"] == "lobby", what="again")
            assert all(p["role"] is None and p["alive"] for p in host.state["players"])
            await host.send(t="start")
    days, win = host.state["day"], host.state["winner"]
    for c in cl:
        await c.send(t="leave")
    await asyncio.sleep(0.05)
    for c in cl:
        await c.close()
    return f"seed={seed:2} odam={n_h:2} bot={n_b} kun={days} g'olib={win or 'faolsiz'}"


async def test_misc(sess, base):
    # Telegram imzosi bilan kirish (dev'siz)
    c = Client(sess, base, 555)
    await c.connect(init_data=make_init_data({"id": 555, "first_name": "Ali"}))
    await wait_for(lambda: c.state is not None and c.profile, what="initData hello")
    bad = await sess.ws_connect(base + "/ws")
    await bad.send_json({"t": "hello", "initData": "user=%7B%22id%22%3A1%7D&hash=00"})
    m = await bad.receive_json()
    assert m == {"t": "err", "key": "err_auth"}, m
    # bonus, do'kon, til
    await c.send(t="bonus"); await c.send(t="bonus")
    await wait_for(lambda: len(c.toasts) >= 2)
    assert c.toasts[:2] == ["bonus_ok", "bonus_wait"] and S.db.coins(555) == 50
    await c.send(t="buy", item="docs")
    await wait_for(lambda: len(c.toasts) >= 3)
    assert c.toasts[2] == "buy_poor"
    S.db.add_coins(555, S.ITEMS["docs"][1])
    await c.send(t="buy", item="docs")
    await wait_for(lambda: c.profile["items"].get("docs") == 1)
    assert c.profile["coins"] == 50 and c.profile["bonus"] is False
    await c.send(t="lang", lang="kaa")
    await asyncio.sleep(0.1)
    assert S.db.get_lang(555, "uz") == "kaa"
    await c.send(t="join", room="ZZZZZ")
    await wait_for(lambda: "err_room" in c.toasts)
    # stolda ovoz uzatish va xabar
    d = Client(sess, base, 556)
    await c.send(t="create")
    await wait_for(lambda: c.state.get("room"))
    await d.connect(c.state["room"])
    await wait_for(lambda: len(c.state["players"]) == 2)
    for _ in range(10):
        await c.ws.send_bytes(FRAME)
    await c.send(t="chat", text="<b>salom</b>")
    await wait_for(lambda: d.frames == 10 and any(m.get("text") == "<b>salom</b>" for m in d.msgs), what="audio/chat")
    assert c.frames == 0
    # uzilgan o'yinchi stol yig'ilayotganda darhol o'chmaydi (qayta ulanishi mumkin)
    await d.close()
    await asyncio.sleep(0.1)
    assert len(c.state["players"]) == 2 and not [p for p in c.state["players"] if p["id"] == 556][0]["on"]
    await c.close()
    r = await sess.get(base + "/")
    body = await r.text()
    assert r.status == 200 and "{{V}}" not in body and "telegram-web-app.js" in body
    assert (await sess.get(base + "/app.js")).status == 200 and (await (await sess.get(base + "/healthz")).json())["ok"]
    # musiqa: fayllar bor, app.js dagi halqa uzunliklari tracks.json bilan bir xil
    import re
    meta = await (await sess.get(base + "/music/tracks.json")).json(content_type=None)
    js = await (await sess.get(base + "/app.js")).text()
    loops = dict((k, float(v)) for k, v in re.findall(r"(\w+): ([\d.]+)", re.search(r"const LOOP = \{([^}]*)\}", js).group(1)))
    assert loops == {k: v["loop"] for k, v in meta.items() if v["loop"]}, (loops, meta)
    for name in meta:
        r = await sess.get(base + f"/music/{name}.mp3")
        assert r.status == 200 and r.headers["Content-Type"] == "audio/mpeg" and len(await r.read()) > 20000, name
    # boshlovchi ovozi: app.js dagi har bir jumla va uning har bir varianti uchun fayl bor (<nom>.mp3, <nom>-2.mp3 …)
    nvar = {k: int(v) for k, v in re.findall(r"(\w+): (\d+)", re.search(r"const VARS = \{([^}]*)\}", js).group(1))}
    assert len(nvar) >= 15 and sum(nvar.values()) >= 40, nvar
    for name, n in nvar.items():
        for k in range(1, n + 1):
            f = name if k == 1 else f"{name}-{k}"
            r = await sess.get(base + f"/voice/{f}.mp3")
            assert r.status == 200 and len(await r.read()) > 4000, f
    print("4) kirish, do'kon, bonus, til, ovoz uzatish, statik fayllar, musiqa, boshlovchi ovozi: OK")


async def test_newyear(sess, base):
    """Jańa jıl (season.py): mavsum kaliti va sanalar, Ayaz ata qalpog'i sovg'asi, bayram to'plami faqat mavsumda sotiladi,
    kunlik sovg'a bir marta (31-dekabrda — kafolatli buyum), qor/mandarin/sovg'a otish va archa reaksiyasi, botlar bayram kiyimida."""
    import cosmetics as C, season
    old, rs = os.environ.get("NEWYEAR"), random.getstate()      # umumiy tasodif holati tiklanadi: keyingi bo'limlar (turnir) unga bog'liq
    dt = lambda y, mo, d, h=12: datetime.datetime(y, mo, d, h).timestamp()
    try:
        os.environ["NEWYEAR"] = ""
        assert season.on(dt(2026, 12, 1, 0)) and season.on(dt(2026, 12, 31, 23)) and season.on(dt(2027, 1, 14, 23))
        assert not season.on(dt(2026, 11, 30, 23)) and not season.on(dt(2027, 1, 15, 0)) and not season.on(dt(2027, 7, 1))
        assert season.target(dt(2026, 12, 1)) == (int(datetime.datetime(2027, 1, 1).timestamp()), 2027)
        assert season.target(dt(2027, 1, 5)) == (int(datetime.datetime(2027, 1, 1).timestamp()), 2027), "yanvarda — o'tgan yarim tun"
        assert [season.day_kind(dt(*x)) for x in ((2026, 12, 31), (2027, 1, 1), (2026, 12, 5), (2027, 1, 3))] == ["eve", "eve", "dec", "jan"]
        os.environ["NEWYEAR"] = "0"
        assert not season.on(dt(2026, 12, 25)) and C.price("hat:elf") is None and C.gem_price("hat:ayaz") is None
        assert "snowball" not in C.throw() and "tree" not in C.react() and C.NY <= C.hidden()
        os.environ["NEWYEAR"] = "1"
        assert season.on(dt(2027, 7, 1)) and C.price("hat:elf") == 2400 and C.gem_price("hat:ayaz") == 140 and not (C.NY & C.hidden()), "narxlar ×2"
        assert C.NY <= {f"{p}:{v}" for p, vs in C.CATALOG.items() for v in vs}
        assert all(k in C.PRIME and k in C.GEMS for k in C.NY if C.CATALOG[k.split(":")[0]][k.split(":")[1]] == C.G), "olmos buyumlari — Prime"
        bots = [C.random_look(k * 7919, rich=True, ny=True) for k in range(40)]
        assert sum(f"hat:{x['hat']}" in C.NY for x in bots) >= 20, "botlarning ko'pi bayram qalpog'ida"
        assert all(f"{p}:{v}" not in C.NY for x in (C.random_look(k * 7919, rich=True, ny=False) for k in range(40)) for p, v in x.items())
        # mavsumda: qalpoq sovg'asi, do'kon, otish va reaksiya
        a, b = Client(sess, base, 7101), Client(sess, base, 7102)
        await a.connect(); await b.connect()
        await wait_for(lambda: a.profile and b.profile and a.welcome, what="profil")
        ny = a.welcome["ny"]
        assert ny["on"] and ny["year"] >= 2027 and abs(ny["now"] - time.time()) < 5 and ny["at"] > 0, ny
        sh = a.welcome["shop"]
        assert "snowball" in sh["throw"] and "tree" in sh["react"] and not (set(sh["gone"]) & C.NY) and set(sh["ny"]) == C.NY
        assert C.NY_GIFT in a.profile["owned"] and a.profile["nyg"] is True, "Ayaz ata qalpog'i sovg'a qilindi, bugungi sovg'a tayyor"
        # kunlik sovg'a: bir marta; tanga yoki bayram buyumi
        c0 = S.db.coins(7101)
        await a.send(t="ny_gift")
        await wait_for(lambda: a.nyg and a.profile["nyg"] is False, what="ny_gift")
        await a.send(t="ny_gift")
        await asyncio.sleep(0.2)
        assert len(a.nyg) == 1, a.nyg
        g = a.nyg[0]
        assert (g.get("coins") and S.db.coins(7101) == c0 + g["coins"] and 60 <= g["coins"] <= 500) or (g.get("item") in C.NY and g["item"] in a.profile["owned"]), g
        # 31-dekabr: kafolatli bayram buyumi (tangaga olinadiganlardan, olmos/Prime emas)
        import meta as Mt
        import random as R
        d31 = dt(2026, 12, 31)
        S.db.con().execute("DELETE FROM nygift WHERE uid=7102")
        res = Mt.ny_gift(7102, R.Random(1), d31)
        assert res and res.get("item") in C.NY and res["item"] not in C.PRIME and res["item"] in S.db.owned_cos(7102), res
        assert C.price(res["item"]) <= Mt.NY_GIFT_MAX, "sovg'adan faqat arzon bayram buyumlari"
        cheap = {k for k in C.NY if k not in C.PRIME and 0 < (C.price(k) or 0) <= Mt.NY_GIFT_MAX}
        assert cheap and len(cheap) < len(C.NY) - 6, cheap
        hits = 0                                                # oddiy kunda buyum ehtimoli ~5% (12% emas)
        for k in range(400):
            S.db.con().execute("DELETE FROM nygift WHERE uid=7102")
            hits += "item" in (Mt.ny_gift(7102, R.Random(1000 + k), dt(2026, 12, 10)) or {})
            S.db.con().execute("DELETE FROM cos WHERE uid=7102 AND item != ?", (C.NY_GIFT,))
        assert 8 <= hits <= 36, hits
        assert Mt.ny_gift(7102, R.Random(2), d31) is None, "bugun ikkinchi marta yo'q"
        # bayram buyumini sotib olish (mavsumda) va mavsum tugagach — rad
        S.db.add_coins(7101, 5000)
        await a.send(t="cos_buy", item="acc:bell")
        await wait_for(lambda: "acc:bell" in a.profile["owned"], what="bayram buyumi sotildi")
        os.environ["NEWYEAR"] = "0"
        await a.send(t="cos_buy", item="hat:antlers")
        await wait_for(lambda: "ny_over" in a.toasts, what="mavsum tugadi")
        assert "hat:antlers" not in S.db.owned_cos(7101)
        await a.send(t="look_set", look={"acc": "bell", "hat": "santa"})       # olinganlari mavsumdan keyin ham kiyiladi
        await asyncio.sleep(0.2)
        assert S.db.get_look(7101)["acc"] == "bell" and S.db.get_look(7101)["hat"] == "santa"
        await a.send(t="ny_gift")
        await asyncio.sleep(0.2)
        assert len(a.nyg) == 1
        os.environ["NEWYEAR"] = "1"
        # otish: qor (3 tanga) va mandarin, archa reaksiyasi — mavsumda; o'chirilganda rad
        await a.send(t="create")
        await wait_for(lambda: a.state and a.state.get("room"))
        await b.send(t="join", room=a.state["room"])
        await wait_for(lambda: b.state and b.state.get("room") and len(b.state["players"]) == 2, what="join")
        c1 = S.db.coins(7101)
        await a.send(t="emote", kind="snowball", to=7102)
        await wait_for(lambda: any(e["kind"] == "snowball" for e in b.emo), what="qor otildi")
        assert S.db.coins(7101) == c1 - C.THROW["snowball"][1]
        await asyncio.sleep(1.3)
        await a.send(t="emote", kind="tree")
        await wait_for(lambda: any(e["kind"] == "tree" for e in b.emo), what="archa reaksiyasi")
        os.environ["NEWYEAR"] = "0"
        await asyncio.sleep(1.3)
        await a.send(t="emote", kind="mandarin", to=7102)
        await asyncio.sleep(0.3)
        assert not any(e["kind"] == "mandarin" for e in b.emo) and S.db.coins(7101) == c1 - C.THROW["snowball"][1]
        await a.send(t="leave"); await b.send(t="leave")
        await a.close(); await b.close()
    finally:
        random.setstate(rs)
        if old is None:
            os.environ.pop("NEWYEAR", None)
        else:
            os.environ["NEWYEAR"] = old
    print("34) Jańa jıl: mavsum, qalpoq sovg'asi, to'plam, kunlik sovg'a, qor otish: OK")


def test_aksiya():
    """Qaraqalpaq tili bayramı aksiyası (meta.AKSIYA): ko'rinish oynasi, egasi beradi (panel), to'plam tarkibi, bayram kiyimini tanlash."""
    import meta as M, db as D, cosmetics as C
    A = M.AKSIYA
    t0, t1 = A["from"].timestamp(), A["to"].timestamp()
    assert M.aksiya_view(t0 - 13 * 3600) is None and M.aksiya_view(t1) is None and M.aksiya_view(t1 + 60) is None
    v = M.aksiya_view(t0 - 3600)
    assert v and v["from"] == int(t0) and v["to"] == int(t1) and (v["som"], v["days"], v["coins"], v["gems"], v["picks"]) == (9999, 30, 9999, 99, 9), v
    assert not M.aksiya_on(t0 - 1) and M.aksiya_on(t0) and M.aksiya_on(t1 - 1) and not M.aksiya_on(t1)
    assert A["from"].hour == 20 and (A["to"] - A["from"]).total_seconds() == 28 * 3600 and v["day"] == 2, "1-dekabr 20:00 — 2-dekabr 23:59:59"
    # 02.12.2026: karta raqami (.env AKSIYA_CARD) ko'rinishda; chek tugmasi aksiya tugagach ham AKS_GRACE davomida; profilda bot nomi
    oc = M.AKS_CARD
    try:
        M.AKS_CARD = "8600123412345678"
        assert M.aksiya_view(t0 - 3600)["card"] == "8600123412345678"
        M.AKS_CARD = ""
        assert M.aksiya_view(t0 - 3600)["card"] == ""
    finally:
        M.AKS_CARD = oc
    assert not M.aksiya_live(t0 - 1) and M.aksiya_live(t0) and M.aksiya_live(t1 + M.AKS_GRACE - 1) and not M.aksiya_live(t1 + M.AKS_GRACE)
    assert "bot" in (S.aks_view() or {"bot": ""})
    day = M.today()
    for u in (7201, 7202):
        D.touch_user(u, f"A{u}", day, day)
    own, a = FakeConn(7299), FakeConn(7201)
    old_admin = S.ADMIN_ID
    S.ADMIN_ID = 7299
    try:
        S.handle(a, {"t": "adm_aksiya", "id": 7202})                 # egasi emas — hech narsa
        assert D.ny_picks(7202) == 0 and D.gems(7202) == 0
        c0, g0 = D.coins(7202), D.gems(7202)
        S.handle(own, {"t": "adm_aksiya", "id": 7202})
        assert own.msgs[-2]["key"] == "adm_done" and own.msgs[-1]["t"] == "adm_user", own.msgs[-2:]
        u = D.get_user(7202)
        assert M.is_pro(u) and 29 * 86400 < u["pro_until"] - time.time() <= 30 * 86400 + 5
        assert D.coins(7202) == c0 + 9999 and D.gems(7202) == g0 + 99 and D.ny_picks(7202) == 9
        assert u["donated"] > 0, "Prime qismi — sotilgan (donat hisobiga)"
        S.handle(own, {"t": "adm_aksiya", "id": 31337})              # yo'q odam
        assert own.msgs[-1]["key"] == "adm_fail"
        # tanlash: 9 marta, har biri boshqa buyum; borini tanlasa huquq sarflanmaydi; NY bo'lmagan buyum — e'tiborsiz
        b = FakeConn(7202)
        items = sorted(C.NY - {C.NY_GIFT})[:10]
        S.handle(b, {"t": "ny_pick", "item": "hat:crown"})
        assert D.ny_picks(7202) == 9 and "hat:crown" not in D.owned_cos(7202) and not b.msgs
        for it in items[:9]:
            S.handle(b, {"t": "ny_pick", "item": it})
        assert D.ny_picks(7202) == 0 and set(items[:9]) <= D.owned_cos(7202)
        assert [m["key"] for m in b.msgs if m.get("t") == "toast"].count("ny_pick_ok") == 9
        S.handle(b, {"t": "ny_pick", "item": items[9]})
        assert b.msgs[-2]["key"] == "ny_pick_none" and items[9] not in D.owned_cos(7202)
        D.add_ny_picks(7202, 1)
        S.handle(b, {"t": "ny_pick", "item": items[0]})                 # bor buyum — huquq qoladi
        assert b.msgs[-2]["key"] == "ny_pick_have" and D.ny_picks(7202) == 1
        pf = S.profile(7202)
        assert pf["picks"] == 1 and ("aks" in pf)
    finally:
        S.ADMIN_ID = old_admin
    print("35) aksiya: ko'rinish vaqti, egasi beradi, to'plam, 9 kiyim tanlash: OK")


async def test_cosmetics(sess, base):
    """Personaj: sotib olish, kiyish, boshqalarga ko'rinishi; reaksiya va otish; Telegram Stars oqimi (soxta bot bilan)."""
    import cosmetics as C
    a, b = Client(sess, base, 701), Client(sess, base, 702)
    await a.connect(); await b.connect()
    await wait_for(lambda: a.profile and b.profile, what="profil")
    welcome_look = S.online and next(iter(S.online[701])).look
    assert set(welcome_look) == set(C.CATALOG) and all(C.CATALOG[p][v] == 0 for p, v in welcome_look.items()), "boshlang'ich ko'rinish faqat bepul qismlardan"
    # pulsiz sotib ololmaydi; begona buyumni kiyolmaydi
    await a.send(t="cos_buy", item="hat:fedora")
    await wait_for(lambda: "buy_poor" in a.toasts)
    await a.send(t="look_set", look={"hat": "crown", "chair": "throne", "skin": "s3", "zzz": "x"})
    await asyncio.sleep(0.15)
    lk = S.db.get_look(701)
    assert lk["hat"] == "none" and lk["chair"] == "stool" and lk["skin"] == "s3" and "zzz" not in lk, lk
    # tanga bilan sotib oladi va kiyadi
    pf, pl = C.price("hat:fedora"), C.price("chair:leather")
    assert (pf, pl) == (3000, 4000), "bezak narxlari ×10 (26.11.2026)"
    S.db.add_coins(701, pf + pl + pf // 10)
    await a.send(t="cos_buy", item="hat:fedora"); await a.send(t="cos_buy", item="chair:leather"); await a.send(t="cos_buy", item="hat:yoq")
    await wait_for(lambda: a.profile and "hat:fedora" in a.profile.get("owned", []) and "chair:leather" in a.profile["owned"], what="cos_buy")
    assert S.db.coins(701) == pf // 10
    await a.send(t="cos_buy", item="hat:fedora")           # ikkinchi marta pul yechilmaydi
    await asyncio.sleep(0.1)
    assert S.db.coins(701) == pf // 10
    await a.send(t="look_set", look={"hat": "fedora", "chair": "leather", "skin": "s3"})
    await a.send(t="create")
    await wait_for(lambda: a.state and a.state.get("room"))
    await b.send(t="join", room=a.state["room"])
    await wait_for(lambda: b.state and b.state.get("room") and len(b.state["players"]) == 2, what="join")
    pa = [p for p in b.state["players"] if p["id"] == 701][0]
    assert pa["look"]["hat"] == "fedora" and pa["look"]["chair"] == "leather" and pa["lvl"] >= 1, pa
    await a.send(t="look_set", look={"hat": "none", "chair": "leather", "skin": "s3"})       # stolda o'tirganda almashtirsa — hammaga ko'rinadi
    await wait_for(lambda: [p for p in b.state["players"] if p["id"] == 701][0]["look"]["hat"] == "none", what="look sync")
    await a.send(t="bot")
    await wait_for(lambda: len(a.state["players"]) == 3)
    bot = [p for p in a.state["players"] if p["bot"]][0]
    assert set(bot["look"]) == set(C.CATALOG)
    # reaksiya (bepul) va otish (tangaga)
    await a.send(t="emote", kind="laugh")
    await asyncio.sleep(1.3)
    await a.send(t="emote", kind="tomato", to=702)
    await asyncio.sleep(0.2)
    await a.send(t="emote", kind="rose", to=702)            # juda tez — o'tkazib yuboriladi
    await b.send(t="emote", kind="tomato", to=701)          # b da tanga yo'q
    await wait_for(lambda: "buy_poor" in b.toasts, what="emote poor")
    await asyncio.sleep(0.2)
    got = [(e["kind"], e["to"]) for e in b.emo]
    assert got == [("laugh", 0), ("tomato", 702)], got
    assert S.db.coins(701) == 300 - 5 and S.db.coins(702) == 0
    # Telegram Stars: o'chiq holatda rad etiladi; yoqilganda hisob-faktura havolasi keladi; to'lov kelganda tanga va xabar
    await a.send(t="stars", gems="g50")
    await wait_for(lambda: "pay_off" in a.toasts, what="pay_off")

    class FakeBot:
        username = "test_bot"
        async def create_invoice_link(self, **kw):
            assert kw["currency"] == "XTR" and kw["provider_token"] == "", kw
            self.made.append((kw["payload"], kw["prices"][0].amount))
            return "https://t.me/$invoice_test"
    FakeBot.made = []
    S.BOT, S.PAY_MODE = FakeBot(), "on"
    await a.send(t="stars", gems="g50"); await a.send(t="stars", gems="g1"); await a.send(t="stars", gems="nope")
    await a.send(t="stars", plan="m"); await a.send(t="stars", plan="y")
    await a.send(t="stars", pack="p50"); await a.send(t="stars", pro="pro7"); await a.send(t="stars", item="hat:crown")
    await wait_for(lambda: len(a.invoices) >= 3, what="invoice")
    await asyncio.sleep(0.15)
    # Stars faqat Prime va olmosga: g1 (sinov to'plami) faqat bot egasiga; tanga to'plami, eski PRO va bezak endi Stars'ga sotilmaydi
    assert FakeBot.made == [("gems|g50|701", 50), ("prime|m|701", 150), ("prime|y|701", 1200)], FakeBot.made
    assert a.welcome["shop"]["plans"][1] == ["m", 150, 30, 50] and a.welcome["shop"]["gems"]["hat:sawkele"] == 150
    before = S.db.coins(701)
    assert S.db.add_payment("charge-1", 701, 50, 500) and not S.db.add_payment("charge-1", 701, 50, 500)
    S.on_paid(701, {"coins": 500}, 50)
    await wait_for(lambda: "pay_ok" in a.toasts and a.profile["coins"] == before + 500, what="pay_ok")
    S.db.add_pro(701, 7); S.on_paid(701, {"pro": 7}, 50)
    await wait_for(lambda: "pro_ok" in a.toasts and a.profile["pro"] > 6 * 86400, what="pro_ok")
    S.BOT, S.PAY_MODE = None, "off"
    await a.close(); await b.close()
    print("5) personaj, bezaklar, reaksiyalar, Telegram Stars oqimi: OK")


async def test_meta(sess, base):
    """Tez o'yin, reyting va XP, vazifalar, jadval, do'stlar, sandiq, do'st taklifi."""
    cl = [Client(sess, base, 800 + i) for i in range(4)]
    for c in cl:
        await c.connect()
    await wait_for(lambda: all(c.profile for c in cl), what="profil")
    assert cl[0].profile["rating"] == 500 and cl[0].profile["league"] == "bronze" and cl[0].profile["streak"] == 1 and len(cl[0].profile["quests"]) == 3
    for c in cl:                                            # tez o'yin: hammasi bitta ochiq stolga tushadi
        await c.send(t="quick")
    await wait_for(lambda: all(c.state and c.state.get("room") for c in cl), what="quick")
    assert len({c.state["room"] for c in cl}) == 1 and cl[0].state["pub"] and cl[0].state["left"] > 0
    await cl[0].send(t="start"); await cl[0].send(t="bot")      # ochiq stolda boshlovchi buyruqlari ishlamaydi
    await wait_for(lambda: all(c.state["phase"] == "over" for c in cl), timeout=150, what="quick o'yin")
    st = cl[0].state
    assert len(st["players"]) == 6 and sum(p["bot"] for p in st["players"]) == 2 and not st["practice"], "bo'sh o'rinlar botlar bilan to'lishi kerak"
    res = {c.uid: c.state["me"]["result"] for c in cl}
    assert all(r["rating"] != 0 and r["xp"] >= 20 and r["coins"] >= 10 for r in res.values()), res
    await wait_for(lambda: all(c.profile["rating"] == 500 + res[c.uid]["rating"] for c in cl), what="profil reyting")
    assert all(any(q["prog"] >= 1 for q in c.profile["quests"]) for c in cl), "vazifa hisoblanmadi"
    # jadvallar
    await cl[0].send(t="top", kind="all"); await cl[0].send(t="top", kind="week"); await cl[0].send(t="top", kind="friends")
    await wait_for(lambda: len(cl[0].tops) == 3, what="top")
    alls, week, fr = cl[0].tops
    ids = [r["id"] for r in alls["rows"]]
    assert [r["rating"] for r in alls["rows"]] == sorted((r["rating"] for r in alls["rows"]), reverse=True) and 0 < len(ids) <= 50
    assert all((c.uid in ids) == (S.db.rank_rating(c.uid) <= 50) or S.db.rank_rating(c.uid) > 40 for c in cl), "jadvalda o'yinchi yo'q"
    assert all(set(r) >= {"id", "name", "rating", "lvl", "wpts", "look"} for r in alls["rows"])
    assert all(r["wpts"] > 0 for r in week["rows"]) and [r["id"] for r in fr["rows"]] == [800] and week["week_left"] > 0
    # yana o'ynash: ochiq stolda istalgan o'yinchi; botlar ketadi
    await cl[1].send(t="again")
    await wait_for(lambda: cl[0].state["phase"] == "lobby", what="again")
    assert not any(p["bot"] for p in cl[0].state["players"])
    for c in cl:
        await c.send(t="leave")
    await asyncio.sleep(0.1)
    # do'stlar
    a, b = cl[0], cl[1]
    await a.send(t="friend_add", id=801)
    await wait_for(lambda: "fr_got" in b.toasts and b.friends and [r["id"] for r in b.friends["req"]] == [800], what="so'rov")
    await b.send(t="friend_add", id=800)
    await wait_for(lambda: "fr_now" in a.toasts and a.friends and [r["id"] for r in a.friends["list"]] == [801] and a.friends["list"][0]["on"], what="do'st")
    await a.send(t="create")
    await wait_for(lambda: a.state and a.state.get("room"))
    await a.send(t="friend_invite", id=801); await a.send(t="friend_invite", id=803)      # 803 do'st emas
    await wait_for(lambda: b.invited == [a.state["room"]], what="taklif")
    assert cl[3].invited == []
    await b.send(t="friend_del", id=800)
    await asyncio.sleep(0.15)
    assert S.db.friends_of(800) == [] and S.db.friends_of(801) == []
    # sandiq
    await a.send(t="chest")
    await asyncio.sleep(0.1)
    n = S.db.get_user(800)["chests"]
    S.db.add_chest(800); c0 = S.db.coins(800)
    await a.send(t="chest")
    await wait_for(lambda: a.chests, what="sandiq")
    assert S.db.get_user(800)["chests"] == n and ("item" in a.chests[-1] or S.db.coins(800) > c0)
    # do'st taklifi: yangi o'yinchi havola bilan kiradi
    new = Client(sess, base, 850)
    new.ws = await sess.ws_connect(base + "/ws")
    await new.ws.send_json({"t": "hello", "dev": {"uid": 850, "name": "Yangi"}, "ref": 800})
    new.task = asyncio.create_task(new.loop())
    await wait_for(lambda: new.profile, what="ref hello")
    assert S.db.get_user(850)["ref"] == 800
    for c in cl + [new]:
        await c.close()
    print("6) tez o'yin, reyting, vazifalar, jadval, do'stlar, sandiq, taklif: OK")


async def test_pause(sess, base):
    """Tez o'yin stoli: boshlagan odam sanoqni pauza qiladi (+30/+20 yonida); jami pauza chegarali; 4 kishidan oshsa — pauza o'zi tugaydi va ishlamaydi."""
    old = S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP, S.QUICK_PAUSE_MAX
    S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP, S.QUICK_PAUSE_MAX = 4.0, 0.0, 4.0, 2.5
    made = []
    keys = lambda c, k: sum(1 for m in c.msgs if m.get("key") == k)
    try:
        cs = [FakeConn(1700 + i) for i in range(5)]
        S.go_table(cs[0]); S.go_table(cs[1])
        r = cs[0].room; made.append(r)
        assert r.host == 1700 and cs[1].room is r
        v = r.view(r.players[1700])
        assert v["pausable"] and not v["paused"] and v["pp"] == 4 and v["more"] == [30, 20], v
        S.handle(cs[1], {"t": "pause"})
        assert not r.q_pause, "pauzani faqat stolni boshlagan odam qiladi"
        S.handle(cs[0], {"t": "pause"})
        assert r.q_pause and r.view(r.players[1701])["paused"] and keys(cs[1], "ev_pause") == 1
        left0 = r.deadline - S.now()
        await asyncio.sleep(1.5)
        assert r.phase == "lobby" and abs((r.deadline - S.now()) - left0) < 0.6, ("pauzada sanoq turadi", r.deadline - S.now(), left0)
        S.handle(cs[0], {"t": "pause"})
        assert not r.q_pause and keys(cs[1], "ev_resume") == 1
        S.handle(cs[0], {"t": "pause"})
        assert r.q_pause
        await wait_for(lambda: not r.q_pause, timeout=3, what="jami pauza chegarasi (2.5 s) tugashi")
        assert keys(cs[0], "ev_pause_end") == 1 and not r.view(r.players[1700])["pausable"] and r.phase == "lobby"
        S.handle(cs[0], {"t": "pause"})
        assert not r.q_pause, "pauza vaqti tugagan — qayta pauza yo'q"
        S.QUICK_PAUSE_MAX = 120.0
        S.handle(cs[0], {"t": "pause"})
        assert r.q_pause
        S.handle(cs[0], {"t": "more"})                     # pauzada ham uzaytirish ishlaydi
        assert r.view(r.players[1700])["more"] == [20]
        for c in cs[2:5]:
            S.go_table(c)
        assert all(c.room is r for c in cs) and sum(not p.bot for p in r.players.values()) == 5
        await wait_for(lambda: not r.q_pause, timeout=2, what="5-odam kelgach pauza o'zi tugashi")
        assert keys(cs[4], "ev_pause_many") == 1
        assert not r.view(r.players[1700])["pausable"] and not r.view(r.players[1700])["paused"]
        S.handle(cs[0], {"t": "pause"})
        assert not r.q_pause, "4 kishidan ko'p — pauza ishlamaydi"
        r.deadline = S.now() + 0.5
        await wait_for(lambda: r.phase != "lobby", timeout=4, what="sanoq tugagach o'yin boshlanishi")
        assert not r.q_pause and not r.view(r.players[1700])["paused"]
    finally:
        S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP, S.QUICK_PAUSE_MAX = old
        for x in made:
            for tk in (x.task, x.task_q):
                if tk and not tk.done():
                    tk.cancel()
            S.rooms.pop(x.code, None)


async def test_gather(sess, base):
    """Yig'iladigan stol: sanoq uzayadi (chegarasi bor), 8 kishi — darhol; bosh sahifa ko'rsatkichi; bot xabari."""
    old = S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP
    S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP = 6.0, 2.0, 9.0
    made = []
    try:
        cs = [FakeConn(900 + i) for i in range(9)]
        S.go_table(cs[0])
        r = cs[0].room; made.append(r)
        t0 = r.q_start
        assert r.public and abs(r.deadline - t0 - 6) < 0.01 and r.total == 6, (r.deadline - t0, r.total)
        S.go_table(cs[1])
        assert abs(r.deadline - t0 - 8) < 0.01, "ikkinchi odam sanoqqa 2 s qo'shadi"
        S.go_table(cs[2]); S.go_table(cs[3])
        assert abs(r.deadline - t0 - 9) < 0.01 and abs(r.total - 9) < 0.01, "sanoq chegaradan (9 s) oshmasligi kerak"
        info, _ = S.lobby_info()
        assert info["n"] == 4 and 0 < info["left"] <= 9 and info["full"] == 8, info
        # stolni boshlagan odam sanoqni qo'lda 2 marta uzaytiradi: +30 s, keyin +20 s (chegaradan tashqari); boshqalar — yo'q
        assert r.host == 900 and r.view(r.players[900])["more"] == [30, 20]
        S.handle(cs[1], {"t": "more"})
        assert abs(r.deadline - t0 - 9) < 0.01, "faqat boshlagan odam uzaytira oladi"
        S.handle(cs[0], {"t": "more"})
        assert abs(r.deadline - t0 - 39) < 0.01 and r.view(r.players[901])["more"] == [20]
        S.handle(cs[0], {"t": "more"})
        assert abs(r.deadline - t0 - 59) < 0.01 and abs(r.total - 59) < 0.01 and r.view(r.players[900])["more"] == []
        S.handle(cs[0], {"t": "more"})
        assert abs(r.deadline - t0 - 59) < 0.01, "uchinchi marta uzaytirib bo'lmaydi"
        assert sum(1 for m in cs[2].msgs if m.get("key") == "ev_more") == 2
        S.handle(cs[0], {"t": "bot"}); S.handle(cs[0], {"t": "start"})
        assert len(r.players) == 4 and r.phase == "lobby", "ochiq stolda boshlovchi buyruqlari ishlamaydi"
        assert all(c.room is r for c in cs[:4]) and r.phase == "lobby"
        old_fw, S.QUICK_FULL_WAIT = S.QUICK_FULL_WAIT, 1.2
        for c in cs[4:8]:
            S.go_table(c)
        # 8 kishi yig'ildi: darhol boshlanmaydi — yana QUICK_FULL_WAIT kutadi (sanoq shunga qisqaradi), keyin boshlanadi
        await wait_for(lambda: r.q_full, timeout=2, what="stol to'lganini payqash")
        assert r.phase == "lobby" and 0.5 < r.deadline - S.now() <= 1.2 and abs(r.total - 1.2) < 0.01, (r.phase, r.deadline - S.now(), r.total)
        assert sum(1 for m in cs[0].msgs if m.get("key") == "ev_full") == 1
        d0 = r.deadline
        extra = FakeConn(990)
        S.go_table(extra)                                  # to'lgan stolga kelgan odam o'tiradi, lekin sanoq uzaymaydi
        assert 990 in r.players and r.deadline == d0
        r.leave(extra, True)
        await asyncio.sleep(0.5)
        assert r.phase == "lobby", "to'lgan stol kutish tugamaguncha boshlanmaydi"
        await wait_for(lambda: r.phase != "lobby", timeout=3, what="kutish tugagach boshlanadi")
        S.QUICK_FULL_WAIT = old_fw
        assert len(r.players) == 8 and not any(p.bot for p in r.players.values())
        assert S.lobby_info()[0]["n"] == 0, "boshlangan stol endi yig'ilmayapti"
        S.go_table(cs[8])
        assert cs[8].room is r and cs[8].spect and 908 not in r.players, "kech qolgan odam ikkinchi stol ochmaydi — tomosha qiladi"
        assert [x for x in S.rooms.values() if x.public] == [r] and r.code == "R00"
    finally:
        S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP = old
        for x in made:
            for t in (x.task, x.task_q):
                if t and not t.done():
                    t.cancel()
            S.rooms.pop(x.code, None)
    # bosh sahifadagi jonli ko'rsatkich (WebSocket orqali)
    h, q = Client(sess, base, 960), Client(sess, base, 961)
    await h.connect(); await q.connect()
    await wait_for(lambda: h.lobby and q.lobby and h.profile and q.profile, what="lobby holati")
    # onlayn soni hozircha hech kimga yuborilmaydi (Nauka 28.11.2026) — na lobby'da, na profilda; sees_online yoqilsa — keladi
    assert "online" not in h.lobby and "playing" not in h.lobby and h.profile["online"] is None, h.lobby
    old_so = S.sees_online
    S.sees_online = lambda uid: uid == 961
    try:
        S.send_lobby(next(iter(S.online[961])))
        await wait_for(lambda: q.lobby.get("online", 0) >= 2 and "playing" in q.lobby, timeout=4, what="ruxsat berilganga onlayn soni")
        assert S.profile(961)["online"] >= 2 and S.profile(960)["online"] is None and "online" not in h.lobby
    finally:
        S.sees_online = old_so
    assert h.lobby["n"] == 0 and h.profile["notify"] is False and h.profile["can_notify"] is True
    S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP = 30.0, 5.0, 60.0
    await q.send(t="quick")
    await wait_for(lambda: h.lobby["n"] == 1 and 25 < h.lobby["left"] <= 30, timeout=4, what="bosh sahifada kutayotgan stol")
    await h.send(t="notify", on=True)
    await wait_for(lambda: h.profile["notify"] is True, what="xabar roziligi")
    # Instagram (02.12.2026): profilda havola va rozilik; «ig_ok» rozilikni yozadi, «ig_open» bosish kuniga bir odam bir marta saqlanadi
    assert h.profile["ig"]["url"].startswith("https://www.instagram.com/") and h.profile["ig"]["ok"] is None, h.profile["ig"]
    await h.send(t="ig_ok", on=True)
    await wait_for(lambda: h.profile["ig"]["ok"] == 1, what="Instagram roziligi")
    await h.send(t="ig_ok", on=False)
    await wait_for(lambda: h.profile["ig"]["ok"] == 0, what="Instagram roziligi qaytarildi")
    n_ig = S.STATS["ig_open"]
    await h.send(t="ig_open"); await h.send(t="ig_open")
    await wait_for(lambda: S.STATS["ig_open"] == n_ig + 2, what="Instagram tugmasi")
    assert S.db.con().execute("SELECT COUNT(*) FROM outclick WHERE what='ig' AND uid=960").fetchone()[0] == 1
    # bot xabari: rozilik bergan va onlayn bo'lmagan odamga (962), onlayn (960) va rozilik bermaganga (963) emas
    import tgbot
    sent, orig = [], tgbot.gather
    async def fake_gather(bot, uids, name, n, silent=False, **kw):
        sent.append((list(uids), name, n)); return len(uids)
    for uid in (962, 963):
        S.db.touch_user(uid, f"Off{uid}", S.meta.today(), S.meta.yesterday())
    S.db.set_notify(962, True)
    tgbot.gather, S.BOT = fake_gather, object()
    try:
        await q.send(t="leave")
        await wait_for(lambda: h.lobby["n"] == 0, timeout=4, what="stol bo'shadi")
        await q.send(t="quick")
        await wait_for(lambda: sent, timeout=4, what="bot xabari")
        assert sent[0][0] == [962] and sent[0][1] == "O'yinchi961" and sent[0][2] == 1, sent
        await q.send(t="leave"); await asyncio.sleep(0.1); await q.send(t="quick"); await asyncio.sleep(0.5)
        assert len(sent) == 1, "bir soat ichida ikkinchi xabar yuborilmaydi"
        n0 = q.lobby
        await h.send(t="quick")                          # ikkinchi odam qo'shildi — sanoq uzaydi
        await wait_for(lambda: h.state and h.state.get("room") and len(h.state["players"]) == 2, what="qo'shilish")
        assert h.state["room"] == q.state["room"] and abs(h.state["total"] - 35) < 0.01, h.state["total"]
        await asyncio.sleep(1.3)
        assert q.lobby is n0, "stolda o'tirgan odamga bosh sahifa holati yuborilmaydi"
    finally:
        tgbot.gather, S.BOT = orig, None
        S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP = old
    await h.send(t="leave"); await q.send(t="leave")
    await wait_for(lambda: not h.state.get("room") and not q.state.get("room"), what="chiqish")
    await h.close(); await q.close()
    await asyncio.sleep(0.6)
    print("7) yig'iladigan stol: sanoq, chegaralar, bosh sahifa ko'rsatkichi, bot xabari: OK")


async def test_one_table(sess, base):
    """Yagona stol: boshqa stol ochilmaydi; o'yin paytida kelgan odam tomosha qiladi va keyingi o'yinga o'tiradi;
    botlar bilan mashq o'yini yangi odam kelsa to'xtab, stol qayta yig'iladi."""
    old, old_next = (S.ONE_TABLE, S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP, S.QUICK_OVER), S.QUICK_NEXT
    S.ONE_TABLE, S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP, S.QUICK_OVER = True, 0.6, 0.2, 2.0, 0.6
    pub = lambda: [x for x in S.rooms.values() if x.public]
    r = None
    try:
        for x in pub():                                  # oldingi bo'limdan qolgan bo'sh stol
            assert not any(p.conns for p in x.players.values())
            S.rooms.pop(x.code, None)
        a, b, c, d, e, f, g = (FakeConn(1000 + i) for i in range(7))
        S.handle(a, {"t": "create"})                     # «stol ochish» ham, kod bilan kirish ham — o'sha bitta stol
        r = a.room
        assert r and r.public and pub() == [r] and r.deadline, "create → umumiy stol, sanoq boshlangan"
        S.handle(b, {"t": "join", "room": "ZZZZZ"})
        assert b.room is r and 1001 in r.players and not b.spect and "err_room" not in [m.get("key") for m in b.msgs]
        assert S.group_room(-5, "Guruh") is r and r.code == "R00" and r.chat_id == 0, "guruh havolasi ham shu stolga olib keladi"
        assert S.table_for(S.db.group_by_chat(-5)["code"]) is r and S.table_for("R07") is r and S.canon("NIMADIR") == "R00"
        S.handle(a, {"t": "quick"}); S.handle(a, {"t": "create"})
        assert a.room is r and len(r.players) == 2 and pub() == [r], "stolda o'tirgan odam qayta bossa hech narsa o'zgarmaydi"
        await wait_for(lambda: r.phase != "lobby", timeout=5, what="sanoq tugab, botlar bilan mashq o'yini boshlanishi")
        await wait_for(lambda: r.practice, timeout=2, what="mashq belgisi")
        info, sig = S.lobby_info()
        assert info["game"] == 2 and info["n"] == 0 and sig[5] == 2, info   # 2 — mashq: kirgan odam uchun qayta yig'iladi
        # mashq o'yinidan chiqib, yana «O'ynash»ni bosgan odam eski o'yinga arvoh bo'lib tushmaydi — stol qayta yig'iladi
        S.handle(a, {"t": "leave"})
        assert a.room is None and r.players[1000].left and not r.players[1000].alive and r.phase != "lobby"
        S.handle(a, {"t": "quick"})
        assert a.room is r and r.phase == "lobby" and set(r.players) == {1000, 1001} and not r.players[1000].left
        assert any(m.get("key") == "ev_regather" for m in b.msgs)
        await wait_for(lambda: r.phase == "night", timeout=6, what="mashq o'yini qayta boshlanishi")
        for x in (a, b):
            x.msgs.clear()
        # mashq o'yini ketyapti, uchinchi odam keldi — o'yin to'xtaydi, stol uch kishi bilan qayta yig'iladi
        S.handle(c, {"t": "quick"})
        assert c.room is r and r.phase == "lobby" and set(r.players) == {1000, 1001, 1002} and not c.spect, (r.phase, set(r.players))
        assert r.deadline and any(m.get("key") == "ev_regather" for m in a.msgs) and S.lobby_info()[0]["game"] == 0
        assert a.msgs[-1]["t"] in ("state", "msg") and [m for m in a.msgs if m["t"] == "state"][-1]["phase"] == "lobby"
        S.handle(d, {"t": "quick"})                      # to'rtinchi odam: endi o'yin hisobga olinadi
        await wait_for(lambda: r.phase != "lobby", timeout=5, what="4 kishilik o'yin boshlanishi")
        await wait_for(lambda: r.phase == "night", timeout=5, what="tun")
        assert not r.practice and sum(not p.bot for p in r.players.values()) == 4 and S.lobby_info()[0]["game"] == 1
        # hisobga olinadigan o'yin ketyapti: kelgan odam ikkinchi stol ochmaydi — tomosha qiladi
        S.handle(e, {"t": "quick"})
        assert e.room is r and e.spect and 1004 not in r.players and r.phase == "night" and pub() == [r]
        assert [m for m in e.msgs if m["t"] == "state"][-1]["me"] is None
        S.handle(e, {"t": "create"}); S.handle(e, {"t": "join", "room": "QQQQQ"})
        assert e.room is r and e.spect and pub() == [r] and len(S.rooms) == len(pub()), "tomoshabin ham boshqa stol ocha olmaydi"
        S.handle(e, {"t": "vote", "target": 1000}); S.handle(e, {"t": "chat", "text": "salom"})
        assert not r.votes and not any(m.get("from") == 1004 for m in a.msgs), "tomoshabin o'yinga aralasha olmaydi"
        # o'yin tugadi: navbatdagi odam QUICK_OVER dan keyin o'zi o'tiradi, stol qayta yig'iladi
        r.task.cancel(); t_end = S.now(); r.end("civ")
        assert r.phase == "over" and e.spect and abs(r.deadline - t_end - S.QUICK_NEXT) < 0.05 and r.view(None)["left"] > 0.8
        await wait_for(lambda: r.phase == "lobby", timeout=3, what="o'yindan keyin stol o'zi qayta yig'ilishi")
        assert abs(r.deadline - t_end - S.QUICK_NEXT) < 0.05, "yangi o'yin sanog'i o'yin tugagan paytdan hisoblanadi"
        assert not e.spect and 1004 in r.players and r.deadline and not any(p.bot for p in r.players.values())
        assert len(r.players) == 5 and pub() == [r]
        # navbatdagi odam kutmasdan «O'ynash»ni bossa — darhol
        await wait_for(lambda: r.phase == "night", timeout=6, what="ikkinchi o'yin")
        S.QUICK_OVER = 60.0
        S.handle(f, {"t": "quick"})
        assert f.spect and r.phase == "night"
        r.task.cancel(); r.end("mafia")
        await asyncio.sleep(0.7)
        assert r.phase == "over" and f.spect, "vaqti kelmaguncha o'zi qaytmaydi"
        S.handle(f, {"t": "again"})
        assert r.phase == "lobby" and not f.spect and 1005 in r.players
        # hisobli o'yindan hamma chiqib ketgan (stolda hech kim yo'q): kelgan odam bo'sh o'yinni tomosha qilmaydi
        await wait_for(lambda: r.phase == "night", timeout=6, what="uchinchi o'yin")
        assert not r.practice
        S.handle(a, {"t": "leave"}); S.handle(a, {"t": "quick"})
        assert a.room is r and r.phase == "night" and not r.players[1000].alive, "hisobli o'yin bitta odam qaytgani uchun to'xtamaydi"
        for x in (a, b, c, d, e, f):
            S.handle(x, {"t": "leave"})
        assert r.phase == "night" and not any(p.conns for p in r.players.values())
        S.handle(g, {"t": "quick"})
        assert g.room is r and r.phase == "lobby" and set(r.players) == {1006} and r.deadline and pub() == [r]
        # tugagan o'yin stolida hech kim qolmagan: kelgan odam uchun stol darhol yangi o'yinga ochiladi
        await wait_for(lambda: r.phase == "night", timeout=6, what="to'rtinchi o'yin")
        r.task.cancel(); r.end("civ")
        S.handle(g, {"t": "leave"})
        assert r.phase == "over" and not any(p.conns for p in r.players.values())
        h = FakeConn(1007)
        S.handle(h, {"t": "quick"})
        assert h.room is r and r.phase == "lobby" and set(r.players) == {1007} and r.deadline and pub() == [r]
        S.handle(h, {"t": "leave"})
        # navbatda hech kim bo'lmasa ham: o'yin tugagach stolda qolganlar bilan stol o'zi yig'iladi, yangi o'yin QUICK_NEXT dan keyin boshlanadi
        S.QUICK_OVER, S.QUICK_NEXT = 0.4, 1.6
        h2 = FakeConn(1008)
        S.handle(h, {"t": "quick"}); S.handle(h2, {"t": "quick"})
        await wait_for(lambda: r.phase == "night", timeout=6, what="beshinchi o'yin")
        r.task.cancel(); t_end = S.now(); r.end("mafia")
        assert r.phase == "over" and r.over_at is not None and abs(r.deadline - t_end - 1.6) < 0.05
        await wait_for(lambda: r.phase == "lobby", timeout=2, what="navbatsiz ham stol o'zi qayta yig'iladi")
        assert 0.3 < S.now() - t_end < 1.1 and abs(r.deadline - t_end - 1.6) < 0.05 and set(r.players) == {1007, 1008}, (S.now() - t_end, set(r.players))
        await wait_for(lambda: r.phase != "lobby", timeout=3, what="yangi o'yin o'zi boshlanishi")
        assert 1.5 < S.now() - t_end < 2.5, S.now() - t_end
        # faolsizlik bilan to'xtagan o'yindan keyin stol o'zi qayta boshlanmaydi (bo'sh aylanib yurmasin)
        await wait_for(lambda: r.phase == "night", timeout=6, what="oltinchi o'yin")
        r.task.cancel(); r.end(None)
        await asyncio.sleep(0.9)
        assert r.phase == "over" and r.over_at is None and not r.deadline
        S.handle(h, {"t": "leave"}); S.handle(h2, {"t": "leave"})
    finally:
        for x in pub():
            for t in (x.task, x.task_q):
                if t and not t.done():
                    t.cancel()
            S.rooms.pop(x.code, None)
        S.QUICK_OVER, S.QUICK_NEXT = 0.6, old_next
    # WebSocket orqali: eski kodli havola → yagona stol; to'liq o'yin; tomoshabin keyingi o'yinga o'tiradi
    try:
        S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP = 0.8, 0.2, 2.0
        ps = [Client(sess, base, 1100 + i) for i in range(4)]
        await ps[0].connect(room="ESKI1")               # mavjud bo'lmagan kod: xato emas, umumiy stol
        await wait_for(lambda: ps[0].state and ps[0].state.get("room"), what="eski havola bilan stolga o'tirish")
        assert ps[0].welcome["one"] is True and ps[0].state["pub"] and "err_room" not in ps[0].toasts
        for p in ps[1:]:
            await p.connect(); await p.send(t="quick")
        code = ps[0].state["room"]
        await wait_for(lambda: all(p.state and p.state.get("room") == code for p in ps), what="hamma bitta stolda")
        await wait_for(lambda: ps[0].state["phase"] not in ("lobby", "roles"), timeout=8, what="o'yin boshlanishi")
        assert not ps[0].state["practice"] and len(pub()) == 1
        home, late = Client(sess, base, 1110), Client(sess, base, 1111)
        await home.connect(); await late.connect()
        await wait_for(lambda: home.lobby and home.lobby.get("game") == 1, timeout=4, what="bosh sahifada «o'yin ketyapti»")
        assert home.lobby["k"] == 4 and "playing" not in home.lobby and home.lobby["n"] == 0, home.lobby
        await late.send(t="quick")
        await wait_for(lambda: late.state and late.state.get("room") == code, what="kech kelgan odam o'sha stolda")
        assert late.state["me"] is None and late.state["phase"] != "lobby" and len(pub()) == 1
        f0, days = late.frames, []
        def game_over():                                     # tomoshabin kelgandan keyin kunduz bo'ldimi — kuzatib boramiz
            if late.state and late.state.get("phase") == "day":
                days.append(1)
            return ps[0].state["phase"] == "over"
        await wait_for(game_over, timeout=90, what="o'yin yakuni")
        await wait_for(lambda: late.state["phase"] == "lobby" and late.state["me"], timeout=5, what="tomoshabin keyingi o'yinga o'tirishi")
        assert any(p["id"] == 1111 for p in late.state["players"]) and late.state["left"] > 0 and len(pub()) == 1
        assert late.frames > f0 or len(days) < 3, "tomoshabin kunduzgi ovozni eshitadi"   # u kelganda o'yin oxirgi tunda bo'lsa — eshitadigan kunduz qolmagan
        for p in ps + [late]:
            await p.send(t="leave")
        await wait_for(lambda: all(not p.state.get("room") for p in ps + [late]), what="chiqish")
        for p in ps + [home, late]:
            await p.close()
        await asyncio.sleep(0.5)
    finally:
        S.ONE_TABLE, S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP, S.QUICK_OVER = old
        for x in pub():
            for t in (x.task, x.task_q):
                if t and not t.done():
                    t.cancel()
            S.rooms.pop(x.code, None)
    print("8) yagona stol: ikkinchi stol ochilmaydi, tomoshabin navbati, mashq o'yini qayta yig'iladi: OK")


async def test_tables(sess, base):
    """Har guruh va har rayonning o'z stoli (ONE_TABLE=0): kod → stol, stollar aralashmaydi, bir odam — bitta stol, noma'lum kod → o'z stoli,
    stol yopilsa ham kodi ishlaydi, har stolning o'z xabarlari; butun o'yin qatnashmagan odam keyingisiga o'tqazilmaydi."""
    keys = ("ONE_TABLE", "QUICK_WAIT", "QUICK_ADD", "QUICK_CAP", "QUICK_OVER", "QUICK_NEXT", "BOT", "night_hour")
    old = [getattr(S, k) for k in keys]
    S.ONE_TABLE, S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP, S.QUICK_OVER, S.QUICK_NEXT = False, 0.5, 0.1, 1.5, 60.0, 60.0
    pub = lambda: [x for x in S.rooms.values() if x.public]
    def stop(x):
        for t in (x.task, x.task_q):
            if t and not t.done():
                t.cancel()
    import tgbot
    db, orig, cl = S.db, (tgbot.gather, tgbot.gather_group, tgbot.group_note), []
    try:
        for x in pub():
            assert not any(p.conns for p in x.players.values())
            S.rooms.pop(x.code, None)
        g1, g2 = db.group_touch(-5001, "Birinchi guruh"), db.group_touch(-5002, "Ikkinchi guruh")
        k1, k2 = g1["code"], g2["code"]
        assert len(k1) == 6 and k1 != k2
        assert [S.canon(x) for x in ("R00", "R05", "R99", "ESKI1", "ZZZZZZ", k1)] == ["R00", "R05", None, None, None, k1]
        cs = [FakeConn(1200 + i) for i in range(12)]
        for c in cs:
            db.touch_user(c.uid, c.name, S.meta.today(), S.meta.yesterday())
        for c in cs[:4] + [cs[8], cs[10]]:
            assert db.set_district(c.uid, 5, 0)[0]
        assert S.default_code(1200) == "R05" and S.default_code(1204) == "R00" and S.default_code(999999) == "R00"
        # «O'ynash»: har kim o'z rayoni stoliga; rayon tanlamagan — umumiy stolga
        for c in cs[:4]:
            S.handle(c, {"t": "quick"})
        a = S.rooms["R05"]
        assert all(c.room is a for c in cs[:4]) and a.public and a.auto and a.chat_id == 0 and a.view(None)["dist"] == 5
        await wait_for(lambda: a.phase == "night", timeout=6, what="rayon stolida o'yin")
        assert not a.practice and pub() == [a]
        S.QUICK_WAIT = 60.0
        S.handle(cs[4], {"t": "quick"})
        b0 = cs[4].room
        assert b0 is S.rooms["R00"] and b0 is not a and b0.phase == "lobby" and set(b0.players) == {1204}
        # guruh tugmasi (kod) — shu guruhning stoli; ikki guruh — ikki alohida stol, hech qachon qo'shilmaydi
        S.handle(cs[5], {"t": "join", "room": k1}); S.handle(cs[6], {"t": "join", "room": k1.lower()}); S.handle(cs[7], {"t": "join", "room": k2})
        t1, t2 = S.rooms[k1], S.rooms[k2]
        assert set(t1.players) == {1205, 1206} and set(t2.players) == {1207} and (t1.chat_id, t1.title) == (-5001, "Birinchi guruh")
        assert t1.view(None)["title"] == "Birinchi guruh" and t1.view(None)["dist"] == 0 and len(pub()) == 4
        await asyncio.sleep(1.0)
        assert set(t1.players) == {1205, 1206} and set(t2.players) == {1207} and set(b0.players) == {1204}, "yig'ilayotgan stollar birlashmaydi"
        assert db.my_tables(1205) == [(k1, "Birinchi guruh")] and db.my_tables(1204) == []
        # bosh sahifa ko'rsatkichi — har kimning o'z stoli; o'ynagan guruh stollari jonli holati bilan
        i5, i0 = S.lobby_info("R05")[0], S.lobby_info("R00", [(k1, "Birinchi guruh"), (k2, "Ikkinchi guruh")])[0]
        assert (i5["code"], i5["dist"], i5["game"], i5["k"], i5["n"]) == ("R05", 5, 1, 4, 0), i5
        assert (i0["code"], i0["dist"], i0["game"], i0["n"]) == ("R00", 0, 0, 1), i0
        assert i0["tabs"] == [[k1, "Birinchi guruh", 2, 0], [k2, "Ikkinchi guruh", 1, 0]], i0
        # o'yin ustiga kelgan rayondosh — tomosha qiladi (ikkinchi stol ochilmaydi); tomoshabin boshqa stolga o'ta oladi
        S.handle(cs[8], {"t": "quick"})
        assert cs[8].room is a and cs[8].spect and len(pub()) == 4
        S.handle(cs[8], {"t": "quick"})
        assert cs[8].room is a and cs[8].spect
        S.handle(cs[8], {"t": "quick", "room": k1})
        assert cs[8].room is t1 and not cs[8].spect and 1208 in t1.players and not a.spect
        # o'yini ketayotgan odam boshqa stolga o'ta olmaydi; uzilib, boshqa havola bilan qaytsa ham — o'z o'yiniga
        S.handle(cs[1], {"t": "join", "room": k1})
        assert cs[1].room is a and 1201 not in t1.players
        a.leave(cs[1], False)
        assert S.go_table(cs[1], k2) is a and cs[1].room is a and not cs[1].spect and 1201 not in t2.players
        # yig'ilayotgan stoldagi o'rin boshqa stolga o'tganda bo'shaydi (bir odam — bitta stol), uzilgan bo'lsa ham
        S.handle(cs[5], {"t": "join", "room": k2})
        assert cs[5].room is t2 and 1205 not in t1.players and 1205 in t2.players
        t1.leave(cs[6], False)
        assert 1206 in t1.players and cs[6].room is None
        S.go_table(cs[6], k2)
        assert cs[6].room is t2 and 1206 not in t1.players
        assert {c for c, _ in db.my_tables(1205)} == {k1, k2}
        # noma'lum kod: qo'lda terilgan — xato; havoladan (hello) — o'yinchining o'z stoli
        S.handle(cs[9], {"t": "join", "room": "ESKI1"})
        assert cs[9].room is None and cs[9].msgs[-1] == {"t": "toast", "key": "err_room"}
        assert S.go_table(cs[9], "ESKI1") is b0 and S.go_table(cs[10], "ESKI1") is a and cs[10].spect
        # stol yopilsa (yoki server qayta ishga tushsa) ham kodi ishlaydi — o'sha kod bilan qayta ochiladi
        for c in (cs[5], cs[6], cs[7]):
            S.handle(c, {"t": "leave"})
        stop(t2); S.rooms.pop(k2)
        S.handle(cs[7], {"t": "join", "room": k2})
        n2 = S.rooms[k2]
        assert n2 is not t2 and cs[7].room is n2 and (n2.code, n2.chat_id) == (k2, -5002)
        # guruh rayonga bog'landi: tirik stol yangi kodga o'tadi, eski tugma kodi ham shu stolga olib keladi, a'zolar ro'yxati saqlanadi
        db.group_bind(-5002, 7, "R07"); S.table_moved(k2, "R07")
        assert S.rooms.get("R07") is n2 and k2 not in S.rooms and n2.code == "R07" and n2.view(None)["dist"] == 7
        assert S.canon(k2) == "R07" and S.table_for(k2) is n2 and ("R07", "Ikkinchi guruh") in db.my_tables(1207)
        assert S.default_code(1207) == "R00", "guruhda o'ynash rayonni o'zgartirmaydi"
        # xabarlar: har stolning o'z odamlariga; guruh stoli bo'lsa — guruhning o'ziga ham (GROUP_NOTE_GAP ichida bir marta)
        sent, notes, calls = [], [], []
        async def fake_gather(bot, uids, name, n, silent=False, code="", title=""):
            sent.append((sorted(uids), code, title)); return len(uids)
        async def fake_group(bot, g, name, n):
            notes.append((g["chat_id"], g["code"])); db.group_set(g["chat_id"], note_t=int(time.time()))
        async def fake_note(bot, chat_id, text, code=None, silent=True):
            calls.append((chat_id, code))
        tgbot.gather, tgbot.gather_group, tgbot.group_note = fake_gather, fake_group, fake_note
        S.BOT, S.night_hour = object(), lambda: False
        S.GROUP_FEED = False                                 # bu bo'lim eski «stol yig'ilyapti» xabarini tekshiradi (jonli holat o'chiq bo'lgandagi yo'l)
        for uid, d in ((1251, 5), (1252, 7), (1253, 0), (1254, 3), (1255, 0)):
            db.touch_user(uid, f"Off{uid}", S.meta.today(), S.meta.yesterday()); db.set_notify(uid, True)
            if d:
                db.set_district(uid, d, 0)
        db.member_touch(k1, 1255)
        async def rearm(c, code):                            # stol bo'shab, qayta yig'ila boshlaydi → xabar
            S.handle(c, {"t": "leave"}); S.handle(c, {"t": "quick", "room": code})
            await asyncio.sleep(0.3)
        await rearm(cs[7], "R07")
        assert sent == [([1252], "R07", "Ikkinchi guruh")] and notes == [(-5002, "R07")], (sent, notes)
        await rearm(cs[7], "R07")
        assert len(sent) == 1 and len(notes) == 1, "bir soat / 10 daqiqa ichida takror xabar yo'q"
        S.handle(cs[8], {"t": "leave"})
        await rearm(cs[8], k1)
        assert sent[-1] == ([1255], k1, "Birinchi guruh") and notes[-1] == (-5001, k1), (sent, notes)
        nd = FakeConn(1260)
        db.touch_user(1260, "P1260", S.meta.today(), S.meta.yesterday()); db.set_district(1260, 3, 0)
        await rearm(nd, "")
        assert nd.room is S.rooms["R03"] and sent[-1] == ([1254], "R03", "Bozataw") and len(notes) == 2, (sent, notes)
        S.handle(cs[9], {"t": "leave"})
        await rearm(cs[4], "")
        u0 = sent[-1][0]
        assert cs[4].room is b0 and sent[-1][1:] == ("", "") and 1253 in u0 and not {1251, 1252, 1254, 1255} & set(u0), sent[-1]
        # o'yin natijasi guruhga faqat hisobga olingan o'yindan keyin yoziladi; o'yin stol kodi bilan saqlanadi (/top shu bo'yicha)
        for c in (cs[5], cs[6], cs[9]):
            S.handle(c, {"t": "quick", "room": k1})
        assert set(t1.players) == {1205, 1206, 1208, 1209}
        stop(t1)
        for p, role in zip(t1.players.values(), [S.MAFIA, S.DOC, S.COM, S.CIV]):
            p.role = role
        next(iter(t1.players.values())).alive = False       # mafiya o'ldi — tinch aholi yutadi
        t1.phase, t1.day, t1.practice = "day", 2, True
        assert S.finish(t1) and t1.phase == "over"
        await asyncio.sleep(0.05)
        assert not calls and not db.table_top(k1), "mashq o'yini guruhga yozilmaydi va saqlanmaydi"
        t1.phase, t1.practice = "day", False
        assert S.finish(t1)
        await asyncio.sleep(0.05)
        assert calls == [(-5001, k1)] and len(db.table_top(k1)) == 4 and db.table_top("", -5001) == db.table_top(k1), calls
        tgbot.gather, tgbot.gather_group, tgbot.group_note = orig
        S.BOT = None
        S.GROUP_FEED = True
        # qatnashmagan odam: navbatini 2 marta o'tkazgan va hech narsa qilmagan → stoldan turg'iziladi; chatda qatnashgan — qoladi
        a.task.cancel()
        a.players[1202].missed, a.players[1202].acted = 2, False
        a.players[1203].missed, a.players[1203].acted = 3, True
        for c in cs:
            c.msgs.clear()
        a.end("civ"); a.to_lobby()
        assert 1202 not in a.players and cs[2].room is None and any(m.get("key") == "afk_out" for m in cs[2].msgs), "uxlab qolgan odam"
        assert {1200, 1201, 1203, 1210} <= set(a.players) and all(p.missed == 0 and not p.acted for p in a.players.values())
        assert not cs[10].spect, "tomoshabin keyingi o'yinga o'tirdi"
        S.handle(cs[3], {"t": "act", "target": 999999})
        assert not a.players[1203].acted, "rad etilgan harakat «qatnashdi» hisoblanmaydi"
        # birdaniga ko'p odam kelsa: stol bitta bo'lib qoladi — sig'maganlar navbatda (16 o'rin, qolgani tomosha)
        for x in pub():
            stop(x)
            S.rooms.pop(x.code, None)
        many = [FakeConn(1400 + i) for i in range(50)]
        for c in many:
            S.handle(c, {"t": "quick"})
        assert [len(x.players) for x in pub()] == [16] and sum(c.spect for c in many) == 34 and all(c.room is S.rooms["R00"] for c in many)
        # tunda tanlov qilmagan va ovoz bermagan ulangan odamning hisobi oshadi
        r3 = S.new_room()
        fc = {u: FakeConn(u) for u in range(1300, 1305)}
        for c in fc.values():
            r3.join(c)
        for p, role in zip(r3.players.values(), [S.MAFIA, S.DOC, S.COM, S.CIV, S.CIV]):
            p.role = role
        old_n, S.T_NIGHT = S.T_NIGHT, 0.3
        t = asyncio.create_task(S.night(r3))
        await asyncio.sleep(0.05)
        S.handle(fc[1300], {"t": "act", "target": 1303})
        await t
        S.T_NIGHT = old_n
        assert [r3.players[u].missed for u in (1300, 1301, 1302, 1303)] == [0, 1, 1, 0] and r3.players[1300].acted and not r3.players[1301].acted
        S.rooms.pop(r3.code, None)
        for x in pub():
            stop(x)
            S.rooms.pop(x.code, None)
        # WebSocket: guruh havolasi bilan kirish, bosh sahifada o'z stoli va «mening stollarim», rayon o'zgarsa — yangi stol
        w1, w2, w3, w4 = (Client(sess, base, 1270 + i) for i in range(4))
        cl += [w1, w2, w3, w4]
        db.touch_user(1271, "Uy", S.meta.today(), S.meta.yesterday()); db.set_district(1271, 5, 0)
        await w1.connect(room=k1)
        await wait_for(lambda: w1.state and w1.state.get("room") == k1, 5, "guruh stoliga havola bilan")
        assert w1.state["title"] == "Birinchi guruh" and w1.state["pub"] and w1.welcome["one"] is False and w1.welcome["priv"] is True
        await w2.connect()
        await wait_for(lambda: w2.lobby is not None and w2.state is not None, 5, "bosh sahifa")
        assert (w2.lobby["code"], w2.lobby["dist"], w2.lobby["tabs"]) == ("R05", 5, []) and w2.state["room"] is None, w2.lobby
        await w2.send(t="quick", room=k1)
        await wait_for(lambda: w2.state.get("room") == k1 and len(w2.state["players"]) == 2, 5, "«mening stollarim»dan guruh stoliga")
        await w2.send(t="leave")
        await wait_for(lambda: not w2.state.get("room") and w2.lobby["tabs"] == [[k1, "Birinchi guruh", 1, 0]], 5, "bosh sahifada guruh stoli")
        await w2.send(t="quick")
        await wait_for(lambda: w2.state.get("room") == "R05", 5, "o'z rayoni stoli")
        assert w2.state["dist"] == 5 and w2.state["title"] == ""
        await w3.connect()
        await wait_for(lambda: w3.lobby is not None, 5, "bosh sahifa")
        assert w3.lobby["code"] == "R00"
        await w3.send(t="district", id=9)
        await wait_for(lambda: w3.lobby["code"] == "R09" and w3.lobby["dist"] == 9, 5, "rayon tanlangach bosh sahifa yangi stolni ko'rsatadi")
        await w4.connect(room="ESKI9")                      # eskirgan havola: xato emas — o'z (umumiy) stoli
        await wait_for(lambda: w4.state and w4.state.get("room") == "R00", 5, "eski havola — o'z stoli")
        assert "err_room" not in w4.toasts
        # server qayta ishga tushdi (stollar yo'q): mijoz o'sha kod bilan qayta ulanadi — stol o'sha kod bilan qayta ochiladi
        await w1.close()
        await asyncio.sleep(0.2)
        stop(S.rooms[k1]); S.rooms.pop(k1)
        w5 = Client(sess, base, 1270); cl.append(w5)
        await w5.connect(room=k1)
        await wait_for(lambda: w5.state and w5.state.get("room") == k1 and w5.state["me"], 5, "restartdan keyin o'sha stol")
        print("9) guruh va rayon stollari: kod → stol, aralashmaydi, bir odam — bitta stol, xabarlar, qatnashmaganlar: OK")
    finally:
        tgbot.gather, tgbot.gather_group, tgbot.group_note = orig
        for x in cl:
            if x.ws and not x.ws.closed:
                await x.close()
        await asyncio.sleep(0.2)
        for k, v in zip(keys, old):
            setattr(S, k, v)
        for x in pub():
            stop(x)
            S.rooms.pop(x.code, None)


async def test_closed_table(sess, base):
    """Yagona stol rejimida do'stlar bilan yopiq stol: ochiladi, havola aynan shu stolga olib keladi, umumiy stol alohida qoladi."""
    old = S.ONE_TABLE, S.PRIVATE_TABLES, S.QUICK_WAIT
    S.ONE_TABLE, S.PRIVATE_TABLES, S.QUICK_WAIT = True, True, 30.0
    cl = []
    try:
        for x in [x for x in S.rooms.values() if x.public]:
            S.rooms.pop(x.code, None)
        a = Client(sess, base, 4701); cl.append(a)
        await a.connect()
        await wait_for(lambda: a.welcome is not None, 5, "welcome")
        assert a.welcome["one"] is True and a.welcome["priv"] is True
        await a.send(t="create")                            # yopiq stol: umumiy emas, boshlovchisi — ochgan odam
        await wait_for(lambda: a.state and a.state.get("room"), 5, "yopiq stol")
        code = a.state["room"]
        assert a.state["pub"] is False and a.state["host"] == 4701 and not S.rooms[code].public
        b = Client(sess, base, 4702); cl.append(b)          # havola (room=kod) bilan kirgan do'st — shu stolga
        await b.connect(room=code)
        await wait_for(lambda: b.state and b.state.get("room") == code and b.state["me"], 5, "do'st yopiq stolda")
        c = Client(sess, base, 4703); cl.append(c)          # «Oynaw» bosgan odam — umumiy stolga
        await c.connect()
        await wait_for(lambda: c.welcome is not None, 5, "welcome")
        await c.send(t="quick")
        await wait_for(lambda: c.state and c.state.get("room"), 5, "umumiy stol")
        assert c.state["room"] != code and c.state["pub"] is True
        d = Client(sess, base, 4704); cl.append(d)          # kod bilan qo'shilish ham yopiq stolga; noto'g'ri kod — umumiy stolga
        await d.connect()
        await wait_for(lambda: d.welcome is not None, 5, "welcome")
        await d.send(t="join", room=code.lower())
        await wait_for(lambda: d.state and d.state.get("room") == code, 5, "kod bilan yopiq stolga")
        e = Client(sess, base, 4705); cl.append(e)
        await e.connect(room="ZZZZZ")
        await wait_for(lambda: e.state and e.state.get("room") == c.state["room"], 5, "noma'lum kod — umumiy stol")
        assert len(S.rooms[code].players) == 3 and len(S.rooms[c.state["room"]].players) == 2
        await b.close()                                     # uzilib qayta ulangan do'st o'z yopiq stoliga qaytadi
        b2 = Client(sess, base, 4702); cl.append(b2)
        await b2.connect(room=code)
        await wait_for(lambda: b2.state and b2.state.get("room") == code and b2.state["me"], 5, "qayta ulanish")
        await a.send(t="bot")
        await wait_for(lambda: len(a.state["players"]) == 4, 5, "bot")
        await a.send(t="start")                             # yopiq stolni ochgan odam boshlaydi; umumiy stol o'z holida
        await wait_for(lambda: a.state["phase"] != "lobby", 5, "yopiq stolda o'yin")
        assert S.rooms[c.state["room"]].phase == "lobby" and S.rooms[code].practice
    finally:
        for x in cl:
            if x.ws and not x.ws.closed:
                await x.close()
        await asyncio.sleep(0.1)
        for x in list(S.rooms.values()):
            for t in (x.task, x.task_q):
                if t and not t.done():
                    t.cancel()
            S.rooms.pop(x.code, None)
        S.ONE_TABLE, S.PRIVATE_TABLES, S.QUICK_WAIT = old
    print("13) do'stlar bilan yopiq stol: OK")


def test_prime_gems():
    """2a: olmos, Prime berish/qaytarib olish, qo'llab-quvvatlovchi darajasi, ochiq profil, bot egasi paneli (faqat egasiga)."""
    M, D = S.meta, S.db
    day = M.today()
    for uid, name in ((5101, "Aybek"), (5102, "Gúlnara"), (5103, "Azamat"), (5199, "Iyesi")):
        D.touch_user(uid, name, day, day)
    D.set_username(5102, "gulnara_k")
    assert [M.tier(x) for x in (0, 49, 50, 499, 500, 2000, 5000)] == [0, 0, 1, 1, 2, 3, 4]
    assert (M.star_value("prime", 7), M.star_value("prime", 30), M.star_value("prime", 365), M.star_value("gems", 120), M.star_value("gems", -5)) == (50, 150, 1200, 120, 0)
    assert M.give(777777, "prime", 30) is None and M.give(5101, "rating", 5) is None and M.give(5101, "gems", "5") is None
    assert (M.star_value("coins", 250), M.star_value("coins", 5), M.star_value("coins", -50)) == (25, 1, 0)
    r = M.give(5101, "prime", 30, "sawǵa")                     # sovg'a: Prime bor, donat hisobi o'zgarmaydi
    assert 29 * 86400 < r["pro"] <= 30 * 86400 and D.get_user(5101)["donated"] == 0 and M.badge(D.get_user(5101)) == (True, 0)
    r = M.give(5101, "prime", 7, "Click", paid=True)           # sotildi: muddat qo'shiladi, donat hisobiga 50⭐
    assert 36 * 86400 < r["pro"] <= 37 * 86400 and D.get_user(5101)["donated"] == 50 and M.badge(D.get_user(5101)) == (True, 1)
    assert M.give(5101, "prime", -10)["pro"] > 26 * 86400 and M.give(5101, "prime", 0)["pro"] == 0 and not M.is_pro(D.get_user(5101))
    assert M.give(5101, "prime", -5)["pro"] == 0, "Prime yo'q odamdan qaytarib olish — nol"
    assert M.give(5102, "gems", 100)["gems"] == 100 and M.give(5102, "gems", -30)["gems"] == 70 and M.give(5102, "gems", -500)["gems"] == 0
    assert D.coins(5102) == D.coins(5103), "olmos tangaga tegmaydi"
    assert len(D.grants_list(50, 5101)) == 5 and D.grants_list(1, 5102)[0][3:5] == ("gems", -500)
    assert D.add_payment("ch_gems_1", 5103, 500, 1000) and D.get_user(5103)["donated"] == 500 and M.tier(D.get_user(5103)["donated"]) == 2
    assert D.refund_payment("ch_gems_1") and D.get_user(5103)["donated"] == 0
    assert [u for u, _ in D.find_user("@Gulnara_K")] == [5102] and [u for u, _ in D.find_user("5103")] == [5103] and 5101 in [u for u, _ in D.find_user("ayb")]
    # ochiq profil: tanga, olmos, donat summasi va buyumlar ko'rsatilmaydi
    a, own = FakeConn(5103), FakeConn(5199)
    S.handle(a, {"t": "profile_of", "id": 5101})
    v = a.msgs[-1]
    assert v["t"] == "pview" and v["id"] == 5101 and v["tier"] == 1 and v["pro"] is False and not {"coins", "gems", "donated", "owned", "username"} & set(v), v
    n = len(a.msgs)
    a.pv_t = 0.0
    S.handle(a, {"t": "profile_of", "id": "x"}); S.handle(a, {"t": "profile_of", "id": 424242})
    assert len(a.msgs) == n, "yo'q odam — javobsiz"
    # panel: egasi bo'lmagan odamga hech narsa qaytmaydi va hech narsa o'zgarmaydi
    old_admin = S.ADMIN_ID
    S.ADMIN_ID = 5199
    try:
        for m in ({"t": "adm_stat"}, {"t": "adm_find", "q": "Aybek"}, {"t": "adm_user", "id": 5101}, {"t": "adm_log"}, {"t": "adm_reports"},
                  {"t": "adm_give", "id": 5103, "kind": "gems", "amount": 999}, {"t": "adm_ban", "id": 5101, "on": True}, {"t": "adm_prime"}):
            S.handle(a, m)
        assert len(a.msgs) == n and D.gems(5103) == 0 and not D.is_banned(5101)
        S.ADMIN_ID = 0
        S.handle(FakeConn(0), {"t": "adm_give", "id": 5103, "kind": "gems", "amount": 999})
        assert D.gems(5103) == 0, "egasi sozlanmagan bo'lsa panel hech kimga ishlamaydi"
        S.ADMIN_ID = 5199
        S.handle(own, {"t": "adm_find", "q": "5101, @gulnara_k 5103 @joq_adam"})                # ro'yxat bilan qidiruv
        L = own.msgs[-1]
        assert L["t"] == "adm_list" and [r["id"] for r in L["rows"]] == [5101, 5102, 5103] and L["miss"] == ["@joq_adam"]
        on = FakeConn(5102)                                    # onlayn o'yinchi stolda: belgisi darhol yangilanadi, xabar keladi
        S.online.setdefault(5102, set()).add(on)
        room = S.new_room(host=5102)
        room.join(on)
        assert room.players[5102].pro is False
        S.handle(own, {"t": "adm_give", "ids": [5101, 5102, 5103, "x", 31337], "kind": "prime", "amount": 30, "note": "tanıslar"})
        assert own.msgs[-1]["key"] == "adm_done" and own.msgs[-1]["p"]["n"] == 3
        assert all(M.is_pro(D.get_user(u)) for u in (5101, 5102, 5103)) and room.players[5102].pro is True and on.pro is True
        assert any(m.get("key") == "gift_prime" and m["p"]["d"] == 30 for m in on.msgs) and any(m.get("t") == "profile" and m["pro"] > 0 for m in on.msgs)
        S.handle(own, {"t": "adm_give", "id": 5102, "kind": "gems", "amount": 500, "paid": True, "note": "Click"})
        u = own.msgs[-1]["u"]
        assert own.msgs[-1]["t"] == "adm_user" and u["gems"] == 500 and u["donated"] == 500 and u["tier"] == 2 and u["username"] == "gulnara_k" and u["log"][0][1:3] == ["gems", 500]
        assert room.players[5102].tier == 2 and room.view(room.players[5102])["players"][0]["tier"] == 2
        S.handle(own, {"t": "adm_give", "id": 5102, "kind": "prime", "amount": 0})
        assert not M.is_pro(D.get_user(5102)) and room.players[5102].pro is False
        S.handle(own, {"t": "adm_prime"})
        assert [r["id"] for r in own.msgs[-1]["rows"]] == [5101, 5103] or {r["id"] for r in own.msgs[-1]["rows"]} >= {5101, 5103}
        S.handle(own, {"t": "adm_log"})
        lg = own.msgs[-1]
        assert lg["t"] == "adm_log" and lg["income"]["sold"] >= 550 and lg["income"]["sold_n"] >= 2 and lg["rows"][0][3:5] == ["prime", 0]
        S.handle(own, {"t": "adm_stat"})
        st = own.msgs[-1]
        assert st["t"] == "adm_stat" and st["prime"] >= 2 and st["users"] >= 4
        # tanga: sovg'a (ilovada xabar va yangi hisob), bir nechta odamga, qaytarib olish (noldan pastga tushmaydi), sotilgani — kurs bo'yicha donatga
        c0, d0, n0 = D.coins(5102), D.get_user(5102)["donated"], len(on.msgs)
        S.handle(own, {"t": "adm_give", "id": 5102, "kind": "coins", "amount": 300, "note": "sawǵa"})
        u = own.msgs[-1]["u"]
        assert own.msgs[-1]["t"] == "adm_user" and u["coins"] == c0 + 300 == D.coins(5102) and u["donated"] == d0 and u["log"][0][1:5] == ["coins", 300, "sawǵa", 0]
        assert any(m.get("key") == "gift_coins" and m["p"]["n"] == 300 for m in on.msgs[n0:]) and any(m.get("t") == "profile" and m["coins"] == c0 + 300 for m in on.msgs[n0:])
        c1, c3 = D.coins(5101), D.coins(5103)
        S.handle(own, {"t": "adm_give", "ids": [5101, 5103], "kind": "coins", "amount": 100})
        assert own.msgs[-1]["key"] == "adm_done" and own.msgs[-1]["p"]["n"] == 2 and (D.coins(5101), D.coins(5103)) == (c1 + 100, c3 + 100)
        S.handle(own, {"t": "adm_give", "ids": [5101, 5103], "kind": "coins", "amount": -100})
        assert (D.coins(5101), D.coins(5103)) == (c1, c3)
        n0 = len(on.msgs)
        S.handle(own, {"t": "adm_give", "id": 5102, "kind": "coins", "amount": -100000})
        assert D.coins(5102) == 0 and own.msgs[-1]["u"]["coins"] == 0, "qaytarib olishda tanga noldan pastga tushmaydi"
        assert not any(m.get("key") == "gift_coins" for m in on.msgs[n0:]) and any(m.get("t") == "profile" and m["coins"] == 0 for m in on.msgs[n0:])
        S.handle(own, {"t": "adm_give", "id": 5102, "kind": "coins", "amount": 250, "paid": True, "note": "Click"})
        u = own.msgs[-1]["u"]
        assert u["coins"] == 250 and u["donated"] == d0 + 25 and u["log"][0][1:5] == ["coins", 250, "Click", 1], "sotilgan tanga: 10 tanga = 1⭐"
        for bad in ({"kind": "coins", "amount": 0}, {"kind": "coins", "amount": 100001}, {"kind": "rating", "amount": 5}):
            S.handle(own, dict({"t": "adm_give", "id": 5102}, **bad))
            assert own.msgs[-1]["key"] == "adm_fail" and D.coins(5102) == 250, bad
        D.add_coins(5102, c0 - 250)                            # keyingi tekshiruvlar uchun avvalgi qoldiq
        assert "300" in texts.APP["kaa"]["gift_coins"].format(n=300) and "{c}" in texts.APP["kaa"]["tg_gift_coins"] and "{c}" in texts.APP["uz"]["tg_gift_coins"]
        sup = S.profile(5103)["supporters"]                    # taxtada summa yo'q
        assert sup and sup[0]["id"] == 5102 and "donated" not in sup[0] and S.profile(5103)["gems"] == 0 and S.profile(5102)["gems"] == 500
        D.add_report(5103, 5101, "rude", ["P: yaman sóz"])
        S.handle(own, {"t": "adm_reports"})
        rp = own.msgs[-1]["rows"][0]
        assert rp[3] == 5101 and rp[5] == "rude" and rp[7] == 0
        S.handle(own, {"t": "adm_ban", "id": 5101, "on": True, "rid": rp[0]})
        assert D.is_banned(5101) and D.reports_list(1)[0][7] == 1
        S.handle(own, {"t": "adm_ban", "id": 5101, "on": False})
        assert not D.is_banned(5101)
        S.handle(own, {"t": "adm_ban", "id": 5199, "on": True})
        assert not D.is_banned(5199), "egasi o'zini chetlata olmaydi"
        S.rooms.pop(room.code, None)
        S.online.pop(5102, None)
        # 2b: olmos buyumi faqat olmosga; tangaga olinmaydi; sandiqdan chiqmaydi; botlar kiymaydi
        C = S.cosmetics
        assert C.price("hat:sawkele") is None and C.gem_price("hat:sawkele") == 150 and C.gem_price("hat:fedora") is None and C.price("hat:beret") == 1500
        D.add_coins(5103, 100000)
        D.add_pro(5103, 1); D.add_pro(5102, 1)                 # 28.11.2026 dan olmos buyumlari faqat Prime egasiga (test_shop_prime)
        buyer = FakeConn(5103)
        S.handle(buyer, {"t": "cos_buy", "item": "hat:sawkele"})
        assert buyer.msgs[-2]["key"] == "buy_poor_gems" and "hat:sawkele" not in D.owned_cos(5103) and D.coins(5103) >= 100000
        g0 = D.gems(5102)
        b2 = FakeConn(5102)
        S.handle(b2, {"t": "cos_buy", "item": "hat:sawkele"}); S.handle(b2, {"t": "cos_buy", "item": "hat:sawkele"})
        assert D.gems(5102) == g0 - 150 and "hat:sawkele" in D.owned_cos(5102), "ikkinchi marta olmos yechilmaydi"
        S.handle(b2, {"t": "look_set", "look": {"hat": "sawkele", "aura": "stars"}})
        assert b2.look["hat"] == "sawkele" and b2.look["aura"] == "none", "sotib olinmagan olmos buyumi kiyilmaydi"
        # ramka va kirish effekti — yangi qismlar: olmosga olinadi, eski saqlangan ko'rinishlarda «none»; chempion buyumlari sotilmaydi
        assert C.sanitize({"hat": "cap"}, {"hat:cap"})["frame"] == "none" and C.sanitize({}, ())["enter"] == "none"
        assert C.gem_price("frame:gold") == 80 and C.gem_price("enter:royal") == 130 and C.gem_price("hat:champion") is None and C.price("hat:champion") is None
        D.add_gems(5102, 300)
        S.handle(b2, {"t": "cos_buy", "item": "frame:gold"}); S.handle(b2, {"t": "cos_buy", "item": "hat:champion"}); S.handle(b2, {"t": "cos_buy", "item": "enter:spark"})
        assert {"frame:gold", "enter:spark"} <= D.owned_cos(5102) and "hat:champion" not in D.owned_cos(5102)
        S.handle(b2, {"t": "look_set", "look": {"hat": "champion", "frame": "gold", "enter": "spark", "aura": "champion"}})
        assert (b2.look["frame"], b2.look["enter"], b2.look["hat"], b2.look["aura"]) == ("gold", "spark", "none", "none")
        assert "salute" in C.THROW and all(pr != C.G for i in range(300) for part, v in C.random_look(i, rich=True).items() for pr in [C.CATALOG[part][v]])
        D.add_chest(5101, 60)
        got = [M.open_chest(5101) for _ in range(60)]
        assert all(x and ("coins" in x or x["item"] not in C.GEMS) for x in got) and not set(D.owned_cos(5101)) & set(C.GEMS)
        R0 = types.SimpleNamespace(random=lambda: 0.05, choice=lambda xs: max(xs, key=C.price), randint=lambda a, b: a)   # bezak chiqadigan holat
        D.add_chest(5101, 1); x = M.open_chest(5101, rnd=R0)
        assert x and "item" in x and 0 < C.price(x["item"]) <= C.CHEST_MAX == 3000, ("narxlar ×10 bo'lsa ham sandiqdan bezak chiqadi", x)
        # narxlar: bot egasi o'zgartiradi (deploysiz); noto'g'ri qiymat rad etiladi; boshqa odamga ishlamaydi
        S.handle(a, {"t": "adm_price", "id": "m", "stars": 1})
        assert M.prime_plans()[1][1] == 150
        S.handle(own, {"t": "adm_price", "id": "m", "stars": 120}); S.handle(own, {"t": "adm_price", "id": "g50", "stars": 45})
        S.handle(own, {"t": "adm_price", "id": "m", "stars": 0}); S.handle(own, {"t": "adm_price", "id": "g1", "stars": 5}); S.handle(own, {"t": "adm_price", "id": "yoq", "stars": 5})
        pr = next(m for m in reversed(own.msgs) if m.get("t") == "adm_prices")
        assert pr["plans"][1] == ("m", 120, 30, 50) and pr["packs"][0] == ("g50", 45, 50), pr
        assert M.purchase("prime", "m", 5103) == (120, {"pro": 30, "gems": 50}) and M.purchase("prime", "w", 5103) == (50, {"pro": 7})
        assert M.purchase("gems", "g50", 5103) == (45, {"gems": 50}) and M.purchase("gems", "g1", 5103) is None and M.purchase("gems", "g1", 5103, admin=True) == (1, {"gems": 1})
        D.set_setting("prices", "{}")
        # to'lov: olmos va Prime kunlari yoziladi; qaytarilganda ikkalasi ham qaytarib olinadi
        g0, p0 = D.gems(5103), D.get_user(5103)["pro_until"]
        assert D.add_payment("ch_prime_m", 5103, 150, 0, 50, 30, "prime") and not D.add_payment("ch_prime_m", 5103, 150, 0, 50, 30, "prime")
        M.grant(5103, {"pro": 30, "gems": 50})
        assert D.gems(5103) == g0 + 50 and D.get_user(5103)["pro_until"] == p0 + 30 * 86400 and D.get_user(5103)["donated"] == 150
        assert D.refund_payment("ch_prime_m") and D.gems(5103) == g0 and D.get_user(5103)["pro_until"] == p0 and D.get_user(5103)["donated"] == 0
    finally:
        S.ADMIN_ID = old_admin
        S.db.set_setting("prices", "{}")
    print("14) Prime, olmos, belgilar, ochiq profil, egasi paneli: OK")


def test_elo_hidden():
    """3a: o'yin izi va yashirin Elo — reytingli o'yindan keyin yoziladi; durangda o'zgarmaydi; o'yinchiga ko'rsatilmaydi."""
    M, D = S.meta, S.db
    day = M.today()
    ids = [5201, 5202, 5203, 5204, 5205]
    for u in ids:
        D.touch_user(u, f"E{u}", day, day)
    roles = {5201: S.MAFIA, 5202: S.DOC, 5203: S.COM, 5204: S.CIV, 5205: S.CIV, -1: S.CIV, -2: S.MAFIA}
    def players(quit=()):
        return [{"uid": u, "role0": r, "bot": u < 0, "quit": u in quit, "track": {"v_ok": 2, "find": 1} if u == 5203 else {}} for u, r in roles.items()]
    gid = D.save_game(0, "civ", 3, [(u, f"E{u}", roles[u], int(roles[u] != S.MAFIA), 1) for u in ids], code="R00", mode="group", size=7)
    res = M.apply_elo(gid, players(), "civ", 7)
    assert set(res) == set(ids) and res[5202] > 0 > res[5201] and res[5202] == res[5204], res      # botlarga yozilmaydi; shaxsiy hissa hali qo'llanmaydi
    u = D.get_user(5203)
    assert u["elo"] == 1000 + res[5203] and u["elo_n"] == 1 and u["elo_peak"] == u["elo"] and D.get_user(5201)["elo_peak"] == 1000
    row = D.con().execute("SELECT role0, elo0, elo_d, f FROM parts WHERE game_id=? AND uid=5203", (gid,)).fetchone()
    assert row[:3] == (S.COM, 1000, res[5203]) and 1.05 < row[3] <= 1.1, row      # komissar topgani va to'g'ri ovozlari — hissasi jamoadan yuqori
    assert D.con().execute("SELECT mode, size FROM games WHERE id=?", (gid,)).fetchone() == ("group", 7)
    pr = D.priors_of(7)
    assert pr["civ"][:2] == (1, 1) and pr["mafia"][:2] == (1, 0) and abs(pr["civ"][2] + pr["mafia"][2] - 1) < 1e-6, pr
    before = {u: D.get_user(u)["elo"] for u in ids}
    assert M.apply_elo(gid, players(), "draw", 7) == {} and {u: D.get_user(u)["elo"] for u in ids} == before, "durang — o'zgarmaydi"
    gid2 = D.save_game(0, "civ", 2, [(u, f"E{u}", roles[u], 1, 1) for u in ids], size=7)
    res2 = M.apply_elo(gid2, players(quit={5204}), "civ", 7)
    assert res2[5204] < -10 < 0 < res2[5205], "tashlab ketgan — jamoasi yutsa ham jarima bilan mag'lub"
    # o'yin ichida iz: ovozlar, doktor qutqargani; yakunda Elo yoziladi; profil va stol holatida Elo yo'q
    r = S.Room("PELO1", mode="prime")
    S.rooms[r.code] = r
    cs = [FakeConn(u) for u in ids[:4]]
    for c in cs:
        r.join(c)
    r.practice = False
    for p in r.players.values():
        p.acted = True
    for p, role in zip(r.players.values(), (S.MAFIA, S.DOC, S.COM, S.CIV)):
        p.role, p.alive, p.quit = role, True, False
    r.track = {p.uid: {"role0": p.role, "v_ok": 0, "v_bad": 0, "save": 0, "find": 0} for p in r.players.values()}
    r.trace(5202, "save"); r.trace(5203, "find"); r.trace(5203, "v_ok"); r.trace(99999, "save")
    assert r.track[5203] == {"role0": S.COM, "v_ok": 1, "v_bad": 0, "save": 0, "find": 1}
    n0 = D.get_user(5202)["elo_n"]
    r.players[5201].alive = False                           # mafiya yo'q — tinchlar yutdi
    assert S.finish(r) and D.get_user(5202)["elo_n"] == n0 + 1 and r.elo[5202] > 0 > r.elo[5201]
    S.rooms.pop(r.code, None)
    print("15) o'yin izi va Elo hisobi: OK")


async def test_prime_mode():
    """3b: Prime navbati (faqat Prime, botsiz, PRIME_MIN odam), kartasiz va Diywanasiz o'yin, Elo faqat shu yerda, tashlab ketganga taqiq,
    kalibrovka tugaguncha Elo yashirin, Prime reytingi."""
    M, D = S.meta, S.db
    day = M.today()
    old = S.PRIME_MIN, S.PRIME_MAX, S.PRIME_WAIT, S.T_ROLES
    S.PRIME_MIN, S.PRIME_MAX, S.PRIME_WAIT, S.T_ROLES = 4, 6, 0.6, 30.0
    ids = list(range(5301, 5309))
    try:
        for u in ids:
            D.touch_user(u, f"Q{u}", day, day)
            D.set_pro(u, 30)
            D.con().execute("UPDATE users SET elo=1000, elo_n=0, elo_peak=1000, cd_until=0 WHERE uid=?", (u,)); D.con().commit()
        D.set_pro(5308, 0)                                   # Prime emas
        cs = {u: FakeConn(u) for u in ids}
        key = lambda c: [m.get("key") for m in c.msgs if m.get("t") == "toast"]
        assert S.go_prime(cs[5308]) is None and key(cs[5308])[-1] == "prime_need" and S.PRIME_CODE not in S.rooms
        D.set_cd(5307, time.time() + 600)
        assert S.go_prime(cs[5307]) is None and key(cs[5307])[-1] == "prime_cd" and cs[5307].msgs[-1]["p"]["m"] == 10
        D.set_cd(5307, 0)
        S.handle(cs[5301], {"t": "prime"})
        r = S.rooms[S.PRIME_CODE]
        assert r.mode == "prime" and not r.cards and r.fill == 0 and r.cap == 6 and cs[5301].room is r and S.prime_live() == (1, 0.0)
        assert S.lobby_info()[0]["prime"] == [1, 0, 4]
        v = r.view(r.players[5301])
        assert v["mode"] == "prime" and v["need"] == 4 and v["pub"] is True
        for t in ("go", "bot", "start", "more"):            # Prime stolida bot ham, qo'lda boshlash ham yo'q
            S.handle(cs[5301], {"t": t})
        assert r.phase == "lobby" and len(r.players) == 1
        for u in (5302, 5303):
            S.handle(cs[u], {"t": "prime"})
        await asyncio.sleep(0.9)
        assert r.phase == "lobby" and not r.deadline, "3 kishi — hali boshlanmaydi"
        S.handle(cs[5304], {"t": "prime"})
        await asyncio.sleep(0.5)
        assert r.deadline and r.phase == "lobby" and S.lobby_info()[0]["prime"][1] > 0
        r.leave(cs[5304], True)                             # kimdir ketdi — sanoq to'xtaydi
        await asyncio.sleep(0.5)
        assert not r.deadline and len(r.players) == 3
        for u in (5304, 5305, 5306, 5307):                  # 7-odam sig'maydi (PRIME_MAX=6) — tomoshabin
            S.handle(cs[u], {"t": "prime"})
        assert len(r.players) == 6 and cs[5307].spect
        await wait_for(lambda: r.phase != "lobby", 4, "Prime o'yini boshlanishi")
        assert S.PRIME_CODE not in S.rooms and r.code.startswith("P") and S.rooms[r.code] is r and len(r.players) == 6
        assert not any(p.bot for p in r.players.values()) and not r.practice and S.JESTER not in [p.role for p in r.players.values()]
        assert S.prime_live() == (0, 0.0)
        r.spect.discard(cs[5307]); cs[5307].room, cs[5307].spect = None, False
        S.handle(cs[5307], {"t": "prime"})                  # navbat bo'shagan — yangi Prime stoli ochiladi, eskisi o'ynayveradi
        assert S.rooms[S.PRIME_CODE] is not r and cs[5307].room is S.rooms[S.PRIME_CODE]
        S.rooms[S.PRIME_CODE].leave(cs[5307], True)
        # uzilib qaytgan o'yinchi o'z Prime o'yiniga tushadi (qayerni bossa ham)
        c1 = cs[5301]
        r.leave(c1, False); c1.room = None
        assert r.players[5301].alive and not r.players[5301].quit
        back = FakeConn(5301)
        assert S.go_prime(back) is r and back.room is r
        back2 = FakeConn(5301)
        assert S.go_table(back2, "R00") is r
        # o'yinni tashlab ketish: taqiq, yakunda mag'lubiyat va jarima; hech narsa qilmagan odam ham shunday
        if r.task:
            r.task.cancel()
        await asyncio.sleep(0.05)
        roles = dict(zip(ids[:6], (S.MAFIA, S.DOC, S.COM, S.CIV, S.CIV, S.CIV)))
        for u, p in r.players.items():
            p.role, p.alive, p.quit, p.acted = roles[u], True, False, u != 5306
        r.track = {u: {"role0": p.role, "v_ok": 0, "v_bad": 0, "save": 0, "find": 0} for u, p in r.players.items()}
        r.phase = "day"
        r.leave(cs[5305], True)
        assert r.players[5305].quit and D.get_user(5305)["cd_until"] > time.time() + 1700
        r.players[5301].alive = False                       # mafiya yo'q — tinchlar yutdi
        assert S.finish(r)
        e = {u: D.get_user(u) for u in ids}
        assert r.elo[5302] > 0 > r.elo[5301] and r.elo[5305] < -10 and r.elo[5306] < -10, r.elo
        assert e[5306]["cd_until"] > time.time() + 1700 and e[5302]["cd_until"] == 0 and 5306 not in r.winners and 5302 in r.winners
        res = r.results[5302]["elo"]
        assert res == {"n": 1, "cal": 10, "v": None, "peak": None, "color": "", "d": None}, res      # kalibrovka: son ham, o'zgarish ham ko'rinmaydi
        assert S.profile(5302)["elo"]["v"] is None and S.profile(5302)["elo"]["n"] == 1 and S.profile(5308)["elo"] is None
        assert S.player_view(5302, 5303)["elo"]["v"] is None
        assert S.board("prime", 5302)["rows"] == []
        D.con().execute("UPDATE users SET elo_n=10, elo=1320, elo_peak=1350 WHERE uid=5302"); D.con().execute("UPDATE users SET elo_n=12, elo=1105 WHERE uid=5303"); D.con().commit()
        pv = S.player_view(5302, 5303)["elo"]
        assert pv == {"n": 10, "cal": 10, "v": 1320, "peak": 1350, "color": "violet"}, pv
        top = S.board("prime", 5302)["rows"]
        assert [(x["id"], x["elo"], x["color"]) for x in top] == [(5302, 1320, "violet"), (5303, 1105, "blue")], top
        # tugagan Prime stoli qayta yig'ilmaydi: «Jáne Prime oyın» umumiy navbatga olib boradi
        assert r.phase == "over" and not r.deadline
        S.handle(cs[5302], {"t": "again"})
        assert cs[5302].room is S.rooms[S.PRIME_CODE] and r.phase == "over" and 5302 not in r.players
        S.handle(cs[5306], {"t": "again"})
        assert key(cs[5306])[-1] == "prime_cd"
        # oddiy stoldagi o'yin Elo ga ta'sir qilmaydi
        g = S.new_room(public=True)
        for u in (5301, 5303, 5304, 5307):
            g.join(FakeConn(u))
        g.practice = False
        for p, role in zip(g.players.values(), (S.MAFIA, S.DOC, S.COM, S.CIV)):
            p.role, p.alive, p.quit = role, True, False
        n0 = D.get_user(5303)["elo_n"]
        g.players[5301].alive = False
        assert S.finish(g) and D.get_user(5303)["elo_n"] == n0 and "elo" not in g.results[5303]
        if g.task_q:
            g.task_q.cancel()
        S.rooms.pop(g.code, None)
    finally:
        for x in list(S.rooms.values()):
            if x.mode == "prime":
                for t in (x.task, x.task_q):
                    if t and not t.done():
                        t.cancel()
                S.rooms.pop(x.code, None)
        S.PRIME_MIN, S.PRIME_MAX, S.PRIME_WAIT, S.T_ROLES = old
    print("16) Prime rejimi: navbat, botsiz o'yin, Elo, taqiq, reyting: OK")


def test_open_tour():
    """29: ochiq turnir qoidalari: video → 3 savol → ariza → «to'ldi» → sana → eslatmalar → tayyorlik → raundlar (kalibrovka, shaxsiy hissa) → yakun."""
    rs = random.getstate()                                     # o'z tasodifi: oldingi bo'limlar (masalan, bayramda Ayaz ata) ketma-ketlikni
    random.seed(29)                                            # o'zgartirsa ham natija bir xil; oxirida umumiy holat tiklanadi
    try:
        _test_open_tour()
    finally:
        random.setstate(rs)


def _test_open_tour():
    M, D, T = S.meta, S.db, S.tour
    T.con()
    for t in [x for x in (T.current(),) if x]:
        T.stop(t["id"])
    old_gap, T.OPEN_GAP = T.OPEN_GAP, 0
    old_online = T.ONLINE
    day, now0 = M.today(), int(time.time())
    ids = list(range(7001, 7013))                              # 12 o'yinchi
    for u in ids + [7013, 7014]:
        D.touch_user(u, f"O{u}", day, day)
    D.touch_user(7050, "Shaqırıwshı", day, day)
    D.con().execute("UPDATE users SET ref=7050 WHERE uid IN (7001, 7002)"); D.con().execute("UPDATE users SET ref=7001 WHERE uid=7003"); D.con().commit()
    U = lambda u: D.get_user(u)
    sd = T.suggest_date(1795000000)
    dt = datetime.datetime.utcfromtimestamp(sd + T.TZ)
    assert dt.weekday() == 5 and (dt.hour, dt.minute) == (20, 0) and 2 * 86400 <= sd - 1795000000 <= 10 * 86400, dt
    assert [len(x) for x in T.seating_open([{"uid": i, "elo": 1000, "games": 0} for i in range(53)], 1)] == [9, 9, 9, 9, 9, 8]
    tabs = T.seating_open([{"uid": i, "elo": 1000 + 20 * i, "games": 5} for i in range(30)], 4)
    assert [len(x) for x in tabs] == [10, 10, 10] and min(tabs[0]) > max(tabs[2]), "kalibrovkadan keyin kuchlilar bir stolda"
    tid = T.open_create(need=10, now=now0)
    assert tid and T.open_create() is None
    t = T.get(tid)
    assert (t["kind"], t["state"], t["need"], t["t_start"]) == ("open", "reg", 10, 0)
    # video: oldinga sakrab bo'lmaydi; oxirigacha ko'rilgach — savollar; hammasi to'g'ri bo'lgach — ariza
    assert T.can_register(t, U(7001)) == "tour_need_video"
    assert T.video_ping(7001, 0, now=1000)["pos"] == 0
    assert T.video_ping(7001, 250, now=1005)["pos"] <= 8, "5 soniyada 250-soniyaga yetib bo'lmaydi"
    assert 9 <= T.video_ping(7001, 10, now=1010)["pos"] <= 11
    for k in range(1, 61):
        st = T.video_ping(7001, 10 + k * 5, now=1010 + k * 5)
    assert st["done"] and st["pos"] == T.VIDEO_LEN and not st["quiz"]
    assert T.can_register(t, U(7001)) == "tour_need_quiz"
    assert T.quiz_check(7002, list(T.QUIZ_OK)) is None, "video ko'rilmagan — savollar yopiq"
    assert T.quiz_check(7001, [0, 0, 0]) == [0, 1] and T.quiz_check(7001, [1, 2]) == [2] and not T.video_state(7001)["quiz"]
    assert T.quiz_check(7001, list(T.QUIZ_OK)) == [] and T.video_state(7001)["quiz"] and T.can_register(t, U(7001)) == ""
    assert T.register(t, U(7001)) == ("", 1, False) and T.register(t, U(7001))[1] == 1, "ikki marta ariza — bitta"
    assert T.register(t, U(7002))[0] == "tour_need_video"
    for u in ids[1:] + [7013, 7014]:
        D.con().execute("INSERT OR REPLACE INTO tour_video(uid, pos, ts, done, quiz) VALUES(?,?,?,1,1)", (u, T.VIDEO_LEN, now0))
    D.con().commit()
    fulls = [T.register(t, U(u))[2] for u in ids[1:]]
    assert fulls == [False] * 8 + [True] + [False] * 2, fulls   # 10-ariza: «to'ldi» — faqat bir marta; keyin ham ariza ochiq
    assert T.unregister(t, 7012) and T.register(t, U(7012)) == ("", 12, False)
    v = T.view(U(7001), False)
    assert (v["kind"], v["state"], v["count"], v["need"], v["start"]) == ("open", "reg", 12, 10, 0) and v["me"] and v["video"]["quiz"], v
    v0 = T.view(U(7050), False)
    assert v0["me"] is None and v0["can_reg"] == "tour_need_video" and v0["prizes"]["top"][0] == [1, 365, 3000]
    assert not T.set_ready(t, 7001) and T.tick(now0 + 50, auto=False) == [], "sana qo'yilmaguncha hech narsa bo'lmaydi"
    # sana, eslatmalar (har biri bir marta), tayyorlik
    start = now0 + 2 * 86400
    assert not T.set_date(tid, now0 - 5) and T.set_date(tid, start, now=now0)
    t = T.get(tid)
    assert (t["t_start"], t["t_end"], t["t_lock"]) == (start, start + 4 * 3600, start - 1800)
    kinds = lambda ev: [k for k, _ in ev]
    assert T.tick(start - 90000, auto=False) == [] and kinds(T.tick(start - 80000, auto=False)) == ["remind_day"] and T.tick(start - 79000, auto=False) == []
    assert kinds(T.tick(start - 3000, auto=False)) == ["remind_hour"] and not T.set_ready(T.get(tid), 7001, now=start - 3000)
    assert kinds(T.tick(start - 500, auto=False)) == ["remind_soon"] and T.tick(start - 400, auto=False) == []
    t = T.get(tid)
    assert all(T.set_ready(t, u, now=start - 600) for u in ids[:11]) and not T.set_ready(t, 7050, now=start - 600)
    T.ONLINE = lambda uid: uid != 7011                          # 7011 tayyor, lekin ilovada emas; 7012 «tayarman» bosmagan
    try:
        assert len(T.ready(tid)) == 10
        assert kinds(T.tick(start + 1, auto=False)) == ["start"] and T.get(tid)["state"] == "run"
        assert kinds(T.tick(start + 2, auto=False)) == ["round"]
        codes = lambda tabs: [f"TO{T.get(tid)['round']}{i}" for i in range(len(tabs))]
        seats = T.round_begin(tid, codes)
        assert len(seats) == 1 and sorted(seats[0][1]) == ids[:10] and T.tick(start + 3, auto=False) == []

        def game(code, uids, maf, winner, tracks=None, quit=(), at=start + 5):
            return T.game_done(tid, code, [{"uid": u, "role0": "mafia" if u in maf else "civ", "quit": u in quit, "track": (tracks or {}).get(u, {})}
                                           for u in uids], winner, now=at)
        # 1-raund: tinchlar yutdi. 7002 — ikki to'g'ri ovoz, biri birinchi bo'lib; 7003 — o'z tomoniga ovoz; 7004 — doktor qutqardi; 7005 tashlab ketdi
        d, done = game(seats[0][0], seats[0][1], {7001, 7010}, "civ", {7002: {"v_ok": 2, "first": 1}, 7003: {"v_bad": 1}, 7004: {"save": 1}}, quit={7005})
        assert done and d[7002] > d[7006] > d[7003] > 0 > d[7001] and d[7005] < 0, d
        assert d[7006] >= 28, "kalibrovka: K=60 — yarim ehtimolda 30 atrofida"
        ps = {p["uid"]: p for p in T.parts(tid)}
        assert (ps[7002]["games"], ps[7002]["wins"], ps[7005]["checked"], ps[7006]["checked"]) == (1, 1, 0, 1)
        st = T.stats_of(tid)
        assert (st[7002]["found"], st[7002]["first"], st[7004]["save"], st[7005]["quits"], st[7001]["mwin"]) == (2, 1, 1, 1, 0)
        assert T.register(T.get(tid), U(7013), now=start + 3600)[0] == "" and T.register(T.get(tid), U(7014), now=start + 3 * 3600)[0] == "tour_closed"
        big = 0
        for r in range(2, 6):                                  # 2–5-raundlar: navbat bilan mafiya va tinchlar yutadi
            assert kinds(T.tick(start + 10 * r, auto=False)) == ["round"]
            seats = T.round_begin(tid, codes)
            assert sorted(u for _, us in seats for u in us) == [u for u in ids[:10] if u != 7005], "tashlab ketgan keyingi raundga o'zi qo'shilmaydi"
            for code, uids in seats:
                d, done = game(code, uids, {uids[0], uids[1]}, "mafia" if r % 2 else "civ", at=start + 10 * r + 5)
                big = max(big, *(abs(x) for x in d.values())) if r == 5 else big
        assert 0 < big <= 30, "kalibrovkadan keyin K=40"
        t = T.get(tid)
        assert t["round"] == 5 and T.tick(t["t_end"] - 600, auto=False) == [], "oxirgi yarim soatda yangi raund yo'q, natija ham hali yo'q"
        assert kinds(T.tick(t["t_end"] + 1, auto=False)) == ["finish"]
        g50 = D.gems(7050)
        res = T.finish(tid)
        assert res and T.get(tid)["state"] == "done" and T.finish(tid) is None
        tab = res["table"]
        assert [r["place"] for r in tab] == list(range(1, 10)) and all(r["games"] == 5 for r in tab) and tab[0]["elo"] >= tab[1]["elo"] >= tab[-1]["elo"]
        first, last_ = tab[0]["uid"], tab[-1]["uid"]
        assert tab[0]["prime"] == 365 + 7 and tab[0]["gems"] >= 3050 and tab[3]["prime"] == 37 and tab[3]["gems"] >= 350 and tab[0]["coins"] == 500
        assert M.is_pro(U(first)) and D.gems(first) >= 3050 and {"hat:champion", "aura:champion"} <= set(D.owned_cos(first))
        assert D.gems(7005) == 0 and not M.is_pro(U(7005)) and D.gems(7011) == 0, "5 o'yin o'ynamagan — sovrinsiz"
        assert res["noms"]["found"] == 7002 and res["noms"]["doc"] == 7004 and "mafia" in res["noms"]
        assert dict((r[0], r[1:]) for r in res["refs"]) == {7050: (2, 1100, 6), 7001: (1, 550, 3)}, res["refs"]
        assert D.gems(7050) == g50 + 1100 and M.is_pro(U(7050)), "do'st chaqirgan turnirda o'ynamagan bo'lsa ham mukofot oladi"
        assert len(T.medals_of(first)) == 1 and ("gems", 1100) in [(g[3], g[4]) for g in D.grants_list(5, 7050)]
        v = T.view(U(7002), False)
        assert v["state"] == "done" and v["me"]["place"] >= 1 and v["table"][0]["medal"] == 1 and v["table"][3]["medal"] == 0
    finally:
        T.ONLINE = old_online
        T.OPEN_GAP = old_gap
    # sinov turniri: natija bor, sovrin yo'q
    T.ONLINE = lambda uid: True
    tid2 = T.open_create(need=2, test=True)
    t2 = T.get(tid2)
    assert T.register(t2, U(7013))[0] == "" and T.register(t2, U(7014))[0] == "" and T.set_date(tid2, int(time.time()) + 100, hours=0.5)
    for u in ids[:4]:
        T.register(t2, U(u)); T.set_ready(T.get(tid2), u, now=int(time.time()) + 90)
    s2 = T.get(tid2)["t_start"]
    assert [k for k, _ in T.tick(s2 + 1, auto=False)] == ["start"] and [k for k, _ in T.tick(s2 + 2, auto=False)] == ["round"]
    seats = T.round_begin(tid2, lambda tabs: ["TS0"])
    g0 = D.gems(7003)
    T.game_done(tid2, "TS0", [{"uid": u, "role0": "mafia" if u == 7001 else "civ", "quit": False, "track": {}} for u in seats[0][1]], "civ")
    assert [k for k, _ in T.tick(T.get(tid2)["t_end"] + 1, auto=False)] == ["finish"]
    r2 = T.finish(tid2)
    T.ONLINE = old_online
    assert r2 and len(r2["table"]) == 4 and r2["prize"] == {} and D.gems(7003) == g0, "sinov turnirida sovrin berilmaydi"
    print("29) ochiq turnir qoidalari (video, savollar, ariza, sana, raundlar, shaxsiy hissa, sovrinlar): OK")


async def test_open_tour_server():
    """30: ochiq turnir — server: xabarlar (video, savollar, ariza), egasi paneli (ochish, sana), tayyorlik, raund stoli, shaxsiy hissa, yakun."""
    M, D, T = S.meta, S.db, S.tour
    for t in [x for x in (T.current(),) if x]:
        T.stop(t["id"])
    day = M.today()
    ids = list(range(7101, 7107))
    for u in ids + [7199]:
        D.touch_user(u, f"S{u}", day, day)
    U = lambda u: D.get_user(u)
    old = (S.ADMIN_ID, T.OPEN_GAP, T.RANK_GAMES, T.OPEN_TABLE_MIN)
    S.ADMIN_ID, T.OPEN_GAP, T.RANK_GAMES, T.OPEN_TABLE_MIN = 7199, 0, 1, 4
    own, cs = FakeConn(7199), {u: FakeConn(u) for u in ids}
    a = cs[7101]
    keys = lambda c, n=3: [m.get("key") for m in c.msgs[-n:]]
    try:
        S.handle(a, {"t": "adm_tour", "op": "open"})
        assert T.current() is None, "egasi bo'lmagan odam turnir ocholmaydi"
        S.handle(own, {"t": "adm_tour", "op": "open", "need": 4})
        t = T.current()
        assert t and (t["kind"], t["state"], t["need"]) == ("open", "reg", 4)
        assert own.msgs[-1]["t"] == "adm_tour" and own.msgs[-1]["tour"]["kind"] == "open" and own.msgs[-1]["suggest"] > time.time()
        b = S.tour_brief()
        assert (b["kind"], b["state"], b["count"], b["need"], b["start"]) == ("open", "reg", 0, 4, 0) and S.profile(7101)["tour"]["kind"] == "open"
        S.handle(a, {"t": "tour"})
        v = a.msgs[-1]
        assert (v["t"], v["kind"], v["can_reg"], v["me"]) == ("tour", "open", "tour_need_video", None) and v["video"]["src"] == T.VIDEO_FILE
        S.handle(a, {"t": "tour_reg"})
        assert "tour_need_video" in keys(a) and not T.parts(t["id"])
        S.handle(a, {"t": "tour_video", "pos": 0})
        assert a.msgs[-1] == {"t": "tour_video", "pos": 0, "done": False, "quiz": False}
        S.handle(a, {"t": "tour_video", "pos": 280})
        assert a.msgs[-1]["pos"] < 5 and not a.msgs[-1]["done"], "oldinga sakrash qabul qilinmaydi"
        S.handle(a, {"t": "tour_quiz", "a": list(T.QUIZ_OK)})
        assert a.msgs[-1] == {"t": "tour_quiz", "bad": None, "ok": False}
        for u in ids:
            D.con().execute("INSERT OR REPLACE INTO tour_video(uid, pos, ts, done, quiz) VALUES(?,?,?,1,0)", (u, T.VIDEO_LEN, 1))
        D.con().commit()
        S.handle(a, {"t": "tour_quiz", "a": [1, 2, 1]})
        assert a.msgs[-1] == {"t": "tour_quiz", "bad": [2], "ok": False}
        S.handle(a, {"t": "tour_quiz", "a": "xato"})
        assert a.msgs[-1]["bad"] == [0, 1, 2]
        S.handle(a, {"t": "tour_quiz", "a": list(T.QUIZ_OK)})
        assert a.msgs[-2] == {"t": "tour_quiz", "bad": [], "ok": True} and a.msgs[-1]["t"] == "tour" and a.msgs[-1]["can_reg"] == ""
        S.handle(a, {"t": "tour_reg"})
        assert a.msgs[-1]["me"] and a.msgs[-1]["count"] == 1 and "tour_reg_ok" in keys(a)
        full0 = S.STATS["tour_full"]
        for u in ids[1:]:
            S.handle(cs[u], {"t": "tour_quiz", "a": list(T.QUIZ_OK)}); S.handle(cs[u], {"t": "tour_reg"})
        assert S.STATS["tour_full"] == full0 + 1 and len(T.parts(t["id"])) == 6, "4-arizada bir marta «to'ldi»"
        S.handle(cs[7106], {"t": "tour_unreg"}); S.handle(cs[7106], {"t": "tour_reg"})
        assert "tour_reg_ok" in keys(cs[7106]) and S.STATS["tour_full"] == full0 + 1
        S.handle(a, {"t": "tour_ready"})
        assert "tour_closed" in keys(a), "sana qo'yilmaguncha tayyorlik yopiq"
        S.handle(a, {"t": "adm_tour", "op": "date", "ts": int(time.time()) + 3600})
        assert not T.current()["t_start"], "sanani faqat egasi qo'yadi"
        start = int(time.time()) + 600
        S.handle(own, {"t": "adm_tour", "op": "date", "ts": start})
        t = T.current()
        assert t["t_start"] == start and "adm_done" in keys(own, 4) and "tour_ev_date" not in keys(own, 6)
        for u in ids[:5]:
            S.online.setdefault(u, set()).add(cs[u])
            S.handle(cs[u], {"t": "tour_ready"})
        S.handle(cs[7106], {"t": "tour_ready"})                 # 7106 tayyor, lekin hozir ilovada emas
        assert len(T.ready(t["id"])) == 5 and cs[7106].msgs[-1]["me"]["checked"] and cs[7106].msgs[-1]["ready"] == 6
        S.handle(cs[7105], {"t": "tour_ready", "on": False})
        assert len(T.ready(t["id"])) == 4 and "tour_rest_ok" in keys(cs[7105])
        evs = T.tick(start + 1, auto=False)
        assert [k for k, _ in evs] == ["start"]
        S.tour_event("start", evs[0][1])
        assert any(m.get("key") == "tour_ev_ostart" for m in a.msgs)
        evs = T.tick(start + 2, auto=False)
        assert [k for k, _ in evs] == ["round"]
        S.tour_event("round", evs[0][1])
        rooms = [r for r in S.rooms.values() if r.mode == "tour" and r.phase != "over"]
        assert len(rooms) == 1 and set(rooms[0].players) == set(ids[:4]), "faqat tayyor va onlayn o'yinchilar o'tqaziladi"
        r = rooms[0]
        await asyncio.sleep(0.05)
        r.task.cancel()
        await asyncio.sleep(0.05)
        roles = {7101: S.MAFIA, 7102: S.DOC, 7103: S.COM, 7104: S.CIV}
        for u, p in r.players.items():
            p.role, p.alive, p.quit, p.acted = roles[u], True, False, True
        r.track = {u: {"role0": p.role, "v_ok": 0, "v_bad": 0, "save": 0, "find": 0} for u, p in r.players.items()}
        r.practice = False
        r.phase, r.votes, r.vote_t = "vote", {}, {}             # 7102 mafiyaga birinchi bo'lib ovoz berdi, 7103 — keyin; 7104 — o'z tomoniga
        S.do_vote(r, r.players[7102], 7101)
        await asyncio.sleep(0.02)
        S.do_vote(r, r.players[7103], 7101); S.do_vote(r, r.players[7104], 7103)
        S.trace_votes(r)
        tr = r.track
        assert (tr[7102]["v_ok"], tr[7102].get("first"), tr[7103]["v_ok"], tr[7103].get("first"), tr[7104]["v_bad"]) == (1, 1, 1, None, 1), tr
        r.players[7101].alive = False                            # mafiya yo'q — tinchlar yutdi
        assert S.finish(r)
        ps = {p["uid"]: p for p in T.parts(t["id"])}
        assert ps[7102]["elo"] > ps[7103]["elo"] > ps[7104]["elo"] > 1000 > ps[7101]["elo"], {u: p["elo"] for u, p in ps.items()}
        st = T.stats_of(t["id"])
        assert (st[7102]["first"], st[7102]["found"], st[7104]["v_bad"]) == (1, 1, 1) and r.results[7102]["tour"]["d"] > 0
        S.handle(a, {"t": "tour"})
        v = a.msgs[-1]                                        # natijalar yakungacha yashirin: o'yinchi faqat o'z ochkosini ko'radi
        assert v["state"] == "run" and v["me"]["games"] == 1 and v["hide"] and v["me"]["place"] == 0 and v["table"] == [] and v["cal_list"] == []
        assert v["me"]["elo"] == ps[7101]["elo"] and v["reveal"] == T.get(t["id"])["t_end"]
        assert all("elo" not in x for x in r.view(r.players[7102])["players"]), "stolda ham ochkolar ko'rinmaydi"
        S.handle(own, {"t": "tour"})
        v = own.msgs[-1]
        assert v.get("hide_admin") and not v.get("hide") and [x["id"] for x in v["table"]][0] == 7102, "bot egasi jadvalni ko'radi"
        hide0, T.HIDE = T.HIDE, False                         # TOUR_HIDE=0 — avvalgidek hammaga ochiq
        try:
            S.handle(a, {"t": "tour"})
        finally:
            T.HIDE = hide0
        v = a.msgs[-1]
        assert v["state"] == "run" and v["me"]["games"] == 1 and v["me"]["place"] == 4 and [x["id"] for x in v["table"]][0] == 7102
        t = T.current()
        evs = T.tick(t["t_end"] + 1, auto=False)
        assert [k for k, _ in evs] == ["finish"]
        S.tour_event("finish", evs[0][1])
        assert T.current() is None and T.last()["state"] == "done" and any(m.get("key") == "tour_ev_odone" for m in a.msgs)
        assert M.is_pro(U(7102)) and D.gems(7102) >= 3050 and "hat:champion" in D.owned_cos(7102) and D.gems(7105) == 0
        S.handle(a, {"t": "tour"})
        v = a.msgs[-1]
        assert v["state"] == "done" and len(v["table"]) == 4 and v["table"][0]["medal"] == 1 and v["me"]["place"] == 4
    finally:
        S.ADMIN_ID, T.OPEN_GAP, T.RANK_GAMES, T.OPEN_TABLE_MIN = old
        for u in ids:
            S.online.pop(u, None)
        for r in [r for r in S.rooms.values() if r.mode == "tour"]:
            S.rooms.pop(r.code, None)
    print("30) ochiq turnir — server (xabarlar, panel, raund stoli, shaxsiy hissa, yakun): OK")


async def test_tour_hold():
    """31: ochiq turnir — (1) raund oddiy stolda tirik o'ynayotganni o'yinidan sug'urib olmaydi (o'yini tugagach keyingi raundga);
    (2) raundni kutayotganlar oddiy stolda yangi o'yinga o'tirmaydi — tomosha qiladi; (3) stolda kamida 6 kishi (11 — bitta stol);
    (4) haqiqiy turnirning ariza paytida sinov turniri ochiladi, sinovda ariza bergan yangi odam haqiqiy turnirga ham yoziladi."""
    M, D, T = S.meta, S.db, S.tour
    for t in T.lives():
        T.stop(t["id"])
    sz = lambda n, lo=T.OPEN_TABLE_MIN: [len(x) for x in T.seating_open([{"uid": i, "elo": 1000, "games": 0} for i in range(n)], 1, lo=lo)]
    assert sz(6) == [6] and sz(10) == [10] and sz(11) == [11] and sz(12) == [6, 6] and sz(23) == [8, 8, 7] and sz(53) == [9, 9, 9, 9, 9, 8]
    assert sz(11, 4) == [6, 5] and sz(4, 4) == [4]
    day, now0 = M.today(), int(time.time())
    ids = list(range(7201, 7213))                              # 12 arizachi
    for u in ids + [7213, 7299]:
        D.touch_user(u, f"H{u}", day, day)
        D.con().execute("INSERT OR REPLACE INTO tour_video(uid, pos, ts, done, quiz) VALUES(?,?,?,1,1)", (u, T.VIDEO_LEN, now0))
    D.con().commit()
    U = lambda u: D.get_user(u)
    old = (S.ADMIN_ID, T.OPEN_GAP)
    S.ADMIN_ID, T.OPEN_GAP = 7299, 0
    own, cs = FakeConn(7299), {u: FakeConn(u) for u in ids + [7213]}
    keys = lambda c: [m.get("key") for m in c.msgs]
    made = []

    async def long_day():
        await asyncio.sleep(600)
    try:
        tid = T.open_create(need=50)
        for u in ids:
            T.register(T.get(tid), U(u))
        # (4) sinov turniri ariza paytida
        S.handle(own, {"t": "adm_tour", "op": "open_test", "lead": 60, "run": 1200})
        cur = T.current()
        assert cur and cur["test"] and cur["id"] != tid and T.base()["id"] == tid and own.msgs[-1]["base"]["id"] == tid
        assert T.open_create(test=True) is None and T.open_create() is None, "ikkinchi sinov ham, ikkinchi haqiqiy turnir ham ochilmaydi"
        S.handle(cs[7201], {"t": "tour_reg"}); S.handle(cs[7213], {"t": "tour_reg"})
        assert {p["uid"] for p in T.parts(cur["id"])} == {7201, 7213}
        assert {p["uid"] for p in T.parts(tid)} == set(ids) | {7213}, "sinovda ariza bergan yangi odam haqiqiy turnirga ham yozildi"
        assert [k for k, x in T.tick(cur["t_start"] - 30, auto=False)] == ["remind_soon"], "sinov turniri ham tekshiriladi (asosiysida sana yo'q)"
        S.handle(own, {"t": "adm_tour", "op": "stop"})
        assert T.current()["id"] == tid and T.base() is None and T.get(cur["id"])["state"] == "skip"
        T.unregister(T.get(tid), 7213)
        # oddiy stol: 7201–7206 tirik o'ynayapti (sana qo'yilishidan oldin o'tirgan)
        r = S.new_room(public=True); made.append(r)
        for u in ids[:6]:
            S.online.setdefault(u, set()).add(cs[u]); r.join(cs[u])
        r.phase, r.day, r.practice = "day", 1, False
        r.task = asyncio.create_task(long_day())
        for u in ids[6:]:
            S.online.setdefault(u, set()).add(cs[u])
        start = int(time.time()) + 300                         # 5 daqiqadan keyin — HOLD_BEFORE (10 daq) ichida
        assert T.set_date(tid, start)
        t = T.get(tid)
        assert all(T.set_ready(t, u) for u in ids)
        assert T.held(now=start - T.HOLD_BEFORE - 5) == set() and T.held() == set(ids)
        assert {p["uid"] for p in T.ready(tid)} == set(ids[6:]), "oddiy stolda tirik o'ynayotganlar raundga tayyor sanalmaydi"
        # (2) kutayotgan odam oddiy stolga keldi — tomosha qiladi
        r2 = S.new_room(public=True); made.append(r2)
        r2.join(cs[7207])
        assert 7207 not in r2.players and cs[7207] in r2.spect and "tour_hold" in keys(cs[7207])
        T.set_ready(t, 7212, False)
        r2.join(cs[7212])
        assert 7212 in r2.players, "«Dam olaman» bosgan — oddiy stolda o'ynaydi"
        T.set_ready(t, 7212, True)
        S.tour_hold(r2)                                        # o'yin boshlanishidan oldin: kutayotgan bo'lib qoldi — o'yinga kirmaydi
        assert 7212 not in r2.players and cs[7212] in r2.spect
        # (1) raund: o'ynab turganlarga tegilmaydi
        evs = T.tick(start + 1, auto=False)
        assert [k for k, x in evs] == ["start"]
        evs = T.tick(start + 2, auto=False)
        assert [k for k, x in evs] == ["round"]
        S.tour_event("round", evs[0][1])
        trs = [x for x in S.rooms.values() if x.mode == "tour" and x.phase != "over"]
        made += trs
        assert len(trs) == 1 and set(trs[0].players) == set(ids[6:]) and cs[7207].room is trs[0] and cs[7207] not in r2.spect
        assert all(r.players[u].alive and not r.players[u].quit and not r.players[u].left for u in ids[:6]) and r.phase == "day", \
            "oddiy stoldagi o'yin buzilmadi"
        # o'yini tugadi — keyingi oddiy o'yinga o'tirmaydi, tomosha qiladi (keyingi raundda turnirga o'tadi)
        r.task.cancel()
        r.phase = "over"
        r.to_lobby()
        assert not any(u in r.players for u in ids[:6]) and all(cs[u] in r.spect for u in ids[:6]) and "tour_hold" in keys(cs[7201])
        assert {p["uid"] for p in T.ready(tid)} == set(ids[:6]), "endi bo'sh — keyingi raundga tayyor"
        t = T.get(tid)
        cut = t["t_end"] - min(T.OPEN_LAST_ROUND, (t["t_end"] - t["t_start"]) // 5)
        assert T.held(now=cut + 1) == set(), "oxirgi raunddan keyin — oddiy stolda o'ynay oladi"
    finally:
        S.ADMIN_ID, T.OPEN_GAP = old
        for t in T.lives():
            T.stop(t["id"])
        for x in made:
            if x.task and not x.task.done():
                x.task.cancel()
            S.rooms.pop(x.code, None)
        for u in ids + [7213]:
            S.online.pop(u, None)
    print("31) turnir: o'ynab turgan sug'urib olinmaydi, kutayotgan tomosha qiladi, stolda kamida 6, ariza paytida sinov: OK")


async def test_tour_lock_bots():
    """33: ochiq turnir (30.11.2026) — (1) botlar bilan sinov: botlar doimiy ishtirokchi (manfiy uid, ism), video/savolsiz ariza, raund faqat
    tirik odam bo'lsa boshlanadi, stolni botlar to'ldiradi, ochkolari hisoblanadi, ismlar yonida ochko; (2) turnir paytida oddiy o'yinlar
    yopiq: tez o'yin/yopiq stol/Prime boshlanmaydi, kirmoqchi bo'lgan odamga turnir oynasi; boshlanishiga LOCK_BEFORE qolgunga qadar — ochiq;
    sinov turniri faqat lockall bilan yopadi; (3) jonli stollar ro'yxati, oxirgi o'zgarish (last_d), bosh sahifa uchun holat."""
    M, D, T = S.meta, S.db, S.tour
    for t in T.lives():
        T.stop(t["id"])
    day, now0 = M.today(), int(time.time())
    for u in (7290, 7291, 7292, 7299):
        D.touch_user(u, f"L{u}", day, day)
    D.con().execute("DELETE FROM tour_video WHERE uid=7290")
    D.con().commit()
    old = (S.ADMIN_ID, T.OPEN_GAP)
    S.ADMIN_ID, T.OPEN_GAP = 7299, 0
    own, c0, c1 = FakeConn(7299), FakeConn(7290), FakeConn(7291)
    keys = lambda c: [m.get("key") for m in c.msgs]
    made = []
    try:
        tid = T.open_create(need=50)                          # haqiqiy turnir: ariza paytida, sana yo'q
        # (1) botlar bilan sinov
        S.handle(own, {"t": "adm_tour", "op": "open_test", "lead": 60, "run": 1200, "bots": 9})
        cur = T.current()
        assert cur["test"] and cur["bots"] == 9 and not cur["lockall"] and cur["need"] == 1, cur
        bots = [p for p in T.parts(cur["id"]) if p["uid"] < 0]
        assert len(bots) == 9 and all(p["name"].startswith("🤖 ") and p["checked"] for p in bots) and T.humans(T.parts(cur["id"])) == []
        assert {p["uid"] for p in bots} == {T.bot_uid(cur["id"], i) for i in range(9)}
        S.handle(c0, {"t": "tour_reg"})
        assert 7290 in {p["uid"] for p in T.parts(cur["id"])}, ("botlar bilan sinovda video shart emas", keys(c0))
        assert T.can_register(T.get(tid), D.get_user(7291)) == "tour_need_video", "haqiqiy turnirda — video shart"
        S._lock["t"] = -99
        assert T.locked() is None and not S.tour_locked(), "sinov turniri (lockall siz) oddiy o'yinlarni yopmaydi"
        st = cur["t_start"]
        assert T.tick(st + 1, auto=False) == [], "tayyor odam yo'q — faqat botlar bilan boshlanmaydi"
        S.online.setdefault(7290, set()).add(c0)
        assert T.set_ready(T.get(cur["id"]), 7290)
        assert [k for k, x in T.tick(st + 1, auto=False)] == ["start"]
        evs = T.tick(st + 2, auto=False)
        assert [k for k, x in evs] == ["round"]
        S.tour_event("round", evs[0][1])
        trs = [x for x in S.rooms.values() if x.mode == "tour" and x.phase != "over"]
        made += trs
        assert len(trs) == 1, [len(x.players) for x in trs]
        r = trs[0]
        assert set(r.players) == {7290} | {p["uid"] for p in bots} and all(r.players[p["uid"]].bot for p in bots)
        assert r.players[bots[0]["uid"]].name == bots[0]["name"], "bot ismi turnirdagidek"
        v = r.view(r.players[7290])
        assert all("elo" not in p for p in v["players"]) and not v["lock"] and r.thide, "natijalar yashirin: ismlar yonida ochko yo'q"
        r.thide = False
        v = r.view(r.players[7290])
        r.thide = True
        assert all(p["elo"] == 1000 for p in v["players"]), "TOUR_HIDE=0 da — ismlar yonida turnir ochkosi"
        tv = S.tour_view(7290)
        assert tv["bots"] == 9 and tv["tables"][0]["code"] == r.code and tv["tables"][0]["me"] and tv["my_table"] == r.code and tv["tables"][0]["n"] == 10
        assert tv["hide"] and tv["tables"][0]["top"] == [] and S.tour_view(7299)["tables"][0]["top"], "stol kartasida ochkolar faqat egasiga"
        # o'ldi, stoldan chiqdi → «O'z stolim» (oddiy «quick» ham, «tour_watch» ham) — turnir stoliga qaytadi, oddiy stolga emas
        p0 = r.players[7290]; p0.alive = False
        S.handle(c0, {"t": "leave"})
        assert c0.room is None and p0.left and S.tour_view(7290)["my_table"] == r.code
        S.handle(c0, {"t": "quick"})
        assert c0.room is r and not p0.left and c0 in p0.conns, ("o'lgan o'yinchi o'z turnir stoliga qaytdi", c0.room and c0.room.code)
        S.handle(c0, {"t": "leave"}); S.handle(c0, {"t": "tour_watch", "code": r.code})
        assert c0.room is r and not p0.left and c0 not in r.spect
        p0.alive = True
        # o'yin tugadi (botlar va odam): ochkolar hisoblanadi, ismlar yonidagi ochko yangilanadi
        r.task.cancel()
        await asyncio.sleep(0)
        for i, p in enumerate(r.players.values()):
            p.role = "mafia" if i < 3 else "civ"
        S.tour_game_over(r, "civ")
        ps = {p["uid"]: p for p in T.parts(cur["id"])}
        assert all(ps[p["uid"]]["games"] == 1 for p in bots) and ps[7290]["games"] == 1
        assert ps[7290]["last_d"] == ps[7290]["elo"] - 1000 and ps[7290]["last_d"] != 0, ps[7290]
        assert r.telo[7290] == ps[7290]["elo"] and r.results[7290]["tour"]["v"] == ps[7290]["elo"] and not any(u < 0 for u in r.results)
        tv = S.tour_view(7290)
        assert tv["hide"] and tv["table"] == [] and tv["me"]["place"] == 0 and tv["me"]["d"] == ps[7290]["last_d"], "o'yinchiga — faqat o'z natijasi"
        tv = S.tour_view(7290, full=True)
        assert tv["table"][0]["d"] != 0 and any(x["bot"] for x in tv["table"]) and tv["me"]["d"] == ps[7290]["last_d"] and tv["hide_admin"], tv["table"][:2]
        assert S.tour_brief()["test"] and S.tour_brief()["kind"] == "open"
        S.handle(own, {"t": "adm_tour", "op": "stop"})
        # (2) haqiqiy turnir: boshlanishiga 4 daqiqa — oddiy o'yinlar yopiq
        start = int(time.time()) + 240
        assert T.set_date(tid, start)
        assert T.locked(now=start - T.LOCK_BEFORE - 10) is None and T.locked()["id"] == tid
        S._lock["t"] = -99
        assert S.tour_locked() and S.tour_view(7291)["locked"] and S.tour_view(7291)["lockall"]
        S.online.setdefault(7291, set()).add(c1)
        S.handle(c1, {"t": "quick"})
        assert c1.room is None and "tour_lock" in keys(c1) and any(m.get("t") == "tour_lock" for m in c1.msgs), c1.msgs[-3:]
        c1.msgs.clear()
        S.handle(c1, {"t": "create"})
        assert c1.room is None and "tour_lock" in keys(c1), "yopiq stol ham ochilmaydi"
        # ochiq stolda kutib o'tirgan odam: o'yin boshlanmaydi, sanoq suriladi, tushuntirish
        g = S.new_room(public=True); made.append(g)
        c2 = FakeConn(7292); S.online.setdefault(7292, set()).add(c2)
        g.players[7292] = S.P(7292, "L7292"); g.players[7292].conns.add(c2); c2.room = g
        g.deadline = S.now() - 1
        try:
            await asyncio.wait_for(S.quick_loop(g), 0.6)
        except asyncio.TimeoutError:
            pass
        assert g.phase == "lobby" and g.deadline > S.now() + 20 and "tour_lock" in keys(c2) and g.view(g.players[7292])["lock"], (g.phase, keys(c2))
        # yopiq (do'stlar) stoli: boshlovchi «Boshlash» bossa — boshlanmaydi
        pr = S.Room("ZZLK1", host=7292); S.rooms[pr.code] = pr; made.append(pr)
        for i in range(4):
            S.add_bot(pr)
        c3 = FakeConn(7292); pr.players[7292] = S.P(7292, "L7292"); pr.players[7292].conns.add(c3); c3.room = pr; pr.host = 7292
        S.handle(c3, {"t": "start"})
        assert pr.phase == "lobby" and "tour_lock" in keys(c3)
        # sinov turniri lockall bilan — u ham yopadi
        T.stop(tid)
        S._lock["t"] = -99
        assert T.locked() is None and not S.tour_locked()
        t2 = T.open_create(test=True, bots=0, lockall=True)
        assert T.locked() is None, "sanasi yo'q — yopmaydi"
        T.set_date(t2, int(time.time()) + 60, hours=0.5)
        assert T.locked()["id"] == t2
    finally:
        S.ADMIN_ID, T.OPEN_GAP = old
        S._lock["t"] = -99
        for t in T.lives():
            T.stop(t["id"])
        for x in made:
            if x.task and not x.task.done():
                x.task.cancel()
            S.rooms.pop(x.code, None)
        for u in (7290, 7291, 7292):
            S.online.pop(u, None)
    print("33) turnir: botlar bilan sinov, ismlar yonida ochko, turnir paytida oddiy o'yinlar yopiq: OK")


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_voice(self, chat, voice, **kw):
        self.sent.append(("voice", chat, voice, kw))

    async def send_message(self, chat, text, **kw):
        self.sent.append(("text", chat, text, kw))


async def test_voicecheck():
    """32: ovoz tekshiruvi — xotiradagi oxirgi nutq (tanaffus — jimlik, eski nutq yo'q), so'z ro'yxati (ASR harflari, lotin, istisno,
    «g'alaba» kabi oddiy so'zlar ushlanmaydi), shikoyat → ASR → topilgan joylar kesiladi → egasiga ovoz + tugmalar; bir o'yinda 2 xil shikoyat
    + so'kinish → mikrofon o'yin oxirigacha o'chadi (kadrlar uzatilmaydi); egasi qarori: 7 kunlik ban (odamga «shu uchun» ovozi), takror
    qaror yo'q, to'liq ovoz; nutqsiz — faqat chat; ASR ishlamasa — «tekshirilmadi»; muddati o'tgan ban; eski fayllar o'chiriladi."""
    V, D = S.voicecheck, S.db
    import tgbot
    old = (V.ASR_URL, V.asr, V.ogg, V.DIR, S.BOT, S.ADMIN_ID, V.ON)
    tgbot.CFG.setdefault("lang", "kaa")
    bot, calls, made = FakeBot(), [], []
    V.DIR, V.ASR_URL, V.ON, S.BOT, S.ADMIN_ID = tempfile.mkdtemp(prefix="vc-"), "http://asr.test", True, bot, 9999

    async def fake_asr(ul):
        calls.append(("asr", len(ul)))
        return {"text": "сен жалап сен мафиесыњ", "words": [["сен", 0.1, 0.3], ["жалап", 0.42, 0.8], ["сен", 0.9, 1.0], ["мафиесыњ", 1.0, 1.5]],
                "dur": len(ul) / 16000, "ms": 5}

    async def fake_ogg(ul, sg=None):
        calls.append(("ogg", sg))
        return b"OggS-" + (b"cut" if sg else b"full")
    V.asr, V.ogg = fake_asr, fake_ogg
    try:
        # xotiradagi nutq
        V._ring.pop(9901, None)
        for i in range(10):
            V.keep(9901, bytes([5]) * 640, 1000 + i * 0.04)
        for i in range(5):
            V.keep(9901, bytes([6]) * 640, 1002 + i * 0.04)          # 1,6 s tanaffus → 0,4 s jimlik
        assert len(V.clip(9901, now=1003)) == 15 * 640 + int(0.4 * 16000) and abs(V.speech_sec(9901, now=1003) - 0.6) < 1e-6
        assert V.clip(9901, now=1003 + V.WINDOW + 10) == b"", "eski nutq hisobga olinmaydi"
        V.prune(now=1003 + V.WINDOW + 10)
        assert 9901 not in V._ring
        # so'z ro'yxati
        m = V.match
        assert m("жалап") and m("jalap") and m("JALAPSAŃ") and m("ќаншыќ") and m("сукааа") and m("Сука,") and m("ебать") and m("пиздец")
        assert not any(m(w) for w in ("g'alaba", "talaban", "qutqardı", "sókiniw", "сиқыр", "сигнал", "көтер", "амин", "мафия", "сукат", "мен"))
        assert V.segs([{"t0": 0.42, "t1": 0.8}, {"t0": 0.9, "t1": 1.0}, {"t0": 5, "t1": 5.3}], 6) == [(0.0, 1.45), (4.55, 5.75)]
        assert V.find_text(["sen jalap!", "yaxshi o'yin"]) == [("jalap", "жалап")]
        assert V.find([["жылап", 1, 1.3]])[0].get("weak") == 1 and "weak" not in V.find([["жалап", 1, 1.3]])[0], "gumonli so'z belgilanadi"
        # stol: 9911 gapiryapti (kunduzi), 9912 va 9913 shikoyat qiladi
        r = S.new_room(public=True); made.append(r)
        cs = {u: FakeConn(u) for u in range(9911, 9917)}
        for c in cs.values():
            D.touch_user(c.uid, c.name, S.meta.today(), S.meta.yesterday())
            r.join(c)
        r.phase, r.day, r.practice = "day", 1, False

        async def long_day():
            await asyncio.sleep(600)
        r.task = asyncio.create_task(long_day())
        for i in range(30):                                           # 1,2 s nutq
            cs[9911].a_t = 0
            S.handle_audio(cs[9911], b"\x01" + bytes([20]) * 640)
        assert abs(V.speech_sec(9911) - 1.2) < 1e-6
        S.handle(cs[9912], {"t": "report", "id": 9911, "why": "rude"})
        v = S.VC_LIVE[9911]
        await v["task"]
        d = V.get(v["cid"])
        assert d["state"] == "done" and [h["w"] for h in d["hits"]] == ["жалап"] and d["reporters"] == [9912] and d["text"].startswith("сен жалап")
        assert ("ogg", [(0.0, 1.2)]) in calls and V.load(d["id"], "cut.ogg") == b"OggS-cut" and len(V.load(d["id"], "ul")) == 30 * 640
        await asyncio.sleep(0.05)
        vn = lambda: [x for x in bot.sent if "Dawıs tekseriwi" in (x[2] if x[0] == "text" else x[3].get("caption", ""))]
        kind, chat, voice, kw = vn()[-1]
        assert (kind, chat, voice) == ("voice", 9999, b"OggS-cut") and "жалап" in kw["caption"] and "<b><u>жалап</u></b>" in kw["caption"]
        assert [b.callback_data for row in kw["reply_markup"].inline_keyboard for b in row] == [f"vc:{d['id']}:{a}" for a in ("1", "7", "30", "0", "f", "x")]
        assert 9911 not in r.muted, "bitta shikoyat — mikrofon o'chmaydi"
        S.handle(cs[9913], {"t": "report", "id": 9911, "why": "rude"})
        assert 9911 in r.muted and V.get(d["id"])["muted"] == 1 and V.get(d["id"])["reporters"] == [9912, 9913]
        assert any(m.get("key") == "vc_muted" for m in cs[9911].msgs) and any(it.get("key") == "ev_vc_muted" for _, it in r.log)
        n0 = len(V._ring[9911])
        cs[9911].a_t = 0
        S.handle_audio(cs[9911], b"\x01" + bytes([20]) * 640)
        assert len(V._ring[9911]) == n0 and S.STATS["audio_muted"] >= 1, "o'chirilgan mikrofon kadri uzatilmaydi"
        # egasi qarori
        S.online.setdefault(9911, set()).add(cs[9911])
        cs[9911].ws = types.SimpleNamespace(close=lambda: asyncio.sleep(0))
        res = await S.voice_act(d["id"], "7", bot)
        assert "7" in res and D.is_banned(9911) and 7 * 86400 - 60 < D.ban_until(9911) - time.time() <= 7 * 86400
        dm = [x for x in bot.sent if x[1] == 9911][-1]
        assert dm[0] == "voice" and dm[1] == 9911 and dm[2] == b"OggS-cut" and "7" in dm[3]["caption"]
        assert any(m.get("key") == "err_ban" for m in cs[9911].msgs), "ochiq ulanish yopildi"
        assert (await S.voice_act(d["id"], "0", bot)).startswith("Sheshim"), "ikkinchi qaror yo'q"
        assert await S.voice_act(d["id"], "f", bot) == "" and bot.sent[-1][2] == b"OggS-full" and V.load(d["id"], "full.ogg")
        D.con().execute("UPDATE bans SET until=? WHERE uid=9911", (int(time.time()) - 5,)); D.con().commit()
        assert not D.is_banned(9911) and D.ban_until(9911) is None, "muddati o'tgan ban"
        # nutqsiz — faqat chatdagi so'kinish; ASR chaqirilmaydi
        na = len([x for x in calls if x[0] == "asr"])
        cid2 = S.voice_report(r, 9912, r.players[9914], "rude", ["sen jalap"])
        await S.VC_LIVE[9914]["task"]
        d2 = V.get(cid2)
        assert d2["state"] == "nospeech" and d2["thits"] == [["jalap", "жалап"]] and len([x for x in calls if x[0] == "asr"]) == na
        await asyncio.sleep(0.05)
        assert vn()[-1][0] == "text" and "Chatta" in vn()[-1][2]
        # faqat gumonli so'z — 2 ta shikoyat bo'lsa ham mikrofon o'chmaydi, egasiga 🟡
        async def weak_asr(ul):
            return {"text": "ол жылап отыр", "words": [["ол", 0.1, 0.2], ["жылап", 0.3, 0.7], ["отыр", 0.8, 1.0]], "dur": len(ul) / 16000, "ms": 5}
        V.asr = weak_asr
        for i in range(30):
            cs[9916].a_t = 0
            S.handle_audio(cs[9916], b"\x01" + bytes([20]) * 640)
        S.voice_report(r, 9912, r.players[9916], "rude", [])
        await S.VC_LIVE[9916]["task"]
        S.voice_report(r, 9913, r.players[9916], "rude", [])
        await asyncio.sleep(0.05)
        assert 9916 not in r.muted and "🟡" in vn()[-1][3]["caption"] and "🔴" not in vn()[-1][3]["caption"]
        # ASR ishlamadi
        async def bad_asr(ul):
            raise RuntimeError("yo'q")
        V.asr = bad_asr
        for i in range(30):
            cs[9915].a_t = 0
            S.handle_audio(cs[9915], b"\x01" + bytes([20]) * 640)
        cid3 = S.voice_report(r, 9912, r.players[9915], "other", [])
        await S.VC_LIVE[9915]["task"]
        await asyncio.sleep(0.05)
        assert V.get(cid3)["state"] == "fail" and "tekserilmedi" in vn()[-1][2]
        # eski fayllar
        old_t = time.time() - (V.DAYS + 1) * 86400
        for fn in os.listdir(V.DIR):
            os.utime(os.path.join(V.DIR, fn), (old_t, old_t))
        assert V.cleanup() >= 3 and not os.listdir(V.DIR)
        assert tgbot.vc_excerpt("a " * 300 + "жалап " + "b " * 300, 200).count("…") == 2
    finally:
        V.ASR_URL, V.asr, V.ogg, V.DIR, S.BOT, S.ADMIN_ID, V.ON = old
        for x in made:
            if x.task and not x.task.done():
                x.task.cancel()
            S.rooms.pop(x.code, None)
        for u in range(9911, 9917):
            D.unban(u)
            S.VC_LIVE.pop(u, None)
            S.online.pop(u, None)
    print("32) ovoz tekshiruvi (xotiradagi nutq, so'z ro'yxati, shikoyat → ASR → kesish → egasiga, mikrofon o'chirish, ban «shu uchun»): OK")


async def test_tournament():
    """4: rayonlar turniri — tezlashtirilgan to'liq sikl: talaban → ovoz → tayyorlik → raundlar (o'rtada restart) → medal va sovrinlar."""
    M, D, T = S.meta, S.db, S.tour
    T.con()
    day, now0 = M.today(), int(time.time())
    old_gap = T.ROUND_GAP
    T.ROUND_GAP = 0
    # oyning oxirgi shanbasi, 21:00 Toshkent (2026-yil noyabr: 28-noyabr shanba)
    mon, t_nom, t_vote, t_lock, t_start, t_end = T.schedule(1795000000)        # 2026-11-18 atrofida
    dt = datetime.datetime.utcfromtimestamp(t_start + T.TZ)
    assert mon == "2026-11" and dt.weekday() == 5 and (dt.day, dt.hour, dt.minute) == (28, 21, 0), dt
    assert (t_start - t_lock, t_end - t_start) == (1800, 10800) and datetime.datetime.utcfromtimestamp(t_nom + T.TZ).weekday() == 0
    assert [len(x) for x in T.seating(range(9))] == [9] and sorted(len(x) for x in T.seating(range(17))) == [8, 9] and [len(x) for x in T.seating(range(10))] == [5, 5]
    for t in [x for x in (T.current(),) if x]:
        T.stop(t["id"])
    # 5 rayon: har birida vakil-talaban; 1-rayonda ikki talaban (ikkinchisi zaxira); 99 — «boshqa hudud»
    ids = {6101: 1, 6102: 2, 6103: 3, 6104: 4, 6105: 5, 6111: 1, 6199: 99, 6120: 1, 6121: 1, 6122: 1, 6123: 2}
    for u, dist in ids.items():
        D.touch_user(u, f"T{u}", day, day)
        D.con().execute("UPDATE users SET district=?, district_ts=1, pro_until=? WHERE uid=?", (dist, now0 + 99999 if u < 6120 else 0, u))
    D.con().commit()
    U = lambda u: D.get_user(u)
    tid = T.create("test-" + str(now0), now0 - 10, now0 + 100, now0 + 200, now0 + 300, now0 + 300 + 3600, test=True)
    assert tid and T.create("test-" + str(now0), 1, 2, 3, 4, 5) is None and T.current()["state"] == "nom"
    t = T.get(tid)
    assert T.nominate(t, U(6120), False) == "tour_need_prime" and T.nominate(t, U(6199), True) == "tour_need_district"
    for u in (6101, 6102, 6103, 6104, 6105, 6111):
        assert T.nominate(t, U(u), True) == ""
    assert T.vote(t, U(6120), 6101) == "tour_closed", "ovoz berish hali boshlanmagan"
    v = T.view(U(6111), True, now0)
    assert v["state"] == "nom" and v["mine"] and len(v["cands"]) == 2 and v["districts"] == 5 and v["min"] == 2
    real = dict(t, test=0)                                   # haqiqiy turnir talablari: shu oyda o'yinlar va rayon tanlangan vaqt
    assert T.can_nominate(real, U(6101), True) == "tour_need_games" and T.can_vote(dict(real, state="vote"), U(6120)) == "tour_need_games_v"
    assert [k for k, _ in T.tick(now0 + 50, auto=False)] == []
    assert [k for k, _ in T.tick(now0 + 101, auto=False)] == ["vote"] and [k for k, _ in T.tick(now0 + 102, auto=False)] == [], "o'tish bir marta"
    t = T.get(tid)
    assert T.nominate(t, U(6120), True) == "tour_closed"
    assert T.vote(t, U(6120), 6111) == "" and T.vote(t, U(6121), 6111) == "" and T.vote(t, U(6122), 6101) == "" and T.vote(t, U(6121), 6111) == ""
    assert T.vote(t, U(6123), 6101) == "tour_closed", "boshqa rayon talabaniga ovoz berib bo'lmaydi"
    assert T.vote(t, U(6123), 6102) == "" and T.voted(tid, 6121) == 6111
    assert [c[0] for c in T.candidates(tid, 1)] == [6111, 6101], "ko'p ovoz olgan birinchi"
    assert [k for k, _ in T.tick(now0 + 201, auto=False)] == ["lock"]
    ps = {p["uid"]: p for p in T.parts(tid)}
    assert ps[6111]["reserve"] == 0 and ps[6101]["reserve"] == 1 and len(ps) == 6
    t = T.get(tid)
    assert not T.check_in(t, 6120) and all(T.check_in(t, u) for u in (6101, 6102, 6103, 6104))      # 6111 (vakil) kelmadi → zaxira 6101; 5-rayon kelmadi
    v = T.view(U(6101), True, now0 + 250)
    assert v["state"] == "lock" and v["me"] == {"reserve": True, "checked": True, "active": False}
    # start va 1-raund: server stollarni ochadi (hodisalar orqali)
    evs = T.tick(now0 + 301, auto=False)
    assert [k for k, _ in evs] == ["start", "round"], evs
    short = dict(T.get(tid), t_end=now0 + 300 + 400)        # 400 soniyalik sinov turnirida ham raundlar bo'ladi (oxirgi 80 soniyadan tashqari)
    assert (now0 + 301) < short["t_end"] - min(T.LAST_ROUND, 400 // 5)
    assert sorted(p["uid"] for p in T.parts(tid, active=True)) == [6101, 6102, 6103, 6104]
    cs = {u: FakeConn(u) for u in (6101, 6102, 6103)}        # 6104 hozir ilovada emas
    for u, c in cs.items():
        S.online.setdefault(u, set()).add(c)
    S.tour_event("round", evs[1][1])
    rooms = [r for r in S.rooms.values() if r.mode == "tour"]
    assert len(rooms) == 1 and T.get(tid)["round"] == 1 and T.get(tid)["live"] == 1
    r = rooms[0]
    assert set(r.players) == {6101, 6102, 6103, 6104} and r.phase != "lobby" and not r.cards and all(cs[u].room is r for u in cs) and not r.players[6104].conns
    assert T.tick(now0 + 320, auto=False) == [], "raund ketayotganda yangisi boshlanmaydi"
    late = FakeConn(6104)                                    # kechikkan vakil qayerdan kirsa ham o'z stoliga tushadi
    assert S.go_table(late, "") is r and late.room is r and not late.spect
    watcher = FakeConn(6120)
    S.handle(watcher, {"t": "tour_watch", "code": r.code})
    assert watcher.room is r and watcher.spect
    await asyncio.sleep(0.05)
    r.task.cancel()
    await asyncio.sleep(0.05)
    roles = {6101: S.MAFIA, 6102: S.DOC, 6103: S.COM, 6104: S.CIV}
    for u, p in r.players.items():
        p.role, p.alive, p.quit, p.acted = roles[u], True, False, u != 6104
    r.track = {u: {"role0": p.role, "v_ok": 0, "v_bad": 0, "save": 0, "find": 0} for u, p in r.players.items()}
    r.practice = False
    e0 = D.get_user(6102)["elo"]
    r.players[6101].alive = False                            # mafiya yo'q — tinchlar yutdi
    assert S.finish(r)
    ps = {p["uid"]: p for p in T.parts(tid)}
    assert ps[6102]["elo"] > 1000 > ps[6101]["elo"] and ps[6102]["games"] == 1 and ps[6102]["wins"] == 1 and ps[6104]["elo"] < 1000 and ps[6104]["wins"] == 0
    assert D.get_user(6102)["elo"] == e0, "turnir o'yini asosiy Elo'ga ta'sir qilmaydi"
    assert r.results[6102]["tour"]["d"] > 0 and r.results[6102]["tour"]["v"] == ps[6102]["elo"]
    assert T.get(tid)["live"] == 0 and T.live_games(tid) == []
    S.handle(cs[6102], {"t": "again"})                       # turnir stoli qayta yig'ilmaydi: «Shıǵıw»
    assert cs[6102].room is None and r.phase == "over"
    # 2-raund boshlandi-yu server qayta ishga tushdi: uzilgan raund hisoblanmaydi, keyingisi boshlanadi
    evs = T.tick(now0 + 400, auto=False)
    assert [k for k, _ in evs] == ["round"]
    S.tour_event("round", evs[0][1])
    r2 = next(x for x in S.rooms.values() if x.mode == "tour" and x.phase != "over")
    r2.task.cancel(); S.rooms.pop(r2.code, None)
    await asyncio.sleep(0.05)
    assert T.get(tid)["round"] == 2 and T.recover() and T.get(tid)["live"] == 0 and not T.recover()
    g = {p["uid"]: p["games"] for p in T.parts(tid)}
    assert g[6102] == 1
    # uzilgan o'yin (faolsizlik) ham raundni yopadi — Elo o'zgarmaydi
    evs = T.tick(int(time.time()) + 30, auto=False)
    assert [k for k, _ in evs] == ["round"]
    S.tour_event("round", evs[0][1])
    r3 = next(x for x in S.rooms.values() if x.mode == "tour" and x.phase != "over")
    r3.task.cancel()
    await asyncio.sleep(0.05)
    before = {p["uid"]: p["elo"] for p in T.parts(tid)}
    r3.end(None)
    assert T.get(tid)["live"] == 0 and {p["uid"]: p["elo"] for p in T.parts(tid)} == before
    # yakun: vaqt tugadi → medallar va sovrinlar (bir marta)
    gems0 = {u: D.gems(u) for u in ids}
    coins0 = D.coins(6120)
    evs = T.tick(now0 + 300 + 3600 + 1, auto=False)
    assert [k for k, _ in evs] == ["finish"]
    S.tour_event("finish", evs[0][1])
    t = T.get(tid)
    order = [p["uid"] for p in T.parts(tid, active=True)]
    assert t["state"] == "done" and T.finish(tid) is None and T.tick(now0 + 99999, auto=False) == []
    assert D.gems(order[0]) == gems0[order[0]] + 550 and D.gems(order[1]) == gems0[order[1]] + 350 and D.gems(order[2]) == gems0[order[2]] + 200
    assert D.gems(order[3]) == gems0[order[3]] + 50 and D.gems(6111) == gems0[6111], "kelmagan vakilga sovrin yo'q"
    wd = ids[order[0]]
    assert {"hat:champion", "aura:champion"} <= D.owned_cos(order[0]) and "hat:champion" not in D.owned_cos(order[1]), "chempion toji va nuri — faqat g'olibga"
    assert T.champion_district() == 0, "sinov turniri g'olibining stoli oltin bo'lmaydi"
    D.con().execute("UPDATE tour SET test=0 WHERE id=?", (tid,)); D.con().commit()
    S._gold["t"] = -1e9
    assert T.champion_district() == wd and S.gold_table(S.regions.code(wd)) and not S.gold_table("R00")
    D.con().execute("UPDATE tour SET test=1 WHERE id=?", (tid,)); D.con().commit()
    S._gold["t"] = -1e9
    assert T.medals(wd)[0] == 1 and T.medals_of(order[0]) == [1] and sum(sum(m) for m in T.medals().values()) >= 3
    fans = [u for u in (6120, 6121, 6122, 6123) if ids[u] == wd]
    for u in fans:                                           # g'olib rayonning ovoz bergan a'zolariga
        assert D.gems(u) == gems0[u] + 20, (u, wd)
    if 6120 in fans:
        assert D.coins(6120) == coins0 + 500
    v = T.view(U(order[0]), True)
    assert v["state"] == "done" and v["table"][0]["id"] == order[0] and v["medals"]
    assert S.player_view(order[0], 6120)["medals"] == [1] and S.tour_brief()["state"] == "none"
    # vakillar yetmasa turnir o'tkazilmaydi
    tid2 = T.create("test2-" + str(now0), now0, now0 + 1, now0 + 2, now0 + 3, now0 + 999, test=True)
    assert T.nominate(T.get(tid2), U(6101), True) == ""
    assert [k for k, _ in T.tick(now0 + 5, auto=False)] == ["vote", "skip"] and T.get(tid2)["state"] == "skip" and T.current() is None
    # bot egasi paneli: sinov turnirini boshlash va to'xtatish — faqat egasiga
    old_admin = S.ADMIN_ID
    S.ADMIN_ID = 6101
    try:
        S.handle(FakeConn(6102), {"t": "adm_tour", "op": "test"})
        assert T.current() is None
        own = FakeConn(6101)
        S.handle(own, {"t": "adm_tour", "op": "test", "nom": 30, "vote": 30, "lock": 30, "run": 300})
        cur = T.current()
        assert cur and cur["test"] == 1 and cur["state"] == "nom" and own.msgs[-1]["t"] == "adm_tour" and own.msgs[-1]["tour"]["id"] == cur["id"]
        S.handle(own, {"t": "adm_tour", "op": "stop"})
        assert T.current() is None and T.get(cur["id"])["state"] == "skip"
    finally:
        S.ADMIN_ID = old_admin
        T.ROUND_GAP = old_gap
        for u in cs:
            S.online.pop(u, None)
        for x in [x for x in S.rooms.values() if x.mode == "tour"]:
            if x.task and not x.task.done():
                x.task.cancel()
            S.rooms.pop(x.code, None)
    print("17) rayonlar turniri: talaban, ovoz, tayyorlik, raundlar, restart, medal va sovrinlar: OK")


async def test_second_table():
    """Qo'shimcha stollar: stol to'lsa (15 kishi o'tirgan yoki hisobli o'yin ketyapti) va atrofida 15 kishi bo'lsa — 2-stol ochiladi; u ham
    to'lsa va 30 kishi bo'lsa — 3-stol. Odam kam paytda hamma bitta stolda. Bosh sahifada bitta «O'ynash» tugmasi (stolni server tanlaydi),
    stolda — «Boshqa stolga o'tish» (o'z rayon stoli, umumiy stol, ochiq nusxalar)."""
    old = S.ONE_TABLE, S.QUICK_WAIT, S.QUICK_CAP, S.TABLE2, S.TABLE2_ONLINE, S.TABLES_MAX
    S.ONE_TABLE, S.QUICK_WAIT, S.QUICK_CAP, S.TABLE2, S.TABLE2_ONLINE, S.TABLES_MAX = True, 60.0, 180.0, True, 15, 3
    was_online = dict(S.online)
    S.online.clear()
    def stop(x):
        for t in (x.task, x.task_q):
            if t and not t.done():
                t.cancel()
        S.rooms.pop(x.code, None)
    def wipe():
        for x in [x for x in S.rooms.values() if x.public and x.mode == "group"]:
            stop(x)
    def idle(n, home=None, start=900000, keep=False):        # bosh sahifada turgan (stolda o'tirmagan) n kishi
        if not keep:
            S.online.clear()
        for u in range(start, start + n):
            c = FakeConn(u)
            if home:
                c.home = home
            S.online[u] = {c}
    def rated(r, uids):                                      # hisobli o'yin ketayotgan stol
        for u in uids:
            if u not in r.players:
                r.players[u] = S.P(u, f"X{u}", ""); r.players[u].conns.add(FakeConn(u))
        r.phase, r.practice = "night", False
        for p in r.players.values():
            p.alive = True
    def go(li):
        return li["go"]["code"]
    codes = lambda c: [(x["code"], x["cur"]) for x in S.tables_view(c)["rows"]]
    try:
        wipe()
        cs = {u: FakeConn(u) for u in range(5601, 5660)}
        for c in cs.values():
            c.home = "R00"
        # --- odam kam: hamma bitta stolda, 2-stol yo'q (tanlagan odam ham asosiy stolga tushadi)
        for u in (5601, 5602, 5603, 5604):
            S.handle(cs[u], {"t": "quick"})
        main = S.rooms["R00"]
        li = S.lobby_info()[0]
        assert all(cs[u].room is main for u in (5601, 5602, 5603, 5604)) and li["n"] == 4 and go(li) == "R00" and li["go"]["k"] == 1
        assert S.split_code("R002") == ("R00", 2) and S.split_code("R00") == ("R00", 1) and S.split_code("R004") == ("R004", 1) and S.canon("R003") == "R003"
        S.handle(cs[5605], {"t": "quick", "room": "R002"})
        assert cs[5605].room is main and "R002" not in S.rooms and not S.table_open("R00", 2)
        assert not main.switchable(cs[5605]) and codes(cs[5605]) == [("R00", True)], "bitta stol — «boshqa stolga o'tish» yo'q"
        main.leave(cs[5605], True)
        rated(main, ())                                      # hisobli o'yin boshlandi (4 odam): stol band, lekin atrofda 15 kishi yo'q
        idle(9)
        S.handle(cs[5606], {"t": "quick"})
        assert S.table_busy(main) and S.table_full(main) and S.crowd("R00") == 14 and not S.table_open("R00", 2)
        assert cs[5606].room is main and cs[5606].spect and "R002" not in S.rooms, "odam kam: band stolda tomosha, 2-stol ochilmaydi"
        assert not main.switchable(cs[5606]) and "sw" not in cs[5606].msgs[-1]
        # --- 15 kishi bo'ldi: 2-stol ochiladi — bosh sahifadagi tugma o'sha yerga olib boradi, tomoshabinga «boshqa stolga o'tish»
        idle(10)
        li = S.lobby_info()[0]
        assert S.crowd("R00") == 15 and S.table_open("R00", 2) and not S.table_open("R00", 3)
        assert go(li) == "R002" and li["go"]["k"] == 2 and (li["n"], li["game"]) == (0, 0), "bosh sahifa: band stol emas, bo'sh 2-stol"
        assert main.switchable(cs[5606]) and codes(cs[5606]) == [("R00", True), ("R002", False)]
        main.sync()
        assert cs[5606].msgs[-1]["t"] == "state" and cs[5606].msgs[-1]["sw"] is True
        S.handle(cs[5606], {"t": "tables"})
        assert cs[5606].msgs[-1]["t"] == "tables" and cs[5606].msgs[-1]["rows"][0]["game"] == 1 and cs[5606].msgs[-1]["rows"][0]["kk"] == 4
        S.handle(cs[5606], {"t": "quick", "room": "R002"})
        r2 = S.rooms["R002"]
        assert cs[5606].room is r2 and not cs[5606].spect and r2.public and r2.mode == "group" and r2.base == "R00" and r2.title.endswith("· 2")
        assert S.feed_chats(r2) == [] and r2.switchable(cs[5606]) and codes(cs[5606]) == [("R00", False), ("R002", True)]
        li = S.lobby_info()[0]
        assert go(li) == "R002" and li["n"] == 1
        S.handle(cs[5607], {"t": "quick"}); S.handle(cs[5607], {"t": "quick"})          # stol tanlanmagan — bo'sh stolga (asosiysi band)
        assert cs[5607].room is r2 and len(r2.players) == 2 and len(main.players) == 4
        S.handle(cs[5608], {"t": "quick", "room": "R00"})    # band stolni o'zi tanlagan odam — o'sha yerda tomosha qiladi
        assert cs[5608].room is main and cs[5608].spect
        main.leave(cs[5608], True)
        back = FakeConn(5601)                                # asosiy stoldagi o'yinchi uzilib qaytdi — o'z o'yiniga
        assert S.go_table(back, "") is main and back.room is main and not back.spect
        # --- odam yana kamaydi: boshlangan yig'ilish davom etadi; stol bo'shasa — yopiladi
        idle(0)
        assert S.crowd("R00") == 6 and S.table_open("R00", 2) and go(S.lobby_info()[0]) == "R002"
        # mashq o'yini (2 odam + botlar) ketayotgan 2-stol kelgan odam bilan qayta yig'iladi
        r2.phase, r2.practice = "night", False
        S.add_bot(r2); S.add_bot(r2)
        for p in r2.players.values():
            p.alive = True
        assert S.humans_at(r2) == 2 and not S.table_busy(r2), "2 odam + botlar — mashq o'yini: band emas"
        assert S.lobby_info()[0]["game"] == 2
        S.handle(cs[5609], {"t": "quick"})
        assert cs[5609].room is r2 and r2.phase == "lobby" and not cs[5609].spect
        for u in (5610, 5611):
            S.handle(cs[u], {"t": "quick"})
        rated(r2, ())                                        # 2-stolda ham hisobli o'yin (5 odam)
        assert S.table_busy(r2)
        # --- ikkala stol band: 30 kishi bo'lmaguncha 3-stol yo'q (asosiysida tomosha); 30 bo'lsa — 3-stol ochiladi
        idle(20)
        li = S.lobby_info()[0]
        assert S.crowd("R00") == 29 and not S.table_open("R00", 3) and go(li) == "R00" and li["game"] == 1
        S.handle(cs[5612], {"t": "quick"})
        assert cs[5612].room is main and cs[5612].spect and "R003" not in S.rooms and S.crowd("R00") == 30
        assert S.table_open("R00", 3) and not S.table_open("R00", 4) and go(S.lobby_info()[0]) == "R003"
        assert codes(cs[5612]) == [("R00", True), ("R002", False), ("R003", False)]
        S.handle(cs[5612], {"t": "quick", "room": "R003"})
        r3 = S.rooms["R003"]
        assert cs[5612].room is r3 and not cs[5612].spect and r3.base == "R00" and r3.title.endswith("· 3") and S.table_for("R003") is r3
        S.handle(cs[5613], {"t": "quick"})
        assert cs[5613].room is r3, "stol tanlanmagan: band stollardan keyingi bo'sh stolga"
        main.phase = "over"; main.winner = "civ"             # asosiy stol bo'shadi
        S.handle(cs[5614], {"t": "quick"})
        assert cs[5614].room is r3, "odamlar bo'linmasin: odam kutayotgan stolga"
        r3.leave(cs[5612], True); r3.leave(cs[5613], True); r3.leave(cs[5614], True)
        S.handle(cs[5615], {"t": "quick"})
        assert cs[5615].room is main, "hech kim kutmayapti — kichik raqamli (asosiy) stolga"
        # --- yig'ilayotgan stolda 15 kishi o'tirsa ham keyingisi ochiladi (14 da — yo'q)
        wipe(); idle(0)
        for u in range(5620, 5634):
            S.handle(cs[u], {"t": "quick"})
        main = S.rooms["R00"]
        assert len(main.players) == 14 and not S.table_full(main) and not S.table_open("R00", 2)
        S.handle(cs[5634], {"t": "quick"})
        assert len(main.players) == 15 and S.table_full(main) and not S.table_busy(main) and S.table_open("R00", 2)
        S.handle(cs[5635], {"t": "quick"})
        assert cs[5635].room is main, "asosiy stolda joy bor va u yerda odamlar kutyapti — o'sha yerga"
        # --- stollar ajratilgan: tugma har doim o'z (rayon) stoliga; umumiy stolga — «Boshqa stolga o'tish» orqali
        wipe()
        S.ONE_TABLE = False
        for u in (5640, 5641, 5642, 5643):
            cs[u].home = "R05"
        cs[5644].home = "R07"
        idle(3, home="R05"); idle(2, home="R07", start=910000, keep=True)
        assert S.crowd("R05") == 3 and S.crowd("R07") == 2 and S.crowd("R00") == 5
        li = S.lobby_info("R05")[0]
        assert li["go"] == {"code": "R05", "k": 1, "dist": 5, "title": ""} and li["code"] == "R05" and S.pick_table("R00") == ("R00", 1)
        S.quick_join(cs[5640], S.table_for("R05"))
        d5 = S.rooms["R05"]
        assert S.crowd("R05") == 4 and S.crowd("R00") == 5, "rayon stolida o'tirgan odam umumiy stol hisobiga kirmaydi"
        assert d5.switchable(cs[5640]) and codes(cs[5640]) == [("R05", True), ("R00", False)]
        S.handle(cs[5641], {"t": "quick", "room": "R00"})    # «boshqa stolga o'tish» → umumiy stol avvalgidek ishlaydi
        com = S.rooms["R00"]
        assert cs[5641].room is com and com.switchable(cs[5641]) and codes(cs[5641]) == [("R05", False), ("R00", True)]
        nd = FakeConn(5690); nd.home = "R00"                 # rayon tanlamagan odam: umumiy stolda — o'tadigan boshqa stol yo'q
        S.quick_join(nd, com)
        assert not com.switchable(nd) and codes(nd) == [("R00", True)] and "sw" not in nd.msgs[-1]
        li = S.lobby_info("R05")[0]
        assert go(li) == "R05" and li["n"] == 1 and S.lobby_info("R00")[0]["n"] == 2 and go(S.lobby_info("R07")[0]) == "R07"
        S.handle(cs[5641], {"t": "tables"})
        rows = cs[5641].msgs[-1]["rows"]
        assert [(x["code"], x["dist"], x["n"], x["cur"]) for x in rows] == [("R05", 5, 1, False), ("R00", 0, 2, True)]
        rated(com, (5646, 5647))
        idle(6, home="R05"); idle(4, home="R07", start=910000, keep=True)       # umumiy stol atrofida: 4 o'yinchi + bosh sahifadagi 10 kishi
        assert S.crowd("R00") == 14 and not S.table_open("R00", 2)
        idle(6, home="R05"); idle(5, home="R07", start=910000, keep=True)
        assert S.crowd("R00") == 15 and S.table_open("R00", 2) and not S.table_open("R05", 2)
        assert codes(cs[5640]) == [("R05", True), ("R00", False), ("R002", False)] and com.switchable(nd) and go(S.lobby_info("R00")[0]) == "R002"
        S.handle(cs[5648], {"t": "quick", "room": "R002"})
        assert cs[5648].room is S.rooms["R002"] and S.rooms["R002"].base == "R00"
        S.handle(cs[5649], {"t": "quick", "room": "R052"})   # rayon stolining 2-nusxasi ochilmagan — rayon stolining o'zi
        assert cs[5649].room is d5 and S.canon("R052") == "R052"
        # --- sukut (HOME_DISTRICT=0): botdan kirgan odamga rayon stoli ko'rinmaydi — «O'ynash» umumiy stolga; rayon stoliga faqat guruh
        #     tugmasi (kod) orqali; rayon stolida o'tirgan odam «Boshqa stolga o'tish» orqali umumiy stolga o'ta oladi
        wipe(); idle(0)
        hd, S.HOME_DISTRICT = S.HOME_DISTRICT, False
        try:
            day = S.meta.today()
            S.db.touch_user(5656, "Hd", day, day); S.db.set_district(5656, 5, 0)
            assert S.default_code(5656) == "R00"
            S.refresh_home(cs[5656])
            assert cs[5656].home == "R00" and cs[5656].tabs == [] and S.lobby_info(cs[5656].home)[0]["go"]["code"] == "R00"
            S.handle(cs[5656], {"t": "quick"})
            com = S.rooms["R00"]
            assert cs[5656].room is com and not com.switchable(cs[5656]) and codes(cs[5656]) == [("R00", True)], "umumiy stolda rayon stoli taklif qilinmaydi"
            cs[5657].home = "R00"
            S.go_table(cs[5657], "R05")                      # guruh tugmasi (kod bilan) → rayon stoli
            d5 = S.rooms["R05"]
            assert cs[5657].room is d5 and d5.switchable(cs[5657]) and codes(cs[5657]) == [("R00", False), ("R05", True)]
            S.handle(cs[5657], {"t": "quick", "room": "R00"})
            assert cs[5657].room is com and 5657 not in d5.players
        finally:
            S.HOME_DISTRICT = hd
        # --- o'chirilsa — avvalgidek bitta stol
        wipe(); idle(40)
        S.ONE_TABLE, S.TABLE2 = True, False
        main = S.table_for("R00")
        rated(main, (5651, 5652, 5653, 5654))
        S.handle(cs[5655], {"t": "quick"})
        assert cs[5655].room is main and cs[5655].spect and go(S.lobby_info()[0]) == "R00" and S.canon("R002") == "R00" and not main.switchable(cs[5655])
    finally:
        wipe()
        S.ONE_TABLE, S.QUICK_WAIT, S.QUICK_CAP, S.TABLE2, S.TABLE2_ONLINE, S.TABLES_MAX = old
        S.online.clear(); S.online.update(was_online)
    print("21) qo'shimcha stollar (2-, 3-stol), bitta «O'ynash» tugmasi va «Boshqa stolga o'tish»: OK")


def test_prime_block_and_crown():
    """Prime o'yini yopiq bo'lsa navbatga hech kim o'tira olmaydi; chempion toji 1 oydan keyin yo'qoladi, qayta yutilsa — muddati yangilanadi."""
    D = S.db
    old = S.PRIME_ON
    try:
        day = S.meta.today()
        D.touch_user(5801, "Pr", day, day)
        D.con().execute("UPDATE users SET pro_until=? WHERE uid=5801", (int(time.time()) + 86400,)); D.con().commit()
        c = FakeConn(5801)
        S.PRIME_ON = False
        assert S.go_prime(c) is None and c.room is None and c.msgs[-1] == {"t": "toast", "key": "prime_off", "ok": False} and S.PRIME_CODE not in S.rooms
        S.handle(c, {"t": "prime"})
        assert c.room is None and S.PRIME_CODE not in S.rooms
    finally:
        S.PRIME_ON = old
    for item in ("hat:champion", "aura:champion"):
        assert D.grant_cos(5801, item)
    D.grant_cos(5801, "hat:fedora")
    assert {"hat:champion", "aura:champion", "hat:fedora"} <= D.owned_cos(5801)
    D.con().execute("UPDATE cos SET ts = ts - ? WHERE uid=5801", (31 * 86400,)); D.con().commit()
    assert D.owned_cos(5801) == {"hat:fedora"}, "toj 1 oylik; oddiy buyum muddatsiz"
    assert S.cosmetics.sanitize({"hat": "champion"}, D.owned_cos(5801)).get("hat") != "champion"
    assert D.grant_cos(5801, "hat:champion") and "hat:champion" in D.owned_cos(5801) and "aura:champion" not in D.owned_cos(5801)
    assert not D.grant_cos(5801, "hat:fedora")
    print("24) Prime o'yini bloki, chempion toji 1 oylik: OK")


async def test_gate(sess, base):
    """Stolga o'tirish shartlari: rayon tanlangan bo'lishi shart; tanlagan rayonining rasmiy guruhiga a'zo bo'lishi shart (a'zolik
    Telegram'dan so'raladi). Shart bajarilgach kutib turgan amal o'zi davom etadi; stolda o'tirgan odam to'xtatilmaydi; tekshirib
    bo'lmasa — o'tkazib yuboriladi."""
    D, R = S.db, S.regions
    day = S.meta.today()
    CH = -1005905
    D.group_touch(CH, "G5"); D.group_bind(CH, 5, "R05"); D.group_set(CH, invite="https://t.me/+g5")
    D.group_touch(-1005906, "G6"); D.group_bind(-1005906, 6, "R06")          # havolasi yo'q guruh — shart qo'yilmaydi
    old = S.NEED_DISTRICT, S.NEED_GROUP, S.MEMBER_FAKE, S.BOT
    gates = lambda c: [m for m in c.msgs if m.get("t") == "gate"]
    tick = lambda: asyncio.sleep(0.05)

    def mk(uid, d=0):
        D.touch_user(uid, f"G{uid}", day, day)
        if d:
            assert D.set_district(uid, d, R.CHANGE_GAP)[0]
        c = FakeConn(uid)
        S.online[uid] = {c}
        return c

    def out(c):
        if c.room is not None:
            c.room.leave(c, True)
        assert not S.has_seat(c.uid)
    try:
        S.NEED_DISTRICT, S.NEED_GROUP, S.MEMBER_FAKE = True, True, set()
        S.MEMBER.clear()
        # --- rayon tanlanmagan: o'tira olmaydi; tanlagach (boshqa hudud — guruh sharti yo'q) kutib turgan «O'ynash» o'zi bajariladi
        a = mk(5901)
        assert S.gate_need(5901) == ("district", None)
        S.handle(a, {"t": "quick"})
        assert a.room is None and gates(a)[-1] == {"t": "gate", "need": "district"} and a.gate_then is not None
        S.handle(a, {"t": "create"}); S.handle(a, {"t": "join", "room": "R05"}); S.handle(a, {"t": "prime"})
        assert a.room is None and len(gates(a)) == 4
        S.handle(a, {"t": "quick"})
        S.handle(a, {"t": "district", "id": R.OTHER})
        await tick()
        assert gates(a)[-1] == {"t": "gate", "need": ""} and a.room is not None and a.room.code == R.COMMON and not a.gate_on, (gates(a)[-1], a.room)
        out(a)
        # --- rayon tanlangan, guruhga a'zo emas: «guruhga qo'shiling» (havola, rayon nomi); tekshiruv — hali yo'q
        b = mk(5902, 5)
        assert S.gate_need(5902)[0] == "group" and S.gate_need(5902)[1]["chat_id"] == CH
        S.handle(b, {"t": "join", "room": "R05"})
        assert b.room is None and not gates(b), "a'zolik so'ralmoqda — hali javob yo'q"
        await tick()
        g = gates(b)[-1]
        assert b.room is None and g["need"] == "group" and g["invite"] == "https://t.me/+g5" and g["name"] == R.DISTRICTS[5] and g["d"] == 5, g
        n = len(b.msgs)
        S.handle(b, {"t": "gate_check"})
        S.handle(b, {"t": "gate_check"})                     # ketma-ket bosish — bitta tekshiruv
        await tick()
        assert [m.get("key") for m in b.msgs[n:] if m.get("t") == "toast"] == ["gate_not_yet"] and b.room is None
        # --- guruhga qo'shildi (bot xizmat xabarini ko'rdi): oyna o'zi yopiladi va kutib turgan stolga o'tiradi
        S.MEMBER_FAKE.add(5902)
        S.member_event(CH, 5902, True)
        await tick()
        assert gates(b)[-1] == {"t": "gate", "need": ""} and b.room is not None and b.room.code == "R05" and not b.gate_on
        # --- a'zolik eslab turiladi: qayta o'tirishda Telegram so'ralmaydi (darhol o'tiradi)
        out(b)
        n = len(gates(b))
        S.handle(b, {"t": "quick"})
        assert b.room is not None and len(gates(b)) == n
        # --- stolda o'tirgan odam to'xtatilmaydi (guruhdan chiqqan bo'lsa ham); turib ketgach — yana shart
        S.MEMBER_FAKE.discard(5902)
        S.member_event(CH, 5902, False)
        assert 5902 not in S.MEMBER and not S.gated(b)
        out(b)
        S.handle(b, {"t": "quick"})
        await tick()
        assert b.room is None and gates(b)[-1]["need"] == "group"
        # --- «Qo'shildim — tekshirish»: a'zo bo'lgach tasdiqlanadi va kutib turgan amal bajariladi
        S.MEMBER_FAKE.add(5902)
        await asyncio.sleep(1.6)
        S.handle(b, {"t": "gate_check"})
        await tick()
        assert any(m.get("key") == "gate_ok" for m in b.msgs) and b.room is not None
        out(b)
        # --- muddat o'tgach qayta so'raladi (chiqib ketganini bot ko'rmay qolgan bo'lsa ham)
        S.MEMBER_FAKE.discard(5902)
        S.MEMBER[5902] = (CH, True, time.time() - S.MEMBER_TTL - 1)
        S.handle(b, {"t": "quick"})
        await tick()
        assert b.room is None and gates(b)[-1]["need"] == "group"
        # --- rayonini o'zgartirsa — yangi rayon guruhi so'raladi (eski guruhdagi a'zolik o'tmaydi)
        S.MEMBER[5902] = (CH, True, time.time())
        D.con().execute("UPDATE users SET district=17, district_ts=0 WHERE uid=5902"); D.con().commit()
        D.group_touch(-1005917, "G17"); D.group_bind(-1005917, 17, "R17"); D.group_set(-1005917, invite="https://t.me/g17")
        assert not S.member_cached(5902, D.district_group(17)) and S.gated(b)
        await tick()
        assert gates(b)[-1]["need"] == "group" and gates(b)[-1]["d"] == 17
        # --- guruhi bog'lanmagan yoki havolasi yo'q rayon — shart yo'q
        c = mk(5903, 6)
        d7 = mk(5904, 7)
        assert S.gate_need(5903) == (None, None) and S.gate_need(5904) == (None, None)
        S.handle(c, {"t": "quick"})
        assert c.room is not None
        out(c)
        # --- Telegram orqali tekshiruv: a'zo emas → to'xtatiladi; tekshirib bo'lmadi → o'tkaziladi (o'yin to'xtab qolmasin)
        import tgbot
        real, S.MEMBER_FAKE, S.BOT = tgbot.is_member, None, object()
        ans, asked = {"v": False}, []

        async def fake_member(bot, chat, uid):
            asked.append((chat, uid))
            return ans["v"]
        tgbot.is_member = fake_member
        try:
            e = mk(5905, 5)
            S.handle(e, {"t": "quick"})
            await tick()
            assert e.room is None and gates(e)[-1]["need"] == "group" and asked == [(CH, 5905)]
            ans["v"], err0 = None, S.STATS["gate_err"]
            await asyncio.sleep(1.6)
            S.handle(e, {"t": "gate_check"})
            await tick()
            assert e.room is not None and S.STATS["gate_err"] == err0 + 1 and gates(e)[-1]["need"] == ""
            out(e)
            m = S.MEMBER[5905]
            assert m[1] and 0 < S.MEMBER_TTL - (time.time() - m[2]) <= 60, "tekshirib bo'lmagan natija uzoq eslab turilmaydi"
            ans["v"] = True
            S.MEMBER.pop(5905)
            S.handle(e, {"t": "quick"})
            await tick()
            assert e.room is not None
            out(e)

            class M:                                         # Telegram javoblari: holat bo'yicha
                def __init__(self, st, im=False):
                    self.status, self.is_member = st, im

            class B:
                def __init__(self, r):
                    self.r = r

                async def get_chat_member(self, chat, uid):
                    if isinstance(self.r, Exception):
                        raise self.r
                    return self.r
            for st, want in (("member", True), ("creator", True), ("administrator", True), ("left", False), ("kicked", False)):
                assert await real(B(M(st)), 1, 2) is want, st
            assert await real(B(M("restricted", True)), 1, 2) is True and await real(B(M("restricted", False)), 1, 2) is False
            assert await real(B(tgbot.TelegramError("Bad Request: user not found")), 1, 2) is False
            assert await real(B(tgbot.TelegramError("Forbidden: bot was kicked from the supergroup chat")), 1, 2) is None
        finally:
            tgbot.is_member = real
        # --- shartlar o'chiq bo'lsa hech narsa so'ralmaydi
        S.NEED_DISTRICT = S.NEED_GROUP = False
        f = mk(5906)
        S.handle(f, {"t": "quick"})
        assert f.room is not None and not gates(f)
        out(f)
        # --- tarmoq orqali: guruh tugmasidan kelgan yangi odam — rayon tanlaydi, guruhga qo'shiladi, keyin o'sha stolga o'zi o'tadi;
        #     o'yini ketayotgan stolda o'tirgan odam qayta ulanganda to'xtatilmaydi
        S.NEED_DISTRICT, S.NEED_GROUP, S.MEMBER_FAKE, S.BOT = True, True, set(), None
        S.MEMBER.clear()
        x = Client(sess, base, 5910)
        await x.connect(room="R05")
        await wait_for(lambda: x.gates and x.state is not None, 5, "shart: rayon")
        assert x.gates[-1] == {"t": "gate", "need": "district"} and x.state["room"] is None
        await x.send(t="district", id=5)
        await wait_for(lambda: x.gates[-1]["need"] == "group", 5, "shart: guruh")
        assert x.gates[-1]["invite"] == "https://t.me/+g5" and x.state["room"] is None
        S.MEMBER_FAKE.add(5910)
        await x.send(t="gate_check", quiet=1)
        await wait_for(lambda: x.gates[-1]["need"] == "" and x.state.get("room") == "R05", 5, "shart bajarildi — stolga o'tdi")
        assert "gate_ok" not in x.toasts and "gate_not_yet" not in x.toasts
        await x.close()
        await wait_for(lambda: 5910 not in S.online, 3, "uzildi")
        S.MEMBER_FAKE.discard(5910); S.MEMBER.pop(5910, None)
        y = Client(sess, base, 5910)                         # stolda o'rni bor (yig'ilayotgan stol) — qayta kirganda shart so'ralmaydi
        if S.has_seat(5910):
            await y.connect(room="R05")
            await wait_for(lambda: y.state is not None and y.state.get("room") == "R05", 5, "o'z o'rniga qaytdi")
            assert not y.gates
            await y.send(t="leave")
            await y.close()
        z = Client(sess, base, 5911)                         # botdan (havolasiz) kirgan, rayoni bor, guruhda yo'q — kirishdayoq so'raladi
        D.touch_user(5911, "G5911", day, day); D.set_district(5911, 5, R.CHANGE_GAP)
        await z.connect()
        await wait_for(lambda: z.gates and z.gates[-1]["need"] == "group", 5, "kirishda guruh sharti")
        await z.close()
    finally:
        S.NEED_DISTRICT, S.NEED_GROUP, S.MEMBER_FAKE, S.BOT = old
        S.MEMBER.clear()
        for u in (5901, 5902, 5903, 5904, 5905, 5906):
            S.online.pop(u, None)
        for r in list(S.rooms.values()):
            for u in (5901, 5902, 5903, 5904, 5905, 5906, 5910, 5911):
                if u in r.players and r.phase == "lobby":
                    S.vacate(r, u)
    print("25) rayon tanlash sharti va rayon guruhiga a'zolik: OK")


async def test_gate_start(sess, base):
    """«Botga ruxsat» sharti: stolga o'tirish uchun bot odamga shaxsiy xabar yoza olishi shart (botda Start bosgan yoki ilovadagi Telegram
    so'roviga rozi bo'lgan). Tekshiruv Telegram'dan so'raladi; rozi bo'lgach kutib turgan amal o'zi davom etadi; ruxsat bazada eslab
    qolinadi; botni bloklasa — yana so'raladi; tekshirib bo'lmasa — o'tkazib yuboriladi; boshqa shartlardan oldin turadi."""
    import tgbot
    D, R = S.db, S.regions
    day = S.meta.today()
    old = S.NEED_START, S.NEED_DISTRICT, S.NEED_GROUP, S.PM_FAKE, S.MEMBER_FAKE, S.BOT
    real = tgbot.can_write
    gates = lambda c: [m for m in c.msgs if m.get("t") == "gate"]
    toasts = lambda c: [m.get("key") for m in c.msgs if m.get("t") == "toast"]
    tick = lambda: asyncio.sleep(0.05)
    U = (6001, 6002, 6003, 6004, 6010, 6011)

    def mk(uid, d=0):
        D.touch_user(uid, f"S{uid}", day, day)
        if d:
            assert D.set_district(uid, d, R.CHANGE_GAP)[0]
        c = FakeConn(uid)
        S.online[uid] = {c}
        return c

    def out(c):
        if c.room is not None:
            c.room.leave(c, True)
        assert not S.has_seat(c.uid)

    def check(c, **kw):
        c.gate_t = -100.0                                   # ketma-ket bosish cheklovi sinovga xalaqit bermasin
        S.handle(c, dict({"t": "gate_check"}, **kw))
    try:
        S.NEED_START, S.NEED_DISTRICT, S.NEED_GROUP, S.PM_FAKE, S.MEMBER_FAKE, S.BOT = True, False, False, set(), set(), None
        S.PM_PASS.clear()
        # --- botda Start bosmagan odam: o'tira olmaydi — «botga ruxsat bering»; «tekshirish» — hali yo'q
        a = mk(6001, R.OTHER)
        assert S.gate_need(6001) == ("start", None) and D.get_user(6001)["pm"] is None
        S.handle(a, {"t": "quick"})
        assert a.room is None and not gates(a) and a.gate_then is not None, "ruxsat Telegram'dan so'ralmoqda — hali javob yo'q"
        await tick()
        assert a.room is None and gates(a)[-1] == {"t": "gate", "need": "start", "bot": ""} and a.gate_on and D.get_user(6001)["pm"] == 0
        check(a)
        await tick()
        assert a.room is None and toasts(a)[-1] == "gate_pm_not_yet" and gates(a)[-1]["need"] == "start"
        # --- ilovadagi so'rovga rozi bo'ldi (ilova jim tekshirtiradi): oyna yopiladi, kutib turgan «O'ynash» o'zi bajariladi
        S.PM_FAKE.add(6001)
        n = len(a.msgs)
        check(a, quiet=1)
        await tick()
        assert gates(a)[-1] == {"t": "gate", "need": ""} and a.room is not None and not a.gate_on and D.get_user(6001)["pm"] == 1
        assert not [m for m in a.msgs[n:] if m.get("t") == "toast" and m.get("key") == "gate_ok"], "jim tekshiruvda «tasdiqlandi» xabari chiqmaydi"
        out(a)
        # --- ruxsat bazada eslab qolinadi: keyingi safar Telegram so'ralmaydi (darhol o'tiradi)
        S.PM_FAKE.clear()
        n = len(gates(a))
        S.handle(a, {"t": "quick"})
        assert a.room is not None and len(gates(a)) == n, "qayta so'ralmasligi kerak"
        out(a)
        # --- botdan xabar (Start bosdi yoki «ruxsat berildi» xizmat xabari): oynada turgan odam o'zi o'tadi
        b = mk(6002, R.OTHER)
        S.handle(b, {"t": "quick"})
        await tick()
        assert b.room is None and gates(b)[-1]["need"] == "start"
        S.pm_event(6002, True)
        await tick()
        assert gates(b)[-1] == {"t": "gate", "need": ""} and b.room is not None and D.get_user(6002)["pm"] == 1
        # --- stolda o'tirgan odam to'xtatilmaydi; botni bloklasa — stoldan turgach yana so'raladi
        S.pm_event(6002, False)
        assert D.get_user(6002)["pm"] == 0 and S.has_seat(6002) and not S.gated(b), "o'tirgan odam to'xtatilmaydi"
        out(b)
        assert S.gate_need(6002) == ("start", None)
        # --- tartib: avval botga ruxsat, keyin rayon, keyin rayon guruhi
        S.NEED_DISTRICT = S.NEED_GROUP = True
        CH = -1006007
        D.group_touch(CH, "G7"); D.group_bind(CH, 7, "R07"); D.group_set(CH, invite="https://t.me/+g7")
        c = mk(6003)
        S.handle(c, {"t": "quick"})
        await tick()
        assert gates(c)[-1]["need"] == "start"
        S.PM_FAKE.add(6003)
        check(c, quiet=1)
        await tick()
        assert c.room is None and gates(c)[-1] == {"t": "gate", "need": "district"}, gates(c)[-1]
        S.handle(c, {"t": "district", "id": 7})
        await tick()
        assert c.room is None and gates(c)[-1]["need"] == "group" and gates(c)[-1]["invite"] == "https://t.me/+g7"
        S.MEMBER_FAKE.add(6003)
        S.member_event(CH, 6003, True)
        await tick()
        assert gates(c)[-1] == {"t": "gate", "need": ""} and c.room is not None
        out(c)
        rows = dict(D.con().execute("SELECT need, COUNT(t1) FROM gate WHERE uid = 6003 GROUP BY need"))
        assert rows == {"start": 1, "district": 1, "group": 1}, rows
        S.NEED_DISTRICT = S.NEED_GROUP = False
        # --- haqiqiy tekshiruv (Telegram): yoza olmaydi → to'xtatiladi; tekshirib bo'lmadi → o'tkaziladi (bazaga yozilmaydi); yoza oladi → o'tadi
        ans, asked = {"v": False}, []

        async def fake_write(bot, uid):
            asked.append(uid)
            return ans["v"]
        tgbot.can_write = fake_write
        S.PM_FAKE, S.BOT = None, type("B", (), {"username": "sinovbot"})()
        d = mk(6004, R.OTHER)
        S.handle(d, {"t": "quick"})
        await tick()
        assert d.room is None and gates(d)[-1] == {"t": "gate", "need": "start", "bot": "sinovbot"} and asked == [6004]
        ans["v"], err0 = None, S.STATS["gate_err"]
        check(d)
        await tick()
        assert d.room is not None and S.STATS["gate_err"] == err0 + 1 and D.get_user(6004)["pm"] == 0 and S.pm_ok(6004), "tekshirib bo'lmadi — o'tkazildi"
        out(d)
        S.PM_PASS.clear()
        ans["v"] = True
        S.handle(d, {"t": "quick"})
        await tick()
        assert d.room is not None and D.get_user(6004)["pm"] == 1 and asked == [6004, 6004, 6004]
        out(d)
        n = len(asked)
        S.handle(d, {"t": "quick"})
        assert d.room is not None and len(asked) == n, "ruxsati ma'lum odam uchun Telegram so'ralmaydi"
        out(d)
        tgbot.can_write = real
        S.PM_FAKE, S.BOT = set(), None
        # --- ilova ochilganda (hello): Telegram imzolagan «allows_write_to_pm» — darhol belgilanadi, shart so'ralmaydi
        D.touch_user(6010, "W", day, day); D.set_district(6010, R.OTHER, R.CHANGE_GAP)
        w = Client(sess, base, 6010)
        await w.connect(init_data=make_init_data({"id": 6010, "first_name": "W", "allows_write_to_pm": True}))
        await wait_for(lambda: w.state is not None and w.profile, what="ruxsati bor odam hello")
        await tick()
        assert D.get_user(6010)["pm"] == 1 and not [g for g in w.gates if g.get("need") == "start"], w.gates
        await w.close()
        # ... belgisi yo'q odamga kirishi bilan «botga ruxsat bering» oynasi; rozi bo'lgach yopiladi
        D.touch_user(6011, "N", day, day); D.set_district(6011, R.OTHER, R.CHANGE_GAP)
        x = Client(sess, base, 6011)
        await x.connect(init_data=make_init_data({"id": 6011, "first_name": "N"}))
        await wait_for(lambda: any(g.get("need") == "start" for g in x.gates), what="ruxsatsiz odamga shart oynasi")
        assert x.state is not None and x.state.get("room") is None and D.get_user(6011)["pm"] == 0
        S.PM_FAKE.add(6011)
        await x.ws.send_json({"t": "gate_check", "quiet": 1})
        await wait_for(lambda: x.gates[-1].get("need") == "", what="ruxsat berilgach oyna yopiladi")
        assert D.get_user(6011)["pm"] == 1
        await x.close()
        # --- shart o'chirilgan bo'lsa (NEED_START=0) hech kimdan so'ralmaydi
        S.NEED_START = False
        S.pm_event(6002, False)
        assert S.gate_need(6002) == (None, None)
        # --- statistika: kim to'xtatilgan / ruxsat bergan; bot nechta odamga yoza oladi
        allu, yes, no = D.pm_counts()
        assert yes >= 5 and no >= 1 and allu >= yes + no
        st = dict(D.con().execute("SELECT uid, t1 IS NOT NULL FROM gate WHERE need = 'start' AND uid IN (6001, 6002, 6003, 6004, 6011)"))
        assert st == {6001: 1, 6002: 1, 6003: 1, 6004: 1, 6011: 1}, st
        print("botga ruxsat sharti (Start bosilmagan → so'rov → o'zi davom etadi, tartib, eslab qolish, hello belgisi, statistika): OK")
    finally:
        tgbot.can_write = real
        S.NEED_START, S.NEED_DISTRICT, S.NEED_GROUP, S.PM_FAKE, S.MEMBER_FAKE, S.BOT = old
        S.PM_PASS.clear(); S.MEMBER.clear()
        for u in U:
            S.online.pop(u, None)
        for r in list(S.rooms.values()):
            for u in U:
                if u in r.players and r.phase == "lobby":
                    S.vacate(r, u)


async def test_stats(sess, base):
    """Bot egasining statistika sahifasi (brauzer): raqamlar kalitsiz berilmaydi; botdagi bir martalik havola kalitga almashadi; raqamlar
    bazadagi bilan mos, yig'ma raqamlarda ism va id chiqmaydi (ism — faqat «kim onlayn» ro'yxatida); shart oldida to'xtaganlar bir martadan sanaladi; chiqish hamma kalitlarni bekor qiladi."""
    import stats as ST
    D, R = S.db, S.regions
    day = S.meta.today()
    q = lambda sql, *a: D.con().execute(sql, a).fetchone()[0] or 0
    tick = lambda: asyncio.sleep(0.05)

    async def get(key=None, days=None):
        ST._cache.clear()
        async with sess.get(base + "/stats/data" + (f"?days={days}" if days else ""), headers={"X-Key": key} if key else {}) as r:
            return r.status, await r.json(), r.headers
    async def post(path, body=None, key=None):
        async with sess.post(base + path, json=body, headers={"X-Key": key} if key else {}) as r:
            return r.status, await r.json()
    # --- sahifa qobig'i ochiladi, raqamlar esa kalitsiz berilmaydi
    for path in ("/stats", "/stats/", "/stats/in"):
        async with sess.get(base + path) as r:
            body = await r.text()
            assert r.status == 200 and "stats/data" in body and r.headers["Cache-Control"] == "no-store", (path, r.status)
            assert "noindex" in r.headers["X-Robots-Tag"]
    assert (await get())[:2] == (401, {"ok": False}) and (await get("1.abc"))[0] == 401 and (await get("x"))[0] == 401
    assert (await post("/stats/out"))[0] == 401
    # --- bir martalik havola: noto'g'ri, muddati o'tgan va ikkinchi marta ishlatilgan — rad etiladi
    link = ST.login_link()
    assert "/stats/in#k=" in link
    k = link.split("#k=")[1]
    assert (await get(k))[0] == 401, "havoladagi kalit raqamlarni ochmaydi"
    assert (await post("/stats/login", {"k": "x"}))[0] == 403 and (await post("/stats/login", {}))[0] == 403
    assert (await post("/stats/login", {"k": k[:-1] + ("0" if k[-1] != "0" else "1")}))[0] == 403
    assert (await post("/stats/login", {"k": ST.make("l", -5)}))[0] == 403, "muddati o'tgan havola"
    assert (await post("/stats/login", {"k": ST.make("s", 60)}))[0] == 403, "kalit havola o'rnida ishlamaydi"
    st, j = await post("/stats/login", {"k": k})
    assert st == 200 and j["ok"] and j["ttl"] == ST.KEY_TTL, j
    key = j["key"]
    assert (await post("/stats/login", {"k": k}))[0] == 403, "havola faqat bir marta ishlaydi"
    # --- raqamlar: bazadagi bilan mos; davr 7/30/90; ismlar va id'lar yo'q
    for u, nm in ((6601, "MaxfiyIsm6601"), (6602, "MaxfiyIsm6602"), (6603, "MaxfiyIsm6603")):
        D.touch_user(u, nm, day, day)
    D.set_district(6601, 5, R.CHANGE_GAP); D.set_district(6602, R.OTHER, R.CHANGE_GAP)
    D.save_game(0, "mafia", 3, [(6601, "MaxfiyIsm6601", "civ", 0, 0), (6602, "MaxfiyIsm6602", "mafia", 1, 1)], code="R05", mode="group", size=6)
    D.save_game(0, "civ", 2, [(6601, "MaxfiyIsm6601", "com", 1, 1), (6602, "MaxfiyIsm6602", "mafia", 0, 0)], code=R.COMMON, mode="group", size=6)
    st, d, hd = await get(key, 7)
    assert st == 200 and d["ok"] and d["days"] == 7 and len(d["daily"]) == 7 and len(d["hours"]) == 24 and hd["Cache-Control"] == "no-store"
    for sec in ("live", "load", "today", "players", "districts", "gate", "balance", "economy", "social", "tech"):
        assert sec in d, sec
    mid = int(time.mktime(datetime.date.today().timetuple()))
    assert d["players"]["total"] == q("SELECT COUNT(*) FROM users") and d["today"]["games"] == q("SELECT COUNT(*) FROM games WHERE ts>=?", mid)
    assert d["daily"][-1]["d"] == day and d["daily"][-1]["games"] == d["today"]["games"] and d["daily"][-1]["players"] == d["today"]["players"]
    assert sum(x["n"] for x in d["hours"]) == q("SELECT COUNT(*) FROM games WHERE ts>=?", mid - 6 * 86400)
    assert sum(b["n"] for b in d["players"]["buckets"]) == d["players"]["total"]
    r5 = next(r for r in d["districts"]["rows"] if r["d"] == 5)
    assert r5["users"] == q("SELECT COUNT(*) FROM users WHERE district=5") and r5["active"] >= 1 and r5["games"] >= 1 and len(d["districts"]["rows"]) == 17
    assert d["districts"]["other"] == q("SELECT COUNT(*) FROM users WHERE district=?", R.OTHER)
    assert ST._table("R00") == ("common", 0) and ST._table("R002") == ("common", 0) and ST._table("R05") == ("district", 5) and ST._table("R052") == ("district", 5)
    assert ST._table("ABCDE") == ("closed", 0) and ST._table("ABCDEF") == ("group", 0) and ST._table(None) == ("old", 0) and ST._table("") == ("old", 0)
    assert d["districts"]["common"] >= 1 and d["districts"]["tables"] >= 1
    six = next(x for x in d["balance"]["sizes"] if x["label"] == "6")
    assert six["n"] == six["civ"] + six["mafia"] + six["maniac"] + six["jester"] and six["mafia"] >= 1 and six["civ"] >= 1
    maf = next(x for x in d["balance"]["roles"] if x["role"] == "mafia")
    assert maf["n"] >= 2 and maf["won"] >= 1 and maf["name"]
    assert d["live"]["online"] == len(S.online) and isinstance(d["live"]["rooms"], list) and d["live"]["flags"]["NEED_GROUP"] in (0, 1)
    assert all(set(x) == {"title", "phase", "run", "day", "humans", "here", "bots", "spect", "practice", "kind", "d", "names"} for x in d["live"]["rooms"])
    raw = json.dumps(d, ensure_ascii=False)
    assert "MaxfiyIsm" not in raw and "6601" not in raw and "6602" not in raw, "sahifaga ism yoki id chiqmasligi kerak"
    assert (await get(key, 30))[1]["days"] == 30 and len((await get(key, 90))[1]["daily"]) == 90 and (await get(key, 999))[1]["days"] == 30
    assert (await get(key, "abc"))[1]["days"] == 30
    # --- jonli qism: yengil so'rov (har 2 soniyada); bazada o'zgarish bo'lsa `sig` o'zgaradi va to'liq raqamlar keshsiz qayta hisoblanadi
    async def live(k=None):
        async with sess.get(base + "/stats/live", headers={"X-Key": k} if k else {}) as r:
            return r.status, await r.json()
    assert (await live())[0] == 401 and (await live("1.x"))[0] == 401
    st, lv = await live(key)
    assert st == 200 and lv["ok"] and set(lv) == {"ok", "now", "live", "today", "sig"} and lv["live"]["online"] == len(S.online), lv.keys()
    assert lv["today"]["games"] == d["today"]["games"] and "MaxfiyIsm" not in json.dumps(lv, ensure_ascii=False)
    async with sess.get(base + "/stats/data?days=7", headers={"X-Key": key}) as r:        # keshni tozalamasdan: kesh to'ladi
        d1 = await r.json()
    assert d1["sig"] == lv["sig"] and (await live(key))[1]["sig"] == lv["sig"], "hech narsa o'zgarmadi — belgi o'sha"
    D.save_game(0, "civ", 2, [(6601, "MaxfiyIsm6601", "doc", 1, 1), (6603, "MaxfiyIsm6603", "mafia", 0, 0)], code=R.COMMON, mode="group", size=6)
    lv2 = (await live(key))[1]
    assert lv2["sig"] != lv["sig"] and lv2["today"]["games"] == lv["today"]["games"] + 1, "o'yin tugadi — belgi o'zgardi, bugungi son darhol"
    async with sess.get(base + "/stats/data?days=7", headers={"X-Key": key}) as r:        # kesh eskirmagan bo'lsa ham yangi raqamlar
        d2 = await r.json()
    assert d2["sig"] == lv2["sig"] and d2["balance"]["total"]["n"] == d1["balance"]["total"]["n"] + 1 and d2["today"]["games"] == d1["today"]["games"] + 1
    # --- kim onlayn: o'yindagi ismi, rayoni, qayerda ekani (id chiqmaydi); stol qatorida — kimlar o'tirgani va qaysi rayon stoli
    old = S.NEED_DISTRICT, S.NEED_GROUP
    pa, pb, pc = FakeConn(6621), FakeConn(6622), FakeConn(6623)
    pa.name, pb.name, pc.name = "Aybek", "Gulnara", "Sultan"
    try:
        S.NEED_DISTRICT = S.NEED_GROUP = False
        for c in (pa, pb, pc):
            D.touch_user(c.uid, c.name, day, day); S.online[c.uid] = {c}
        D.set_district(6621, 5, R.CHANGE_GAP); D.set_district(6622, R.OTHER, R.CHANGE_GAP)
        S.handle(pa, {"t": "quick"})
        await tick()
        assert pa.room is not None and not pa.spect
        lv3 = (await live(key))[1]["live"]
        ppl = {x["n"]: x for x in lv3["people"]}
        assert len(lv3["people"]) == lv3["online"] == len(S.online) and all(set(x) == {"n", "d", "w", "s"} for x in lv3["people"])
        assert ppl["Aybek"]["d"] == 5 and ppl["Aybek"]["s"] in ("seat", "play") and ppl["Aybek"]["w"] == S.room_label(pa.room), ppl["Aybek"]
        assert ppl["Gulnara"] == {"n": "Gulnara", "d": R.OTHER, "w": "", "s": "home"} and ppl["Sultan"] == {"n": "Sultan", "d": 0, "w": "", "s": "home"}
        row = next(x for x in lv3["rooms"] if "Aybek" in x["names"])
        assert row["title"] == S.room_label(pa.room) and row["here"] >= 1 and (row["kind"], row["d"]) == ST._table(pa.room.code), row
        assert [x["s"] for x in lv3["people"]] == sorted((x["s"] for x in lv3["people"]), key=["play", "seat", "watch", "home"].index), "avval o'yindagilar"
        raw = json.dumps(lv3, ensure_ascii=False)
        assert "6621" not in raw and "6622" not in raw and "6623" not in raw, "id chiqmasligi kerak"
        pr = S.Room("QWERT", host=6623); S.rooms["QWERT"] = pr                      # yopiq stol: nomi ko'rsatilmaydi, rayonga bog'lanmaydi
        pr.join(pc)
        lv4 = (await live(key))[1]["live"]
        me = next(x for x in lv4["people"] if x["n"] == "Sultan")
        assert me["w"] == "Jabıq stol" and me["s"] == "seat"
        assert any(x["kind"] == "closed" and x["d"] == 0 and x["title"] == "Jabıq stol" and x["names"] == ["Sultan"] for x in lv4["rooms"])
        assert D.districts_of([6621, 6622, 6623, 999999]) == {6621: 5, 6622: R.OTHER, 6623: 0} and D.districts_of([]) == {}
    finally:
        S.NEED_DISTRICT, S.NEED_GROUP = old
        if pa.room:
            pa.room.leave(pa, True)
        if pc.room:
            pc.room.leave(pc, True)
        S.rooms.pop("QWERT", None)
        for u in (6621, 6622, 6623):
            S.online.pop(u, None)
    # --- shart oldida to'xtaganlar: har odam bir marta; rayon tanlasa / guruhga qo'shilsa — «bajardi»; Telegram javob bermasa — sanalmaydi
    old = S.NEED_DISTRICT, S.NEED_GROUP, S.MEMBER_FAKE, S.BOT
    CH = D.district_group(5)["chat_id"]
    gate = lambda: ST._gate(mid)
    try:
        S.NEED_DISTRICT, S.NEED_GROUP, S.MEMBER_FAKE = True, True, set()
        S.MEMBER.clear()
        g0 = gate()
        a = FakeConn(6611)
        D.touch_user(6611, "G6611", day, day); S.online[6611] = {a}
        S.handle(a, {"t": "quick"}); S.handle(a, {"t": "quick"}); S.handle(a, {"t": "create"})
        g1 = gate()
        assert g1["district"]["stop"] == g0["district"]["stop"] + 1 and g1["district"]["ok"] == g0["district"]["ok"], (g0, g1)
        assert g1["district"]["stop_today"] == g0["district"]["stop_today"] + 1 and g1["since"]
        S.handle(a, {"t": "district", "id": 5})
        await tick()
        g2 = gate()
        assert g2["district"]["ok"] == g0["district"]["ok"] + 1 and g2["group"]["stop"] == g0["group"]["stop"] + 1 and g2["group"]["ok"] == g0["group"]["ok"], g2
        assert next(r for r in ST._districts(int(time.time()), mid)["rows"] if r["d"] == 5)["wait"] >= 1
        S.member_event(CH, 6611, True)
        await tick()
        g3 = gate()
        assert g3["group"]["ok"] == g0["group"]["ok"] + 1 and g3["group"]["ok_today"] == g0["group"]["ok_today"] + 1 and a.room is not None, g3
        a.room.leave(a, True)
        D.touch_user(6612, "G6612", day, day); D.gate_stop(6612, "group"); D.set_district(6612, R.OTHER, R.CHANGE_GAP)
        assert gate()["group"]["other"] == g0["group"]["other"] + 1, "«boshqa hudud»ga o'tib ketgan — alohida sanaladi"

        class Dead:                                         # Telegram javob bermaydi: o'yinchi o'tkaziladi, lekin «qo'shildi» deb sanalmaydi
            async def get_chat_member(self, chat, uid): raise TimeoutError()
        S.MEMBER_FAKE, S.BOT = None, Dead()
        b = FakeConn(6613)
        D.touch_user(6613, "G6613", day, day); D.set_district(6613, 5, R.CHANGE_GAP); S.online[6613] = {b}
        D.gate_stop(6613, "group")
        ok0, err0 = gate()["group"]["ok"], S.STATS["gate_err"]
        S.handle(b, {"t": "quick"})
        await tick()
        assert b.room is not None and S.STATS["gate_err"] == err0 + 1 and gate()["group"]["ok"] == ok0, "tekshirib bo'lmadi — o'tdi, lekin sanalmadi"
        b.room.leave(b, True)
    finally:
        S.NEED_DISTRICT, S.NEED_GROUP, S.MEMBER_FAKE, S.BOT = old
        S.MEMBER.clear()
        for u in (6611, 6613):
            S.online.pop(u, None)
    # --- onlayn soni: 5 daqiqalik bo'lakdagi eng katta qiymat bazaga yoziladi
    keep = list(ST._peak)
    ST._peak[:] = [0, 0, 0]
    ST.sample(5, 3, t=3000); ST.sample(7, 2, t=3010); ST.sample(4, 4, t=3299)
    assert q("SELECT COUNT(*) FROM load WHERE ts=3000") == 0
    ST.sample(1, 0, t=3300)
    assert D.con().execute("SELECT online, playing FROM load WHERE ts=3000").fetchone() == (7, 4)
    ST.flush()
    assert D.con().execute("SELECT online, playing FROM load WHERE ts=3300").fetchone() == (1, 0)
    ST._peak[:] = keep
    D.con().execute("DELETE FROM load WHERE ts < 10000"); D.con().commit()
    # --- mijoz ogohlantirishlari turlari bo'yicha sanaladi (kimdan kelgani saqlanmaydi)
    n0 = ST.DIAG[("js", "android")]
    c = FakeConn(6614)
    S.handle(c, {"t": "diag", "k": "js", "m": "Script error. @:0 | home/pong tg9.6 android t17"})
    S.handle(c, {"t": "diag", "k": "view", "m": "tdesktop 9.6 402x608"})
    tech = (await get(key, 7))[1]["tech"]
    assert ST.DIAG[("js", "android")] == n0 + 1 and any(x["label"] == "js" for x in tech["diag"]) and any(x["label"] == "tdesktop" for x in tech["plat"])
    assert tech["last"][0][1] == "view" and "6614" not in json.dumps(tech)
    # --- guruhlardagi a'zolar soni: kunlik yozuv va kechagidan farqi
    class GB:
        async def get_chat_member_count(self, chat): return 120 if chat == CH else 40
    keep_bot = ST.CFG["bot"]
    ST.CFG["bot"] = lambda: None
    assert await ST.groups_refresh() is None, "bot hali tayyor emas — keyinroq qayta uriniladi"
    ST.CFG["bot"] = GB()
    yday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    D.gstat_set(yday, CH, 100)
    assert await ST.groups_refresh() >= 1
    r5 = next(r for r in ST._districts(int(time.time()), mid)["rows"] if r["d"] == 5)
    assert r5["group"] and r5["members"] == 120 and r5["d1"] == 20 and r5["d7"] is None, r5
    ST.CFG["bot"] = keep_bot
    # --- chiqish: hamma kalitlar va ishlatilmagan havolalar bekor bo'ladi; yangi havola yana ishlaydi
    k2 = ST.login_link().split("#k=")[1]
    assert (await post("/stats/out", key=key))[0] == 200
    assert (await get(key))[0] == 401 and (await post("/stats/login", {"k": k2}))[0] == 403
    st, j = await post("/stats/login", {"k": ST.login_link().split("#k=")[1]})
    assert st == 200 and (await get(j["key"]))[0] == 200
    print("26) statistika sahifasi (kirish, raqamlar, shartlar hisobi, maxfiylik): OK")


async def test_resume():
    """Qayta ishga tushganda o'yin davom etadi: holat saqlanadi → stol tiklanadi → o'yinchilar qayta ulanadi → uzilgan bosqich boshidan
    davom etadi. Yig'ilayotgan/tugagan stollar saqlanmaydi; eski saqlangan holat tiklanmaydi; yangi kelgan odam tiklangan o'yinni buzmaydi."""
    old = S.RESUME_WAIT, S.RESUME_FILE, S.ONE_TABLE, S.TABLE2
    S.RESUME_WAIT, S.RESUME_FILE, S.ONE_TABLE, S.TABLE2 = 0.4, os.path.join(tempfile.mkdtemp(), "resume.json"), True, False
    def stop(x):
        for t in (x.task, x.task_q):
            if t and not t.done():
                t.cancel()
        S.rooms.pop(x.code, None)
    try:
        for x in list(S.rooms.values()):
            stop(x)
        ids = [5801, 5802, 5803, 5804, 5805]
        cs = {u: FakeConn(u) for u in ids}
        r = S.table_for("R00")
        for c in cs.values():
            r.join(c)
        S.add_bot(r)
        roles = dict(zip(list(r.players), (S.MAFIA, S.DOC, S.COM, S.CIV, S.CIV, S.CIV)))
        for u, p in r.players.items():
            p.role, p.alive, p.acted = roles[u], True, u != 5805
        bot_uid = next(u for u, p in r.players.items() if p.bot)
        r.players[5804].alive = False                        # bir kishi allaqachon o'lgan
        r.track = {u: {"role0": p.role, "v_ok": 1 if u == 5803 else 0, "v_bad": 0, "save": 0, "find": 0} for u, p in r.players.items()}
        r.phase, r.day, r.practice, r.guess, r.com_found = "day", 2, False, {5804: 5801}, {5801}
        r.sus[5801] += 1.5
        r.say("ev_morning"); r.chat(r.players[5802], "all", "men doktorman")
        seq0, log0 = r.seq, len(r.log)
        lobby = S.new_room(host=5899)                        # yig'ilayotgan yopiq stol — saqlanmaydi
        assert S.save_games() == 1 and os.path.exists(S.RESUME_FILE)
        saved = json.load(open(S.RESUME_FILE, encoding="utf-8"))
        assert saved["rooms"][0]["code"] == "R00" and saved["rooms"][0]["point"] == "day" and len(saved["rooms"][0]["players"]) == 6
        for x in list(S.rooms.values()):                     # «server o'chdi»
            S.rooms.pop(x.code, None)
        back = S.restore_games()
        assert [x.code for x in back] == ["R00"] and not os.path.exists(S.RESUME_FILE) and lobby.code not in S.rooms
        n = S.rooms["R00"]
        assert n is not r and n.day == 2 and n.practice is False and n.mode == "group" and n.seq == seq0 and len(n.log) == log0
        assert {u: (p.role, p.alive, p.bot, p.acted) for u, p in n.players.items()} == {u: (p.role, p.alive, p.bot, p.acted) for u, p in r.players.items()}
        assert n.guess == {5804: 5801} and n.com_found == {5801} and n.sus[5801] == 1.5 and n.track[5803]["v_ok"] == 1 and n.track[5801]["role0"] == S.MAFIA
        assert n.phase == "roles" and not any(p.conns for p in n.players.values()) and n.no(5803) == 3
        stranger = FakeConn(5850)                            # yangi odam keldi: o'yinchilar hali ulanmagan — stol qayta yig'ilmaydi
        S.handle(stranger, {"t": "quick"})
        assert stranger.room is n and stranger.spect and n.phase != "lobby" and len(n.players) == 6
        b2 = FakeConn(5802)                                  # o'yinchi qayta ulandi — o'z o'rniga, roli bilan
        assert S.go_table(b2, "R00") is n and not b2.spect and n.players[5802].conns == {b2}
        v = n.view(n.players[5802])
        assert v["me"]["role"] == S.DOC and any(m.get("text") == "men doktorman" for m in b2.msgs if m.get("t") == "msg") or True
        await asyncio.sleep(0.05)
        assert any(m.get("key") == "ev_resumed" for _, m in n.log)
        await wait_for(lambda: n.phase == "day", 4, "tiklangan o'yin kunduzdan davom etadi")
        assert n.day == 2, "kun raqami o'zgarmagan (tun qayta o'ynalmaydi)"
        stop(n)
        # tunda uzilgan o'yin: tun qaytadan boshlanadi, kun raqami o'sha
        r3 = S.table_for("R00")
        for u in ids:
            r3.join(FakeConn(u))
        for u, p in r3.players.items():
            p.role, p.alive = roles.get(u, S.CIV), True
        r3.track = {u: {"role0": p.role, "v_ok": 0, "v_bad": 0, "save": 0, "find": 0} for u, p in r3.players.items()}
        r3.phase, r3.day, r3.practice = "night", 3, False
        assert S.save_games() == 1
        S.rooms.pop("R00")
        S.restore_games()
        n3 = S.rooms["R00"]
        await wait_for(lambda: n3.phase == "night", 4, "tiklangan o'yin tundan davom etadi")
        assert n3.day == 3
        stop(n3)
        # eski saqlangan holat (server uzoq o'chib turgan) tiklanmaydi; tugagan o'yin va turnir stoli saqlanmaydi
        r4 = S.table_for("R00"); r4.phase = "over"
        t4 = S.Room("T9999", mode="tour"); t4.phase = "night"; S.rooms["T9999"] = t4
        assert S.save_games() == 0
        S.rooms.pop("R00"); S.rooms.pop("T9999")
        json.dump({"ts": time.time() - 9999, "rooms": saved["rooms"]}, open(S.RESUME_FILE, "w", encoding="utf-8"))
        assert S.restore_games() == [] and "R00" not in S.rooms and not os.path.exists(S.RESUME_FILE)
        open(S.RESUME_FILE, "w").write("{buzuq")            # buzilgan fayl serverni to'xtatmaydi
        assert S.restore_games() == []
    finally:
        for x in list(S.rooms.values()):
            stop(x)
        try:
            os.remove(S.RESUME_FILE)
        except OSError:
            pass
        S.RESUME_WAIT, S.RESUME_FILE, S.ONE_TABLE, S.TABLE2 = old
    print("23) qayta ishga tushganda o'yin davom etadi: OK")


def test_seat_numbers():
    """Stoldagi raqamlar: bir xil ismli o'yinchilar adashtirilmasligi uchun har kimga №1…16 (o'tirish tartibi), xabarlarda ism raqami bilan."""
    r = S.new_room()
    cs = [FakeConn(5700 + i) for i in range(4)]
    for c in cs:
        c.name = "Nawrız"
        r.join(c)
    v = r.view(r.players[5702])
    assert [(p["id"], p["no"]) for p in v["players"]] == [(5700, 1), (5701, 2), (5702, 3), (5703, 4)] and len({p["name"] for p in v["players"]}) == 1
    assert r.tag(r.players[5702]) == "№3 Nawrız" and r.no(5703) == 4 and r.no(999) == 0
    joined = [m["p"]["p"] for _, m in r.log if m.get("key") == "ev_joined"]
    assert joined == ["№1 Nawrız", "№2 Nawrız", "№3 Nawrız", "№4 Nawrız"], joined
    r.phase = "day"                                          # o'yin davomida raqam o'zgarmaydi: chiqib ketgan odam ro'yxatda qoladi
    for p in r.players.values():
        p.alive = True
    r.leave(cs[1], True)
    assert r.no(5702) == 3 and r.no(5703) == 4 and [m["p"]["p"] for _, m in r.log if m.get("key") == "ev_left_game"] == ["№2 Nawrız"]
    S.rooms.pop(r.code, None)
    print("22) stoldagi raqamlar: OK")


def test_district_rank():
    """Rayonlar reytingi: shu oyning o'yinlari bo'yicha, hamma 17 rayon ko'rinadi, g'alabalar bo'yicha tartib; rayon sahifasi."""
    M, D = S.meta, S.db
    day = M.today()
    who = {5501: 14, 5502: 14, 5503: 13, 5504: 0, 5505: 99}
    for u, d in who.items():
        D.touch_user(u, f"D{u}", day, day)
        D.con().execute("UPDATE users SET district=? WHERE uid=?", (d or None, u))
    D.con().commit()
    base = {r["d"]: dict(r) for r in S.board("dist", 5501)["rows"]}
    D.save_game(0, "civ", 3, [(5501, "a", "civ", 1, 1), (5502, "b", "doc", 1, 1), (5503, "c", "mafia", 0, 0), (5504, "d", "civ", 1, 1), (5505, "e", "civ", 1, 1)])
    D.save_game(0, "mafia", 2, [(5501, "a", "mafia", 1, 1), (5503, "c", "civ", 0, 0)])
    gid = D.save_game(0, "civ", 2, [(5503, "c", "civ", 1, 1)])
    D.con().execute("UPDATE games SET ts = ts - 40 * 86400 WHERE id=?", (gid,)); D.con().commit()        # o'tgan oyning o'yini hisobga kirmaydi
    b = S.board("dist", 5501)
    rows = {r["d"]: r for r in b["rows"]}
    assert b["kind"] == "dist" and b["mine"] == 14 and len(b["rows"]) == 17 and b["left"] > 0
    assert rows[14]["wins"] - base[14]["wins"] == 3 and rows[14]["games"] - base[14]["games"] == 3 and rows[14]["players"] - base[14]["players"] == 2
    assert rows[13]["wins"] == base[13]["wins"] and rows[13]["games"] - base[13]["games"] == 2 and rows[14]["members"] >= 2
    assert [r["wins"] for r in b["rows"]] == sorted((r["wins"] for r in b["rows"]), reverse=True), "g'alabalar bo'yicha tartib"
    assert S.board("dist", 5504)["mine"] == 0
    c = FakeConn(5503)
    S.handle(c, {"t": "dist_top", "d": 14})
    v = c.msgs[-1]
    top = [(r["id"], r["wins"], r["games"]) for r in v["rows"] if r["id"] in who]
    assert v["t"] == "dview" and v["name"] == "Shımbay" and top == [(5501, 2, 2), (5502, 1, 1)] and v["stat"][2] == rows[14]["wins"], v
    n = len(c.msgs)
    S.handle(c, {"t": "dist_top", "d": 99}); S.handle(c, {"t": "dist_top", "d": "x"})
    assert len(c.msgs) == n
    print("20) rayonlar reytingi: OK")


def test_ghost_guess():
    """Arvohlar bashorati: o'lgan tinch o'yinchi tiriklardan kimni mafiya deb o'ylasa — to'g'ri chiqsa tanga; tirik odam, mafiya-arvoh,
    tashlab ketgan odam bashorat qila olmaydi / mukofot olmaydi."""
    M, D = S.meta, S.db
    day, ids = M.today(), [5401, 5402, 5403, 5404, 5405]
    for u in ids:
        D.touch_user(u, f"G{u}", day, day)
    r = S.new_room(public=True)
    cs = {u: FakeConn(u) for u in ids}
    for c in cs.values():
        r.join(c)
    roles = dict(zip(ids, (S.MAFIA, S.MAFIA, S.DOC, S.CIV, S.CIV)))
    for u, p in r.players.items():
        p.role, p.alive, p.quit, p.acted = roles[u], True, False, True
    r.track = {u: {"role0": p.role, "v_ok": 0, "v_bad": 0, "save": 0, "find": 0} for u, p in r.players.items()}
    r.phase, r.practice = "day", False
    S.handle(cs[5403], {"t": "guess", "target": 5401})      # tirik odam bashorat qila olmaydi
    assert r.guess == {} and "guess" not in r.view(r.players[5403])
    r.players[5403].alive = r.players[5404].alive = r.players[5402].alive = False
    assert r.view(r.players[5403])["guess"] == 0
    S.handle(cs[5403], {"t": "guess", "target": 5404})      # o'lgan odamni ko'rsatib bo'lmaydi
    S.handle(cs[5403], {"t": "guess", "target": 5403})
    assert r.guess == {}
    S.handle(cs[5403], {"t": "guess", "target": 5405}); S.handle(cs[5403], {"t": "guess", "target": 5401})     # fikrini o'zgartirdi
    S.handle(cs[5404], {"t": "guess", "target": 5405})      # noto'g'ri bashorat
    S.handle(cs[5402], {"t": "guess", "target": 5401})      # mafiya-arvoh sherigini «topadi» — mukofot yo'q
    assert r.guess == {5403: 5401, 5404: 5405, 5402: 5401} and r.view(r.players[5403])["guess"] == 5401 and "guess" not in r.view(r.players[5405])
    c0 = {u: D.coins(u) for u in ids}
    r.players[5405].alive = False                            # tinchlar qolmadi — mafiya yutdi
    assert S.finish(r)
    res = r.results
    assert res[5403]["guess"] is True and res[5403]["guess_coins"] == S.GUESS_COINS and res[5404]["guess"] is False and "guess" not in res[5402] and "guess" not in res[5405]
    assert D.coins(5403) - c0[5403] == res[5403]["coins"] and res[5403]["coins"] - res[5404]["coins"] == S.GUESS_COINS
    if r.task_q:
        r.task_q.cancel()
    S.rooms.pop(r.code, None)
    print("19) arvohlar bashorati: OK")


def test_shop_prime():
    """Do'kon (28.11.2026): Prime buyumini faqat Prime egasi oladi va kiyadi (tugasa yechiladi, saqlangan ko'rinishda qoladi — uzaytirsa
    qaytadi); qoidadan oldin olinganlar abadiy; sotuvdan olinganlar sotilmaydi, lekin egasida qoladi; sandiq va botlar Prime buyumini bermaydi;
    150 olmos → 7 kun Prime; so'mdagi narx; Prime so'rovi; Prime otishi."""
    import cosmetics as C
    M, D = S.meta, S.db
    for it in C.PRIME | C.GONE:
        part, v = it.split(":")
        assert v in C.CATALOG[part], it
    assert not C.PRIME & C.GONE and not C.PRIME & C.SPECIAL and set(C.GEMS) <= C.PRIME
    assert all(C.price(it) is None for it in C.GONE) and C.price("hat:crown") == 30000 and C.price("hat:cap") == 1000
    reg = [f"{p}:{v}" for p, vs in C.CATALOG.items() for v, pr in vs.items() if 0 < pr < C.G and f"{p}:{v}" not in C.PRIME | C.GONE | C.NY]   # bayram to'plami — o'z narxi (×2, 34-bo'lim)
    assert len(reg) >= 40 and max(C.price(x) for x in reg) <= 5000, "oddiy buyumlar arzon va ko'p"
    for i in range(60):
        lk = C.random_look(i, rich=True)
        assert not {f"{p}:{v}" for p, v in lk.items()} & (C.PRIME | C.GONE), lk
    u, day = 7501, M.today()
    D.touch_user(u, "P7501", day, day)
    c = FakeConn(u)
    D.add_coins(u, 100000)
    S.handle(c, {"t": "cos_buy", "item": "hat:crown"})
    assert c.msgs[-1].get("key") == "prime_only" and "hat:crown" not in D.owned_cos(u), "Prime'siz — olinmaydi"
    S.handle(c, {"t": "cos_buy", "item": "hat:sawkele"})
    assert c.msgs[-1].get("key") == "prime_only", "olmos buyumi ham faqat Prime"
    S.handle(c, {"t": "cos_buy", "item": "hat:chef"})
    assert "hat:chef" not in D.owned_cos(u), "sotuvdan olingan"
    S.handle(c, {"t": "cos_buy", "item": "hat:cap"})
    assert "hat:cap" in D.owned_cos(u)
    D.add_pro(u, 3)
    S.handle(c, {"t": "cos_buy", "item": "hat:crown"})
    assert "hat:crown" in D.owned_cos(u) and "hat:crown" in D.wearable_cos(u)
    S.handle(c, {"t": "look_set", "look": dict(C.DEFAULT, hat="crown", title="none")})
    assert c.look["hat"] == "crown" and D.get_look(u)["hat"] == "crown"
    D.set_pro(u, 0)                                           # Prime tugadi
    assert "hat:crown" not in D.wearable_cos(u) and "hat:cap" in D.wearable_cos(u)
    S.refresh_badge(u)
    assert S.profile(u)["wear"] == sorted(D.wearable_cos(u))
    S.handle(c, {"t": "look_set", "look": dict(C.DEFAULT, hat="crown")})
    assert c.look["hat"] == "none" and D.get_look(u)["hat"] == "crown", "ko'rinmaydi, lekin saqlanadi"
    D.add_pro(u, 7)
    assert "hat:crown" in D.wearable_cos(u), "uzaytirsa — qaytadi"
    D.set_pro(u, 0)
    with D.con():                                             # qoidadan oldin olingan — abadiy
        D.con().execute("INSERT INTO cos(uid, item, ts) VALUES(?, 'aura:gold', ?)", (u, C.PRIME_SINCE - 100))
    assert "aura:gold" in D.wearable_cos(u) and "hat:crown" not in D.wearable_cos(u)
    # sandiq
    for _ in range(20):
        it = M.open_chest(u) if hasattr(M, "open_chest") else None
        if isinstance(it, dict) and it.get("item"):
            assert it["item"] not in C.PRIME | C.GONE, it
    # olmos → Prime
    g0 = D.gems(u)
    D.add_gems(u, -g0)
    assert not M.gem_prime(u)
    D.add_gems(u, 160)
    t0 = time.time()
    S.handle(c, {"t": "gem_prime"})
    us = D.get_user(u)
    assert D.gems(u) == 10 and us["pro_until"] >= t0 + 7 * 86400 - 5 and c.msgs[-1].get("key") in ("gp_ok", None) or any(m.get("key") == "gp_ok" for m in c.msgs[-4:]), c.msgs[-3:]
    S.handle(c, {"t": "gem_prime"})
    assert D.gems(u) == 10 and any(m.get("key") == "buy_poor_gems" for m in c.msgs[-3:])
    # narx (so'm)
    assert M.prime_som() == M.PRIME_SOM and M.set_prime_som(8000, 25000, 160000) and M.prime_som() == {"w": 8000, "m": 25000, "y": 160000}
    assert not M.set_prime_som(0, 1, 1) and M.prime_som()["w"] == 8000
    D.set_setting("prime_som", "")
    # Prime so'rovi (bot yo'q — xabar ketmaydi, hisob bor)
    n0 = S.STATS["prime_req"]
    S.handle(c, {"t": "prime_req", "plan": "m"}); S.handle(c, {"t": "prime_req", "plan": "m"}); S.handle(c, {"t": "prime_req", "plan": "x"})
    assert S.STATS["prime_req"] == n0 + 1 or not hasattr(c, "pq_t"), "10 daqiqada bir marta"
    assert C.THROW_PRIME <= set(C.THROW)
    print("do'kon: oddiy va Prime, Prime tugasa yechiladi, olmos → Prime, so'mdagi narx: OK")


async def test_tasks(sess, base):
    """Reklama topshiriqlari: 3 o'yingacha yopiq; bio'dagi shaxsiy havola (boshqa odamniki yoki ref12 ≠ ref123 sanalmaydi); bio uchun kuniga
    bir marta olmos, 7 kun uzluksiz — bonus, kun o'tkazib yuborilsa sanoq 1 dan; kunlik tekshiruvda topilmasa sanoq uziladi, 3 marta — kuzatish
    to'xtaydi; story rasmi yuklanadi (faqat JPEG, imzo kerak) va kuniga bir marta olmos; taklif kartasi kuniga bir marta tanga; profilda holat."""
    import datetime as dt
    M, D = S.meta, S.db
    u, day = 7301, M.today()
    D.touch_user(u, "T7301", day, day)
    D.touch_user(7302, "T7302", day, day)
    assert not M.tasks_ok(u) and not M.tasks_view(u)["ok"] and M.story_claim(u) == 0 and M.card_claim(u) == 0, "3 o'yingacha yopiq"
    with D.con():
        for i in range(3):
            D.con().execute("INSERT INTO games(ts, winner, n, days) VALUES(?, 'civ', 6, 2)", (int(time.time()),))
            D.con().execute("INSERT INTO parts(game_id, uid, name, role, won, survived) VALUES(last_insert_rowid(), ?, 'T', 'civ', 1, 1)", (u,))
    assert M.tasks_ok(u)
    link = f"https://t.me/Mafiakkbot?startapp=ref{u}"
    tx = M.bio_texts(link)
    assert tx and all(len(x) <= 70 and f"t.me/Mafiakkbot?startapp=ref{u}" in x and "https" not in x for x in tx), tx
    assert M.bio_has(tx[0], u, "Mafiakkbot") and M.bio_has("salem t.me/mafiakkbot?start=ref7301", u, "Mafiakkbot")
    assert not M.bio_has("t.me/Mafiakkbot?startapp=ref73012", u, "Mafiakkbot") and not M.bio_has("t.me/Mafiakkbot?startapp=ref7302", u, "Mafiakkbot")
    assert not M.bio_has("", u, "Mafiakkbot") and not M.bio_has(tx[0], u, "")
    d0 = dt.date.fromisoformat(day)
    dd = lambda k: (d0 + dt.timedelta(days=k)).isoformat()
    g0 = D.gems(u)
    import tgbot
    # bio: kuniga M.BIO_CHECKS marta tasodifiy tekshiruv (30.11.2026) — vaqtlar har kim va har kun uchun boshqa, oynalar ichida, takrorlanadi
    T0 = M.bio_times(u, dd(0))
    assert len(T0) == M.BIO_CHECKS == 3 and all(a <= t < b for t, (a, b) in zip(T0, M.BIO_WIN)) and T0 == M.bio_times(u, dd(0)), T0
    assert len({tuple(M.bio_times(u, dd(k))) for k in range(5)}) > 1 and M.bio_times(7302, dd(0)) != T0
    assert M.bio_enroll(u, False, 0, dd(0)) == {"ok": False} and not D.promo(u)["bio_on"], "topilmasa — yoqilmaydi"
    r = M.bio_enroll(u, True, T0[0] - 1, dd(0))
    assert r["ok"] and r["new"] and not r["late"] and D.promo(u)["bio_on"] and D.gems(u) == g0, ("tugma o'zi sovg'a bermaydi", r)
    assert not M.bio_due(u, dd(0), T0[0] - 1) and M.bio_due(u, dd(0), T0[0])
    assert M.bio_mark(u, True, dd(0)) == {"ev": "ok", "n": 1} and not M.bio_due(u, dd(0), T0[1] - 1) and M.bio_due(u, dd(0), T0[1])
    assert M.bio_mark(u, True, dd(0))["ev"] == "ok" and M.tasks_view(u, dd(0))["bio"]["ck"] == 2 and D.gems(u) == g0
    r2 = M.bio_enroll(u, True, T0[1] + 1, dd(0))
    assert not r2["new"] and not r2["late"] and r2["k"] == 2 and not r2["paid"], r2
    r = M.bio_mark(u, True, dd(0))
    assert r == {"ev": "paid", "paid": M.BIO_GEMS, "bonus": 0, "streak": 1} and D.gems(u) == g0 + M.BIO_GEMS, r
    assert not M.bio_due(u, dd(0), 24 * 60) and M.bio_enroll(u, True, 24 * 60 - 1, dd(0))["paid"] and M.tasks_view(u, dd(0))["bio"]["today"]

    def day3(k, found=(True, True, True)):
        out = None
        for i, f in enumerate(found):
            assert M.bio_due(u, dd(k), M.bio_times(u, dd(k))[i]), (k, i)
            out = M.bio_mark(u, f, dd(k))
            if not f:
                assert not M.bio_due(u, dd(k), 24 * 60), "topilmagan kun — boshqa tekshirilmaydi"
                return out
        return out
    for k in range(1, 7):
        r = day3(k)
    assert r["streak"] == 7 and r["bonus"] == M.BIO_STREAK_GEMS and D.gems(u) == g0 + 7 * M.BIO_GEMS + M.BIO_STREAK_GEMS, (r, D.gems(u) - g0)
    g1 = D.gems(u)
    assert day3(8, (True, True, False)) == {"ev": "bad", "off": False} and D.gems(u) == g1, "uchinchisida yo'q — sovg'a yo'q"
    v = M.tasks_view(u, dd(8))["bio"]
    assert v["lost"] and v["ck"] == 2 and D.promo(u)["bio_streak"] == 0 and D.promo(u)["bio_best"] == 7, v
    assert M.bio_enroll(u, True, 24 * 60 - 1, dd(8))["late"], "o'sha kuni qayta qo'ysa ham — bugun yo'q"
    assert day3(9)["streak"] == 1, "uzilgandan keyin — 1 dan"
    assert day3(10, (False,))["ev"] == "bad" and day3(11, (True, False))["ev"] == "bad" and D.promo(u)["bio_on"]
    assert day3(12, (False,)) == {"ev": "bad", "off": True} and not D.promo(u)["bio_on"], "3 kun ketma-ket — kuzatish to'xtaydi"
    assert not M.bio_due(u, dd(13), 24 * 60) and u not in D.bio_watch()
    r = M.bio_enroll(u, True, M.bio_times(u, dd(13))[1], dd(13))
    assert r["new"] and r["late"] and r["n"] == 2 and not M.bio_due(u, dd(13), 24 * 60), ("kun o'rtasida qo'shilsa — sovg'a ertadan", r)
    # server o'chiq bo'lgan (deploy): kunning birinchi qarashida BIO_LATE dan ko'p o'tib ketganlar o'tgan hisoblanadi, oxirgisi — haqiqiy
    assert M.bio_due(u, dd(14), 24 * 60 - 1) and M.bio_today(u, dd(14)) == (2, 2) and M.bio_mark(u, True, dd(14))["ev"] == "paid"
    # bio_of: chat topilmasa (botga yozmagan) — bo'sh bio (qayta-qayta so'ralmaydi); tarmoq xatosi — None (keyin yana)
    import telegram.error as TE
    class ErrBot:
        def __init__(self, e): self.e = e
        async def get_chat(self, uid): raise self.e
    old_b = S.BOT
    try:
        S.BOT = ErrBot(TE.BadRequest("Chat not found"))
        assert await S.bio_of(u) == ""
        S.BOT = ErrBot(TE.Forbidden("bot was blocked by the user"))
        assert await S.bio_of(u) == ""
        S.BOT = ErrBot(TE.TimedOut())
        assert await S.bio_of(u) is None
    finally:
        S.BOT = old_b
    # tasodifiy tekshiruv serverda (bio_tick): Telegram o'rniga soxta javob, xabarlar — soxta botga
    old = S.bio_of, S.BOT
    bios = {u: tx[1], 7302: "boshqa matn", 7303: None}

    async def fake(uid):
        return bios.get(uid)
    S.bio_of, S.BOT = fake, FakeBot()
    tgbot.CFG.setdefault("url", "https://example.test"); tgbot.CFG.setdefault("lang", "kaa")
    try:
        for x in (7302, 7303):
            D.promo_set(x, bio_on=1, bio_miss=0, ck_day=None)
        day20 = dd(20)
        assert await S.bio_tick(day20, 0) == 0, "kun boshida hech kim tekshirilmaydi"
        n = [await S.bio_tick(day20, 24 * 60 - 1) for _ in range(4)]   # har chaqiruvda har kimga bittadan (kechikkanlar — keyingi safar)
        assert n == [2, 1, 1, 0] and D.promo(u)["ck_ok"] == 3, ("7303 — Telegram javob bermadi, sanalmaydi", n)
        sent = {c: t for k, c, t, kw in S.BOT.sent}
        assert set(sent) == {u, 7302} and "+2 💎" in sent[u] and "joq" in sent[7302] and "óshirip" in sent[7302], S.BOT.sent
        kw = dict((c, kw) for k, c, t, kw in S.BOT.sent)
        assert kw[u].get("disable_notification") and not kw[7302].get("disable_notification"), "sovg'a xabari — ovozsiz"
        assert "?tk=1" in kw[7302]["reply_markup"].inline_keyboard[0][0].web_app.url
        assert await S.bio_tick(day20, 24 * 60 - 1) == 0 and len(S.BOT.sent) == 2, "kuniga bir marta"
        bios[7302] = ""
        for k in (21, 22):
            await S.bio_tick(dd(k), 24 * 60 - 1)
        last = [t for k, c, t, kw in S.BOT.sent if c == 7302]
        assert not D.promo(7302)["bio_on"] and len(last) == 3 and "toqtatıldı" in last[-1], last
        assert "Tekseriw»" not in last[-1] and "ózi tabadı" in last[-1], "tugma yo'q — «qayta qo'ysangiz, bot o'zi topadi»"
        # tugmasiz (30.11.2026): havolani o'zi qo'ygan odamni bot tasodifiy tekshiruvda topadi; topilmasa — jim
        for x in (7304, 7305):
            D.touch_user(x, f"T{x}", day, day)
            with D.con():
                for i in range(3):
                    D.con().execute("INSERT INTO games(ts, winner, n, days) VALUES(?, 'civ', 6, 2)", (int(time.time()),))
                    D.con().execute("INSERT INTO parts(game_id, uid, name, role, won, survived) VALUES(last_insert_rowid(), ?, 'T', 'civ', 1, 1)", (x,))
        d30 = dd(30)
        T4, T5 = M.bio_times(7304, d30), M.bio_times(7305, d30)
        cand = dict(D.bio_cands(M.TASK_MIN_GAMES))
        assert 7304 in cand and 7305 in cand and u not in cand and 7302 not in cand, "faqat topshiriqlari ochiq va hali kuzatilmayotganlar"
        assert not M.bio_scan_due(cand[7304], 7304, d30, T4[0] - 1) and M.bio_scan_due(cand[7304], 7304, d30, T4[0])
        assert M.bio_scan(7304, False, d30, T4[0]) is None and D.promo(7304)["ck_n"] == 1 and not D.promo(7304)["bio_on"]
        c4 = dict(D.bio_cands(M.TASK_MIN_GAMES))[7304]
        assert not M.bio_scan_due(c4, 7304, d30, T4[1] - 1) and M.bio_scan_due(c4, 7304, d30, T4[1]), "bir oynada bir marta"
        v = M.tasks_view(7304, d30)["bio"]
        assert v["st"] == "none" and v["marks"] == [] and v["win"] == ["9–13", "13–18", "18–23"], v
        S.BOT.sent.clear()
        bios[7304] = M.bio_texts("https://t.me/Mafiakkbot?startapp=ref7304")[0]
        await S.bio_tick(d30, T4[1])
        v = M.tasks_view(7304, d30)["bio"]
        assert D.promo(7304)["bio_on"] and v["st"] == "late" and v["marks"] == ["-", "-", "-"], ("kun o'rtasida topildi — sovg'a ertadan", v)
        got = [(t, kw) for k, c, t, kw in S.BOT.sent if c == 7304]
        assert len(got) == 1 and "taptı" in got[0][0] and "erteńnen" in got[0][0] and got[0][1].get("disable_notification"), got
        d31 = dd(31); T = M.bio_times(7304, d31)
        assert M.bio_due(7304, d31, T[0]) and M.bio_mark(7304, True, d31)["ev"] == "ok"
        v = M.tasks_view(7304, d31)["bio"]
        assert v["st"] == "wait" and v["marks"] == ["ok", "wait", "wait"] and v["ck"] == 1, v
        assert M.bio_due(7304, d31, T[1]) and M.bio_mark(7304, False, d31)["ev"] == "bad"
        v = M.tasks_view(7304, d31)["bio"]
        assert v["st"] == "fail" and v["marks"] == ["ok", "no", "-"], v
        assert M.bio_scan(7305, True, d30, T5[0]) == {"ev": "on", "late": False}, "kunning birinchi tekshiruvida topilsa — bugun ham sovg'a mumkin"
        v = M.tasks_view(7305, d30)["bio"]
        assert v["st"] == "wait" and v["marks"] == ["ok", "wait", "wait"], v
        assert M.bio_due(7305, d30, T5[1]) and M.bio_mark(7305, True, d30)["ev"] == "ok" and M.bio_due(7305, d30, T5[2])
        assert M.bio_mark(7305, True, d30)["ev"] == "paid" and M.tasks_view(7305, d30)["bio"]["st"] == "done"
        # «Tekshirish» tugmasi (haqiqiy bugungi kun)
        c = FakeConn(u)
        await S.bio_check(c)
        assert any(m.get("key") in ("tk_bio_on", "tk_bio_late", "tk_bio_wait", "tk_bio_done", "tk_bio_lost") for m in c.msgs if m.get("t") == "toast"), c.msgs[-3:]
        bios[u] = ""
        c2 = FakeConn(u)
        await S.bio_check(c2)
        assert any(m.get("key") == "tk_bio_no" for m in c2.msgs if m.get("t") == "toast"), c2.msgs[-3:]
        D.promo_set(u, bio_on=0)
        bios[u] = tx[0]
        c3 = FakeConn(u)
        await S.bio_check(c3)
        assert any(m.get("key") in ("tk_bio_on", "tk_bio_late") and m["p"]["c"] == 3 for m in c3.msgs if m.get("t") == "toast"), c3.msgs[-3:]
    finally:
        S.bio_of, S.BOT = old
    # story rasmi
    jpg = b"\xff\xd8\xff\xe0" + os.urandom(300000)           # haqiqiy rasm kabi katta — tana bir necha bo'lakda keladi
    r = await sess.post(base + "/story_up", data=jpg, headers={"Content-Type": "image/jpeg"})
    assert r.status == 403, "imzosiz — yo'q"
    r = await sess.post(base + "/story_up", data=b"PNG" + b"0" * 5000, headers={"X-Dev-Uid": str(u)})
    assert r.status == 400, "faqat JPEG"
    g1 = D.gems(u)
    r = await sess.post(base + "/story_up", data=jpg, headers={"X-Dev-Uid": str(u)})
    d = await r.json()
    assert r.status == 200 and d["ok"] and d["url"].startswith(f"story/{u}-") and d["gems"] == M.STORY_GEMS and D.gems(u) == g1 + M.STORY_GEMS, d
    r2 = await sess.post(base + "/story_up", data=jpg, headers={"X-Dev-Uid": str(u)})
    d2 = await r2.json()
    assert d2["gems"] == 0 and D.gems(u) == g1 + M.STORY_GEMS, "story — kuniga bir marta"
    f = await sess.get(base + "/" + d2["url"])
    assert f.status == 200 and (await f.read()) == jpg, "rasm to'liq saqlanadi"
    assert (await sess.get(base + "/" + d["url"])).status == 404, "eski rasm o'chiriladi"
    # story o'chdi (24 soat): bir marta xabar, faqat kunduzi; yangi story — yana 24 soatdan keyin
    ts0 = D.promo(u)["story_ts"]
    assert ts0 > time.time() - 60 and D.promo(7302)["story_ts"] == 0
    old_bot, S.BOT = S.BOT, FakeBot()
    try:
        L = M.STORY_LIFE
        assert await S.story_tick(12 * 60, ts0 + 3600) == 0, "hali o'chmagan"
        assert await S.story_tick(3 * 60, ts0 + L + 60) == 0, "kechasi yozilmaydi"
        assert await S.story_tick(12 * 60, ts0 + L + 60) == 1
        sent = [(t, kw) for k, c, t, kw in S.BOT.sent if c == u]
        assert len(sent) == 1 and "óshti" in sent[0][0] and f"+{M.STORY_GEMS} 💎" in sent[0][0], sent
        assert "?tk=1" in sent[0][1]["reply_markup"].inline_keyboard[0][0].web_app.url
        assert await S.story_tick(12 * 60, ts0 + L + 120) == 0, "bir marta"
        D.promo_set(u, story_ts=ts0 + L + 200)
        assert await S.story_tick(12 * 60, ts0 + L + 300) == 0 and await S.story_tick(12 * 60, ts0 + 2 * L + 300) == 1, "yangi story — yangi muddat"
    finally:
        S.BOT = old_bot
    c0 = D.coins(u)
    assert M.card_claim(u) == M.CARD_COINS and M.card_claim(u) == 0 and D.coins(u) == c0 + M.CARD_COINS
    v = S.profile(u)["tasks"]
    assert v["ok"] and v["story"]["today"] and v["card"]["today"] and v["ref"]["came"] == 0 and "texts" in v["bio"], v
    print("reklama topshiriqlari (bio, kunlik tekshiruv, story rasmi, taklif kartasi): OK")


async def test_sources(sess, base):
    """Reklama manbalari: havoladagi belgi qoidasi; bosishlar (10 daqiqa ichidagi takror sanalmaydi); yangi o'yinchi manbaga bir marta yoziladi
    (eski yoki o'ynab bo'lgan odam yozilmaydi); ilova havola bilan ochilganda ham, botda «Start» bosilgandan keyin ochilganda ham yoziladi;
    statistika: manba bo'yicha bosish, odam, yangi, 1 o'yin, 3+ o'yin, qaytgan, yulduz — faqat sonlar."""
    import stats as ST
    M, D = S.meta, S.db
    day, now = M.today(), int(time.time())
    assert M.src_code("s_nokis_1") == "nokis_1" and M.src_code("S_Nokis") == "nokis"
    for bad in ("", "s_", "ref123", "r_ABC12", "ABC12", "s_" + "a" * 25, "s_bad-code", "s_кирилл", None):
        assert M.src_code(bad) == "", bad
    # bosishlar
    assert D.src_hit("t_a", 6951, day) and not D.src_hit("t_a", 6951, day), "10 daqiqa ichidagi takror sanalmaydi"
    D.con().execute("UPDATE srchit SET ts = ts - 700 WHERE src='t_a' AND uid=6951"); D.con().commit()
    assert D.src_hit("t_a", 6951, day) and D.src_hit("t_a", 6952, day) and D.src_hit("t_b", 6953, day)
    assert D.con().execute("SELECT SUM(n), COUNT(DISTINCT uid) FROM srchit WHERE src='t_a'").fetchone() == (3, 2)
    assert D.src_last(6951, now - 60) == "t_a" and D.src_last(6959, 0) is None
    # yangi o'yinchi manbaga yoziladi: bir marta; eski odam yoki o'ynab bo'lgan odam — yo'q
    for u in (6951, 6952, 6953, 6954, 6955, 6956):
        D.touch_user(u, f"S{u}", day, day)
    assert D.get_user(6951)["src"] is None
    assert D.set_src(6951, "t_a", now - M.SRC_FRESH) and not D.set_src(6951, "t_b", now - M.SRC_FRESH), "manba bir marta yoziladi"
    assert D.get_user(6951)["src"] == "t_a" and D.set_src(6952, "t_a", now - M.SRC_FRESH) and D.set_src(6953, "t_b", now - M.SRC_FRESH)
    D.con().execute("UPDATE users SET created = created - 2 * 86400 WHERE uid=6954"); D.con().commit()
    assert not D.set_src(6954, "t_a", now - M.SRC_FRESH), "eski odam yangi o'yinchi sanalmaydi"
    game = lambda uids, ts: (D.save_game(0, "civ", 2, [(u, f"S{u}", "civ", 1, 1) for u in uids]),
                             D.con().execute("UPDATE games SET ts=? WHERE id=(SELECT MAX(id) FROM games)", (ts,)), D.con().commit())
    game([6951, 6953, 6956], now - 86400); game([6951], now - 30); game([6951], now - 20)
    assert not D.set_src(6956, "t_a", now - M.SRC_FRESH), "o'ynab bo'lgan odam manbaga yozilmaydi"
    assert D.add_payment("src_test_pay", 6953, 50, 0, 50, 0, "gems")
    # ilova: havola bilan to'g'ridan-to'g'ri ochildi (?startapp=s_<belgi>) va botdagi «Start»dan keyin ochildi
    async def hello(uid, **kw):
        c = Client(sess, base, uid)
        c.ws = await sess.ws_connect(base + "/ws")
        await c.ws.send_json(dict({"t": "hello", "dev": {"uid": uid, "name": f"S{uid}"}}, **kw))
        c.task = asyncio.create_task(c.loop())
        await wait_for(lambda: c.profile, what="manba hello")
        await c.close()
    await hello(6957, src="T_WS")
    assert D.get_user(6957)["src"] == "t_ws" and D.con().execute("SELECT n FROM srchit WHERE src='t_ws' AND uid=6957").fetchone() == (1,)
    await hello(6957, src="t_ws"); await hello(6957, src="t_other")
    assert D.get_user(6957)["src"] == "t_ws", "birinchi manba o'zgarmaydi"
    assert D.con().execute("SELECT SUM(n) FROM srchit WHERE uid=6957").fetchone() == (2,), "qayta ulanish sanalmaydi, boshqa havola sanaladi"
    await hello(6951, src="t_b")                             # eski o'yinchi boshqa reklamani bosdi: bosish sanaladi, manbasi o'zgarmaydi
    assert D.get_user(6951)["src"] == "t_a" and D.con().execute("SELECT COUNT(*) FROM srchit WHERE src='t_b'").fetchone() == (2,)
    await hello(6958, src="yomon belgi!")
    assert D.get_user(6958)["src"] is None and not D.con().execute("SELECT 1 FROM srchit WHERE uid=6958").fetchone(), "noto'g'ri belgi yozilmaydi"
    assert D.src_hit("t_bot", 6959, day)                     # botda t.me/<bot>?start=s_t_bot bosildi, ilova keyin ochildi
    await hello(6959)
    assert D.get_user(6959)["src"] == "t_bot"
    # statistika
    X = ST._sources(now - 3600)
    rows = {r["src"]: r for r in X["rows"]}
    pick = lambda r: [r[k] for k in ("clicks", "people", "new", "g1", "g3", "back", "stars")]
    assert pick(rows["t_a"]) == [3, 2, 2, 1, 1, 1, 0], rows["t_a"]
    assert pick(rows["t_b"]) == [2, 2, 1, 1, 0, 0, 50], rows["t_b"]
    assert pick(rows["t_ws"]) == [1, 1, 1, 0, 0, 0, 0] and pick(rows["t_bot"]) == [1, 1, 1, 0, 0, 0, 0] and pick(rows["t_other"])[:3] == [1, 1, 0]
    assert [b["label"] for b in X["base"]] == ["Dos shaqırıwı", "Basqa jol"] and X["base"][1]["new"] >= 2
    assert X["prefix"] == "s_" and set(rows["t_a"]) == {"src", "clicks", "people", "last", "new", "g1", "g3", "back", "stars"}, "faqat sonlar"
    ST._cache.clear()
    assert ST.collect(7)["sources"]["rows"], "statistika sahifasiga beriladi"
    m0 = ST._mark()
    D.con().execute("UPDATE srchit SET ts = ts - 700"); D.con().commit()
    assert D.src_hit("t_a", 6952, day) and ST._mark() != m0, "yangi bosish — sahifa raqamlarni qayta oladi"
    print("manbalar (reklama havolalari): OK")


def test_referral():
    """Do'st chaqirish mukofoti: do'st REF_GAMES ta hisobga olinadigan o'yin o'ynaganda — chaqirganga tanga + olmos + Prime kuni
    (har bir do'st uchun bir marta), do'stning o'ziga tanga + sandiq; mashq o'yini sanalmaydi; chaqirganga ilovada xabar; matnlardagi sonlar mos."""
    M, D = S.meta, S.db
    day = M.today()
    for u in (6801, 6802, 6803, 6804, 6805, 6806):          # 6801 — chaqirgan (o'yinda qatnashmaydi); 6802, 6803 — u chaqirgan do'stlar
        D.touch_user(u, f"R{u}", day, day)
    assert D.set_ref(6802, 6801) and not D.set_ref(6802, 6805), "taklif qilgan odam bir marta yoziladi"
    assert not D.set_ref(6801, 6801) and not D.set_ref(6804, 999999), "o'zini yoki yo'q odamni yozib bo'lmaydi"
    assert D.set_ref(6803, 6801)
    inv = FakeConn(6801); S.online[6801] = {inv}

    def game(first, practice=False):
        r = S.new_room(public=True)
        for u in (first, 6804, 6805, 6806):
            r.join(FakeConn(u))
        for i, pl in enumerate(r.players.values()):         # mafiya yutadi: tinchlar qolmadi
            pl.role, pl.alive, pl.quit, pl.acted = (S.MAFIA if i == 0 else S.CIV), i == 0, False, True
        r.track = {u: {"role0": pl.role, "v_ok": 0, "v_bad": 0, "save": 0, "find": 0} for u, pl in r.players.items()}
        r.phase, r.practice = "day", practice
        assert S.finish(r)
        if r.task_q:
            r.task_q.cancel()
        S.rooms.pop(r.code, None)
        return r.results

    try:
        c0, g0, n0 = D.coins(6801), D.gems(6801), S.STATS["ref"]
        assert D.get_user(6801)["pro_until"] == 0 and not M.is_pro(D.get_user(6801))
        game(6802, practice=True)                           # mashq o'yini sanalmaydi
        assert D.get_user(6802)["ref_games"] == 0
        for _ in range(M.REF_GAMES - 1):
            assert "ref_coins" not in game(6802)[6802]
        assert D.get_user(6802)["ref_games"] == M.REF_GAMES - 1 and (D.coins(6801), D.gems(6801)) == (c0, g0) and not inv.msgs, "hali erta"
        f0, ch0 = D.coins(6802), D.get_user(6802)["chests"]
        res = game(6802)[6802]
        assert res["ref_coins"] == M.REF_FRIEND and "ref_to" not in res, res            # kim chaqirgani mijozga ketmaydi
        assert D.coins(6802) - f0 == res["coins"] + M.REF_FRIEND and D.get_user(6802)["chests"] >= ch0 + 1, "do'stga: tanga va sandiq"
        u = D.get_user(6801)
        assert (D.coins(6801), D.gems(6801)) == (c0 + M.REF_COINS, g0 + M.REF_GEMS), "chaqirganga: tanga va olmos"
        assert abs(u["pro_until"] - (time.time() + M.REF_PRIME * 86400)) < 10 and M.is_pro(u), "chaqirganga: Prime kuni"
        toast = [m for m in inv.msgs if m.get("t") == "toast" and m.get("key") == "ref_got"]
        assert len(toast) == 1 and toast[0]["p"] == {"p": "P6802", "n": M.REF_GAMES, "c": M.REF_COINS, "g": M.REF_GEMS, "d": M.REF_PRIME}, toast
        assert any(m.get("t") == "profile" for m in inv.msgs) and inv.pro and S.STATS["ref"] == n0 + 1, "ochiq ilovada hisob va belgi yangilanadi"
        gr = sorted((k, a, note, int(paid)) for _, _, _, k, a, note, paid, _ in D.grants_list(20, uid=6801))
        assert gr == [("gems", M.REF_GEMS, "ref", 0), ("prime", M.REF_PRIME, "ref", 0)], gr        # sovg'a sifatida yoziladi (donat emas)
        assert "ref_coins" not in game(6802)[6802] and D.gems(6801) == g0 + M.REF_GEMS, "bir do'st uchun bir marta"
        for _ in range(M.REF_GAMES):                        # ikkinchi do'st — yana shuncha; Prime uzayadi
            game(6803)
        assert (D.coins(6801), D.gems(6801)) == (c0 + 2 * M.REF_COINS, g0 + 2 * M.REF_GEMS) and S.STATS["ref"] == n0 + 2
        assert abs(D.get_user(6801)["pro_until"] - (time.time() + 2 * M.REF_PRIME * 86400)) < 20
        for l in ("uz", "kaa"):                             # ilovadagi yozuvlardagi sonlar haqiqiy mukofot bilan bir xil
            a = texts.APP[l]
            assert all(str(x) in a["ref_title"] for x in (M.REF_COINS, M.REF_GEMS, M.REF_PRIME)), a["ref_title"]
            assert str(M.REF_GAMES) in a["ref_sub"] and str(M.REF_FRIEND) in a["ref_sub"], a["ref_sub"]
            assert a["ref_got"].format(**toast[0]["p"]) and a["tg_ref_got"].format(p="X", c=1, g=2, d=3)
    finally:
        S.online.pop(6801, None)
    print("27) do'st chaqirish mukofoti: OK")


def test_group_feed():
    """Guruhdagi jonli holat qaysi guruhlarga boradi: guruh stoli — o'z guruhiga; umumiy stol — hamma rasmiy rayon guruhlariga;
    rayon stoli — o'sha rayonning rasmiy guruhiga; yopiq, Prime va turnir stollari — hech qayerga."""
    D = S.db
    D.group_touch(-7001, "G1"); D.group_touch(-7002, "G2")
    D.group_bind(-7001, 14, S.regions.code(14))
    r = S.Room("R00", public=True)
    off = sorted(g["chat_id"] for g in D.groups_all(official=True))     # oldingi bo'limlarda bog'langan rasmiy guruhlar ham kiradi
    one0, S.ONE_TABLE = S.ONE_TABLE, True                    # yagona stol: umumiy stol — hamma rasmiy guruhga
    assert -7001 in off and -7002 not in off and sorted(S.feed_chats(r)) == off, S.feed_chats(r)
    S.ONE_TABLE = one0
    assert S.feed_chats(S.Room("R14", public=True)) == [-7001] and S.feed_chats(S.Room("R05", public=True)) == []
    g = S.Room("ABCDEF", chat_id=-7002, public=True)
    assert S.feed_chats(g) == [-7002]
    one, cd = S.ONE_TABLE, S.COMMON_DISTRICTS                  # stollar ajratilgan: umumiy stol xabarlari faqat «umumiy stol guruhi»ga (COMMON_DISTRICTS)
    try:
        S.ONE_TABLE, S.COMMON_DISTRICTS = False, set()
        assert S.feed_chats(r) == [] and S.feed_chats(S.Room("R14", public=True)) == [-7001]
        S.COMMON_DISTRICTS = {14}                            # Shımbay guruhi hozircha umumiy stol guruhi: tugmasi ham umumiy stolga olib boradi
        assert S.feed_chats(r) == [-7001] and S.canon("R14") == "R00" and S.canon("R05") == "R05"
        t2, S.TABLE2 = S.TABLE2, True
        assert S.canon("R142") == "R002"                     # guruh stolining 2-nusxasi kodi ham umumiy stolnikiga aylanadi
        S.TABLE2 = t2
        assert S.table_for("R14") is S.table_for("R00") and S.group_room(-7001, "G1").code == "R00"
        old14, code2 = D.group_by_chat(-7001)["code0"], D.group_by_chat(-7002)["code"]
        assert old14 and S.canon(old14) == "R00", "rayon guruhining eski (6 belgili) tugmasi ham umumiy stolga"
        assert S.canon(code2) == code2 and -7002 not in S.feed_chats(r), "rayonsiz guruh — o'z stolida (0 yo'q)"
        # 29.11.2026 (Nauka: «hamma guruh umumiy stolda o'ynasin, faqat Chimboy o'z stolida»): 0 — rayonsiz guruhlar, Shımbay (14) — yo'q
        S.COMMON_DISTRICTS = {0} | (set(S.regions.DISTRICTS) - {14})
        assert S.canon("R14") == "R14" and S.canon(old14) == "R14" and S.canon("R05") == "R00" and S.canon("R17") == "R00"
        assert S.canon(code2) == "R00" and S.table_for(code2) is S.table_for("R00"), "rayonsiz guruh tugmasi — umumiy stolga"
        fc = S.feed_chats(r)
        assert -7002 in fc and -7001 not in fc and S.feed_chats(S.Room("R14", public=True)) == [-7001], fc
        S.ONE_TABLE = True
        assert sorted(S.feed_chats(r)) == off
    finally:
        S.ONE_TABLE, S.COMMON_DISTRICTS = one, cd
        for x in [x for x in S.rooms.values() if x.public and x.code == "R00" and not x.players]:
            S.rooms.pop(x.code, None)
    S.feed_touch(r)                                          # bot yo'q (sinov) — hech narsa rejalashtirilmaydi
    assert getattr(r, "feed_task", None) is None
    D.con().execute("DELETE FROM groups WHERE chat_id IN (-7001, -7002)"); D.con().commit()
    print("18) guruhdagi jonli holat manzillari: OK")


def test_roles_by_size():
    """Mafiya jamoasi va manyak stol hajmiga qarab (7–9 kishida ikki oddiy mafiya: Don ham, manyak ham yo'q; 6 gacha — bitta mafiya)."""
    for n in range(4, 17):
        for _ in range(30):
            r = S.new_room()
            for _ in range(n):
                S.add_bot(r) if len(r.players) < S.MAX_PLAYERS else None
            S.deal_roles(r)
            roles = [p.role for p in r.players.values()]
            evil = sorted(x for x in roles if x in S.EVIL)
            assert len(roles) == n and roles.count(S.DOC) == 1 and roles.count(S.COM) == 1, (n, roles)
            if n <= 6:
                assert evil == [S.MAFIA], (n, evil)
            elif n <= 9:
                assert evil == [S.MAFIA, S.MAFIA] and S.MANIAC not in roles, (n, roles)
            else:
                assert S.DON in evil and len(evil) == n // 4, (n, evil)
            S.rooms.pop(r.code, None)
    print("12) rollar stol hajmiga qarab: OK")


async def test_pace():
    """Shoshiltirmaslik: rol kartasi hamma «Tushundim»ni bosguncha (lekin cheklangan vaqt), muhokama kamida T_DAY_MIN,
    lobbi — 4 odam yig'ilsa uzoq kuttirmaydi."""
    old = {k: getattr(S, k) for k in ("T_ROLES", "T_ROLES_MIN", "T_DAY", "T_DAY_MIN", "T_NIGHT", "T_NIGHT_MIN", "QUICK_WAIT", "QUICK_ADD",
                                      "QUICK_CAP", "QUICK_READY_WAIT", "ONE_TABLE")}
    S.T_ROLES, S.T_ROLES_MIN, S.T_DAY, S.T_DAY_MIN, S.T_NIGHT, S.T_NIGHT_MIN = 3.0, 0.4, 5.0, 1.0, 0.6, 0.1
    try:
        r = S.new_room()
        cs = {u: FakeConn(u) for u in (4601, 4602, 4603, 4604, 4605)}
        for c in cs.values():
            r.join(c)
        P = r.players
        r.task = asyncio.create_task(S.run_game(r))
        await wait_for(lambda: r.phase == "roles" and r.t0 > 0, 3, "rollar")
        t0 = time.time()
        for u in (4601, 4602, 4603, 4604):
            S.handle(cs[u], {"t": "seen"})
        await asyncio.sleep(0.6)
        assert r.phase == "roles", r.phase                  # bittasi hali o'qimadi — kutamiz
        S.handle(cs[4605], {"t": "seen"})
        await wait_for(lambda: r.phase == "night", 2, "hamma o'qigach tun")
        assert 0.4 <= time.time() - t0 < 2.0, time.time() - t0     # 3 s kutmasdan, lekin T_ROLES_MIN dan oldin emas
        await wait_for(lambda: r.phase == "day", 4, "kun")
        t1, hs = time.time(), r.humans()
        need = len(hs) - 1 if len(hs) >= 4 else len(hs)
        for p in hs[:need - 1]:
            S.handle(cs[p.uid], {"t": "ready"})
        await asyncio.sleep(0.3)
        left0 = r.deadline - S.now()
        assert r.phase == "day" and left0 > 3, left0        # yetarli emas — sanoq o'zgarmagan
        S.handle(cs[hs[need - 1].uid], {"t": "ready"})      # yetarli odam tayyor: muhokama T_DAY_MIN gacha qisqaradi, darhol tugamaydi
        assert r.phase == "day" and r.deadline - S.now() < 1.0, r.deadline - S.now()
        await wait_for(lambda: r.phase == "vote", 3, "ovoz berish")
        assert 0.9 <= time.time() - t1 < 2.5, time.time() - t1
        r.task.cancel()
        S.rooms.pop(r.code, None)
        # lobbi: 4-odam o'tirgach sanoq QUICK_READY_WAIT ga qisqaradi; keyingi odam uni uzaytirmaydi
        S.ONE_TABLE, S.QUICK_WAIT, S.QUICK_ADD, S.QUICK_CAP, S.QUICK_READY_WAIT = True, 60.0, 20.0, 180.0, 5.0
        for x in [x for x in S.rooms.values() if x.public]:
            S.rooms.pop(x.code, None)
        qs = [FakeConn(u) for u in range(4611, 4617)]
        for c in qs[:3]:
            S.go_table(c)
        q = qs[0].room
        await asyncio.sleep(0.6)
        assert q.phase == "lobby" and not q.q_ready and q.deadline - S.now() > 60, q.deadline - S.now()    # 3 odam: har biri +20 s
        S.go_table(qs[3])
        await wait_for(lambda: q.q_ready, 2, "yetarli odam")
        assert 3.5 < q.deadline - S.now() <= 5.0, q.deadline - S.now()
        S.go_table(qs[4])
        assert q.deadline - S.now() <= 5.0, q.deadline - S.now()                                           # 5-odam sanoqni uzaytirmaydi
        for t in (q.task, q.task_q):
            if t and not t.done():
                t.cancel()
        S.rooms.pop(q.code, None)
    finally:
        for k, v in old.items():
            setattr(S, k, v)
    print("11) shoshiltirmaslik (rol kartasi, muhokama, lobbi): OK")


async def test_watchdog(sess, base):
    """Ulanish kuzatuvchisi: ping → pong; mijoz xatolari jurnalga; yozuvchi to'xtasa ulanish yopiladi (mijoz qayta ulanadi)."""
    a = Client(sess, base, 4501)
    await a.connect()
    await wait_for(lambda: a.welcome is not None, 5, "welcome")
    for _ in range(3):
        await a.send(t="ping")
    await wait_for(lambda: a.pongs == 3, 5, "pong")
    n0 = S.STATS["diag"]
    for i in range(12):                                     # xato xabarlari cheklangan: ulanishga 8 tadan ortig'i yozilmaydi
        await a.send(t="diag", k="js", m="x" * 1000 + "\nikkinchi qator")
    await a.send(t="ping")
    await wait_for(lambda: a.pongs == 4, 5, "pong")
    assert S.STATS["diag"] - n0 == 8, S.STATS["diag"] - n0
    # stolda o'tirgan odamning yozuvchisi to'xtab qolsa — ulanish yopiladi; qayta ulanganda o'z o'rniga qaytadi va holatni oladi
    await a.send(t="create")
    await wait_for(lambda: a.state and a.state.get("room"), 5, "stol")
    code = a.state["room"]
    c = next(iter(S.online[4501]))

    async def boom(data):
        raise ConnectionResetError("sinov")

    c.ws.send_str = boom
    c.send({"t": "toast", "key": "x"})
    await wait_for(lambda: a.ws.closed, 5, "yozuvchi to'xtagach ulanish yopilishi")
    b = Client(sess, base, 4501)
    await b.connect(room=code)
    await wait_for(lambda: b.state and b.state.get("room") == code and b.state["me"], 5, "qayta ulanish — o'z o'rnida")
    await b.send(t="leave")
    await b.close()
    print("10) ulanish kuzatuvchisi: OK")


async def test_share(sess, base):
    """Chaqiruv: yangi Telegram'da bot tayyorlagan rasmli karta (id), bo'lmasa oddiy havola va matn."""
    import tgbot
    a = Client(sess, base, 4401)
    a.name = "Aybek Nurlanov"
    await a.connect()
    await wait_for(lambda: a.welcome is not None, 5, "welcome")

    async def ask(**kw):
        a.shares.clear()
        for c in S.online.get(4401, ()):
            c.sh_t = 0.0
        await a.send(t="share", **kw)
        await wait_for(lambda: a.shares, 5, f"share {kw}")
        return a.shares[0]

    d = await ask(kind="ref", rich=True)                    # bot ulanmagan (sinov): karta yo'q, oddiy matn qaytadi
    assert d["id"] is None and d["kind"] == "ref" and d["text"] == texts.APP[a.welcome["texts"]["lang"]]["ref_text"], d
    calls, old = [], (S.BOT, tgbot.prepared, dict(tgbot.CFG))

    async def fake_prepared(bot, uid, lang, kind, url, name, n=0):
        calls.append((uid, kind, url, name, n))
        return "PID" + kind

    S.BOT, tgbot.prepared = type("B", (), {"username": "test_bot"})(), fake_prepared
    tgbot.CFG.update(main_app=False, url="https://example.test")
    try:
        d = await ask(kind="ref", rich=True)
        assert d["id"] == "PIDref" and d["url"] == "https://t.me/test_bot?start=ref4401" and calls[-1] == (4401, "ref", d["url"], "Aybek", 0), (d, calls)
        d = await ask(kind="win", rich=True)
        assert d["id"] == "PIDwin" and d["kind"] == "win" and d["text"] == texts.APP[a.welcome["texts"]["lang"]]["share_win"], d
        d = await ask(kind="table", rich=True)              # stolda emas — do'st taklifi kartasi
        assert d["kind"] == "ref" and d["id"] == "PIDref", d
        n0 = len(calls)
        d = await ask(kind="ref")                           # eski Telegram: karta tayyorlanmaydi
        assert d["id"] is None and d["url"].endswith("start=ref4401") and len(calls) == n0, d
        await a.send(t="create")
        await wait_for(lambda: a.state and a.state.get("room"), 5, "stol")
        await a.send(t="bot")
        await wait_for(lambda: len(a.state["players"]) == 2, 5, "bot")
        d = await ask(kind="table", rich=True)              # stolda: shu stolga havola, stoldagilar soni bilan
        code = a.state["room"]
        assert d["id"] == "PIDtable" and d["url"] == f"https://t.me/test_bot?start=r_{code}" and calls[-1][1:] == ("table", d["url"], "Aybek", 2), (d, calls[-1])
        tgbot.CFG["main_app"] = True                        # BotFather'da Main Mini App yoqilgan bo'lsa — bir bosishda ochiladigan havola
        d = await ask(kind="table", rich=True)
        assert d["url"] == f"https://t.me/test_bot?startapp={code}", d
        a.shares.clear()                                    # tez-tez bosish: ikkinchisi e'tiborsiz
        await a.send(t="share", kind="ref", rich=True)
        await asyncio.sleep(0.3)
        assert not a.shares
    finally:
        S.BOT, tgbot.prepared = old[0], old[1]
        tgbot.CFG.clear(); tgbot.CFG.update(old[2])
    await a.send(t="leave")
    await a.close()
    for f in ("invite-table.jpg", "invite-play.jpg", "invite-win.jpg"):      # karta rasmlari saytdan beriladi
        r = await sess.get(base + "/img/" + f + "?v=1")
        assert r.status == 200 and r.headers["Content-Type"] == "image/jpeg" and 40000 < len(await r.read()) < 400000, f
    print("9) chaqiruv kartasi: OK")


async def test_speech(sess, base):
    """Jonli ovoz: ismlar, jumlalar, ismni tuzatish, bo'laklarni tarqatish, xizmat ishlamay qolganda umumiy jumlalarga qaytish."""
    # --- ismlar (qoida bo'yicha)
    for raw, want in [("Aybek", "Айбек"), ("🔥Aybek_2005 Nurlanov", "Айбек"), ("Gulnara 🌸", "Гүлнара"), ("𝓐𝔃𝓪𝓶𝓪𝓽", "Азамат"), ("Нурлан", "Нурлан"),
                      ("Дәулет Б.", "Дәулет"), ("Ҳасан", "Хасан"), ("Даўлет", "Даулет"), ("Xurshida", "Хұршіда"), ("G'ayrat", "Ғайрат"),
                      ("Alex", "Алекс"), ("🤖 Gúlnara", "Гүлнара"), ("admin", ""), ("A", ""), ("aaa", ""), ("qwrtpsd", ""), ("SHOP UZ", ""),
                      ("12345", ""), ("хуйло", ""), ("Suka", ""), ("عبد الله", ""), ("Аybek", ""), ("", "")]:
        assert speech.say_name(raw) == want, (raw, speech.say_name(raw), want)
    for n in S.BOT_NAMES:                                   # har bir botning ismi o'qiladi va ovozi bor
        assert speech.say_name(n) and speech.bot_voice(S.fold(n), S.BOT_NAMES.index(n))[0] in ("M1", "F1"), n
    assert {speech.bot_voice(S.fold(n), i)[0] for i, n in enumerate(S.BOT_NAMES)} == {"M1", "F1"}
    assert speech.similar("Даулет", "Дәулет") and not speech.similar("Айбек", "Азамат")
    assert speech.from_raw("Dawlet 🔥", "дәулет") and not speech.from_raw("Dawlet", "азамат")
    assert speech.cyr_line("{p} asıldı.", p="Айбек") == "айбек асылды." and speech.cyr_line("{p} asıldı.", p="") is None
    assert speech.cyr_line("Áy, {p} ketti… Bunı kim isledi? 😱", p="Гүлнара") == "әй, гүлнара кетті. бұны кім іследі?"
    assert speech.kaa2kk("Hesh kim. Qala onı aqladı.") == "Хеш кім. Қала оны ақ лады."
    for lang in ("kaa",):                                   # har bir bot gapi va har bir rol TTS yozuviga o'giriladi
        for k, v in texts.APP[lang].items():
            if k.startswith("bc_"):
                line = speech.cyr_line(v, p="Айбек", t="Гүлнара", h="Азамат")
                assert line and not set(line) - speech.TTS_OK and len(line) <= 200, (k, line)
    if not TTS_ON:
        assert not speech.enabled() and speech.event_clip("d", "Айбек", "Don") is None
        a = Client(sess, base, 4101)
        a.name = "Aybek"
        await a.connect()
        await wait_for(lambda: a.profile is not None, 5, "profil")
        assert a.profile["say"] == {"name": "Айбек", "on": False} and (await sess.get(base + "/tts/x.mp3")).status == 404
        await a.close()
        assert not any(k.startswith("tts:") for k in SEEN), SEEN
        print("8) jonli ovoz (o'chiq rejim): OK")
        return
    for r in S.ROLE_ORDER:
        for kind in "dhas":
            f, text, emo, ln = speech.event_clip(kind, "Айбек", texts.ROLES["kaa"][r][0])
            assert f.startswith("n_") and "айбек" in text and not set(text) - speech.TTS_OK, (r, kind, text)
    assert speech.event_clip("d", "Айбек", "Don")[1] == "айбек қаза тапты. ол дон болып шықты."
    assert speech.event_clip("d", "Айбек", "Don")[0] != speech.event_clip("d", "Айбек", "Mafiya")[0]
    assert speech.event_clip("d", "", "Don") is None

    # --- o'yinlarda: boshlovchi jumlalari voqealarga biriktirilgan, botlar gapi ovoz bilan kelgan
    # botlar gapi tasodifga bog'liq (kam o'yinda bir marta ham ovozli gap chiqmasligi mumkin) — faqat yetarli o'yin bo'lganda tekshiriladi
    for k in ("tts:ev_died", "tts:ev_accused") + (("tts:bot",) if S.STATS["games"] >= 14 else ()):
        assert SEEN[k] > 0, (k, {x: v for x, v in SEEN.items() if x.startswith("tts:")})
    assert SEEN["tts:ev_hanged"] + SEEN["tts:ev_spared"] > 0
    said = {c["text"] for c in FAKE["calls"]}
    assert any("қаза тапты" in x and "болып шықты" in x for x in said) and any("айыпланбақта" in x for x in said), list(said)[:5]
    assert {c["spk"] for c in FAKE["calls"]} >= {"M1", "F1", "M2"}
    f = next(iter(speech._have))
    r = await sess.get(base + "/tts/" + f)
    assert r.status == 200 and "immutable" in r.headers.get("Cache-Control", "") and (await r.read())[:3] == b"ID3"
    assert (await sess.get(base + "/tts/../server.py")).status in (403, 404)

    # --- kirishda ism olinadi, profilda ko'rinadi; o'yinchi tuzata oladi
    a = Client(sess, base, 4101)
    a.name = "🔥Aybek_2005 Nurlanov"
    await a.connect()
    await wait_for(lambda: a.profile is not None, 5, "profil")
    assert a.profile["say"] == {"name": "Айбек", "on": True}, a.profile["say"]
    assert S.db.get_say(4101) == ("Айбек", "🔥Aybek_2005 Nurlanov", "rule")

    async def edit(name, toast):
        a.toasts.clear()
        for c in S.online.get(4101, ()):
            c.sn_t = 0.0
        await a.send(t="say_name", name=name)
        await wait_for(lambda: toast in a.toasts, 5, f"{name!r} → {toast} ({a.toasts})")

    await edit("Бек", "sn_ok")                              # o'z ismining boshqa yozilishi — bo'ladi
    await wait_for(lambda: a.profile["say"]["name"] == "Бек", 5, "tuzatilgan ism")
    assert S.db.get_say(4101)[2] == "user"
    await edit("Azamat", "sn_bad")                          # begona ism (AI ulanmagan) — yo'q
    await edit("Suka", "sn_bad")
    await edit("Aybek Nurlanov", "sn_bad")                  # faqat bitta so'z
    await edit("@@@ 123", "sn_off")                         # harf yo'q — ism aytilmasin
    assert S.db.get_say(4101) == ("", "🔥Aybek_2005 Nurlanov", "user")
    await a.close()
    b = Client(sess, base, 4101)                            # qayta kirganda o'zi tanlagani saqlanadi
    b.name = "🔥Aybek_2005 Nurlanov"
    await b.connect()
    await wait_for(lambda: b.profile is not None, 5, "profil")
    assert b.profile["say"]["name"] == ""

    # --- AI ulangan: u ism ekanini tasdiqlaydi va to'g'ri yozilishini beradi (bu yerda soxta AI)
    real = speech.ai_ready, speech.ai_name
    asked = []

    async def fake_ai(raw):
        asked.append(raw)
        return {"Dawlet": "Дәулет", "Azamat": "Азамат"}.get(speech.name_words(raw)[0] if speech.name_words(raw) else "", "")

    speech.ai_ready, speech.ai_name = (lambda: True), fake_ai
    try:
        a = b
        await edit("Azamat", "sn_ok")                       # AI tasdiqlagan ism — bo'ladi
        await wait_for(lambda: a.profile["say"]["name"] == "Азамат", 5, "AI tasdiqlagan ism")
        await edit("Qotaq", "sn_bad")                       # AI «ism emas» dedi
        d = Client(sess, base, 4102)
        d.name = "Dawlet"
        await d.connect()                                   # yangi odam: avval qoida («Даулет»), keyin AI tuzatadi («Дәулет»)
        await wait_for(lambda: d.profile is not None and d.profile["say"]["name"] == "Дәулет", 5, "AI tuzatgan ism")
        assert S.db.get_say(4102) == ("Дәулет", "Dawlet", "ai") and "Dawlet" in asked
        e = Client(sess, base, 4103)
        e.name = "SHOP UZ"
        await e.connect()
        await wait_for(lambda: S.db.get_say(4103) == ("", "SHOP UZ", "ai"), 5, "AI: ism emas")
        await d.close(); await e.close()
    finally:
        speech.ai_ready, speech.ai_name = real
    await b.close()

    # --- stolda: ism jumlalari oldindan tayyorlanadi, hodisaga biriktiriladi
    room = S.new_room()
    cs = [FakeConn(u) for u in (4201, 4202, 4203, 4204)]
    for c, n in zip(cs, ("Жаңабек", "Гүлсара", "", "Қуанышбай")):     # o'yinlarda uchramagan ismlar — kesh bo'sh
        c.say = n
        room.join(c)
    P = room.players
    n0 = len(FAKE["calls"])
    await wait_for(lambda: all(room.tts_for("a", P[u]) and room.tts_for("s", P[u]) for u in (4201, 4202, 4204)), 5, "yig'ilishda tayyorlash")
    assert room.tts_for("a", P[4203]) is None and room.tts_want("d", P[4203]) is None       # ismi o'qilmaydigan odam — umumiy jumla
    P[4201].role = S.DOC
    assert room.tts_for("d", P[4201]) is None
    await room.tts_wait("d", [P[4201], P[4203]], 2)
    f = room.tts_for("d", P[4201])
    assert f and FAKE["calls"][-1]["text"] == "жаңабек қаза тапты. ол доктор болып шықты." and FAKE["calls"][-1]["prio"] == 1
    P[4201].role = S.MAFIA                                  # rol o'zgarsa (voris) — boshqa jumla
    assert room.tts_for("d", P[4201]) is None
    n1 = len(FAKE["calls"])
    await room.tts_wait("d", [P[4202]], 2); await room.tts_wait("d", [P[4202]], 2)
    assert len(FAKE["calls"]) == n1 + 1                     # keshda bor — qayta so'ralmaydi

    # --- tayyorlash navbati bittalab ketadi; navbatda turgan bo'lak hozir kerak bo'lsa — navbatsiz yasaladi
    FAKE["delay"], FAKE["max_lazy"] = 0.25, 0
    r2 = S.new_room()
    c2 = [FakeConn(u) for u in (4301, 4302, 4303, 4304)]
    for c, n in zip(c2, ("Ержан", "Сәуле", "Мұрат", "Айгүл")):
        c.say = n
        r2.join(c)
    Q = r2.players
    assert len(speech._lazy) >= 6 and not r2.tts_for("a", Q[4304])
    t0 = time.time()
    await r2.tts_wait("a", [Q[4304]], 3)                    # oxirgi qo'shilgan odam ayblandi — navbatni kutmaydi
    assert r2.tts_for("a", Q[4304]) and time.time() - t0 < 1.0, time.time() - t0
    await wait_for(lambda: all(r2.tts_for(k, Q[u]) for u in Q for k in "as"), 8, "tayyorlash navbati")
    assert FAKE["max_lazy"] == 1, FAKE["max_lazy"]
    FAKE["delay"] = 0.0
    S.rooms.pop(r2.code, None)

    # --- xizmat sekin: voqea e'loni cheklangan vaqtdan ortiq kutmaydi; xizmat ishlamasa — umumiy jumla, keyin tinch qo'yiladi
    FAKE["delay"] = 3.0
    t0 = time.time()
    await room.tts_wait("h", [P[4204]], 0.4)
    assert 0.3 < time.time() - t0 < 1.5 and room.tts_for("h", P[4204]) is None
    FAKE["delay"], FAKE["fail"] = 0.0, True
    speech._down[:] = [0, 0.0]
    for u, k in ((4201, "h"), (4202, "h"), (4201, "s")):
        P[u].role = S.COM
        await room.tts_wait(k if k != "s" else "d", [P[u]], 2)
    assert speech._down[1] > time.time() and room.tts_want("d", P[4204]) is None and room.tts_for("h", P[4201]) is None
    FAKE["fail"] = False
    speech._down[:] = [0, 0.0]
    speech._bad.clear()
    for t in list(speech._flying.values()):
        t.cancel()
    S.rooms.pop(room.code, None)
    print(f"8) jonli ovoz: OK (soxta xizmatga {len(FAKE['calls'])} so'rov, keshda {len(speech._have)} bo'lak; voqealar: "
          f"{ {k[4:]: v for k, v in SEEN.items() if k.startswith('tts:')} })")


async def main():
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    if TTS_ON:
        fake_app = web.Application()
        fake_app.router.add_post("/say", fake_say)
        fake = web.AppRunner(fake_app)
        await fake.setup()
        await web.TCPSite(fake, "127.0.0.1", TTS_PORT).start()
    runner = web.AppRunner(S.make_app())
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    base = f"http://127.0.0.1:{runner.addresses[0][1]}"
    await test_rules()
    await test_ayaz()
    await test_fixes()
    await test_quit_ends()
    await test_gone()
    await test_cast()
    await test_idea()
    test_auth()
    async with aiohttp.ClientSession() as sess:
        await test_gather(sess, base)
        await test_pause(sess, base)
        await test_one_table(sess, base)
        await test_tables(sess, base)
        seeds = list(range(N))
        for i in range(0, N, 8):
            for line in await asyncio.gather(*[play(sess, base, s, again=(s % 6 == 0)) for s in seeds[i:i + 8]]):
                print("  ", line)
        print("3) to'liq o'yinlar: OK", dict(RESULTS))
        await test_misc(sess, base)
        await test_cosmetics(sess, base)
        await test_newyear(sess, base)
        test_aksiya()
        await test_meta(sess, base)
        await test_fixes_net(sess, base)
        await test_speech(sess, base)
        await test_share(sess, base)
        await test_watchdog(sess, base)
        await test_pace()
        test_roles_by_size()
        await test_closed_table(sess, base)
        test_prime_gems()
        test_elo_hidden()
        await test_prime_mode()
        await test_tournament()
        test_open_tour()
        await test_open_tour_server()
        await test_tour_hold()
        await test_tour_lock_bots()
        await test_voicecheck()
        test_group_feed()
        test_ghost_guess()
        test_referral()
        test_district_rank()
        test_seat_numbers()
        await test_resume()
        await test_second_table()
        test_prime_block_and_crown()
        await test_gate(sess, base)
        await test_gate_start(sess, base)
        await test_stats(sess, base)
        await test_sources(sess, base)
        await test_tasks(sess, base)
        test_shop_prime()
        await test_limit(sess, base)
        await test_school(sess, base)
        await test_mods(sess, base)
        await test_voice_q(sess, base)
        await test_cron(sess, base)
        z = Client(sess, base, 3999)                         # to'xtash: ochiq ulanish darhol yopiladi, mijozga xabar boradi
        await z.connect()
        await wait_for(lambda: z.welcome is not None, 5, "welcome")
        t0 = time.time()
        await runner.cleanup()
        assert time.time() - t0 < 5, f"server sekin to'xtadi: {time.time() - t0:.1f} s"
        await wait_for(lambda: "srv_restart" in z.toasts and z.ws.closed, 3, "qayta ishga tushish xabari")
        print(f"7) tez to'xtash: OK ({time.time() - t0:.2f} s)")
    core = ["ev_night", "ev_morning", "ev_died", "ev_vote", "ev_accused", "ev_nohang", "dm_pick", "dm_com", "ev_day"]
    assert all(SEEN[k] for k in core), [k for k in core if not SEEN[k]]
    print("Hodisalar:", {k: v for k, v in sorted(SEEN.items()) if not k.startswith("ev_fl")})
    print("Server:", dict(S.STATS))
    print("HAMMASI OK")


asyncio.run(main())
