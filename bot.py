"""Mafia — Telegram guruhlar uchun o'yin boti (python-telegram-bot 22)."""
import os, html, random, asyncio, logging, collections, datetime
from dataclasses import dataclass, field

from telegram import Update, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler,
                          MessageHandler, ContextTypes, filters)

import db
from texts import T, ROLES as RTXT, ICONS, LANG_NAMES, ITEMS, ITEM_TXT

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("mafia")

E = os.environ.get
REG_TIME = int(E("REG_TIME", 120))        # ro'yxatdan o'tish (s)
NIGHT_TIME = int(E("NIGHT_TIME", 60))
DAY_TIME = int(E("DAY_TIME", 90))
VOTE_TIME = int(E("VOTE_TIME", 45))
CONFIRM_TIME = int(E("CONFIRM_TIME", 25))
MIN_PLAYERS = int(E("MIN_PLAYERS", 4))
MAX_PLAYERS = int(E("MAX_PLAYERS", 20))
DEFAULT_LANG = E("DEFAULT_LANG", "uz")
EXTEND = 30                               # /uzaytir qo'shadigan vaqt
MAX_REG_LEFT = 300                        # ro'yxat oxirigacha ko'pi bilan shuncha soniya
MAX_IDLE = 2                              # shuncha faolsiz davradan keyin o'yin to'xtaydi
EDIT_EVERY = 1.5                          # ovoz xabarini yangilash oralig'i (flood bo'lmasin)
HUNTER_TIME = int(E("HUNTER_TIME", 25))
PAY_PLAY, PAY_WIN, PAY_ALIVE, PAY_BONUS = 10, 30, 10, 50
MAX_ITEM = 5                              # bir buyumdan ko'pi bilan

DON, MAFIA, LAWYER, SPY = "don", "mafia", "lawyer", "spy"
DOC, COM, SERGEANT, LOVER, GUARD, BUM, HUNTER, LUCKY, JUDGE, CIV = (
    "doc", "com", "sergeant", "lover", "guard", "bum", "hunter", "lucky", "judge", "civ")
MANIAC, JESTER = "maniac", "jester"
ROLE_ORDER = [DON, MAFIA, LAWYER, SPY, DOC, COM, SERGEANT, LOVER, GUARD, BUM, HUNTER, LUCKY, JUDGE, CIV, MANIAC, JESTER]
EVIL = {DON, MAFIA, LAWYER, SPY}
KILLERS = {DON, MAFIA}
GOOD = {DOC, COM, SERGEANT, LOVER, GUARD, BUM, HUNTER, LUCKY, JUDGE, CIV}
ACTION = {DON: "kill", MAFIA: "kill", LAWYER: "protect", SPY: "spy", DOC: "heal", COM: "check",
          LOVER: "block", GUARD: "guard", BUM: "visit", MANIAC: "mkill"}
# ixtiyoriy rollar: (rol, kamida shuncha o'yinchi bo'lsa)
OPTIONAL = [(LOVER, 5), (GUARD, 6), (LUCKY, 6), (MANIAC, 7), (HUNTER, 7), (JESTER, 8),
            (BUM, 9), (SERGEANT, 10), (JUDGE, 10)]


def tr(lang, key, **kw):
    s = T.get(lang, T["uz"]).get(key) or T["uz"][key]
    return s.format(**kw) if kw else s


def rname(lang, role):
    return f"{ICONS[role]} {RTXT[lang][role][0]}"


@dataclass
class Player:
    uid: int
    name: str
    role: str = CIV
    alive: bool = True

    @property
    def link(self):
        return f'<a href="tg://user?id={self.uid}">{html.escape(self.name)}</a>'


@dataclass
class Game:
    chat_id: int
    title: str
    lang: str = DEFAULT_LANG
    players: dict = field(default_factory=dict)        # uid -> Player
    phase: str = "reg"                                 # reg | night | day | vote | confirm | over
    day: int = 0
    event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    reg_msg: int | None = None
    deadline: float = 0.0
    reminded: bool = False
    start_now: bool = False
    # tun
    pending: set = field(default_factory=set)
    acts: dict = field(default_factory=dict)           # uid -> nishon uid
    night_msgs: dict = field(default_factory=dict)     # uid -> message_id
    flavored: set = field(default_factory=set)
    last_heal: int | None = None
    doc_self_used: bool = False
    last_block: int | None = None
    no_vote: int | None = None                         # Ma'shuqa mehmoni — bugun ovoz bermaydi
    last_words: set = field(default_factory=set)
    # kun
    votes: dict = field(default_factory=dict)          # uid -> nishon (0 = hech kim)
    vote_msg: int | None = None
    accused: int | None = None
    confirm: dict = field(default_factory=dict)        # uid -> True/False
    confirm_msg: int | None = None
    dirty: bool = False
    idle: int = 0
    doubles: set = field(default_factory=set)          # «Ikki ovoz» kartochkasi faol
    jester_won: int | None = None
    hunter: int | None = None                          # hozir o'q otayotgan ovchi
    hunter_shot: int | None = None
    hunter_ev: asyncio.Event = field(default_factory=asyncio.Event)

    def weight(self, uid):
        p = self.players[uid]
        return 1 + (p.role == JUDGE) + (uid in self.doubles)

    def t(self, key, **kw):
        return tr(self.lang, key, **kw)

    def alive(self, roles=None):
        return [p for p in self.players.values() if p.alive and (roles is None or p.role in roles)]

    def first(self, role):
        return next((p for p in self.players.values() if p.alive and p.role == role), None)

    def voters(self):
        return [p for p in self.alive() if p.uid != self.no_vote]


games: dict[int, Game] = {}
user_game: dict[int, int] = {}


# ---------------------------------------------------------------- yordamchilar
async def send(bot, chat_id, text, **kw):
    try:
        return await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML,
                                      disable_web_page_preview=True, **kw)
    except TelegramError as e:
        log.warning("send %s: %s", chat_id, e)


