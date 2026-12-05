"""Telegram bot qismi: stol ochish, havolalar, statistika, tanga. O'yinning o'zi Mini App'da (server.py)."""
import os, re, html, time, datetime, logging, asyncio, warnings

from telegram import (Update, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, WebAppInfo,
                      MenuButtonWebApp, BotCommand, BotCommandScopeAllGroupChats, LabeledPrice, InlineQueryResultPhoto)
from telegram.constants import ParseMode
from telegram.error import TelegramError, Forbidden, BadRequest, NetworkError, RetryAfter, TimedOut
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler, PreCheckoutQueryHandler, MessageHandler,
                          InlineQueryHandler, ChatMemberHandler, TypeHandler, PollAnswerHandler, ApplicationHandlerStop, filters)

import db
import cosmetics
import meta
import quiz
import regions
import faq
from texts import T, APP, ROLES as RTXT, ICONS, LANG_NAMES, ITEMS, ITEM_TXT

log = logging.getLogger("mafia.tg")
# kutubxona biladigan usul do_api_request orqali chaqirilsa ogohlantiradi (ishlayveradi) — jurnalni to'ldirmasin
warnings.filterwarnings("ignore", message=r"Please use 'Bot\.\w+' instead of 'Bot\.do_api_request")
CFG = {}


def lang_of(cid):
    lang = db.get_lang(cid, CFG["lang"])
    return lang if lang in CFG.get("langs", APP) else CFG["lang"]


def ctx_lang(update):
    chat, user = update.effective_chat, update.effective_user
    return lang_of(user.id if chat.type == "private" else chat.id)


def tr(lang, key, **kw):
    s = T[lang].get(key) or T["uz"][key]
    return s.format(**kw) if kw else s


def A(lang, key, **kw):
    s = APP[lang][key]
    return s.format(**kw) if kw else s


def link(uid, name):
    return f'<a href="tg://user?id={uid}">{html.escape(name or str(uid))}</a>'


async def send(bot, chat_id, text, **kw):
    try:
        return await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True, **kw)
    except TelegramError as e:
        log.warning("send %s: %s", chat_id, e)


# ---------------------------------------------------------------- Telegram'ning 2026-yilgi imkoniyatlari (Bot API 9.4 – 10.5)
# Kutubxona (python-telegram-bot 22.8) Bot API 10.0 gacha biladi (tugma rangi, teg, mehmon xabari); undan keyingilari (yashirin
# xabarlar, rich xabar, jamoalar, bot sozlamalari) — yangi maydonlar api_kwargs orqali, yangi usullar do_api_request orqali.
# Har biri alohida kalit bilan o'chiriladi (=0) va Telegram rad etsa — eski ko'rinishga qaytadi (o'yin to'xtamaydi).
def _on(name):
    return os.environ.get(name, "1") != "0"


BTN_STYLE = _on("BTN_STYLE")                                # rangli tugmalar (9.4)
EPHEMERAL = _on("EPHEMERAL")                                # guruhda faqat bitta odam ko'radigan xabar va buyruqlar (10.2)
TAGS = _on("TAGS")                                          # guruhda ism yonidagi teg: liga va reyting, hafta o'rni (9.5)
RICH = _on("RICH_TOP")                                      # /top — jadval ko'rinishida (10.1, 10.3)
RICH_RULES = _on("RICH_RULES")                              # /qoidalar — rasm, jadval va ochiladigan bo'limlar bilan (10.1, 10.3)
WELCOME = _on("WELCOME")                                    # guruhga yangi kirgan odamga faqat o'zi ko'radigan salom
GUEST = _on("GUEST")                                        # mehmon rejimi: bot a'zo bo'lmagan chatda @bot deb chaqirilsa — taklif kartasi (10.0)
QUIZ_REWARD = _on("QUIZ_REWARD")                            # guruh viktorinasi: ochiq ovozli, to'g'ri javobga tanga (meta.QUIZ_COINS)
QUIZ_SILENT = os.environ.get("QUIZ_SILENT", "0") == "1"     # kunlik viktorina ovozsiz yuborilsinmi (sukut — odatdagi bildirishnoma bilan)
RICH_WEEK = _on("RICH_WEEK")                                # haftalik yakun jadval ko'rinishida (rad etilsa — oddiy matn)
TAG_SWEEP = float(os.environ.get("TAG_SWEEP", 1800))        # teglarni davriy tekshirish oralig'i (soniya)
EPH_CMDS = ("stat", "balans", "bonus")                      # guruhda yashirin yuboriladigan buyruqlar (javobini ham faqat so'ragan odam ko'radi)
PV_CMDS = ("silteme", "havola", "jardem", "yordam", "soraw")                             # faqat shaxsiy chat uchun buyruqlar — guruhlar ro'yxatiga kirmaydi
FEAT = {"tag": 0, "tag_err": 0, "whisper": 0, "whisper_err": 0, "welcome": 0, "guest": 0, "rich": 0, "rich_err": 0, "quiz": 0,
        "quiz_win": 0, "week": 0}


def SBtn(text, style="", **kw):
    """Rangli tugma: style — success (yashil), primary (ko'k), danger (qizil); bo'sh — odatdagi ko'rinish."""
    if style and BTN_STYLE:
        kw["style"] = style
    return Btn(text, **kw)


def eph_id(msg):
    """Kelgan xabar yashirin (ephemeral) buyruq bo'lsa — uning raqami, aks holda None."""
    return (getattr(msg, "api_kwargs", None) or {}).get("ephemeral_message_id")


async def whisper(bot, chat_id, uid, text, reply_markup=None, reply_eph=None):
    """Guruhda faqat shu odam (va bot) ko'radigan xabar. Bot guruhda admin bo'lsa — istalgan a'zoga; admin bo'lmasa faqat yashirin
    buyruqqa javob sifatida (reply_eph, 15 soniya ichida). True — Telegram qabul qildi (yetib borishi kafolatlanmaydi: odam oflayn
    yoki ilovasi eski bo'lishi mumkin — shuning uchun muhim narsa bu yo'l bilan yuborilmaydi)."""
    if not EPHEMERAL:
        return False
    extra = {"ephemeral_message_parameters": {"receiver_user_id": uid}}
    if reply_eph:
        extra["reply_parameters"] = {"ephemeral_message_id": reply_eph}
    try:
        await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True, reply_markup=reply_markup,
                               api_kwargs=extra)
    except TelegramError as e:
        FEAT["whisper_err"] += 1
        log.info("yashirin xabar %s: %s", chat_id, e)
        return False
    FEAT["whisper"] += 1
    return True


async def reply(update, ctx, text, **kw):
    """Buyruq javobi. Buyruq guruhda yashirin yuborilgan bo'lsa — javobni ham faqat o'sha odam ko'radi; aks holda odatdagidek."""
    chat, user, msg = update.effective_chat, update.effective_user, update.effective_message
    e = eph_id(msg)
    if e and user and chat.type != "private" and await whisper(ctx.bot, chat.id, user.id, text, kw.get("reply_markup"), reply_eph=e):
        return
    await send(ctx.bot, chat.id, text, **kw)


async def api(bot, method, **kw):
    """Kutubxona bilmaydigan Bot API usuli. Natija yoki None (xato — jurnalga)."""
    fn = getattr(bot, "do_api_request", None)
    if fn is None:
        return None
    try:
        r = await fn(method, api_kwargs=kw)
        return True if r is None else r
    except TelegramError as e:
        log.warning("%s: %s", method, e)
        return None


async def is_member(bot, chat_id, uid):
    """O'yinchi guruh a'zosimi: True / False; None — tekshirib bo'lmadi (bot guruhda admin emas, guruh topilmadi, tarmoq xatosi)."""
    try:
        m = await bot.get_chat_member(chat_id, uid)
    except TelegramError as e:
        s = str(e).lower()
        if "user not found" in s or "participant_id_invalid" in s or "member not found" in s:
            return False                                    # Telegram bu odamni shu guruhda ko'rmaydi
        log.warning("a'zolik %s: %s", chat_id, e)
        return None
    return m.status in ("creator", "administrator", "member") or (m.status == "restricted" and bool(getattr(m, "is_member", False)))


async def can_write(bot, uid):
    """Bot shu odamga shaxsiy xabar yoza oladimi: True / False (Start bosmagan yoki botni bloklagan); None — tekshirib bo'lmadi.
    Xabar yuborilmaydi: «yozmoqda…» belgisi so'raladi — Telegram yozib bo'lmaydigan odam uchun xuddi xabardagidek xato qaytaradi."""
    try:
        await bot.send_chat_action(uid, "typing")
        return True
    except Forbidden:
        return False                                        # botni bloklagan / bot suhbatni boshlay olmaydi
    except BadRequest as e:
        s = str(e).lower()
        if "chat not found" in s or "peer_id_invalid" in s or "user not found" in s or "can't initiate" in s:
            return False                                    # botda hech qachon Start bosmagan
        log.warning("yozish ruxsati: %s", s[:80])
        return None
    except TelegramError as e:
        log.warning("yozish ruxsati: %s", type(e).__name__)
        return None


_pm_seen = set()                                            # shu ishga tushishda «bot yoza oladi» deb xabar berilganlar (takror yozmaslik uchun)


def pm_tell(uid, ok):
    """Serverga: shu odamga bot yoza oladi / endi yoza olmaydi (ilovadagi «botga ruxsat» sharti va statistika uchun)."""
    (_pm_seen.add if ok else _pm_seen.discard)(uid)
    cb = CFG.get("on_pm")
    if cb:
        try:
            cb(uid, ok)
        except Exception:
            log.exception("on_pm")


async def on_private_seen(update: Update, ctx):
    """Shaxsiy chatdagi har qanday murojaat (Start, buyruq, tugma, xabar): bot endi bu odamga yoza oladi."""
    chat, user = update.effective_chat, update.effective_user
    if not chat or not user or chat.type != "private" or user.is_bot or user.id in _pm_seen or update.my_chat_member:
        return
    pm_tell(user.id, True)


async def on_write_access(update: Update, ctx):
    """Xizmat xabari: odam botga yozish ruxsatini berdi (ilovadagi so'rovga rozi bo'ldi yoki ilovani havoladan ochdi). Botdan qisqa
    tasdiq ketadi — suhbat ro'yxatida bot ko'rinadi."""
    msg, user = update.effective_message, update.effective_user
    if not msg or not user or msg.chat.type != "private":
        return
    new = user.id not in _pm_seen
    pm_tell(user.id, True)
    if new:
        lang = ctx_lang(update)
        await send(ctx.bot, msg.chat.id, A(lang, "tg_pm_ok"), reply_markup=play_kb(lang))


async def is_admin(bot, chat_id, uid):
    try:
        return (await bot.get_chat_member(chat_id, uid)).status in ("administrator", "creator")
    except TelegramError:
        return False


def play_kb(lang, code=None, ref=None, quick=False):
    url = CFG["url"] + (f"/?room={code}" if code else f"/?ref={ref}" if ref else "/?quick=1" if quick else "/")
    return Kb([[SBtn(A(lang, "tg_sit_btn" if code or quick else "tg_play_btn"), "success", web_app=WebAppInfo(url=url))]])


# ---------------------------------------------------------------- rasmli chaqiruv kartasi
# Oddiy «havola + matn» o'rniga: rasm, matn va tugmali xabar. Mini App uni Telegram.WebApp.shareMessage orqali istalgan chatga
# yuboradi (bot nomidan «via @bot»). Tugma — oddiy havola: web_app tugmasi faqat bot bilan shaxsiy chatda ishlaydi.
CARD_IMG = {"table": "invite-table.jpg", "ref": "invite-play.jpg", "play": "invite-play.jpg", "win": "invite-win.jpg"}
CARD_VER = 1                                               # rasm o'zgarsa oshiriladi (Telegram rasmni manzili bo'yicha keshlaydi)


def card(lang, kind, url, name, n=0, rid=""):
    """Chaqiruv kartasi (InlineQueryResultPhoto): kind — table (stolga), ref (do'stni chaqirish), play, win."""
    kind = kind if kind in CARD_IMG else "ref"
    img = f"{CFG['url']}/img/{CARD_IMG[kind]}?v={CARD_VER}"
    kb = Kb([[SBtn(A(lang, "card_btn_table" if kind == "table" else "card_btn_play"), "success", url=url)]])
    return InlineQueryResultPhoto(id=(rid or kind)[:60], photo_url=img, thumbnail_url=img, photo_width=1200, photo_height=800,
                                  caption=A(lang, "card_" + kind, p=html.escape(name), n=max(1, n)), parse_mode=ParseMode.HTML,
                                  reply_markup=kb)


async def prepared(bot, uid, lang, kind, url, name, n=0):
    """Kartani shu foydalanuvchi ulashishi uchun saqlaydi; Mini App'ga beriladigan id (yoki None) qaytaradi."""
    if not CFG.get("url") or not url:
        return None
    try:
        m = await bot.save_prepared_inline_message(user_id=uid, result=card(lang, kind, url, name, n, f"{kind}{uid}"),
                                                   allow_user_chats=True, allow_group_chats=True, allow_channel_chats=True)
        return m.id
    except TelegramError as e:
        log.warning("chaqiruv kartasi %s: %s", uid, e)
        return None


async def on_inline(update: Update, ctx):
    """Inline rejim (BotFather'da yoqilgan bo'lsa): istalgan chatda @bot deb yozilsa — chaqiruv kartasi."""
    q, lang = update.inline_query, lang_of(update.inline_query.from_user.id)
    me = ctx.bot.username
    url = f"https://t.me/{me}?" + (f"startapp=ref{q.from_user.id}" if CFG.get("main_app") else f"start=ref{q.from_user.id}")
    try:
        await q.answer([card(lang, "ref", url, q.from_user.first_name or "", rid="ref")], cache_time=0, is_personal=True)
    except TelegramError as e:
        log.warning("inline: %s", e)


async def refresh_main_app(bot):
    """BotFather'da «Main Mini App» yoqilgan bo'lsa, havolalar bir bosishda ochiladigan ko'rinishga o'tadi."""
    try:
        CFG["main_app"] = bool(getattr(await bot.get_me(), "has_main_web_app", False))
    except Exception:
        pass


async def cmd_start(update: Update, ctx):
    chat, bot = update.effective_chat, ctx.bot
    if chat.type != "private":
        return await cmd_new(update, ctx)
    await refresh_main_app(bot)
    lang = ctx_lang(update)
    arg = ctx.args[0] if ctx.args else ""
    code = arg[2:].upper() if arg.startswith("r_") else ""
    if code.isalnum() and len(code) <= 8:
        await send(bot, chat.id, A(lang, "tg_enter"), reply_markup=play_kb(lang, code))
    elif arg.startswith("mk_") and update.effective_user:   # sinf rahbari bergan mektep rejimi havolasi (kod bilan)
        await mk_begin(bot, update.effective_user.id, lang, arg[3:])
    elif arg.startswith("ref") and arg[3:].isdigit():       # do'st havolasi: ilova ochilganda taklif qilgan odam yoziladi
        await send(bot, chat.id, A(lang, "tg_start"), reply_markup=play_kb(lang, ref=arg[3:]))
    else:
        src = meta.src_code(arg)                            # reklama havolasi (t.me/bot?start=s_<belgi>): bosish yoziladi; kim yangi
        if src and update.effective_user:                   # o'yinchi bo'lgani ilova birinchi ochilganda aniqlanadi (server.hello)
            db.src_hit(src, update.effective_user.id, meta.today())
        await send(bot, chat.id, A(lang, "tg_start"), reply_markup=play_kb(lang))


async def cmd_new(update: Update, ctx):
    chat, bot = update.effective_chat, ctx.bot
    lang = ctx_lang(update)
    if chat.type == "private":
        return await send(bot, chat.id, A(lang, "tg_start"), reply_markup=play_kb(lang))
    await refresh_main_app(bot)
    g = db.group_touch(chat.id, chat.title or "")           # guruhning stol kodi doimiy — tugma stol yopilgandan keyin ham ishlaydi
    room = CFG["group_room"](chat.id, chat.title or "")
    own = getattr(room, "code", "") == g["code"]            # guruhning o'z stoli (aks holda — hamma uchun umumiy stol)
    await send(bot, chat.id, A(lang, "tg_table_grp" if own else "tg_table_one", g=html.escape(chat.title or "")),
               reply_markup=table_kb(bot, lang, g["code"]))


def group_title(d):
    """Rasmiy rayon guruhining nomi — hammasida bir xil ko'rinishda."""
    return f"Mafiya · {regions.DISTRICTS[d]}"


def table_url(bot, code):
    return f"https://t.me/{bot.username}?" + (f"startapp={code}" if CFG.get("main_app") else f"start=r_{code}")


def table_kb(bot, lang, code):
    """Guruhdagi «Stolga o'tirish» tugmasi (guruhda web_app tugmasi ishlamaydi — bot havolasi orqali ochiladi)."""
    return Kb([[SBtn(A(lang, "tg_sit_btn"), "success", url=table_url(bot, code))]])


# ---------------------------------------------------------------- guruhlar va rayonlar
async def on_my_member(update: Update, ctx):
    """Bot guruhga qo'shildi / chiqarildi: guruh ro'yxatga olinadi yoki nofaol deb belgilanadi."""
    m = update.my_chat_member
    if m and m.chat.type == "private":                      # odam botni blokladi yoki blokdan chiqardi / Start bosdi
        pm_tell(m.chat.id, m.new_chat_member.status not in ("kicked", "left"))
        return
    if not m or m.chat.type not in ("group", "supergroup"):
        return
    was, now = m.old_chat_member.status, m.new_chat_member.status
    if now in ("member", "administrator"):
        g = db.group_touch(m.chat.id, m.chat.title or "")
        if was in ("left", "kicked"):                       # yangi qo'shildi — salom va stol tugmasi
            lang = lang_of(m.chat.id)
            await send(ctx.bot, m.chat.id, A(lang, "tg_group_hi"), reply_markup=table_kb(ctx.bot, lang, g["code"]))
        log.info("guruh: %s (%s) — %s", m.chat.id, m.chat.title, now)
    elif now in ("left", "kicked"):
        db.group_set(m.chat.id, active=0)
        log.info("guruh: %s — bot chiqarildi", m.chat.id)


async def on_migrate(update: Update, ctx):
    """Guruh superguruhga aylandi — chat id o'zgaradi."""
    msg = update.effective_message
    if msg and msg.migrate_to_chat_id:
        db.group_migrate(msg.chat.id, msg.migrate_to_chat_id)
        log.info("guruh ko'chdi: %s → %s", msg.chat.id, msg.migrate_to_chat_id)


def rayon_kb():
    rows, row = [], []
    for d, n in regions.DISTRICTS.items():
        row.append(Btn(n, callback_data=f"d:{d}"))
        if len(row) == 2:
            rows.append(row); row = []
    if row:
        rows.append(row)
    return Kb(rows)


async def cmd_rayon(update: Update, ctx):
    """/rayon (guruhda, faqat bot egasi): shu guruhni rayonning rasmiy guruhi qiladi. Tanlov tugma orqali — tugmani faqat egasi bosa oladi
    (egasi anonim admin bo'lib yozgan bo'lsa ham bosgan odam aniq ko'rinadi)."""
    chat, user, msg = update.effective_chat, update.effective_user, update.effective_message
    lang = ctx_lang(update)
    if chat.type == "private":
        if _owner(update):
            return await cmd_rayons(update, ctx)
        return await send(ctx.bot, chat.id, tr(lang, "group_only"))
    anon = bool(msg and msg.sender_chat and msg.sender_chat.id == chat.id)
    if not CFG.get("admin") or not (user.id == CFG["admin"] or anon):
        return await send(ctx.bot, chat.id, A(lang, "tg_rayon_only"))
    db.group_touch(chat.id, chat.title or "")
    await send(ctx.bot, chat.id, A(lang, "tg_rayon_pick"), reply_markup=rayon_kb())


async def on_rayon(update: Update, ctx):
    q = update.callback_query
    chat, bot = q.message.chat, ctx.bot
    lang = lang_of(chat.id)
    try:
        d = int(q.data.split(":")[1])
    except (IndexError, ValueError):
        return await q.answer()
    if not CFG.get("admin") or q.from_user.id != CFG["admin"] or d not in regions.DISTRICTS or chat.type == "private":
        return await q.answer(A(lang, "tg_rayon_only"), show_alert=True)
    await q.answer()
    old = db.group_touch(chat.id, chat.title or "")["code"]
    g = db.group_bind(chat.id, d, regions.code(d))
    if CFG.get("table_moved"):                              # tirik stol yangi kodga o'tadi
        CFG["table_moved"](old, g["code"])
    name, miss = regions.DISTRICTS[d], []
    try:
        await q.edit_message_text(A(lang, "tg_rayon_done", d=html.escape(name)), parse_mode=ParseMode.HTML)
    except TelegramError:
        pass
    title = group_title(d)                                  # hamma rayon guruhida bir xil nom va shu rayonning rasmi
    try:
        if (chat.title or "") != title:
            await bot.set_chat_title(chat.id, title)
            db.group_set(chat.id, title=title)
        img = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "img", "rayon", f"r{d:02d}.jpg")
        if os.path.exists(img):
            with open(img, "rb") as f:
                await bot.set_chat_photo(chat.id, f, read_timeout=40, write_timeout=40, connect_timeout=20)   # rasm yuklash odatdagi 5 soniyaga sig'maydi
    except TelegramError as e:
        log.warning("rayon nomi/rasmi %s: %s", chat.id, e)
        miss.append(A(lang, "tg_right_info"))
    try:                                                    # guruh tavsifi
        await bot.set_chat_description(chat.id, A(lang, "tg_rayon_desc", d=name, bot=bot.username))
    except TelegramError as e:
        if "not modified" not in str(e).lower() and A(lang, "tg_right_info") not in miss:
            miss.append(A(lang, "tg_right_info"))
    invite = f"https://t.me/{chat.username}" if getattr(chat, "username", None) else ""
    if not invite:
        try:                                                # chaqiruv havolasi (ilovada «rayon guruhiga qo'shiling» tugmasi shu bilan ishlaydi)
            invite = (await bot.create_chat_invite_link(chat.id, name="Mafiya")).invite_link
        except TelegramError:
            miss.append(A(lang, "tg_right_invite"))
    if invite:
        db.group_set(chat.id, invite=invite)
    try:                                                    # stol tugmasi bilan xabar — tepaga qadaladi
        m = await bot.send_message(chat.id, A(lang, "tg_rayon_pin", d=html.escape(name)), parse_mode=ParseMode.HTML,
                                   reply_markup=table_kb(bot, lang, g["code"]))
        try:
            await bot.pin_chat_message(chat.id, m.message_id, disable_notification=True)
            db.group_set(chat.id, pin_id=m.message_id)
        except TelegramError:
            miss.append(A(lang, "tg_right_pin"))
    except TelegramError as e:
        log.warning("rayon xabari %s: %s", chat.id, e)
    if miss:                                                # nima yetishmasligi egasiga shaxsiy xabarda aytiladi
        await send(bot, CFG["admin"], A(lang, "tg_rayon_need", g=html.escape(chat.title or str(chat.id)), x="\n".join("• " + x for x in miss)))
    log.info("rayon: %s (%s) → %s", chat.id, chat.title, name)


def ref_url(bot, uid):
    """O'yinchining do'st chaqirish havolasi (Main Mini App yoqilgan bo'lsa — ilovani bir bosishda ochadi)."""
    return f"https://t.me/{bot.username}?" + (f"startapp=ref{uid}" if CFG.get("main_app") else f"start=ref{uid}")


