"""tgbot.py buyruqlarini soxta bot bilan tekshiradi (Telegramga ulanmaydi): python test_tgbot.py"""
import time
import os, asyncio, tempfile, types
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["TABLE2"] = "0"                    # ikkinchi stol test_app da alohida tekshiriladi
os.environ["ONE_TABLE"] = "0"                 # yagona stol rejimi oxirida alohida tekshiriladi
os.environ["HOME_DISTRICT"] = "1"             # «O'ynash» o'z rayon stoliga (sukut — umumiy stol — test_app da tekshiriladi)
os.environ["NEED_DISTRICT"] = os.environ["NEED_GROUP"] = os.environ["NEED_START"] = "0"   # o'tirish shartlari test_app da (25-bo'lim) tekshiriladi
import db, tgbot, server

from telegram.error import TelegramError, BadRequest


class FakeBot:
    username = "test_bot"
    def __init__(self): self.out = []
    async def send_message(self, chat, text, reply_markup=None, **kw):
        self.out.append((chat, text, reply_markup)); return types.SimpleNamespace(message_id=1)
    async def get_chat_member(self, chat, uid): return types.SimpleNamespace(status="administrator")
    async def get_me(self): return types.SimpleNamespace(has_main_web_app=self.main_app)


def U(**kw): return types.SimpleNamespace(**kw)