async def edit(bot, chat_id, msg_id, text, **kw):
    if not msg_id:
        return
    try:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=msg_id,
                                    parse_mode=ParseMode.HTML, disable_web_page_preview=True, **kw)
    except TelegramError as e:
        if "not modified" not in str(e):
            log.warning("edit %s/%s: %s", chat_id, msg_id, e)


async def wait(g: Game, seconds: float):
    """seconds kutadi yoki g.event o'rnatilsa erta tugaydi (event faza boshida tozalanadi)."""
    try:
        await asyncio.wait_for(g.event.wait(), timeout=max(0.0, seconds))
    except asyncio.TimeoutError:
        pass


def plural_top(counter):
    if not counter:
        return [], 0
    top = max(counter.values())
    return [k for k, v in counter.items() if v == top], top


def user_lang(uid):
    gid = user_game.get(uid)
    if gid in games:
        return games[gid].lang
    return db.get_lang(uid, DEFAULT_LANG)


def chat_lang(chat):
    if chat.id in games:
        return games[chat.id].lang
    return db.get_lang(chat.id, DEFAULT_LANG)


def deal_roles(g: Game):
    ps = list(g.players.values())
    random.shuffle(ps)
    n = len(ps)
    k = max(1, n // 4)                           # qotil mafialar: 4-7 → 1, 8-11 → 2, 12-15 → 3 ...
    roles = ([DON] + [MAFIA] * (k - 1)) if k > 1 else [MAFIA]
    if n >= 9:
        roles.append(LAWYER)
    if n >= 12:
        roles.append(SPY)
    roles += [DOC, COM]
    civ_keep = max(1, n // 5)                    # kamida shuncha oddiy tinch aholi qolsin
    pool = [r for r, m in OPTIONAL if n >= m]
    random.shuffle(pool)
    roles += pool[:max(0, n - len(roles) - civ_keep)]
    roles += [CIV] * (n - len(roles))
    for p, r in zip(ps, roles):
        p.role = r


async def apply_cards(bot, g: Game):
    """Do'kon kartochkalari: «Faol rol» (tinch aholi → maxsus rol) va «Ikki ovoz»."""
    for p in list(g.players.values()):
        if p.role == CIV and db.has_item(p.uid, "active"):
            others = [q for q in g.players.values() if q.role != CIV and q is not p
                      and not db.has_item(q.uid, "active")]
            if others and db.use_item(p.uid, "active"):
                q = random.choice(others)
                p.role, q.role = q.role, p.role
                await send(bot, p.uid, g.t("active_used"))
        if db.use_item(p.uid, "double"):
            g.doubles.add(p.uid)
            await send(bot, p.uid, g.t("double_on"))


def players_list(g: Game, reveal=False):
    lines = []
    for i, p in enumerate(g.players.values(), 1):
        if reveal:
            lines.append(f"{i}. {p.link} — {rname(g.lang, p.role)}{'' if p.alive else ' ☠️'}")
        elif p.alive:
            lines.append(f"{i}. {p.link}")
    return "\n".join(lines)


def roles_summary(g: Game):
    c = collections.Counter(p.role for p in g.players.values())
    return g.t("city") + ": " + ", ".join(f"{rname(g.lang, r)} ×{c[r]}" for r in ROLE_ORDER if c[r])


TEAM = {"civ": GOOD, "mafia": EVIL, "maniac": {MANIAC}, "jester": {JESTER}, "draw": set()}


def winner(g: Game):
    if g.jester_won:
        return "jester"
    alive = g.alive()
    evil = [p for p in alive if p.role in EVIL]
    maniac = [p for p in alive if p.role == MANIAC]
    if not alive:
        return "draw"
    if maniac and len(alive) <= 2:
        return "maniac"
    if not evil and not maniac:
        return "civ"
    if not maniac and len(evil) >= len(alive) - len(evil):
        return "mafia"
    return None


def cleanup(g: Game):
    g.phase = "over"
    if games.get(g.chat_id) is g:
        games.pop(g.chat_id, None)
    for uid in g.players:
        if user_game.get(uid) == g.chat_id:
            user_game.pop(uid, None)


# ---------------------------------------------------------------- ro'yxat
def reg_text(g: Game, left=None):
    t = (f"{g.t('reg_title')}\n\n{g.t('reg_body', min=MIN_PLAYERS)}\n\n"
         f"{g.t('reg_players', n=len(g.players))}\n" + (players_list(g) or g.t("reg_none")))
    if left:
        t += "\n\n" + g.t("reg_left", s=int(left))
    return t


def join_kb(g: Game, username):
    return Kb([[Btn(g.t("join_btn"), url=f"https://t.me/{username}?start=g{g.chat_id}")]])


async def refresh_reg(bot, g: Game):
    left = g.deadline - asyncio.get_running_loop().time()
    await edit(bot, g.chat_id, g.reg_msg, reg_text(g, left), reply_markup=join_kb(g, bot.username))


async def registration(bot, g: Game):
    loop = asyncio.get_running_loop()
    g.deadline = loop.time() + REG_TIME
    g.reminded = REG_TIME <= 40
    while not g.start_now:
        left = g.deadline - loop.time()
        if left <= 0.05:
            break
        g.event.clear()
        await wait(g, left - 30 if (not g.reminded and left > 31) else left)
        left = g.deadline - loop.time()
        if not g.start_now and not g.reminded and 0.5 < left <= 31:
            g.reminded = True
            await send(bot, g.chat_id, g.t("reg_30", n=len(g.players)), reply_to_message_id=g.reg_msg)


async def game_loop(bot, g: Game):
    try:
        await registration(bot, g)
        if len(g.players) < MIN_PLAYERS:
            await edit(bot, g.chat_id, g.reg_msg, reg_text(g))
            await send(bot, g.chat_id, g.t("reg_not_enough", n=len(g.players), min=MIN_PLAYERS))
            return
        g.phase = "night"                        # endi hech kim qo'shila olmaydi
        await edit(bot, g.chat_id, g.reg_msg, reg_text(g) + "\n\n" + g.t("reg_closed"))
        try:
            await bot.unpin_chat_message(g.chat_id, g.reg_msg)
        except TelegramError:
            pass
        deal_roles(g)
        await apply_cards(bot, g)
        await announce_roles(bot, g)
        await send(bot, g.chat_id, g.t("started", n=len(g.players)) + "\n\n" + roles_summary(g))
        while True:
            acted = await night(bot, g)
            if await check_end(bot, g):
                return
            voted = await day(bot, g)
            if await check_end(bot, g):
                return
            g.idle = 0 if (acted or voted) else g.idle + 1
            if g.idle >= MAX_IDLE:
                await send(bot, g.chat_id, g.t("idle_stop") + "\n\n" + players_list(g, True))
                return
    except asyncio.CancelledError:
        await send(bot, g.chat_id, g.t("cancelled"))
        raise
    except Exception:
        log.exception("game %s", g.chat_id)
        await send(bot, g.chat_id, g.t("error"))
    finally:
        cleanup(g)


async def announce_roles(bot, g: Game):
    evil = g.alive(EVIL)
    for p in g.players.values():
        name, desc = RTXT[g.lang][p.role]
        t = g.t("your_role", icon=ICONS[p.role], name=name, desc=desc, title=html.escape(g.title))
        if p.role in EVIL and len(evil) > 1:
            t += "\n\n" + g.t("mates") + "\n" + "\n".join(f"• {q.link} — {rname(g.lang, q.role)}" for q in evil if q is not p)
            t += "\n\n" + g.t("mate_chat")
        await send(bot, p.uid, t)


# ---------------------------------------------------------------- tun
def targets_for(g: Game, p: Player, act: str):
    alive = g.alive()
    if act in ("kill", "spy"):
        return [x for x in alive if x.role not in EVIL]
    if act == "protect":
        return [x for x in alive if x.role in EVIL]
    if act == "heal":
        return [x for x in alive if x.uid != g.last_heal and not (x.uid == p.uid and g.doc_self_used)]
    if act == "block":
        return [x for x in alive if x.uid not in (p.uid, g.last_block)]
    return [x for x in alive if x.uid != p.uid]          # check, mkill


async def night(bot, g: Game):
    g.phase = "night"
    g.day += 1
    g.acts, g.pending, g.night_msgs, g.flavored = {}, set(), {}, set()
    g.no_vote = None
    g.event.clear()
    if not g.alive(KILLERS):                              # mafia qolmasa advokat/josus mafiaga aylanadi
        heir = g.first(LAWYER) or g.first(SPY)
        if heir:
            heir.role = MAFIA
            await send(bot, heir.uid, g.t("promoted"))
    if not g.first(COM) and g.first(SERGEANT):            # komissar o'lsa serjant o'rniga o'tadi
        s = g.first(SERGEANT)
        s.role = COM
        await send(bot, s.uid, g.t("promoted_com"))
    await send(bot, g.chat_id, g.t("night", d=g.day, t=NIGHT_TIME))
    for p in g.alive():
        act = ACTION.get(p.role)
        if not act:
            await send(bot, p.uid, g.t("sleeping", d=g.day))
            continue
        targets = targets_for(g, p, act)
        kb = Kb([[Btn(x.name, callback_data=f"n:{g.chat_id}:{x.uid}")] for x in targets]
                + [[Btn(g.t("skip_btn"), callback_data=f"n:{g.chat_id}:0")]])
        g.pending.add(p.uid)                              # xabar ketguncha bosilsa ham qabul qilinsin
        m = await send(bot, p.uid, g.t("q_" + act), reply_markup=kb)
        if m:
            g.night_msgs[p.uid] = m.message_id
        else:
            g.pending.discard(p.uid)
    if g.pending:
        await wait(g, NIGHT_TIME)
    for uid in list(g.pending):
        await edit(bot, uid, g.night_msgs.get(uid), g.t("time_up"))
    g.pending = set()
    acted = bool(g.acts)
    await resolve_night(bot, g)
    g.phase = "day"
    return acted


async def resolve_night(bot, g: Game):
    first = {r: g.first(r) for r in ROLE_ORDER}            # tun boshidagi tiriklar (o'limlardan oldin)
    lover, doc, com, don = first[LOVER], first[DOC], first[COM], first[DON]
    guard, bum, spy, lawyer, maniac = first[GUARD], first[BUM], first[SPY], first[LAWYER], first[MANIAC]

    blocked = g.acts.get(lover.uid) if lover else None
    g.last_block = blocked
    eff = {u: t for u, t in g.acts.items() if u != blocked}  # Ma'shuqa mehmonining harakati bekor

    # mafia nishoni (tenglikda Don hal qiladi)
    kills = {u: t for u, t in eff.items() if g.players[u].role in KILLERS}
    top, _ = plural_top(collections.Counter(kills.values()))
    victim_m = None
    if len(top) == 1:
        victim_m = top[0]
    elif top:
        dt = kills.get(don.uid) if don else None
        victim_m = dt if dt in top else random.choice(top)

    heal = eff.get(doc.uid) if doc else None
    g.last_heal = heal
    if doc and heal == doc.uid:
        g.doc_self_used = True
    guarded = eff.get(guard.uid) if guard else None
    client = eff.get(lawyer.uid) if lawyer else None

    deaths, notes, dms = [], [], []                          # dms: (uid, matn)
    for v in (victim_m, eff.get(maniac.uid) if maniac else None):
        if not v or v in deaths:
            continue
        p = g.players[v]
        if v == heal:
            notes.append("saved"); dms.append((v, g.t("saved_dm")))
        elif guarded == v and guard.uid not in deaths:
            notes.append("guarded"); deaths.append(guard.uid)
            dms += [(v, g.t("attack_survived_dm")), (guard.uid, g.t("guard_died_dm"))]
            guarded = None
        elif db.use_item(v, "shield"):
            notes.append("shield_saved"); dms.append((v, g.t("attack_survived_dm")))
        elif p.role == LUCKY and random.random() < 0.5:
            notes.append("lucky_saved"); dms.append((v, g.t("attack_survived_dm")))
        else:
            deaths.append(v)

    # komissar (natija serjantga ham boradi)
    if com and com.uid in g.acts:
        if com.uid == blocked:
            msg = g.t("com_blocked")
        else:
            tgt = g.players[g.acts[com.uid]]
            bad = tgt.role in EVIL - {DON} or tgt.role == MANIAC
            if tgt.uid == client:
                bad = False
            if bad and db.use_item(tgt.uid, "docs"):
                bad = False
                dms.append((tgt.uid, g.t("docs_used_dm")))
            res = g.t("res_civ") if not bad else g.t("res_maniac" if tgt.role == MANIAC else "res_mafia")
            msg = g.t("com_res", t=tgt.link, res=res)
        dms.append((com.uid, msg))
        if first[SERGEANT]:
            dms.append((first[SERGEANT].uid, g.t("sergeant_copy", msg=msg)))
    # josus — natija barcha mafiaga
    if spy and spy.uid in eff:
        tgt = g.players[eff[spy.uid]]
        for m in g.alive(EVIL):
            dms.append((m.uid, g.t("spy_res", t=tgt.link, role=rname(g.lang, tgt.role))))
    # daydi — kim kelganini ko'radi
    if bum and bum.uid in eff:
        tid = eff[bum.uid]
        who = [g.players[u].name for u, t in eff.items() if t == tid and u != bum.uid]
        tl = g.players[tid].link
        dms.append((bum.uid, g.t("visit_res", t=tl, who=html.escape(", ".join(who))) if who else g.t("visit_none", t=tl)))

    for v in deaths:
        g.players[v].alive = False
    lines = [g.t("morning")]
    lines += [g.t("died", p=g.players[v].link, role=rname(g.lang, g.players[v].role)) for v in deaths]
    lines += [g.t(n) for n in dict.fromkeys(notes)]
    if not deaths and not notes:
        lines.append(g.t("nobody_died"))
    await send(bot, g.chat_id, "\n".join(lines))

    for uid, text in dms:
        await send(bot, uid, text)
    for v in deaths:
        await send(bot, v, g.t("killed_dm"))
    g.last_words = set(deaths)
    if blocked and g.players[blocked].alive:
        g.no_vote = blocked
        await send(bot, blocked, g.t("blocked_dm"))
    for v in deaths:
        if g.players[v].role == HUNTER:
            await hunter_revenge(bot, g, g.players[v])


async def hunter_revenge(bot, g: Game, h: Player):
    """O'lgan ovchi bitta odamni otadi (zanjir: otilgan ham ovchi bo'lsa, u ham otadi)."""
    targets = [x for x in g.alive() if x.uid != h.uid]
    if not targets or winner(g):
        return
    g.hunter, g.hunter_shot = h.uid, None
    g.hunter_ev.clear()
    kb = Kb([[Btn(x.name, callback_data=f"h:{g.chat_id}:{x.uid}")] for x in targets])
    m = await send(bot, h.uid, g.t("hunter_q", t=HUNTER_TIME), reply_markup=kb)
    if not m:
        g.hunter = None
        return
    await send(bot, g.chat_id, g.t("hunter_wait"))
    try:
        await asyncio.wait_for(g.hunter_ev.wait(), timeout=HUNTER_TIME)
    except asyncio.TimeoutError:
        pass
    shot, g.hunter = g.hunter_shot, None
    if not shot or not g.players[shot].alive:
        await edit(bot, h.uid, m.message_id, g.t("time_up"))
        await send(bot, g.chat_id, g.t("hunter_miss", h=h.link))
        return
    t = g.players[shot]
    t.alive = False
    await send(bot, g.chat_id, g.t("hunter_shot", h=h.link, p=t.link, role=rname(g.lang, t.role)))
    if t.role == HUNTER:
        await hunter_revenge(bot, g, t)


# ---------------------------------------------------------------- kun
def names(g, uids):
    return html.escape(", ".join(g.players[u].name for u in uids))


def vote_text(g: Game):
    by = collections.defaultdict(list)
    for v, t in g.votes.items():
        by[t].append(v)
    lines = []
    for p in g.alive():
        who = by.get(p.uid, [])
        lines.append(f"• {p.link} — <b>{sum(g.weight(u) for u in who)}</b>" + (f" ({names(g, who)})" if who else ""))
    skip = by.get(0, [])
    lines.append(f"• {g.t('nobody')} — <b>{sum(g.weight(u) for u in skip)}</b>" + (f" ({names(g, skip)})" if skip else ""))
    return g.t("vote_head", t=VOTE_TIME, v=len(g.votes), all=len(g.voters())) + "\n\n" + "\n".join(lines)


def vote_kb(g: Game):
    rows = [[Btn(p.name, callback_data=f"v:{g.chat_id}:{p.uid}")] for p in g.alive()]
    rows.append([Btn(g.t("nobody"), callback_data=f"v:{g.chat_id}:0")])
    return Kb(rows)


def confirm_counts(g: Game):
    y = sum(g.weight(u) for u, v in g.confirm.items() if v)
    return y, sum(g.weight(u) for u, v in g.confirm.items() if not v)


def confirm_text(g: Game):
    y, n = confirm_counts(g)
    yes = [u for u, v in g.confirm.items() if v]
    no = [u for u, v in g.confirm.items() if not v]
    t = g.t("confirm_q", p=g.players[g.accused].link, t=CONFIRM_TIME)
    if yes:
        t += f"\n\n👍 {names(g, yes)}"
    if no:
        t += f"\n👎 {names(g, no)}"
    return t


def confirm_kb(g: Game):
    y, n = confirm_counts(g)
    return Kb([[Btn(g.t("yes_btn", n=y), callback_data=f"c:{g.chat_id}:1"),
                Btn(g.t("no_btn", n=n), callback_data=f"c:{g.chat_id}:0")]])


async def refresher(bot, g: Game, msg_id_attr, text_fn, kb_fn):
    """Ovoz xabarini EDIT_EVERY oralig'ida yangilaydi — har bosishda emas (flood himoyasi)."""
    while True:
        await asyncio.sleep(EDIT_EVERY)
        if g.dirty:
            g.dirty = False
            await edit(bot, g.chat_id, getattr(g, msg_id_attr), text_fn(g), reply_markup=kb_fn(g))


async def timed_poll(bot, g: Game, phase, seconds, msg_attr, text_fn, kb_fn):
    g.dirty = False
    g.event.clear()
    g.phase = phase
    m = await send(bot, g.chat_id, text_fn(g), reply_markup=kb_fn(g))
    setattr(g, msg_attr, m.message_id if m else None)
    r = asyncio.create_task(refresher(bot, g, msg_attr, text_fn, kb_fn))
    try:
        await wait(g, seconds)
    finally:
        r.cancel()
        g.phase = "day"
    await edit(bot, g.chat_id, getattr(g, msg_attr), text_fn(g) + "\n\n" + g.t("voting_closed"))


async def day(bot, g: Game):
    g.phase = "day"
    g.event.clear()
    await send(bot, g.chat_id, g.t("discussion", t=DAY_TIME, n=len(g.alive()), list=players_list(g)))
    await wait(g, DAY_TIME)
    g.last_words = set()

    g.votes = {}
    await timed_poll(bot, g, "vote", VOTE_TIME, "vote_msg", vote_text, vote_kb)
    tally = collections.Counter()
    for u, t in g.votes.items():
        tally[t] += g.weight(u)
    top, n = plural_top(tally)
    if not (len(top) == 1 and top[0] != 0):
        await send(bot, g.chat_id, g.t("no_hang"))
        return bool(g.votes)

    g.accused, g.confirm = top[0], {}
    if not [p for p in g.voters() if p.uid != g.accused]:
        g.confirm = {}
    else:
        await timed_poll(bot, g, "confirm", CONFIRM_TIME, "confirm_msg", confirm_text, confirm_kb)
    y, no = confirm_counts(g)
    p = g.players[g.accused]
    if y > no and db.use_item(p.uid, "immunity"):
        await send(bot, g.chat_id, g.t("immunity_used", p=p.link))
    elif y > no:
        p.alive = False
        await send(bot, g.chat_id, g.t("hanged", p=p.link, y=y, n=no, role=rname(g.lang, p.role)))
        await send(bot, p.uid, g.t("hanged_dm"))
        if p.role == JESTER:
            g.jester_won = p.uid
        elif p.role == HUNTER:
            await hunter_revenge(bot, g, p)
    else:
        await send(bot, g.chat_id, g.t("spared", p=p.link, y=y, n=no))
    return True


async def check_end(bot, g: Game):
    w = winner(g)
    if not w:
        return False
    head = {"civ": "win_civ", "mafia": "win_mafia", "maniac": "win_maniac", "jester": "win_jester", "draw": "draw"}[w]
    win = [p for p in g.players.values() if p.role in TEAM[w]]
    for p in g.players.values():                       # mukofot
        db.add_coins(p.uid, PAY_PLAY + PAY_WIN * (p in win) + PAY_ALIVE * p.alive)
    t = g.t(head)
    if win:
        t += "\n\n" + g.t("winners") + " " + ", ".join(p.link for p in win)
    t += f"\n\n{g.t('all_roles')}\n{players_list(g, True)}\n\n"
    t += g.t("reward", play=PAY_PLAY, win=PAY_WIN, alive=PAY_ALIVE) + "\n" + g.t("again")
    await send(bot, g.chat_id, t)
    try:
        db.save_game(g.chat_id, w, g.day, [(p.uid, p.name, p.role, int(p.role in TEAM[w]), int(p.alive))
                                           for p in g.players.values()])
    except Exception:
        log.exception("save_game")
    return True


# ---------------------------------------------------------------- buyruqlar
async def is_admin(bot, chat_id, uid):
    try:
        m = await bot.get_chat_member(chat_id, uid)
        return m.status in ("administrator", "creator")
    except TelegramError:
        return False


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat, user, bot = update.effective_chat, update.effective_user, ctx.bot
    if chat.type != "private":
        await send(bot, chat.id, tr(chat_lang(chat), "start_group"))
        return
    arg = ctx.args[0] if ctx.args else ""
    if arg == "shop":
        await cmd_shop(update, ctx)
        return
    if not arg.startswith("g"):
        lang = user_lang(user.id)
        kb = Kb([[Btn(tr(lang, "add_btn"), url=f"https://t.me/{bot.username}?startgroup=true")]])
        await send(bot, chat.id, tr(lang, "start_private"), reply_markup=kb)
        return
    try:
        gid = int(arg[1:])
    except ValueError:
        return
    g = games.get(gid)
    if not g or g.phase != "reg":
        await send(bot, chat.id, tr(user_lang(user.id), "reg_closed_dm"))
    elif user.id in g.players:
        await send(bot, chat.id, g.t("already"))
    elif user.id in user_game:
        await send(bot, chat.id, g.t("other_game"))
    elif len(g.players) >= MAX_PLAYERS:
        await send(bot, chat.id, g.t("full"))
    else:
        g.players[user.id] = Player(user.id, (user.full_name or user.username or str(user.id))[:40])
        user_game[user.id] = gid
        await send(bot, chat.id, g.t("joined", title=html.escape(g.title)))
        await refresh_reg(bot, g)
        if len(g.players) >= MAX_PLAYERS:
            g.start_now = True
            g.event.set()


async def cmd_new(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat, bot = update.effective_chat, ctx.bot
    lang = chat_lang(chat)
    if chat.type == "private":
        await send(bot, chat.id, tr(lang, "group_only"))
        return
    if chat.id in games:
        await send(bot, chat.id, tr(lang, "running"))
        return
    g = Game(chat.id, chat.title or "Group", lang=lang)
    games[chat.id] = g
    m = await send(bot, chat.id, reg_text(g, REG_TIME), reply_markup=join_kb(g, bot.username))
    if not m:
        games.pop(chat.id, None)
        return
    g.reg_msg = m.message_id
    try:
        await bot.pin_chat_message(chat.id, m.message_id, disable_notification=True)
    except TelegramError:
        pass
    g.task = asyncio.create_task(game_loop(bot, g))
    for uid in db.pop_subs(chat.id):                     # /keyingi obunachilariga xabar
        await send(bot, uid, g.t("next_dm", title=html.escape(g.title)), reply_markup=join_kb(g, bot.username))


async def cmd_go(update: Update, ctx):
    g = games.get(update.effective_chat.id)
    if not g or g.phase != "reg":
        return
    uid = update.effective_user.id
    if uid not in g.players and not await is_admin(ctx.bot, g.chat_id, uid):
        await send(ctx.bot, g.chat_id, g.t("go_denied"))
        return
    if len(g.players) < MIN_PLAYERS:
        await send(ctx.bot, g.chat_id, g.t("go_need", n=MIN_PLAYERS - len(g.players)))
        return
    g.start_now = True
    g.event.set()


async def cmd_extend(update: Update, ctx):
    g = games.get(update.effective_chat.id)
    if not g or g.phase != "reg":
        return
    now = asyncio.get_running_loop().time()
    left = g.deadline - now
    new = min(left + EXTEND, MAX_REG_LEFT)
    if new <= left + 1:
        await send(ctx.bot, g.chat_id, g.t("reg_ext_max"))
        return
    g.deadline = now + new
    if new > 31:
        g.reminded = False
    g.event.set()                                        # ro'yxat sikli yangi muddatni hisoblaydi
    await send(ctx.bot, g.chat_id, g.t("reg_extended", s=int(new)))
    await refresh_reg(ctx.bot, g)


async def cmd_leave(update: Update, ctx):
    uid = update.effective_user.id
    gid = user_game.get(uid)
    g = games.get(gid) if gid else None
    if not g or g.phase != "reg":
        return
    g.players.pop(uid, None)
    user_game.pop(uid, None)
    await send(ctx.bot, update.effective_chat.id, g.t("left"))
    await refresh_reg(ctx.bot, g)


async def cmd_cancel(update: Update, ctx):
    g = games.get(update.effective_chat.id)
    if not g:
        return
    if not await is_admin(ctx.bot, g.chat_id, update.effective_user.id):
        await send(ctx.bot, g.chat_id, g.t("admin_only"))
        return
    if g.task:
        g.task.cancel()


async def cmd_rules(update: Update, ctx):
    lang = chat_lang(update.effective_chat)
    roles = "\n".join(f"{ICONS[r]} <b>{RTXT[lang][r][0]}</b> — {RTXT[lang][r][1]}" for r in ROLE_ORDER)
    await send(ctx.bot, update.effective_chat.id, tr(lang, "rules", roles=roles))


async def cmd_next(update: Update, ctx):
    chat, user, bot = update.effective_chat, update.effective_user, ctx.bot
    lang = chat_lang(chat)
    if chat.type == "private":
        await send(bot, chat.id, tr(lang, "group_only"))
        return
    p = Player(user.id, user.full_name or str(user.id)).link
    m = await send(bot, user.id, tr(lang, "next_sub", p=p))
    if m:
        db.add_sub(chat.id, user.id)
    else:
        await send(bot, chat.id, tr(lang, "next_need_start", p=p))


async def cmd_stat(update: Update, ctx):
    chat, user = update.effective_chat, update.effective_user
    lang = chat_lang(chat) if chat.type != "private" else user_lang(user.id)
    g_, w, s, roles = db.user_stats(user.id)
    if not g_:
        await send(ctx.bot, chat.id, tr(lang, "stats_none"))
        return
    t = tr(lang, "stats_me", name=html.escape(user.full_name or ""), g=g_, w=w, pct=round(100 * w / g_), s=s)
    rows = [tr(lang, "stats_row", icon=ICONS.get(r, "❔"), name=RTXT[lang].get(r, (r,))[0], g=rg, w=rw or 0)
            for r, rg, rw in roles]
    await send(ctx.bot, chat.id, t + "\n\n" + tr(lang, "stats_roles") + "\n" + "\n".join(rows))


async def cmd_top(update: Update, ctx):
    chat = update.effective_chat
    lang = chat_lang(chat)
    if chat.type == "private":
        await send(ctx.bot, chat.id, tr(lang, "group_only"))
        return
    rows = db.chat_top(chat.id)
    if not rows:
        await send(ctx.bot, chat.id, tr(lang, "top_none"))
        return
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = [tr(lang, "top_row", i=medals.get(i, f"{i}."), name=html.escape(n or str(u)), w=w, g=g_)
             for i, (u, n, w, g_) in enumerate(rows, 1)]
    await send(ctx.bot, chat.id, tr(lang, "top_head") + "\n\n" + "\n".join(lines))


async def cmd_lang(update: Update, ctx):
    chat = update.effective_chat
    if chat.type != "private" and not await is_admin(ctx.bot, chat.id, update.effective_user.id):
        await send(ctx.bot, chat.id, tr(chat_lang(chat), "admin_only"))
        return
    kb = Kb([[Btn(name, callback_data=f"l:{code}")] for code, name in LANG_NAMES.items()])
    await send(ctx.bot, chat.id, tr(chat_lang(chat), "lang_q"), reply_markup=kb)


# ---------------------------------------------------------------- pul va do'kon
def shop_view(lang, uid):
    inv = db.items_of(uid)
    items = "\n\n".join(tr(lang, "shop_item", icon=ic, name=ITEM_TXT[lang][k][0], price=pr, qty=inv.get(k, 0),
                            desc=ITEM_TXT[lang][k][1]) for k, (ic, pr) in ITEMS.items())
    kb = Kb([[Btn(f"{ic} {ITEM_TXT[lang][k][0]} — 💰 {pr}", callback_data=f"b:{k}")] for k, (ic, pr) in ITEMS.items()])
    return tr(lang, "shop_head", c=db.coins(uid), items=items), kb


async def cmd_shop(update: Update, ctx):
    chat, user, bot = update.effective_chat, update.effective_user, ctx.bot
    if chat.type != "private":
        lang = chat_lang(chat)
        kb = Kb([[Btn(tr(lang, "shop_btn"), url=f"https://t.me/{bot.username}?start=shop")]])
        await send(bot, chat.id, tr(lang, "shop_private"), reply_markup=kb)
        return
    text, kb = shop_view(user_lang(user.id), user.id)
    await send(bot, chat.id, text, reply_markup=kb)


async def on_buy(update: Update, ctx):
    q = update.callback_query
    item = q.data.split(":")[1]
    uid = q.from_user.id
    lang = user_lang(uid)
    if item not in ITEMS:
        await q.answer()
        return
    icon, price = ITEMS[item]
    res = db.buy(uid, item, price, MAX_ITEM)
    if res == "poor":
        await q.answer(tr(lang, "buy_poor"), show_alert=True)
        return
    if res == "max":
        await q.answer(tr(lang, "buy_max", n=MAX_ITEM), show_alert=True)
        return
    await q.answer(tr(lang, "buy_ok", icon=icon, name=ITEM_TXT[lang][item][0]), show_alert=True)
    text, kb = shop_view(lang, uid)
    try:
        await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    except TelegramError:
        pass


async def cmd_balance(update: Update, ctx):
    chat, user = update.effective_chat, update.effective_user
    lang = chat_lang(chat) if chat.type != "private" else user_lang(user.id)
    inv = db.items_of(user.id)
    items = "\n".join(f"{ITEMS[k][0]} {ITEM_TXT[lang][k][0]} × {n}" for k, n in inv.items() if k in ITEMS)
    await send(ctx.bot, chat.id, tr(lang, "balance", name=html.escape(user.full_name or ""), c=db.coins(user.id),
                                    items=items or tr(lang, "inv_empty")))


async def cmd_bonus(update: Update, ctx):
    chat, user = update.effective_chat, update.effective_user
    lang = chat_lang(chat) if chat.type != "private" else user_lang(user.id)
    today = datetime.date.today().isoformat()
    if db.claim_bonus(user.id, today, PAY_BONUS):
        await send(ctx.bot, chat.id, tr(lang, "bonus_ok", n=PAY_BONUS, c=db.coins(user.id)))
    else:
        await send(ctx.bot, chat.id, tr(lang, "bonus_wait"))


async def cmd_give(update: Update, ctx):
    chat, user, msg = update.effective_chat, update.effective_user, update.effective_message
    lang = chat_lang(chat)
    reply = msg.reply_to_message if msg else None
    try:
        n = int(ctx.args[0]) if ctx.args else 0
    except ValueError:
        n = 0
    if not reply or not reply.from_user or reply.from_user.is_bot or n <= 0:
        await send(ctx.bot, chat.id, tr(lang, "give_usage"))
        return
    to = reply.from_user
    if to.id == user.id:
        await send(ctx.bot, chat.id, tr(lang, "give_self"))
        return
    if not db.transfer(user.id, to.id, n):
        await send(ctx.bot, chat.id, tr(lang, "give_poor"))
        return
    a = Player(user.id, user.full_name or str(user.id)).link
    b = Player(to.id, to.full_name or str(to.id)).link
    await send(ctx.bot, chat.id, tr(lang, "give_ok", a=a, b=b, n=n))


# ---------------------------------------------------------------- tugmalar
async def on_hunter(update: Update, ctx):
    q = update.callback_query
    _, gid, tid = q.data.split(":")
    g = games.get(int(gid))
    uid, tid = q.from_user.id, int(tid)
    if not g or g.hunter != uid or g.hunter_shot:
        await q.answer(tr(user_lang(uid), "invalid"))
        return
    t = g.players.get(tid)
    if not t or not t.alive:
        await q.answer(g.t("cant_pick"))
        return
    g.hunter_shot = tid
    g.hunter_ev.set()
    await q.answer()
    await q.edit_message_text(g.t("ch_shoot", t=t.link), parse_mode=ParseMode.HTML)



async def on_lang(update: Update, ctx):
    q = update.callback_query
    code = q.data.split(":")[1]
    chat = q.message.chat
    if code not in T:
        await q.answer()
        return
    if chat.type != "private" and not await is_admin(ctx.bot, chat.id, q.from_user.id):
        await q.answer(tr(chat_lang(chat), "admin_only"), show_alert=True)
        return
    db.set_lang(chat.id, code)
    if chat.id in games:
        games[chat.id].lang = code
    await q.answer()
    await q.edit_message_text(tr(code, "lang_set"))


async def on_night(update: Update, ctx):
    q, bot = update.callback_query, ctx.bot
    _, gid, tid = q.data.split(":")
    gid, tid = int(gid), int(tid)
    g = games.get(gid)
    uid = q.from_user.id
    if not g or g.phase != "night" or uid not in g.pending:
        await q.answer(tr(user_lang(uid), "invalid"))
        return
    p = g.players[uid]
    act = ACTION.get(p.role)
    if tid and tid not in {x.uid for x in targets_for(g, p, act)}:
        await q.answer(g.t("cant_pick"))
        return
    g.pending.discard(uid)
    await q.answer()
    if not tid:
        await q.edit_message_text(g.t("ch_skip"))
    else:
        g.acts[uid] = tid
        t = g.players[tid]
        await q.edit_message_text(g.t("ch_" + act, t=t.link), parse_mode=ParseMode.HTML)
        if act == "kill":
            for m in g.alive(EVIL):
                if m.uid != uid:
                    await send(bot, m.uid, g.t("mate_target", p=p.link, t=t.link))
        if "fl_" + act in T["uz"] and act not in g.flavored:
            g.flavored.add(act)
            await send(bot, g.chat_id, g.t("fl_" + act))
    if not g.pending:
        g.event.set()


async def on_vote(update: Update, ctx):
    q = update.callback_query
    _, gid, tid = q.data.split(":")
    gid, tid = int(gid), int(tid)
    g = games.get(gid)
    uid = q.from_user.id
    if not g or g.phase != "vote":
        await q.answer(tr(user_lang(uid), "vote_closed_alert"))
        return
    p = g.players.get(uid)
    if not p or not p.alive:
        await q.answer(g.t("only_alive"), show_alert=True)
        return
    if uid == g.no_vote:
        await q.answer(g.t("vote_blocked"), show_alert=True)
        return
    if tid and (tid not in g.players or not g.players[tid].alive):
        await q.answer(g.t("not_in_game"))
        return
    if tid == uid:
        await q.answer(g.t("no_self"))
        return
    g.votes[uid] = tid
    g.dirty = True
    await q.answer(g.t("vote_ok"))
    if len(g.votes) >= len(g.voters()):
        g.event.set()


async def on_confirm(update: Update, ctx):
    q = update.callback_query
    _, gid, yes = q.data.split(":")
    g = games.get(int(gid))
    uid = q.from_user.id
    if not g or g.phase != "confirm":
        await q.answer(tr(user_lang(uid), "vote_closed_alert"))
        return
    p = g.players.get(uid)
    if not p or not p.alive:
        await q.answer(g.t("only_alive"), show_alert=True)
        return
    if uid == g.no_vote:
        await q.answer(g.t("vote_blocked"), show_alert=True)
        return
    if uid == g.accused:
        await q.answer(g.t("confirm_self"), show_alert=True)
        return
    g.confirm[uid] = yes == "1"
    g.dirty = True
    await q.answer(g.t("vote_ok"))
    if len(g.confirm) >= len([v for v in g.voters() if v.uid != g.accused]):
        g.event.set()


# ---------------------------------------------------------------- xabarlar
async def on_private(update: Update, ctx):
    uid, bot = update.effective_user.id, ctx.bot
    gid = user_game.get(uid)
    g = games.get(gid) if gid else None
    msg = update.effective_message
    if not g or not msg or not msg.text:
        return
    p = g.players.get(uid)
    if uid in g.last_words and g.phase == "day":
        g.last_words.discard(uid)
        await send(bot, g.chat_id, g.t("last_word", p=p.link, text=html.escape(msg.text[:500])))
        await send(bot, uid, g.t("delivered"))
    elif g.phase == "night" and p and p.alive and p.role in EVIL:
        for m in g.alive(EVIL):
            if m.uid != uid:
                await send(bot, m.uid, f"{ICONS[p.role]} {p.link}: {html.escape(msg.text[:500])}")


async def on_group(update: Update, ctx):
    """O'yin paytida o'liklar va tunda tiriklar guruhga yozsa — xabar o'chiriladi (bot admin bo'lsa)."""
    g = games.get(update.effective_chat.id)
    msg = update.effective_message
    if not g or g.phase in ("reg", "over") or not msg or not update.effective_user:
        return
    p = g.players.get(update.effective_user.id)
    if p and (not p.alive or g.phase == "night"):
        try:
            await msg.delete()
        except TelegramError:
            pass


COMMANDS = [
    (["start"], cmd_start), (["yangi", "game"], cmd_new), (["boshla", "go"], cmd_go),
    (["uzaytir", "extend"], cmd_extend), (["chiqish", "leave"], cmd_leave), (["bekor", "stop"], cmd_cancel),
    (["qoidalar", "help", "rules"], cmd_rules), (["keyingi", "nextgame"], cmd_next),
    (["stat", "stats"], cmd_stat), (["top"], cmd_top), (["til", "lang"], cmd_lang),
    (["dokon", "shop"], cmd_shop), (["balans", "pul", "balance"], cmd_balance), (["bonus"], cmd_bonus),
    (["ber", "give"], cmd_give),
]


def build(token):
    app = Application.builder().token(token).build()
    for names_, fn in COMMANDS:
        app.add_handler(CommandHandler(names_, fn))
    app.add_handler(CallbackQueryHandler(on_night, pattern=r"^n:"))
    app.add_handler(CallbackQueryHandler(on_vote, pattern=r"^v:"))
    app.add_handler(CallbackQueryHandler(on_confirm, pattern=r"^c:"))
    app.add_handler(CallbackQueryHandler(on_lang, pattern=r"^l:"))
    app.add_handler(CallbackQueryHandler(on_hunter, pattern=r"^h:"))
    app.add_handler(CallbackQueryHandler(on_buy, pattern=r"^b:"))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, on_private))
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & ~filters.COMMAND & ~filters.StatusUpdate.ALL, on_group))
    return app


def main():
    db.con()
    log.info("Mafia bot ishga tushdi")
    build(os.environ["TELEGRAM_BOT_TOKEN"]).run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