async def cmd_reflink(update: Update, ctx):
    """/silteme — do'st chaqirish havolasi nusxa olinadigan ko'rinishda (Instagram bio va Stories uchun). Faqat shaxsiy chatda."""
    chat, user = update.effective_chat, update.effective_user
    lang = ctx_lang(update)
    if chat.type != "private":
        return await reply(update, ctx, A(lang, "tg_reflink_pv"))
    await refresh_main_app(ctx.bot)
    await send(ctx.bot, chat.id, A(lang, "tg_reflink", url=ref_url(ctx.bot, user.id), n=meta.REF_GAMES, c=meta.REF_COINS, g=meta.REF_GEMS, d=meta.REF_PRIME))


async def cmd_rayons(update: Update, ctx):
    """Bot egasi uchun (shaxsiy chatda /rayon yoki /rayonlar): qaysi rayonga guruh bog'langani va nechta o'yinchi tanlagani."""
    if not _owner(update):
        return
    cnt, off = db.district_counts(), {g["district"]: g for g in db.groups_all(official=True)}
    lines = [f"{'✅' if d in off else '▫️'} <b>{html.escape(n)}</b> — {cnt.get(d, 0)} oyınshı" + (f" · {html.escape(off[d]['title'])}" if d in off else "")
             for d, n in regions.DISTRICTS.items()]
    other = len([g for g in db.groups_all(official=False)])
    total = sum(v for k, v in cnt.items() if k in regions.DISTRICTS)
    await send(ctx.bot, update.effective_chat.id,
               "📍 <b>Rayonlar</b>\n\n" + "\n".join(lines) + f"\n\nBasqa aymaq: {cnt.get(regions.OTHER, 0)} · rayon tańlaǵanlar: {total}\n"
               f"Baylanǵan gruppalar: {len(off)}/{len(regions.DISTRICTS)} · basqa gruppalar: {other}\n\n"
               "Gruppanı baylaw: gruppada /rayon")


RULES_IMG = "invite-play.jpg"                               # qoidalar tepasidagi rasm (chaqiruv kartasi bilan bir xil)
ROLE_SIDES = (("mafia", "tg_rules_t_mafia", ("don", "mafia", "lawyer", "spy")),
              ("civ", "tg_rules_t_civ", ("civ", "com", "sergeant", "doc", "guard", "lover", "bum", "judge", "hunter", "lucky", "ayaz")),
              ("solo", "tg_rules_t_solo", ("maniac", "jester")))


def rules_parts(lang):
    """rules_text bo'laklari: (kirish, [(bosqich nomi, matni)], [oddiy xatboshilar], (taqiq sarlavhasi, [bandlar]))."""
    ps = [p.strip() for p in A(lang, "rules_text").split("\n\n") if p.strip()]
    intro, flow, plain, ban = ps[0], [], [], ("", [])
    for p in ps[1:]:
        head, _, body = p.partition(". ")
        if "\n• " in p:                                     # «🚫 TAQIQLANADI (…):» va bandlari
            first, *items = p.split("\n")
            ban = (first.rstrip(":"), [x.lstrip("• ").strip() for x in items if x.strip()])
        elif body and len(head.split()) <= 2 and head == head.upper():      # «🌙 TUN. …»
            flow.append((head, body))
        elif not p.startswith("🏆"):                         # g'alaba shartlari jadval bo'lib chiqadi
            plain.append(p)
    return intro, flow, plain, ban


def rules_html(lang, btn=None):
    """Qoidalar — rich xabar: rasm, o'yin borishi (tartibli ro'yxat), g'alaba jadvali, rollar (tomonlar bo'yicha ochiladigan bo'limlar),
    taqiqlar va buyruqlar (ochiladigan), pastida tugma. btn: (turi — web_app yoki url, manzil, yozuv)."""
    e = lambda x: html.escape(x, quote=False)               # matn ichida apostrof va qo'shtirnoq o'z holicha qoladi (o'zbekcha «o'», «g'»)
    intro, flow, plain, ban = rules_parts(lang)
    out = []
    if CFG.get("url"):
        out.append(f'<img src="{html.escape(CFG["url"], quote=True)}/img/{RULES_IMG}?v={CARD_VER}"/>')
    out.append(f"<h2>📜 {e(A(lang, 'tg_rules_title'))}</h2><blockquote>{e(intro)}</blockquote>")
    out.append(f"<h3>{e(A(lang, 'tg_rules_flow'))}</h3><ol>" + "".join(f"<li><b>{e(h)}.</b> {e(b)}</li>" for h, b in flow) + "</ol>")
    ghosts = [p for p in plain if not p.startswith("⚖️")]
    out += [f"<p>{e(p)}</p>" for p in ghosts]
    rows = "".join("<tr><td><b>{}</b></td><td>{}</td></tr>".format(*map(e, A(lang, "tg_rules_w_" + k).split("|", 1)))
                   for k in ("civ", "mafia", "maniac", "jester"))
    out.append(f"<h3>{e(A(lang, 'tg_rules_win'))}</h3><table bordered striped><tr><th>{e(A(lang, 'tg_rules_side'))}</th>"
               f"<th>{e(A(lang, 'tg_rules_cond'))}</th></tr>{rows}</table>")
    out.append(f"<h3>{e(A(lang, 'tg_rules_roles'))}</h3>")
    for _, key, roles in ROLE_SIDES:
        items = "".join(f"<li><b>{ICONS[r]} {e(RTXT[lang][r][0])}</b> — {e(RTXT[lang][r][1])}</li>" for r in roles if r in RTXT[lang])
        out.append(f"<details><summary>{e(A(lang, key))} ({len(roles)})</summary><ul>{items}</ul></details>")
    if ban[1]:
        out.append(f"<details><summary>{e(ban[0])}</summary><ul>" + "".join(f"<li>{e(x)}</li>" for x in ban[1]) + "</ul>"
                   + "".join(f"<p>{e(p)}</p>" for p in plain if p.startswith("⚖️")) + "</details>")
    cmds = [x for x in re.sub(r"<[^>]+>", "", A(lang, "tg_rules_cmds")).strip().split("\n") if x.strip()]
    if len(cmds) > 1:
        out.append(f"<details><summary>⌨️ {e(cmds[0].rstrip(':'))}</summary><ul>" + "".join(f"<li>{e(x)}</li>" for x in cmds[1:]) + "</ul></details>")
    out.append(f"<footer>{e(A(lang, 'tg_rules_tap'))}</footer>")
    if btn:
        kind, url, label = btn
        out.append(f'<tg-button-row align="center"><tg-button type="{kind}" style="success" url="{html.escape(url, quote=True)}">{e(label)}</tg-button></tg-button-row>')
    return "".join(out)


async def cmd_rules(update: Update, ctx):
    lang, chat = ctx_lang(update), update.effective_chat
    if RICH_RULES:
        if chat.type == "private":                          # Mini App tugmasi faqat shaxsiy chatda ishlaydi
            btn = ("web_app", CFG["url"] + "/", A(lang, "tg_play_btn")) if CFG.get("url") else None
        else:
            g = db.group_by_chat(chat.id)
            btn = ("url", table_url(ctx.bot, g["code"]), A(lang, "tg_sit_btn")) if g else ("url", f"https://t.me/{ctx.bot.username}", A(lang, "tg_play_btn"))
        if await api(ctx.bot, "sendRichMessage", chat_id=chat.id, rich_message={"html": rules_html(lang, btn)}):
            FEAT["rich"] += 1
            return
        FEAT["rich_err"] += 1
    roles = "\n".join(f"{ICONS[r]} <b>{RTXT[lang][r][0]}</b> — {RTXT[lang][r][1]}" for r in RTXT[lang])
    msg = f"📜 {html.escape(A(lang, 'rules_text'))}\n\n{roles}{A(lang, 'tg_rules_cmds')}"
    if len(msg) < 4096:
        return await send(ctx.bot, update.effective_chat.id, msg)
    await send(ctx.bot, update.effective_chat.id, f"📜 {html.escape(A(lang, 'rules_text'))}")      # Telegram chegarasi (4096): rollar alohida
    await send(ctx.bot, update.effective_chat.id, f"{roles}{A(lang, 'tg_rules_cmds')}")


async def cmd_stat(update: Update, ctx):
    chat, user = update.effective_chat, update.effective_user
    lang = ctx_lang(update)
    g, w, s, roles = db.user_stats(user.id)
    if not g:
        return await reply(update, ctx, tr(lang, "stats_none"))
    t = tr(lang, "stats_me", name=html.escape(user.full_name or ""), g=g, w=w, pct=round(100 * w / g), s=s)
    rows = [tr(lang, "stats_row", icon=ICONS.get(r, "❔"), name=RTXT[lang].get(r, (r,))[0], g=rg, w=rw or 0)
            for r, rg, rw in roles]
    await reply(update, ctx, t + "\n\n" + tr(lang, "stats_roles") + "\n" + "\n".join(rows))


async def cmd_top(update: Update, ctx):
    chat = update.effective_chat
    lang = ctx_lang(update)
    if chat.type == "private":
        return await send(ctx.bot, chat.id, tr(lang, "group_only"))
    g = db.group_by_chat(chat.id)
    code = (g or {}).get("code") or ""
    if code and CFG.get("canon"):                           # guruh tugmasi olib boradigan stol (yagona stol yoki umumiy stol guruhi — umumiy stol)
        code = CFG["canon"](code) or code
    rows = db.table_top(code, chat.id)
    if not rows:
        return await send(ctx.bot, chat.id, tr(lang, "top_none"))
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    bd, tnow = db.badges_of(r[0] for r in rows), time.time()
    named = [(medals.get(i, f"{i}."), ("✦ " if bd.get(u, (0, 0))[0] > tnow else "") + html.escape(n or str(u)), w, g)
             for i, (u, n, w, g) in enumerate(rows, 1)]
    if RICH and await api(ctx.bot, "sendRichMessage", chat_id=chat.id,
                          rich_message={"html": top_html(lang, named, table_url(ctx.bot, g["code"]) if g else "")}):
        FEAT["rich"] += 1
        return
    FEAT["rich_err"] += 1 if RICH else 0
    lines = [tr(lang, "top_row", i=i, name=n, w=w, g=k) for i, n, w, k in named]
    await send(ctx.bot, chat.id, tr(lang, "top_head") + "\n\n" + "\n".join(lines))


def top_html(lang, rows, url=""):
    """Guruh reytingi — rich xabar: sarlavha, jadval va (havola bo'lsa) matn ichidagi yashil «Stolga o'tirish» tugmasi.
    rows: [(o'rin belgisi, ism — HTML uchun tozalangan, g'alabalar, o'yinlar)]."""
    head = "".join(f"<th>{html.escape(x)}</th>" for x in ("#", A(lang, "tg_top_name"), A(lang, "tg_top_wins"), A(lang, "tg_top_games")))
    body = "".join(f'<tr><td align="center">{i}</td><td>{n}</td><td align="right">{w}</td><td align="right">{g}</td></tr>' for i, n, w, g in rows)
    btn = (f'<tg-button-row align="center"><tg-button type="url" style="success" url="{html.escape(url, quote=True)}">'
           f'{html.escape(A(lang, "tg_sit_btn"))}</tg-button></tg-button-row>') if url else ""
    return f"<h3>{html.escape(A(lang, 'tg_top_title'))}</h3><table striped compact><tr>{head}</tr>{body}</table>{btn}"


async def cmd_lang(update: Update, ctx):
    chat = update.effective_chat
    lang = ctx_lang(update)
    if chat.type != "private" and not await is_admin(ctx.bot, chat.id, update.effective_user.id):
        return await send(ctx.bot, chat.id, tr(lang, "admin_only"))
    if len(CFG.get("langs", APP)) < 2:                      # bitta til yoqilgan — tanlash yo'q
        return await send(ctx.bot, chat.id, A(lang, "lang_only"))
    kb = Kb([[Btn(name, callback_data=f"l:{code}")] for code, name in LANG_NAMES.items() if code in CFG.get("langs", APP)])
    await send(ctx.bot, chat.id, tr(lang, "lang_q"), reply_markup=kb)


async def on_lang(update: Update, ctx):
    q = update.callback_query
    code = q.data.split(":")[1]
    chat = q.message.chat
    if code not in CFG.get("langs", APP):
        return await q.answer()
    if chat.type != "private" and not await is_admin(ctx.bot, chat.id, q.from_user.id):
        return await q.answer(tr(lang_of(chat.id), "admin_only"), show_alert=True)
    db.set_lang(q.from_user.id if chat.type == "private" else chat.id, code)
    await q.answer()
    await q.edit_message_text(tr(code, "lang_set"))


async def cmd_balance(update: Update, ctx):
    chat, user = update.effective_chat, update.effective_user
    lang = ctx_lang(update)
    inv = db.items_of(user.id)
    items = "\n".join(f"{ITEMS[k][0]} {ITEM_TXT[lang][k][0]} × {n}" for k, n in inv.items() if k in ITEMS)
    await reply(update, ctx, tr(lang, "balance", name=html.escape(user.full_name or ""), c=db.coins(user.id),
                                 items=items or tr(lang, "inv_empty")))


async def cmd_bonus(update: Update, ctx):
    chat, user = update.effective_chat, update.effective_user
    lang = ctx_lang(update)
    if db.claim_bonus(user.id, datetime.date.today().isoformat(), CFG["bonus"]):
        await reply(update, ctx, tr(lang, "bonus_ok", n=CFG["bonus"], c=db.coins(user.id)))
    else:
        await reply(update, ctx, tr(lang, "bonus_wait"))


async def cmd_give(update: Update, ctx):
    chat, user, msg = update.effective_chat, update.effective_user, update.effective_message
    lang = ctx_lang(update)
    reply = msg.reply_to_message if msg else None
    try:
        n = int(ctx.args[0]) if ctx.args else 0
    except ValueError:
        n = 0
    if not reply or not reply.from_user or reply.from_user.is_bot or n <= 0:
        return await send(ctx.bot, chat.id, tr(lang, "give_usage"))
    to = reply.from_user
    if to.id == user.id:
        return await send(ctx.bot, chat.id, tr(lang, "give_self"))
    if not db.transfer(user.id, to.id, n):
        return await send(ctx.bot, chat.id, tr(lang, "give_poor"))
    await send(ctx.bot, chat.id, tr(lang, "give_ok", a=link(user.id, user.full_name), b=link(to.id, to.full_name), n=n))


async def cmd_shop(update: Update, ctx):
    chat, bot = update.effective_chat, ctx.bot
    lang = ctx_lang(update)
    if chat.type == "private":
        await send(bot, chat.id, A(lang, "shop"), reply_markup=play_kb(lang))
    else:
        await send(bot, chat.id, tr(lang, "shop_private"),
                   reply_markup=Kb([[SBtn(tr(lang, "shop_btn"), "primary", url=f"https://t.me/{bot.username}")]]))


# ---------------------------------------------------------------- Telegram Stars (tanga, PRO, bezak)
def _parse(payload, uid):
    """'tur|nima|uid' → (tur, nima) yoki None. Narx va mukofotni meta.purchase belgilaydi."""
    parts = str(payload).split("|")
    if len(parts) != 3 or parts[2] != str(uid) or parts[0] not in ("prime", "gems", "coins", "pro", "cos"):
        return None
    return parts[0], parts[1]


def _what(lang, g):
    """To'lov nima uchun: sarlavha (hisob-faktura va minnatdorchilik xabari uchun)."""
    return (A(lang, "pay_title", n=g["coins"]) if "coins" in g else A(lang, "pay_title_pro", d=g["pro"]) if "pro" in g
            else A(lang, "pay_title_gems", n=g["gems"]) if "gems" in g else A(lang, "pay_title_cos"))


async def invoice_link(bot, uid, kind, arg, buy, lang):
    stars, g = buy
    title = _what(lang, g)
    return await bot.create_invoice_link(title=title, description=A(lang, "pay_desc"), payload=f"{kind}|{arg}|{uid}",
                                         provider_token="", currency="XTR", prices=[LabeledPrice(title, stars)])


async def on_precheckout(update: Update, ctx):
    q = update.pre_checkout_query
    uid = q.from_user.id
    ka = _parse(q.invoice_payload, uid)
    buy = meta.purchase(*ka, uid, admin=uid == CFG.get("admin")) if ka else None
    if buy and q.currency == "XTR" and q.total_amount == buy[0] and CFG["pay_enabled"](uid):
        await q.answer(ok=True)
    else:
        await q.answer(ok=False, error_message=A(lang_of(uid), "pay_off"))


async def on_payment(update: Update, ctx):
    msg, user = update.effective_message, update.effective_user
    sp = msg.successful_payment
    ka = _parse(sp.invoice_payload, user.id)
    lang = lang_of(user.id)
    if not ka or sp.currency != "XTR":
        log.warning("to'lov tanilmadi: %s %s", user.id, sp.invoice_payload)
        return
    kind, arg = ka
    buy = meta.purchase(kind, arg, user.id, admin=user.id == CFG.get("admin"))
    if not buy and kind == "cos" and cosmetics.price(arg):  # to'lov orasida bezak boshqa yo'l bilan olingan — tangasi qaytariladi
        buy = (sp.total_amount, {"coins": cosmetics.price(arg)})
    if not buy:
        log.warning("to'lov uchun mahsulot topilmadi: %s %s", user.id, sp.invoice_payload)
        return
    g = buy[1]
    if not db.add_payment(sp.telegram_payment_charge_id, user.id, sp.total_amount, g.get("coins", 0), g.get("gems", 0), g.get("pro", 0), kind):
        return                                              # shu to'lov allaqachon hisobga olingan
    meta.grant(user.id, g)
    log.info("to'lov: uid=%s %s⭐ → %s", user.id, sp.total_amount, g)
    try:
        CFG["on_paid"](user.id, g, sp.total_amount)
    except Exception:
        log.exception("on_paid")
    what = _what(lang, g) + (f" + 💎 {g['gems']}" if "pro" in g and g.get("gems") else "")
    await send(ctx.bot, msg.chat.id, A(lang, "pay_thanks", w=what))
    if CFG.get("admin") and CFG["admin"] != user.id:
        await send(ctx.bot, CFG["admin"], f"⭐ {sp.total_amount} Stars — {link(user.id, user.full_name)} ({html.escape(what)})\n"
                                          f"<code>{html.escape(sp.telegram_payment_charge_id)}</code>")


async def invite(bot, fid, name, code):
    """Do'stni stolga chaqirish: unga botdan tugmali xabar."""
    lang = lang_of(fid)
    await bot.send_message(fid, A(lang, "tg_invite", p=html.escape(name)), parse_mode=ParseMode.HTML, reply_markup=play_kb(lang, code))


def gather_text(lang, name, n, title=""):
    text = A(lang, "tg_gather1", p=html.escape(name)) if n < 2 else A(lang, "tg_gather", p=html.escape(name), n=n - 1)
    return (f"📍 <b>{html.escape(title)}</b>\n" if title else "") + text


async def gather(bot, uids, name, n, silent=False, code="", title=""):
    """«Stol yig'ilyapti» xabari — faqat ilovada rozilik berganlarga. Botni to'xtatganlarning roziligi o'chiriladi.
    code — qaysi stol (rayon yoki guruh stoli): tugma aynan shu stolga olib boradi; bo'sh — umumiy stol."""
    sent = 0
    for uid in uids:
        lang = lang_of(uid)
        try:
            await bot.send_message(uid, gather_text(lang, name, n, title) + "\n\n" + A(lang, "tg_gather_off"), parse_mode=ParseMode.HTML,
                                   reply_markup=play_kb(lang, code=code) if code else play_kb(lang, quick=True),
                                   disable_notification=silent)
            sent += 1
        except Forbidden:
            db.set_notify(uid, False)
        except TelegramError as e:
            log.warning("gather %s: %s", uid, e)
        await asyncio.sleep(0.06)
    return sent


async def prime_gather(bot, uids, n, need, silent=False):
    """«Prime stoli yig'ilyapti» — Prime o'yinchilarga (tugma to'g'ri Prime navbatiga olib boradi)."""
    sent = 0
    for uid in uids:
        lang = lang_of(uid)
        try:
            await bot.send_message(uid, A(lang, "tg_prime_gather", n=n, m=need) + "\n\n" + A(lang, "tg_gather_off"), parse_mode=ParseMode.HTML,
                                   reply_markup=play_kb(lang, code="PRIME"), disable_notification=silent)
            sent += 1
        except Forbidden:
            db.set_notify(uid, False)
        except TelegramError as e:
            log.warning("prime_gather %s: %s", uid, e)
        await asyncio.sleep(0.06)
    return sent


def _tour_table(parts, limit=17):
    """Turnir jadvali matni: o'rin, rayon, vakil, turnir Elo'si."""
    import regions
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    rows = [p for p in parts if p.get("active")] or [p for p in parts if not p.get("reserve")]
    return "\n".join(f"{medals.get(i, str(i) + '.')} <b>{html.escape(regions.name(p['district']))}</b> — {html.escape(p['name'] or '')} · {p['elo']}"
                     for i, p in enumerate(rows[:limit], 1))


def vote_rows(tid, district):
    """Guruhdagi ovoz berish tugmalari: shu rayon talabanlari (ism va hozirgi ovozlar soni)."""
    import tour
    return [[Btn(f"🗳 {(name or str(uid))[:28]} — {votes}", callback_data=f"tv:{tid}:{uid}")] for uid, name, _, votes, _, _ in tour.candidates(tid, district)][:8]


async def on_tour_vote(update: Update, ctx):
    """Guruhdagi «🗳 Ism» tugmasi: ovoz yoziladi (qoidalar ilovadagidek: o'z rayoni, shu oyda yetarli o'yin), tugmalardagi sonlar yangilanadi."""
    import tour
    q, user = update.callback_query, update.effective_user
    lang = lang_of(user.id)
    try:
        _, tid, cand = q.data.split(":")
        tid, cand = int(tid), int(cand)
    except ValueError:
        return await q.answer()
    t, u = tour.get(tid), db.get_user(user.id)
    if not u:                                               # botni hali ochmagan — avval ilovaga kirishi kerak
        return await q.answer(A(lang, "tg_tour_open_first"), show_alert=True)
    why = tour.vote(t, u, cand) if t else "tour_closed"
    if why:
        return await q.answer(A(lang, why, n=tour.NOM_GAMES, v=tour.VOTE_GAMES), show_alert=True)
    await q.answer(A(lang, "tour_vote_ok"))
    try:
        url = q.message.reply_markup.inline_keyboard[-1][0].url
        await q.edit_message_reply_markup(Kb(vote_rows(tid, u["district"]) + [[SBtn(A(lang_of(q.message.chat.id), "tg_tour_btn"), "primary", url=url)]]))
    except (TelegramError, AttributeError, IndexError):
        pass