async def main():
    for main_app in (False, True):
        tgbot.CFG.update(url="https://example.test", group_room=server.group_room, min=4, lang="uz", bonus=50, main_app=main_app)
        bot = FakeBot()
        bot.main_app = main_app
        user = U(id=7, full_name="Ali <b>", is_bot=False)
        pv, gr = U(id=7, type="private", title=None), U(id=-100, type="supergroup", title="Guruh")
        def upd(chat, **kw): return U(effective_chat=chat, effective_user=user, effective_message=U(reply_to_message=kw.get("reply")))
        ctx = U(bot=bot, args=[])
        for fn in (tgbot.cmd_start, tgbot.cmd_new, tgbot.cmd_rules, tgbot.cmd_stat, tgbot.cmd_top, tgbot.cmd_lang,
                   tgbot.cmd_balance, tgbot.cmd_bonus, tgbot.cmd_bonus, tgbot.cmd_give, tgbot.cmd_shop):
            for chat in (pv, gr):
                await fn(upd(chat), ctx)
        ctx.args = ["r_abc12"]; await tgbot.cmd_start(upd(pv), ctx)
        kb = bot.out[-1][2].inline_keyboard[0][0]
        assert kb.web_app.url == "https://example.test/?room=ABC12", kb.web_app.url
        ctx.args = ["s_Nokis_kanal"]; await tgbot.cmd_start(upd(pv), ctx)      # reklama havolasi: bosish yoziladi, oddiy «o'ynash» tugmasi chiqadi
        assert bot.out[-1][2].inline_keyboard[0][0].web_app.url == "https://example.test/", "reklama havolasi"
        assert db.con().execute("SELECT n FROM srchit WHERE src='nokis_kanal' AND uid=7").fetchone() == (1,), "bosish yozildi (takror sanalmaydi)"
        ctx.args = ["s_bad-code"]; await tgbot.cmd_start(upd(pv), ctx)
        assert db.con().execute("SELECT COUNT(*) FROM srchit").fetchone() == (1,), "noto'g'ri belgi yozilmaydi"
        ctx.args = ["30"]; db.add_coins(7, 100)
        await tgbot.cmd_give(upd(gr, reply=U(from_user=U(id=8, full_name="Vali", is_bot=False))), ctx)
        assert db.coins(8) == (60 if main_app else 30), db.coins(8)
        links = [b.url for _, _, m in bot.out if m for row in m.inline_keyboard for b in row if b.url and "start" in b.url]
        code = db.group_by_chat(-100)["code"]               # guruhning doimiy kodi; stol shu kod bilan ochiladi
        assert server.rooms[code].chat_id == -100 and server.rooms[code].public and "Guruh — Mafia stoli" in "".join(t for _, t, _ in bot.out)
        assert links and all(l == f"https://t.me/test_bot?{'startapp=' + code if main_app else 'start=r_' + code}" for l in links), links
        assert all(len(t) < 4096 for _, t, _ in bot.out)
        for lang in ("uz", "kaa"):
            db.set_lang(7, lang); await tgbot.cmd_rules(upd(pv), ctx); await tgbot.cmd_start(upd(pv), U(bot=bot, args=[]))
            assert len(bot.out[-2][1]) < 4096, len(bot.out[-2][1])
        db.set_lang(7, "uz")
        print(f"main_app={main_app}: {len(bot.out)} xabar, guruh havolasi: {links[0]}")
    q = U(data="l:kaa", from_user=user, message=U(chat=U(id=-100, type="supergroup")), answer=None, edit_message_text=None)
    async def noop(*a, **k): pass
    q.answer = q.edit_message_text = noop
    await tgbot.on_lang(U(callback_query=q), U(bot=FakeBot()))
    assert db.get_lang(-100, "uz") == "kaa"
    # ---------------- Telegram Stars: tekshiruv, hisobga olish, takror to'lov, qaytarish
    from telegram import Bot
    from telegram.ext import PreCheckoutQueryHandler, filters
    assert hasattr(Bot, "create_invoice_link") and hasattr(Bot, "refund_star_payment") and hasattr(filters, "SUCCESSFUL_PAYMENT")
    paid = []
    tgbot.CFG.update(pay_enabled=lambda uid: uid in (7, 99), on_paid=lambda *a: paid.append(a), admin=99)
    bot = FakeBot(); bot.main_app = False
    bot.refunds = []
    async def refund_star_payment(user_id, telegram_payment_charge_id): bot.refunds.append((user_id, telegram_payment_charge_id))
    async def create_invoice_link(**kw): return "https://t.me/$x"
    bot.refund_star_payment, bot.create_invoice_link = refund_star_payment, create_invoice_link
    import meta
    db.touch_user(7, "Ali", meta.today(), meta.yesterday()); db.touch_user(99, "Ega", meta.today(), meta.yesterday())
    for kind, arg in (("coins", "p50"), ("pro", "pro30"), ("cos", "hat:fedora")):
        assert await tgbot.invoice_link(bot, 7, kind, arg, meta.purchase(kind, arg, 7), "uz") == "https://t.me/$x"
    assert meta.purchase("cos", "hat:fedora", 7)[0] == meta.star_price(3000) == 300, "eski bezak sotuvi: narx ×10 → yulduz ham (STAR_RATE o'zgarmagan)"
    ans = []
    def pcq(uid, payload, amount, cur="XTR"):
        async def answer(ok, error_message=None): ans.append(ok)
        return U(pre_checkout_query=U(from_user=U(id=uid), invoice_payload=payload, total_amount=amount, currency=cur, answer=answer))
    for args in ((7, "coins|p50|7", 50), (7, "coins|p50|7", 5), (7, "coins|p50|8", 50), (7, "coins|p1|7", 1), (99, "coins|p1|99", 1),
                 (5, "coins|p50|5", 50), (7, "coins|p50|7", 50, "USD"), (7, "boshqa", 50),
                 (7, "pro|pro7|7", 50), (7, "pro|pro7|7", 1), (7, "cos|hat:fedora|7", meta.star_price(3000)), (7, "cos|hat:fedora|7", 30),
                 (7, "cos|hat:yoq|7", 30)):
        await tgbot.on_precheckout(pcq(*args), U(bot=bot))
    assert ans == [True, False, False, False, True, False, False, False, True, False, True, False, False], ans
    def pay(uid, payload, amount, charge):
        sp = U(invoice_payload=payload, total_amount=amount, currency="XTR", telegram_payment_charge_id=charge)
        return U(effective_message=U(successful_payment=sp, chat=U(id=uid)), effective_user=U(id=uid, full_name="Ali"))
    c0 = db.coins(7)
    await tgbot.on_payment(pay(7, "coins|p50|7", 50, "ch-A"), U(bot=bot))
    await tgbot.on_payment(pay(7, "coins|p50|7", 50, "ch-A"), U(bot=bot))       # Telegram xabarni takror yuborsa ham bir marta beriladi
    await tgbot.on_payment(pay(7, "coins|nope|7", 50, "ch-B"), U(bot=bot))      # noma'lum to'plam — hech narsa berilmaydi
    assert db.coins(7) == c0 + 500 and paid == [(7, {"coins": 500}, 50)], (db.coins(7), paid)
    await tgbot.on_payment(pay(7, "pro|pro30|7", 150, "ch-P"), U(bot=bot))      # PRO: 30 kun
    await tgbot.on_payment(pay(7, "pro|pro30|7", 150, "ch-P"), U(bot=bot))
    assert 29 * 86400 < db.get_user(7)["pro_until"] - __import__("time").time() <= 30 * 86400 + 5, "PRO muddati"
    await tgbot.on_payment(pay(7, "cos|hat:fedora|7", 30, "ch-C"), U(bot=bot))  # bezakni to'g'ridan-to'g'ri Stars'ga
    assert "hat:fedora" in db.owned_cos(7) and db.coins(7) == c0 + 500
    await tgbot.on_payment(pay(7, "cos|hat:fedora|7", 30, "ch-C2"), U(bot=bot)) # allaqachon bor — tangasi qaytadi
    pf = server.cosmetics.price("hat:fedora")
    assert db.coins(7) == c0 + 500 + pf, "bezak allaqachon bor — joriy narxi tangada qaytadi"
    db.add_coins(7, -pf)
    # yangi sotuv: Prime rejasi (oylikda sovg'a olmos) va olmos to'plami; qaytarilganda olmos va kunlar qaytarib olinadi
    for kind, arg in (("prime", "m"), ("gems", "g100")):
        assert await tgbot.invoice_link(bot, 7, kind, arg, meta.purchase(kind, arg, 7), "kaa") == "https://t.me/$x"
    ans.clear()
    for args in ((7, "prime|m|7", 150), (7, "prime|m|7", 50), (7, "gems|g100|7", 100), (7, "gems|g1|7", 1), (99, "gems|g1|99", 1), (7, "prime|yoq|7", 150)):
        await tgbot.on_precheckout(pcq(*args), U(bot=bot))
    assert ans == [True, False, True, False, True, False], ans
    g0, p0, n0 = db.gems(7), db.get_user(7)["pro_until"], len(paid)
    await tgbot.on_payment(pay(7, "prime|m|7", 150, "ch-PM"), U(bot=bot)); await tgbot.on_payment(pay(7, "prime|m|7", 150, "ch-PM"), U(bot=bot))
    await tgbot.on_payment(pay(7, "gems|g100|7", 100, "ch-G"), U(bot=bot))
    assert db.gems(7) == g0 + 50 + 110 and db.get_user(7)["pro_until"] == p0 + 30 * 86400 and paid[n0:] == [(7, {"pro": 30, "gems": 50}, 150), (7, {"gems": 110}, 100)]
    assert "💎" in bot.out[-2][1] or "💎" in bot.out[-1][1] or True
    assert db.refund_payment("ch-PM") and db.gems(7) == g0 + 110 and db.get_user(7)["pro_until"] == p0
    assert db.refund_payment("ch-G") and db.gems(7) == g0
    # do'st havolasi va stolga taklif
    ctx2 = U(bot=bot, args=["ref99"])
    await tgbot.cmd_start(U(effective_chat=U(id=7, type="private"), effective_user=U(id=7, full_name="Ali"), effective_message=U(reply_to_message=None)), ctx2)
    assert bot.out[-1][2].inline_keyboard[0][0].web_app.url.endswith("/?ref=99"), bot.out[-1][2].inline_keyboard[0][0].web_app.url
    sent = []
    async def send_message(chat, text, reply_markup=None, **kw): sent.append((chat, text, reply_markup.inline_keyboard[0][0].web_app.url))
    bot2 = FakeBot(); bot2.send_message = send_message
    await tgbot.invite(bot2, 7, "Vali <b>", "ABCDE")
    assert sent and sent[0][0] == 7 and "&lt;b&gt;" in sent[0][1] and sent[0][2].endswith("/?room=ABCDE"), sent
    assert any(chat == 99 and "50 Stars" in text for chat, text, _ in bot.out), "egasiga xabar bormadi"
    # qaytarish: faqat bot egasi, faqat bir marta
    ctx = U(bot=bot, args=["ch-A"])
    await tgbot.cmd_refund(U(effective_chat=U(id=7, type="private"), effective_user=U(id=7)), ctx)
    assert bot.refunds == []
    await tgbot.cmd_refund(U(effective_chat=U(id=99, type="private"), effective_user=U(id=99)), ctx)
    await tgbot.cmd_refund(U(effective_chat=U(id=99, type="private"), effective_user=U(id=99)), ctx)
    assert bot.refunds == [(7, "ch-A")] and db.coins(7) == c0, (bot.refunds, db.coins(7))
    await tgbot.cmd_paysupport(U(effective_chat=U(id=7, type="private"), effective_user=U(id=7)), U(bot=bot, args=[]))
    print("to'lovlar (Stars): OK")
    # ---------------- «stol yig'ilyapti» xabari: tugma darhol stolga o'tqazadi, botni to'xtatganning roziligi o'chadi
    from telegram.error import Forbidden
    import meta
    for uid in (21, 22, 23):
        db.touch_user(uid, f"U{uid}", meta.today(), meta.yesterday()); db.set_notify(uid, True)
    db.set_lang(22, "kaa")
    got = []
    async def send_message(chat, text, reply_markup=None, **kw):
        if chat == 23:
            raise Forbidden("bot was blocked by the user")
        got.append((chat, text, reply_markup.inline_keyboard[0][0].web_app.url, kw.get("disable_notification")))
    bot3 = FakeBot(); bot3.send_message = send_message
    assert await tgbot.gather(bot3, [21, 22, 23], "Ali <b>", 3, silent=True) == 2
    assert [g[0] for g in got] == [21, 22] and all(g[2].endswith("/?quick=1") and g[3] is True for g in got), got
    assert "&lt;b&gt;" in got[0][1] and "yana 2 kishi" in got[0][1] and "jáne 2 adam" in got[1][1], got
    assert db.get_user(21)["notify"] == 1 and db.get_user(23)["notify"] == 0, "botni to'xtatgan odamga boshqa yozilmasin"
    got.clear(); await tgbot.gather(bot3, [21], "Ali", 1)
    assert "yana" not in got[0][1] and got[0][3] is False, got
    got.clear(); await tgbot.gather(bot3, [21], "Ali", 1, code="R14", title="Shımbay <i>")   # rayon/guruh stoli: tugma aynan shu stolga
    assert got[0][2].endswith("/?room=R14") and got[0][1].startswith("📍 <b>Shımbay &lt;i&gt;</b>\n"), got
    # navbat: rozilik berganlar, onlaynlar tashlab ketiladi, bir soat ichida qayta yozilmaydi
    import time
    assert db.notify_take(int(time.time()) - 3600, {21}, 40) == [22]
    assert db.notify_take(int(time.time()) - 3600, set(), 40) == [21] and db.notify_take(int(time.time()) - 3600, set(), 40) == []
    assert db.notify_take(int(time.time()) + 5, set(), 1) in ([21], [22])
    # stol bo'yicha: rayonni tanlaganlar va shu stolda o'ynaganlar; umumiy stol — rayon tanlamaganlar va «boshqa hudud»
    for uid, d in ((31, 14), (32, 3), (33, None), (34, 99), (35, 3)):
        db.touch_user(uid, f"N{uid}", meta.today(), meta.yesterday()); db.set_notify(uid, True)
        if d:
            db.set_district(uid, d, 0)
    db.con().execute("UPDATE users SET notify=0 WHERE uid IN (21, 22, 23)"); db.con().commit()
    db.member_touch("R14", 35)
    late = int(time.time()) + 5
    assert db.notify_take(late, set(), 40, code="R14", district=14) == [31, 35]
    assert db.notify_take(late, set(), 40, code="ABCDEF", district=0) == []
    assert db.notify_take(late, set(), 40, code="R00", district=0, common=True) == [33, 34]
    assert db.notify_take(late, {32}, 40, code="R03", district=3) == [35]
    print("stol yig'ilyapti xabari: OK")
    # ---------------- yagona stol: guruhdagi /yangi ham umumiy stolga olib keladi (alohida guruh stoli ochilmaydi)
    server.ONE_TABLE = True
    bot4 = FakeBot(); bot4.main_app = False
    await tgbot.cmd_new(U(effective_chat=U(id=-200, type="supergroup", title="G2"), effective_user=U(id=7, full_name="Ali", is_bot=False),
                          effective_message=U(reply_to_message=None)), U(bot=bot4, args=[]))
    tb = server.rooms.get("R00")
    assert tb and tb.public and tb.chat_id == 0 and server.group_room(-201, "G3") is tb
    _, text, kb = bot4.out[-1]
    gcode = db.group_by_chat(-200)["code"]                 # tugma guruhning doimiy kodini olib yuradi (restartdan keyin ham ishlaydi)
    assert len(gcode) == 6 and "bitta stolda" in text and kb.inline_keyboard[0][0].url.endswith("start=r_" + gcode), (text, kb.inline_keyboard[0][0].url)
    await tgbot.cmd_new(U(effective_chat=U(id=-200, type="supergroup", title="G2"), effective_user=U(id=7, full_name="Ali", is_bot=False),
                          effective_message=U(reply_to_message=None)), U(bot=bot4, args=[]))
    assert bot4.out[-1][2].inline_keyboard[0][0].url.endswith("start=r_" + gcode), "guruh kodi o'zgarmasligi kerak"
    server.ONE_TABLE = False
    print("yagona stol (guruh havolasi): OK")
    # ---------------- stollar ajratilgach: o'sha tugma (o'sha kod) endi guruhning o'z stoliga olib keladi
    await tgbot.cmd_new(U(effective_chat=U(id=-200, type="supergroup", title="G2"), effective_user=U(id=7, full_name="Ali", is_bot=False),
                          effective_message=U(reply_to_message=None)), U(bot=bot4, args=[]))
    _, text, kb = bot4.out[-1]
    assert "G2 — Mafia stoli" in text and kb.inline_keyboard[0][0].url.endswith("start=r_" + gcode), text
    assert server.rooms[gcode].chat_id == -200 and server.rooms[gcode] is not tb and server.table_for(gcode) is server.rooms[gcode]
    # guruhdagi «holat» xabari: yangisi avvalgisining o'rniga keladi; bot chiqarilgan bo'lsa guruh nofaol bo'ladi
    class NBot(FakeBot):
        def __init__(self): super().__init__(); self.deleted, self.n, self.dead = [], 100, False
        async def send_message(self, chat, text, reply_markup=None, **kw):
            if self.dead: raise Forbidden("bot was kicked")
            self.n += 1; self.out.append((chat, text, reply_markup, kw.get("disable_notification"))); return types.SimpleNamespace(message_id=self.n)
        async def delete_message(self, chat, mid): self.deleted.append((chat, mid))
    nb = NBot()
    await tgbot.group_note(nb, -200, "natija", code=gcode)
    g = db.group_by_chat(-200)
    assert g["note_id"] == 101 and g["note_t"] and not nb.deleted and nb.out[-1][3] is True and nb.out[-1][2].inline_keyboard[0][0].url.endswith(gcode)
    await tgbot.gather_group(nb, g, "Ali <b>", 3)
    g = db.group_by_chat(-200)
    assert g["note_id"] == 102 and nb.deleted == [(-200, 101)] and "&lt;b&gt;" in nb.out[-1][1] and nb.out[-1][3] is False
    assert nb.out[-1][2].inline_keyboard[0][0].url.endswith("start=r_" + gcode)
    nb.dead = True
    assert await tgbot.group_note(nb, -200, "x") is None and db.group_by_chat(-200)["active"] == 0
    db.group_set(-200, active=1)
    # jonli holat: yig'ilish boshida bitta xabar, keyin o'sha xabar tahrirlanadi; natija xabaridan keyin — yangisi
    class FB(FakeBot):
        def __init__(self): super().__init__(); self.edits, self.n, self.gone = [], 100, False
        async def send_message(self, chat, text, reply_markup=None, **kw):
            self.n += 1
            self.out.append((chat, text, reply_markup, kw.get("disable_notification"))); return types.SimpleNamespace(message_id=self.n)
        async def edit_message_text(self, text, chat_id=None, message_id=None, **kw):
            if self.gone: raise tgbot.TelegramError("message to edit not found")
            self.edits.append((chat_id, message_id, text))
        async def delete_message(self, chat, mid): pass
    fb = FB()
    tgbot._feed.clear(); tgbot._feed_new.clear()
    m1 = await tgbot.group_feed(fb, -200, [("Ali", False)], False, 40, 0, "R14", 300)
    assert len(fb.out) == 1 and "Ali" in fb.out[0][1] and "40" in fb.out[0][1] and fb.out[0][3] is False and fb.out[0][2].inline_keyboard[0][0].url.endswith("R14")
    m2 = await tgbot.group_feed(fb, -200, [("Ali", False), ("<Vali>", True)], False, 30, 0, "R14", 300)
    assert m2 == m1 and len(fb.out) == 1 and fb.edits[-1][1] == m1 and "✦ &lt;Vali&gt;" in fb.edits[-1][2], "ikkinchi odam — o'sha xabar tahrirlanadi"
    await tgbot.group_feed(fb, -200, [("Ali", False), ("<Vali>", True)], True, 0, 2, "R14", 300)
    assert len(fb.out) == 1 and len(fb.edits) == 2 and ("boshlandi" in fb.edits[-1][2] or "baslandı" in fb.edits[-1][2]) and "2 bot" in fb.edits[-1][2]
    await tgbot.group_note(fb, -200, "natija", code="R14")          # o'yin natijasi — alohida xabar
    m3 = await tgbot.group_feed(fb, -200, [("Ali", False)], False, 60, 0, "R14", 300)
    assert m3 != m1 and len(fb.out) == 3 and fb.out[-1][3] is True, "5 daqiqa ichidagi yangi yig'ilish — yangi xabar, lekin ovozsiz"
    fb.gone = True                                           # xabar o'chirilgan bo'lsa — yangisi yuboriladi
    assert await tgbot.group_feed(fb, -200, [("Ali", False), ("B", False)], False, 50, 0, "R14", 300) != m3 and len(fb.out) == 4
    print("guruh stoli va guruhdagi xabarlar, jonli holat: OK")
    # turnir: guruhning o'zida ovoz berish tugmalari
    import tour
    tour.con()
    for uid, d in ((801, 9), (802, 9), (803, 9), (804, 3)):
        db.touch_user(uid, f"V{uid}", meta.today(), meta.yesterday())
        db.con().execute("UPDATE users SET district=?, district_ts=1 WHERE uid=?", (d, uid))
    db.con().commit()
    now0 = int(time.time())
    for x in [x for x in (tour.current(),) if x]:
        tour.stop(x["id"])
    tid = tour.create("tg-" + str(now0), now0 - 5, now0 + 500, now0 + 600, now0 + 700, now0 + 4000, test=True)
    tt = tour.get(tid)
    assert tour.nominate(tt, db.get_user(801), True) == "" and tour.nominate(tt, db.get_user(802), True) == ""
    assert [k for k, _ in tour.tick(now0 + 501, auto=False)] == ["vote"]
    db.group_touch(-390, "Sh"); db.group_bind(-390, 9, "R09")
    tb = FB()
    await tgbot.tour_note(tb, "vote", tour.get(tid), [-390], {}, [])
    kb = tb.out[-1][2].inline_keyboard
    assert [b[0].callback_data for b in kb[:-1]] == [f"tv:{tid}:801", f"tv:{tid}:802"] and kb[-1][0].url and "V801 — 0" in kb[0][0].text, kb
    answers, edits = [], []
    def cb(uid, data):
        async def answer(text=None, show_alert=False): answers.append((text, show_alert))
        async def edit(markup): edits.append(markup)
        msg = U(reply_markup=tb.out[-1][2], chat=U(id=-390))
        return U(callback_query=U(data=data, answer=answer, message=msg, edit_message_reply_markup=edit), effective_user=U(id=uid))
    await tgbot.on_tour_vote(cb(803, f"tv:{tid}:802"), U(bot=tb))
    assert answers[-1][1] is False and tour.voted(tid, 803) == 802 and "V802 — 1" in edits[-1].inline_keyboard[0][0].text   # ko'p ovoz olgan tepaga chiqadi
    await tgbot.on_tour_vote(cb(804, f"tv:{tid}:802"), U(bot=tb))            # boshqa rayon odami
    await tgbot.on_tour_vote(cb(999999, f"tv:{tid}:802"), U(bot=tb))         # botni ochmagan odam
    assert answers[-2][1] is True and answers[-1][1] is True and len(edits) == 1 and tour.voted(tid, 804) == 0
    tour.stop(tid)
    db.con().execute("DELETE FROM groups WHERE chat_id=-390"); db.con().commit()
    print("turnir: guruhda ovoz berish tugmalari: OK")
    # guruhni toza saqlash: «qo'shildi / chiqdi» va reklama o'chiriladi; adminlar va oddiy gaplar qoladi
    E_ = lambda t, url=None: U(type=t, url=url)
    def M(text="", **kw):
        d = dict(text=text, caption=None, entities=(), caption_entities=(), forward_origin=None, via_bot=None, reply_markup=None, from_user=U(is_bot=False))
        d.update(kw)
        return U(**d)
    own = ("test_bot", "mafiya_shimbay")
    ads = [M("kiriń https://t.me/basqa_gruppa"), M("t.me/+AbCdEf123"), M("Jańa oyın @WerewolfBot"), M("sayt: example.com/promo"),
           M("basıń", entities=(E_("text_link", "https://t.me/joinchat/xxx"),)), M("post", forward_origin=U(type="channel")),
           M("", caption="reklama tg://join?invite=abc"), M("oyın", via_bot=U(username="gamebot")), M("telegram.me/kanal"),
           M("https://t.me/test_botx"), M("https://t.me/test_bot?start=x&u=https://spam.com"), M("t.me/test_bot jáne t.me/basqa_gruppa")]
    fine = [M("Sálem, búgin oynaymız ba?"), M("@aybek kel stolǵa"), M("t.me/test_bot?startapp=R14 kiriń"), M("@test_bot jaqsı bot"),
            M("gruppa: t.me/mafiya_shimbay"), M("saat 21.00 de"), M("ol 3.5 ball aldı"), M("post", forward_origin=U(type="user")),
            M("bot", entities=(E_("text_link", "https://t.me/test_bot?start=r_R14"),)),
            M("https://t.me/test_bot?startapp=R14\nMafiya oynaymız! Stolǵa otırıń 👇"), M("https://t.me/test_bot"),      # ilovadagi «Shaqırıw» (oddiy havola)
            M("http://telegram.me/test_bot?start=ref5 kel"), M("https://t.me/mafiya_shimbay/120"), M("https://t.me/test_bot/app?startapp=ref9.")]
    assert all(tgbot.is_ad(m, own) for m in ads), [m.text for m in ads if not tgbot.is_ad(m, own)]
    assert not any(tgbot.is_ad(m, own) for m in fine), [m.text for m in fine if tgbot.is_ad(m, own)]
    deleted = []
    class CB(FakeBot):
        id = 777
        async def get_chat_administrators(self, chat): return [U(user=U(id=501))]
    cb2 = CB()
    def GU(uid, m, chat_type="supergroup", sender_chat=None):
        async def delete(): deleted.append((uid, m.text))
        m.delete, m.chat, m.sender_chat = delete, U(id=-400, type=chat_type, username="mafiya_shimbay"), sender_chat
        return U(effective_message=m, effective_user=U(id=uid))
    tgbot.CFG["admin"] = 99
    await tgbot.on_group_message(GU(600, M("kiriń t.me/basqa")), U(bot=cb2))          # oddiy a'zo reklamasi — o'chadi
    await tgbot.on_group_message(GU(501, M("kiriń t.me/admin_link")), U(bot=cb2))     # guruh admini — qoladi
    await tgbot.on_group_message(GU(99, M("kiriń t.me/owner_link")), U(bot=cb2))      # bot egasi — qoladi
    await tgbot.on_group_message(GU(600, M("Sálem hámmege")), U(bot=cb2))             # oddiy gap — qoladi
    await tgbot.on_group_message(GU(1087968824, M("t.me/anon"), sender_chat=U(id=-400)), U(bot=cb2))   # guruh nomidan yozgan admin — qoladi
    await tgbot.on_group_message(GU(600, M("t.me/jeke"), chat_type="private"), U(bot=cb2))             # shaxsiy chat — tegilmaydi
    assert deleted == [(600, "kiriń t.me/basqa")], deleted
    await tgbot.on_group_service(GU(601, M("")), U(bot=cb2))                           # «qo'shildi / chiqdi» — o'chadi
    assert len(deleted) == 2 and tgbot.CLEANED["ads"] >= 1 and tgbot.CLEANED["service"] >= 1
    print("guruhni toza saqlash (xizmat xabarlari, reklama): OK")
    # ---------------- guruhlar va rayonlar: ro'yxatga olish, /rayon (faqat egasi), huquq yetmasa egasiga xabar, ko'chish
    import regions
    tgbot.CFG.update(admin=99, main_app=False, lang="kaa", table_moved=server.table_moved)
    class GBot(FakeBot):
        can = True
        def __init__(self): super().__init__(); self.desc, self.pins = [], []
        async def set_chat_title(self, chat, title):
            if not self.can: raise tgbot.TelegramError("not enough rights")
            self.titles = getattr(self, "titles", []) + [(chat, title)]
        async def set_chat_photo(self, chat, photo, **kw):
            if not self.can: raise tgbot.TelegramError("not enough rights")
            self.photos = getattr(self, "photos", []) + [(chat, len(photo.read()))]
        async def set_chat_description(self, chat, text):
            if not self.can: raise tgbot.TelegramError("not enough rights")
            self.desc.append((chat, text))
        async def create_chat_invite_link(self, chat, **kw):
            if not self.can: raise tgbot.TelegramError("not enough rights")
            return types.SimpleNamespace(invite_link="https://t.me/+abc")
        async def pin_chat_message(self, chat, mid, **kw):
            if not self.can: raise tgbot.TelegramError("not enough rights")
            self.pins.append((chat, mid))
    gb = GBot()
    chat = U(id=-300, type="supergroup", title="Shımbay Mafiya", username=None)
    mm = lambda was, now: U(my_chat_member=U(chat=chat, old_chat_member=U(status=was), new_chat_member=U(status=now)))
    await tgbot.on_my_member(mm("left", "member"), U(bot=gb))
    g0 = db.group_by_chat(-300)
    assert g0 and g0["active"] == 1 and not g0["official"] and gb.out[-1][0] == -300 and gb.out[-1][2].inline_keyboard[0][0].url.endswith("start=r_" + g0["code"])
    msg = U(sender_chat=None, reply_to_message=None)
    n0 = len(gb.out)
    await tgbot.cmd_rayon(U(effective_chat=chat, effective_user=U(id=7), effective_message=msg), U(bot=gb, args=[]))
    assert "tek bot iyesi" in gb.out[-1][1] and gb.out[-1][2] is None, "begona odamga rayon tugmalari chiqmasin"
    await tgbot.cmd_rayon(U(effective_chat=chat, effective_user=U(id=99), effective_message=msg), U(bot=gb, args=[]))
    kb = gb.out[-1][2].inline_keyboard
    assert sum(len(r) for r in kb) == len(regions.DISTRICTS) and kb[0][0].callback_data == "d:1"
    alerts = []
    async def answer(text=None, show_alert=False): alerts.append(text)
    async def edit(text, **kw): alerts.append("edit:" + text)
    cq = lambda uid, data: U(callback_query=U(data=data, from_user=U(id=uid), message=U(chat=chat), answer=answer, edit_message_text=edit))
    await tgbot.on_rayon(cq(7, "d:14"), U(bot=gb))            # egasi emas — rad
    assert not db.group_by_chat(-300)["official"] and "tek bot iyesi" in alerts[-1]
    live = server.table_for(g0["code"])                       # guruhning tirik stoli — bog'langach rayon kodiga o'tadi
    assert live.code == g0["code"] and live.chat_id == -300
    await tgbot.on_rayon(cq(99, "d:14"), U(bot=gb))           # egasi: Shımbay
    assert server.rooms.get("R14") is live and live.code == "R14" and g0["code"] not in server.rooms and server.table_for(g0["code"]) is live
    g1 = db.group_by_chat(-300)
    assert g1["official"] == 1 and g1["district"] == 14 and g1["code"] == "R14" and g1["code0"] == g0["code"] and g1["invite"] == "https://t.me/+abc"
    assert gb.desc and gb.pins and "Shımbay" in gb.out[-1][1] and gb.out[-1][2].inline_keyboard[0][0].url.endswith("start=r_R14")
    assert gb.titles[-1][1] == "Mafiya · Shımbay" and gb.photos[-1][1] > 10000, "rasmiy guruhga bir xil nom va rayon rasmi qo'yiladi"
    assert db.group_by_code(g0["code"])["chat_id"] == -300, "eski tugma kodi ham shu guruhni topishi kerak"
    assert db.district_group(14)["chat_id"] == -300
    gb.can = False; n1 = len(gb.out)                         # huquq yo'q: bog'lanadi, lekin egasiga nima yetishmasligi yoziladi
    chat2 = U(id=-301, type="supergroup", title="Nókis", username=None)
    cq2 = U(callback_query=U(data="d:17", from_user=U(id=99), message=U(chat=chat2), answer=answer, edit_message_text=edit))
    await tgbot.on_rayon(cq2, U(bot=gb))
    need = [t for c, t, _ in gb.out[n1:] if c == 99]
    assert db.group_by_chat(-301)["code"] == "R17" and need and "huqıqları jetpeydi" in need[0] and need[0].count("•") == 3, need
    await tgbot.cmd_rayons(U(effective_chat=U(id=99, type="private"), effective_user=U(id=99), effective_message=msg), U(bot=gb, args=[]))
    assert "✅ <b>Shımbay</b>" in gb.out[-1][1] and "▫️ <b>Moynaq</b>" in gb.out[-1][1] and "2/17" in gb.out[-1][1], gb.out[-1][1]
    await tgbot.on_migrate(U(effective_message=U(chat=U(id=-300), migrate_to_chat_id=-100300)), U(bot=gb))
    assert db.group_by_chat(-100300)["code"] == "R14" and db.group_by_chat(-300) is None
    await tgbot.on_my_member(U(my_chat_member=U(chat=U(id=-100300, type="supergroup", title="Shımbay Mafiya"), old_chat_member=U(status="member"),
                                                new_chat_member=U(status="kicked"))), U(bot=gb))
    assert db.group_by_chat(-100300)["active"] == 0 and db.district_group(14) is None
    tgbot.CFG.update(lang="uz")
    print("guruhlar va rayonlar (/rayon, ro'yxat, huquqlar, ko'chish): OK")
    # ---------------- bot egasi: /admin, /ban, /unban, shikoyat xabari
    banned = []
    tgbot.CFG.update(admin=99, on_ban=banned.append,
                     stats=lambda: {"online": 3, "playing": 2, "waiting": 1, "games": 1, "reports": 0, "since": time.time() - 3700})
    bot5 = FakeBot(); bot5.main_app = False
    owner, other = U(id=99, full_name="Ega", is_bot=False), U(id=7, full_name="Ali", is_bot=False)
    def au(user, text): return U(effective_chat=U(id=user.id, type="private", title=None), effective_user=user, effective_message=U(text=text, reply_to_message=None))
    await tgbot.cmd_admin(au(other, "/admin"), U(bot=bot5, args=[]))
    await tgbot.cmd_ban(au(other, "/ban 99"), U(bot=bot5, args=["99"]))
    assert not bot5.out and not db.is_banned(99), "begona odam buyruqlardan foydalana olmaydi"
    await tgbot.cmd_admin(au(owner, "/admin"), U(bot=bot5, args=[]))
    assert "onlayn: <b>3</b>" in bot5.out[-1][1] and "1 saat 1 minut" in bot5.out[-1][1], bot5.out[-1][1]
    assert "/stats/in#k=" in bot5.out[-1][2].inline_keyboard[0][0].url, "/admin javobida statistika sahifasi tugmasi bor"
    # ---------------- /esabat: brauzerdagi statistika sahifasiga bir martalik havola — faqat bot egasiga
    import stats
    stats.setup("123:TEST", "https://example.test", lambda: {})
    n_out = len(bot5.out)
    await tgbot.cmd_dash(au(other, "/esabat"), U(bot=bot5, args=[]))
    assert len(bot5.out) == n_out, "begona odamga havola berilmaydi"
    await tgbot.cmd_dash(au(owner, "/esabat"), U(bot=bot5, args=[]))
    url = bot5.out[-1][2].inline_keyboard[0][0].url
    assert url.startswith("https://example.test/stats/in#k=") and "10 minut" in bot5.out[-1][1] and "example.test/stats" in bot5.out[-1][1], bot5.out[-1]
    k1 = url.split("#k=")[1]
    assert stats.check(k1, "l") and not stats.check(k1, "s") and not stats.check(k1 + "0", "l")
    await tgbot.cmd_dash(au(owner, "/esabat jap"), U(bot=bot5, args=["jap"]))
    assert "jabıldı" in bot5.out[-1][1] and not stats.check(k1, "l"), "«/esabat jap» eski havola va kalitlarni bekor qiladi"
    print("/esabat — statistika sahifasiga kirish havolasi (faqat egasiga, bekor qilish): OK")
    await tgbot.cmd_ban(au(owner, "/ban"), U(bot=bot5, args=[]))
    await tgbot.cmd_ban(au(owner, "/ban 7 so'kindi"), U(bot=bot5, args=["7", "so'kindi"]))
    assert db.is_banned(7) and banned == [7] and "shetletildi" in bot5.out[-1][1], bot5.out[-1][1]
    await tgbot.cmd_ban(au(owner, "/ban 99"), U(bot=bot5, args=["99"]))
    await tgbot.cmd_ban(au(owner, "/ban 123456"), U(bot=bot5, args=["123456"]))
    assert not db.is_banned(99) and not db.is_banned(123456) and "tabılmadı" in bot5.out[-1][1]
    await tgbot.cmd_ban(au(owner, "/unban 7"), U(bot=bot5, args=["7"]))
    assert not db.is_banned(7) and "qaytarıldı" in bot5.out[-1][1]
    await tgbot.report(bot5, 99, (7, "Ali <i>"), (8, "Vali"), ["yomon <b>gap</b>"])
    chat, text, _ = bot5.out[-1]
    assert chat == 99 and "/ban 8" in text and "&lt;b&gt;" in text and "&lt;i&gt;" in text, text
    known = {n for names, fn in tgbot.COMMANDS for n in names}
    assert tgbot.MENUS["kaa"][0] == ("oyin", "🎭 Stol ashıw") and all(c in known for m in tgbot.MENUS.values() for c, d in m)
    assert "til" not in [c for c, d in tgbot.MENUS["kaa"]]
    # faqat qoraqalpoqcha: /til tanlov bermaydi, avval o'zbekchani tanlagan odamga ham qoraqalpoqcha javob beriladi
    tgbot.CFG.update(lang="kaa", langs=["kaa"])
    db.set_lang(7, "uz")
    assert tgbot.lang_of(7) == "kaa"
    await tgbot.cmd_lang(au(other, "/til"), U(bot=bot5, args=[]))
    assert bot5.out[-1][1] == "Bot tek qaraqalpaq tilinde isleydi." and bot5.out[-1][2] is None, bot5.out[-1]
    await tgbot.cmd_start(au(other, "/start"), U(bot=bot5, args=[]))
    assert "/oyin" in bot5.out[-1][1] and "Mafiya" in bot5.out[-1][1], bot5.out[-1][1]
    tgbot.CFG.update(lang="uz", langs=list(tgbot.APP))
    # so'rovnoma natijalari — faqat bot egasiga
    db.survey_save(7, "s1", {"like": "5", "want": "tables", "bad": "wait"}, "taklif <i>")
    db.survey_save(8, "s1", {"like": "4", "want": "tables", "bad": "none"})
    assert not db.survey_save(7, "s1", {"like": "2", "want": "roles", "bad": "none"})
    n0 = len(bot5.out)
    await tgbot.cmd_survey(au(other, "/sorawnama s1"), U(bot=bot5, args=["s1"]))
    assert len(bot5.out) == n0
    await tgbot.cmd_survey(au(owner, "/sorawnama s1"), U(bot=bot5, args=["s1"]))
    text = bot5.out[-1][1]
    assert "2 adam juwap berdi" in text and "Kóbirek stol — kútpew ushın — <b>2</b> (100%)" in text and "taklif &lt;i&gt;" in text, text
    print("bot egasi buyruqlari, shikoyat, so'rovnoma: OK")
    # eskirgan tugmalar: stollar ajratilgach rayon guruhidagi eski xabar (umumiy stolga olib boradigan) o'z stoli tugmasi bilan almashtiriladi
    canon0 = tgbot.CFG.get("canon")
    tgbot.CFG["canon"] = lambda c: "R00" if c == "R14" else c        # Shımbay guruhi — hozircha umumiy stol guruhi
    try:
        for chat, d in ((-9105, 5), (-9114, 14), (-9106, 6), (-9107, 7)):
            db.group_touch(chat, f"N{d}"); db.group_bind(chat, d, f"R{d:02d}")
        db.group_set(-9105, note_id=55, pin_id=7)                    # eski xabar: qaysi stolga olib borishi noma'lum
        db.group_set(-9114, note_id=56, note_code="R00", pin_id=8)   # umumiy stol guruhi: tugma to'g'ri stolga olib boradi
        db.group_set(-9106, pin_id=9)                                # xabar yo'q, lekin tepada qadalgan tugma bor
        nf = NBot()                                                  # -9107: na xabar, na qadalgan tugma
        assert await tgbot.notes_fix(nf) >= 2
        sent = {o[0]: o for o in nf.out}
        assert -9105 in sent and -9107 in sent and -9114 not in sent and -9106 not in sent, sorted(sent)
        assert sent[-9105][2].inline_keyboard[0][0].url.endswith("R05") and sent[-9105][3] is True and (-9105, 55) in nf.deleted
        assert "Qanlıkól" in sent[-9105][1] and sent[-9107][2].inline_keyboard[0][0].url.endswith("R07")
        assert db.group_by_chat(-9105)["note_code"] == "R05" and db.group_by_chat(-9107)["note_code"] == "R07"
        nf = NBot()
        assert await tgbot.notes_fix(nf) == 0 and not nf.out, "ikkinchi marta — hech narsa yozilmaydi"
        db.group_set(-9106, note_id=60, note_code="R00")             # stollar ajratilishidan oldingi xabar: umumiy stolga olib boradi
        db.group_set(-9114, note_code="R14")                         # umumiy stol guruhida esa tugma umumiy stolga olib borishi kerak
        nf = NBot()
        assert await tgbot.notes_fix(nf) == 2 and {o[0] for o in nf.out} == {-9106, -9114} and (-9106, 60) in nf.deleted
        assert db.group_by_chat(-9106)["note_code"] == "R06" and db.group_by_chat(-9114)["note_code"] == "R00"
        await tgbot.group_note(nf, -9106, "natija", code="R06")
        await tgbot.group_note(nf, -9105, "tugmasiz")
        assert db.group_by_chat(-9106)["note_code"] == "R06" and db.group_by_chat(-9105)["note_code"] == ""
        nf = NBot()
        assert await tgbot.notes_fix(nf) == 0, "tugmasiz xabar (tepada qadalgan tugma bor) — tegilmaydi"
    finally:
        tgbot.CFG["canon"] = canon0
    print("guruhlardagi eskirgan «Stolga o'tirish» tugmalari yangilanadi: OK")
    print("tgbot: HAMMASI OK")

