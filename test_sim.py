"""Soxta Telegram bilan to'liq o'yinlarni simulyatsiya qiladi: python test_sim.py [o'yinlar_soni]"""
import os, re, sys, random, asyncio, types, tempfile, collections
os.environ.update(REG_TIME="45", NIGHT_TIME="2", DAY_TIME="0", VOTE_TIME="2", CONFIRM_TIME="1",
                  DB_PATH=os.path.join(tempfile.mkdtemp(), "t.db"))
import bot as B
import texts

# --- matnlar to'liqligi
for lang in texts.T:
    miss = set(texts.T["uz"]) - set(texts.T[lang])
    assert not miss, (lang, miss)
    assert set(texts.ROLES[lang]) == set(B.ROLE_ORDER), lang
B.EDIT_EVERY = 0.1


class Msg:
    _id = 0
    def __init__(self, chat, text, kb):
        Msg._id += 1
        self.message_id, self.chat, self.text, self.kb = Msg._id, chat, text, kb


class FakeBot:
    username = "test_mafia_bot"
    def __init__(self, unreachable=()):
        self.log, self.open_kb, self.unreachable = [], {}, set(unreachable)
    async def send_message(self, chat, text, reply_markup=None, **kw):
        if chat in self.unreachable:
            raise B.TelegramError("Forbidden: bot can't initiate conversation")
        m = Msg(chat, text, reply_markup)
        self.log.append((chat, text))
        for k in MARK:
            if any(max(re.split(r"\{[^}]*\}", texts.T[l][k]), key=len)[:30] in text for l in texts.T):
                seen[k] += 1
        if reply_markup and any(b.callback_data for r in reply_markup.inline_keyboard for b in r):
            self.open_kb[chat] = m
        return m
    async def edit_message_text(self, text, chat_id, message_id, reply_markup=None, **kw):
        cur = self.open_kb.get(chat_id)
        if cur and cur.message_id == message_id:
            if reply_markup is None:
                del self.open_kb[chat_id]
            else:
                cur.kb = reply_markup
    async def pin_chat_message(self, *a, **k): pass
    async def unpin_chat_message(self, *a, **k): pass
    async def get_chat_member(self, chat, uid): return types.SimpleNamespace(status="administrator")


class Q:
    def __init__(self, bot, uid, data, chat, ctype="private"):
        self.from_user, self.data, self.bot, self.chat = types.SimpleNamespace(id=uid), data, bot, chat
        self.message = types.SimpleNamespace(chat=types.SimpleNamespace(id=chat, type=ctype))
        self.answers = []
    async def answer(self, text=None, **k): self.answers.append(text)
    async def edit_message_text(self, text, **k):
        self.bot.open_kb.pop(self.chat, None)


def U(**kw): return types.SimpleNamespace(**kw)
def grp(gid): return U(id=gid, type="supergroup", title="Test guruh")
def usr(uid): return U(id=uid, full_name=f"O'yinchi{uid}", username=None)

stats = collections.Counter()
seen = collections.Counter()
MARK = ["promoted", "blocked_dm", "com_blocked", "res_maniac", "res_mafia", "saved_dm", "spared", "hanged",
        "no_hang", "mate_target", "fl_block", "fl_mkill", "killed_dm", "next_dm", "reg_extended",
        "guarded", "lucky_saved", "shield_saved", "visit_res", "spy_res", "sergeant_copy", "promoted_com",
        "docs_used_dm", "hunter_shot", "immunity_used", "win_jester", "double_on", "active_used", "reward"]