async def tour_note(bot, kind, t, chats, extra, parts):
    """Turnir e'loni: rasmiy rayon guruhlariga (tugma ilovadagi «Turnir» oynasini ochadi) va kerak bo'lsa vakillarning o'ziga."""
    q = "startapp=TOUR" if CFG.get("main_app") else "start=r_TOUR"
    table = _tour_table(parts) if parts else ""
    for chat in chats:
        lang = lang_of(chat)
        text = A(lang, "tg_tour_" + kind, n=extra.get("round", t["round"]), k=extra.get("tables", 1)) + (("\n\n" + table) if table and kind != "lock" else "")
        if t.get("test"):
            text = "🧪 " + text
        rows = [[SBtn(A(lang, "tg_tour_btn"), "primary", url=f"https://t.me/{bot.username}?{q}")]]
        if kind == "vote":                                  # ovoz berish — guruhning o'zida: shu rayon talabanlari tugma bo'lib chiqadi
            g = db.group_by_chat(chat)
            vr = vote_rows(t["id"], g["district"]) if g and g["district"] else []
            if vr:
                text += "\n\n" + A(lang, "tg_tour_vote_here")
                rows = vr + rows
        try:
            await bot.send_message(chat, text, parse_mode=ParseMode.HTML, disable_notification=kind in ("rdone", "round"),
                                   reply_markup=Kb(rows))
        except TelegramError as e:
            log.warning("turnir e'loni %s: %s", chat, e)
        await asyncio.sleep(0.06)
    if kind in ("lock", "round"):                           # vakillarning o'ziga: tayyorlikni bosish / stolga kirish
        for uid in extra.get("uids", []):
            lang = lang_of(uid)
            try:
                await bot.send_message(uid, A(lang, "tg_tour_rep" if kind == "lock" else "tg_tour_go", n=extra.get("round", t["round"])),
                                       parse_mode=ParseMode.HTML, reply_markup=play_kb(lang, code="TOUR"))
            except TelegramError:
                pass
            await asyncio.sleep(0.06)


def tour_when(ts, lang):
    """Turnir vaqti (Toshkent): («28-noyabr, shembi», «18:00»)."""
    d = datetime.datetime.utcfromtimestamp(ts + 5 * 3600)
    return f"{d.day}-{A(lang, 'cal_months').split(',')[d.month - 1]}, {A(lang, 'cal_wdays').split(',')[d.weekday()]}", d.strftime("%H:%M")


def prize_text(lang, pz):
    """Sovrin qatori: «+7 kún Prime, +50 💎, +500 teńge». pz: [Prime kuni, olmos, tanga]."""
    d, g, c = (list(pz) + [0, 0, 0])[:3]
    return ", ".join(x for x in (A(lang, "pz_prime", d=d) if d else "", A(lang, "pz_gems", g=g) if g else "", A(lang, "pz_coins", c=c) if c else "") if x)


async def tour_open_note(bot, kind, t, chats, uids, extra):
    """Ochiq turnir xabarlari. Guruhlarga: ariza ochildi, sana, boshlandi, natija. Arizachilarning o'ziga: sana, eslatmalar, boshlanish,
    natija va sovrin. kind: open | date | remind_day | remind_hour | remind_soon | start | done | skip | full (faqat bot egasiga)."""
    q = "startapp=TOUR" if CFG.get("main_app") else "start=r_TOUR"
    mark = "🧪 " if t.get("test") else ""

    def args(lang):
        day, a = tour_when(t["t_start"], lang) if t["t_start"] else ("", "")
        return dict(d=day, a=a, b=tour_when(t["t_end"] - 60, lang)[1] if t["t_end"] else "", c=tour_when(t["t_lock"], lang)[1] if t["t_lock"] else "", m=t["need"])
    table = extra.get("table", []) if kind == "done" else []
    for chat in chats:
        lang = lang_of(chat)
        text = mark + A(lang, "tg_to_" + kind, **args(lang))
        if kind == "done":
            text += "\n\n" + "\n".join(f"{'🥇🥈🥉'[r['place'] - 1] if r['place'] <= 3 else str(r['place']) + '.'} {html.escape(r['name'] or '')} — {r['elo']}"
                                        for r in table[:10])
        try:
            await bot.send_message(chat, text, parse_mode=ParseMode.HTML, reply_markup=Kb([[SBtn(A(lang, "tg_tour_btn"), "primary", url=f"https://t.me/{bot.username}?{q}")]]))
        except TelegramError as e:
            log.warning("ochiq turnir e'loni %s: %s", chat, e)
        await asyncio.sleep(0.06)
    rows = {r["uid"]: r for r in table}
    prize = extra.get("prize", {}) if kind == "done" else {}
    for uid in dict.fromkeys(list(uids) + [u for u in prize if u not in rows]):
        lang = lang_of(uid)
        if kind == "done":
            r, pz = rows.get(uid), prize.get(uid)
            if r:
                text = A(lang, "tg_to_done_me", p=r["place"], e=r["elo"], g=r["games"]) + (("\n\n" + A(lang, "tg_to_prize", z=prize_text(lang, pz))) if pz else "")
            elif pz:                                        # turnirda o'ynamagan (yoki kam o'ynagan), lekin do'st chaqirgani uchun mukofot olgan
                text = A(lang, "tg_to_done_ref", z=prize_text(lang, pz))
            else:
                continue
        elif kind == "full":
            text = A(lang, "tg_to_full", n=extra.get("n", 0), d=" ".join(tour_when(extra["suggest"], lang)))
        else:
            text = A(lang, "tg_to_" + kind, **args(lang))
        kb = Kb([[Btn("⚙️ Paneldi ashıw", web_app=WebAppInfo(url=CFG["url"] + "/?panel=1"))]]) if kind == "full" else play_kb(lang, code="TOUR")
        try:
            await bot.send_message(uid, mark + text, parse_mode=ParseMode.HTML, reply_markup=kb)
        except TelegramError:
            pass                                            # botni ochmagan yoki to'xtatgan — ilovada baribir ko'radi
        await asyncio.sleep(0.06)


_feed = {}                                                  # guruh → (jonli holat xabari raqami, u yuborilgan vaqt)
_feed_new = {}                                              # guruh → oxirgi marta bildirishnoma bilan yangi holat xabari yuborilgan vaqt


async def group_feed(bot, chat_id, players, playing, left, bots, code, new_gap):
    """Guruhdagi jonli holat: stolda kimlar o'tirgani / o'yin boshlangani. Bitta xabar: yig'ilish boshida yuboriladi, keyin tahrirlanadi.
    players: [(ism, Prime'mi)]. Yangi xabar bildirishnoma bilan — new_gap soniyada ko'pi bilan bir marta (qolgani ovozsiz)."""
    lang = lang_of(chat_id)
    names = "\n".join(f"• {'✦ ' if pro else ''}{html.escape(n)}" for n, pro in players[:16])
    if playing:
        text = A(lang, "tg_feed_game", n=len(players)) + (A(lang, "tg_feed_bots", b=bots) if bots else "") + "\n" + names + "\n\n" + A(lang, "tg_feed_next")
    else:
        text = A(lang, "tg_feed_lobby", n=len(players)) + "\n" + names + ("\n\n" + A(lang, "tg_feed_left", s=left) if left else "")
    cur = _feed.get(chat_id)
    if cur:
        try:
            await bot.edit_message_text(text, chat_id=chat_id, message_id=cur[0], parse_mode=ParseMode.HTML, reply_markup=table_kb(bot, lang, code))
            return cur[0]
        except TelegramError as e:
            if "not modified" in str(e).lower():
                return cur[0]
            _feed.pop(chat_id, None)                        # xabar o'chirilgan — yangisi yuboriladi
    loud = time.time() - _feed_new.get(chat_id, 0) >= new_gap
    m = await group_note(bot, chat_id, text, code=code, silent=not loud)
    if m:
        _feed[chat_id] = (m.message_id, time.time())
        if loud:
            _feed_new[chat_id] = time.time()
    return m.message_id if m else None


async def group_note(bot, chat_id, text, code=None, silent=True):
    """Botning guruhdagi «holat» xabari (stol yig'ilyapti / o'yin natijasi): har yangisi avvalgisining o'rniga keladi — guruh bot
    xabarlariga to'lib ketmasin. code berilsa — «Stolga o'tirish» tugmasi bilan. Bot guruhdan chiqarilgan bo'lsa, guruh nofaol bo'ladi."""
    _feed.pop(chat_id, None)                                # bu xabar jonli holat xabarining o'rnini egallaydi
    g = db.group_by_chat(chat_id)
    try:
        m = await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, disable_notification=silent,
                                   reply_markup=table_kb(bot, lang_of(chat_id), code) if code else None)
    except Forbidden:
        if g:
            db.group_set(chat_id, active=0)
        return None
    if g:
        if g["note_id"]:
            try:
                await bot.delete_message(chat_id, g["note_id"])
            except TelegramError:
                pass
        db.group_set(chat_id, note_id=m.message_id, note_t=int(time.time()), note_code=_table_of(code))
    return m


def _table_of(code):
    """Tugmadagi kod qaysi stolga olib boradi ('' — tugmasiz xabar)."""
    return ((CFG.get("canon") or (lambda c: c))(code) or code) if code else ""


async def notes_fix(bot):
    """Rasmiy rayon guruhlaridagi eskirgan «Stolga o'tirish» tugmalari. Botning guruhdagi oxirgi holat xabari boshqa stolga olib borsa
    (stollar ajratilishidan oldin yozilgan — umumiy stolga), qaysi stolga olib borishi noma'lum bo'lsa (eski xabar) yoki guruhda tugma
    umuman bo'lmasa — o'rniga shu guruh stolining tugmasi bilan yangi xabar yoziladi (ovozsiz; eskisi o'chiriladi). Natija: nechta
    guruh yangilangani."""
    n = 0
    for g in db.groups_all(official=True):
        want, have = _table_of(g["code"]), g.get("note_code")
        if have == want or (have == "" and g["pin_id"]) or (have is None and not g["note_id"] and g["pin_id"]):
            continue                                        # tugma to'g'ri stolga olib boradi (yoki tugmasiz natija xabari, tepada qadalgan tugma bor)
        chat = g["chat_id"]
        try:
            m = await group_note(bot, chat, A(lang_of(chat), "tg_rayon_pin", d=html.escape(regions.name(g["district"]))), code=g["code"])
            n += 1 if m else 0
        except TelegramError as e:
            log.warning("guruh tugmasi %s: %s", chat, e)
        await asyncio.sleep(0.3)
    return n


async def gather_group(bot, g, name, n):
    """«Stol yig'ilyapti» — guruhning o'ziga (tugma shu guruh stoliga olib boradi)."""
    return await group_note(bot, g["chat_id"], gather_text(lang_of(g["chat_id"]), name, n), code=g["code"], silent=False)


async def cmd_paysupport(update: Update, ctx):
    await send(ctx.bot, update.effective_chat.id, A(ctx_lang(update), "pay_support"))


async def cmd_refund(update: Update, ctx):
    """Bot egasi uchun: /refund <to'lov identifikatori> — Stars'ni qaytaradi va tangani qaytarib oladi."""
    chat, user = update.effective_chat, update.effective_user
    if not CFG.get("admin") or user.id != CFG["admin"] or chat.type != "private":
        return
    cid = ctx.args[0] if ctx.args else ""
    row = db.get_payment(cid)
    if not row:
        tot = db.pay_totals()
        return await send(ctx.bot, chat.id, f"Qollanıw: <code>/refund tólem_id</code>\nJámi tólemler: {tot[0]} dana, {tot[1]} ⭐")
    if row[3]:
        return await send(ctx.bot, chat.id, "Bul tólem aldın qaytarılǵan.")
    try:
        await ctx.bot.refund_star_payment(user_id=row[0], telegram_payment_charge_id=cid)
    except TelegramError as e:
        return await send(ctx.bot, chat.id, f"Qaytarıp bolmadı: {html.escape(str(e))}")
    db.refund_payment(cid)
    await send(ctx.bot, chat.id, f"✅ {row[1]} ⭐ qaytarıldı, {row[2]} teńge qaytarıp alındı.")


# ---------------------------------------------------------------- bot egasi: holat, chetlatish, shikoyatlar
# ---------------------------------------------------------------- guruhni toza saqlash
# Bot admin bo'lgan guruhlarda: «qo'shildi / chiqdi» xizmat xabarlari va reklama (boshqa guruh/kanal/bot havolalari, kanaldan
# uzatilgan postlar) o'chiriladi. Guruh adminlari va bot egasiga tegilmaydi. GROUP_CLEAN=0 bilan o'chiriladi.
GROUP_CLEAN = os.environ.get("GROUP_CLEAN", "1") != "0"
LINK_RE = re.compile(r"(?:https?://|www\.|t\.me/|telegram\.(?:me|dog)/|tg://|joinchat|\b[\w-]+\.(?:com|net|org|ru|uz|kz|io|me|xyz|top|club|online|site|shop|app|link|gg)\b)", re.I)
BOT_MENTION_RE = re.compile(r"@(\w{3,}bot)\b", re.I)
_admins = {}                                                # guruh → (adminlar, olingan vaqt)
CLEANED = {"service": 0, "ads": 0}
_ad_told = {}                                               # odam → reklamasi o'chirilgani oxirgi marta aytilgan vaqt


async def _is_admin(bot, chat_id, uid):
    """Guruh admini yoki bot egasimi (ro'yxat 10 daqiqa keshlanadi)."""
    if uid == CFG.get("admin"):
        return True
    ids, t = _admins.get(chat_id, (None, 0))
    if ids is None or time.time() - t > 600:
        try:
            ids = {m.user.id for m in await bot.get_chat_administrators(chat_id)}
        except TelegramError:
            ids = ids or set()
        _admins[chat_id] = (ids, time.time())
    return uid in ids


def is_ad(msg, own=()):
    """Xabar reklamami: havola (o'zimizniki emas), boshqa botga ishora, kanal/guruhdan uzatilgan post yoki boshqa bot orqali yuborilgan xabar.
    own — ruxsat etilgan nomlar (o'z botimiz, shu guruhning havolasi)."""
    text = (getattr(msg, "text", None) or getattr(msg, "caption", None) or "")
    low = text.lower()
    for o in own:                                           # o'z havolamiz: https:// bilan ham, ?startapp=... dumi bilan ham
        if o:
            o = re.escape(o.lower())
            low = re.sub(r"(?:https?://)?(?:www\.)?(?:t\.me|telegram\.(?:me|dog))/" + o + r"(?!\w)[\w/?=&%-]*|@" + o + r"(?!\w)", " ", low)
    ents = list(getattr(msg, "entities", None) or ()) + list(getattr(msg, "caption_entities", None) or ())
    for e in ents:
        if e.type == "text_link" and not any(o and o.lower() in (e.url or "").lower() for o in own):
            return True
    if LINK_RE.search(low) or BOT_MENTION_RE.search(low):
        return True
    fo = getattr(msg, "forward_origin", None)
    if fo is not None and getattr(fo, "type", "") in ("channel", "chat"):
        return True
    via = getattr(msg, "via_bot", None)
    if via is not None and (via.username or "").lower() not in [o.lower() for o in own if o]:
        return True
    kb = getattr(msg, "reply_markup", None)                 # boshqa o'yin botlarining tugmali xabarlari
    return bool(kb and via is None and getattr(getattr(msg, "from_user", None), "is_bot", False))


async def on_group_service(update: Update, ctx):
    """«Qo'shildi / chiqdi» xizmat xabarlari: a'zolik hisobi yangilanadi (rayon guruhiga qo'shilish sharti) va xabar o'chiriladi."""
    msg = update.effective_message
    if msg is None or msg.chat.type not in ("group", "supergroup"):
        return
    cb = CFG.get("on_member")
    joined = [u for u in (getattr(msg, "new_chat_members", None) or ()) if not u.is_bot]
    if cb:
        try:
            for u in joined:
                cb(msg.chat.id, u.id, True)
            if msg.left_chat_member is not None and not msg.left_chat_member.is_bot:
                cb(msg.chat.id, msg.left_chat_member.id, False)
        except Exception:
            log.exception("on_member")
    if GROUP_CLEAN:
        try:
            await msg.delete()
            CLEANED["service"] += 1
        except TelegramError:
            pass                                            # o'chirish huquqi yo'q
    for u in joined[:5]:
        await welcome(ctx.bot, msg.chat, u)


_welcomed = {}                                              # (guruh, odam) → oxirgi salom vaqti


async def welcome(bot, chat, user):
    """Rasmiy rayon guruhiga yangi kirgan odam: faqat o'zi ko'radigan salom va «Stolga o'tirish» tugmasi; shu guruhdagi tegi qo'yiladi.
    Bir odamga bir guruhda sutkasiga bir marta (chiqib-kirib takrorlamasin)."""
    g = db.group_by_chat(chat.id)
    if not g or not g["official"]:
        return False
    try:
        await tag_member(bot, g, user.id)
    except Exception:
        log.exception("teg (yangi a'zo)")
    key, now = (chat.id, user.id), time.time()
    if not WELCOME or now - _welcomed.get(key, 0) < 86400:
        return False
    _welcomed[key] = now
    lang = lang_of(chat.id)
    ok = await whisper(bot, chat.id, user.id, A(lang, "tg_welcome", name=html.escape(getattr(user, "first_name", "") or ""),
                                                d=html.escape(regions.name(g["district"]))), reply_markup=table_kb(bot, lang, g["code"]))
    FEAT["welcome"] += 1 if ok else 0
    return ok


async def on_group_message(update: Update, ctx):
    """Guruhdagi oddiy xabar: reklama bo'lsa (va muallifi admin bo'lmasa) o'chiriladi."""
    msg, user = update.effective_message, update.effective_user
    if msg is None or user is None or msg.chat.type not in ("group", "supergroup"):
        return
    if "community_chat_joined" in (getattr(msg, "api_kwargs", None) or {}):    # jamoa («Сообщество») ro'yxatidan qo'shildi — kutubxona
        if not user.is_bot:                                 # buni xizmat xabari deb tanimaydi: a'zolik hisobi va salom shu yerda
            if CFG.get("on_member"):
                try:
                    CFG["on_member"](msg.chat.id, user.id, True)
                except Exception:
                    log.exception("on_member")
            if GROUP_CLEAN:
                try:
                    await msg.delete()
                    CLEANED["service"] += 1
                except TelegramError:
                    pass
            await welcome(ctx.bot, msg.chat, user)
        return
    if not GROUP_CLEAN:
        return
    if user.id == ctx.bot.id or getattr(msg, "sender_chat", None) is not None and msg.sender_chat.id == msg.chat.id:
        return                                              # botning o'zi yoki guruh nomidan yozgan (anonim) admin
    if not is_ad(msg, own=(ctx.bot.username, getattr(msg.chat, "username", None))):
        return
    if await _is_admin(ctx.bot, msg.chat.id, user.id):
        return
    try:
        await msg.delete()
        CLEANED["ads"] += 1
        log.info("reklama o'chirildi: guruh %s, muallif %s", msg.chat.id, user.id)
    except TelegramError:
        return
    if time.time() - _ad_told.get(user.id, 0) > 60:         # sababi faqat muallifning o'ziga aytiladi (daqiqada ko'pi bilan bir marta)
        _ad_told[user.id] = time.time()
        await whisper(ctx.bot, msg.chat.id, user.id, A(lang_of(msg.chat.id), "tg_ad_removed"))


# ---------------------------------------------------------------- a'zo tegi (guruhda ism yonidagi yozuv)
# Rasmiy rayon guruhida bot har o'yinchiga teg qo'yadi: shu rayonning haftalik 1–3-o'rni («Hápte jeńimpazı» …), qolganlarga — liga va
# reyting («Altın · 812»). Hisobga olingan o'yini yo'q odam tegsiz. Teg faqat oddiy a'zoga qo'yiladi (adminlarga Telegram ruxsat
# bermaydi) va botda «teglarni boshqarish» huquqi bo'lishi kerak. Oxirgi qo'yilgan teg bazada — o'zgarmagan bo'lsa Telegramga so'rov ketmaydi.
TAG_MAX = 16                                                # Telegram chegarasi; emoji mumkin emas
_tag_skip = {}                                              # (guruh, odam) → shu vaqtgacha urinilmaydi (a'zo emas va h.k.)
_tag_off = {}                                               # guruh → shu vaqtgacha urinilmaydi (botda huquq yo'q)


def tag_text(lang, u, place=0):
    if place in (1, 2, 3):
        return A(lang, f"tg_tag_w{place}")[:TAG_MAX]
    if not u or not u.get("rated"):
        return ""
    return A(lang, "tg_tag_lg", l=A(lang, "lg_" + meta.league(u["rating"])), r=u["rating"])[:TAG_MAX]


async def tag_apply(bot, chat_id, uid, tag, top=0):
    """Tegni Telegramda o'rnatadi (bazadagidan farq qilsa). True — teg joyida."""
    now = time.time()
    if not TAGS or _tag_off.get(chat_id, 0) > now or _tag_skip.get((chat_id, uid), 0) > now:
        return False
    cur = db.tag_get(chat_id, uid)
    if cur == tag:
        return True
    if not tag and not cur:                                 # bot qo'ymagan tegga tegilmaydi (adminlar qo'lda qo'ygan bo'lishi mumkin)
        return True
    fn, raw = getattr(bot, "set_chat_member_tag", None), getattr(bot, "do_api_request", None)
    if fn is None and raw is None:
        return False
    if await _is_admin(bot, chat_id, uid):                  # adminga teg qo'yib bo'lmaydi — qayta urinilmasin deb bo'sh yoziladi
        db.tag_set(chat_id, uid, "", 0)
        return False
    try:
        if fn is not None:
            await fn(chat_id=chat_id, user_id=uid, tag=tag)
        else:
            await raw("setChatMemberTag", api_kwargs={"chat_id": chat_id, "user_id": uid, "tag": tag})
    except TelegramError as e:
        FEAT["tag_err"] += 1
        low = str(e).lower()
        if isinstance(e, RetryAfter) or (isinstance(e, NetworkError) and not isinstance(e, BadRequest)):
            _tag_skip[(chat_id, uid)] = now + 300           # vaqtinchalik (tarmoq, vaqt tugadi, cheklov) — 5 daqiqadan keyin qayta uriniladi
            log.info("teg %s: %s (vaqtinchalik)", chat_id, e)
        elif "not enough rights" in low or "admin_required" in low or "can_manage_tags" in low:
            _tag_off[chat_id] = now + 3600                  # botga huquq berilmagan — bir soatdan keyin qayta ko'riladi
            log.warning("teg: %s guruhida botda huquq yo'q (%s)", chat_id, e)
        else:
            _tag_skip[(chat_id, uid)] = now + 6 * 3600      # guruhda emas / qo'yib bo'lmaydi
            if cur is None:
                db.tag_set(chat_id, uid, "", 0)             # «urinib ko'rildi» — navbatdagilarga yo'l ochiladi; guruhga qo'shilsa qayta qo'yiladi
            log.info("teg %s: %s", chat_id, e)
        return False
    db.tag_set(chat_id, uid, tag, top)
    FEAT["tag"] += 1
    return True


async def tag_member(bot, g, uid, top=None):
    """Bitta odamning shu rasmiy guruhdagi tegi (rayoni boshqa bo'lsa — tegsiz). top — rayonning haftalik uchligi (berilmasa bazadan)."""
    u = db.get_user(uid)
    if not u or u.get("district") != g["district"]:
        return await tag_apply(bot, g["chat_id"], uid, "") if db.tag_get(g["chat_id"], uid) else False
    top = db.week_top(g["district"], meta.week_id()) if top is None else top
    place = top.index(uid) + 1 if uid in top else 0
    return await tag_apply(bot, g["chat_id"], uid, tag_text(lang_of(g["chat_id"]), u, place), place)