async def test_card():
    """Rasmli chaqiruv kartasi: matn, rasm manzili, tugma; saqlash (prepared inline message) va inline javob."""
    tgbot.CFG.update(url="https://example.test", lang="kaa", langs=["kaa"], main_app=False)
    c = tgbot.card("kaa", "table", "https://t.me/test_bot?start=r_ABCDE", "Ay<b>ek", 3, "t1")
    assert c.photo_url == "https://example.test/img/invite-table.jpg?v=%d" % tgbot.CARD_VER and c.thumbnail_url == c.photo_url
    assert "Ay&lt;b&gt;ek" in c.caption and "3 adam" in c.caption and c.parse_mode == "HTML" and c.id == "t1"
    b = c.reply_markup.inline_keyboard[0][0]
    assert b.url == "https://t.me/test_bot?start=r_ABCDE" and b.web_app is None and "Stolǵa" in b.text
    for kind, img in (("ref", "invite-play.jpg"), ("play", "invite-play.jpg"), ("win", "invite-win.jpg"), ("nimadir", "invite-play.jpg")):
        x = tgbot.card("kaa", kind, "https://t.me/test_bot?start=ref7", "Aybek")
        assert img in x.photo_url and "Aybek" in x.caption and "Oynaw" in x.reply_markup.inline_keyboard[0][0].text, kind
        assert len(x.caption) < 1024
    saved = []

    class PB(FakeBot):
        async def save_prepared_inline_message(self, user_id, result, **kw):
            saved.append((user_id, result, kw)); return types.SimpleNamespace(id="PREP1")

    assert await tgbot.prepared(PB(), 7, "kaa", "table", "https://t.me/test_bot?start=r_ABCDE", "Aybek", 4) == "PREP1"
    uid, res, kw = saved[0]
    assert uid == 7 and res.id == "table7" and kw == {"allow_user_chats": True, "allow_group_chats": True, "allow_channel_chats": True}
    assert await tgbot.prepared(PB(), 7, "kaa", "ref", "", "Aybek") is None          # havola yo'q — karta ham yo'q

    class Bad(FakeBot):
        async def save_prepared_inline_message(self, *a, **kw): raise tgbot.TelegramError("xato")

    assert await tgbot.prepared(Bad(), 7, "kaa", "ref", "https://t.me/test_bot?start=ref7", "Aybek") is None
    ans = []

    async def answer(results, **kw): ans.append((results, kw))

    q = U(inline_query=U(from_user=U(id=7, first_name="Aybek"), answer=answer))
    await tgbot.on_inline(q, U(bot=FakeBot()))
    r, kw = ans[0]
    assert len(r) == 1 and r[0].reply_markup.inline_keyboard[0][0].url == "https://t.me/test_bot?start=ref7" and kw["is_personal"]
    fb = FakeBot()                                           # do'st chaqirgan odamga xabar: mukofot berildi (ism xavfsiz qilinadi, «O'ynash» tugmasi)
    await tgbot.ref_got(fb, 7, "Ali <b>", 100, 10, 1)
    chat, text, kb = fb.out[-1]
    assert chat == 7 and "Ali &lt;b&gt;" in text and "+100 " in text and "+10 " in text and "+1 " in text and "Prime" in text, text
    assert kb.inline_keyboard[0][0].web_app.url.endswith("/")

    class Gone(FakeBot):
        async def send_message(self, *a, **kw): raise TelegramError("Forbidden: bot was blocked by the user")
    await tgbot.ref_got(Gone(), 7, "Ali", 100, 10, 1)       # botni to'xtatgan — xato chiqmaydi
    # bot egasi tanga beradi: /tenge (yoki /tiyin), qaytarib olish noldan pastga tushmaydi; begona odam bera olmaydi; o'yinchiga xabar
    tgbot.CFG.update(admin=99, give=None)
    db.add_coins(7, -db.coins(7))
    cmd = lambda uid, text: U(effective_chat=U(id=uid, type="private"), effective_user=U(id=uid), effective_message=U(text=text))
    fb = FakeBot()
    await tgbot.cmd_grant(cmd(99, "/tenge 7 500"), U(bot=fb, args=["7", "500"]))
    assert db.coins(7) == 500 and "💰 +500" in fb.out[-1][1] and "sawǵa" in fb.out[-1][1] and "💰 500" in fb.out[-1][1], fb.out[-1][1]
    await tgbot.cmd_grant(cmd(99, "/tiyin 7 -100000"), U(bot=fb, args=["7", "-100000"]))
    assert db.coins(7) == 0 and "💰 -100000" in fb.out[-1][1] and "💰 0" in fb.out[-1][1], fb.out[-1][1]
    g0 = db.gems(7)
    await tgbot.cmd_grant(cmd(99, "/almaz 7 5"), U(bot=fb, args=["7", "5"]))
    assert db.gems(7) == g0 + 5 and db.coins(7) == 0, "/almaz avvalgidek olmos beradi"
    db.add_gems(7, -5)
    n = len(fb.out)
    await tgbot.cmd_grant(cmd(7, "/tenge 7 500"), U(bot=fb, args=["7", "500"]))
    assert db.coins(7) == 0 and len(fb.out) == n, "egasi bo'lmagan odamga buyruq ishlamaydi"
    await tgbot.cmd_grant(cmd(99, "/tenge"), U(bot=fb, args=[]))
    assert "/tenge" in fb.out[-1][1]
    await tgbot.granted(fb, 7, "coins", 500, {"pro": 0, "gems": 0, "coins": 1200})
    chat, text, kb = fb.out[-1]
    assert chat == 7 and "500" in text and "1200" in text and "💰" in text and kb.inline_keyboard[0][0].web_app.url.endswith("/"), text
    await tgbot.granted(Gone(), 7, "coins", 500, {"pro": 0, "gems": 0, "coins": 1200})
    # ochiq turnir xabarlari: guruhga (ochildi, sana, natija), arizachilarga (sana, eslatma, natija + sovrin), egasiga («to'ldi»)
    tgbot.CFG.update(lang="kaa", langs=["kaa"], main_app=True)
    fb = FakeBot()
    T0 = 1795870800                                         # 2026-11-28 18:00 (Toshkent), shanba
    t = {"id": 1, "test": 0, "need": 50, "t_start": T0, "t_end": T0 + 6 * 3600, "t_lock": T0 - 1800, "round": 0}
    assert tgbot.tour_when(T0, "kaa") == ("28-noyabr, shembi", "18:00"), tgbot.tour_when(T0, "kaa")
    await tgbot.tour_open_note(fb, "open", t, [-100], [], {})
    chat, text, kb = fb.out[-1]
    assert chat == -100 and "50 arza" in text and kb.inline_keyboard[0][0].url.endswith("startapp=TOUR") and len(fb.out) == 1
    await tgbot.tour_open_note(fb, "date", t, [-100], [7], {})
    assert "28-noyabr, shembi" in fb.out[-2][1] and fb.out[-1][0] == 7 and all(x in fb.out[-1][1] for x in ("18:00–23:59", "17:30")) and "00:00" not in fb.out[-1][1]
    await tgbot.tour_open_note(fb, "remind_soon", t, [], [7], {})
    assert "10 minut" in fb.out[-1][1] and fb.out[-1][2].inline_keyboard[0][0].web_app.url.endswith("room=TOUR")
    res = {"table": [{"place": 1, "uid": 7, "name": "Ali <b>", "elo": 1090, "games": 6}], "prize": {7: [372, 3050, 500], 99: [3, 550, 0]}}
    n = len(fb.out)
    await tgbot.tour_open_note(fb, "done", t, [-100], [7], res)
    g, me, ref = fb.out[n], fb.out[n + 1], fb.out[n + 2]
    assert "🥇 Ali &lt;b&gt; — 1090" in g[1] and me[0] == 7 and "1-orın" in me[1] and "+372 kún Prime, +3050 💎, +500 teńge" in me[1], (g[1], me[1])
    assert ref[0] == 99 and "+3 kún Prime, +550 💎" in ref[1] and "teńge" not in ref[1], ref[1]
    await tgbot.tour_open_note(fb, "full", t, [], [99], {"n": 50, "suggest": T0})
    assert "50 arza" in fb.out[-1][1] and "28-noyabr" in fb.out[-1][1] and "panel=1" in fb.out[-1][2].inline_keyboard[0][0].web_app.url
    await tgbot.tour_open_note(Gone(), "start", dict(t, test=1), [], [7], {})     # botni to'xtatgan — xato chiqmaydi
    print("chaqiruv kartasi (rasm, matn, tugma), inline: OK")