async def play(seed):
    random.seed(seed)
    bot = FakeBot(unreachable={999})
    ctx = U(bot=bot, args=[])
    gid = -100500 - seed
    lang = random.choice(list(texts.T))
    B.db.set_lang(gid, lang)
    n = random.randint(4, 20)
    for uid in range(1, n + 1):                      # do'kon buyumlari (tasodifiy)
        for it in B.ITEMS:
            if random.random() < 0.15:
                B.db.add_coins(uid, B.ITEMS[it][1])
                assert B.db.buy(uid, it, B.ITEMS[it][1], B.MAX_ITEM) in ("ok", "max")
    # /keyingi: 1 ta yetib boradi, 999 — botni start qilmagan
    for uid in (1, 999):
        await B.cmd_next(U(effective_chat=grp(gid), effective_user=usr(uid)), ctx)
    await B.cmd_new(U(effective_chat=grp(gid)), ctx)
    assert any(c == 1 and "🔔" in t for c, t in bot.log), "keyingi xabari kelmadi"
    g = B.games[gid]
    assert g.lang == lang
    for uid in range(1, n + 1):
        ctx.args = [f"g{gid}"]
        await B.cmd_start(U(effective_chat=U(id=uid, type="private"), effective_user=usr(uid)), ctx)
    assert len(g.players) == n
    left0 = g.deadline - asyncio.get_running_loop().time()
    await B.cmd_extend(U(effective_chat=grp(gid), effective_user=usr(1)), ctx)
    assert g.deadline - asyncio.get_running_loop().time() > left0 + 25, "uzaytir ishlamadi"
    await asyncio.sleep(0.05)
    await B.cmd_go(U(effective_chat=grp(gid), effective_user=usr(1)), ctx)

    async def actor():
        while gid in B.games:
            for chat, m in list(bot.open_kb.items()):
                btns = [b for r in m.kb.inline_keyboard for b in r]
                kind = btns[0].callback_data[0]
                if chat == gid and kind in "vc":
                    for p in g.alive():
                        b = random.choice(btns)
                        h = B.on_vote if kind == "v" else B.on_confirm
                        if (kind == "v" and p.uid not in g.votes) or (kind == "c" and p.uid not in g.confirm):
                            await h(U(callback_query=Q(bot, p.uid, b.callback_data, chat, "supergroup")), ctx)
                elif chat > 0 and kind == "h":
                    b = random.choice(btns)
                    await B.on_hunter(U(callback_query=Q(bot, chat, b.callback_data, chat)), ctx)
                elif chat > 0 and kind == "n" and random.random() < 0.9:
                    b = random.choice(btns)
                    await B.on_night(U(callback_query=Q(bot, chat, b.callback_data, chat)), ctx)
            await asyncio.sleep(0.03)

    a = asyncio.create_task(actor())
    await asyncio.wait_for(g.task, timeout=300)
    a.cancel()
    final = [t for c, t in bot.log if c == gid][-1]
    w = B.winner(g)
    assert gid not in B.games and not any(v == gid for v in B.user_game.values()), "tozalanmadi"
    ends = [texts.T[lang][k] for k in ("win_civ", "win_mafia", "win_maniac", "win_jester", "draw", "idle_stop")]
    assert any(e.split("</b>")[0] in final for e in ends), final
    stats[w or "idle"] += 1
    roles = collections.Counter(p.role for p in g.players.values())
    print(f"seed={seed:2} {lang:3} n={n:2} kun={g.day} g'olib={w or 'faolsiz'} rollar={dict(roles)}")
    return gid


async def main():
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    gids = [await play(s) for s in range(N)]
    # statistika va reyting
    bot = FakeBot()
    ctx = U(bot=bot, args=[])
    await B.cmd_stat(U(effective_chat=U(id=1, type="private"), effective_user=usr(1)), ctx)
    await B.cmd_top(U(effective_chat=grp(gids[0])), ctx)
    await B.cmd_rules(U(effective_chat=grp(gids[0])), ctx)
    for c, t in bot.log:
        print("---\n" + t[:400])
    # do'kon / balans / bonus / pul berish
    bot = FakeBot()
    ctx = U(bot=bot, args=[])
    uid = 4242
    pv = U(id=uid, type="private")
    await B.cmd_bonus(U(effective_chat=pv, effective_user=usr(uid)), ctx)
    await B.cmd_bonus(U(effective_chat=pv, effective_user=usr(uid)), ctx)
    assert B.db.coins(uid) == B.PAY_BONUS
    await B.cmd_shop(U(effective_chat=pv, effective_user=usr(uid)), ctx)
    q = Q(bot, uid, "b:docs", uid); await B.on_buy(U(callback_query=q), ctx)   # 100 > 50 → poor
    assert B.db.coins(uid) == 50 and not B.db.has_item(uid, "docs"), q.answers
    pd = B.ITEMS["docs"][1]
    B.db.add_coins(uid, pd * B.MAX_ITEM + 1000)
    for _ in range(6):
        q = Q(bot, uid, "b:docs", uid); await B.on_buy(U(callback_query=q), ctx)
    assert B.db.items_of(uid)["docs"] == B.MAX_ITEM and B.db.coins(uid) == 1050, B.db.coins(uid)
    print("oxirgi javob:", q.answers)
    await B.cmd_balance(U(effective_chat=pv, effective_user=usr(uid)), ctx)
    g1 = grp(-5)
    rep = U(reply_to_message=U(from_user=U(id=77, full_name="Oluvchi", is_bot=False)))
    ctx.args = ["30"]
    await B.cmd_give(U(effective_chat=g1, effective_user=usr(uid), effective_message=rep), ctx)
    assert B.db.coins(77) == 30
    ctx.args = ["999999"]
    await B.cmd_give(U(effective_chat=g1, effective_user=usr(uid), effective_message=rep), ctx)
    assert B.db.coins(77) == 30
    await B.cmd_shop(U(effective_chat=g1, effective_user=usr(uid)), ctx)
    for c, t in bot.log:
        print("---\n" + t[:500])
    # til almashtirish
    q = Q(bot, 1, "l:kaa", -1, "supergroup")
    await B.on_lang(U(callback_query=q), ctx)
    assert B.db.get_lang(-1, "uz") == "kaa"
    print("\nNatijalar:", dict(stats))
    print("Hodisalar:", dict(seen))
    assert all(seen[k] for k in MARK), [k for k in MARK if not seen[k]]
    print("HAMMASI OK")

asyncio.run(main())