async def tags_group(bot, g, uids=()):
    """Guruhning teglari: berilgan o'yinchilar + hozirgi haftalik uchlik + avval o'rin tegi olganlar (o'rnidan tushgan bo'lsa almashadi)."""
    top, n = db.week_top(g["district"], meta.week_id()), 0
    for uid in dict.fromkeys(list(uids) + top + db.tag_tops(g["chat_id"])):
        n += 1 if await tag_member(bot, g, uid, top) else 0
        await asyncio.sleep(0.05)
    return n


async def tags_sync(bot, uids):
    """O'yin tugadi: shu o'yinchilarning o'z rayon guruhidagi teglari yangilanadi. Qaytaradi: nechta teg joyida."""
    if not TAGS or not bot:
        return 0
    by = {}
    for uid in uids:
        u = db.get_user(uid) if uid and uid > 0 else None
        g = db.district_group(u.get("district") or 0) if u else None
        if g:
            by.setdefault(g["chat_id"], (g, []))[1].append(uid)
    n = 0
    for g, ids in by.values():
        try:
            n += await tags_group(bot, g, ids)
        except Exception:
            log.exception("teglar %s", g["chat_id"])
    return n


async def tags_sweep(bot, backlog=60):
    """Davriy tekshiruv: har rasmiy guruhda haftalik uchlik (hafta almashganda o'rin teglari tushadi) va hali teg qo'yib ko'rilmagan
    o'yinchilarning bir qismi (bir yo'la hammasi emas — Telegram cheklovlariga tushmaslik uchun)."""
    if not TAGS or not bot:
        return 0
    n = 0
    for g in db.groups_all(official=True):
        try:
            n += await tags_group(bot, g)
        except Exception:
            log.exception("teglar %s", g["chat_id"])
    return n + await tags_sync(bot, db.tag_backlog(backlog))


async def tags_loop(bot):
    await asyncio.sleep(60)
    while True:
        try:
            await tags_sweep(bot)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("teglar (davriy)")
        await asyncio.sleep(TAG_SWEEP)


# ---------------------------------------------------------------- mehmon rejimi
# Bot a'zo bo'lmagan istalgan chatda kimdir @bot deb yozsa (yoki bot xabariga javob bersa) — bot o'sha chatga bitta javob yoza oladi:
# yozgan odamning do'st chaqirish havolasi bilan rasmli taklif kartasi. Chatning boshqa xabarlari botga ko'rinmaydi.
_guest_at = {}                                              # odam → oxirgi mehmon javobi vaqti (20 soniyada bir marta)


async def on_guest(update: Update, ctx):
    gm = getattr(update, "guest_message", None)
    if not GUEST or gm is None:
        return
    qid, frm = getattr(gm, "guest_query_id", None), getattr(gm, "from_user", None)
    uid = getattr(frm, "id", None)
    if not qid or not uid or frm.is_bot or time.time() - _guest_at.get(uid, 0) < 20:
        return
    _guest_at[uid] = time.time()
    lang, me = lang_of(uid), ctx.bot.username
    url = f"https://t.me/{me}?" + (f"startapp=ref{uid}" if CFG.get("main_app") else f"start=ref{uid}")
    if await api(ctx.bot, "answerGuestQuery", guest_query_id=qid, result=card(lang, "ref", url, frm.first_name or "", rid="guest").to_dict()):
        FEAT["guest"] += 1


# ---------------------------------------------------------------- viktorina (bot egasi yuboradi)
# /viktorina (shaxsiy chatda, faqat bot egasi): navbatdagi savol egasining o'ziga haqiqiy viktorina bo'lib keladi (guruhlar qanday
# ko'rishini ko'radi), ostida «rayon guruhlariga yuborish» va «boshqa savol» tugmalari. Bot o'zicha hech qachon yubormaydi.
_quiz_sent = set()                                          # (savol, kun) — tugma ikki marta bosilsa takror yuborilmaydi


async def quiz_send(bot, chat_id, i, lang, silent=True, reward=False):
    """Viktorina savolini yuboradi. reward — mukofotli ko'rinish (guruhlar uchun): ovoz ochiq (kim to'g'ri topganini bot biladi),
    bir sutkadan keyin o'zi yopiladi, tavsifida mukofot yozilgan; so'rovnoma bazaga yoziladi (javob kelganda tanga berish uchun)."""
    q = quiz.BANK[i % len(quiz.BANK)]
    alang = lang if lang in APP else "kaa"
    lang = lang if lang in q["q"] else "kaa"
    kw = dict(chat_id=chat_id, question=q["q"][lang], options=[{"text": o} for o in q["o"][lang]], type="quiz", is_anonymous=not reward,
              correct_option_ids=q["ok"], explanation=q["why"][lang], disable_notification=silent)
    if len(q["ok"]) > 1:                                    # bir nechta to'g'ri javobli savol (Bot API 9.6)
        kw["allows_multiple_answers"] = True
    if reward:
        kw.update(open_period=86400, description=A(alang, "tg_quiz_desc", n=meta.QUIZ_COINS))
    r = await api(bot, "sendPoll", **kw)
    if reward and isinstance(r, dict) and (r.get("poll") or {}).get("id"):
        db.quiz_poll_add(r["poll"]["id"], i % len(quiz.BANK), chat_id)
    return bool(r)


async def quiz_all(bot, i, silent=True):
    """Savolni barcha rasmiy rayon guruhlariga yuboradi (mukofotli). Qaytaradi: nechta guruhga ketdi."""
    ok = 0
    for g in db.groups_all(official=True):
        ok += 1 if await quiz_send(bot, g["chat_id"], i, lang_of(g["chat_id"]), silent=silent, reward=QUIZ_REWARD) else 0
        await asyncio.sleep(0.3)
    FEAT["quiz"] += ok
    db.set_setting("quiz_next", (i + 1) % len(quiz.BANK))
    return ok


async def quiz_daily(bot):
    """Kunlik viktorina (server belgilangan soatda chaqiradi): navbatdagi savol barcha rasmiy rayon guruhlariga."""
    return await quiz_all(bot, int(db.setting("quiz_next", 0) or 0) % len(quiz.BANK), silent=QUIZ_SILENT)


_quiz_told = {}                                             # botga kirmagan odamga «avval botga kiring» bir marta aytiladi


async def on_poll_answer(update: Update, ctx):
    """Guruh viktorinasiga javob (ochiq ovoz): to'g'ri topgan o'yinchiga tanga — bir savolga bir marta; natija faqat o'ziga ko'rinadigan
    xabar bilan aytiladi. Botga hali kirmagan odamga tanga yozilmaydi — kirish taklif qilinadi."""
    pa = getattr(update, "poll_answer", None)
    user = getattr(pa, "user", None)
    if not QUIZ_REWARD or pa is None or user is None or user.is_bot:
        return
    rec = db.quiz_poll(pa.poll_id)
    if not rec or time.time() - (rec[2] or 0) > 86400 + 600:
        return
    i, chat_id, _ = rec
    if sorted(pa.option_ids or ()) != quiz.BANK[i % len(quiz.BANK)]["ok"]:
        return
    lang, n = lang_of(chat_id), meta.QUIZ_COINS
    if not db.get_user(user.id):
        if user.id not in _quiz_told:
            _quiz_told[user.id] = time.time()
            await whisper(ctx.bot, chat_id, user.id, A(lang, "tg_quiz_join", n=n),
                          reply_markup=Kb([[SBtn(A(lang, "tg_play_btn"), "success", url=f"https://t.me/{ctx.bot.username}")]]))
        return
    if not db.quiz_win(pa.poll_id, user.id):
        return
    db.add_coins(user.id, n)
    FEAT["quiz_win"] += 1
    if CFG.get("on_coins"):
        try:
            CFG["on_coins"](user.id, n, "quiz_got")
        except Exception:
            log.exception("on_coins")
    await whisper(ctx.bot, chat_id, user.id, A(lang, "tg_quiz_ok", n=n))


async def quiz_preview(bot, chat_id, i):
    i %= len(quiz.BANK)
    if not await quiz_send(bot, chat_id, i, CFG["lang"], silent=False):
        return await send(bot, chat_id, "Viktorinanı jiberip bolmadı (Telegram qabıllamadı). Jurnaldı qarań.")
    n = len(db.groups_all(official=True))
    kb = Kb([[SBtn(f"📤 {n} rayon gruppasına jiberiw", "success", callback_data=f"qz:s:{i}")],
             [Btn("➡️ Basqa soraw", callback_data=f"qz:n:{i}")]])
    auto = f"Avtomat jiberiw: hár kúni {CFG['quiz_at']} da (gezektegi soraw)." if CFG.get("quiz_at") else "Avtomat jiberiw óshik."
    prize = f" Gruppada durıs juwapqa +{meta.QUIZ_COINS} teńge beriledi (dawıs ashıq boladı)." if QUIZ_REWARD else ""
    await send(bot, chat_id, f"❓ <b>Viktorina — {i + 1}/{len(quiz.BANK)}-soraw</b>\n\nJoqarıdaǵı soraw gruppalarǵa baradı.{prize}\n{auto}\n"
               f"Házir qolda jiberiw — tómendegi túyme (dawıssız).", reply_markup=kb)


async def cmd_quiz(update: Update, ctx):
    if not _owner(update):
        return
    try:
        i = int(ctx.args[0]) - 1 if ctx.args else int(db.setting("quiz_next", 0) or 0)
    except ValueError:
        i = 0
    await quiz_preview(ctx.bot, update.effective_chat.id, i)


async def on_quiz(update: Update, ctx):
    q = update.callback_query
    if not CFG.get("admin") or q.from_user.id != CFG["admin"] or q.message.chat.type != "private":
        return await q.answer()
    try:
        _, act, i = q.data.split(":")
        i = int(i) % len(quiz.BANK)
    except ValueError:
        return await q.answer()
    try:
        await q.edit_message_reply_markup(None)             # tugmalar olinadi — ikki marta bosilmasin
    except TelegramError:
        pass
    if act == "n":
        await q.answer()
        return await quiz_preview(ctx.bot, q.message.chat.id, i + 1)
    key = (i, meta.today())
    if key in _quiz_sent:
        return await q.answer("Bul soraw búgin jiberilgen.", show_alert=True)
    _quiz_sent.add(key)
    await q.answer("Jiberilip atır…")
    ok = await quiz_all(ctx.bot, i)
    await send(ctx.bot, q.message.chat.id, f"✅ Viktorina {ok} gruppaǵa jiberildi. Keyingi soraw: /viktorina")


# ---------------------------------------------------------------- haftalik yakun (dushanba kuni rasmiy rayon guruhlariga)
# data (server.week_roll saqlaydi): {"week": "2026-W48", "top": {"<rayon>": [[ism, ochko], …]}, "race": [[rayon, g'alaba, o'yin, o'yinchi], …],
#                                   "ref": [[ism, do'stlar soni], …]}
def _week_race(data, d, limit=5):
    """Rayonlar jadvali: birinchi `limit` ta + shu guruhning rayoni (ular ichida bo'lmasa): [(o'rin, rayon, g'alaba, o'yin)]."""
    rows = [(i, r[0], r[1], r[2]) for i, r in enumerate(data.get("race") or (), 1)]
    return rows[:limit] + [r for r in rows[limit:] if r[1] == d]


def weekly_html(lang, g, data, url=""):
    e = lambda x: html.escape(str(x), quote=False)
    d = g["district"]
    out = [f"<h3>{e(A(lang, 'tg_week_title', d=regions.name(d)))}</h3>", f"<p><b>{e(A(lang, 'tg_week_top'))}</b></p>"]
    top = (data.get("top") or {}).get(str(d)) or []
    if top:
        rows = "".join(f'<tr><td align="center">{m}</td><td>{e(n)}</td><td align="right">{p}</td></tr>' for m, (n, p) in zip("🥇🥈🥉", top))
        out.append(f"<table striped compact><tr><th>#</th><th>{e(A(lang, 'tg_top_name'))}</th><th>{e(A(lang, 'tg_week_pts'))}</th></tr>{rows}</table>")
    else:
        out.append(f"<p>{e(A(lang, 'tg_week_none'))}</p>")
    race = _week_race(data, d)
    if race:
        rows = "".join("<tr><td align=\"center\">{}</td><td>{}</td><td align=\"right\">{}</td><td align=\"right\">{}</td></tr>".format(
            i, (f"<b>{e(regions.name(r))}</b>" if r == d else e(regions.name(r))), w, k) for i, r, w, k in race)
        out.append(f"<p><b>{e(A(lang, 'tg_week_race'))}</b></p><table striped compact><tr><th>#</th><th>{e(A(lang, 'tg_week_district'))}</th>"
                   f"<th>{e(A(lang, 'tg_top_wins'))}</th><th>{e(A(lang, 'tg_top_games'))}</th></tr>{rows}</table>")
    if data.get("ref"):
        out.append(f"<p><b>{e(A(lang, 'tg_week_ref'))}</b><br>" + "<br>".join(e(A(lang, "tg_week_ref_row", i=i, name=n, n=k))
                                                                              for i, (n, k) in enumerate(data["ref"], 1)) + "</p>")
    out.append(f"<footer>{e(A(lang, 'tg_week_next'))}</footer>")
    if url:
        out.append(f'<tg-button-row align="center"><tg-button type="url" style="success" url="{html.escape(url, quote=True)}">'
                   f'{e(A(lang, "tg_sit_btn"))}</tg-button></tg-button-row>')
    return "".join(out)


def weekly_text(lang, g, data):
    """Haftalik yakun — oddiy matn (rich xabar o'tmasa)."""
    e, d = html.escape, g["district"]
    out = [f"<b>{e(A(lang, 'tg_week_title', d=regions.name(d)))}</b>", "", f"<b>{e(A(lang, 'tg_week_top'))}</b>"]
    top = (data.get("top") or {}).get(str(d)) or []
    out += [f"{m} {e(str(n))} — {p}" for m, (n, p) in zip("🥇🥈🥉", top)] or [e(A(lang, "tg_week_none"))]
    race = _week_race(data, d)
    if race:
        out += ["", f"<b>{e(A(lang, 'tg_week_race'))}</b>"] + [f"{i}. {'<b>' + e(regions.name(r)) + '</b>' if r == d else e(regions.name(r))} — {w} / {k}"
                                                                for i, r, w, k in race]
    if data.get("ref"):
        out += ["", f"<b>{e(A(lang, 'tg_week_ref'))}</b>"] + [e(A(lang, "tg_week_ref_row", i=i, name=n, n=k)) for i, (n, k) in enumerate(data["ref"], 1)]
    return "\n".join(out + ["", e(A(lang, "tg_week_next"))])


async def weekly_post(bot, data):
    """Haftalik yakunni har rasmiy rayon guruhiga yozadi (ovozsiz; jadval ko'rinishida, o'tmasa — oddiy matn). Qaytaradi: nechta guruh."""
    n = 0
    for g in db.groups_all(official=True):
        chat, lang = g["chat_id"], lang_of(g["chat_id"])
        try:
            if RICH_WEEK and await api(bot, "sendRichMessage", chat_id=chat, disable_notification=True,
                                       rich_message={"html": weekly_html(lang, g, data, table_url(bot, g["code"]))}):
                n += 1
            else:
                await bot.send_message(chat, weekly_text(lang, g, data), parse_mode=ParseMode.HTML, disable_notification=True,
                                       reply_markup=table_kb(bot, lang, g["code"]))
                n += 1
        except TelegramError as e:
            log.warning("haftalik yakun %s: %s", chat, e)
        await asyncio.sleep(0.3)
    FEAT["week"] += n
    return n


async def ref_week_won(bot, uid, place, n, days, gems):
    """Do'st chaqirish musobaqasi g'olibiga shaxsiy xabar (botni to'xtatgan bo'lsa — indamaydi; ilovada baribir ko'radi)."""
    lang = lang_of(uid)
    try:
        await bot.send_message(uid, A(lang, "tg_refweek_won", p=place, n=n, d=days, g=gems), parse_mode=ParseMode.HTML, reply_markup=play_kb(lang))
    except TelegramError:
        pass


async def features_setup(bot, default_lang):
    """Ishga tushganda: guruhlar uchun buyruqlar ro'yxati (yashirin buyruqlar bilan) va mehmon rejimi."""
    if EPHEMERAL:
        try:
            await bot.set_my_commands([BotCommand(c, d, api_kwargs={"is_ephemeral": True} if c in EPH_CMDS else None)
                                       for c, d in MENUS.get(default_lang, MENUS["uz"]) if c not in PV_CMDS], scope=BotCommandScopeAllGroupChats())
        except TelegramError as e:
            log.warning("guruh buyruqlari: %s", e)
    if GUEST:
        await api(bot, "setMySettings", supports_guest_queries=True)


def _owner(update):
    return bool(CFG.get("admin")) and update.effective_user.id == CFG["admin"] and update.effective_chat.type == "private"


async def cmd_admin(update: Update, ctx):
    """Bot egasi uchun: /admin — hozirgi holat va bugungi raqamlar."""
    if not _owner(update):
        return
    lv = CFG["stats"]() if CFG.get("stats") else {}
    midnight = int(time.mktime(datetime.date.today().timetuple()))
    st = db.admin_stats(datetime.date.today().isoformat(), midnight)
    up = int(time.time() - lv.get("since", time.time()))
    await send(ctx.bot, update.effective_chat.id,
               f"📊 <b>Mafiya — jaǵday</b>\n\n"
               f"🟢 Házir onlayn: <b>{lv.get('online', 0)}</b> · oyında: {lv.get('playing', 0)} · gezekte: {lv.get('waiting', 0)}\n"
               f"🎲 Barıp atırǵan oyınlar: {lv.get('games', 0)}\n\n"
               f"👥 Paydalanıwshılar: <b>{st['users']}</b> (búgin kirgen: {st['today']}, jańa: {st['new']})\n"
               f"🏆 Reytingli oyınlar: <b>{st['games']}</b> (búgin: {st['games_today']})\n"
               f"🔔 Xabarǵa razı: {st['notify']} · 🚫 shetletilgen: {st['bans']} · 🚩 shaǵım: {lv.get('reports', 0)}\n"
               f"⏱ Server islep tur: {up // 3600} saat {up % 3600 // 60} minut\n\n"
               f"<code>/ban id sebep</code> · <code>/unban id</code> · <code>/ip id</code> · <code>/sorawnama</code> · <code>/refund tólem_id</code>\n"
               f"<code>/prime id kún</code> · <code>/almaz id san</code> · <code>/primebaha</code> · /panel · /rayonlar · /esabat · /viktorina · /reklama\n\n"
               f"🆕 Teg: {FEAT['tag']} (qáte {FEAT['tag_err']}) · jasırın xabar: {FEAT['whisper']} (qáte {FEAT['whisper_err']}) · "
               f"sálem: {FEAT['welcome']} · miyman: {FEAT['guest']} · keste: {FEAT['rich']} (qáte {FEAT['rich_err']}) · viktorina: {FEAT['quiz']} "
               f"(durıs juwap: {FEAT['quiz_win']}) · hápte juwmaǵı: {FEAT['week']}",
               reply_markup=_dash_kb())


def _dash_kb():
    """Brauzerdagi statistika sahifasiga bir martalik kirish tugmasi (manzil sozlanmagan bo'lsa — tugmasiz)."""
    if not str(CFG.get("url") or "").startswith("http"):
        return None
    import stats
    return Kb([[Btn("📊 Statistika beti (brauzer)", url=stats.login_link())]])


async def cmd_dash(update: Update, ctx):
    """Bot egasi uchun: /esabat — brauzerdagi statistika sahifasiga bir martalik kirish havolasi (10 daqiqa); «/esabat jap» — hamma kirishlarni yopadi."""
    if not _owner(update):
        return
    import stats
    chat = update.effective_chat.id
    if ctx.args and ctx.args[0].lower() in ("jap", "off", "yop"):
        stats.revoke()
        return await send(ctx.bot, chat, "🔒 Statistika betine barlıq kiriwler jabıldı. Qayta kiriw: /esabat")
    if not str(CFG.get("url") or "").startswith("http"):
        return await send(ctx.bot, chat, "Statistika beti ushın APP_URL kerek.")
    await send(ctx.bot, chat, "📊 <b>Statistika beti</b>\n\nTómendegi túymeni basıń — bet brauzerde ashıladı.\n\n"
               "• Silteme <b>10 minut</b> hám <b>bir ret</b> isleydi.\n"
               "• Brauzer sizdi 30 kún eslep qaladı — keyin tuwrıdan-tuwrı ashıń:\n"
               f"<code>{html.escape(CFG['url'])}/stats</code>\n"
               "• Basqa brauzer yamasa qurılma ushın jáne /esabat jazıń.\n"
               "• Barlıq kiriwlerdi jabıw: <code>/esabat jap</code>",
               reply_markup=_dash_kb())


# ---------------------------------------------------------------- /reklama (04.12.2026): egasining xabari hamma o'yinchiga nusxa (copy) bo'lib boradi
# /reklama → keyingi xabar (matn, rasm, video, fayl, tugmalar bilan) → egasiga ko'rinishi + «✅ Jiberiw / 🔘 Túyme qosıw / ❌ Biykar» →
# fonda tarqatish (sekundiga ko'pi bilan BC_RATE ta; RetryAfter — kutib qayta) → oxirida hisobot: yetdi / bloklagan / xato.
BC_RATE = 20                                                # sekundiga ko'pi bilan shuncha xabar (Telegram chegarasi ~30)
BC_WAIT = 600                                               # /reklama dan keyin xabarni shuncha soniya kutadi
BC_EVERY = 15                                               # jarayon xabari shuncha soniyada bir yangilanadi
BC_STOP = ("bekor", "biykar", "toqtat", "stop", "cancel", "otmen", "отмена")
_bc = {"wait": 0.0, "btn": 0.0, "draft": None, "task": None}   # draft: (chat, message_id, tugmalar yoki None)
BC_BTN_RE = re.compile(r"^(.+?)\s*(?:\||\s[-–—]\s)\s*((?:https?://|tg://)\S+|t\.me/\S+)$")


def bc_running():
    t = _bc["task"]
    return bool(t and not t.done())


def bc_buttons(text):
    """«Matn | https://havola» (har qatorda bitta tugma) → tugmalar qatorlari; noto'g'ri qator bo'lsa — None."""
    rows = []
    for ln in (x.strip() for x in (text or "").splitlines()):
        if not ln:
            continue
        m = BC_BTN_RE.match(ln)
        if not m:
            return None
        url = m.group(2) if not m.group(2).startswith("t.me/") else "https://" + m.group(2)
        rows.append([Btn(m.group(1).strip()[:64], url=url)])
    return rows or None


def _bc_kb(n):
    return Kb([[Btn(f"✅ Jiberiw ({n} adamǵa)", callback_data="bc:go")],
               [Btn("🔘 Túyme qosıw", callback_data="bc:kb"), Btn("❌ Biykar", callback_data="bc:no")]])