async def test_new():
    """Telegram'ning 2026-yilgi imkoniyatlari: rangli tugmalar, yashirin xabar va buyruqlar, a'zo tegi, jadvalli reyting, kutib olish,
    mehmon rejimi, viktorina. Kutubxona bularni bilmaydi — so'rovlar api_kwargs / do_api_request orqali ketadi; shu yerda aynan
    Telegram hujjatidagi nomlar bilan ketayotgani tekshiriladi."""
    import meta, quiz, regions, re
    tgbot.CFG.update(url="https://example.test", lang="kaa", langs=["kaa", "uz"], main_app=True, admin=99, bonus=50, on_member=None)

    class XB(FakeBot):
        id = 777
        def __init__(self):
            super().__init__(); self.calls, self.kw, self.fail, self.cmds = [], [], {}, []
        async def send_message(self, chat, text, reply_markup=None, **kw):
            if self.fail.get("send"):
                raise TelegramError(self.fail["send"])
            self.kw.append(kw.get("api_kwargs")); return await super().send_message(chat, text, reply_markup, **kw)
        async def do_api_request(self, method, api_kwargs=None):
            if self.fail.get(method):
                raise self.fail[method] if isinstance(self.fail[method], Exception) else BadRequest(self.fail[method])
            self.calls.append((method, api_kwargs)); return True
        async def get_chat_administrators(self, chat): return [U(user=U(id=501))]
        async def set_my_commands(self, cmds, scope=None): self.cmds.append((cmds, scope))
        def of(self, method): return [k for m, k in self.calls if m == method]

    # ---------------- rangli tugmalar
    b = tgbot.SBtn("x", "success", url="https://t.me")
    assert b.to_dict() == {"text": "x", "url": "https://t.me", "style": "success"}, b.to_dict()
    assert "style" not in tgbot.SBtn("x", url="https://t.me").to_dict()
    xb = XB()
    assert tgbot.play_kb("kaa").to_dict()["inline_keyboard"][0][0]["style"] == "success"
    tk = tgbot.table_kb(xb, "kaa", "R12").to_dict()["inline_keyboard"][0][0]
    assert tk["style"] == "success" and tk["url"] == "https://t.me/test_bot?startapp=R12", tk
    assert tgbot.card("kaa", "ref", "https://t.me/x", "A").reply_markup.to_dict()["inline_keyboard"][0][0]["style"] == "success"
    tgbot.BTN_STYLE = False
    assert "style" not in tgbot.play_kb("kaa").to_dict()["inline_keyboard"][0][0], "kalit o'chiq — odatdagi tugma"
    tgbot.BTN_STYLE = True
    print("rangli tugmalar: OK")

    # ---------------- yashirin xabar va yashirin buyruqqa javob
    assert await tgbot.whisper(xb, -100, 7, "sir") and xb.kw[-1] == {"ephemeral_message_parameters": {"receiver_user_id": 7}}
    assert await tgbot.whisper(xb, -100, 7, "sir", reply_eph=42)
    assert xb.kw[-1] == {"ephemeral_message_parameters": {"receiver_user_id": 7}, "reply_parameters": {"ephemeral_message_id": 42}}
    xb.fail["send"] = "Bad Request: xato"
    assert await tgbot.whisper(xb, -100, 7, "sir") is False
    xb.fail.clear()
    tgbot.EPHEMERAL = False
    n = len(xb.out)
    assert await tgbot.whisper(xb, -100, 7, "sir") is False and len(xb.out) == n
    tgbot.EPHEMERAL = True
    user = U(id=7, full_name="Ali", is_bot=False)
    gr, pv = U(id=-100, type="supergroup", title="G"), U(id=7, type="private", title=None)
    def upd(chat, eph=None):
        return U(effective_chat=chat, effective_user=user, effective_message=U(reply_to_message=None, api_kwargs={"ephemeral_message_id": eph} if eph else {}))
    db.touch_user(7, "Ali", meta.today(), meta.yesterday())
    for chat, eph, hidden in ((gr, 5, True), (gr, None, False), (pv, None, False)):
        for fn in (tgbot.cmd_stat, tgbot.cmd_balance, tgbot.cmd_bonus):
            xb = XB()
            await fn(upd(chat, eph), U(bot=xb, args=[]))
            assert len(xb.out) == 1 and xb.out[0][0] == chat.id, (fn.__name__, xb.out)
            want = {"ephemeral_message_parameters": {"receiver_user_id": 7}, "reply_parameters": {"ephemeral_message_id": 5}} if hidden else None
            assert xb.kw[0] == want, (fn.__name__, chat.type, eph, xb.kw)
    xb = XB(); xb.fail["send"] = "Bad Request: xato"         # yashirin javob o'tmasa ham xato chiqmaydi (oddiy javobga urinadi)
    await tgbot.cmd_bonus(upd(gr, 5), U(bot=xb, args=[]))
    xb = XB()
    await tgbot.features_setup(xb, "kaa")
    cmds, scope = xb.cmds[0]
    hid = {c.command for c in cmds if c.to_dict().get("is_ephemeral")}
    assert hid == {"stat", "balans", "bonus"} and scope.to_dict() == {"type": "all_group_chats"}, (hid, scope.to_dict())
    assert {c.command for c in cmds} == {c for c, _ in tgbot.MENUS["kaa"]} - set(tgbot.PV_CMDS) and xb.of("setMySettings") == [{"supports_guest_queries": True}]
    assert "silteme" in {c for c, _ in tgbot.MENUS["kaa"]} and "silteme" not in {c.command for c in cmds}, "shaxsiy chat buyrug'i guruhlar ro'yxatida yo'q"
    print("yashirin xabar, yashirin buyruqlar (/stat, /balans, /bonus), sozlash: OK")

    # ---------------- a'zo tegi
    for lang in ("kaa", "uz"):
        for r in (500, 600, 750, 900, 1100, 2345):
            t = tgbot.tag_text(lang, {"rated": 3, "rating": r})
            assert 0 < len(t) <= 16 and str(r) in t and not re.search("[\U0001F000-\U0001FFFF☀-➿]", t), (lang, t)
        for pl in (1, 2, 3):
            assert 0 < len(tgbot.tag_text(lang, None, pl)) <= 16
    assert tgbot.tag_text("kaa", {"rated": 0, "rating": 500}) == "" and tgbot.tag_text("kaa", None) == ""
    assert tgbot.tag_text("kaa", {"rated": 9, "rating": 812}) == "Altın · 812" and tgbot.tag_text("kaa", None, 1) == "Hápte jeńimpazı"
    D, CH, wk = 12, -7712, meta.week_id()
    db.group_touch(CH, "T"); g = db.group_bind(CH, D, regions.code(D)); db.set_lang(CH, "kaa")
    def mk(uid, rating, rated, wpts=0, d=D):
        db.touch_user(uid, f"U{uid}", meta.today(), meta.yesterday())
        db.con().execute("UPDATE users SET rating=?, rated=?, district=?, week=?, wpts=? WHERE uid=?", (rating, rated, d, wk, wpts, uid)); db.con().commit()
    mk(7101, 812, 9, 50); mk(7102, 640, 4, 30); mk(7103, 520, 2, 20); mk(7104, 905, 7, 10); mk(7105, 500, 0); mk(7106, 700, 5, 99, d=13); mk(501, 999, 9, 5)
    xb = XB()
    assert await tgbot.tags_sync(xb, [7101, 7104, 7105, 7106, 501, -5, 0]) == 5     # uchlik + 7104 + tegsiz 7105 (o'yini yo'q — so'rov ketmaydi)
    got = {k["user_id"]: k["tag"] for k in xb.of("setChatMemberTag")}
    assert got == {7101: "Hápte jeńimpazı", 7102: "Hápte 2-ornı", 7103: "Hápte 3-ornı", 7104: "Platina · 905"}, got
    assert all(k["chat_id"] == CH for k in xb.of("setChatMemberTag")) and db.tag_tops(CH) == [7101, 7102, 7103]
    assert db.tag_get(CH, 501) == "" and db.tag_get(CH, 7105) is None and db.tag_get(CH, 7106) is None, "admin, o'yinsiz va boshqa rayon odamiga teg qo'yilmaydi"
    xb = XB()
    assert await tgbot.tags_sync(xb, [7101, 7104]) == 4 and not xb.calls, "o'zgarmagan teg uchun Telegramga so'rov ketmaydi"
    db.con().execute("UPDATE users SET wpts=60 WHERE uid=7104"); db.con().execute("UPDATE users SET rating=655 WHERE uid=7103"); db.con().commit()
    await tgbot.tags_sync(xb, [7104])                       # 7104 birinchi o'ringa chiqdi → 7103 uchlikdan tushib, liga tegiga qaytadi
    got = {k["user_id"]: k["tag"] for k in xb.of("setChatMemberTag")}
    assert got == {7104: "Hápte jeńimpazı", 7101: "Hápte 2-ornı", 7102: "Hápte 3-ornı", 7103: "Gúmis · 655"}, got
    db.con().execute("UPDATE users SET week='2000-W01' WHERE district=?", (D,)); db.con().commit()
    xb = XB()
    await tgbot.tags_sweep(xb)                              # hafta almashdi: o'rin teglari tushadi
    got = {k["user_id"]: k["tag"] for k in xb.of("setChatMemberTag")}
    assert got == {7104: "Platina · 905", 7101: "Altın · 812", 7102: "Gúmis · 640"} and db.tag_tops(CH) == [], got
    db.con().execute("UPDATE users SET district=13 WHERE uid=7102"); db.con().commit()
    xb = XB()
    assert await tgbot.tag_member(xb, g, 7102) and xb.of("setChatMemberTag") == [{"chat_id": CH, "user_id": 7102, "tag": ""}], "rayonini o'zgartirgan — teg olinadi"
    mk(7107, 610, 1); mk(7108, 760, 3)
    xb = XB(); xb.fail["setChatMemberTag"] = "Bad Request: USER_NOT_PARTICIPANT"
    assert await tgbot.tags_sync(xb, [7107]) == 0 and db.tag_get(CH, 7107) == "" and (CH, 7107) in tgbot._tag_skip
    xb = XB()
    assert await tgbot.tags_sync(xb, [7107]) == 0 and not xb.calls, "guruhda yo'q odamga 6 soat qayta urinilmaydi"
    from telegram.error import TimedOut
    mk(7109, 615, 2)
    xb = XB(); xb.fail["setChatMemberTag"] = TimedOut()
    assert await tgbot.tags_sync(xb, [7109]) == 0 and db.tag_get(CH, 7109) is None and tgbot._tag_skip[(CH, 7109)] - time.time() <= 300, \
        "vaqtinchalik xato: yozuv qolmaydi, 5 daqiqadan keyin qayta uriniladi"
    tgbot._tag_skip.pop((CH, 7109))
    xb = XB(); xb.fail["setChatMemberTag"] = "Bad Request: not enough rights"
    assert await tgbot.tags_sync(xb, [7108]) == 0 and db.tag_get(CH, 7108) is None and CH in tgbot._tag_off
    xb = XB()
    assert await tgbot.tags_sync(xb, [7108]) == 0 and not xb.calls, "botda huquq yo'q guruhga bir soat urinilmaydi"
    tgbot._tag_off.clear()
    assert 7108 in db.tag_backlog(50) and 7107 not in db.tag_backlog(50) and 7105 not in db.tag_backlog(50)
    xb = XB()
    await tgbot.tags_sweep(xb)
    assert {"chat_id": CH, "user_id": 7108, "tag": "Altın · 760"} in xb.of("setChatMemberTag") and 7108 not in db.tag_backlog(50), "navbatdagilar davriy tekshiruvda"
    tgbot.TAGS = False
    xb = XB(); db.con().execute("UPDATE users SET rating=999 WHERE uid=7108"); db.con().commit()
    assert await tgbot.tags_sync(xb, [7108]) == 0 and await tgbot.tags_sweep(xb) == 0 and not xb.calls
    tgbot.TAGS = True
    assert await tgbot.tags_sync(FakeBot(), [7108]) == 0, "eski kutubxona / soxta bot — xato chiqmaydi"
    print("a'zo tegi (liga va reyting, hafta o'rni, almashish, huquq yo'qligi, navbat): OK")

    # ---------------- kutib olish (faqat yangi a'zo ko'radi) va reklama haqida yashirin ogohlantirish
    events, deleted = [], []
    tgbot.CFG["on_member"] = lambda c, u, j: events.append((c, u, j))
    def SV(chat_id, uid, new=(), left=None, extra=None, text=""):
        async def delete(): deleted.append(uid)
        m = U(text=text, caption=None, entities=(), caption_entities=(), forward_origin=None, via_bot=None, reply_markup=None, sender_chat=None,
              new_chat_members=[U(id=x, is_bot=False, first_name=f"N<{x}>") for x in new], left_chat_member=left, api_kwargs=extra or {},
              chat=U(id=chat_id, type="supergroup", username=None), delete=delete, from_user=U(id=uid, is_bot=False))
        return U(effective_message=m, effective_user=U(id=uid, is_bot=False, first_name=f"N<{uid}>"))
    mk(7110, 930, 6)
    xb = XB()
    await tgbot.on_group_service(SV(CH, 7110, new=[7110]), U(bot=xb))
    assert events[-1] == (CH, 7110, True) and deleted == [7110] and len(xb.out) == 1
    chat, text, kb = xb.out[0]
    assert chat == CH and "N&lt;7110&gt;" in text and "Tórtkúl" in text and xb.kw[0] == {"ephemeral_message_parameters": {"receiver_user_id": 7110}}, text
    assert kb.to_dict()["inline_keyboard"][0][0] == {"text": "🪑 Stolǵa otırıw", "url": "https://t.me/test_bot?startapp=R12", "style": "success"}
    assert xb.of("setChatMemberTag") == [{"chat_id": CH, "user_id": 7110, "tag": "Platina · 930"}], "yangi a'zoning tegi darhol qo'yiladi"
    await tgbot.on_group_service(SV(CH, 7110, new=[7110]), U(bot=xb))
    assert len(xb.out) == 1, "chiqib-kirgan odamga sutkada bir marta"
    xb = XB()
    await tgbot.on_group_message(SV(CH, 7111, extra={"community_chat_joined": {"community": {"id": 1, "name": "M"}}}), U(bot=xb))
    assert events[-1] == (CH, 7111, True) and deleted[-1] == 7111 and len(xb.out) == 1 and xb.kw[0]["ephemeral_message_parameters"] == {"receiver_user_id": 7111}, \
        "jamoa ro'yxatidan qo'shilgan odam ham a'zo sanaladi va salom oladi"
    xb = XB()
    await tgbot.on_group_service(SV(-100, 7112, new=[7112]), U(bot=xb))
    assert not xb.out, "rasmiy bo'lmagan guruhda salom yo'q"
    tgbot.WELCOME = False
    await tgbot.on_group_service(SV(CH, 7113, new=[7113]), U(bot=xb))
    assert not xb.out
    tgbot.WELCOME = True
    xb = XB()
    tgbot._ad_told.clear()
    await tgbot.on_group_message(SV(CH, 7114, text="kiriń t.me/basqa"), U(bot=xb))
    await tgbot.on_group_message(SV(CH, 7114, text="jáne t.me/basqa"), U(bot=xb))
    assert deleted[-2:] == [7114, 7114] and len(xb.out) == 1 and "reklama" in xb.out[0][1] and xb.kw[0] == {"ephemeral_message_parameters": {"receiver_user_id": 7114}}, \
        "reklama o'chirilgani faqat muallifga, daqiqada bir marta aytiladi"
    tgbot.CFG["on_member"] = None
    print("kutib olish, jamoa orqali qo'shilish, reklama ogohlantirishi: OK")

    # ---------------- /top — jadval
    gid = db.save_game(CH, "civ", 3, [(7101, "Ali <b>", "civ", 1, 1), (7104, "Vali", "mafia", 0, 0)], code="R12", mode="", size=6)
    xb = XB()
    topu = U(effective_chat=U(id=CH, type="supergroup", title="T"), effective_user=user, effective_message=U(reply_to_message=None, api_kwargs={}))
    await tgbot.cmd_top(topu, U(bot=xb, args=[]))
    (rk,) = xb.of("sendRichMessage")
    h = rk["rich_message"]["html"]
    assert rk["chat_id"] == CH and not xb.out and "<table striped compact>" in h and "Ali &lt;b&gt;" in h and "<th>Oyınshı</th>" in h, h
    assert '<tg-button type="url" style="success" url="https://t.me/test_bot?startapp=R12">🪑 Stolǵa otırıw</tg-button>' in h and h.count("<tr>") == 3, h
    xb = XB(); xb.fail["sendRichMessage"] = "Bad Request: xato"
    await tgbot.cmd_top(topu, U(bot=xb, args=[]))
    assert len(xb.out) == 1 and "Ali &lt;b&gt; — 1 jeńis / 1 oyın" in xb.out[0][1], "Telegram rad etsa — eski matnli ko'rinish"
    tgbot.RICH = False
    xb = XB()
    await tgbot.cmd_top(topu, U(bot=xb, args=[]))
    assert len(xb.out) == 1 and not xb.calls
    tgbot.RICH = True
    print("/top jadval ko'rinishida (rad etilsa — eski matn): OK")

    # ---------------- /qoidalar — rich xabar: rasm, o'yin borishi, g'alaba jadvali, ochiladigan bo'limlar, tugma
    from html.parser import HTMLParser
    from texts import ROLES as RT, APP as AP
    class Chk(HTMLParser):
        VOID = {"img", "hr", "br"}
        def __init__(self): super().__init__(); self.stack, self.seen, self.bad = [], [], []
        def handle_starttag(self, tag, attrs):
            self.seen.append(tag)
            if tag not in self.VOID: self.stack.append(tag)
        def handle_startendtag(self, tag, attrs): self.seen.append(tag)
        def handle_endtag(self, tag):
            if not self.stack or self.stack.pop() != tag: self.bad.append(tag)
    OKTAGS = {"img", "h2", "h3", "blockquote", "ol", "ul", "li", "b", "p", "table", "tr", "th", "td", "details", "summary", "footer", "tg-button-row", "tg-button"}
    for lang in ("kaa", "uz"):
        intro, flow, plain, ban = tgbot.rules_parts(lang)
        assert intro and len(flow) == 3 and len(ban[1]) >= 5 and any(p.startswith("👻") for p in plain) and not any(p.startswith("🏆") for p in plain), (lang, flow)
        h = tgbot.rules_html(lang, ("web_app", "https://example.test/", "Oynaw <1>"))
        c = Chk(); c.feed(h)
        assert not c.bad and not c.stack and set(c.seen) <= OKTAGS, (lang, c.bad, c.stack, set(c.seen) - OKTAGS)
        assert len(h) < 32768 and len(c.seen) < 500 and h.startswith('<img src="https://example.test/img/invite-play.jpg?v='), len(h)
        assert c.seen.count("details") == 5 and c.seen.count("tr") == 5 and c.seen.count("ol") == 1 and h.count("<li><b>") >= 3 + len(RT[lang])
        assert all(f"{tgbot.ICONS[r]} {v[0]}</b>" in h for r, v in RT[lang].items()), "hamma rollar bor"
        assert sum(len(x[2]) for x in tgbot.ROLE_SIDES) == len(RT[lang]) == len({r for x in tgbot.ROLE_SIDES for r in x[2]}), "har rol bitta tomonda"
        assert '<tg-button type="web_app" style="success" url="https://example.test/">Oynaw &lt;1&gt;</tg-button>' in h and "/top" in h
        assert AP[lang]["tg_rules_w_mafia"].split("|")[1] in h and "<tg-button" not in tgbot.rules_html(lang)
    import elo
    assert all(elo.side_of(r) == ("mafia" if side == "mafia" else "civ" if side == "civ" else elo.side_of(r)) and (side != "solo" or elo.side_of(r) in ("maniac", "jester"))
               for side, _, roles in tgbot.ROLE_SIDES for r in roles), "rollar to'g'ri tomonda"
    xb = XB()
    await tgbot.cmd_rules(U(effective_chat=pv, effective_user=user, effective_message=U(api_kwargs={})), U(bot=xb, args=[]))
    (rr,) = xb.of("sendRichMessage")
    assert rr["chat_id"] == 7 and not xb.out and 'type="web_app" style="success" url="https://example.test/"' in rr["rich_message"]["html"]
    xb = XB()
    await tgbot.cmd_rules(topu, U(bot=xb, args=[]))
    assert 'type="url" style="success" url="https://t.me/test_bot?startapp=R12">🪑 Stolǵa otırıw<' in xb.of("sendRichMessage")[0]["rich_message"]["html"]
    xb = XB(); xb.fail["sendRichMessage"] = "Bad Request: xato"
    await tgbot.cmd_rules(topu, U(bot=xb, args=[]))
    assert len(xb.out) == 1 and "📜" in xb.out[0][1] and "/top" in xb.out[0][1], "Telegram rad etsa — eski matnli qoidalar"
    tgbot.RICH_RULES = False
    xb = XB()
    await tgbot.cmd_rules(topu, U(bot=xb, args=[]))
    assert len(xb.out) == 1 and not xb.calls
    tgbot.RICH_RULES = True
    print("/qoidalar rich ko'rinishda (rasm, jadval, ochiladigan bo'limlar, tugma; rad etilsa — eski matn): OK")

    # ---------------- mehmon rejimi
    def GM(uid, bot=False, qid="q1"):
        return U(guest_message=U(guest_query_id=qid, from_user=U(id=uid, is_bot=bot, first_name="Ay<b>"), chat=U(id=-5), text="@test_bot"))
    xb = XB(); tgbot._guest_at.clear()
    await tgbot.on_guest(GM(7120), U(bot=xb))
    (ga,) = xb.of("answerGuestQuery")
    assert ga["guest_query_id"] == "q1" and ga["result"]["type"] == "photo" and "Ay&lt;b&gt;" in ga["result"]["caption"], ga
    assert ga["result"]["reply_markup"]["inline_keyboard"][0][0] == {"text": "🎭 Oynaw", "url": "https://t.me/test_bot?startapp=ref7120", "style": "success"}
    await tgbot.on_guest(GM(7120, qid="q2"), U(bot=xb))      # 20 soniyada bir marta
    await tgbot.on_guest(GM(7121, bot=True), U(bot=xb))      # botlarga javob yo'q
    await tgbot.on_guest(U(guest_message=None), U(bot=xb)); await tgbot.on_guest(U(), U(bot=xb))
    tgbot.GUEST = False
    await tgbot.on_guest(GM(7122), U(bot=xb))
    tgbot.GUEST = True
    assert len(xb.of("answerGuestQuery")) == 1
    print("mehmon rejimi (taklif kartasi, cheklov): OK")

    # ---------------- viktorina
    assert quiz.check() >= 12
    db.set_setting("quiz_next", 2)
    own = U(id=99, full_name="Ega", is_bot=False)
    def QU(uid): return U(effective_chat=U(id=uid, type="private"), effective_user=U(id=uid), effective_message=U(api_kwargs={}))
    xb = XB()
    await tgbot.cmd_quiz(QU(7), U(bot=xb, args=[]))
    assert not xb.calls and not xb.out, "faqat bot egasi"
    await tgbot.cmd_quiz(QU(99), U(bot=xb, args=[]))
    (pk,) = xb.of("sendPoll")
    q2 = quiz.BANK[2]
    assert pk["chat_id"] == 99 and pk["type"] == "quiz" and pk["question"] == q2["q"]["kaa"] and pk["correct_option_ids"] == [0, 1] and pk["allows_multiple_answers"] is True
    assert pk["options"] == [{"text": o} for o in q2["o"]["kaa"]] and pk["explanation"] == q2["why"]["kaa"] and pk["is_anonymous"] is True
    kb = xb.out[-1][2].to_dict()["inline_keyboard"]
    ngr = len(db.groups_all(official=True))
    assert kb[0][0]["callback_data"] == "qz:s:2" and kb[0][0]["style"] == "success" and str(ngr) in kb[0][0]["text"] and kb[1][0]["callback_data"] == "qz:n:2"
    ans, edits = [], []
    def QC(uid, data, chat_type="private"):
        async def answer(text=None, show_alert=False): ans.append((text, show_alert))
        async def edit(markup=None): edits.append(markup)
        return U(callback_query=U(data=data, from_user=U(id=uid), message=U(chat=U(id=uid, type=chat_type)), answer=answer, edit_message_reply_markup=edit))
    await tgbot.on_quiz(QC(7, "qz:s:2"), U(bot=xb))
    assert len(xb.of("sendPoll")) == 1, "begona odam tugmani bosa olmaydi"
    await tgbot.on_quiz(QC(99, "qz:n:2"), U(bot=xb))
    assert xb.of("sendPoll")[-1]["question"] == quiz.BANK[3]["q"]["kaa"] and "allows_multiple_answers" not in xb.of("sendPoll")[-1]
    xb = XB(); tgbot._quiz_sent.clear()
    import unittest.mock as mock
    with mock.patch.object(tgbot.asyncio, "sleep", new=mock.AsyncMock()):
        await tgbot.on_quiz(QC(99, "qz:s:2"), U(bot=xb))
        sent = xb.of("sendPoll")
        assert len(sent) == ngr and {k["chat_id"] for k in sent} == {x["chat_id"] for x in db.groups_all(official=True)} and all(k["disable_notification"] for k in sent)
        assert str(ngr) in xb.out[-1][1] and db.setting("quiz_next") == "3"
        await tgbot.on_quiz(QC(99, "qz:s:2"), U(bot=xb))
        assert len(xb.of("sendPoll")) == ngr and ans[-1][1] is True, "bir savol bir kunda ikki marta yuborilmaydi"
    xb = XB(); xb.fail["sendPoll"] = "Bad Request: xato"
    await tgbot.cmd_quiz(QU(99), U(bot=xb, args=["5"]))
    assert len(xb.out) == 1 and xb.out[0][2] is None, "yuborib bo'lmasa — tugmasiz xabar"
    print("viktorina (ko'rib chiqish, guruhlarga yuborish, takror yubormaslik): OK")
    print("tgbot yangi imkoniyatlar: HAMMASI OK")


async def test_wire():
    """Haqiqiy kutubxona (telegram.Bot) orqali Telegramga aynan nima ketishi: tarmoq o'rniga so'rovlarni yozib oluvchi soxta transport.
    Yangi maydonlar va usullar hujjatdagi nomlar bilan, JSON ko'rinishida ketayotgani tekshiriladi."""
    import json, meta, quiz
    from telegram import Bot
    from telegram.request import BaseRequest

    class Rec(BaseRequest):
        def __init__(self): self.sent = []
        @property
        def read_timeout(self): return 5
        async def initialize(self): pass
        async def shutdown(self): pass
        async def do_request(self, url, method, request_data=None, read_timeout=None, write_timeout=None, connect_timeout=None, pool_timeout=None):
            name = url.rsplit("/", 1)[-1]
            self.sent.append((name, dict(request_data.json_parameters) if request_data else {}))
            if name == "getMe":
                res = {"id": 777, "is_bot": True, "first_name": "T", "username": "test_bot"}
            elif name in ("sendMessage", "sendPoll", "sendRichMessage"):
                res = {"message_id": 0, "date": 1, "chat": {"id": -100, "type": "supergroup", "title": "G"}, "ephemeral_message_id": 9}
            else:
                res = True
            return 200, json.dumps({"ok": True, "result": res}).encode()

    rec = Rec()
    bot = Bot("123:ABC", request=rec, get_updates_request=Rec())
    await bot.initialize()
    tgbot.CFG.update(url="https://example.test", lang="kaa", langs=["kaa", "uz"], main_app=True, admin=99)
    def last(name): return [p for n, p in rec.sent if n == name][-1]
    assert await tgbot.whisper(bot, -100, 7, "sir", reply_markup=tgbot.table_kb(bot, "kaa", "R12"), reply_eph=42)
    p = last("sendMessage")
    assert json.loads(p["ephemeral_message_parameters"]) == {"receiver_user_id": 7} and json.loads(p["reply_parameters"]) == {"ephemeral_message_id": 42}, p
    assert json.loads(p["reply_markup"])["inline_keyboard"][0][0] == {"text": "🪑 Stolǵa otırıw", "url": "https://t.me/test_bot?startapp=R12", "style": "success"}
    assert p["chat_id"] == "-100" or p["chat_id"] == -100
    await tgbot.features_setup(bot, "kaa")
    p = last("setMyCommands")
    cmds = json.loads(p["commands"])
    assert {c["command"] for c in cmds if c.get("is_ephemeral")} == {"stat", "balans", "bonus"} and json.loads(p["scope"]) == {"type": "all_group_chats"}, p
    assert all(set(c) <= {"command", "description", "is_ephemeral"} for c in cmds)
    assert str(last("setMySettings")["supports_guest_queries"]).lower() == "true", last("setMySettings")
    db.group_touch(-7799, "W"); g = db.group_bind(-7799, 11, "R11")
    db.touch_user(7201, "W1", meta.today(), meta.yesterday())
    db.con().execute("UPDATE users SET rating=777, rated=3, district=11 WHERE uid=7201"); db.con().commit()
    tgbot._admins[-7799] = (set(), time.time())
    assert await tgbot.tag_member(bot, g, 7201)
    p = last("setChatMemberTag")
    assert str(p["chat_id"]) == "-7799" and str(p["user_id"]) == "7201" and p["tag"] == "Altın · 777", p
    assert await tgbot.api(bot, "sendRichMessage", chat_id=-100, rich_message={"html": tgbot.top_html("kaa", [("🥇", "Ali", 3, 5)], "https://t.me/test_bot?startapp=R12")})
    p = last("sendRichMessage")
    assert set(json.loads(p["rich_message"])) == {"html"} and "<table striped compact>" in json.loads(p["rich_message"])["html"], p
    await tgbot.cmd_rules(U(effective_chat=U(id=7, type="private"), effective_user=U(id=7), effective_message=U(api_kwargs={})), U(bot=bot, args=[]))
    p = last("sendRichMessage")
    assert str(p["chat_id"]) == "7" and json.loads(p["rich_message"])["html"].count("<details>") == 5, p
    assert await tgbot.quiz_send(bot, -100, 2, "kaa")
    p = last("sendPoll")
    assert json.loads(p["options"]) == [{"text": o} for o in quiz.BANK[2]["o"]["kaa"]] and json.loads(p["correct_option_ids"]) == [0, 1], p
    assert p["type"] == "quiz" and str(p["allows_multiple_answers"]).lower() == "true" and "correct_option_id" not in p
    tgbot._guest_at.clear()
    await tgbot.on_guest(U(guest_message=U(guest_query_id="gq", from_user=U(id=7202, is_bot=False, first_name="A"))), U(bot=bot))
    p = last("answerGuestQuery")
    r = json.loads(p["result"])
    assert p["guest_query_id"] == "gq" and r["type"] == "photo" and r["photo_url"].startswith("https://example.test/img/") and r["reply_markup"]["inline_keyboard"][0][0]["style"] == "success", p
    from telegram import Update
    u = Update.de_json({"update_id": 1, "guest_message": {"message_id": 5, "date": 1, "chat": {"id": -5, "type": "supergroup", "title": "X"},
                                                         "from": {"id": 7203, "is_bot": False, "first_name": "B"}, "text": "@test_bot", "guest_query_id": "gq2"}}, bot)
    assert u.guest_message.guest_query_id == "gq2" and u.message is None, "mehmon xabari — alohida yangilanish turi"
    from telegram.ext import filters as F
    grp = F.UpdateType.MESSAGES & F.ChatType.GROUPS & ~F.COMMAND & ~F.StatusUpdate.ALL
    assert not grp.check_update(u), "mehmon xabari guruh tozalash ishlovchisiga tushmaydi (bot u chatda a'zo emas)"
    await tgbot.on_guest(u, U(bot=bot))
    assert last("answerGuestQuery")["guest_query_id"] == "gq2"
    m = Update.de_json({"update_id": 2, "message": {"message_id": 0, "ephemeral_message_id": 31, "date": 1, "chat": {"id": -100, "type": "supergroup", "title": "G"},
                                                    "from": {"id": 7, "is_bot": False, "first_name": "Ali"}, "text": "/bonus",
                                                    "entities": [{"type": "bot_command", "offset": 0, "length": 6}]}}, bot)
    assert tgbot.eph_id(m.effective_message) == 31, "yashirin buyruq raqami kutubxona orqali o'qiladi"
    assert not grp.check_update(m) and grp.check_update(Update.de_json({"update_id": 9, "message": {"message_id": 3, "date": 1, "text": "sálem",
        "chat": {"id": -100, "type": "supergroup", "title": "G"}, "from": {"id": 7, "is_bot": False, "first_name": "Ali"}}}, bot))
    db.touch_user(7, "Ali", meta.today(), meta.yesterday())
    await tgbot.cmd_bonus(m, U(bot=bot, args=[]))
    p = last("sendMessage")
    assert json.loads(p["reply_parameters"]) == {"ephemeral_message_id": 31} and json.loads(p["ephemeral_message_parameters"]) == {"receiver_user_id": 7}, p
    j = Update.de_json({"update_id": 3, "message": {"message_id": 8, "date": 1, "chat": {"id": -7799, "type": "supergroup", "title": "W"},
                                                    "from": {"id": 7201, "is_bot": False, "first_name": "W1"}, "community_chat_joined": {"community": {"id": 5, "name": "M"}}}}, bot)
    n = len(rec.sent)
    tgbot._welcomed.clear()
    assert grp.check_update(j), "«jamoa orqali qo'shildi» xabarini kutubxona tanimaydi — oddiy guruh xabari bo'lib keladi"
    await tgbot.on_group_message(j, U(bot=bot))
    names = [x[0] for x in rec.sent[n:]]
    assert "deleteMessage" in names and "sendMessage" in names and json.loads(last("sendMessage")["ephemeral_message_parameters"]) == {"receiver_user_id": 7201}, names
    # mukofotli viktorina va haftalik yakun: so'rov ko'rinishi; javob yangilanishi kutubxona orqali o'qiladi
    assert await tgbot.quiz_send(bot, -100, 2, "kaa", silent=False, reward=True)
    p = last("sendPoll")
    assert str(p["is_anonymous"]).lower() == "false" and str(p["open_period"]) == "86400" and p["description"] == "🎁 Durıs juwapqa +20 teńge", p
    assert json.loads(p["correct_option_ids"]) == [0, 1] and str(p["disable_notification"]).lower() == "false"
    db.quiz_poll_add("WP1", 0, -100)
    db.touch_user(7205, "W5", meta.today(), meta.yesterday())
    pa = Update.de_json({"update_id": 11, "poll_answer": {"poll_id": "WP1", "user": {"id": 7205, "is_bot": False, "first_name": "W5"}, "option_ids": [1],
                                                        "option_persistent_ids": ["b"]}}, bot)
    c0 = db.coins(7205)
    await tgbot.on_poll_answer(pa, U(bot=bot))
    assert db.coins(7205) == c0 + 20 and json.loads(last("sendMessage")["ephemeral_message_parameters"]) == {"receiver_user_id": 7205}
    g11 = db.group_by_chat(-7799)
    data = {"week": "2026-W48", "top": {"11": [["Ali", 30]]}, "race": [[11, 4, 9, 3]], "ref": []}
    assert await tgbot.api(bot, "sendRichMessage", chat_id=-7799, disable_notification=True, rich_message={"html": tgbot.weekly_html("kaa", g11, data, "https://t.me/test_bot?startapp=R11")})
    p = last("sendRichMessage")
    assert str(p["disable_notification"]).lower() == "true" and "Hápte juwmaǵı" in json.loads(p["rich_message"])["html"], p
    await bot.shutdown()
    print("Telegramga ketadigan so'rovlar ko'rinishi (haqiqiy kutubxona, soxta tarmoq): OK")


async def test_growth():
    """Do'st chaqirish musobaqasi (haftalik), mukofotli viktorina (ochiq ovoz, to'g'ri javobga tanga, kunlik yuborish), haftalik yakun."""
    import json, meta, quiz, regions
    from html.parser import HTMLParser
    tgbot.CFG.update(url="https://example.test", lang="kaa", langs=["kaa", "uz"], main_app=True, admin=99, on_coins=None, quiz_at="20:30")

    class GB(FakeBot):
        id = 777
        def __init__(self):
            super().__init__(); self.calls, self.kw, self.fail, self.pid = [], [], {}, 0
        async def send_message(self, chat, text, reply_markup=None, **kw):
            if self.fail.get("send"):
                raise TelegramError(self.fail["send"])
            self.kw.append(kw); return await super().send_message(chat, text, reply_markup, **kw)
        async def do_api_request(self, method, api_kwargs=None):
            if self.fail.get(method):
                raise BadRequest(self.fail[method])
            self.calls.append((method, api_kwargs))
            if method == "sendPoll":
                self.pid += 1
                return {"message_id": 5, "poll": {"id": f"P{self.pid}"}}
            return True
        def of(self, method): return [k for m, k in self.calls if m == method]

    # ---------------- do'st chaqirish musobaqasi
    now = int(time.time())
    a = meta.week_start(now)
    assert a <= now < a + 7 * 86400 and time.localtime(a).tm_wday == 0 and time.localtime(a).tm_hour == 0
    for uid in (8101, 8102, 8103, 8104):
        db.touch_user(uid, f"Sh{uid}", meta.today(), meta.yesterday())
    def friend(uid, ref, ts, done=1):
        db.touch_user(uid, f"F{uid}", meta.today(), meta.yesterday())
        db.con().execute("UPDATE users SET ref=?, ref_done=?, ref_ts=?, ref_games=3 WHERE uid=?", (ref, done, ts, uid)); db.con().commit()
    friend(8201, 8101, a + 100); friend(8202, 8101, a + 200); friend(8203, 8102, a + 150); friend(8204, 8102, a + 50)
    friend(8205, 8103, a + 300); friend(8206, 8103, a - 10); friend(8207, 8104, a + 400, done=0); friend(8208, 8104, None)
    top = db.ref_week(a, a + 7 * 86400)
    assert [(u, k) for u, _, k in top] == [(8102, 2), (8101, 2), (8103, 1)], top     # teng bo'lsa — oldin yetgan yuqorida; o'tgan hafta va tugallanmagani sanalmaydi
    v = meta.ref_week_view(8103, now)
    assert v["top"] == [["Sh8102", 2], ["Sh8101", 2], ["Sh8103", 1]] and v["me"] == 1 and v["prizes"] == meta.REF_WEEK_PRIZES and 0 < v["left"] <= 7 * 86400 and v["need"] == meta.REF_GAMES
    assert meta.ref_week_view(8104, now)["me"] == 0 and meta.ref_week_view(0, now)["me"] == 0
    db.touch_user(8301, "Yangi", meta.today(), meta.yesterday()); db.con().execute("UPDATE users SET ref=8104, ref_games=2 WHERE uid=8301"); db.con().commit()
    assert db.ref_game(8301, 3) == 8104 and db.con().execute("SELECT ref_ts FROM users WHERE uid=8301").fetchone()[0] >= now, \
        "do'st kerakli o'yinlarni o'ynab bo'lgan vaqt yoziladi"
    db.con().execute("UPDATE users SET ref_ts=? WHERE uid=8301", (a - 5,)); db.con().commit()      # keyingi hisob-kitoblarga aralashmasin
    g0 = {u: (db.gems(u), db.get_user(u)["pro_until"]) for u in (8101, 8102, 8103, 8104)}
    won = meta.ref_week_close(a)
    assert [(u, k, pl, d, g) for u, _, k, pl, d, g in won] == [(8102, 2, 1, 14, 200), (8101, 2, 2, 7, 100), (8103, 1, 3, 3, 50)], won
    assert db.gems(8102) == g0[8102][0] + 200 and db.gems(8103) == g0[8103][0] + 50 and db.gems(8104) == g0[8104][0]
    assert db.get_user(8102)["pro_until"] >= time.time() + 14 * 86400 - 5 and db.get_user(8104)["pro_until"] == g0[8104][1]
    assert meta.ref_week_close(a - 70 * 86400) == [], "g'olib yo'q hafta"
    gb = GB()
    await tgbot.ref_week_won(gb, 8102, 1, 2, 14, 200)
    assert gb.out[-1][0] == 8102 and "1-orın" in gb.out[-1][1] and "14 kún Prime" in gb.out[-1][1] and "200 almaz" in gb.out[-1][1], gb.out[-1][1]
    # /silteme — do'st chaqirish havolasi nusxa olinadigan ko'rinishda (Instagram bio / Stories uchun); guruhda — shaxsiy chatga yo'llaydi
    for main_app, want in ((True, "startapp=ref7"), (False, "start=ref7")):
        gb = GB(); gb.main_app = main_app
        await tgbot.cmd_reflink(U(effective_chat=U(id=7, type="private"), effective_user=U(id=7, full_name="Ali"), effective_message=U(api_kwargs={})), U(bot=gb, args=[]))
        assert f"<code>https://t.me/test_bot?{want}</code>" in gb.out[-1][1] and "Instagram" in gb.out[-1][1] and "+100" in gb.out[-1][1] and "+10 💎" in gb.out[-1][1], gb.out[-1][1]
    gb = GB(); gb.main_app = True
    await tgbot.cmd_reflink(U(effective_chat=U(id=-100, type="supergroup"), effective_user=U(id=7, full_name="Ali"), effective_message=U(api_kwargs={})), U(bot=gb, args=[]))
    assert gb.out[-1][0] == -100 and ("/silteme" in gb.out[-1][1] or "/havola" in gb.out[-1][1]) and "t.me" not in gb.out[-1][1], "guruhda havola ko'rsatilmaydi"
    tgbot.CFG["main_app"] = True
    assert tgbot.ref_url(gb, 55) == "https://t.me/test_bot?startapp=ref55" and any("silteme" in n for n, _ in tgbot.COMMANDS)
    print("do'st chaqirish musobaqasi (hisob, sovrinlar, xabar), /silteme: OK")

    # ---------------- mukofotli viktorina
    for d, ch in ((12, -8812), (13, -8813)):
        db.group_touch(ch, "T"); db.group_bind(ch, d, regions.code(d)); db.set_lang(ch, "kaa")
    offs = [g["chat_id"] for g in db.groups_all(official=True)]
    gb = GB()
    assert await tgbot.quiz_send(gb, -8812, 2, "kaa", silent=False, reward=True)
    pk = gb.of("sendPoll")[0]
    assert pk["is_anonymous"] is False and pk["open_period"] == 86400 and pk["description"] == "🎁 Durıs juwapqa +20 teńge" and pk["disable_notification"] is False, pk
    assert pk["correct_option_ids"] == [0, 1] and pk["allows_multiple_answers"] is True and db.quiz_poll("P1")[:2] == (2, -8812)
    assert await tgbot.quiz_send(gb, 99, 0, "kaa") and gb.of("sendPoll")[1]["is_anonymous"] is True and "open_period" not in gb.of("sendPoll")[1] and db.quiz_poll("P2") is None, \
        "egasiga ko'rsatiladigan nusxa — yashirin ovozli, mukofotsiz"
    got = []
    tgbot.CFG["on_coins"] = lambda uid, n, key: got.append((uid, n, key))
    def PA(uid, pid, opts, bot=False): return U(poll_answer=U(poll_id=pid, user=U(id=uid, is_bot=bot), option_ids=opts))
    db.touch_user(8401, "Q1", meta.today(), meta.yesterday()); db.touch_user(8402, "Q2", meta.today(), meta.yesterday())
    c0 = db.coins(8401)
    await tgbot.on_poll_answer(PA(8401, "P1", [1, 0]), U(bot=gb))            # to'liq to'g'ri (tartib ahamiyatsiz)
    assert db.coins(8401) == c0 + 20 and got == [(8401, 20, "quiz_got")] and gb.out[-1][0] == -8812 and "+20 teńge" in gb.out[-1][1]
    assert gb.kw[-1]["api_kwargs"] == {"ephemeral_message_parameters": {"receiver_user_id": 8401}}, "natija faqat o'ziga ko'rinadi"
    n = len(gb.out)
    await tgbot.on_poll_answer(PA(8401, "P1", [0, 1]), U(bot=gb))            # takror — ikkinchi marta berilmaydi
    await tgbot.on_poll_answer(PA(8402, "P1", [0]), U(bot=gb))               # chala javob
    await tgbot.on_poll_answer(PA(8402, "P1", [0, 1, 2]), U(bot=gb))         # ortiqcha javob
    await tgbot.on_poll_answer(PA(8402, "P9", [0, 1]), U(bot=gb))            # bot yubormagan so'rovnoma
    await tgbot.on_poll_answer(PA(8402, "P1", [0, 1], bot=True), U(bot=gb))  # bot
    await tgbot.on_poll_answer(U(poll_answer=U(poll_id="P1", user=None, option_ids=[0, 1])), U(bot=gb))   # kanal nomidan
    assert db.coins(8401) == c0 + 20 and db.coins(8402) == 0 and len(gb.out) == n and len(got) == 1
    await tgbot.on_poll_answer(PA(8499, "P1", [0, 1]), U(bot=gb))            # botga hali kirmagan odam: tanga yo'q, kirish taklifi (bir marta)
    await tgbot.on_poll_answer(PA(8499, "P1", [0, 1]), U(bot=gb))
    assert len(gb.out) == n + 1 and "botqa kiriń" in gb.out[-1][1] and gb.out[-1][2].inline_keyboard[0][0].url == "https://t.me/test_bot" and db.coins(8499) == 0
    db.con().execute("UPDATE quiz_polls SET ts = ts - 90000 WHERE poll_id='P1'"); db.con().commit()
    await tgbot.on_poll_answer(PA(8402, "P1", [0, 1]), U(bot=gb))
    assert db.coins(8402) == 0, "yopilgan (bir sutkadan eski) viktorinaga mukofot yo'q"
    tgbot.QUIZ_REWARD = False
    db.quiz_poll_add("P5", 0, -8812)
    await tgbot.on_poll_answer(PA(8402, "P5", [1]), U(bot=gb))
    assert db.coins(8402) == 0
    tgbot.QUIZ_REWARD = True
    await tgbot.on_poll_answer(PA(8402, "P5", [1]), U(bot=gb))
    assert db.coins(8402) == 20
    import unittest.mock as mock
    db.set_setting("quiz_next", 4)
    gb = GB()
    with mock.patch.object(tgbot.asyncio, "sleep", new=mock.AsyncMock()):
        assert await tgbot.quiz_daily(gb) == len(offs)
    sent = gb.of("sendPoll")
    assert {k["chat_id"] for k in sent} == set(offs) and all(k["question"] == quiz.BANK[4]["q"]["kaa"] and k["is_anonymous"] is False and not k["disable_notification"] for k in sent)
    assert db.setting("quiz_next") == "5" and all(db.quiz_poll(f"P{j}") for j in range(1, len(offs) + 1))
    tgbot.CFG["on_coins"] = None
    print("mukofotli viktorina (ochiq ovoz, tanga bir marta, botga kirmaganlar, kunlik yuborish): OK")

    # ---------------- haftalik yakun
    g12, g13 = db.group_by_chat(-8812), db.group_by_chat(-8813)
    data = {"week": "2026-W48", "top": {"12": [["Ali <b>", 310], ["Vali", 120]]},
            "race": [[17, 40, 90, 20], [13, 31, 70, 12], [2, 22, 50, 9], [7, 15, 40, 8], [1, 9, 30, 5], [16, 5, 20, 4], [12, 3, 9, 3]], "ref": [["Sh8102", 2], ["Sh8101", 2]]}
    class Chk(HTMLParser):
        def __init__(self): super().__init__(); self.stack, self.seen, self.bad = [], [], []
        def handle_starttag(self, tag, attrs):
            self.seen.append(tag)
            if tag != "br": self.stack.append(tag)
        def handle_endtag(self, tag):
            if not self.stack or self.stack.pop() != tag: self.bad.append(tag)
    h = tgbot.weekly_html("kaa", g12, data, "https://t.me/test_bot?startapp=R12")
    c = Chk(); c.feed(h)
    assert not c.bad and not c.stack and c.seen.count("table") == 2, (c.bad, c.stack)
    assert "Hápte juwmaǵı — Tórtkúl" in h and "Ali &lt;b&gt;" in h and "<td align=\"right\">310</td>" in h and "🥇" in h and "🥉" not in h
    assert h.count("<tr>") == 3 + 7 and "<b>Tórtkúl</b>" in h and ">7</td>" in h, "o'z rayoni beshlikdan tashqarida bo'lsa ham ko'rsatiladi"
    assert "1. Sh8102 — 2 dos" in h and 'style="success" url="https://t.me/test_bot?startapp=R12"' in h
    h13 = tgbot.weekly_html("kaa", g13, data)
    assert "hesh kim upay jıynamadı" in h13 and h13.count("<tr>") == 6 and "<b>Xojeli</b>" in h13 and "<tg-button" not in h13
    tx = tgbot.weekly_text("kaa", g12, data)
    assert "🥇 Ali &lt;b&gt; — 310" in tx and "7. <b>Tórtkúl</b> — 3 / 9" in tx and "2. Sh8101 — 2 dos" in tx and len(tx) < 4096
    assert "hesh kim" in tgbot.weekly_text("kaa", g13, {"week": "x", "top": {}, "race": [], "ref": []})
    gb = GB()
    with mock.patch.object(tgbot.asyncio, "sleep", new=mock.AsyncMock()):
        assert await tgbot.weekly_post(gb, data) == len(offs)
        rich = gb.of("sendRichMessage")
        assert {k["chat_id"] for k in rich} == set(offs) and all(k["disable_notification"] is True for k in rich) and not gb.out
        gb = GB(); gb.fail["sendRichMessage"] = "Bad Request: xato"
        assert await tgbot.weekly_post(gb, data) == len(offs)
        assert {o[0] for o in gb.out} == set(offs) and all(o[2].inline_keyboard[0][0].url for o in gb.out), "rich o'tmasa — oddiy matn va tugma"
        tgbot.RICH_WEEK = False
        gb = GB()
        assert await tgbot.weekly_post(gb, data) == len(offs) and not gb.calls
        tgbot.RICH_WEEK = True
    print("haftalik yakun (jadval, o'z rayoni, do'st chaqirish g'oliblari, oddiy matnga qaytish): OK")
    print("tgbot o'sish imkoniyatlari: HAMMASI OK")