async def cmd_reklama(update: Update, ctx):
    """Bot egasi uchun: /reklama — keyingi xabar hamma o'yinchiga nusxa qilib yuboriladi; «/reklama bekor» — bekor qilish / to'xtatish."""
    if not _owner(update):
        return
    chat = update.effective_chat.id
    if ctx.args and ctx.args[0].lower() in BC_STOP:
        _bc.update(wait=0.0, btn=0.0, draft=None)
        if bc_running():
            _bc["task"].cancel()
            return await send(ctx.bot, chat, "⏹ Reklama toqtatılmaqta — esabat házir keledi.")
        return await send(ctx.bot, chat, "❌ Reklama biykar etildi.")
    if bc_running():
        return await send(ctx.bot, chat, "⏳ Aldınǵı reklama ele jiberilip atır. Toqtatıw: <code>/reklama bekor</code>")
    _bc.update(wait=time.time() + BC_WAIT, btn=0.0, draft=None)
    await send(ctx.bot, chat, "📢 <b>Reklama</b>\n\nEndi reklama xabarın jiberiń: tekst, súwret, video, fayl — qálegen. Ol barlıq oyınshılarǵa "
                              "<b>nusqa</b> bolıp baradı (kimnen ekeni kórinbeydi). Túymeli posttı kanaldan forward etseńiz, túymeler de baradı.\n\n"
                              "Aldın sizge qalay kórinetuǵını kórsetiledi, keyin «✅ Jiberiw» basasız.\n"
                              f"Kútiw: {BC_WAIT // 60} minut · biykar etiw: <code>/reklama bekor</code>")


async def _bc_preview(bot, chat):
    src, mid, kb = _bc["draft"]
    try:
        await bot.copy_message(chat, src, mid, reply_markup=Kb(kb) if kb else None)
    except TelegramError as e:
        _bc["draft"] = None
        return await send(bot, chat, f"⚠️ Bul xabardı nusqalap bolmadı: {html.escape(str(e))[:200]}\nQaytadan: /reklama")
    n = len(db.bc_uids(CFG.get("admin") or 0))
    await send(bot, chat, f"👆 Oyınshılarǵa usılay kórinedi. Jiberiwge tayarmı? (bot jaza alatuǵın {n} adam)", reply_markup=_bc_kb(n))


async def on_bc_message(update: Update, ctx):
    """Egasi /reklama dan keyin yuborgan xabar (yoki «Túyme qosıw» dan keyingi tugmalar ro'yxati) — boshqa ushlagichlarga o'tmaydi."""
    msg, user, chat, now = update.effective_message, update.effective_user, update.effective_chat, time.time()
    if not msg or not user or not chat or chat.type != "private" or not CFG.get("admin") or user.id != CFG["admin"]:
        return
    if now > _bc["wait"] and now > _bc["btn"]:
        return
    if (msg.text or "").startswith("/"):                    # buyruqlar odatdagidek ishlaydi (/reklama bekor ham)
        return
    if now <= _bc["btn"] and _bc["draft"]:
        rows = bc_buttons(msg.text)
        if not rows:
            await send(ctx.bot, chat.id, "⚠️ Túymeni túsinbedim. Hár qatarda biri: <code>Atı | https://silteme</code>\n"
                                         "Mısalı:\n<code>🎭 Oynaw | https://t.me/" + html.escape(ctx.bot.username or "bot") + "</code>")
            raise ApplicationHandlerStop
        src, mid, kb = _bc["draft"]
        _bc.update(btn=0.0, draft=(src, mid, (kb or []) + rows))
        await _bc_preview(ctx.bot, chat.id)
        raise ApplicationHandlerStop
    if now > _bc["wait"]:
        return
    if getattr(msg, "media_group_id", None):
        await send(ctx.bot, chat.id, "ℹ️ Albomnan tek usı bir súwret/video alındı (albom pútin jiberilmeydi).")
    kb = msg.reply_markup.inline_keyboard if getattr(msg, "reply_markup", None) else None
    _bc.update(wait=0.0, draft=(chat.id, msg.message_id, [list(r) for r in kb] if kb else None))
    await _bc_preview(ctx.bot, chat.id)
    raise ApplicationHandlerStop


async def on_bc_btn(update: Update, ctx):
    """«✅ Jiberiw / 🔘 Túyme qosıw / ❌ Biykar» (faqat bot egasi)."""
    q = update.callback_query
    if not CFG.get("admin") or update.effective_user.id != CFG["admin"]:
        return await q.answer()
    act = q.data.split(":")[1]
    if act == "x":
        return await q.answer()
    if bc_running():
        return await q.answer("Reklama ele jiberilip atır", show_alert=True)
    if not _bc["draft"]:
        await q.answer("Bul reklama eskirgen. Qaytadan: /reklama", show_alert=True)
        return await _bc_markup(q, None)
    if act == "no":
        _bc.update(draft=None, btn=0.0)
        await q.answer("Biykar etildi")
        return await _bc_markup(q, Kb([[Btn("❌ Biykar etildi", callback_data="bc:x")]]))
    if act == "kb":
        _bc["btn"] = time.time() + BC_WAIT
        await q.answer()
        return await send(ctx.bot, q.message.chat.id, "🔘 Túymelerdi jiberiń — hár qatarda biri:\n<code>Atı | https://silteme</code>\n\n"
                                                      "Mısalı:\n<code>🎭 Oynaw | https://t.me/" + html.escape(ctx.bot.username or "bot") + "</code>\n"
                                                      "<code>📸 Instagram | " + html.escape(meta.INSTA_URL) + "</code>")
    if act != "go":
        return await q.answer()
    src, mid, kb = _bc["draft"]
    _bc.update(draft=None, btn=0.0, wait=0.0)
    await q.answer("Jiberiw basladı")
    await _bc_markup(q, Kb([[Btn("📤 Jiberilmekte…", callback_data="bc:x")]]))
    _bc["task"] = asyncio.create_task(bc_run(ctx.bot, q.message.chat.id, src, mid, Kb(kb) if kb else None))


async def _bc_markup(q, kb):
    try:
        await q.edit_message_reply_markup(kb)
    except TelegramError:
        pass


def _secs(v):
    return v.total_seconds() if hasattr(v, "total_seconds") else float(v or 1)


async def bc_run(bot, admin, src, mid, kb):
    """Tarqatish (fonda): har odamga copy_message, sekundiga ko'pi bilan BC_RATE ta. Bloklagan / o'chirilgan akkaunt — pm=0 (keyingi
    safar tashlab ketiladi). Oxirida (to'xtatilsa ham) egasiga hisobot."""
    uids = db.bc_uids(admin)
    total, ok, blocked, fail, done, stopped = len(uids), 0, 0, 0, 0, False
    t0 = last = time.monotonic()
    gap = 1.0 / BC_RATE
    log.info("reklama boshlandi: %s kishi", total)
    st = await send(bot, admin, f"📤 Reklama jiberilmekte: 0 / {total}")
    try:
        for uid in uids:
            nxt = time.monotonic() + gap
            for attempt in range(4):
                try:
                    await bot.copy_message(uid, src, mid, reply_markup=kb)
                    ok += 1
                    break
                except RetryAfter as e:                     # Telegram «sekin» dedi — aytilgan vaqtcha kutib, shu odamga qayta
                    w = _secs(e.retry_after) + 1
                    log.warning("reklama: RetryAfter %.0f s", w)
                    await asyncio.sleep(w)
                    nxt = time.monotonic() + gap
                except Forbidden:                           # botni bloklagan / akkaunt o'chirilgan
                    blocked += 1
                    pm_tell(uid, False)
                    break
                except BadRequest as e:
                    s = str(e).lower()
                    if "chat not found" in s or "peer_id_invalid" in s or "user not found" in s or "deactivated" in s:
                        blocked += 1
                        pm_tell(uid, False)
                    else:
                        fail += 1
                        log.warning("reklama %s: %s", uid, s[:120])
                        if "message to copy not found" in s:    # egasi asl xabarni o'chirib yubordi — davom etishdan foyda yo'q
                            raise asyncio.CancelledError
                    break
                except TimedOut:                            # yetib borgan bo'lishi ham mumkin — ikki marta yubormaslik uchun qayta urinilmaydi
                    fail += 1
                    break
                except NetworkError:
                    await asyncio.sleep(2)
                except TelegramError as e:
                    fail += 1
                    log.warning("reklama %s: %s", uid, e)
                    break
            else:
                fail += 1
            done += 1
            if st and time.monotonic() - last >= BC_EVERY:
                last = time.monotonic()
                try:
                    await st.edit_text(f"📤 Reklama jiberilmekte: {done} / {total}\n✅ {ok} · 🚫 {blocked} · ⚠️ {fail}")
                except TelegramError:
                    pass
            await asyncio.sleep(max(0.0, nxt - time.monotonic()))
    except asyncio.CancelledError:
        stopped = True
    finally:
        sec = int(time.monotonic() - t0)
        log.info("reklama tugadi: %s/%s yetdi, %s bloklagan, %s xato, %s s%s", ok, total, blocked, fail, sec, " (to'xtatildi)" if stopped else "")
        if st:
            try:
                await st.edit_text(f"📤 Reklama: {done} / {total}")
            except TelegramError:
                pass
        await send(bot, admin, ("⏹ <b>Reklama toqtatıldı</b>" if stopped else "✅ <b>Reklama jiberildi</b>")
                   + f"\n\n👥 Jámi: <b>{total}</b>" + (f" (jiberildi: {done})" if stopped else "")
                   + f"\n✅ Jetip bardı: <b>{ok}</b>\n🚫 Bottı bloklaǵan / akkaunt óshirilgen: <b>{blocked}</b>\n⚠️ Basqa qátelik: <b>{fail}</b>"
                   + f"\n⏱ Waqıt: {sec // 60} min {sec % 60} sek")


# /ban muddati (03.12.2026, Nauka: «/ban 1 week» — guruhda ham; «year — yil emasmi, daqiqa ham hisoblansin»): son + birlik — yil, oy, hafta,
# kun, soat, daqiqa (qoraqalpoq, o'zbek lotin/kirill, ingliz, rus); birliksiz son — kun; «máńgi» — butunlay (faqat egasi).
# Natija: kun (kasr bo'lishi mumkin: 30 daqiqa = 30/1440), 0 — butunlay, None — muddat yo'q.
BAN_UNITS = ((365, r"j[ıi]l(?:ǵa|ga|ge)?|yil(?:ga)?|years?|yr|жыл(?:ға|га)?|йил(?:га)?|год(?:а)?|лет"),
             (30, r"ay(?:ǵa|ga)?|oy(?:ga)?|months?|ай(?:ға|га)?|ой(?:га)?|месяц(?:а|ев)?|мес"),
             (7, r"h[aá]pte(?:ge)?|hafta(?:ga)?|weeks?|wk|ҳәпте(?:ге)?|хәпте(?:ге)?|ҳафта(?:га)?|хафта(?:га)?|недел[яюиь]?|нед"),
             (1, r"k[uú]n(?:ge|ga|lik)?|kunga|days?|күн(?:ге)?|кун(?:га)?|день|дня|дней|сутки|суток"),
             (1 / 24, r"saat(?:qa)?|soat(?:ga)?|hours?|hrs?|саат(?:қа|ка)?|соат(?:га)?|час(?:а|ов)?"),
             (1 / 1440, r"minut(?:qa|ga)?|minutes?|mins?|daqiqa(?:ga)?|daq|дақиқа(?:га)?|дакика(?:га)?|минут(?:а|ы|у)?|мин"))
BAN_FOREVER = re.compile(r"m[aá][nń]g[iı]|mangu|forever|perm\w*|abadiy|навсегда|мәңги|мангу", re.I)


def ban_days(args):
    t = " ".join(str(a) for a in (args or [])).lower()
    if BAN_FOREVER.search(t):
        return 0
    for mult, pat in BAN_UNITS:
        m = re.search(rf"(?<![\w.,])(\d+)?\s*(?:{pat})(?!\w)", t)
        if m:
            n = int(m.group(1) or 1)
            return n * mult if n > 0 else None
    m = re.search(r"(?<![\w.,])(\d+)(?![\w.,])", t)
    return int(m.group(1)) if m and 0 < int(m.group(1)) <= 3650 else None


def dur_txt(lang, days):
    """Muddat jo'nalish kelishigida: «30 minutqa», «2 saatqa», «1 háptege», «1 jılǵa» (o'zbekcha: «30 daqiqaga» …)."""
    secs = round(days * 86400)
    for unit, kaa, uz in ((365 * 86400, "jılǵa", "yilga"), (30 * 86400, "ayǵa", "oyga"), (7 * 86400, "háptege", "haftaga"), (86400, "kúnge", "kunga"),
                          (3600, "saatqa", "soatga"), (60, "minutqa", "daqiqaga")):
        if secs >= unit and secs % unit == 0:
            return f"{secs // unit} {kaa if lang == 'kaa' else uz}"
    return f"{max(1, secs // 60)} {'minutqa' if lang == 'kaa' else 'daqiqaga'}"


def _until_ts(until):
    """Chetlatish tugash vaqti (Toshkent): 2 kundan qisqa bo'lsa — soati bilan."""
    t = datetime.datetime.utcfromtimestamp(until) + datetime.timedelta(hours=5)
    return t.strftime("%d.%m.%Y %H:%M") if until - time.time() < 2 * 86400 else t.strftime("%d.%m.%Y")


def _ban_txt(name, days, until):
    return (f"🚫 <b>{html.escape(name)}</b> oyınnan {dur_txt('kaa', days)} shetletildi ({_until_ts(until)} ge shekem)."
            if days else f"⛔ <b>{html.escape(name)}</b> oyınnan pútkilley shetletildi.")


def _ban_apply(actor, uid, days, why):
    """Egasi yoki yordamchi: days 1/7/30 — server.mod_ban (stoldan chiqariladi, botdan xabar); 0 — butunlay (faqat egasi)."""
    if days == 0:
        db.ban(uid, f"egasi: {why}")
        try:
            if CFG.get("on_ban"):
                CFG["on_ban"](uid)
        except Exception:
            log.exception("on_ban")
        return {"ok": True, "until": 0}
    if CFG.get("mod_ban"):
        return CFG["mod_ban"](actor, uid, days, why)
    db.ban(uid, why, days)
    return {"ok": True, "until": db.ban_until(uid) or 0}


async def group_ban(update: Update, ctx):
    """Guruhda: egasi yoki yordamchi o'yinchining xabariga Reply qilib «/ban 1 week» (1 kun / 1 hafta / 1 oy; egasi — «máńgi» ham)
    yoki «/ban @username 1 week» — o'yindan chetlatiladi, guruhga qisqa javob. Boshqalarniki — jim."""
    msg, chat, actor = update.effective_message, update.effective_chat, update.effective_user
    if not msg or not actor:
        return
    owner = bool(CFG.get("admin")) and actor.id == CFG["admin"]
    if not owner and actor.id not in meta.mods():
        return
    args, target = list(ctx.args or []), None
    rep = getattr(msg, "reply_to_message", None)
    who = rep and getattr(rep, "from_user", None)
    if who and not who.is_bot:
        target = (who.id, (db.get_user(who.id) or {}).get("name") or who.full_name or str(who.id))
    elif args and not (len(args) <= 2 and ban_days(args[:1]) is not None and not args[0].startswith("@")):
        rows = db.find_user(args[0])
        args = args[1:]
        if len(rows) == 1:
            target = (rows[0][0], rows[0][1] or str(rows[0][0]))
    usage = ("🛡 Oyınshınıń xabarına Reply qılıp jazıń: <code>/ban 1 hápte</code> — 30 minut · 2 saat · 1 kún · 1 hápte · 1 ay · 1 jıl "
             "(<code>/ban máńgi</code> — tek iyesi) yamasa <code>/ban @username 1 hápte</code>")
    if not target:
        return await send(ctx.bot, chat.id, usage)
    days = ban_days(args)
    if days is None:
        return await send(ctx.bot, chat.id, usage)
    uid, name = target
    if days == 0 and not owner:
        return await send(ctx.bot, chat.id, "Pútkilley shetletiw — tek iyesi. Járdemshi: 1 minuttan 1 ayǵa shekem.")
    if not db.get_user(uid):
        return await send(ctx.bot, chat.id, f"{html.escape(name)} oyında joq (ilovaǵa ele kirmegen).")
    if uid == CFG.get("admin") or (uid in meta.mods() and not owner) or uid == actor.id:
        return await send(ctx.bot, chat.id, MOD_RES["mod_no_target"])
    res = _ban_apply(actor.id, uid, days, "gruppa")
    if not res["ok"]:
        return await send(ctx.bot, chat.id, "Bolmadı: " + MOD_RES.get(res["key"], "qátelik"))
    await send(ctx.bot, chat.id, _ban_txt(name, days, res.get("until", 0)))


def _ip_dt(t, f="%d.%m %H:%M"):
    return datetime.datetime.fromtimestamp(t).strftime(f) if t else "—"


def _ip_mask(ip, full):
    """Yordamchiga IP ning oxirgi qismi ko'rinmaydi (213.230.86.x) — bir tarmoq ekani bilinadi, aniq manzil — faqat egasiga."""
    if full or not ip:
        return ip or "?"
    return (ip.rsplit(".", 1)[0] + ".x") if "." in ip else ip.rsplit(":", 2)[0] + ":…"


async def user_card(bot, to, uid, full):
    """O'yinchi kartasi — egasi yoki yordamchi botga ID yuborsa (yoki /ip id): profil, o'yinlar, chaqiruvlar, ban, shikoyatlar va
    kirish jurnali — qaysi IP va qurilmadan kirgan, SHU TELEFONDAN kirgan boshqa akkauntlar (model + Android + Telegram versiyasi bir xil —
    katta ehtimol bilan bir telefon), shu IP dagilar (IP yolg'iz dalil emas: mobil operator, maktab Wi-Fi). full — egasi (IP to'liq, hamyon)."""
    d = db.card(uid)
    rows = db.logins_of(uid)
    if not d and not rows:
        return await send(bot, to, f"<code>{uid}</code> — bazada joq (ilovaǵa hesh kirmegen).")
    ban = lambda u: " 🚫" if db.is_banned(u) else ""
    out = []
    if d:
        un = f" @{html.escape(d['username'])}" if d["username"] else ""
        out += [f"👤 <b>{html.escape(d['name'] or '—')}</b>{un} · <code>{uid}</code>{ban(uid)}",
                f"Dizimnen ótken: {_ip_dt(d['created'], '%d.%m.%Y')} · sońǵı kún: {d['last_day'] or '—'}",
                f"Rayon: {html.escape(regions.name(d['district']) or 'tańlanbaǵan')}",
                f"Oyınlar: <b>{d['games']}</b> (jeńis {d['wins']}) · birinshi: {_ip_dt(d['g_first'])} · aqırǵı: {_ip_dt(d['g_last'])}",
                f"Kim shaqırǵan: " + (f"<code>{d['ref']}</code>{ban(d['ref'])}" if d["ref"] else "hesh kim"),
                f"Ózi shaqırǵan: {d['refs']} (3 oyın oynaǵan: {d['refs_done']})"]
        b = d["ban"]
        if b:
            active = db.is_banned(uid)
            out.append(("🚫 Shetletilgen: " if active else "Burın shetletilgen: ") + _ip_dt(b[0])
                       + (f" → {_ip_dt(b[2])}" if b[2] else " · pútkilley") + (f" · {html.escape(str(b[1])[:80])}" if b[1] else ""))
        else:
            out.append("Ban: joq")
        out.append(f"Shaǵımlar: {d['reports']} ({d['reporters']} adamnan)")
        if full:
            out.append(f"Tańga: {d['coins']} · almas: {d['gems']} · Prime: "
                       + (_ip_dt(d['pro_until'], '%d.%m.%Y') + " ge shekem" if d["pro_until"] > time.time() else "joq"))
    else:
        out.append(f"👤 <code>{uid}</code>{ban(uid)} — profili joq (tek kiriw jazıwı bar)")
    out += ["", "<b>📱 Qaysı IP hám telefonnan kirgen</b>"]
    if not rows:
        out.append(f"— jazıw joq (jurnal {db.LOGIN_DAYS} kún saqlanadı)")
    for ip, dev, t0, t1, n, nb in rows[:10]:
        out.append(f"• {_ip_mask(ip, full)} · {html.escape(dev or '?')} · {_ip_dt(t0)}–{_ip_dt(t1)} · {n} ret"
                   + (f" (shetletilgende {nb})" if nb else ""))
    strong = {dev for _, dev, *_ in rows if " · TG " in (dev or "")}   # Android + Telegram versiyasi — telefonni ajratadi
    same = {}
    for dev, u, t0, t1, n in db.logins_same(uid, "dev"):
        if dev in strong:
            same.setdefault(u, []).append((t0, t1, n))
    my_ips = {ip for ip, *_ in rows}
    out += ["", "<b>🔗 Usı telefonnan kirgen basqa akkauntlar</b>"]
    if not same:
        out.append("— joq" if strong or not rows else "— telefon modeli belgisiz (iPhone / kompyuter)")
    for u, lst in list(same.items())[:15]:
        both = {ip for ip, *_ in db.logins_of(u)} & my_ips
        out.append(f"• <code>{u}</code>{ban(u)} · {_ip_dt(min(x[0] for x in lst))}–{_ip_dt(max(x[1] for x in lst))} · "
                   f"{sum(x[2] for x in lst)} ret" + (" · IP de birdey ✅" if both else ""))
    if len(same) > 15:
        out.append(f"… jáne {len(same) - 15}")
    by_ip = {}
    for ip, u, *_ in db.logins_same(uid, "ip"):
        if u not in same:
            by_ip.setdefault(ip, set()).add(u)
    if by_ip:
        out += ["", "<b>🌐 Usı IP den</b> (tek IP — dálil emes)"]
        for ip, us in list(by_ip.items())[:8]:
            if len(us) > 6:
                out.append(f"• {_ip_mask(ip, full)}: {len(us)} akkaunt — ulıwma tarmaq (mektep / operator)")
            else:
                out.append(f"• {_ip_mask(ip, full)}: " + ", ".join(f"<code>{u}</code>{ban(u)}" for u in sorted(us)))
    chunk = ""
    for line in out:
        if len(chunk) + len(line) > 3900:
            await send(bot, to, chunk)
            chunk = ""
        chunk += line + "\n"
    if chunk.strip():
        await send(bot, to, chunk)


async def cmd_ip(update: Update, ctx):
    """Bot egasi va yordamchilar uchun: /ip <id> — o'yinchi kartasi (user_card). Shaxsiy chatda faqat ID yuborish ham yetadi."""
    if not (_owner(update) or _mod(update)):
        return
    chat = update.effective_chat
    if not ctx.args or not ctx.args[0].isdigit():
        return await send(ctx.bot, chat.id, "Qollanıw: oyınshınıń ID sin jiberiń (mısalı <code>123456789</code>) yamasa <code>/ip id</code>")
    await user_card(ctx.bot, chat.id, int(ctx.args[0]), _owner(update))