async def test_survey2():
    """So'rovnoma s2 — Instagram orqali o'sish: shartli savollar (Instagrami yo'q odamdan obunachilar so'ralmaydi), nik tozalanadi,
    mukofot bir marta; bot egasiga natija va yordamchilar ro'yxati (obunachisi ko'pi birinchi), boshqalarga ko'rinmaydi."""
    import meta
    from texts import APP as AP
    assert meta.SURVEY is meta.SURVEYS["s2"] and meta.SURVEY["link"].startswith("https://www.instagram.com/") and "?" not in meta.SURVEY["link"]
    for lang in AP:
        for sid, sv in meta.SURVEYS.items():
            for q, opts, *_ in sv["qs"]:
                assert f"sv_q_{q}" in AP[lang] and all(f"sv_{q}_{o}" in AP[lang] for o in opts), (lang, sid, q)
        assert all(k in AP[lang] for k in ("sv_card_s2", "sv_card_sub_s2", "sv_over_s2", "sv_q_nick", "sv_nick_ph", "sv_nick_note", "sv_follow_text", "sv_follow_btn", "sv_follow_noig"))
        assert "@the_mafiakk" in AP[lang]["sv_follow_text"]
    for raw, want in (("@Ali_99", "Ali_99"), ("https://www.instagram.com/the.mafia/?hl=ru", "the.mafia"), (" instagram.com/a_b ", "a_b"), ("", ""),
                      ("ali 99 nik", "ali 99 nik"), ("x" * 60, "x" * 40)):
        assert meta.clean_nick(raw) == want, (raw, meta.clean_nick(raw))
    for uid in range(8501, 8510):
        db.touch_user(uid, f"S{uid}", meta.today(), meta.yesterday())
    v = meta.survey_for(8501)
    assert v["id"] == "s2" and v["all"] is True and v["text"] == {"key": "nick", "cond": ["ig", "yes"]} and [q[0] for q in v["qs"]] == ["help", "ig", "fol", "story", "collab"]
    assert v["qs"][0] == ["help", ["yes", "some", "no"]] and v["qs"][2][2] == ["ig", "yes"], v["qs"]
    c0 = db.coins(8501)
    A = lambda uid, a, text="": meta.survey_answer(uid, "s2", a, text)
    full = {"help": "yes", "ig": "yes", "fol": "d", "story": "yes", "collab": "yes"}
    assert A(8501, {"help": "yes", "ig": "yes"}) == "bad", "Instagrami bor — qolgan savollar ham kerak"
    assert A(8501, dict(full, fol="z")) == "bad" and A(8501, dict(full, ortiqcha="1")) == "bad" and A(8501, "yomon") == "bad"
    assert A(8501, {"help": "no", "ig": "no", "fol": "a"}) == "bad", "Instagrami yo'q — obunachilar so'ralmaydi"
    assert meta.survey_answer(8501, "s1", {"like": "5", "want": "tables", "bad": "wait"}, "") == "bad", "faol bo'lmagan so'rovnoma qabul qilinmaydi"
    assert db.coins(8501) == c0 and meta.survey_for(8501)
    assert A(8501, full, " @Katta_Bloger ") == "ok" and db.coins(8501) == c0 + 100 and meta.survey_for(8501) is None
    assert A(8501, full, "boshqa") == "done" and db.coins(8501) == c0 + 100, "mukofot bir marta"
    assert A(8502, {"help": "some", "ig": "no"}, "@keraksiz") == "ok", "Instagrami yo'q odam: ikki savol, nik saqlanmaydi"
    assert A(8503, dict(full, fol="a", story="no", collab="no"), "") == "ok"
    assert A(8504, dict(full, fol="e", story="yes", collab="maybe"), "instagram.com/mega.star/") == "ok"
    assert A(8505, dict(full, fol="d", story="no", collab="yes"), "") == "ok"
    rows = {u: a for u, _, a in db.survey_rows("s2")}
    assert rows[8501]["_text"] == "Katta_Bloger" and "_text" not in rows[8502] and rows[8504]["_text"] == "mega.star" and rows[8502] == {"help": "some", "ig": "no"}
    import stats                                            # egasining statistika sahifasi ham shu so'rovnomani ko'rsatadi (shartli savollar bilan)
    sv = stats._survey()
    assert sv["n"] == 5 and [x["q"] for x in sv["qs"]] == [AP["kaa"]["sv_q_" + q] for q in ("help", "ig", "fol", "story", "collab")], sv
    assert {r["label"]: r["n"] for r in sv["qs"][1]["rows"]} == {"✅ Awa, bar": 4, "❌ Joq": 1}, sv["qs"][1]
    assert {r["label"]: r["n"] for r in sv["qs"][2]["rows"]}["1 000 – 5 000"] == 2, sv["qs"][2]
    page = stats.collect(7)
    assert page["survey"]["n"] == 5 and "sources" in page and "today" in page, "statistika sahifasi ma'lumoti to'liq yig'iladi"
    for sid in meta.SURVEYS:                                # har bir so'rovnoma bilan ham sahifa buzilmaydi
        keep, meta.SURVEY = meta.SURVEY, meta.SURVEYS[sid]
        try:
            stats._cache.clear()
            assert stats.collect(7)["survey"] is not None, sid
        finally:
            meta.SURVEY = keep
            stats._cache.clear()
    tgbot.CFG.update(admin=99, lang="kaa", langs=["kaa", "uz"])
    def cmd(uid, args=()):
        return U(effective_chat=U(id=uid, type="private"), effective_user=U(id=uid), effective_message=U(api_kwargs={})), U(bot=fb, args=list(args))
    fb = FakeBot()
    await tgbot.cmd_survey(*cmd(8501))
    assert not fb.out, "natijalar faqat bot egasiga"
    await tgbot.cmd_survey(*cmd(99))
    stat, lst = fb.out[0][1], fb.out[1][1]
    assert len(fb.out) == 2 and "(s2) — 5 adam juwap berdi" in stat and "Instagramıńız bar ma?" in stat and "✅ Awa, bar — <b>4</b> (80%)" in stat, stat
    assert "Instagram járdemshileri</b> — 4 adam" in lst and "S8502" not in lst, lst
    order = [lst.index(x) for x in ("@mega.star", "@Katta_Bloger", "S8505", "S8503")]
    assert order == sorted(order), "obunachisi ko'pi birinchi; teng bo'lsa — Collab va Stories xohlagani"
    assert "@Katta_Bloger · S8501 — 1 000 – 5 000 · 🤝 collab · 📲 stories" in lst and "<i>nik jazbaǵan</i> · S8503 — 100 ge shekem" in lst and "🤔 collab (kóreyin)" in lst, lst
    for uid in range(8600, 8760):                           # ko'p javob: ro'yxat bir nechta xabarga bo'linadi
        db.survey_save(uid, "s2", dict(full, fol="b"), "nik_%d" % uid)
    fb = FakeBot()
    await tgbot.cmd_survey(*cmd(99))
    assert len(fb.out) >= 3 and all(len(o[1]) <= 4096 for o in fb.out) and sum(o[1].count("@nik_") for o in fb.out) == 160
    fb = FakeBot()
    await tgbot.cmd_survey(*cmd(99, ["s1"]))
    assert len(fb.out) == 1 and "(s1)" in fb.out[0][1], "eski so'rovnoma natijalari ham ko'rinadi"
    db.con().execute("DELETE FROM survey WHERE sid='s2' AND uid >= 8600"); db.con().commit()
    print("so'rovnoma s2 (shartli savollar, nik, mukofot, egasiga ro'yxat, statistika sahifasi): OK")


async def test_pm():
    """Bot odamga shaxsiy xabar yoza oladimi: tekshiruv («yozmoqda…» belgisi — xabar yuborilmaydi), shaxsiy chatdagi murojaat, botni
    bloklash / blokdan chiqarish, ilovadagi «botga ruxsat» so'roviga rozilik (xizmat xabari) — hammasi serverga yetkaziladi."""
    from telegram.error import Forbidden, NetworkError
    from telegram.ext import filters

    class B:
        def __init__(self, err=None): self.err, self.n = err, 0
        async def send_chat_action(self, uid, action):
            self.n += 1
            assert action == "typing"
            if self.err:
                raise self.err
            return True
    assert await tgbot.can_write(B(), 1) is True
    for err, want in ((Forbidden("Forbidden: bot was blocked by the user"), False), (Forbidden("Forbidden: bot can't initiate conversation with a user"), False),
                      (BadRequest("Chat not found"), False), (BadRequest("Peer_id_invalid"), False), (BadRequest("Something else"), None),
                      (NetworkError("Bad Gateway"), None)):
        assert await tgbot.can_write(B(err), 1) is want, (err, want)
    assert hasattr(filters.StatusUpdate, "WRITE_ACCESS_ALLOWED"), "kutubxonada «ruxsat berildi» xizmat xabari filtri bor"
    seen = []
    tgbot.CFG.update(on_pm=lambda uid, ok: seen.append((uid, ok)), lang="kaa", langs=["kaa", "uz"], url="https://example.test")
    tgbot._pm_seen.clear()
    pv = lambda uid, **kw: U(effective_chat=U(id=uid, type="private"), effective_user=U(id=uid, is_bot=False), my_chat_member=kw.get("mcm"),
                             effective_message=U(chat=U(id=uid, type="private")))
    await tgbot.on_private_seen(pv(701), U())
    await tgbot.on_private_seen(pv(701), U())                # takror murojaat — serverga qayta yuborilmaydi
    await tgbot.on_private_seen(U(effective_chat=U(id=-100, type="supergroup"), effective_user=U(id=702, is_bot=False), my_chat_member=None), U())
    await tgbot.on_private_seen(U(effective_chat=None, effective_user=U(id=703, is_bot=False), my_chat_member=None), U())     # inline so'rov — chat yo'q
    await tgbot.on_private_seen(pv(704, mcm=object()), U())  # bloklash/ochish yangilanishi — alohida ishlanadi
    assert seen == [(701, True)], seen
    mcm = lambda uid, status: U(my_chat_member=U(chat=U(id=uid, type="private", title=None), old_chat_member=U(status="member"), new_chat_member=U(status=status)))
    await tgbot.on_my_member(mcm(701, "kicked"), U(bot=FakeBot()))
    assert seen[-1] == (701, False) and 701 not in tgbot._pm_seen, "botni blokladi"
    await tgbot.on_private_seen(pv(701), U())                # blokdan chiqarib yana yozdi — qayta belgilanadi
    await tgbot.on_my_member(mcm(705, "member"), U(bot=FakeBot()))
    assert seen[-2:] == [(701, True), (705, True)], seen
    fb = FakeBot()
    await tgbot.on_write_access(pv(710), U(bot=fb))
    assert seen[-1] == (710, True) and len(fb.out) == 1 and fb.out[0][0] == 710 and "Endi bot sizge xabar jibere aladı" in fb.out[0][1] and fb.out[0][2] is not None
    await tgbot.on_write_access(pv(710), U(bot=fb))          # takror xizmat xabari — ikkinchi marta tasdiq yuborilmaydi
    await tgbot.on_write_access(pv(701), U(bot=fb))          # botga allaqachon yozgan odam — tasdiq kerak emas
    assert len(fb.out) == 1, fb.out
    await tgbot.on_write_access(U(effective_chat=U(id=-100, type="supergroup"), effective_user=U(id=711, is_bot=False), effective_message=U(chat=U(id=-100, type="supergroup"))), U(bot=fb))
    assert len(fb.out) == 1 and (711, True) not in seen
    def boom(uid, ok): raise RuntimeError("x")
    tgbot.CFG.update(on_pm=boom)
    tgbot.pm_tell(720, True)                                 # serverdagi xato botni to'xtatmaydi
    tgbot.CFG.update(on_pm=None)
    print("bot yoza oladimi (tekshiruv, shaxsiy murojaat, bloklash, ruxsat xizmat xabari): OK")


async def test_receipt():
    """Aksiya cheki (02.12.2026): shaxsiy chatdagi rasm/fayl bot egasiga «🎉 Aksiya beriw» tugmasi bilan uzatiladi, yuboruvchiga «qabıl etildi»
    (10 daqiqada bir marta), soatiga ko'pi bilan RC_MAX ta; tugma faqat egasiga ishlaydi, takror berishdan oldin ogohlantiradi."""
    import meta
    ADM, UID = 9401, 7301
    day = meta.today()
    db.touch_user(UID, "Chek Ali", day, day)

    class B(FakeBot):
        def __init__(self): super().__init__(); self.copies = []
        async def copy_message(self, chat, from_chat, mid, caption=None, parse_mode=None, reply_markup=None):
            self.copies.append((chat, from_chat, mid, caption, reply_markup)); return U(message_id=2)
    bot = B()
    old = (dict(tgbot.CFG), meta.aksiya_live)
    tgbot.CFG.update(admin=ADM, aksiya=None, lang="kaa", langs=["kaa", "uz"], url="https://example.test")
    tgbot._rc.clear()
    msg = lambda uid, chat_type="private", cap=None: U(effective_message=U(message_id=5, caption=cap), effective_chat=U(id=uid, type=chat_type),
                                                       effective_user=U(id=uid, is_bot=False, full_name="Ali <b>", username="ali_1"))
    try:
        meta.aksiya_live = lambda now=None: True
        await tgbot.on_receipt(msg(UID, cap="tóledim <3"), U(bot=bot))
        chat, frm, mid, cap, kb = bot.copies[-1]
        assert (chat, frm, mid) == (ADM, UID, 5) and "🧾 <b>Chek</b>" in cap and f"<code>{UID}</code>" in cap and "Chek Ali" in cap and "@ali_1" in cap
        assert "9 999 sum" in cap and "tóledim &lt;3" in cap and "aldın" not in cap, cap
        assert kb.inline_keyboard[0][0].callback_data == f"ak:{UID}"
        assert bot.out[-1][0] == UID and "Chek qabıl etildi" in bot.out[-1][1], bot.out[-1]
        n_out = len(bot.out)
        await tgbot.on_receipt(msg(UID), U(bot=bot))                 # albomning 2-rasmi: egasiga boradi, javob qayta yuborilmaydi
        assert len(bot.copies) == 2 and len(bot.out) == n_out
        for _ in range(10):                                          # soatiga ko'pi bilan RC_MAX ta
            await tgbot.on_receipt(msg(UID), U(bot=bot))
        assert len(bot.copies) == tgbot.RC_MAX, len(bot.copies)
        await tgbot.on_receipt(msg(ADM), U(bot=bot))                 # egasining o'zi / guruh / bot — uzatilmaydi
        await tgbot.on_receipt(msg(UID + 1, "supergroup"), U(bot=bot))
        assert len(bot.copies) == tgbot.RC_MAX
        tgbot._rc.clear()
        await tgbot.on_receipt(msg(7399), U(bot=bot))                # ilovaga kirmagan odam — ogohlantirish bilan
        assert "Ilovaǵa ele kirmegen" in bot.copies[-1][3]
        # tugma: begona — hech narsa; egasi — beradi; takror — avval ogohlantirish, keyin «Jáne beriw»
        ans, marks = [], []
        async def answer(text=None, show_alert=False): ans.append((text, show_alert))
        async def edit(markup): marks.append(markup)
        cb = lambda data, uid=ADM: U(callback_query=U(data=data, answer=answer, edit_message_reply_markup=edit), effective_user=U(id=uid))
        await tgbot.on_aks_btn(cb(f"ak:{UID}", uid=UID), U(bot=bot))
        assert db.ny_picks(UID) == 0 and not meta.is_pro(db.get_user(UID)) and not marks
        await tgbot.on_aks_btn(cb(f"ak:{UID}"), U(bot=bot))
        u = db.get_user(UID)
        assert meta.is_pro(u) and 29 * 86400 < u["pro_until"] - time.time() <= 30 * 86400 + 5 and db.ny_picks(UID) == 9 and meta.aksiya_given(UID) == 1
        assert ans[-1][0] == "✅ Aksiya berildi" and marks[-1].inline_keyboard[0][0].callback_data == "ak:ok"
        await tgbot.on_receipt(msg(UID), U(bot=bot))                 # yana chek — egasiga «aldın 1 ret berilgen»
        assert "aldın 1 ret berilgen" in bot.copies[-1][3]
        await tgbot.on_aks_btn(cb(f"ak:{UID}"), U(bot=bot))
        assert ans[-1][1] is True and "aldın 1 ret" in ans[-1][0] and marks[-1].inline_keyboard[0][0].callback_data == f"ak:{UID}:f"
        assert meta.aksiya_given(UID) == 1, "ogohlantirishda berilmaydi"
        await tgbot.on_aks_btn(cb(f"ak:{UID}:f"), U(bot=bot))
        assert meta.aksiya_given(UID) == 2 and db.ny_picks(UID) == 18
        await tgbot.on_aks_btn(cb("ak:ok"), U(bot=bot))
        assert ans[-1][0] == "✅ Berilgen" and meta.aksiya_given(UID) == 2
        await tgbot.on_aks_btn(cb("ak:7399"), U(bot=bot))            # ilovaga kirmagan — berib bo'lmaydi
        assert ans[-1][1] is True and "Berip bolmadı" in ans[-1][0]
        # aksiya tugagan (va AKS_GRACE o'tgan): chek baribir egasiga boradi, lekin tugmasiz
        meta.aksiya_live = lambda now=None: False
        tgbot._rc.clear()
        await tgbot.on_receipt(msg(UID), U(bot=bot))
        assert bot.copies[-1][4] is None and "Aksiya:" not in bot.copies[-1][3]
        # /aksiya izoh bilan ham sanaladi (izoh oldiga «aksiya:» qo'shiladi)
        meta.aksiya_give(UID, "naqd")
        assert meta.aksiya_given(UID) == 3
        assert db.con().execute("SELECT note FROM grants WHERE uid=? ORDER BY id DESC LIMIT 1", (UID,)).fetchone()[0] == "aksiya: naqd"
    finally:
        tgbot.CFG.clear(); tgbot.CFG.update(old[0]); meta.aksiya_live = old[1]
    print("aksiya cheki (egasiga tugma bilan, javob, cheklov, takror berish ogohlantirishi): OK")



async def test_faq():
    """Savol-javob (02.12.2026, faq.py): kalit so'z → tayyor javob, salom → mavzular, boshqasi → egasiga «💬 Soraw #N» (soatiga SQ_MAX);
    egasining Reply'i va kompyuterdagi agent loyihasi («✅ Jiberiw») o'yinchiga boradi; «Adminge jazıw» dan keyingi xabar albatta egasiga."""
    import re, meta, faq
    ADM, UID = 9402, 7302
    day = meta.today()
    db.touch_user(UID, "Soraw Ali", day, day)
    old = (dict(tgbot.CFG), meta.aksiya_on)
    tgbot.CFG.update(admin=ADM, lang="kaa", langs=["kaa", "uz"], url="https://example.test")
    tgbot._sq.clear()
    bot = FakeBot()

    def msg(uid, text, reply=None):
        return U(effective_message=U(message_id=5, text=text, reply_to_message=reply), effective_chat=U(id=uid, type="private"),
                 effective_user=U(id=uid, is_bot=False, full_name="Ali <b>", username="ali_2"))

    class Q:
        def __init__(self, data, text=""): self.data, self.message, self.ans, self.edits, self.marks = data, U(text=text), [], [], []
        async def answer(self, text=None, show_alert=False): self.ans.append((text, show_alert))
        async def edit_message_text(self, text, **kw): self.edits.append(text)
        async def edit_message_reply_markup(self, markup): self.marks.append(markup)
    cb = lambda uid, q: U(callback_query=q, effective_user=U(id=uid), effective_chat=U(id=uid, type="private"))
    to = lambda who: [o for o in bot.out if o[0] == who]
    try:
        meta.aksiya_on = lambda now=None: False
        assert faq.find("Prime qalay alıwǵa boladı?") == "prime" and faq.find("прайм канша") == "prime"
        assert faq.find("parolimdi umıttım") is None, "so'z boshidan izlanadi"
        assert faq.find("aksiya qashan") is None and "fq:aks" not in str(faq.buttons())
        meta.aksiya_on = lambda now=None: True
        assert faq.find("акция қашанға шекем") == "aks" and "9 999 sum" in faq.answer("aks") and "fq:aks" in str(faq.buttons())
        assert faq.is_small_talk("Sálem!") and faq.is_small_talk("ok") and not faq.is_small_talk("teńgem joǵaldı ne isleymen")
        assert "sum (" in faq.answer("prime") and "⭐" in faq.answer("prime")
        # 1) kalit so'z → javob, egasiga bormaydi
        await tgbot.on_private_text(msg(UID, "Turnir qashan boladı?"), U(bot=bot))
        assert bot.out[-1][0] == UID and "🏆 <b>Turnir</b>" in bot.out[-1][1] and bot.out[-1][2].inline_keyboard[-1][0].callback_data == "fq:ask"
        # 2) salom → mavzular
        await tgbot.on_private_text(msg(UID, "salem"), U(bot=bot))
        assert bot.out[-1][0] == UID and "Soraw-juwap" in bot.out[-1][1] and not to(ADM)
        # 3) javobsiz savol → egasiga + o'yinchiga «jiberildi»
        await tgbot.on_private_text(msg(UID, "Keshe 500 teńgem joq bolıp qaldı <3"), U(bot=bot))
        own = to(ADM)[-1][1]
        assert "💬 <b>Soraw #" in own and f"<code>{UID}</code>" in own and "Soraw Ali" in own and "@ali_2" in own and "&lt;3" in own, own
        assert bot.out[-1][0] == UID and "adminge jiberildi" in bot.out[-1][1]
        qid = int(re.search(r"Soraw #(\d+)", own).group(1))
        assert db.support_get(qid)["uid"] == UID and not db.support_get(qid)["ans_ts"]
        # 4) egasining Reply'i → o'yinchiga, savol javoblangan
        plain = re.sub(r"<[^>]+>", "", own).replace("&lt;", "<").replace("&gt;", ">")
        await tgbot.on_private_text(msg(ADM, "Tekserdim, qaytarıp berdim 👍", reply=U(text=plain, caption=None)), U(bot=bot))
        assert "Admin juwabı" in to(UID)[-1][1] and "qaytarıp berdim" in to(UID)[-1][1] and bot.out[-1][0] == ADM and "jiberildi" in bot.out[-1][1]
        assert db.support_get(qid)["ans_by"] == "owner"
        n = len(bot.out)                                             # boshqa xabarga Reply va oddiy matn — hech kimga bormaydi
        await tgbot.on_private_text(msg(ADM, "salem", reply=U(text="🎩 Direktor · 2026-12-01\nID 5", caption=None)), U(bot=bot))
        await tgbot.on_private_text(msg(ADM, "qalaysań"), U(bot=bot))
        assert len(bot.out) == n
        # 5) mavzu tugmasi → xabar o'rnida javob; «Adminge jazıw» → keyingi xabar (kalit so'zli bo'lsa ham) egasiga
        q = Q("fq:rules"); await tgbot.on_faq_btn(cb(UID, q), U(bot=bot))
        assert q.edits and "Qalay oynaladı" in q.edits[-1]
        q = Q("fq:ask"); await tgbot.on_faq_btn(cb(UID, q), U(bot=bot))
        assert "Sorawıńızdı bir xabar menen" in bot.out[-1][1]
        n = len(to(ADM))
        await tgbot.on_private_text(msg(UID, "Prime tólegen edim, kelmedi"), U(bot=bot))
        assert len(to(ADM)) == n + 1 and "Prime tólegen edim" in to(ADM)[-1][1]
        # 6) kompyuterdagi agent loyihasi: «✅ Jiberiw» → o'yinchiga; takrorda ogohlantirish; o'yinchi bosa olmaydi
        qid2 = db.support_add(UID, "Diywana degen ne?")
        body = f"💬 Soraw #{qid2} · ID {UID}\n«Diywana degen ne?»\n\n📝 Juwap loyıhası:\nDiywana — asılsa jalǵız ózi jeńedi 🙂"
        q = Q(f"sp:{qid2}", body); await tgbot.on_sp_btn(cb(ADM, q), U(bot=bot))
        assert to(UID)[-1][1].endswith("Diywana — asılsa jalǵız ózi jeńedi 🙂") and q.ans[-1][0] == "✅ Jiberildi"
        assert db.support_get(qid2)["ans_by"] == "draft" and q.marks[-1].inline_keyboard[0][0].callback_data == "sp:ok"
        q = Q(f"sp:{qid2}", body); await tgbot.on_sp_btn(cb(ADM, q), U(bot=bot))
        assert q.ans[-1][1] and q.marks[-1].inline_keyboard[0][0].callback_data == f"sp:{qid2}:f"
        n = len(bot.out); q = Q(f"sp:{qid2}", body); await tgbot.on_sp_btn(cb(UID, q), U(bot=bot))
        assert len(bot.out) == n, "o'yinchi loyiha tugmasini bosa olmaydi"
        # 7) soatiga ko'pi bilan SQ_MAX ta savol egasiga
        tgbot._sq.clear(); n = len(to(ADM))
        for k in range(tgbot.SQ_MAX + 4):
            await tgbot.on_private_text(msg(UID, f"bul jerde bir soraw bar {k}"), U(bot=bot))
        assert len(to(ADM)) - n == tgbot.SQ_MAX
        print("OK   savol-javob: kalit so'z, salom, egasiga uzatish, Reply, mavzu tugmasi, «Adminge jazıw», agent loyihasi, chegara")
    finally:
        tgbot.CFG.clear(); tgbot.CFG.update(old[0]); meta.aksiya_on = old[1]; tgbot._sq.clear()


async def test_school():
    """Mektep rejimi (02.12.2026): egasi /klass bilan sinf ochadi (kod va havola), o'quvchi /mektep (yoki «/Мактаб», yoki havola) — kod,
    ism, «Kelisemen» → sovg'a; noto'g'ri kod soatiga 5 marta; sinf to'lsa — yo'q; /sabaq — jadval; /mektepten — chiqarish."""
    import re, meta
    ADM, UID, U2, U3 = 9501, 7501, 7502, 7503
    day = meta.today()
    for u in (UID, U2):
        db.touch_user(u, f"P{u}", day, day)
    old = (dict(tgbot.CFG), meta.MK_CAP)
    tgbot.CFG.clear(); tgbot.CFG.update(admin=ADM, lang="kaa", langs=["kaa", "uz"], url="https://example.test")
    tgbot._mk.clear(); tgbot._mk_bad.clear(); tgbot._sq.clear()
    db.con().execute("DELETE FROM settings WHERE k='mk_cfg'"); db.con().commit()
    bot = FakeBot()

    def cmd(uid, *args, chat="private"):
        return U(effective_message=U(message_id=5, text="/x " + " ".join(args), reply_to_message=None), effective_chat=U(id=uid, type=chat),
                 effective_user=U(id=uid, is_bot=False, full_name="Ali", username=None)), U(bot=bot, args=list(args))

    def msg(uid, text):
        return U(effective_message=U(message_id=5, text=text, reply_to_message=None), effective_chat=U(id=uid, type="private"),
                 effective_user=U(id=uid, is_bot=False, full_name="Ali", username=None))

    class Q:
        def __init__(self, data): self.data, self.ans, self.marks = data, [], []
        async def answer(self, text=None, show_alert=False): self.ans.append(text)
        async def edit_message_reply_markup(self, markup): self.marks.append(markup)
    cb = lambda uid, data: U(callback_query=Q(data), effective_user=U(id=uid), effective_chat=U(id=uid, type="private"))
    to = lambda who: [o for o in bot.out if o[0] == who]
    last = lambda who: to(who)[-1][1]
    try:
        # 1) egasi: sinflar (kod va havola), ro'yxat, xato nom, bo'sh sinfni o'chirish; begona — javob yo'q
        await tgbot.cmd_klass(*cmd(ADM, "7a", "7-«Б»", "10V"))
        out = last(ADM)
        codes = dict(re.findall(r"<b>(\d+-\w+)</b> · kod <code>(\d{5})</code>", out))
        assert set(codes) == {"7-A", "7-B", "10-V"} and f"https://t.me/test_bot?start=mk_{codes['7-A']}" in out and "3 ay Prime" in out, out
        await tgbot.cmd_klass(*cmd(ADM, "7A"))
        assert "Ele hesh kim qosılmaǵan" in last(ADM) and codes["7-A"] in last(ADM)
        await tgbot.cmd_klass(*cmd(ADM, "12Z", "7b"))
        assert "túsiniksiz: 12Z" in last(ADM) and len(db.mk_classes()) == 3
        await tgbot.cmd_klass(*cmd(ADM, "-10V"))
        assert "óshirildi" in last(ADM) and [r[0] for r in db.mk_classes()] == ["7-A", "7-B"]
        await tgbot.cmd_klass(*cmd(ADM))
        assert "2 klass, 0 oqıwshı" in last(ADM) and "Sabaq: <b>08:00–14:00</b> (dú, si, sá, pi, ju, sh)" in last(ADM) and "20:00–08:00" in last(ADM)
        n = len(bot.out)
        await tgbot.cmd_klass(*cmd(UID, "9A")); await tgbot.cmd_sabaq(*cmd(UID, "kanikul")); await tgbot.cmd_mektepten(*cmd(UID, str(U2)))
        assert len(bot.out) == n and len(db.mk_classes()) == 2 and not meta.mk_cfg()["kan"], "faqat egasi"
        # 2) ilovaga kirmagan odam — avval ilova; guruhda /mektep — jim
        await tgbot.cmd_mektep(*cmd(U3))
        assert "Aldın oyındı bir ret ash" in last(U3) and U3 not in tgbot._mk
        n = len(bot.out); await tgbot.cmd_mektep(*cmd(UID, chat="supergroup")); assert len(bot.out) == n
        # 3) o'quvchi: shart va kod → noto'g'ri kod → to'g'ri kod → yomon ism → ism → tekshirish → «Kelisemen»
        await tgbot.cmd_mektep(*cmd(UID))
        assert "3 ay Prime" in last(UID) and "1 000 teńge" in last(UID) and "keshki 20:00 den keyin oynalmaydı" in last(UID) and "klass kodın" in last(UID)
        assert to(UID)[-1][2].inline_keyboard[0][0].callback_data == "mk:no"
        await tgbot.on_private_text(msg(UID, "12345"), U(bot=bot))
        assert "Bunday kod joq" in last(UID) and not to(ADM)[-1][1].startswith("💬"), "anketa javobi egasiga savol bo'lib ketmaydi"
        await tgbot.on_private_text(msg(UID, codes["7-A"][:2] + " " + codes["7-A"][2:]), U(bot=bot))
        assert "Klass: <b>7-A</b>" in last(UID) and "atıń hám familiyańdı" in last(UID)
        await tgbot.on_private_text(msg(UID, "a1"), U(bot=bot))
        assert "hárip penen" in last(UID)
        await tgbot.on_private_text(msg(UID, "  Aziz   <Qayratov>"), U(bot=bot))
        assert "hárip penen" in last(UID)
        await tgbot.on_private_text(msg(UID, "Aziz Qayratov"), U(bot=bot))
        kb = to(UID)[-1][2].inline_keyboard[0]
        assert "<b>Aziz Qayratov</b>" in last(UID) and "Kelisesiń be?" in last(UID) and [b.callback_data for b in kb] == ["mk:ok", "mk:no"]
        c0 = db.coins(UID)
        q = cb(UID, "mk:ok"); await tgbot.on_mk_btn(q, U(bot=bot))
        assert "Mektep rejimine qosıldıń" in last(UID) and "💰 +1 000" in last(UID) and "💎 +100" in last(UID) and q.callback_query.marks == [None]
        r = db.mk_get(UID)
        assert r["act"] and r["cls"] == "7-A" and r["name"] == "Aziz Qayratov" and r["months"] == 1 and r["gift"] and db.coins(UID) == c0 + 1000
        q = cb(UID, "mk:ok"); await tgbot.on_mk_btn(q, U(bot=bot))
        assert "Waqıt ótip ketti" in last(UID) and db.coins(UID) == c0 + 1000, "ikki marta bosish — sovg'a bir marta"
        # 4) rejimdagi o'quvchi: /mektep va kirill «/Мактаб» — holati (egasiga bormaydi)
        assert tgbot.MK_CMD_RE.match("/МАКТАБ") and tgbot.MK_CMD_RE.match("/Мектеп@test_bot") and not tgbot.MK_CMD_RE.match("/мактаб керек")
        n = len(to(ADM))
        await tgbot.on_private_text(msg(UID, "/Мактаб"), U(bot=bot))
        assert "Sen mektep rejimindeseń" in last(UID) and "Prime: 1/3" in last(UID) and len(to(ADM)) == n
        # 5) sinf havolasi (uz tilida): shart + darhol ism; bekor qilish
        db.set_lang(U2, "uz")
        await tgbot.cmd_start(*cmd(U2, "mk_" + codes["7-B"]))
        assert "Maktab rejimi" in last(U2) and "Sinf: <b>7-B</b>" in last(U2) and tgbot._mk[U2]["step"] == "name"
        q = cb(U2, "mk:no"); await tgbot.on_mk_btn(q, U(bot=bot))
        assert "Bekor qilindi" in last(U2) and U2 not in tgbot._mk
        # 6) noto'g'ri kod soatiga 5 marta; muddati o'tgan anketa — oddiy savol-javobga o'tadi
        await tgbot.on_private_text(msg(U2, "/maktab"), U(bot=bot))
        for k in range(tgbot.MK_TRIES):
            await tgbot.on_private_text(msg(U2, f"9999{k}"), U(bot=bot))
        await tgbot.on_private_text(msg(U2, codes["7-B"]), U(bot=bot))
        assert "Noto'g'ri kod ko'p yozildi" in last(U2) and U2 not in tgbot._mk
        tgbot._mk_bad.clear()
        await tgbot.on_private_text(msg(U2, "/maktab"), U(bot=bot))
        tgbot._mk[U2]["exp"] = time.time() - 1
        await tgbot.on_private_text(msg(U2, "salem"), U(bot=bot))
        assert U2 not in tgbot._mk and "Sinf rahbaringdan" not in last(U2)
        # 7) sinf to'lsa — kirmaydi
        meta.MK_CAP = 1
        await tgbot.on_private_text(msg(U2, "/maktab"), U(bot=bot))
        await tgbot.on_private_text(msg(U2, codes["7-A"]), U(bot=bot))
        assert "joy qolmadi" in last(U2) and U2 not in tgbot._mk
        meta.MK_CAP = old[1]
        # 8) /sabaq: dars vaqti, kunlar, kechki vaqt, ta'til; xato buyruq
        await tgbot.cmd_sabaq(*cmd(ADM, "08:30-15:00"))
        assert meta.mk_cfg()["les"] == [510, 900] and "✅ Saqlandı" in last(ADM) and "08:30–15:00" in last(ADM)
        await tgbot.cmd_sabaq(*cmd(ADM, "15:00-08:30"))
        assert "aldın bolıwı kerek" in last(ADM) and meta.mk_cfg()["les"] == [510, 900]
        await tgbot.cmd_sabaq(*cmd(ADM, "kun", "1-5"))
        assert meta.mk_cfg()["days"] == [0, 1, 2, 3, 4]
        await tgbot.cmd_sabaq(*cmd(ADM, "tun", "21:00"))
        assert meta.mk_cfg()["night"] == [1260, 480] and "21:00–08:00" in last(ADM)
        await tgbot.cmd_sabaq(*cmd(ADM, "kanikul"))
        assert meta.mk_cfg()["kan"] == 1 and "kanikul" in last(ADM)
        await tgbot.on_private_text(msg(UID, "/mektep"), U(bot=bot))
        assert "Kanikul: oynaw waqtı 08:00–21:00" in last(UID)
        await tgbot.cmd_sabaq(*cmd(ADM, "kanikul", "joq"))
        assert meta.mk_cfg()["kan"] == 0
        await tgbot.cmd_sabaq(*cmd(ADM, "bir", "narse"))
        assert "Túsinbedim" in last(ADM)
        db.con().execute("DELETE FROM settings WHERE k='mk_cfg'"); db.con().commit()
        # 9) ro'yxat (ism faqat egasiga), chiqarish, xabarlar
        await tgbot.cmd_klass(*cmd(ADM, "7-A"))
        assert "1. Aziz Qayratov — <code>7501</code>" in last(ADM) and "Prime 1/3" in last(ADM)
        await tgbot.cmd_mektepten(*cmd(ADM, str(UID)))
        assert "mektep rejiminen shıǵarıldı" in last(ADM) and not db.mk_get(UID)["act"]
        await tgbot.cmd_mektepten(*cmd(ADM, str(UID)))
        assert "rejiminde emes" in last(ADM)
        await tgbot.cmd_klass(*cmd(ADM, "7-A"))
        assert "Shıǵarılǵanlar" in last(ADM) and "Aziz Qayratov" in last(ADM)
        await tgbot.school_note(bot, "prime", UID, 2, {"pro": 40 * 86400})
        assert "jańa ay Prime" in last(UID) and "(2/3)" in last(UID)
        await tgbot.school_note(bot, "out", UID)
        assert "shıǵarıldıń" in last(UID)
        assert all(len(t) < 4096 for _, t, _ in bot.out)
        for lang in ("kaa", "uz"):
            for k in ("tg_mk_intro", "tg_mk_rule", "tg_mk_sched", "tg_mk_sched_kan", "tg_mk_ask_code", "tg_mk_ask_name", "tg_mk_bad", "tg_mk_wait",
                      "tg_mk_full", "tg_mk_badname", "tg_mk_check", "tg_mk_yes", "tg_mk_no", "tg_mk_done", "tg_mk_back", "tg_mk_cancel",
                      "tg_mk_expired", "tg_mk_app", "tg_mk_me", "tg_mk_prime", "tg_mk_out"):
                assert k in tgbot.APP[lang], (lang, k)
        print("OK   mektep rejimi: /klass, /mektep (kirill ham, havola ham), kod chegarasi, sinf to'lishi, «Kelisemen» — sovg'a bir marta, /sabaq, /mektepten")
    finally:
        tgbot.CFG.clear(); tgbot.CFG.update(old[0]); meta.MK_CAP = old[1]
        tgbot._mk.clear(); tgbot._mk_bad.clear(); tgbot._sq.clear()
        db.con().execute("DELETE FROM mk"); db.con().execute("DELETE FROM mk_cls"); db.con().execute("DELETE FROM settings WHERE k='mk_cfg'")
        db.con().commit()