async def cmd_ban(update: Update, ctx):
    """Bot egasi uchun: /ban <id yoki ism> [muddat yoki sabab] — muddat (1 kun / 1 hafta / 1 oy) bo'lsa — shuncha, bo'lmasa — butunlay;
    /unban <id> — qaytaradi. Yordamchi uchun: /ban <kim> [muddat] — muddat bo'lsa darhol, bo'lmasa tugmali karta; /unban <id>.
    Guruhda (egasi va yordamchi): xabarga Reply qilib /ban 1 week (group_ban)."""
    if update.effective_chat.type in ("group", "supergroup"):
        return await group_ban(update, ctx)
    if not _owner(update):
        if _mod(update):
            return await mod_cmd(update, ctx)
        return
    chat, un = update.effective_chat, update.effective_message.text.split()[0].lstrip("/").split("@")[0] == "unban"
    if not ctx.args:
        return await send(ctx.bot, chat.id, "Qollanıw: <code>/ban id sebep</code> yamasa <code>/ban at</code> · <code>/unban id</code>")
    rows = db.find_user(ctx.args[0])
    if un and ctx.args[0].isdigit() and not rows:
        rows = [(int(ctx.args[0]), "")]
    if len(rows) != 1:
        found = "\n".join(f"<code>{u}</code> — {html.escape(n or '')}" for u, n in rows) or "tabılmadı"
        return await send(ctx.bot, chat.id, f"Anıq bir adam kerek:\n{found}")
    uid, name = rows[0]
    if uid == CFG["admin"]:
        return await send(ctx.bot, chat.id, "Ózińizdi shetlete almaysız.")
    if un:
        ok = db.unban(uid)
        return await send(ctx.bot, chat.id, f"✅ {html.escape(name or str(uid))} qaytarıldı." if ok else "Ol shetletilmegen edi.")
    days = ban_days(ctx.args[1:])
    if days:                                                # «/ban id 1 week» — shuncha muddatga (avval butunlay bo'lib qolardi)
        res = _ban_apply(update.effective_user.id, uid, days, "bot")
        if not res["ok"]:
            return await send(ctx.bot, chat.id, "Bolmadı: " + MOD_RES.get(res["key"], "qátelik"))
        return await send(ctx.bot, chat.id, _ban_txt(name or str(uid), days, res.get("until", 0)) + f"\nQaytarıw: <code>/unban {uid}</code>")
    db.ban(uid, " ".join(ctx.args[1:]))
    try:
        if CFG.get("on_ban"):
            CFG["on_ban"](uid)
    except Exception:
        log.exception("on_ban")
    await send(ctx.bot, chat.id, f"🚫 {html.escape(name or str(uid))} (<code>{uid}</code>) shetletildi. Qaytarıw: <code>/unban {uid}</code>")


def _until(sec):
    """Prime tugash sanasi (Toshkent vaqti)."""
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=5, seconds=sec)).strftime("%d.%m.%Y")


GRANT_KIND = {"prime": "prime", "almaz": "gems", "kristal": "gems", "kristall": "gems"}   # qolganlari (tenge, tiyin, moneta) — tanga


async def group_grant(update: Update, ctx):
    """Guruhda faqat egasi (03.12.2026, Nauka: «/kristal /moneta ham qo'sh»): o'yinchining xabariga Reply qilib «/kristal 100» (olmos),
    «/moneta 500» (tanga), «/prime 7» (Prime kun) yoki «/kristal @username 100». O'yinchiga ilovada va botdan xabar (server.give_manual)."""
    msg, chat, actor = update.effective_message, update.effective_chat, update.effective_user
    if not msg or not actor or not CFG.get("admin") or actor.id != CFG["admin"]:
        return
    cmd = msg.text.split()[0].lstrip("/").split("@")[0].lower()
    kind, args, target = GRANT_KIND.get(cmd, "coins"), list(ctx.args or []), None
    rep = getattr(msg, "reply_to_message", None)
    who = rep and getattr(rep, "from_user", None)
    if who and not who.is_bot:
        target = (who.id, (db.get_user(who.id) or {}).get("name") or who.full_name or str(who.id))
    elif len(args) >= 2:
        rows = db.find_user(args[0])
        args = args[1:]
        if len(rows) == 1:
            target = (rows[0][0], rows[0][1] or str(rows[0][0]))
    try:
        amount = int(args[0]) if args else 0
    except ValueError:
        amount = 0
    if not target or not amount:
        return await send(ctx.bot, chat.id, "Oyınshınıń xabarına Reply qılıp jazıń: <code>/kristal 100</code> (💎 almaz) · <code>/moneta 500</code> (💰 teńge) · "
                                            "<code>/prime 7</code> (✦ kún)")
    uid, name = target
    if not db.get_user(uid):
        return await send(ctx.bot, chat.id, f"{html.escape(name)} oyında joq (ilovaǵa ele kirmegen).")
    res = (CFG.get("give") or meta.give)(uid, kind, amount, "gruppa")
    if res is None:
        return await send(ctx.bot, chat.id, "Berip bolmadı.")
    what = {"gems": f"💎 {amount:+d} almaz", "coins": f"💰 {amount:+d} teńge", "prime": f"✦ {amount:+d} kún Prime"}[kind]
    await send(ctx.bot, chat.id, f"<b>{html.escape(name)}</b>: {what}" + (" — qutlıqlaymız! 🎉" if amount > 0 else ""))


async def cmd_grant(update: Update, ctx):
    """Bot egasi uchun: /prime <kim> <kun> [sat] [belgi], /almaz (/kristal) <kim> <son> [sat] [belgi] va /tenge (/moneta) <kim> <son> [sat] [belgi].
    kim — id, @username yoki ism. Manfiy son — qaytarib olish. «sat» — sotilgan (donat hisobiga yoziladi); aks holda sovg'a.
    Guruhda: xabarga Reply qilib /kristal 100, /moneta 500, /prime 7 (group_grant)."""
    if update.effective_chat.type in ("group", "supergroup"):
        return await group_grant(update, ctx)
    if not _owner(update):
        return
    chat = update.effective_chat
    cmd = update.effective_message.text.split()[0].lstrip("/").split("@")[0].lower()
    kind = GRANT_KIND.get(cmd, "coins")
    a = ctx.args or []
    try:
        amount = int(a[1])
    except (IndexError, ValueError):
        return await send(ctx.bot, chat.id, "Qollanıw:\n<code>/prime id 30</code> — 30 kún Prime (sawǵa)\n<code>/prime @at 30 sat Click</code> — satıldı\n"
                                           "<code>/almaz id 100</code> · <code>/almaz id -50</code> — qaytarıp alıw\n<code>/tenge id 500</code> — teńge\n\nKim: id, @username yamasa at.")
    rows = db.find_user(a[0])
    if len(rows) != 1:
        found = "\n".join(f"<code>{u}</code> — {html.escape(n or '')}" for u, n in rows) or "tabılmadı (ol botqa ele kirmegen bolıwı múmkin)"
        return await send(ctx.bot, chat.id, f"Anıq bir adam kerek:\n{found}")
    uid, name = rows[0]
    paid = len(a) > 2 and a[2].lower() in ("sat", "satıldı", "satildi", "sold", "$")
    note = " ".join(a[3 if paid else 2:])
    res = (CFG.get("give") or meta.give)(uid, kind, amount, note, paid)
    if res is None:
        return await send(ctx.bot, chat.id, "Berip bolmadı.")
    what = ((f"Prime {amount:+d} kún" if kind == "prime" else f"💎 {amount:+d}" if kind == "gems" else f"💰 {amount:+d}")
            + (" · satıldı" if paid and amount > 0 else " · sawǵa" if amount > 0 else ""))
    prime = f"✦ Prime: {_until(res['pro'])} ge shekem" if res["pro"] else "Prime joq"
    await send(ctx.bot, chat.id, f"✅ <b>{html.escape(name or str(uid))}</b> (<code>{uid}</code>): {what}\n{prime} · 💎 {res['gems']} · 💰 {res.get('coins', 0)}")


async def cmd_aksiya(update: Update, ctx):
    """Bot egasi uchun: /aksiya <kim> [belgi] — Qaraqalpaq tili bayramı aksiyası to'plami (to'lovdan keyin): Prime, tanga, olmos, 9 kiyim tanlash."""
    if not _owner(update):
        return
    chat, a = update.effective_chat, ctx.args or []
    if not a:
        return await send(ctx.bot, chat.id, "Qollanıw: <code>/aksiya id</code> — aksiya toplamı (tólegennen keyin).\nKim: id, @username yamasa at.")
    rows = db.find_user(a[0])
    if len(rows) != 1:
        found = "\n".join(f"<code>{u}</code> — {html.escape(n or '')}" for u, n in rows) or "tabılmadı (ol botqa ele kirmegen bolıwı múmkin)"
        return await send(ctx.bot, chat.id, f"Anıq bir adam kerek:\n{found}")
    uid, name = rows[0]
    res = (CFG.get("aksiya") or meta.aksiya_give)(uid, " ".join(a[1:]))
    if res is None:
        return await send(ctx.bot, chat.id, "Berip bolmadı.")
    await send(ctx.bot, chat.id, f"✅ <b>{html.escape(name or str(uid))}</b> (<code>{uid}</code>): aksiya berildi\n"
                                 f"✦ Prime: {_until(res['pro'])} ge shekem · 💎 {res['gems']} · 💰 {res['coins']} · 🎄 tańlaw: {res['picks']}")


async def aksiya_got(bot, uid, res):
    """O'yinchiga xabar: aksiya to'plami berildi — kiyimlarni tanlash yo'li bilan."""
    lang = lang_of(uid)
    try:
        sp = lambda v: f"{v:,}".replace(",", " ")
        await bot.send_message(uid, A(lang, "tg_aks_got", t=_until(res["pro"]), n=res["picks"], c=sp(meta.AKSIYA["coins"]), g=meta.AKSIYA["gems"]),
                               parse_mode=ParseMode.HTML, reply_markup=play_kb(lang))
    except TelegramError:
        pass


RC_MAX = 6                                                  # bir odamdan soatiga ko'pi bilan shuncha chek egasiga uzatiladi (albom/takror bosish)
_rc = {}                                                    # uid → [oxirgi «qabıl etildi» javobi vaqti, oxirgi soatdagi chek vaqtlari]


async def on_receipt(update: Update, ctx):
    """Shaxsiy chatdagi rasm yoki fayl (to'lov cheki) — bot egasiga: kim, ID, izohi va aksiya vaqtida «🎉 Aksiya beriw» tugmasi;
    yuboruvchiga «chek qabıl etildi» (10 daqiqada bir marta). 02.12.2026, Nauka: «ótkerip chegin jibersin, keyin men botтan kórip Prime beremen»."""
    msg, user, chat, admin = update.effective_message, update.effective_user, update.effective_chat, CFG.get("admin")
    if not msg or not user or not chat or chat.type != "private" or user.is_bot or not admin or user.id == admin:
        return
    now = time.time()
    st = _rc.setdefault(user.id, [0.0, []])
    st[1] = [x for x in st[1] if now - x < 3600]
    if len(st[1]) >= RC_MAX:
        return
    st[1].append(now)
    u, a, live = db.get_user(user.id) or {}, meta.AKSIYA, meta.aksiya_live()
    who = html.escape(u.get("name") or user.full_name or str(user.id)) + (f" (@{html.escape(user.username)})" if user.username else "")
    had = meta.aksiya_given(user.id) if live else 0
    cap = (f"🧾 <b>Chek</b> — {who}\nID <code>{user.id}</code>"
           + (f"\nAksiya: {a['som']:,} sum → {a['days']} kún Prime, 💰 {a['coins']:,}, 💎 {a['gems']}, 🎄 {a['picks']} kiyim".replace(",", " ") if live else "")
           + ("" if u else "\n⚠️ Ilovaǵa ele kirmegen — aldın ilovanı ashıwı kerek")
           + (f"\n⚠️ Bul adamǵa aksiya aldın {had} ret berilgen" if had else "")
           + (f"\n\n💬 {html.escape(msg.caption[:300])}" if msg.caption else ""))
    kb = Kb([[Btn("🎉 Aksiya beriw", callback_data=f"ak:{user.id}")]]) if live else None
    try:
        await ctx.bot.copy_message(admin, chat.id, msg.message_id, caption=cap, parse_mode=ParseMode.HTML, reply_markup=kb)
    except TelegramError as e:
        log.warning("chek egasiga bormadi: %s", e)
        return
    if now - st[0] > 600:
        st[0] = now
        await send(ctx.bot, user.id, A(lang_of(user.id), "tg_chek_ok"))


async def on_aks_btn(update: Update, ctx):
    """Chek ostidagi «🎉 Aksiya beriw» (faqat bot egasi): to'plamni beradi (server.aksiya_manual — o'yinchiga ilovada va botdan xabar).
    Avval berilgan bo'lsa — ogohlantiradi va tugma «Jáne beriw» ga aylanadi (ikkinchi bosishda beriladi)."""
    q = update.callback_query
    if not CFG.get("admin") or update.effective_user.id != CFG["admin"]:
        return await q.answer()
    parts = q.data.split(":")
    if parts[1] == "ok":
        return await q.answer("✅ Berilgen")
    uid, force = int(parts[1]), len(parts) > 2
    had = meta.aksiya_given(uid)
    if had and not force:
        await q.answer(f"Bul adamǵa aksiya aldın {had} ret berilgen!", show_alert=True)
        try:
            await q.edit_message_reply_markup(Kb([[Btn(f"⚠️ Jáne beriw ({had + 1}-ret)", callback_data=f"ak:{uid}:f")]]))
        except TelegramError:
            pass
        return
    res = (CFG.get("aksiya") or meta.aksiya_give)(uid, "aksiya chek")
    if res is None:
        return await q.answer("Berip bolmadı — bul adam ilovaǵa ele kirmegen bolıwı múmkin", show_alert=True)
    await q.answer("✅ Aksiya berildi")
    try:
        await q.edit_message_reply_markup(Kb([[Btn(f"✅ Berildi · {time.strftime('%H:%M')}", callback_data="ak:ok")]]))
    except TelegramError:
        pass


# ---------------------------------------------------------------- savol-javob (faq.py): AIsiz tugmalar, javobsiz savol — egasiga
SQ_MAX = 5                                                  # bir odamdan soatiga ko'pi bilan shuncha savol egasiga uzatiladi
_sq = {}                                                    # uid → [oxirgi «jiberildi» javobi vaqti, oxirgi soatdagi uzatishlar, «Adminge jazıw» muddati]


def faq_kb():
    rows = [[Btn(t, callback_data=c) for t, c in row] for row in faq.buttons()]
    return Kb(rows[:-1] + [[Btn("📸 Instagram: @the_mafiakk", url=meta.INSTA_URL)]] + rows[-1:])


async def cmd_jardem(update: Update, ctx):
    """/jardem — savol-javob mavzulari (faqat shaxsiy chatda)."""
    if update.effective_chat.type != "private":
        return
    await send(ctx.bot, update.effective_chat.id, faq.MENU, reply_markup=faq_kb())


async def on_private_text(update: Update, ctx):
    """Shaxsiy chatdagi oddiy matn. O'yinchi: kalit so'z topilsa — tayyor javob; salom/rahmat — mavzu tugmalari; boshqasi — egasiga
    («💬 Soraw #N», soatiga SQ_MAX ta) va o'yinchiga «jiberildi» (10 daqiqada bir marta). Egasi: savol yoki chek xabariga «Reply» — o'yinchiga."""
    msg, user, chat, admin = update.effective_message, update.effective_user, update.effective_chat, CFG.get("admin")
    if not msg or not user or not chat or chat.type != "private" or user.is_bot or not getattr(msg, "text", None):
        return
    if await mk_text(update, ctx):                          # mektep rejimi: «/Мактаб» yoki ochiq anketaning javobi
        return
    idm = re.fullmatch(r"\s*(\d{5,12})\s*", msg.text)            # egasi yoki yordamchi faqat ID yubordi — o'yinchi kartasi
    if idm and not getattr(msg, "reply_to_message", None) and ((admin and user.id == admin) or user.id in meta.mods()):
        return await user_card(ctx.bot, user.id, int(idm.group(1)), bool(admin) and user.id == admin)
    if admin and user.id == admin:
        return await _owner_reply(update, ctx)
    now = time.time()
    st = _sq.setdefault(user.id, [0.0, [], 0.0])
    asked = now < st[2]                                     # «✍️ Adminge jazıw» bosilgan: keyingi xabar albatta egasiga
    item = None if asked else faq.find(msg.text)
    if item:
        return await send(ctx.bot, user.id, faq.answer(item), reply_markup=faq_kb())
    if not asked and faq.is_small_talk(msg.text):
        return await send(ctx.bot, user.id, faq.MENU, reply_markup=faq_kb())
    st[1] = [x for x in st[1] if now - x < 3600]
    if not admin or len(st[1]) >= SQ_MAX:
        return
    st[1].append(now)
    st[2] = 0.0
    qid = db.support_add(user.id, msg.text)
    u = db.get_user(user.id) or {}
    who = html.escape(u.get("name") or user.full_name or str(user.id)) + (f" (@{html.escape(user.username)})" if user.username else "")
    txt = (f"💬 <b>Soraw #{qid}</b> — {who}\nID <code>{user.id}</code>" + ("" if u else "\n⚠️ Ilovaǵa ele kirmegen")
           + f"\n\n{html.escape(msg.text[:1500])}\n\n<i>Juwap beriw: usı xabarǵa «Reply» qılıp jazıń.</i>")
    if not await send(ctx.bot, admin, txt):
        return
    if now - st[0] > 600:
        st[0] = now
        await send(ctx.bot, user.id, faq.SENT, reply_markup=faq_kb())


async def _owner_reply(update: Update, ctx):
    """Egasi «💬 Soraw» yoki «🧾 Chek» xabariga Reply qilib yozdi — matn o'sha o'yinchiga boradi."""
    msg = update.effective_message
    rep = getattr(msg, "reply_to_message", None)
    src = ((getattr(rep, "text", None) or getattr(rep, "caption", None) or "") if rep else "").strip()
    m = re.search(r"\bID (\d+)", src)
    if not m or not re.match(r"^(💬 Soraw|🧾 Chek)", src):
        return
    uid, q = int(m.group(1)), re.search(r"Soraw #(\d+)", src)
    try:
        await ctx.bot.send_message(uid, faq.ANSWER.format(t=html.escape(msg.text)), parse_mode=ParseMode.HTML, reply_markup=play_kb(lang_of(uid)))
    except TelegramError as e:
        return await send(ctx.bot, CFG["admin"], f"⚠️ Juwap barmadı: {html.escape(str(e))[:200]}")
    if q:
        db.support_done(int(q.group(1)), "owner")
    await send(ctx.bot, CFG["admin"], "✅ Juwap jiberildi")


async def on_faq_btn(update: Update, ctx):
    """Mavzu tugmasi: javob shu xabarning o'rnida (tugmalar qoladi); «✍️ Adminge jazıw» — keyingi xabar 10 daqiqa ichida egasiga."""
    q, uid = update.callback_query, update.effective_user.id
    item = q.data.split(":", 1)[1]
    await q.answer()
    if item == "ask":
        _sq.setdefault(uid, [0.0, [], 0.0])[2] = time.time() + 600
        return await send(ctx.bot, uid, faq.ASK)
    text = faq.answer(item)
    if not text:
        return
    try:
        await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=faq_kb(), disable_web_page_preview=True)
    except TelegramError as e:
        if "not modified" not in str(e).lower():
            await send(ctx.bot, uid, text, reply_markup=faq_kb())


async def on_sp_btn(update: Update, ctx):
    """Kompyuterdagi agent tayyorlagan javob loyihasi ostidagi «✅ Jiberiw» (faqat egasi): «📝» qatoridan keyingi matn o'yinchiga boradi.
    Bu savolga avval javob berilgan bo'lsa — ogohlantiradi, tugma «Jáne jiberiw» ga aylanadi."""
    q = update.callback_query
    if not CFG.get("admin") or update.effective_user.id != CFG["admin"]:
        return await q.answer()
    parts = q.data.split(":")
    if parts[1] == "ok":
        return await q.answer("✅ Jiberilgen")
    qid, force = int(parts[1]), len(parts) > 2
    row, body = db.support_get(qid), (getattr(q.message, "text", None) or "")
    tail = body.split("📝", 1)[1] if "📝" in body else ""
    draft = tail.split("\n", 1)[1].strip() if "\n" in tail else ""
    if not row or not draft:
        return await q.answer("Soraw yamasa loyiha tabılmadı", show_alert=True)
    if row["ans_ts"] and not force:
        await q.answer("Bul sorawǵa aldın juwap berilgen!", show_alert=True)
        try:
            await q.edit_message_reply_markup(Kb([[Btn("⚠️ Jáne jiberiw", callback_data=f"sp:{qid}:f")]]))
        except TelegramError:
            pass
        return
    try:
        await ctx.bot.send_message(row["uid"], faq.ANSWER.format(t=html.escape(draft)), parse_mode=ParseMode.HTML,
                                   reply_markup=play_kb(lang_of(row["uid"])))
    except TelegramError:
        return await q.answer("Jiberip bolmadı — oyınshı bottı toqtatqan bolıwı múmkin", show_alert=True)
    db.support_done(qid, "draft")
    await q.answer("✅ Jiberildi")
    try:
        await q.edit_message_reply_markup(Kb([[Btn(f"✅ Jiberildi · {time.strftime('%H:%M')}", callback_data="sp:ok")]]))
    except TelegramError:
        pass


async def cmd_panel(update: Update, ctx):
    """Bot egasi uchun: /panel — ilova ichidagi panelni ochadigan tugma (Prime, olmos va tanga berish, jurnal, shikoyatlar)."""
    if not _owner(update):
        return
    kb = Kb([[Btn("⚙️ Paneldi ashıw", web_app=WebAppInfo(url=CFG["url"] + "/?panel=1"))]])
    await send(ctx.bot, update.effective_chat.id, "⚙️ <b>Iyesi paneli</b>\n\nOyınshını izlew, Prime, almaz hám teńge beriw, jurnal, shaǵımlar.\n\n"
                                                  "Tez buyrıqlar: <code>/prime id 30</code> · <code>/almaz id 100</code> · <code>/tenge id 500</code>", reply_markup=kb)


async def granted(bot, uid, kind, amount, res):
    """O'yinchiga xabar: sizga Prime, olmos yoki tanga berildi."""
    lang = lang_of(uid)
    text = (A(lang, "tg_gift_prime", d=amount, t=_until(res["pro"])) if kind == "prime" else A(lang, "tg_gift_gems", n=amount, g=res["gems"]) if kind == "gems"
            else A(lang, "tg_gift_coins", n=amount, c=res["coins"]))
    try:
        await bot.send_message(uid, text, parse_mode=ParseMode.HTML, reply_markup=play_kb(lang))
    except TelegramError:
        pass                                                # botni ochmagan yoki to'xtatgan — ilovada baribir ko'radi


async def ref_got(bot, uid, friend, coins, gems, days):
    """Do'st chaqirgan odamga xabar: do'stingiz o'ynadi — mukofot berildi."""
    lang = lang_of(uid)
    try:
        await bot.send_message(uid, A(lang, "tg_ref_got", p=html.escape(friend or "—"), c=coins, g=gems, d=days),
                               parse_mode=ParseMode.HTML, reply_markup=play_kb(lang))
    except TelegramError:
        pass                                                # botni ochmagan yoki to'xtatgan — ilovada baribir ko'radi


async def remind_prime(bot, rows):
    """Prime muddati yaqinda tugaydiganlarga eslatma. rows: [(uid, ism, tugash vaqti)]."""
    sent = 0
    for uid, _, until in rows:
        lang = lang_of(uid)
        try:
            await bot.send_message(uid, A(lang, "tg_prime_soon", d=max(1, round((until - time.time()) / 86400))), parse_mode=ParseMode.HTML)
            sent += 1
        except TelegramError:
            pass
        await asyncio.sleep(0.06)
    return sent


async def cmd_survey(update: Update, ctx):
    """Bot egasi uchun: /sorawnama — ilova ichidagi so'rovnoma natijalari."""
    if not _owner(update):
        return
    sv = meta.SURVEYS.get((ctx.args[0] if ctx.args else "").lower()) or meta.SURVEY      # /sorawnama s1 — aldınǵı sorawnama
    n, st, texts = db.survey_stats(sv["id"])
    L = APP["kaa"]
    out = [f"📋 <b>Sorawnama nátiyjeleri</b> ({sv['id']}) — {n} adam juwap berdi"]
    for q, opts, *_ in sv["qs"]:
        tot = sum(st.get(q, {}).values()) or 1
        out.append("\n<b>" + html.escape(L["sv_q_" + q]) + "</b>")
        for o in sorted(opts, key=lambda o: -st.get(q, {}).get(o, 0)):
            c = st.get(q, {}).get(o, 0)
            out.append(f"{html.escape(L['sv_' + q + '_' + o])} — <b>{c}</b> ({round(100 * c / tot)}%)")
    chat = update.effective_chat.id
    if (sv.get("text") or ("",))[0] != "nick":
        if texts:
            out.append("\n<b>Usınıslar:</b>")
            out += [f"• {html.escape(str(name))}: {html.escape(a)}" for name, a in texts]
        return await send(ctx.bot, chat, "\n".join(out)[:4000])
    await send(ctx.bot, chat, "\n".join(out)[:4000])
    # Instagram járdemshileri: jazılıwshıları kóbi birinshi; nik, jazılıwshılar, Stories, Collab (tek bot iyesine, jeke chatta)
    rank = {o: i for i, o in enumerate("edcba")}
    rows = sorted((r for r in db.survey_rows(sv["id"]) if r[2].get("ig") == "yes"),
                  key=lambda r: (rank.get(r[2].get("fol"), 9), {"yes": 0, "maybe": 1}.get(r[2].get("collab"), 2), r[2].get("story") != "yes"))
    if not rows:
        return
    lines = []
    for uid, name, a in rows:
        nick = a.get("_text") or ""
        who = (f"@{html.escape(nick)}" if nick else "<i>nik jazbaǵan</i>") + f" · {html.escape(str(name))}"
        tags = [html.escape(L.get("sv_fol_" + a.get("fol", ""), "?"))]
        tags += ["🤝 collab"] if a.get("collab") == "yes" else ["🤔 collab (kóreyin)"] if a.get("collab") == "maybe" else []
        tags += ["📲 stories"] if a.get("story") == "yes" else []
        lines.append(f"• {who} — " + " · ".join(tags))
    head, buf = f"📸 <b>Instagram járdemshileri</b> — {len(rows)} adam\n", []
    for ln in lines:                                        # Telegram sheklewi: bir xabar 4096 belgi
        if sum(len(x) + 1 for x in buf) + len(ln) > 3600:
            await send(ctx.bot, chat, head + "\n".join(buf)); head, buf = "", []
        buf.append(ln)
    await send(ctx.bot, chat, head + "\n".join(buf))


async def report(bot, admin, who, whom, lines, why="other"):
    """O'yinchi ustidan shikoyat — bot egasiga xabar (sababi bilan)."""
    from texts import APP
    reason = APP["kaa"].get("rep_" + why, why)
    said = "\n".join("— " + html.escape(x[:160]) for x in lines) or "— (chatqa jazbaǵan)"
    await bot.send_message(admin, f"🚩 <b>Shaǵım</b>\nKim: {html.escape(who[1])} (<code>{who[0]}</code>)\n"
                                  f"Kim ústinen: <b>{html.escape(whom[1])}</b> (<code>{whom[0]}</code>)\nSebebi: {html.escape(reason)}\n\nSońǵı jazǵanları:\n{said}\n\n"
                                  f"Shetletiw: <code>/ban {whom[0]}</code>", parse_mode=ParseMode.HTML)


VC_ACTS = (("1", "🚫 1 kún"), ("7", "🚫 7 kún"), ("30", "🚫 30 kún"), ("0", "⛔ Máńgi"), ("f", "🎧 Tolıq"), ("x", "✅ Ban joq"))


def vc_kb(cid):
    b = [Btn(lbl, callback_data=f"vc:{cid}:{a}") for a, lbl in VC_ACTS]
    return Kb([b[:3], b[3:]])


def vc_excerpt(text, limit):
    """ASR matni: so'kinishlar qalin va tagi chizilgan; uzun bo'lsa — faqat ular atrofidagi so'zlar («…» bilan)."""
    import voicecheck
    ws = (text or "").split()
    bad = [i for i, w in enumerate(ws) if voicecheck.match(w)]
    keep = set(range(len(ws))) if len(" ".join(ws)) <= limit or not bad else {j for i in bad for j in range(i - 8, i + 9) if 0 <= j < len(ws)}
    out, prev = [], -1
    for i in sorted(keep):
        if i != prev + 1:
            out.append("…")
        out.append(f"<b><u>{html.escape(ws[i])}</u></b>" if i in bad else html.escape(ws[i]))
        prev = i
    if ws and prev < len(ws) - 1:
        out.append("…")
    s = " ".join(out)
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + " …"


async def voice_note(bot, admin, d, cut):
    """Ovoz tekshiruvi natijasi — bot egasiga: kim, nechta shikoyat, topilgan so'zlar, matn (so'kinishlar ajratilgan), kesilgan ovoz
    (bo'lsa) va qaror tugmalari. Qarorni faqat egasi qiladi (server.voice_act)."""
    from texts import APP
    import collections
    reason = APP["kaa"].get("rep_" + (d["why"] or "other"), d["why"] or "")
    st = {"done": f"Tekserildi: sońǵı {d['speech']:.0f} s dawısı", "nospeech": "Dawısta sóylemegen (tek chat)",
          "fail": "⚠️ Dawıs tekserilmedi — tekseriw xızmeti juwap bermedi"}.get(d["state"], d["state"])
    lines = [f"🎙 <b>Dawıs tekseriwi #{d['id']}</b>", f"Kim ústinen: <b>{html.escape(d['name'] or '')}</b> (<code>{d['whom']}</code>)",
             f"Shaǵım: {html.escape(reason)} · {len(d['reporters'])} adam", st]
    for mark, part in (("🔴 Sógis: ", [h for h in d["hits"] if not h.get("weak")]),
                       ("🟡 Gúmanlı (model basqa sózdi de solay jazıwı múmkin — tıńlap kóriń): ", [h for h in d["hits"] if h.get("weak")])):
        if part:
            c = collections.Counter(h["w"] for h in part)
            lines.append(mark + ", ".join(f"«{html.escape(w)}»" + (f" ×{n}" if n > 1 else "") for w, n in c.most_common()))
    if not d["hits"] and d["state"] == "done":
        lines.append("🟢 Dawısta sógis tabılmadı")
    if d["thits"]:
        lines.append("💬 Chatta: " + ", ".join(f"«{html.escape(w)}»" for w, _ in d["thits"][:8]))
    if d["muted"]:
        lines.append("🔇 Mikrofonı oyın aqırına shekem óshirildi")
    head = "\n".join(lines)
    if cut:
        body = vc_excerpt(d["text"], max(100, 1000 - len(head)))
        await bot.send_voice(admin, cut, caption=head + ("\n\n" + body if body else ""), parse_mode=ParseMode.HTML, reply_markup=vc_kb(d["id"]))
    else:
        body = vc_excerpt(d["text"], 3000)
        await bot.send_message(admin, head + ("\n\n📝 " + body if body else ""), parse_mode=ParseMode.HTML, reply_markup=vc_kb(d["id"]))


async def bio_note(bot, uid, r):
    """Bio tekshiruvi natijasi odamga: kunning hamma tasodifiy tekshiruvida havola bor edi — sovg'a (ovozsiz xabar); topilmadi —
    «siz o'chirib tashlagansiz» (bugungi sovg'a yo'q; BIO_MISS_OFF kun ketma-ket bo'lsa — kuzatish to'xtadi)."""
    lang = lang_of(uid)
    kb = Kb([[SBtn(A(lang, "tg_bio_btn"), "success", web_app=WebAppInfo(url=CFG["url"] + "/?tk=1"))]])
    if r["ev"] == "on":                                     # tugmasiz: bot havolani o'zi topdi — kuzatish yoqildi
        text = A(lang, "tg_bio_on_late" if r["late"] else "tg_bio_on", n=meta.BIO_GEMS, c=meta.BIO_CHECKS)
        return await send(bot, uid, text, reply_markup=kb, disable_notification=True)
    if r["ev"] == "paid":
        if not r["paid"]:
            return
        text = A(lang, "tg_bio_bonus" if r["bonus"] else "tg_bio_paid", n=r["paid"] + r["bonus"], b=r["bonus"], d=r["streak"], c=meta.BIO_CHECKS)
        return await send(bot, uid, text, reply_markup=kb, disable_notification=True)
    text = A(lang, "tg_bio_off" if r["off"] else "tg_bio_bad", n=meta.BIO_GEMS, d=meta.BIO_MISS_OFF)
    return await send(bot, uid, text, reply_markup=kb)


async def story_note(bot, uid):
    """Story qo'yganiga 24 soat o'tdi (Telegram o'chirdi), yangisi yo'q: sovg'a to'xtadi — yangisini qo'ysa yana olmos."""
    lang = lang_of(uid)
    kb = Kb([[SBtn(A(lang, "tg_bio_btn"), "success", web_app=WebAppInfo(url=CFG["url"] + "/?tk=1"))]])
    return await send(bot, uid, A(lang, "tg_story_gone", n=meta.STORY_GEMS), reply_markup=kb)


async def voice_ban_dm(bot, uid, days, until, cut):
    """Chetlatilgan odamga: necha kunga va «shu uchun» — o'zining kesilgan ovozi bilan."""
    lang = lang_of(uid)
    text = A(lang, "vc_ban_dm", d=days, u=_until(max(0, (until or 0) - int(time.time())))) if days else A(lang, "vc_ban_dm_p")
    try:
        if cut:
            await bot.send_voice(uid, cut, caption=text[:1024])
        else:
            await bot.send_message(uid, text)
    except TelegramError:
        pass                                                # botni to'xtatgan bo'lishi mumkin — ilovada baribir kira olmaydi


async def on_vcheck(update: Update, ctx):
    """Ovoz tekshiruvi xabaridagi tugmalar (faqat bot egasi): ban (1/7/30 kun, butunlay), ban yo'q, to'liq ovozni tinglash."""
    q = update.callback_query
    if not CFG.get("admin") or update.effective_user.id != CFG["admin"]:
        return await q.answer()
    _, cid, act = q.data.split(":")
    if act == "n" or not CFG.get("on_voice"):
        return await q.answer()
    try:
        res = await CFG["on_voice"](int(cid), act, ctx.bot)
    except Exception:
        log.exception("ovoz tekshiruvi tugmasi")
        return await q.answer("Qátelik", show_alert=True)
    await q.answer(res[:190] if res else "🎧")
    if res and act != "f":
        try:
            await q.edit_message_reply_markup(Kb([[Btn(res[:60], callback_data=f"vc:{cid}:n"), Btn("🎧 Tolıq", callback_data=f"vc:{cid}:f")]]))
        except TelegramError:
            pass


async def cmd_primebaha(update: Update, ctx):
    """Bot egasi uchun: ilovada ko'rsatiladigan Prime narxi (so'm) — /primebaha <hafta> <oy> <yil>, masalan /primebaha 7000 20000 150000."""
    if not _owner(update):
        return
    chat = update.effective_chat
    try:
        w, m, y = (int(x.replace(" ", "").replace("_", "")) for x in (ctx.args or [])[:3])
        ok = len(ctx.args) == 3 and meta.set_prime_som(w, m, y)
    except ValueError:
        ok = False
    cur = meta.prime_som()
    txt = "✅ Saqlandı." if ok else "Qollanıw: <code>/primebaha 7000 20000 150000</code> — 1 hápte, 1 ay, 1 jıl (sum)."
    await send(ctx.bot, chat.id, f"{txt}\nHázir: 1 hápte — {cur['w']:,} · 1 ay — {cur['m']:,} · 1 jıl — {cur['y']:,} sum".replace(",", " "))


# ---------------------------------------------------------------- mektep rejimi (meta.py): o'quvchi botda sinf kodi, ism va shartga rozilik
# O'quvchi: /mektep (/maktab yoki kirill «/Мактаб», «/Мектеп» — Telegram ularni buyruq deb bilmaydi, oddiy matn bo'lib keladi) yoki sinf
# rahbari bergan havola (?start=mk_<kod>). Kod → ism-familiya → «Kelisemen» → sovg'a (server.school_join_manual), cheklov darhol ishlaydi.
# Bot egasi: /klass (sinflar, kod va havola, ro'yxat), /sabaq (dars va kechki vaqt, ta'til), /mektepten <id> (rejimdan chiqarish).
MK_TTL = 900                                                # anketa shuncha soniya kutadi (keyin /mektep qaytadan)
MK_TRIES = 5                                                # bir odam soatiga ko'pi bilan shuncha noto'g'ri kod yoza oladi
MK_CMD_RE = re.compile(r"^/(мактаб|мектеп|maktab|mektep)(@\w+)?$", re.I)
MK_DAYS_TXT = ("dú", "si", "sá", "pi", "ju", "sh", "ek")      # hafta kunlari (qisqa, qoraqalpoqcha) — egasiga
_mk = {}                                                    # uid → {"step": "code" | "name" | "ok", "cls", "name", "exp"}
_mk_bad = {}                                                # uid → oxirgi soatdagi noto'g'ri kodlar vaqti


def _sp(n):
    return f"{n:,}".replace(",", " ")


def mk_texts(lang):
    """(shart, o'yin vaqti) qatorlari — hozirgi jadval bo'yicha."""
    s = meta.mk_sched()
    rule = A(lang, "tg_mk_rule", l=s["l"], b=s["b"])
    sched = A(lang, "tg_mk_sched_kan", c=s["c"], b=s["b"]) if s["kan"] else A(lang, "tg_mk_sched", a=s["a"], b=s["b"], c=s["c"])
    return rule, sched


def mk_intro(lang):
    rule, sched = mk_texts(lang)
    return A(lang, "tg_mk_intro", k=meta.MK_MONTHS, coins=_sp(meta.MK_COINS), gems=meta.MK_GEMS, rule=rule, sched=sched)


def mk_cancel_kb(lang):
    return Kb([[Btn(A(lang, "tg_mk_no"), callback_data="mk:no")]])


async def mk_begin(bot, uid, lang, code=""):
    """/mektep yoki sinf havolasi: rejimdagi o'quvchiga — holati; ilovaga kirmaganga — avval ilova; qolganlarga — shart va kod (havolada
    kod bo'lsa — darhol ism so'raladi)."""
    r = db.mk_get(uid)
    if r and r["act"]:
        _mk.pop(uid, None)
        return await send(bot, uid, A(lang, "tg_mk_me", c=html.escape(r["cls"]), n=html.escape(r["name"]), m=r["months"], k=meta.MK_MONTHS,
                                      sched=mk_texts(lang)[1]), reply_markup=play_kb(lang))
    if not db.get_user(uid):
        return await send(bot, uid, A(lang, "tg_mk_app"), reply_markup=play_kb(lang))
    _mk[uid] = {"step": "code", "exp": time.time() + MK_TTL}
    if code:
        return await mk_code(bot, uid, lang, code, intro=True)
    await send(bot, uid, mk_intro(lang) + "\n\n" + A(lang, "tg_mk_ask_code"), reply_markup=mk_cancel_kb(lang))


async def mk_code(bot, uid, lang, text, intro=False):
    now = time.time()
    bad = _mk_bad.setdefault(uid, [])
    bad[:] = [x for x in bad if now - x < 3600]
    if len(bad) >= MK_TRIES:
        _mk.pop(uid, None)
        return await send(bot, uid, A(lang, "tg_mk_wait"))
    code = re.sub(r"\s+", "", str(text))
    cls = db.mk_class_by_code(code) if re.fullmatch(r"\d{5}", code) else None
    if not cls:
        bad.append(now)
        return await send(bot, uid, (mk_intro(lang) + "\n\n" if intro else "") + A(lang, "tg_mk_bad"), reply_markup=mk_cancel_kb(lang))
    if db.mk_count(cls) >= meta.MK_CAP:
        _mk.pop(uid, None)
        return await send(bot, uid, A(lang, "tg_mk_full"))
    _mk[uid] = {"step": "name", "cls": cls, "exp": now + MK_TTL}
    await send(bot, uid, (mk_intro(lang) + "\n\n" if intro else "") + A(lang, "tg_mk_ask_name", c=html.escape(cls)), reply_markup=mk_cancel_kb(lang))


async def mk_name(bot, uid, lang, text):
    st, name = _mk[uid], meta.mk_name_ok(text)
    if not name:
        return await send(bot, uid, A(lang, "tg_mk_badname"), reply_markup=mk_cancel_kb(lang))
    st.update(step="ok", name=name, exp=time.time() + MK_TTL)
    kb = Kb([[SBtn(A(lang, "tg_mk_yes"), "success", callback_data="mk:ok"), Btn(A(lang, "tg_mk_no"), callback_data="mk:no")]])
    await send(bot, uid, A(lang, "tg_mk_check", c=html.escape(st["cls"]), n=html.escape(name), rule=mk_texts(lang)[0]), reply_markup=kb)


async def mk_text(update: Update, ctx):
    """Shaxsiy chatdagi matn mektep rejimiga tegishlimi: «/Мактаб» (kirill) yoki ochiq anketaning navbatdagi javobi. True — shu yerda ishlandi."""
    msg, user = update.effective_message, update.effective_user
    text, uid = msg.text.strip(), user.id
    if MK_CMD_RE.match(text):
        await mk_begin(ctx.bot, uid, lang_of(uid))
        return True
    st = _mk.get(uid)
    if not st:
        return False
    if time.time() > st["exp"]:
        _mk.pop(uid, None)
        return False
    if st["step"] == "code":
        await mk_code(ctx.bot, uid, lang_of(uid), text)
    else:                                                   # ism (rozilik kutilayotganda yangi matn — ismni tuzatish)
        await mk_name(ctx.bot, uid, lang_of(uid), text)
    return True


async def cmd_mektep(update: Update, ctx):
    """/mektep, /maktab — o'quvchi mektep rejimiga yoziladi (faqat shaxsiy chatda)."""
    chat, user = update.effective_chat, update.effective_user
    if chat.type != "private" or not user:
        return
    await mk_begin(ctx.bot, user.id, lang_of(user.id))


async def on_mk_btn(update: Update, ctx):
    """«✅ Kelisemen» — rejimga yoziladi, sovg'a beriladi; «✖️ Biykar etiw» — anketa yopiladi."""
    q, uid = update.callback_query, update.effective_user.id
    lang, act, st = lang_of(uid), q.data.split(":")[1], _mk.get(uid)
    await q.answer()
    try:
        await q.edit_message_reply_markup(None)
    except TelegramError:
        pass
    if act == "no":
        _mk.pop(uid, None)
        return await send(ctx.bot, uid, A(lang, "tg_mk_cancel"))
    if not st or st.get("step") != "ok" or time.time() > st["exp"] or not db.mk_class(st["cls"]):
        _mk.pop(uid, None)
        return await send(ctx.bot, uid, A(lang, "tg_mk_expired"))
    cls, name = st["cls"], st["name"]
    if db.mk_count(cls) >= meta.MK_CAP:
        _mk.pop(uid, None)
        return await send(ctx.bot, uid, A(lang, "tg_mk_full"))
    _mk.pop(uid, None)
    res = (CFG.get("school") or meta.school_join)(uid, cls, name)
    if res is None:
        return await send(ctx.bot, uid, A(lang, "tg_mk_app"), reply_markup=play_kb(lang))
    sched = mk_texts(lang)[1]
    text = (A(lang, "tg_mk_done", c=html.escape(cls), n=html.escape(name), t=_until(res["pro"]), coins=_sp(meta.MK_COINS), gems=meta.MK_GEMS,
              k=meta.MK_MONTHS, sched=sched) if res["first"] else A(lang, "tg_mk_back", c=html.escape(cls), n=html.escape(name), sched=sched))
    await send(ctx.bot, uid, text, reply_markup=play_kb(lang))


async def school_note(bot, kind, uid, *a):
    """O'quvchiga botdan: 'prime' — navbatdagi oy Prime berildi (m, res); 'out' — bot egasi rejimdan chiqardi."""
    lang = lang_of(uid)
    if kind == "prime":
        m, res = a
        text = A(lang, "tg_mk_prime", t=_until(res["pro"]), m=m, k=meta.MK_MONTHS)
    else:
        text = A(lang, "tg_mk_out")
    try:
        await bot.send_message(uid, text, parse_mode=ParseMode.HTML, reply_markup=play_kb(lang))
    except TelegramError:
        pass


def mk_cfg_text():
    """Egasiga: hozirgi jadval (qoraqalpoqcha)."""
    c = meta.mk_cfg()
    days = ", ".join(MK_DAYS_TXT[d] for d in sorted(c["days"]) if 0 <= d < 7) or "joq"
    (l0, l1), (n0, n1) = c["les"], c["night"]
    return (f"📚 Sabaq: <b>{meta.hm(l0)}–{meta.hm(l1)}</b> ({days})" + (" · <b>kanikul</b> (sabaq waqtı ashıq)" if c["kan"] else "")
            + f"\n🌙 Keshki jabıq: <b>{meta.hm(n0)}–{meta.hm(n1)}</b>")


def mk_admin_text():
    rows = db.mk_classes()
    total = sum(r[2] for r in rows)
    lines = [f"🏫 <b>Mektep rejimi</b> — {len(rows)} klass, {total} oqıwshı", ""]
    lines += [f"{html.escape(n)} · kod <code>{code}</code> · {k}/{meta.MK_CAP}" for n, code, k in rows] or ["Klass ele joq."]
    return "\n".join(lines + ["", mk_cfg_text(), "",
                              "<code>/klass 7A 7B 8A</code> — jańa klass (kod hám silteme)",
                              "<code>/klass 7A</code> — klass dizimi",
                              "<code>/klass -7A</code> — bos klasstı óshiriw",
                              "<code>/sabaq</code> — waqıttı ózgertiw",
                              "<code>/mektepten id</code> — rejimnen shıǵarıw"])


def mk_link(bot, code):
    return f"https://t.me/{bot.username}?start=mk_{code}"