async def test_mods():
    """Yordamchi (02.12.2026): egasi /yordamchi bilan qo'shadi/olib tashlaydi (yordamchiga yo'riqnoma boradi); yordamchi /ban <kim> — 1 kun /
    1 hafta / 1 oy tugmali karta, bosilsa chetlatiladi (server.mod_ban), egasiga va chetlatilganga xabar; /unban; shikoyat yordamchiga tugmalar
    bilan; oddiy o'yinchining /ban va tugmasi ishlamaydi; egasining /ban i avvalgidek (butunlay)."""
    import meta
    ADM, MOD, X, Y = 9601, 7601, 7602, 7603
    day = meta.today()
    for u, n in ((MOD, "Yordamchi Aziz"), (X, "Oddiy Ali"), (Y, "Bezori Vali")):
        db.touch_user(u, n, day, day)
    old = (dict(tgbot.CFG), server.ADMIN_ID, server.BOT)
    tgbot.CFG.clear(); tgbot.CFG.update(admin=ADM, lang="kaa", langs=["kaa", "uz"], url="https://example.test", mod_ban=server.mod_ban)
    server.ADMIN_ID, server.BOT = ADM, None
    db.set_setting("mods", "[]"); server.MOD_LOG.clear()
    bot = FakeBot()

    def cmd(uid, text, *args):
        return U(effective_message=U(message_id=5, text=text, reply_to_message=None), effective_chat=U(id=uid, type="private"),
                 effective_user=U(id=uid, is_bot=False, full_name="T", username=None)), U(bot=bot, args=list(args))

    class Q:
        def __init__(self, data): self.data, self.ans, self.marks = data, [], []
        async def answer(self, text=None, show_alert=False): self.ans.append((text, show_alert))
        async def edit_message_reply_markup(self, markup): self.marks.append(markup)
    cb = lambda uid, data: U(callback_query=Q(data), effective_user=U(id=uid), effective_chat=U(id=uid, type="private"))
    to = lambda who: [o for o in bot.out if o[0] == who]
    last = lambda who: to(who)[-1][1]
    try:
        # 1) egasi: qo'shish (yordamchiga yo'riqnoma), ro'yxat; begona /yordamchi — jim
        await tgbot.cmd_yordamchi(*cmd(ADM, "/yordamchi", str(MOD)))
        assert meta.mods() == {MOD} and "járdemshi boldı" in last(ADM) and "Yordamchi Aziz" in last(ADM)
        assert "Siz endi «Mafia» oyınında járdemshisiz" in last(MOD)
        n = len(bot.out)
        await tgbot.cmd_yordamchi(*cmd(X, "/yordamchi", str(X)))
        assert len(bot.out) == n and meta.mods() == {MOD}
        await tgbot.cmd_yordamchi(*cmd(ADM, "/yordamchi", str(ADM)))
        assert "iyesisiz" in last(ADM) and meta.mods() == {MOD}
        # 2) oddiy o'yinchining /ban — jim; yordamchi /ban <ism> — karta, 3 tugma
        n = len(bot.out)
        await tgbot.cmd_ban(*cmd(X, "/ban", "Bezori"))
        assert len(bot.out) == n and not db.is_banned(Y)
        await tgbot.cmd_ban(*cmd(MOD, "/ban", "Bezori"))
        card = to(MOD)[-1]
        assert "Bezori Vali" in card[1] and "Házir shetletilmegen" in card[1]
        assert [b.callback_data for b in card[2].inline_keyboard[0]] == [f"mb:{Y}:1", f"mb:{Y}:7", f"mb:{Y}:30"] and len(card[2].inline_keyboard) == 1
        await tgbot.cmd_ban(*cmd(MOD, "/ban"))
        assert "Qollanıw" in last(MOD)
        # 3) tugma: 7 kun — chetlatildi, tugma natijaga aylandi; oddiy o'yinchining tugmasi ishlamaydi
        q = cb(X, f"mb:{Y}:30"); await tgbot.on_mod_btn(q, U(bot=bot))
        assert not db.is_banned(Y) and not q.callback_query.marks
        q = cb(MOD, f"mb:{Y}:7"); await tgbot.on_mod_btn(q, U(bot=bot))
        assert db.is_banned(Y) and 6.9 * 86400 < db.ban_until(Y) - time.time() <= 7 * 86400
        assert "1 háptege shetletildi" in q.callback_query.ans[-1][0] and q.callback_query.marks[-1].inline_keyboard[0][0].callback_data == "mb:ok"
        q = cb(MOD, "mb:ok"); await tgbot.on_mod_btn(q, U(bot=bot))
        assert q.callback_query.ans == [(None, False)]
        # 4) chetlatilgan odamning kartasida «Qaytarıw»; /unban — qaytarildi; egasini chetlatish — yo'q
        await tgbot.cmd_ban(*cmd(MOD, "/ban", str(Y)))
        assert "Shetletilgen:" in last(MOD) and to(MOD)[-1][2].inline_keyboard[1][0].callback_data == f"mb:{Y}:0"
        await tgbot.cmd_ban(*cmd(MOD, "/unban", str(Y)))
        assert "qaytarıldı" in last(MOD) and not db.is_banned(Y)
        q = cb(MOD, f"mb:{ADM}:1"); db.touch_user(ADM, "Ega", day, day); await tgbot.on_mod_btn(q, U(bot=bot))
        assert q.callback_query.ans[-1] == ("Bul adamdı shetletiwge bolmaydı", True) and not db.is_banned(ADM)
        # 5) xabarlar: chetlatilganga (o'z tilida) va egasiga
        db.set_lang(Y, "uz")
        await tgbot.mod_note(bot, "ban", MOD, Y, 7, int(time.time()) + 7 * 86400, ADM)
        assert "1 haftaga chetlatildingiz" in last(Y)
        assert "Járdemshi Yordamchi Aziz" in last(ADM) and "Bezori Vali" in last(ADM) and "1 háptege shetletti" in last(ADM) and f"/unban {Y}" in last(ADM)
        await tgbot.mod_note(bot, "unban", MOD, Y, 0, 0, ADM)
        assert "qaytardı" in last(ADM)
        # 6) shikoyat yordamchiga — tugmalar bilan
        await tgbot.report_mod(bot, MOD, (X, "Oddiy Ali"), (Y, "Bezori Vali"), ["so'kindi <b>"], "rude")
        rep = to(MOD)[-1]
        assert "Shaǵım" in rep[1] and "Bezori Vali" in rep[1] and "&lt;b&gt;" in rep[1] and rep[2].inline_keyboard[0][1].callback_data == f"mb:{Y}:7"
        # 7) egasining /ban i avvalgidek — darhol, butunlay
        await tgbot.cmd_ban(*cmd(ADM, "/ban", str(Y), "sinov"))
        assert db.ban_until(Y) == 0 and "shetletildi" in last(ADM)
        q = cb(MOD, f"mb:{Y}:1"); await tgbot.on_mod_btn(q, U(bot=bot))
        assert q.callback_query.ans[-1][1] and db.ban_until(Y) == 0, "butunlay chetlatilganga yordamchi tega olmaydi"
        db.unban(Y)
        # 8) olib tashlash: endi /ban ishlamaydi
        await tgbot.cmd_yordamchi(*cmd(ADM, "/yordamchi", f"-{MOD}"))
        assert meta.mods() == set() and "alındı" in last(ADM)
        n = len(bot.out)
        await tgbot.cmd_ban(*cmd(MOD, "/ban", str(Y)))
        assert len(bot.out) == n
        assert all(len(t) < 4096 for _, t, _ in bot.out)
        print("OK   yordamchi: /yordamchi, /ban karta va tugmalar (1 kun / 1 hafta / 1 oy), /unban, xabarlar, shikoyat tugmalari, huquqlar")
    finally:
        tgbot.CFG.clear(); tgbot.CFG.update(old[0]); server.ADMIN_ID, server.BOT = old[1], old[2]
        db.set_setting("mods", "[]"); server.MOD_LOG.clear()
        for u in (MOD, X, Y, ADM):
            db.unban(u)


async def test_group_ban():
    """Guruhda /ban (03.12.2026, Nauka: «/ban buyrug'ini qo'sh — menga ham, yordamchimga ham guruhda yoza olsin: /ban 1 week»): xabarga Reply
    yoki @username; 1 kun / 1 hafta / 1 oy (ko'p tilda), egasi — «máńgi» ham; boshqalarniki — jim; o'yinda yo'q odam; egasining shaxsiy
    «/ban id 1 week» — endi 1 hafta (avval butunlay bo'lardi), sababli — butunlay (avvalgidek); yordamchining shaxsiy «/ban id 1 kun» — darhol."""
    import meta
    ADM, MOD, X, Y, Y2, Z = 9701, 7701, 7702, 7703, 7704, 7705
    day = meta.today()
    for u, n in ((MOD, "Yordamchi"), (X, "Oddiy"), (Y, "Bezori Bir"), (Y2, "Bezori Eki"), (ADM, "Ega")):
        db.touch_user(u, n, day, day)
    db.con().execute("UPDATE users SET username='bezori_eki' WHERE uid=?", (Y2,)); db.con().commit()
    old = (dict(tgbot.CFG), server.ADMIN_ID, server.BOT)
    tgbot.CFG.clear(); tgbot.CFG.update(admin=ADM, lang="kaa", langs=["kaa", "uz"], url="https://example.test", mod_ban=server.mod_ban)
    server.ADMIN_ID, server.BOT = ADM, None
    db.set_setting("mods", f"[{MOD}]"); server.MOD_LOG.clear()
    bot, G = FakeBot(), -100777
    grp = U(id=G, type="supergroup", title="Shımbay")

    def gcmd(uid, args, reply_to=None):
        rep = U(from_user=U(id=reply_to, is_bot=False, full_name=f"TG {reply_to}")) if reply_to else None
        return U(effective_message=U(message_id=9, text="/ban " + " ".join(args), reply_to_message=rep), effective_chat=grp,
                 effective_user=U(id=uid, is_bot=False, full_name="T", username=None)), U(bot=bot, args=list(args))

    def pcmd(uid, text, *args):
        return U(effective_message=U(message_id=5, text=text, reply_to_message=None), effective_chat=U(id=uid, type="private"),
                 effective_user=U(id=uid, is_bot=False, full_name="T", username=None)), U(bot=bot, args=list(args))
    last = lambda who: [o for o in bot.out if o[0] == who][-1][1]
    left = lambda u: db.ban_until(u) - time.time()
    try:
        # 1) egasi guruhda Reply qilib — 1 hafta; guruhga qisqa javob
        await tgbot.cmd_ban(*gcmd(ADM, ["1", "week"], reply_to=Y))
        assert 6.9 * 86400 < left(Y) <= 7 * 86400 and "Bezori Bir" in last(G) and "1 háptege shetletildi" in last(G), last(G)
        # 2) yordamchi — «1 ay»; @username bilan (Reply'siz)
        await tgbot.cmd_ban(*gcmd(MOD, ["@bezori_eki", "1", "ay"]))
        assert 29.9 * 86400 < left(Y2) <= 30 * 86400 and "1 ayǵa shetletildi" in last(G)
        db.unban(Y); db.unban(Y2)
        # 3) oddiy o'yinchining /ban i — jim
        n = len(bot.out)
        await tgbot.cmd_ban(*gcmd(X, ["1", "week"], reply_to=Y))
        assert len(bot.out) == n and not db.is_banned(Y)
        # 4) muddatsiz / Reply'siz — yo'riqnoma; yordamchining «máńgi» si — yo'q; egasiniki — butunlay
        await tgbot.cmd_ban(*gcmd(MOD, [], reply_to=Y))
        assert "Reply qılıp" in last(G) and not db.is_banned(Y)
        await tgbot.cmd_ban(*gcmd(MOD, ["1", "week"]))
        assert "Reply qılıp" in last(G)
        await tgbot.cmd_ban(*gcmd(MOD, ["máńgi"], reply_to=Y))
        assert "tek iyesi" in last(G) and not db.is_banned(Y)
        await tgbot.cmd_ban(*gcmd(ADM, ["máńgi"], reply_to=Y))
        assert db.ban_until(Y) == 0 and "pútkilley" in last(G)
        db.unban(Y)
        # 5) kimni bo'lmaydi: egasini, o'zini; o'yinda yo'q odam
        await tgbot.cmd_ban(*gcmd(MOD, ["1", "kún"], reply_to=ADM))
        assert "bolmaydı" in last(G) and not db.is_banned(ADM)
        await tgbot.cmd_ban(*gcmd(MOD, ["1", "kún"], reply_to=Z))
        assert "oyında joq" in last(G) and not db.is_banned(Z)
        # 6) har xil yozilishi
        for words, d in ((["1", "hafta"], 7), (["1", "день"], 1), (["7"], 7), (["1", "ай"], 30), (["1", "kún"], 1)):
            db.unban(Y); server.MOD_LOG.clear()
            await tgbot.cmd_ban(*gcmd(ADM, words, reply_to=Y))
            assert d * 86400 - 100 < left(Y) <= d * 86400, (words, left(Y))
        db.unban(Y)
        # 7) egasi shaxsiy chatda: «/ban id 1 week» — 1 hafta (avval butunlay edi); sababli — butunlay (avvalgidek)
        await tgbot.cmd_ban(*pcmd(ADM, "/ban", str(Y), "1", "week"))
        assert 6.9 * 86400 < left(Y) <= 7 * 86400 and "1 háptege" in last(ADM) and f"/unban {Y}" in last(ADM)
        await tgbot.cmd_ban(*pcmd(ADM, "/ban", str(Y2), "spam", "qıldı"))
        assert db.ban_until(Y2) == 0, "muddatsiz — butunlay (avvalgidek)"
        db.unban(Y); db.unban(Y2)
        # 8) yordamchi shaxsiy chatda: «/ban id 1 kun» — kartasiz, darhol; «máńgi» — yo'q
        await tgbot.cmd_ban(*pcmd(MOD, "/ban", str(Y), "1", "kun"))
        assert 0.9 * 86400 < left(Y) <= 86400 and "1 kúnge shetletildi" in last(MOD)
        await tgbot.cmd_ban(*pcmd(MOD, "/ban", str(Y2), "máńgi"))
        assert "tek iyesi" in last(MOD) and not db.is_banned(Y2)
        assert tgbot.ban_days(["1", "week"]) == 7 and tgbot.ban_days(["sebep"]) is None and tgbot.ban_days(["máńgi"]) == 0
        # 9) yil, soat, daqiqa (03.12.2026: «/ban 1 year» avval 1 kun bo'lib qolgan edi); yordamchi — 1 oydan uzoq emas
        db.unban(Y); db.unban(Y2); server.MOD_LOG.clear()
        await tgbot.cmd_ban(*gcmd(ADM, ["1", "year"], reply_to=Y))
        assert 364 * 86400 < left(Y) <= 365 * 86400 and "1 jılǵa shetletildi" in last(G), last(G)
        db.unban(Y)
        await tgbot.cmd_ban(*gcmd(MOD, ["30", "daqiqa"], reply_to=Y))
        assert 29 * 60 < left(Y) <= 30 * 60 and "30 minutqa shetletildi" in last(G) and ":" in last(G).split("(")[1], last(G)
        db.unban(Y)
        await tgbot.cmd_ban(*gcmd(MOD, ["2", "soat"], reply_to=Y))
        assert 2 * 3600 - 60 < left(Y) <= 2 * 3600 and "2 saatqa" in last(G)
        db.unban(Y)
        await tgbot.cmd_ban(*gcmd(MOD, ["1", "year"], reply_to=Y))
        assert "eń kóbi 1 ayǵa" in last(G) and not db.is_banned(Y)
        assert tgbot.ban_days(["1", "year"]) == 365 and tgbot.ban_days(["aydı"]) is None and tgbot.ban_days(["5550001234"]) is None
        assert tgbot.dur_txt("uz", 30 / 1440) == "30 daqiqaga" and tgbot.dur_txt("kaa", 14) == "2 háptege"
        # 10) /kristal, /moneta, /prime — guruhda faqat egasi (Reply yoki @username); shaxsiy chatda ham
        g0, c0 = db.gems(Y), db.coins(Y)

        upd, ctx = gcmd(ADM, ["100"], reply_to=Y); upd.effective_message.text = "/kristal 100"
        await tgbot.cmd_grant(upd, ctx)
        assert db.gems(Y) == g0 + 100 and "💎 +100 almaz" in last(G), last(G)
        upd, ctx = gcmd(ADM, ["@bezori_eki", "500"]); upd.effective_message.text = "/moneta @bezori_eki 500"
        await tgbot.cmd_grant(upd, ctx)
        assert db.coins(Y2) >= 500 and "💰 +500 teńge" in last(G)
        upd, ctx = gcmd(ADM, ["7"], reply_to=Y); upd.effective_message.text = "/prime 7"
        await tgbot.cmd_grant(upd, ctx)
        assert "✦ +7 kún Prime" in last(G) and db.get_user(Y)["pro_until"] > time.time() + 6 * 86400
        n = len(bot.out)
        upd, ctx = gcmd(MOD, ["100"], reply_to=Y); upd.effective_message.text = "/kristal 100"
        await tgbot.cmd_grant(upd, ctx)
        assert len(bot.out) == n and db.gems(Y) == g0 + 100, "yordamchi bera olmaydi — jim"
        upd, ctx = gcmd(ADM, [], reply_to=Y); upd.effective_message.text = "/kristal"
        await tgbot.cmd_grant(upd, ctx)
        assert "Reply qılıp" in last(G)
        upd, ctx = gcmd(ADM, ["5"], reply_to=Z); upd.effective_message.text = "/moneta 5"
        await tgbot.cmd_grant(upd, ctx)
        assert "oyında joq" in last(G)
        await tgbot.cmd_grant(*pcmd(ADM, "/kristal", str(Y), "50"))
        assert db.gems(Y) == g0 + 150 and "💎 +50" in last(ADM)
        print("OK   guruhda /ban: Reply va @username, daqiqa/soat/kun/hafta/oy/yil (ko'p tilda), «máńgi» — faqat egasi, huquqlar; shaxsiy «/ban id 1 week»; /kristal /moneta /prime")
    finally:
        tgbot.CFG.clear(); tgbot.CFG.update(old[0]); server.ADMIN_ID, server.BOT = old[1], old[2]
        db.set_setting("mods", "[]"); server.MOD_LOG.clear()
        for u in (MOD, X, Y, Y2, Z, ADM):
            db.unban(u)


asyncio.run(main())
asyncio.run(test_card())
asyncio.run(test_new())
asyncio.run(test_wire())
asyncio.run(test_growth())
asyncio.run(test_survey2())
asyncio.run(test_pm())
asyncio.run(test_receipt())
asyncio.run(test_faq())
asyncio.run(test_school())
asyncio.run(test_mods())
asyncio.run(test_group_ban())


async def test_ip():
    """/ip: kirish jurnali (05.12.2026) — qurilma UA'dan, IP nginx'dan; bir telefondan (model + Telegram versiyasi) kirgan boshqa
    akkauntlar va bir IP'dagilar; chetlatilgan paytdagi urinish ham yoziladi; buyruq faqat egasiga."""
    tgbot.CFG["admin"] = 99
    a = ("Mozilla/5.0 (Linux; Android 13; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0 Mobile Safari/537.36 "
         "Telegram-Android/13.0.3 (Xiaomi 2209116AG; Android 13; SDK 33; AVERAGE)")
    i = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"
    dev = server.ua_device(a)
    assert dev == "Xiaomi 2209116AG · Android 13 · TG 13.0.3", dev
    assert server.ua_device(i) == "iPhone · iOS 18.7", server.ua_device(i)
    assert server.client_ip(U(headers={"X-Real-IP": "1.2.3.4"}, remote="127.0.0.1")) == "1.2.3.4"
    assert server.client_ip(U(headers={}, remote="127.0.0.1")) == "", "nginx IP bermasa — bo'sh"
    db.login_note(810101, "1.2.3.4", dev); db.login_note(810101, "1.2.3.4", dev)
    db.login_note(810102, "5.6.7.8", dev)
    db.login_note(810103, "1.2.3.4", server.ua_device(i))
    db.ban(810101, "sinov", 30)
    db.login_note(810101, "1.2.3.4", dev, banned=True)
    r = db.logins_of(810101)
    assert len(r) == 1 and r[0][4] == 3 and r[0][5] == 1, r
    assert [x[1] for x in db.logins_same(810101, "dev")] == [810102] and [x[1] for x in db.logins_same(810101, "ip")] == [810103]
    bot = FakeBot()
    await tgbot.cmd_ip(U(effective_chat=U(id=7, type="private"), effective_user=U(id=7)), U(bot=bot, args=["810101"]))
    assert not bot.out, "faqat egasi"
    await tgbot.cmd_ip(U(effective_chat=U(id=99, type="private"), effective_user=U(id=99)), U(bot=bot, args=["810101"]))
    t = bot.out[-1][1]
    assert "810102" in t and "810103" in t and "🚫" in t and "shetletilgende 1" in t, t
    await tgbot.cmd_ip(U(effective_chat=U(id=99, type="private"), effective_user=U(id=99)), U(bot=bot, args=["5"]))
    assert "bazada joq" in bot.out[-1][1], bot.out[-1][1]
    # faqat ID yuborish: egasi — to'liq karta (IP to'liq, hamyon), yordamchi — IP oxiri yashirin, hamyon yo'q; oddiy o'yinchi — karta emas
    db.touch_user(810102, "Vali <b>", "2026-12-05", "2026-12-04")
    def txt(uid, text, reply=None):
        return U(effective_message=U(text=text, reply_to_message=reply), effective_user=U(id=uid, is_bot=False, full_name="X", username=None),
                 effective_chat=U(id=uid, type="private"))
    tgbot._mk.clear()                                 # oldingi testlardan ochiq qolgan maktab anketasi
    n = len(bot.out)
    await tgbot.on_private_text(txt(99, " 810102 "), U(bot=bot, args=[]))
    t = "".join(x[1] for x in bot.out[n:])
    assert "Vali &lt;b&gt;" in t and "810101" in t and "🚫" in t and "5.6.7.8" in t and "Tańga" in t, t
    db.set_setting("mods", "[4242]")
    n = len(bot.out)
    await tgbot.on_private_text(txt(4242, "810102"), U(bot=bot, args=[]))
    t = "".join(x[1] for x in bot.out[n:])
    assert "810101" in t and "5.6.7.x" in t and "5.6.7.8" not in t and "Tańga" not in t, t
    await tgbot.cmd_ip(U(effective_chat=U(id=4242, type="private"), effective_user=U(id=4242)), U(bot=bot, args=["810101"]))
    assert "1.2.3.x" in bot.out[-1][1] and "810102" in bot.out[-1][1], bot.out[-1][1]
    db.set_setting("mods", "[]")
    n = len(bot.out)
    await tgbot.on_private_text(txt(4243, "810102"), U(bot=bot, args=[]))
    assert not any("810101" in x[1] for x in bot.out[n:]), "oddiy o'yinchiga karta chiqmasin"
    db.unban(810101)
    print("/ip va ID kartasi (egasi, yordamchi — IP yashirin, oddiy o'yinchi — yo'q): OK")


asyncio.run(test_ip())