async def cmd_klass(update: Update, ctx):
    """Bot egasi uchun: /klass — sinflar; /klass 7A 7B — yangi sinflar (kod va havola); /klass 7A — sinf ro'yxati; /klass -7A — bo'sh sinfni o'chirish."""
    if not _owner(update):
        return
    chat, bot, a = update.effective_chat, ctx.bot, ctx.args or []
    if not a:
        return await send(bot, chat.id, mk_admin_text())
    if len(a) == 1 and a[0].startswith("-"):
        name = meta.mk_cls_name(a[0][1:])
        ok = bool(name) and db.mk_class_del(name)
        return await send(bot, chat.id, f"🗑 {html.escape(name)} óshirildi." if ok else "Óshirilmedi: bunday klass joq yamasa onda oqıwshı bolǵan.")
    names = [meta.mk_cls_name(x) for x in a]
    if None in names:
        bad = ", ".join(html.escape(x) for x, n in zip(a, names) if n is None)
        return await send(bot, chat.id, f"❌ Klass atı túsiniksiz: {bad}\nMısalı: <code>/klass 7A 7B 10V</code>")
    if len(names) == 1 and db.mk_class(names[0]):           # bar sinf — o'quvchilar ro'yxati (ismlar faqat egasiga)
        c, ms = db.mk_class(names[0]), db.mk_members(names[0])
        on = [m for m in ms if m["act"]]
        out = [m for m in ms if not m["act"]]
        day = lambda ts: time.strftime("%d.%m", time.gmtime(ts + 5 * 3600))
        lines = [f"🏫 <b>{html.escape(c['name'])}</b> · kod <code>{c['code']}</code> · {len(on)}/{meta.MK_CAP}", mk_link(bot, c["code"]), ""]
        lines += [f"{i}. {html.escape(m['name'])} — <code>{m['uid']}</code> · {day(m['ts'])} · Prime {m['months']}/{meta.MK_MONTHS}"
                  for i, m in enumerate(on, 1)] or ["Ele hesh kim qosılmaǵan."]
        if out:
            lines += ["", "Shıǵarılǵanlar:"] + [f"• {html.escape(m['name'])} — <code>{m['uid']}</code>" for m in out]
        text = "\n".join(lines)
        return await send(bot, chat.id, text if len(text) < 4000 else text[:3990] + "…")
    made = [(n, meta.mk_class_new(n)) for n in names]
    lines = ["🏫 <b>Klasslar</b> — kodtı yamasa siltemeni klass basshısına jiberiń:", ""]
    lines += [f"<b>{html.escape(n)}</b> · kod <code>{code}</code>\n{mk_link(bot, code)}" for n, code in made if code]
    rule, sched = mk_texts("kaa")
    lines += ["", "Oqıwshılarǵa jiberiw ushın úlgi:", "<i>«Mafia» oyınında Mektep rejimi: 3 ay Prime, "
              f"{_sp(meta.MK_COINS)} teńge hám {meta.MK_GEMS} 💎. {html.escape(re.sub(r'<[^>]+>', '', rule))} Qosılıw: joqarıdaǵı silteme.</i>"]
    await send(bot, chat.id, "\n".join(lines))


async def cmd_sabaq(update: Update, ctx):
    """Bot egasi uchun: /sabaq — mektep rejimi jadvali; /sabaq 08:00-14:00 — dars vaqti; /sabaq kun 1-6 — dars kunlari (1 = dushanba);
    /sabaq tun 20:00-08:00 — kechki yopiq vaqt; /sabaq kanikul — ta'til (dars vaqti ochiq), /sabaq kanikul joq — ta'til tugadi."""
    if not _owner(update):
        return
    chat, a = update.effective_chat, [x.lower() for x in (ctx.args or [])]
    span = lambda x: [meta.parse_hm(t) for t in re.split(r"[-–—]", x)] if re.fullmatch(r"\d{1,2}[:.]\d{2}[-–—]\d{1,2}[:.]\d{2}", x) else None
    msg = ""
    if not a:
        pass
    elif len(a) == 1 and span(a[0]):
        x, y = span(a[0])
        msg = "❌ Sabaq baslanıwı tamamlanıwınan aldın bolıwı kerek." if None in (x, y) or x >= y else (meta.mk_set(les=[x, y]) and "✅ Saqlandı.")
    elif len(a) == 2 and a[0] in ("kun", "kún", "kunler", "kúnler"):
        m = re.fullmatch(r"([1-7])-([1-7])", a[1])
        days = list(range(int(m.group(1)) - 1, int(m.group(2)))) if m else [int(x) - 1 for x in re.findall(r"[1-7]", a[1])]
        msg = (meta.mk_set(days=sorted(set(days))) and "✅ Saqlandı.") if days else "❌ Mısalı: <code>/sabaq kun 1-6</code>"
    elif len(a) == 2 and a[0] in ("tun", "tún", "kesh"):
        sp = span(a[1]) or ([meta.parse_hm(a[1]), meta.mk_cfg()["night"][1]] if meta.parse_hm(a[1]) is not None else None)
        msg = (meta.mk_set(night=sp) and "✅ Saqlandı.") if sp and None not in sp and sp[0] != sp[1] else "❌ Mısalı: <code>/sabaq tun 20:00-08:00</code>"
    elif a[0] == "kanikul":
        on = not (len(a) > 1 and a[1] in ("joq", "yoq", "off", "0", "tamam", "bitti"))
        meta.mk_set(kan=int(on))
        msg = "✅ Kanikul: sabaq waqtı ashıq (keshki jabıq qaladı)." if on else "✅ Kanikul tamam: sabaq waqtı qaytadan jabıq."
    else:
        msg = "❌ Túsinbedim."
    usage = ("\n\n<code>/sabaq 08:00-14:00</code> — sabaq waqtı\n<code>/sabaq kun 1-6</code> — sabaq kúnleri (1 = dúyshembi)\n"
             "<code>/sabaq tun 20:00-08:00</code> — keshki jabıq waqıt\n<code>/sabaq kanikul</code> · <code>/sabaq kanikul joq</code>")
    await send(ctx.bot, chat.id, (msg + "\n\n" if msg else "") + "⏰ <b>Mektep rejimi waqtı</b>\n" + mk_cfg_text() + usage)


async def cmd_mektepten(update: Update, ctx):
    """Bot egasi uchun: /mektepten <id> — o'quvchini mektep rejimidan chiqarish (cheklov olinadi, keyingi oylar Prime'i berilmaydi)."""
    if not _owner(update):
        return
    chat, a = update.effective_chat, ctx.args or []
    if not a or not a[0].isdigit():
        return await send(ctx.bot, chat.id, "Qollanıw: <code>/mektepten id</code> (id — <code>/klass 7A</code> diziminde).")
    uid, r = int(a[0]), db.mk_get(int(a[0]))
    if not r or not r["act"]:
        return await send(ctx.bot, chat.id, "Bul adam mektep rejiminde emes.")
    (CFG.get("school_out") or db.mk_leave)(uid)
    await send(ctx.bot, chat.id, f"✅ {html.escape(r['name'])} ({html.escape(r['cls'])}) mektep rejiminen shıǵarıldı.")


# ---------------------------------------------------------------- yordamchilar (meta.mods): o'yinchini 1 kun / 1 hafta / 1 oyga chetlatish
# Egasi: /yordamchi [id | -id]. Yordamchi: botda /ban <kim> (tugmali karta), ilovada — o'yinchi profilidagi «🛡» tugmalari (server.mod_ban),
# shikoyatlar ham keladi (report_mod). Yordamchi qilgan har chetlatish egasiga yoziladi (mod_note).
MOD_RES = {"mod_no_rights": "Sizde bunıń ushın huqıq joq", "mod_no_target": "Bul adamdı shetletiwge bolmaydı", "mod_no_long": "Járdemshi eń kóbi 1 ayǵa shetlete aladı",
           "mod_no_many": "Bir saatta júdá kóp shetletiw — keyinirek", "mod_no_perm": "Ol pútkilley shetletilgen — tek iyesi ózgerte aladı"}


def _mod(update):
    u, chat = update.effective_user, update.effective_chat
    return bool(u) and chat.type == "private" and u.id in meta.mods()


def _ban_state(uid):
    until = db.ban_until(uid)
    if until is None:
        return "Házir shetletilmegen.", None
    if until == 0:
        return "⛔ Pútkilley shetletilgen (tek iyesi ózgerte aladı).", 0
    return f"🚫 Shetletilgen: {_until(max(0, until - int(time.time())))} ge shekem.", until


def mod_kb(uid, until):
    rows = [[Btn("🚫 1 kún", callback_data=f"mb:{uid}:1"), Btn("🚫 1 hápte", callback_data=f"mb:{uid}:7"), Btn("🚫 1 ay", callback_data=f"mb:{uid}:30")]]
    if until:                                               # muddatli chetlatilgan — qaytarish mumkin
        rows.append([Btn("✅ Qaytarıw", callback_data=f"mb:{uid}:0")])
    return Kb(rows) if until != 0 else None


async def mod_cmd(update: Update, ctx):
    """Yordamchining /ban va /unban buyrug'i."""
    chat, a = update.effective_chat, ctx.args or []
    un = update.effective_message.text.split()[0].lstrip("/").split("@")[0].lower() == "unban"
    if not a:
        return await send(ctx.bot, chat.id, "🛡 Qollanıw: <code>/ban at</code>, <code>/ban @username</code> yamasa <code>/ban id</code> — "
                                            "1 kún / 1 hápte / 1 ay túymeleri shıǵadı.\n<code>/unban id</code> — qaytarıw.\n\n"
                                            "Oyında da boladı: oyınshınıń ústine basıń → «🛡 Járdemshi».")
    rows = db.find_user(a[0])
    if len(rows) != 1:
        found = "\n".join(f"<code>{u}</code> — {html.escape(n or '')}" for u, n in rows) or "tabılmadı (ol oyınǵa ele kirmegen bolıwı múmkin)"
        return await send(ctx.bot, chat.id, f"Anıq bir adam kerek — id menen jazıń:\n{found}")
    uid, name = rows[0]
    days = ban_days(a[1:]) if not un else None
    if days == 0:
        return await send(ctx.bot, chat.id, "Pútkilley shetletiw — tek iyesi. Járdemshi: 1 kún · 1 hápte · 1 ay.")
    if days:                                                # «/ban id 1 week» — kartasiz, darhol
        res = (CFG.get("mod_ban") or (lambda *x: {"ok": False, "key": "mod_no_rights"}))(update.effective_user.id, uid, days, "bot")
        if not res["ok"]:
            return await send(ctx.bot, chat.id, "Bolmadı: " + MOD_RES.get(res["key"], "qátelik"))
        return await send(ctx.bot, chat.id, _ban_txt(name or str(uid), days, res.get("until", 0)))
    if un:
        res = (CFG.get("mod_ban") or (lambda *x: {"ok": False, "key": "mod_no_rights"}))(update.effective_user.id, uid, 0, "bot")
        return await send(ctx.bot, chat.id, f"✅ {html.escape(name or str(uid))} qaytarıldı." if res["ok"] else "Bolmadı: " + MOD_RES.get(res["key"], "shetletilmegen"))
    state, until = _ban_state(uid)
    await send(ctx.bot, chat.id, f"🛡 <b>{html.escape(name or str(uid))}</b> (<code>{uid}</code>)\n{state}\n\nQansha waqıtqa shetletemiz?",
               reply_markup=mod_kb(uid, until))


async def on_mod_btn(update: Update, ctx):
    """Yordamchi (yoki egasi) kartadagi «🚫 1 kún / 1 hápte / 1 ay» yoki «✅ Qaytarıw» tugmasini bosdi."""
    q, actor = update.callback_query, update.effective_user.id
    if q.data == "mb:ok" or not (actor in meta.mods() or (CFG.get("admin") and actor == CFG["admin"])) or not CFG.get("mod_ban"):
        return await q.answer()
    _, uid, days = q.data.split(":")
    uid, days = int(uid), int(days)
    res = CFG["mod_ban"](actor, uid, days, "bot")
    u = db.get_user(uid) or {}
    name = u.get("name") or str(uid)
    if not res["ok"]:
        return await q.answer(MOD_RES.get(res["key"], "Bolmadı"), show_alert=True)
    if days:
        txt = f"✅ {name}: {dur_txt('kaa', days)} shetletildi ({_until_ts(res['until'])} ge shekem)"
    else:
        txt = f"✅ {name} qaytarıldı"
    await q.answer(txt[:190])
    try:
        await q.edit_message_reply_markup(Kb([[Btn(txt[:60], callback_data="mb:ok")]]))
    except TelegramError:
        pass


async def mod_note(bot, kind, actor, uid, days, until, owner=0):
    """Chetlatilgan odamga — necha kunga va qachongacha; egasiga — yordamchi nima qilgani."""
    if kind == "ban":
        lang = lang_of(uid)
        try:
            await bot.send_message(uid, A(lang, "mod_ban_dm", d=dur_txt(lang, days), u=_until_ts(until)))
        except TelegramError:
            pass                                            # botni to'xtatgan bo'lishi mumkin — ilovaga baribir kira olmaydi
    if owner:
        who, whom = db.get_user(actor) or {}, db.get_user(uid) or {}
        what = f"{dur_txt('kaa', days)} shetletti ({_until_ts(until)} ge shekem)" if kind == "ban" else "qaytardı (shetletiw alındı)"
        await send(bot, owner, f"🛡 Járdemshi {html.escape(who.get('name') or str(actor))} (<code>{actor}</code>): "
                               f"<b>{html.escape(whom.get('name') or str(uid))}</b> (<code>{uid}</code>) — {what}\nQaytarıw: <code>/unban {uid}</code>")


async def report_mod(bot, mod, who, whom, lines, why="other"):
    """O'yinchi shikoyati yordamchiga — chetlatish tugmalari bilan."""
    reason = APP["kaa"].get("rep_" + why, why)
    said = "\n".join("— " + html.escape(x[:160]) for x in lines) or "— (chatqa jazbaǵan)"
    await bot.send_message(mod, f"🚩 <b>Shaǵım</b>\nKim ústinen: <b>{html.escape(whom[1])}</b> (<code>{whom[0]}</code>)\nSebebi: {html.escape(reason)}\n"
                                f"Shaǵım bergen: {html.escape(who[1])}\n\nSońǵı jazǵanları:\n{said}",
                           parse_mode=ParseMode.HTML, reply_markup=mod_kb(whom[0], db.ban_until(whom[0])))


async def cmd_yordamchi(update: Update, ctx):
    """Bot egasi uchun: /yordamchi — ro'yxat; /yordamchi <id yoki @username> — qo'shish; /yordamchi -<id> — olib tashlash."""
    if not _owner(update):
        return
    chat, a, bot = update.effective_chat, ctx.args or [], ctx.bot
    msg = ""
    if a:
        arg = a[0].strip()
        off = arg.startswith("-")
        arg = arg.lstrip("-")
        rows = [(int(arg), (db.get_user(int(arg)) or {}).get("name") or "")] if arg.isdigit() else db.find_user(arg)
        if len(rows) != 1:
            found = "\n".join(f"<code>{u}</code> — {html.escape(n or '')}" for u, n in rows) or "tabılmadı"
            return await send(bot, chat.id, f"Anıq bir adam kerek — id menen jazıń:\n{found}")
        uid, name = rows[0]
        if uid == CFG.get("admin"):
            return await send(bot, chat.id, "Siz iyesisiz — sizde barlıq huqıq bar.")
        if meta.mod_set(uid, not off):
            msg = (f"✅ {html.escape(name or str(uid))} (<code>{uid}</code>) járdemshi boldı." if not off
                   else f"✅ {html.escape(name or str(uid))} (<code>{uid}</code>) járdemshilikten alındı.")
            if not off:
                try:
                    await bot.send_message(uid, "🛡 <b>Siz endi «Mafia» oyınında járdemshisiz.</b>\n\nQaǵıydanı buzǵan oyınshını 1 kúnge, 1 háptege "
                                                "yamasa 1 ayǵa shetlete alasız:\n• oyında — oyınshınıń ústine basıń → «🛡 Járdemshi» túymeleri;\n"
                                                "• botta — <code>/ban at</code> yamasa <code>/ban id</code>.\n\nOyınshılardıń shaǵımları da sizge keledi. "
                                                "Hár shetletiw iyesine kórinedi.", parse_mode=ParseMode.HTML)
                except TelegramError:
                    msg += "\n⚠️ Oǵan xabar barmadı — ol botqa /start basıwı kerek (keyin oyındı qayta ashsın)."
        else:
            msg = "Ózgeris joq."
    lst = sorted(meta.mods())
    rows = "\n".join(f"• {html.escape((db.get_user(m) or {}).get('name') or '—')} (<code>{m}</code>)" for m in lst) or "Ele joq."
    await send(bot, chat.id, (msg + "\n\n" if msg else "") + f"🛡 <b>Járdemshiler</b> ({len(lst)})\n{rows}\n\n"
                             "<code>/yordamchi id</code> — qosıw · <code>/yordamchi -id</code> — alıp taslaw\n"
                             "Járdemshi oyınshını 1 kún / 1 hápte / 1 ayǵa shetlete aladı (pútkilley — tek siz).")


COMMANDS = [
    (["start"], cmd_start), (["oyin", "yangi", "game", "mafia"], cmd_new), (["qagiydalar", "qoidalar", "help", "rules"], cmd_rules),
    (["stat", "stats"], cmd_stat), (["top"], cmd_top), (["til", "lang"], cmd_lang),
    (["dukan", "dokon", "shop"], cmd_shop), (["balans", "pul", "balance"], cmd_balance), (["bonus"], cmd_bonus),
    (["ber", "give"], cmd_give), (["paysupport"], cmd_paysupport), (["refund"], cmd_refund),
    (["admin"], cmd_admin), (["ban", "unban"], cmd_ban), (["ip"], cmd_ip), (["sorawnama", "survey"], cmd_survey),
    (["rayon"], cmd_rayon), (["rayonlar"], cmd_rayons), (["prime", "almaz", "tenge", "tiyin", "kristal", "kristall", "moneta"], cmd_grant), (["aksiya"], cmd_aksiya), (["primebaha"], cmd_primebaha), (["panel"], cmd_panel), (["esabat", "dash"], cmd_dash), (["reklama", "broadcast"], cmd_reklama),
    (["viktorina", "quiz"], cmd_quiz), (["silteme", "havola", "link"], cmd_reflink), (["jardem", "yordam", "soraw"], cmd_jardem),
    (["mektep", "maktab"], cmd_mektep), (["klass", "sinf"], cmd_klass), (["sabaq", "dars"], cmd_sabaq), (["mektepten", "maktabdan"], cmd_mektepten),
    (["yordamchi", "jardemshi"], cmd_yordamchi),
]
MENUS = {
    "uz": [("yangi", "🎭 Stol ochish"), ("stat", "📊 Statistika"), ("top", "🏆 Reyting"), ("balans", "👛 Tanga va buyumlar"),
           ("bonus", "🎁 Kunlik bonus"), ("havola", "🔗 Do'st chaqirish havolasi"), ("til", "🌐 Til"), ("qoidalar", "📜 Qoidalar"), ("yordam", "❓ Savol-javob")],
    "kaa": [("oyin", "🎭 Stol ashıw"), ("stat", "📊 Statistika"), ("top", "🏆 Reyting"), ("balans", "👛 Teńge hám buyımlar"),
            ("bonus", "🎁 Kúndelik bonus"), ("silteme", "🔗 Dos shaqırıw siltemesi"), ("qagiydalar", "📜 Qaǵıydalar"), ("jardem", "❓ Soraw-juwap")],
}


async def start(token, app_url, group_room, min_players, default_lang, pay_bonus, pay_enabled=lambda uid: False,
                on_paid=lambda *a: None, admin=0, on_ban=None, stats=None, langs=None, table_moved=None, give=None, canon=None, on_member=None,
                on_coins=None, quiz_at="", on_pm=None, on_voice=None, aksiya=None, school=None, school_out=None, mod_ban=None):
    CFG.update(url=app_url, group_room=group_room, min=min_players, lang=default_lang, bonus=pay_bonus,
               pay_enabled=pay_enabled, on_paid=on_paid, admin=admin, on_ban=on_ban, stats=stats, langs=langs or list(APP),
               table_moved=table_moved, give=give, canon=canon, on_member=on_member, on_coins=on_coins, quiz_at=quiz_at, on_pm=on_pm,
               on_voice=on_voice, aksiya=aksiya, school=school, school_out=school_out, mod_ban=mod_ban)
    app = Application.builder().token(token).build()
    for names, fn in COMMANDS:
        app.add_handler(CommandHandler(names, fn))
    app.add_handler(CallbackQueryHandler(on_lang, pattern=r"^l:"))
    app.add_handler(CallbackQueryHandler(on_rayon, pattern=r"^d:\d+$"))
    app.add_handler(CallbackQueryHandler(on_tour_vote, pattern=r"^tv:\d+:\d+$"))
    app.add_handler(CallbackQueryHandler(on_quiz, pattern=r"^qz:[sn]:\d+$"))
    app.add_handler(CallbackQueryHandler(on_vcheck, pattern=r"^vc:\d+:(1|7|30|0|f|x|n)$"))
    app.add_handler(CallbackQueryHandler(on_aks_btn, pattern=r"^ak:(\d+(:f)?|ok)$"))
    app.add_handler(CallbackQueryHandler(on_bc_btn, pattern=r"^bc:(go|kb|no|x)$"))
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE & ~filters.StatusUpdate.ALL, on_bc_message), group=-1)   # /reklama xabari
    app.add_handler(CallbackQueryHandler(on_mk_btn, pattern=r"^mk:(ok|no)$"))
    app.add_handler(CallbackQueryHandler(on_mod_btn, pattern=r"^mb:(\d+:(1|7|30|0)|ok)$"))
    app.add_handler(PollAnswerHandler(on_poll_answer))
    app.add_handler(TypeHandler(Update, on_guest), group=1)  # mehmon xabari: bot a'zo bo'lmagan chatda chaqirildi
    app.add_handler(TypeHandler(Update, on_private_seen), group=2)   # shaxsiy chatdagi har qanday murojaat: bot endi bu odamga yoza oladi
    app.add_handler(MessageHandler(filters.StatusUpdate.WRITE_ACCESS_ALLOWED, on_write_access))   # ilovadagi «botga ruxsat» so'roviga rozilik
    app.add_handler(ChatMemberHandler(on_my_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(filters.StatusUpdate.MIGRATE, on_migrate))
    # guruh xabarlari: faqat oddiy va tahrirlangan xabarlar (mehmon xabari — bot a'zo bo'lmagan chatdan — bu yerga tushmaydi)
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGES & filters.ChatType.GROUPS
                                   & (filters.StatusUpdate.NEW_CHAT_MEMBERS | filters.StatusUpdate.LEFT_CHAT_MEMBER), on_group_service))
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGES & filters.ChatType.GROUPS & ~filters.COMMAND & ~filters.StatusUpdate.ALL, on_group_message))
    app.add_handler(InlineQueryHandler(on_inline))
    app.add_handler(PreCheckoutQueryHandler(on_precheckout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, on_payment))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & (filters.PHOTO | filters.Document.ALL), on_receipt))   # to'lov cheki → egasiga
    app.add_handler(CallbackQueryHandler(on_faq_btn, pattern=r"^fq:[a-z]+$"))
    app.add_handler(CallbackQueryHandler(on_sp_btn, pattern=r"^sp:(\d+(:f)?|ok)$"))
    # kirill «/Мактаб», «/Мектеп»: Telegram buni buyruq deb belgilasa ham (unda on_private_text ga tushmaydi), belgilamasa ham shu yerda
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & filters.Regex(MK_CMD_RE), cmd_mektep))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, on_private_text))   # savol-javob (faq.py)
    await app.initialize()
    CFG["main_app"] = bool(getattr(app.bot.bot, "has_main_web_app", False))
    try:
        await app.bot.set_my_commands([BotCommand(c, d) for c, d in MENUS.get(default_lang, MENUS["uz"])])
        if app_url:
            await app.bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text=APP[default_lang]["tg_play_btn"], web_app=WebAppInfo(url=app_url + "/")))
    except TelegramError as e:
        log.warning("menu: %s", e)
    await features_setup(app.bot, default_lang)
    await app.start()
    updates = (["message", "callback_query", "pre_checkout_query", "inline_query", "my_chat_member"] + (["guest_message"] if GUEST else [])
               + (["poll_answer"] if QUIZ_REWARD else []))
    await app.updater.start_polling(allowed_updates=updates)
    if TAGS:
        CFG["tags_task"] = asyncio.create_task(tags_loop(app.bot))
    log.info("Bot @%s ishga tushdi (main_app=%s)", app.bot.username, CFG["main_app"])
    return app


async def stop(app):
    if CFG.get("tags_task"):
        CFG.pop("tags_task").cancel()
    await app.updater.stop()
    await app.stop()
    await app.shutdown()
