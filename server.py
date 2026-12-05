"""Mafia Mini App: aiohttp (statik + WebSocket) + o'yin dvigateli + Telegram bot (tgbot.py)."""
import os, re, json, hmac, hashlib, time, random, asyncio, logging, collections, urllib.parse, datetime, secrets
from dataclasses import dataclass, field

from aiohttp import web, WSMsgType

import db
import cosmetics
import meta
import speech
import regions
import elo
import tour
import season
import voicecheck
import stats
from texts import ICONS, ROLES as RTXT, ITEMS, ITEM_TXT, APP, LANG_NAMES, T as TG, REPORT_WHY

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpx2").setLevel(logging.WARNING)      # ism AI so'rovlari (anthropic) jurnalni to'ldirmasin
logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
log = logging.getLogger("mafia")

E = os.environ.get
TOKEN = E("TELEGRAM_BOT_TOKEN", "")
DEV = E("DEV_AUTH") == "1"                 # faqat sinov: Telegram imzosisiz kirish
PORT = int(E("PORT", 8765))
APP_URL = E("APP_URL", "").rstrip("/")
LANGS = [x for x in E("LANGS", "kaa").split(",") if x in APP] or ["kaa"]     # yoqilgan tillar: bot faqat qoraqalpoqcha
DEFAULT_LANG = E("DEFAULT_LANG", "") if E("DEFAULT_LANG", "") in LANGS else LANGS[0]
ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
_ver = [0.0, "0"]


def web_ver():
    """Statik fayllar versiyasi (eng yangi o'zgarish vaqti): web/ yangilansa, serverni qayta ishga tushirmasdan ham mijozlar yangisini oladi."""
    t = time.time()
    if t - _ver[0] > 5:
        m = 0.0
        for root, _, files in os.walk(WEB):
            for f in files:
                m = max(m, os.path.getmtime(os.path.join(root, f)))
        _ver[:] = [t, str(int(m))]
    return _ver[1]

T_ROLES = float(E("T_ROLES", 15))           # rol kartasi: hamma «Tushundim»ni bosguncha, lekin ko'pi bilan shuncha
T_ROLES_MIN = float(E("T_ROLES_MIN", 3))    # hamma darhol bossa ham tun shundan oldin boshlanmaydi
T_DAY_MIN = float(E("T_DAY_MIN", 30))       # muhokama: hamma «tayyor» desa ham kamida shuncha davom etadi
T_NIGHT = float(E("T_NIGHT", 45))
T_NIGHT_MIN = float(E("T_NIGHT_MIN", 7))
T_DAY = float(E("T_DAY", 120))
T_VOTE = float(E("T_VOTE", 40))
T_DEFENSE = float(E("T_DEFENSE", 25))
T_VERDICT = float(E("T_VERDICT", 20))
BOT_LANG = E("BOT_LANG", "kaa")            # botlar chatga shu tilda yozadi (bo'sh bo'lsa — har kim o'z tilida ko'radi)
VOTE_GRACE = float(E("VOTE_GRACE", 7))     # hamma ovoz bergach ham shuncha soniya qoladi — gumondorni o'zgartirish mumkin
T_HUNTER = float(E("T_HUNTER", 20))
T_LASTWORD = float(E("T_LASTWORD", 20))
MIN_PLAYERS = int(E("MIN_PLAYERS", 4))
MIN_RATED = int(E("MIN_RATED", 4))         # shuncha odam bo'lsa o'yin hisobga olinadi (botlar faqat bo'sh o'rinni to'ldiradi)
MAX_PLAYERS = int(E("MAX_PLAYERS", 16))
MAX_IDLE = 2
PAY_BONUS = meta.PAY_BONUS
QUICK_WAIT = float(E("QUICK_WAIT", 60))      # yig'iladigan stol: birinchi odam o'tirgach shuncha kutadi
QUICK_ADD = float(E("QUICK_ADD", 20))        # har yangi odam sanoqqa shuncha qo'shadi
QUICK_CAP = float(E("QUICK_CAP", 180))       # lekin birinchi odam shundan ortiq kutmaydi
QUICK_FULL_WAIT = float(E("QUICK_FULL_WAIT", 30))  # stol to'lgach (QUICK_FULL odam) darhol boshlanmaydi — yana shuncha kutadi
QUICK_READY = int(E("QUICK_READY", 4))             # shuncha odam yig'ilsa (reytingli o'yin uchun yetarli) uzoq kutilmaydi:
QUICK_READY_WAIT = float(E("QUICK_READY_WAIT", 30))  # ... ko'pi bilan shuncha soniyadan keyin boshlanadi
QUICK_FULL, QUICK_FILL = 8, 6                # shuncha odam yig'ilsa uzoq kutilmaydi / botlar bilan shunchagacha to'ldiriladi
ONE_TABLE = E("ONE_TABLE", "1") != "0"         # 1 — butun ilovada bitta umumiy stol (har qanday havola shu stolga olib keladi);
                                               # 0 — har guruh va har rayonning o'z stoli (kodni stolga aylantiradigan joy: canon())
HOME_DISTRICT = E("HOME_DISTRICT", "0") == "1"    # stollar ajratilganda botdan kirgan odamning «O'ynash» tugmasi: 1 — o'z rayon stoliga; 0 (sukut) —
                                               # umumiy stolga: rayon stoliga faqat guruh tugmasi orqali o'tiriladi (Nauka 20.11.2026)
COMMON_DISTRICTS = {int(x) for x in E("COMMON_DISTRICTS", "").replace(" ", "").split(",") if x.isdigit()}   # shu rayon(lar) guruhi hozircha
                                               # umumiy stol guruhi: tugmasi umumiy stolga olib boradi, umumiy stol xabarlari shu guruhga yoziladi.
                                               # 0 — rayonga bog'lanmagan guruhlar ham (Nauka 29.11.2026: «hamma guruh umumiy stolda, faqat Chimboy o'z stolida»)
NEED_DISTRICT = E("NEED_DISTRICT", "1") != "0"    # stolga o'tirish uchun rayon tanlangan bo'lishi shart (Nauka 20.11.2026)
NEED_GROUP = E("NEED_GROUP", "1") != "0"          # ... va tanlagan rayonining rasmiy guruhiga a'zo bo'lishi shart (bot shu guruhda admin: a'zolikni ko'radi)
NEED_START = E("NEED_START", "1") != "0"          # ... va bot unga shaxsiy xabar yoza olishi shart: «botga ruxsat» — ilovada Telegram'ning o'z oynasi
                                                  # (requestWriteAccess) yoki botda Start. Sababi: guruh tugmasidan kirganlarning yarmidan ko'pi
                                                  # botda Start bosmagan, bot ularga e'lon yubora olmaydi (Nauka 26.11.2026)
MEMBER_TTL = float(E("MEMBER_TTL", 600))          # a'zolik tasdig'i shuncha soniya eslab turiladi (chiqib ketgani guruh xabaridan darhol bilinadi)
# Prime rejimi: faqat Prime o'yinchilar, botsiz, kartasiz, Elo hisoblanadi. Bitta umumiy navbat (barcha rayonlar birga).
PRIME_MIN = max(4, int(E("PRIME_MIN", "6")))      # shuncha odam yig'ilsa sanoq boshlanadi
PRIME_MAX = max(PRIME_MIN, int(E("PRIME_MAX", "12")))
PRIME_WAIT = float(E("PRIME_WAIT", "30"))         # yetarli odam yig'ilgach o'yin boshlanishigacha
PRIME_CD = float(E("PRIME_CD", "1800"))           # tashlab ketgan / qatnashmagan odam shuncha vaqt Prime'ga kira olmaydi
PRIME_NOTE_AT = int(E("PRIME_NOTE_AT", "3"))      # navbatda shuncha odam bo'lsa — boshqa Prime o'yinchilarga botdan xabar
TOUR_ON = E("TOUR", "0") == "1"                   # oylik rayonlar turnirini jadval bo'yicha o'zi ochadi (sukut: o'chiq — avval sinov turniri; u baribir ishlaydi)
TOUR_TICK = float(E("TOUR_TICK", "20"))           # turnir jadvali shuncha soniyada bir tekshiriladi
PRIME_CODE = "PRIME"                              # yig'ilayotgan Prime stolining doimiy kodi (o'yin boshlanganda stol boshqa kodga o'tadi)
PRIVATE_TABLES = E("PRIVATE_TABLES", "1") != "0"   # yagona stol rejimida ham do'stlar bilan yopiq stol ochish mumkin (faqat havola orqali kiriladi)
QUICK_OVER = float(E("QUICK_OVER", 20))      # yagona stol: o'yin tugagach natijalar shuncha soniya ko'rinadi, keyin stol o'zi qayta yig'iladi
QUICK_NEXT = float(E("QUICK_NEXT", 60))      # yangi o'yin avvalgisi tugaganidan shuncha soniya o'tgach o'zi boshlanadi
BOT_VOICE_MAX = int(E("BOT_VOICE_MAX", 2))     # bir stolda bir vaqtda yasalayotgan bot gaplari (ortig'i ovozsiz qoladi)
BOT_VOICE_WAIT = float(E("BOT_VOICE_WAIT", 7))  # bot gapi ovozi shuncha soniyada tayyor bo'lmasa — aytilmaydi
AFK_MISS = 2                                 # shuncha marta navbatini o'tkazib yuborib, umuman qatnashmagan odam keyingi o'yinga o'tqazilmaydi
OFFLINE_OUT = float(E("OFFLINE_OUT", 60))    # ochiq stolda tirik o'yinchining aloqasi uzilib, shuncha soniyada qaytmasa — o'yindan chiqqan
                                             # hisoblanadi (0 — o'chirilgan): yo'q odam «tirik» sanalib, o'yinni cho'zmasin
LIMIT_TICK = float(E("LIMIT_TICK", 5))       # kunlik o'yin vaqti cheklovi: vaqt hisobi va tekshiruv oralig'i (soniya)
LIMIT_WARN = 300                             # vaqt tugashiga shuncha soniya qolganda ogohlantirish
LIMIT_WHY = ("", "cert")                     # cheklov sababi: '' — aytilmaydi, 'cert' — sertifikatga tayyorgarlik
QUICK_MORE = (30, 20)                        # stolni boshlagan odam sanoqni qo'lda ikki marta uzaytira oladi: +30 s, keyin +20 s
QUICK_PAUSE_P = int(E("QUICK_PAUSE_P", 4))   # o'sha odam sanoqni pauza qila oladi — stolda shuncha odamgacha; oshsa pauza o'zi tugaydi
QUICK_PAUSE_MAX = float(E("QUICK_PAUSE_MAX", 120))   # bir yig'ilishda jami pauza ko'pi bilan shuncha soniya (stol osilib qolmasin)
NOTIFY_GAP = float(E("NOTIFY_GAP", 3600))    # «stol yig'ilyapti» xabari: bir odamga shu vaqt ichida ko'pi bilan bitta
NOTIFY_DELAY = float(E("NOTIFY_DELAY", 6))   # stol ochilgach shuncha kutib yuboriladi (adashib bosilgan bo'lsa yuborilmaydi)
NOTIFY_MAX = 40
TABLE2 = E("TABLE2", "1") != "0"                  # stol to'lsa va odam ko'p bo'lsa — shu stolning keyingisi ochiladi (2-stol, 3-stol …)
TABLES_MAX = max(1, min(9, int(E("TABLES_MAX", "3"))))   # bir stolning ko'pi bilan nechta nusxasi bo'ladi (asosiysi bilan birga)
PRIME_ON = E("PRIME_GAME", "0") == "1"            # Prime o'yini (navbat) ochiqmi; sukut: yopiq (Nauka 20.11.2026: «hozircha bloklab qo'y»)
RESUME = E("RESUME", "1") != "0"                  # qayta ishga tushganda ketayotgan o'yinlar saqlanadi va davom etadi (deploy o'yinni uzmaydi)
RESUME_WAIT = float(E("RESUME_WAIT", "15"))       # tiklangan o'yin davom etishidan oldin o'yinchilar qayta ulanishi uchun tanaffus
RESUME_MAX_AGE = 300                              # shundan eski saqlangan holat tiklanmaydi (server uzoq o'chib turgan)
RESUME_FILE = E("RESUME_FILE", os.path.join(os.path.dirname(os.path.abspath(db.PATH)), "resume.json"))
TABLE2_ONLINE = int(E("TABLE2_ONLINE", "15"))      # stolda shuncha odam yig'ilsa — keyingisi ochiladi (odam kam paytda hamma bitta stolda)
# Navbatdagilarga «o'yin taxminan N daqiqada tugaydi» (05.12.2026, Nauka: «odamlar 1-stol tugashini kutib qolyapti — tushunarli qilish kerak»).
# Faqat ochiq ma'lumotdan hisoblanadi: stol hajmi, nechanchi kun, o'tgan o'yinlar necha kun davom etgani — kim tirik/rollar hisobga
# olinmaydi (sir ochilmasin). Bir sikl (tun + kun) davomiyligi jonli o'yinlardan o'rganib boriladi.
ETA = {"cycle": float(E("ETA_CYCLE", 100)), "hist": {}, "at": 0.0}   # sikl, soniya (boshlang'ich taxmin); {hajm guruhi: {kun: o'yinlar}}
ETA_END = 0.7                                     # o'yin odatda sikl ichida shu joyda tugaydi (kunduzgi ovoz berishda)
ETA_SIZES = ((1, 7), (8, 11), (12, 99))           # o'yin uzunligi stol hajmiga bog'liq: ≤7 — o'rtacha 2 kun, 8–11 — 2,8, 12+ — 3,7
GUESS_COINS = int(E("GUESS_COINS", "15"))         # arvoh (o'lgan tinch o'yinchi) mafiyani to'g'ri bashorat qilsa — shuncha tanga
GROUP_FEED = E("GROUP_FEED", "1") != "0"          # guruhdagi jonli holat: kim stolga o'tirdi, o'yin boshlandi (bitta xabar yangilanib turadi)
GROUP_FEED_NEW = float(E("GROUP_FEED_NEW", 300))   # yangi yig'ilish uchun YANGI xabar (bildirishnoma bilan) — shu vaqtda ko'pi bilan bitta; orada eskisi tahrirlanadi
GROUP_NOTE_GAP = float(E("GROUP_NOTE_GAP", 600))   # «stol yig'ilyapti» xabari guruhning o'ziga: shu vaqt ichida ko'pi bilan bitta (avvalgisi o'chiriladi)
MAX_ITEM = 5
ONCE_ITEMS = ("shield", "immunity")          # himoya buyumlari: bir o'yinda har biri faqat bir marta ishlaydi

DON, MAFIA, LAWYER, SPY = "don", "mafia", "lawyer", "spy"
DOC, COM, SERGEANT, LOVER, GUARD, BUM, HUNTER, LUCKY, JUDGE, CIV = (
    "doc", "com", "sergeant", "lover", "guard", "bum", "hunter", "lucky", "judge", "civ")
MANIAC, JESTER = "maniac", "jester"
# Ayaz ata (01.12.2026, Nauka: «Ayaz ata rolin de qos, kreativlew bolsın»; tasdiqlangan qoida): tinchlar tomonida, faqat bayram mavsumida
# (season.py) va 7+ kishilik stolda, turnirda yo'q. Har tun bir kishiga sovg'a qoldiradi: o'sha tun unga hujum bo'lsa — «sehrli qor qalqoni»
# qutqaradi; sovg'a mafiya jamoasi yoki manyakka tegsa — hech narsa bo'lmaydi (03.12.2026 gacha muzlardi: ertasiga ovoz bera olmasdi —
# ovozda ✔️ yo'qligidan hamma mafiyani bilib olardi; AYAZ_FREEZE).
# O'ziga va bir odamga ketma-ket ikki tun bera olmaydi. Ertalab boshlovchi: «Ayaz ata kimgadir sovg'a qoldiribdi 🎁» (kimga — aytilmaydi).
AYAZ = "ayaz"
ROLE_ORDER = [DON, MAFIA, LAWYER, SPY, DOC, COM, SERGEANT, LOVER, GUARD, BUM, HUNTER, LUCKY, JUDGE, AYAZ, CIV, MANIAC, JESTER]
# stol tepasidagi «o'yinda kimlar bor» belgilari tartibi: mafiya jamoasi, yakka rollar, tinchlar (oddiy xalq oxirida)
CAST_ORDER = [DON, MAFIA, LAWYER, SPY, MANIAC, JESTER, COM, DOC, AYAZ, SERGEANT, LOVER, GUARD, BUM, HUNTER, LUCKY, JUDGE, CIV]
EVIL = {DON, MAFIA, LAWYER, SPY}
KILLERS = {DON, MAFIA}
GOOD = {DOC, COM, SERGEANT, LOVER, GUARD, BUM, HUNTER, LUCKY, JUDGE, AYAZ, CIV}
ACTION = {DON: "kill", MAFIA: "kill", LAWYER: "protect", SPY: "spy", DOC: "heal", COM: "check",
          LOVER: "block", GUARD: "guard", BUM: "visit", MANIAC: "mkill", AYAZ: "gift"}
AYAZ_MIN = 7                                      # Ayaz ata shu hajmdan boshlab (bayramda — har bunday stolda kafolatli)
AYAZ_FREEZE = False                               # sovg'a mafiyaga/manyakka tegsa — muzlaydimi (ertasiga ovoz bera olmaydi). O'CHIQ 03.12.2026:
                                                  # muzlagan ovoz berolmaydi → ovoz paytida faqat uning ismi yonida ✔️ chiqmaydi → hamma mafiyani
                                                  # biladi, Ayaz ata esa kimga berganini biladi (har tun bepul tekshiruv). Ayazdan keyin jonli
                                                  # o'yinlarda mafiya g'alabasi ~29% → ~19% (Nauka: «mafiyalar slaviy bop qaldı»)
OPTIONAL = [(LOVER, 5), (GUARD, 6), (LUCKY, 6), (MANIAC, 7), (HUNTER, 7), (JESTER, 8),
            (BUM, 9), (SERGEANT, 10), (JUDGE, 10)]
OPT_SKIP = {MANIAC: (7, 8, 9)}               # shu hajmdagi stolda chiqmaydi: 2 mafiya + manyak — 7–9 kishiga juda ko'p qotil
TEAM = {"civ": GOOD, "mafia": EVIL, "maniac": {MANIAC}, "jester": {JESTER}, "draw": set()}


def mafia_team(n):
    """Mafiya jamoasi stol hajmiga qarab. 7–9 kishida Don yo'q — ikkita oddiy mafiya (komissar ikkalasini ham topa oladi).
    Asos: jonli o'yinlarda 8 kishilik stolda tinchlar 10 o'yindan birortasini ham yutmagan; tools/sim_balance.py bo'yicha
    Don bilan 8/9 kishida tinchlar 21/30%, Donsiz va manyaksiz — 42/52% yutadi (boshqa hajmlar o'zgarmaydi).
    7 kishi (03.12.2026, Nauka: «mafiyalar slaviy bop qaldı»): bitta mafiya jonli o'yinlarda (faqat odamlar) ~18% yutardi, Ayaz atadan
    keyin ~10%; sim_balance: 1 mafiya — 28–31%, 2 mafiya manyaksiz — 58% (botlar; odamlarda ~10 foiz kam chiqadi).
    6 kishida bitta qoladi: 2 mafiya — 77% (juda kuchli)."""
    k = 2 if n == 7 else max(1, n // 4)                    # 4-6 → 1, 7-11 → 2, 12-15 → 3, 16 → 4
    if k == 1:
        return [MAFIA]
    if n <= 9:
        return [MAFIA, MAFIA]
    return [DON, MAFIA, LAWYER, SPY][:k]
CODE_ABC = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
BOT_NAMES = ["Aybek", "Gúlnara", "Azamat", "Ayzada", "Dáwlet", "Sárbinaz", "Berdaq", "Ayjamal",
             "Polat", "Zamira", "Marat", "Gúlzar", "Nurlan", "Aysulıw", "Baxıt", "Miyirgúl"]

PAY_MODE = E("PAY_MODE", "off")            # Telegram Stars: off | admin (faqat bot egasi sinaydi) | on
ADMIN_ID = int(E("ADMIN_ID", 0) or 0)
SHOW_CAST = E("SHOW_CAST", "0") == "1"     # stol tepasidagi rollar tasmasi (o'yindagi rollar tarkibi). Nauka 29.11.2026: «tepadagi rollar
                                           # ko'rinmasin» — sukut bo'yicha o'chiq: tarkib mijozga umuman yuborilmaydi. Faqat Nauka aytsa yoqiladi.

rooms: dict[str, "Room"] = {}
online: dict[int, set] = {}                # uid -> ulanishlar (to'lov kelganda xabar berish uchun)
LIMITS: dict[int, tuple] = {}              # uid -> (kuniga daqiqa, sabab): bot egasi qo'ygan o'yin vaqti cheklovlari (bazadan, LIMIT_TICK da yangilanadi)
SCHOOL: dict[int, str] = {}                # uid -> sinf: mektep rejimidagi o'quvchilar (dars vaqtida va kechqurun o'ynay olmaydi; bazadan, LIMIT_TICK da)
MK: dict = {}                              # mektep rejimi jadvali (meta.mk_cfg; bot egasi /sabaq bilan o'zgartiradi — LIMIT_TICK da yangilanadi)
MK_TOLD: dict[int, str] = {}               # uid -> oxirgi aytilgan ogohlantirish (bir xil gap ikki marta aytilmasin)
STATS = collections.Counter()
BDAY_GIFT = (('coins', 100), ('gems', 100), ('prime', 7))    # tug'ilgan kun sovg'asi: tanga, olmos, Prime kunlari (egasi tabrik bilan birga beradi)
BDAY_NOTE = 'tuwılǵan kún'                                # berilganlar ro'yxatidagi belgisi (takror berilmasligi shu bo'yicha tekshiriladi)
IDEA_GIFT = (('coins', 100), ('gems', 100), ('prime', 7))    # o'yinga g'oya bergan o'yinchiga rahmat sovg'asi (egasi «💡» tugmasi bilan, hammaning ko'z oldida)
IDEA_NOTE = 'ideya'                                        # berilganlar ro'yxatidagi belgisi (bir sutkada takror berilmaydi)
IDEA = {"name": None}                                      # rollar tasmasi g'oyasining muallifi (tasma oxiridagi 💡 belgisi); None — bazadan hali o'qilmagan
STARTED = time.time()
BOT = None                                 # telegram.Bot (tgbot ishga tushsa)
MEMBER: dict[int, tuple] = {}              # uid -> (guruh chat_id, a'zomi, vaqt): rayon guruhiga a'zolik tekshiruvi natijasi
MEMBER_FAKE = set() if E("GATE_FAKE", "0") == "1" else None   # sinov: shu to'plamdagilar «a'zo» (Telegram'siz); None — haqiqiy tekshiruv
PM_FAKE = set() if E("PM_FAKE", "0") == "1" else None         # sinov: bot shu to'plamdagilarga «yoza oladi» (Telegram'siz); None — haqiqiy tekshiruv
PM_PASS: dict[int, float] = {}             # uid -> vaqt: yozish ruxsatini tekshirib bo'lmadi (Telegram xatosi) — PM_TTL soniya o'tkazib turiladi
PM_TTL = 60
_bot_seq = 0
DEV_ROLES: dict[int, str] = {}             # sinov serverida: uid -> xohlagan rol


def now():
    return asyncio.get_running_loop().time()


def level(uid):
    """O'yinchi darajasi (XP bo'yicha)."""
    u = db.get_user(uid)
    return meta.lvl_info(u["xp"])[0] if u else 1


def pay_enabled(uid):
    return PAY_MODE == "on" or (PAY_MODE == "admin" and uid == ADMIN_ID and ADMIN_ID != 0)


def plural_top(counter):
    if not counter:
        return [], 0
    top = max(counter.values())
    return [k for k, v in counter.items() if v == top], top


# ---------------------------------------------------------------- ulanish
class Conn:
    def __init__(self, ws, uid, name, photo, lang):
        self.ws, self.uid, self.name, self.photo, self.lang = ws, uid, name, photo, lang
        self.room: "Room | None" = None
        self.spect = False
        self.q: asyncio.Queue = asyncio.Queue()
        self.a_t, self.a_n, self.c_t, self.e_t = 0.0, 0, 0.0, 0.0
        self.look, self.lvl, self.pro, self.tier = dict(cosmetics.DEFAULT), 1, False, 0
        self.pv_t = 0.0                                     # boshqa o'yinchi profilini oxirgi so'ragan vaqt
        self.rtt = 0                                        # mijoz o'lchagan ping (ms) — stol ovoz sifatini tanlash uchun (room_vq)
        self.inv_t, self.r_t = 0.0, -100.0
        self.q_sig = None                                   # bosh sahifaga oxirgi yuborilgan stol holati
        self.home, self.tabs = regions.COMMON, []           # o'z stoli kodi; o'ynagan boshqa guruh stollari [(kod, nom)]
        self.say, self.sn_t, self.sn_n = "", 0.0, 0         # boshlovchi aytadigan ism (kirill); ismni tuzatish chegarasi
        self.sh_t = 0.0                                     # oxirgi «ulashish» vaqti
        self.bio_t = 0.0                                    # oxirgi bio tekshiruvi (topshiriq)
        self.pq_t = -1e9                                    # oxirgi Prime so'rovi (egasiga xabar)
        self.gate_then, self.gate_on, self.gate_t = None, False, -100.0   # shart bajarilgach qilinadigan amal; «shart» oynasi ochiqmi; oxirgi tekshiruv
        self.task = asyncio.create_task(self._writer())

    async def _writer(self):
        try:
            while True:
                data = await self.q.get()
                if isinstance(data, bytes):
                    await self.ws.send_bytes(data)
                else:
                    await self.ws.send_str(data)
        except Exception as e:                              # yuborib bo'lmadi: ulanishni yopamiz — mijoz qayta ulanadi.
            if not self.ws.closed:                          # Aks holda ulanish «tirik» ko'rinib, mijozga hech narsa bormay qolardi
                log.info("yozuvchi to'xtadi (%s): %r", self.uid, e)
                asyncio.ensure_future(self.ws.close())

    def send(self, obj):
        if self.q.qsize() > 500:            # juda sekin mijoz — uzamiz
            if not self.task.done():
                self.task.cancel()
                asyncio.create_task(self.ws.close())
            return
        self.q.put_nowait(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))

    def audio(self, frame):
        if self.q.qsize() < 30:             # tiqilib qolsa — ovoz kadrlari tashlab yuboriladi
            self.q.put_nowait(frame)


@dataclass(eq=False)
class P:
    uid: int
    name: str
    photo: str = ""
    bot: bool = False
    role: str = CIV
    alive: bool = True
    ready: bool = False
    conns: set = field(default_factory=set)
    look: dict = field(default_factory=dict)
    lvl: int = 1
    pro: bool = False                                      # Prime (donat) — ismi oltin, ✦ belgisi
    tier: int = 0                                          # qo'llab-quvvatlovchi darajasi (jami donat bo'yicha): 0…4 — avatar hoshiyasi
    left: bool = False                                     # o'yin o'rtasida o'zi stoldan turgan
    quit: bool = False                                     # tirikligida o'yinni tashlab ketgan — jamoasi yutsa ham mag'lub
    acted: bool = False                                    # shu o'yinda biror narsa qildi (tanlov, ovoz, chat, gap)
    missed: int = 0                                        # ulangan holda o'tkazib yuborgan navbatlari (tun harakati, ovoz berish)
    seen: bool = False                                     # rol kartasini o'qib, «Tushundim»ni bosdi
    say: str = ""                                          # boshlovchi aytadigan ism (qozoq kirillida), bo'sh — ismsiz aytiladi
    voice: tuple = ()                                      # bot ovozi: (ovoz, balandlik, tezlik)
    off_t: float = 0.0                                     # o'yin paytida oxirgi ulanishi uzilgan vaqt (0 — ulangan)

    @property
    def on(self):
        return self.bot or bool(self.conns)


# ---------------------------------------------------------------- stol
class Room:
    def __init__(self, code, host=0, chat_id=0, title="", public=False, mode=None):
        self.code, self.host, self.chat_id, self.title = code, host, chat_id, title
        # stol turi: group — ochiq, o'zi boshlanadigan stol (guruh/rayon); private — do'stlarning yopiq stoli (boshlovchi boshlaydi);
        # prime — faqat Prime o'yinchilar, Elo hisoblanadi; tour — turnir raundi (direktor o'tqazadi va boshlaydi)
        self.mode = mode or ("group" if public else "private")
        self.public, self.task_q, self.go_now = self.mode != "private", None, False     # tez o'yin stoli: boshlovchisiz, o'zi boshlanadi
        self.q_start = 0.0                                              # yig'ilish boshlangan vaqt (QUICK_CAP shundan hisoblanadi)
        self.q_ext, self.q_extra = 0, 0.0                               # qo'lda necha marta va jami necha soniya uzaytirilgan
        self.q_pause, self.q_paused, self.q_tick = False, 0.0, 0.0      # sanoq pauzada; jami pauza soniyasi; pauza hisobining oxirgi vaqti
        self.q_full = False                                             # stol to'ldi — oxirgi kutish boshlangan
        self.q_ready = False                                            # reytingli o'yin uchun yetarli odam yig'ildi — sanoq qisqartirilgan
        self.players: dict[int, P] = {}
        self.spect: set[Conn] = set()
        self.log = collections.deque(maxlen=150)       # (ko'rinish, xabar)
        self.seq = 0
        self.tick = 0
        self.event = asyncio.Event()
        self.task: asyncio.Task | None = None
        self.empty_since = None
        self.reset()

    def reset(self):
        self.phase, self.day, self.deadline, self.total = "lobby", 0, 0.0, 0.0
        self.tick += 1
        self.acts, self.pending, self.flavored = {}, set(), set()
        self.last_heal = self.last_block = self.no_vote = None
        self.last_gift = self.frozen = None               # Ayaz ata: oxirgi sovg'a oluvchi; muzlagan (bugun ovoz bera olmaydi)
        self.doc_self_used = False
        self.com_shoot, self.com_found = False, set()     # komissar bu tun otishni tanladimi; tekshiruvda fosh bo'lganlar
        self.sus, self.com_clear = collections.Counter(), set()   # botlar nazarida kim qanchalik shubhali; tekshiruvda toza chiqqanlar
        self.claim, self.heard = None, set()              # (komissar-bot, fosh qilingan) — bot o'zini oshkor qilgan; eshitilgan ayblovlar
        self.spoke, self.quiet = set(), set()             # bugun gapirgan odamlar / kecha jim o'tirganlar
        self.last_votes, self.hanged = {}, None           # oxirgi ovoz berish; kecha osilgan odam
        self.bot_n, self.bot_t = 0, 0.0                   # shu bosqichda botlar yozgan gaplar soni; oxirgi javob vaqti
        self.guess = {}                                    # arvohlar bashorati: o'lgan o'yinchi → «mafiya» deb o'ylagan tirik o'yinchi
        self.track = {}                                    # o'yin izi (boshlang'ich rol va h.k.) — run_game to'ldiradi
        self.saved, self.replied = False, {}              # shu tunda doktor kimnidir qutqardi; bot → oxirgi javob vaqti
        self.bot_keys = collections.deque(maxlen=8)       # yaqinda aytilgan gaplar — ketma-ket bir xil jumla chiqmasin
        self.votes, self.accused, self.verdict = {}, None, {}
        self.doubles, self.jester_won, self.hunter, self.hunter_shot = set(), None, None, None
        self.lw, self.lw_until = set(), 0.0
        self.winner, self.winners, self.results, self.idle = None, [], {}, 0
        self.used = set()                                  # (uid, buyum): shu o'yinda ishlagan himoya buyumlari (bir o'yinda bir marta)
        self.why = None                                    # o'yin nega tugagani (mafiya g'alabasi: tirik qolganlar soni) — yakun oynasida ko'rsatiladi
        self.over_at = None                                # o'yin oxirigacha o'ynalib tugagan vaqt (yangi o'yin sanog'i shundan)
        self.practice = False
        self.t0 = 0.0
        self.n0 = 0.0                                      # joriy tun boshlangan vaqt (o'yin tugash taxmini uchun: eta_left)
        self.gen = getattr(self, "gen", 0) + 1             # o'yin tartib raqami: kechikkan ovoz eski o'yindan qolgan bo'lmasin
        self.muted = set()                                 # ovozida so'kinish topilib, mikrofoni shu o'yin oxirigacha o'chirilganlar (voice_mute)
        self.voicing = 0                                   # hozir yasalayotgan bot gaplari
        self.sealed = False                                # hukm natijasi hisoblab bo'lingan (e'lon kutilmoqda)

    # --- stol turidan kelib chiqadigan xususiyatlar
    @property
    def auto(self):
        """O'yin tugagach o'zi qayta yig'iladigan stol (Prime stoli qayta yig'ilmaydi: o'yinchilar umumiy navbatga qaytadi)."""
        return self.mode == "group"

    @property
    def cap(self):
        return PRIME_MAX if self.mode == "prime" else MAX_PLAYERS

    @property
    def fill(self):
        """Botlar bilan shunchagacha to'ldiriladi (Prime va turnirda bot yo'q)."""
        return 0 if self.mode in ("prime", "tour") else QUICK_FILL

    @property
    def cards(self):
        """Do'kon kartalari (qalqon, ikki ovoz, aktiv rol…) ishlaydimi: Prime va turnirda hamma teng."""
        return self.mode not in ("prime", "tour")

    # --- tanlovlar
    def alive(self, roles=None):
        return [p for p in self.players.values() if p.alive and (roles is None or p.role in roles)]

    def first(self, role):
        return next((p for p in self.players.values() if p.alive and p.role == role), None)

    def voters(self):
        return [p for p in self.alive() if p.uid not in (self.no_vote, self.frozen)]

    def humans(self):
        """Tirik va hozir ulangan odamlar."""
        return [p for p in self.alive() if p.conns]

    def verdict_voters(self):
        return [p for p in self.voters() if p.uid != self.accused]

    def weight(self, uid):
        return 1 + (self.players[uid].role == JUDGE) + (uid in self.doubles)

    def tally(self):
        c = collections.Counter()
        for u, t in self.votes.items():
            c[t] += self.weight(u)
        return c

    def verdict_counts(self):
        y = sum(self.weight(u) for u, v in self.verdict.items() if v)
        return y, sum(self.weight(u) for u, v in self.verdict.items() if not v)

    def use(self, uid, item):
        """Do'kon buyumini ishlatadi (mashq o'yinida va botlarda ishlamaydi). Himoya buyumlari (ONCE_ITEMS) bir o'yinda bir marta
        ishlaydi: zaxirasi ko'p odam har hujumdan omon qolib, o'lmas bo'lib qolmasin."""
        if item in ONCE_ITEMS and (uid, item) in self.used:
            return False
        ok = bool(uid > 0 and not self.practice and self.cards and db.use_item(uid, item))
        if ok and item in ONCE_ITEMS:
            self.used.add((uid, item))
        return ok

    def targets_for(self, p, act):
        alive = self.alive()
        if act in ("kill", "spy"):
            return [x for x in alive if x.role not in EVIL]
        if act == "protect":
            return [x for x in alive if x.role in EVIL]
        if act == "heal":
            return [x for x in alive if x.uid != self.last_heal and not (x.uid == p.uid and self.doc_self_used)]
        if act == "block":
            return [x for x in alive if x.uid not in (p.uid, self.last_block)]
        if act == "gift":                                 # Ayaz ata: o'ziga emas, bir odamga ketma-ket emas
            return [x for x in alive if x.uid not in (p.uid, self.last_gift)]
        return [x for x in alive if x.uid != p.uid]      # check, guard, visit, mkill

    # --- kim qayerda gapira oladi / eshitadi
    def speak_ch(self, p):
        ph = self.phase
        if ph in ("lobby", "roles", "over"):
            return "all"
        if not p.alive:
            if ph == "day" and p.uid in self.lw and now() < self.lw_until:
                return "all"                              # oxirgi so'z
            return "dead"
        if ph == "night":
            return "mafia" if p.role in EVIL else None
        if ph == "hunter":
            return None
        if ph == "defense":
            return "all" if p.uid == self.accused else None
        return "all"

    def can_see(self, vis, p):
        k = vis[0]
        if k == "all":
            return True
        if p is None:
            return k == "dead"                             # tomoshabin: umumiy xabarlar va arvohlar chati
        if k == "dm":
            return p.uid == vis[1]
        if k == "mafia":
            return p.role in EVIL and self.phase != "lobby"
        if k == "dead":
            return not p.alive
        return False

    # --- xabarlar
    def _push(self, vis, item):
        self.log.append((vis, item))
        self.cast(vis, item)

    def cast(self, vis, item):
        """Xabarni ko'ra oladiganlarga yuboradi (tarixga yozmasdan)."""
        for p in self.players.values():
            if p.conns and self.can_see(vis, p):
                for c in p.conns:
                    c.send(item)
        if vis[0] in ("all", "dead"):
            for c in self.spect:
                c.send(item)

    def say(self, key, to=None, vis="all", **params):
        """Tizim xabari: to=uid — shaxsiy, vis — 'all' | 'mafia' | 'dead'."""
        if to is not None and to < 0:
            return
        self.seq += 1
        ch = "dm" if to is not None else ("sys" if vis == "all" else vis)
        self._push(("dm", to) if to is not None else (vis,), {"t": "msg", "id": self.seq, "ch": ch, "key": key, "p": params})

    def chat(self, p, ch, text):
        self.seq += 1
        self._push((ch,), {"t": "msg", "id": self.seq, "ch": ch, "from": p.uid, "name": p.name, "text": text})

    def bot_say(self, b, grp, ch="all", **params):
        """Bot chatga yozadi: BOT_LANG tilida (sukut bo'yicha qoraqalpoqcha); BOT_LANG bo'sh bo'lsa mijoz
        say kaliti bo'yicha o'z tiliga o'giradi (loc)."""
        if not b.bot or self.speak_ch(b) != ch:
            return False
        keys = [f"bc_{grp}{i}" for i in range(1, BOT_PH[grp] + 1)] if grp in BOT_PH else ["bc_" + grp]
        key = random.choice([k for k in keys if k not in self.bot_keys] or keys)
        self.bot_keys.append(key)
        self.seq += 1
        self.bot_n += 1
        lang = BOT_LANG if BOT_LANG in APP else DEFAULT_LANG
        text = re.sub(r"\{(\w+)\}", lambda m: str(params.get(m.group(1), "")), APP[lang][key])
        self._push((ch,), {"t": "msg", "id": self.seq, "ch": ch, "from": b.uid, "name": b.name, "say": key, "p": params,
                           "text": text, "loc": BOT_LANG not in APP})
        if speech.enabled() and b.voice and "kaa" in APP:
            self.bot_speak(b, key, grp, params, ch, self.seq)
        return True

    def tts_want(self, kind, p, prio=2):
        """Boshlovchining shu o'yinchi haqidagi jumlasini oldindan yasashga qo'yadi (d — halok bo'ldi, h — osildi, a — ayblandi,
        s — oqlandi). Kutish mumkin bo'lgan vazifa yoki None qaytaradi."""
        return speech.event_request(kind, p.say, RTXT["kaa"][p.role][0], prio) if "kaa" in RTXT else None

    def tts_for(self, kind, p):
        return speech.event_file(kind, p.say, RTXT["kaa"][p.role][0]) if "kaa" in RTXT else None

    async def tts_wait(self, kind, ps, sec):
        """Jumla hali yasalayotgan bo'lsa, voqeani e'lon qilishdan oldin qisqa kutadi — boshlovchi ismni aytib ulgursin."""
        tasks = [t for t in (self.tts_want(kind, p, 1) for p in ps) if t]
        if tasks:
            await asyncio.wait(tasks, timeout=sec)

    def tts_warm(self, p):
        """Stol yig'ilayotganda: rolga bog'liq bo'lmagan jumlalar («ayıplanbaqta», «aqlandı»)."""
        self.tts_want("a", p, 4)
        self.tts_want("s", p, 4)

    def spoken(self, name):
        """Ko'rinadigan ism → boshlovchi aytadigan ism (stoldagilar orasidan)."""
        return next((q.say for q in self.players.values() if name in (q.name, first_name(q.name))), "")

    def bot_speak(self, b, key, grp, params, ch, mid):
        """Bot yozgan gapini ovoz bilan ham aytadi. Bo'lak keshda bo'lsa — darhol, bo'lmasa yasalgach (kechiksa — aytilmaydi)."""
        names = {k: self.spoken(v) for k, v in params.items() if isinstance(v, str)}
        clip = speech.bot_clip(APP["kaa"][key], grp, b.voice, **names)
        if not clip:
            return
        f, text, emo = clip
        item = {"t": "tts", "who": b.uid, "f": f, "id": mid}
        if speech.ready(f):
            return self.cast((ch,), item)
        if self.voicing >= BOT_VOICE_MAX:                   # navbat to'la — bu gap ovozsiz qoladi
            return
        spk, pitch, length = b.voice
        t = speech.request(f, text, emo, spk, length, pitch, prio=3, wait=BOT_VOICE_WAIT)
        if t:
            self.voicing += 1
            asyncio.ensure_future(self._speak_later(t, ch, item, self.gen, self.phase))

    async def _speak_later(self, t, ch, item, gen, phase):
        try:
            ok = await asyncio.wait_for(asyncio.shield(t), BOT_VOICE_WAIT)
        except (asyncio.TimeoutError, Exception):
            ok = False
        finally:
            self.voicing = max(0, self.voicing - 1)
        if ok and self.gen == gen and self.phase == phase:
            self.cast((ch,), item)

    # --- holat
    def lineup(self):
        """O'yindagi rollar tarkibi: [[rol, nechta], …] — stol tepasidagi belgilar uchun. Kim qaysi rolda ekani aytilmaydi.
        O'yin BOSHIDAGI rollar bo'yicha (track.role0): o'lim ham, yashirin rol almashishi ham (advokat → mafiya, serjant → komissar) buni
        o'zgartirmaydi — aks holda belgilar yashirin narsani oshkor qilib qo'yardi."""
        if self.phase == "lobby":
            return []
        n = collections.Counter(t.get("role0") for t in (getattr(self, "track", None) or {}).values())
        return [[r, n[r]] for r in CAST_ORDER if n.get(r)]

    def can_pause(self):
        """Tez o'yin stolining sanog'ini pauza qilish mumkinmi: stolda QUICK_PAUSE_P tagacha odam va pauza vaqti tugamagan."""
        if not self.public or self.mode in ("prime", "tour") or not self.deadline:
            return False
        hs = sum(1 for q in self.players.values() if not q.bot and q.conns)
        return self.q_pause or (hs <= QUICK_PAUSE_P and self.q_paused < QUICK_PAUSE_MAX)

    def view(self, p):
        ph, over = self.phase, self.phase == "over"
        evil = bool(p and p.role in EVIL and ph != "lobby")
        ps = []
        for q in self.players.values():
            show = ph != "lobby" and (over or not q.alive or q is p or (evil and q.role in EVIL))
            ps.append({"id": q.uid, "name": q.name, "photo": q.photo, "alive": q.alive, "on": q.on, "bot": q.bot,
                       "no": len(ps) + 1, "role": q.role if show else None, "ready": q.ready, "look": q.look, "lvl": q.lvl, "pro": q.pro, "tier": q.tier})
            if self.mode == "tour" and (not getattr(self, "thide", False) or (p and p.uid == ADMIN_ID)):   # turnir stoli: ochko ismi yonida (yashirin — faqat egasiga)
                ps[-1]["elo"] = getattr(self, "telo", {}).get(q.uid)
        y, n = self.verdict_counts()
        s = {"t": "state", "room": self.code, "phase": ph, "day": self.day, "host": self.host, "vq": getattr(self, "vq", "hi"),
             "left": max(0.0, self.deadline - now()) if self.deadline else 0, "total": self.total,
             "players": ps, "min": MIN_PLAYERS, "max": MAX_PLAYERS, "pub": self.public, "mode": self.mode, "gold": gold_table(self.code),
             "need": PRIME_MIN if self.mode == "prime" else 0,
             "title": self.title if self.public else "", "dist": regions.of_code(self.code) if self.public else 0,
             "more": list(QUICK_MORE[self.q_ext:]) if self.public and ph == "lobby" else [],
             "paused": self.q_pause and ph == "lobby", "pausable": ph == "lobby" and self.can_pause(), "pp": QUICK_PAUSE_P,
             "practice": self.practice if ph != "lobby" else sum(not q.bot for q in self.players.values()) < MIN_RATED,
             "votes": self.votes if ph in ("vote", "defense", "verdict") else {},
             "tally": self.tally() if ph in ("vote", "defense", "verdict") else {},
             "accused": self.accused, "verdict": {"y": y, "n": n},
             "winner": self.winner, "winners": self.winners, "why": getattr(self, "why", None) if ph == "over" else None,
             "cast": self.lineup() if SHOW_CAST else [], "idea": idea_name(),
             "queue": len({c.uid for c in self.spect}), "me": None,
             "lock": bool(ph == "lobby" and self.mode != "tour" and tour_locked())}
        if p is None and self.mode == "group" and ph not in ("lobby", "over"):
            s["eta"] = eta_left(self)                       # navbatdagilarga: o'yin taxminan qachon tugaydi
        if p:
            if not p.alive and ph not in ("lobby", "over"):
                s["guess"] = self.guess.get(p.uid, 0)       # arvohning bashorati (faqat o'ziga ko'rinadi)
            act = None
            if ph == "night" and p.alive and p.role in ACTION:
                a = ACTION[p.role]
                act = {"type": a, "targets": [x.uid for x in self.targets_for(p, a)],
                       "done": p.uid not in self.pending, "chosen": self.acts.get(p.uid, 0)}
                if a == "check":                           # komissar: tekshirish yoki otish
                    act["modes"], act["mode"] = ["check", "shoot"], "shoot" if self.com_shoot else "check"
            elif ph == "hunter" and self.hunter == p.uid:
                act = {"type": "shoot", "targets": [x.uid for x in self.alive() if x.uid != p.uid],
                       "done": bool(self.hunter_shot), "chosen": self.hunter_shot or 0}
            lw = self.lw_until - now() if (ph == "day" and p.uid in self.lw) else 0
            s["me"] = {"id": p.uid, "role": p.role if ph != "lobby" else None, "alive": p.alive, "act": act,
                       "speak": self.speak_ch(p), "noVote": p.uid in (self.no_vote, self.frozen), "frozen": p.uid == self.frozen, "lw": max(0, lw),
                       "picks": ({u: t for u, t in self.acts.items() if self.players[u].role in KILLERS}
                                 if evil and ph == "night" else {}),
                       "verdict": self.verdict.get(p.uid), "result": self.results.get(p.uid)}
        return s

    def switchable(self, c):
        """Shu o'yinchi o'ta oladigan boshqa ochiq stol bormi («Boshqa stolga o'tish» tugmasi): o'z (rayon) stoli, umumiy stol yoki
        shu stolning ochiq nusxasi (2-, 3-stol)."""
        if self.mode != "group" or not self.public:
            return False
        base = getattr(self, "base", None) or self.code
        if getattr(c, "home", base) != base or (base != regions.COMMON and not ONE_TABLE) or self.code != base:
            return True
        return any(table_open(base, k) for k in range(2, TABLES_MAX + 1))

    def send_view(self, c, v):
        c.send({**v, "sw": True} if self.switchable(c) else v)

    def sync(self):
        for p in self.players.values():
            if p.conns:
                v = self.view(p)
                for c in p.conns:
                    self.send_view(c, v)
        if self.spect:
            v = self.view(None)
            for c in self.spect:
                self.send_view(c, v)

    def finish_at(self, t):
        """Joriy kutishni t vaqtida (darhol emas) tugatadi: sanoq shu vaqtgacha qisqaradi. Hamma tayyor bo'lsa ham
        bosqich juda tez yopilib qolmasligi uchun (rol kartasi, muhokama)."""
        left = t - now()
        if left <= 0:
            return self.event.set()
        if self.deadline - now() > left:
            self.deadline = now() + left
        tick = self.tick
        asyncio.get_running_loop().call_later(left, lambda: self.tick == tick and self.event.set())

    async def wait(self, sec):
        """Fazani e'lon qiladi va sec soniya (yoki event o'rnatilguncha) kutadi."""
        self.event.clear()
        self.tick += 1
        self.bot_n = 0
        self.total, self.deadline = sec, now() + sec
        self.t0 = now()                                    # bosqich boshlangan vaqt
        self.sync()
        try:
            await asyncio.wait_for(self.event.wait(), timeout=max(0.0, sec))
        except asyncio.TimeoutError:
            pass

    async def wait_votes(self, sec, grace):
        """Ovoz berish: hamma ovoz bergach darhol yopilmaydi — yana `grace` soniya qoladi (umumiy vaqtdan oshmaydi), shu orada tanlovni
        o'zgartirish mumkin. Muhlat BIR MARTA boshlanadi: o'zgartirish uni uzaytirmaydi (30.11.2026, Nauka: «qayta-qayta ovoz o'zgartirsam,
        7 soniya bo'lib turaveradi»)."""
        self.event.clear()
        self.tick += 1
        self.bot_n = 0
        self.total, self.deadline = sec, now() + sec
        end, started = self.deadline, False
        self.sync()
        while True:
            try:
                await asyncio.wait_for(self.event.wait(), timeout=max(0.0, self.deadline - now()))
            except asyncio.TimeoutError:
                return
            self.event.clear()
            if not started:
                started = True
                self.deadline = min(end, now() + grace)
                self.sync()

    def end(self, w):
        self.phase, self.winner, self.deadline, self.total = "over", w, 0.0, 0.0
        self.tick += 1
        if self.mode == "tour":                             # turnir stoli: natija turnir jadvaliga (uzilgan o'yin ham raundni yopadi)
            try:
                tour_game_over(self, w)
            except Exception:
                log.exception("turnir o'yini yakuni")
        if self.auto:
            if w is not None:                              # oxirigacha o'ynalgan o'yin: yangisi QUICK_NEXT soniyadan keyin o'zi boshlanadi
                self.over_at = now()
                self.total, self.deadline = QUICK_NEXT, self.over_at + QUICK_NEXT
            asyncio.create_task(quick_over(self, self.tick))
        self.sync()

    # --- botlar (sun'iy o'yinchilar)
    def bots_do(self, fn, span):
        tick = self.tick + 1                              # navbatdagi wait() shu qiymatni o'rnatadi
        for b in [p for p in self.players.values() if p.bot]:
            asyncio.create_task(self._bot(b, fn, tick, random.uniform(0.12, 0.5) * min(span, 16)))

    async def _bot(self, b, fn, tick, delay):
        await asyncio.sleep(delay)
        if self.tick == tick:
            try:
                fn(self, b)
            except Exception:
                log.exception("bot")

    # --- o'tirish / turish
    def fix_host(self):
        h = self.players.get(self.host)
        if h and not h.bot and (h.conns or self.phase != "lobby"):
            return
        humans = [p for p in self.players.values() if not p.bot]
        pick = next((p for p in humans if p.conns), None) or (humans[0] if humans else None)
        self.host = pick.uid if pick else 0

    def join(self, c: Conn):
        p = self.players.get(c.uid)
        c.spect = False
        u = db.get_user(c.uid)
        if u:                                               # belgilar bazadan: ulanish uzoq ochiq tursa, Prime tugagan (yoki berilgan) bo'lishi mumkin
            c.pro, c.tier = meta.badge(u)
        tier = getattr(c, "tier", 0)
        if p:
            p.conns.add(c)
            p.off_t = 0.0                                   # qaytdi — «aloqasi uzilgan» sanog'i bekor
            p.look, p.lvl, p.pro, p.tier = c.look, c.lvl, c.pro, tier
            if self.phase == "lobby":
                p.name, p.photo, p.say = c.name, c.photo, c.say
                self.tts_warm(p)
        elif self.phase == "lobby" and len(self.players) < self.cap and not (self.mode == "group" and c.uid in tour.held()):
            p = P(c.uid, c.name, c.photo, look=c.look, lvl=c.lvl, pro=c.pro, tier=tier, say=c.say)
            p.conns.add(c)
            self.players[c.uid] = p
            self.tts_warm(p)
            self.say("ev_joined", p=self.tag(p), uid=p.uid, pro=int(p.pro))
        else:
            if self.mode == "group" and self.phase == "lobby" and c not in self.spect and c.uid in tour.held():
                c.send({"t": "toast", "key": "tour_hold", "ok": True})
            self.spect.add(c)
            c.spect = True
        c.room = self
        self.empty_since = None
        self.fix_host()
        c.send({"t": "hist", "items": [it for vis, it in self.log if self.can_see(vis, p)]})
        self.sync()

    def remove(self, p):
        tag = self.tag(p)
        self.players.pop(p.uid, None)
        self.say("ev_left", p=tag)

    def drop_if_offline(self, uid):
        p = self.players.get(uid)
        if p and self.phase == "lobby" and not p.on:
            self.remove(p)
            self.fix_host()
            self.sync()

    def quit_game(self, p, gone=False):
        """Tirik o'yinchi o'yinni tark etdi — o'zi chiqdi yoki (gone) aloqasi uzilib, vaqtida qaytmadi: o'ladi, jamoasi yutsa ham mag'lub."""
        p.alive = False
        p.quit = True
        p.off_t = 0.0
        if self.mode == "prime":                            # Prime o'yinini tashlab ketgan — bir muddat navbatga kira olmaydi
            db.set_cd(p.uid, time.time() + PRIME_CD)
        self.say("ev_gone_game" if gone else "ev_left_game", p=self.tag(p), role=p.role, uid=p.uid)
        self.pending.discard(p.uid)
        if winner(self):                                    # ketishi bilan o'yin hal bo'ldi (3 kishidan biri ketdi) — bosqich tugashini kutmaymiz
            end_now(self)
        elif (self.phase == "night" and not self.pending) or self.hunter == p.uid \
                or (self.phase == "defense" and self.accused == p.uid):
            self.event.set()

    def gone_arm(self, p, wait=None):
        """Tirik o'yinchining oxirgi ulanishi o'yin paytida uzildi: `wait` (OFFLINE_OUT) soniyada qaytmasa — o'yindan chiqqan hisoblanadi.
        Faqat ochiq stollarda; do'stlarning yopiq stoli va turnirda yo'q odam tirik sanalaveradi."""
        if not OFFLINE_OUT or not self.public or p.bot or self.mode == "tour":
            return
        p.off_t = now()
        try:
            asyncio.get_running_loop().call_later(OFFLINE_OUT if wait is None else wait, self.gone_check, p.uid, p.off_t)
        except RuntimeError:                                # ishlayotgan sikl yo'q (sinxron sinovlar)
            pass

    def gone_check(self, uid, t0):
        p = self.players.get(uid)
        if not p or p.conns or not p.alive or p.off_t != t0 or self.phase in ("lobby", "over"):
            return                                          # qaytgan, o'lgan yoki o'yin tugagan (keyinroq yana uzilgan bo'lsa — o'shaning o'z sanog'i bor)
        STATS["gone"] += 1
        self.quit_game(p, gone=True)
        self.sync()

    def leave(self, c: Conn, explicit):
        c.room = None
        if c in self.spect:
            self.spect.discard(c)
            return
        p = self.players.get(c.uid)
        if not p:
            return
        p.conns.discard(c)
        if explicit:
            for o in list(p.conns):
                o.room = None
                o.send({"t": "state", "room": None})
            p.conns.clear()
            if self.phase in ("lobby", "over"):
                self.remove(p)
            else:
                p.left = True
            if self.phase not in ("lobby", "over") and p.alive:
                self.quit_game(p)
        elif self.phase == "lobby" and not p.conns:
            asyncio.get_running_loop().call_later(40, self.drop_if_offline, p.uid)
        elif self.phase != "over" and not p.conns and p.alive:
            self.gone_arm(p)                                # o'yin paytida aloqasi uzildi: qaytishi uchun OFFLINE_OUT soniya
        if self.phase == "lobby":
            feed_touch(self)
        self.fix_host()
        self.sync()

    def no(self, uid):
        """O'yinchining stoldagi raqami (1…16): o'tirish tartibi bo'yicha; o'yin davomida o'zgarmaydi (chiqib ketgan ham ro'yxatda qoladi)."""
        for i, k in enumerate(self.players, 1):
            if k == uid:
                return i
        return 0

    def tag(self, p):
        """Xabarlarda ko'rinadigan ism — raqami bilan («№3 Nawrız»): bir xil ismli o'yinchilar adashtirilmasin."""
        n = self.no(p.uid)
        return f"№{n} {p.name}" if n else p.name

    def trace(self, uid, key):
        """O'yin iziga bitta hodisa (Elo'dagi shaxsiy hissa uchun)."""
        t = getattr(self, "track", {}).get(uid)
        if t is not None:
            t[key] = t.get(key, 0) + 1

    def to_lobby(self):
        if self.task and not self.task.done():
            self.task.cancel()
        over_at = self.over_at
        self.reset()
        hold = tour.held() if self.mode == "group" else set()
        for p in list(self.players.values()):
            if not p.on or (self.public and p.bot):         # tez o'yin stolida botlar keyingi o'yinga qolmaydi
                del self.players[p.uid]
            elif p.uid in hold:                             # turnir raundini kutyapti: shu stolda tomosha qilib turadi, raund boshlanganda o'tadi
                for c in list(p.conns):
                    self.spect.add(c)
                    c.spect = True
                    c.send({"t": "toast", "key": "tour_hold", "ok": True})
                del self.players[p.uid]
            elif self.public and over_at is not None and p.missed >= AFK_MISS and not p.acted:
                for c in list(p.conns):                     # butun o'yin davomida qatnashmagan (uxlab qolgan) odam keyingi o'yinga o'tqazilmaydi
                    c.room = None
                    c.send({"t": "state", "room": None})
                    c.send({"t": "toast", "key": "afk_out", "ok": False})
                del self.players[p.uid]
                STATS["afk"] += 1
            else:
                p.role, p.alive, p.ready, p.left, p.quit, p.acted, p.missed = CIV, True, False, False, False, False, 0
                for c in p.conns:                           # aytiladigan ism o'yin orasida o'zgargan bo'lsa (o'zi tuzatgan, AI aniqlagan) — yangi o'yinga yangisi
                    p.say = getattr(c, "say", p.say)
                    break
        for c in list(self.spect):
            if len(self.players) >= MAX_PLAYERS:
                break
            if c.uid in hold:
                continue
            self.spect.discard(c)
            c.spect = False
            p = self.players.get(c.uid) or P(c.uid, c.name, c.photo, look=c.look, lvl=c.lvl, pro=c.pro, tier=getattr(c, "tier", 0))
            p.say = getattr(c, "say", "")                   # navbatdan o'tirgan odamning ham ismini boshlovchi aytadi (aks holda «bir adam» bo'lib qolardi)
            p.conns.add(c)
            self.players[c.uid] = p
            self.tts_warm(p)
        self.log.clear()
        for c in [c for p in self.players.values() for c in p.conns] + list(self.spect):
            c.send({"t": "hist", "items": []})          # avvalgi o'yin yozuvlari mijozlarda ham tozalanadi
        self.fix_host()
        self.say("ev_lobby")
        if self.public:
            quick_arm(self)
            if over_at is not None and now() - over_at < QUICK_NEXT:     # o'yindan keyin: sanoq o'yin tugagan paytdan hisoblanadi
                self.total, self.deadline = QUICK_NEXT, max(over_at + QUICK_NEXT, now() + QUICK_NEXT / 6)
        self.sync()


def idea_name(new=None):
    """Stol tepasidagi rollar tasmasini taklif qilgan o'yinchining ismi — tasma oxiridagi 💡 belgisi bosilganda ko'rinadi (yo'q bo'lsa None).
    new=(uid, ism) — bot egasi «Ideya avtorı» tugmasi bilan belgilagan yangi muallif (bazada uid saqlanadi, ism ishga tushganda qayta o'qiladi)."""
    if new:
        db.set_setting("cast_idea", int(new[0]))
        IDEA["name"] = new[1] or ""
    elif IDEA["name"] is None:
        try:
            u = db.get_user(int(db.setting("cast_idea") or 0))
        except (TypeError, ValueError):
            u = None
        IDEA["name"] = (u or {}).get("name") or ""
    return IDEA["name"] or None


def new_room(host=0, chat_id=0, title="", public=False, code=None):
    while not code:
        code = "".join(random.choice(CODE_ABC) for _ in range(5))
        if code in rooms:
            code = None
    rooms[code] = Room(code, host, chat_id, title, public)
    return rooms[code]


def quick_arm(room: Room):
    """Tez o'yin stolida kutish vaqtini (qayta) boshlaydi."""
    room.go_now = room.q_full = room.q_ready = False
    room.q_start = now()
    room.q_ext, room.q_extra = 0, 0.0
    room.q_pause, room.q_paused = False, 0.0
    room.total, room.deadline = QUICK_WAIT, room.q_start + QUICK_WAIT
    if not room.task_q or room.task_q.done():
        room.task_q = asyncio.create_task(quick_loop(room))
    if BOT and NOTIFY_GAP > 0:
        asyncio.create_task(gather_notify(room, room.q_start))


def quick_extend(room: Room):
    """Stolga yangi odam o'tirdi: sanoq uzayadi, lekin yig'ilish boshidan QUICK_CAP dan oshmaydi (stol to'lgach — uzaymaydi)."""
    if room.q_full:
        return
    if room.q_ready:                                        # odam yetarli: sanoq uzaymaydi, faqat kelgan odam ulgurishi uchun ozgina vaqt qoladi
        room.deadline = max(room.deadline, now() + min(8.0, QUICK_READY_WAIT / 4, QUICK_ADD))
        return
    room.deadline = max(room.deadline, min(room.deadline + QUICK_ADD, room.q_start + QUICK_CAP + room.q_extra))
    room.total = max(room.total, room.deadline - room.q_start)


# ---------------------------------------------------------------- stollar: kod → stol
# Ochiq stolning kodi doimiy: R00 — umumiy stol, R01…R17 — rayon stollari, 6 belgili kod — guruh stoli (groups.code).
# Do'stlarning yopiq stoli — 5 belgili tasodifiy kod. Bir kodga bitta stol: ochiq stollar qo'shilmaydi ham, bo'linmaydi ham —
# sig'magan yoki o'yin ustiga kelgan odam tomosha qiladi va keyingi o'yinga o'tiradi.
def split_code(code):
    """Stol kodi → (asosiy kod, stol raqami): «R002» → («R00», 2); oddiy kod → (kod, 1)."""
    code = str(code or "")
    if TABLE2 and len(code) in (4, 7) and code[-1] in "23456789" and int(code[-1]) <= TABLES_MAX:
        return code[:-1], int(code[-1])
    return code, 1


def canon(code):
    """Havoladagi koddan ochiq stolning hozirgi kodi (bunday stol yo'q bo'lsa None). Yagona stol rejimida hamma kod — umumiy stol
    (qo'shimcha stol kodi — asosiy kod + raqami: «R002», «R003» — o'z holicha taniladi)."""
    code = str(code or "")
    base, k = split_code(code)
    if k > 1:
        base = canon(base)
        return base + str(k) if base else None
    if ONE_TABLE:
        return regions.COMMON
    if code == regions.COMMON or regions.of_code(code):
        return regions.COMMON if regions.of_code(code) in COMMON_DISTRICTS else code      # umumiy stol guruhi bo'lib turgan rayon — umumiy stol
    if len(code) == 6:                                      # guruh kodi (rayonga bog'langan guruhning avvalgi kodi ham taniladi)
        g = db.group_by_code(code)
        if not g:
            return None
        if regions.of_code(g["code"]):                      # rayon guruhining eski tugmasi — rayon stoli qoidasi bilan (umumiy stolga ham)
            return canon(g["code"])
        return regions.COMMON if not g.get("district") and 0 in COMMON_DISTRICTS else g["code"]
    return None


def table_for(code):
    """Kod bo'yicha ochiq stol: tirigi yoki yangidan ochilgani (stol yopilgan bo'lsa ham guruhdagi tugma ishlayveradi)."""
    code = canon(code)
    if not code:
        return None
    r = rooms.get(code)
    base, k = split_code(code)
    if k > 1:                                               # qo'shimcha stol: asosiysi asosida ochiladi; hali ochilmagan bo'lsa — asosiy stolning o'zi
        main = table_for(base)
        return nth_table(main, k, create=True) if table_open(main.code, k) else main
    if r is None:
        g = db.group_by_code(code) if code != regions.COMMON else None
        on = bool(g and g["active"])                        # bot chiqarilgan guruhga xabar yozilmaydi
        r = new_room(chat_id=g["chat_id"] if on else 0, title=g["title"] if on else "", public=True, code=code)
    return r


def has_seat(uid):
    """O'yinchi biror stolda (ochiq yoki yopiq) o'tiribdimi — uzilib qaytgan odam shartlar bilan to'xtatilmaydi."""
    for r in rooms.values():
        p = r.players.get(uid)
        if p and not p.left:
            return True
    return False


def gate_need(uid, u=None):
    """Stolga o'tirish uchun nima yetishmaydi: (None, None) — hammasi joyida; ('start', None) — bot unga yoza olmaydi (Start bosilmagan);
    ('district', None) — rayon tanlanmagan;
    ('group', guruh) — tanlagan rayonining rasmiy guruhiga a'zolik tekshirilishi kerak. «Boshqa hudud» va guruhi (yoki havolasi) yo'q
    rayon uchun guruh sharti yo'q."""
    u = u or db.get_user(uid) or {}
    if NEED_START and not pm_ok(uid, u):                    # birinchi shart: bot unga yoza olishi kerak (tekshiruvi — gate_run ichida)
        return "start", None
    d = u.get("district") or 0
    if NEED_DISTRICT and not regions.valid(d):
        return "district", None
    if not NEED_GROUP or d not in regions.DISTRICTS:
        return None, None
    g = db.district_group(d)
    if not g or not g.get("invite"):
        return None, None
    return "group", g


def member_cached(uid, g):
    """Yaqinda tasdiqlangan a'zolik (faqat ijobiy natija eslab turiladi)."""
    m = MEMBER.get(uid)
    return bool(m and m[0] == g["chat_id"] and m[1] and time.time() - m[2] < MEMBER_TTL)


async def member_check(uid, g, fresh=False):
    """O'yinchi guruh a'zosimi. Tekshirib bo'lmasa (bot yo'q, Telegram xatosi) — o'tkazib yuboriladi: o'yin to'xtab qolmasin."""
    if not fresh and member_cached(uid, g):
        return True
    ts = time.time()
    if MEMBER_FAKE is not None:
        ok = uid in MEMBER_FAKE
    elif not BOT:
        ok = True
    else:
        try:
            import tgbot
            ok = await asyncio.wait_for(tgbot.is_member(BOT, g["chat_id"], uid), 8)
        except Exception as e:                              # vaqt tugadi yoki kutilmagan xato
            log.warning("a'zolik tekshiruvi %s: %s", g["chat_id"], e)
            ok = None
        if ok is None:                                      # tekshirib bo'lmadi — o'tkaziladi, lekin bir daqiqadan keyin qayta so'raladi
            STATS["gate_err"] += 1
            MEMBER[uid] = (g["chat_id"], True, ts - MEMBER_TTL + 60)
            return True
    MEMBER[uid] = (g["chat_id"], ok, ts)
    if ok:
        db.gate_pass(uid, "group")                          # statistika: «guruhga qo'shiling» oldida to'xtagan odam qo'shildi
    return ok


def pm_ok(uid, u=None):
    """Bot shu odamga shaxsiy xabar yoza oladi: bazada belgilangan (Start bosgan / ilovadagi so'rovga rozi bo'lgan) yoki hozirgina
    Telegram javob bermagani uchun vaqtincha o'tkazilgan."""
    u = u if u is not None else (db.get_user(uid) or {})
    return u.get("pm") == 1 or time.time() - PM_PASS.get(uid, 0) < PM_TTL


def pm_set(uid, ok):
    if db.set_pm(uid, ok) and ok:
        db.gate_pass(uid, "start")                          # statistika: «botga ruxsat bering» oldida to'xtagan odam ruxsat berdi


async def pm_check(uid):
    """Bot shu odamga yoza oladimi — Telegram'dan so'raladi. Tekshirib bo'lmasa (Telegram xatosi) — o'tkazib yuboriladi: o'yin to'xtab
    qolmasin; natija bazaga yoziladi."""
    if PM_FAKE is not None:
        ok = uid in PM_FAKE
    elif not BOT:
        ok = True
    else:
        try:
            import tgbot
            ok = await asyncio.wait_for(tgbot.can_write(BOT, uid), 8)
        except Exception as e:                              # vaqt tugadi yoki kutilmagan xato
            log.warning("yozish ruxsati tekshiruvi: %s", type(e).__name__)
            ok = None
        if ok is None:
            STATS["gate_err"] += 1
            PM_PASS[uid] = time.time()
            return True
    pm_set(uid, ok)
    return ok


def pm_event(uid, ok):
    """Botdan xabar: shu odam botga yozish ruxsatini berdi (Start bosdi, ilovadagi so'rovga rozi bo'ldi, botga yozdi) yoki botni blokladi.
    Ilovada «botga ruxsat bering» oynasida turgan bo'lsa — o'zi ochiladi."""
    pm_set(uid, ok)
    if ok:
        for c in list(online.get(uid, ())):
            if c.gate_on:
                asyncio.ensure_future(gate_run(c))


def gate_msg(c, need, g=None):
    c.gate_on = True
    STATS["gate_" + need] += 1
    db.gate_stop(c.uid, need)                               # statistika: shu shart oldida to'xtaganlar (har odam bir marta yoziladi)
    if need == "start":
        return {"t": "gate", "need": "start", "bot": (getattr(BOT, "username", "") or "") if BOT else E("BOT_NAME", "")}   # BOT_NAME — sinov stendi uchun
    if need == "district":
        return {"t": "gate", "need": "district"}
    return {"t": "gate", "need": "group", "d": g["district"], "name": regions.name(g["district"]), "invite": g["invite"], "group": g["title"]}


def gated(c: "Conn", then=None):
    """Stolga o'tirishdan oldingi shartlar: rayon tanlangan va shu rayon guruhiga a'zo. True — hozircha o'tirmaydi: mijozga «shart» oynasi
    ketadi yoki a'zolik Telegram'dan so'ralmoqda; shart bajarilgach `then` o'zi bajariladi."""
    if has_seat(c.uid):
        return False
    need, g = gate_need(c.uid)
    if need is None or (need == "group" and member_cached(c.uid, g)):
        return False
    c.gate_then = then
    if need == "district":
        c.send(gate_msg(c, need))
    else:
        asyncio.ensure_future(gate_run(c))
    return True


async def gate_run(c: "Conn", note=False, fresh=False):
    """Shartlarni qayta tekshiradi (a'zolik — Telegram'dan). Bajarilgan bo'lsa oyna yopiladi va kutib turgan amal bajariladi."""
    need, g = gate_need(c.uid)
    if need == "start" and await pm_check(c.uid):           # bot yoza oladi (yoki tekshirib bo'lmadi) — keyingi shartga o'tiladi
        need, g = gate_need(c.uid)
    if need == "group" and await member_check(c.uid, g, fresh):
        need = None
    if c not in online.get(c.uid, ()):                      # shu orada chiqib ketdi
        return
    if need is None:
        fn, c.gate_then, was, c.gate_on = c.gate_then, None, c.gate_on, False
        if was or note:
            c.send({"t": "gate", "need": ""})
        if note:
            c.send({"t": "toast", "key": "gate_ok", "ok": True})
        if fn:
            fn()
    else:
        c.send(gate_msg(c, need, g))
        if note:
            c.send({"t": "toast", "key": "gate_pm_not_yet" if need == "start" else "gate_not_yet", "ok": False})


def member_event(chat_id, uid, joined):
    """Guruhga kimdir qo'shildi yoki chiqdi (bot ko'rgan xizmat xabari): a'zolik xotirasi yangilanadi; qo'shilgan odam ilovada «guruhga
    qo'shiling» oynasida turgan bo'lsa — o'zi ochiladi."""
    if joined:
        MEMBER[uid] = (chat_id, True, time.time())
        g = gate_need(uid)[1]
        if g and g["chat_id"] == chat_id:
            db.gate_pass(uid, "group")
        for c in list(online.get(uid, ())):
            if c.gate_on:
                asyncio.ensure_future(gate_run(c))
    elif MEMBER.get(uid, (0,))[0] == chat_id:
        MEMBER.pop(uid, None)


def default_code(uid, u=None):
    """O'yinchining o'z stoli («O'ynash» tugmasi olib boradigan stol): umumiy stol. HOME_DISTRICT yoqilgan bo'lsa — tanlagan rayoni stoli
    (rayon tanlanmagan yoki «boshqa hudud» — umumiy stol)."""
    if ONE_TABLE or not HOME_DISTRICT:
        return regions.COMMON
    u = u or db.get_user(uid) or {}
    return canon(regions.code(u.get("district") or 0)) or regions.COMMON


def seat_of(uid, live=False):
    """O'yinchi o'tirgan ochiq stol (o'zi turib ketgan bo'lsa — hisobga olinmaydi). live — faqat o'yin ketayotgan stol."""
    for r in rooms.values():
        p = r.players.get(uid) if r.public else None
        if p and not p.left and (not live or r.phase not in ("lobby", "over")):
            return r
    return None


def vacate(r: Room, uid):
    """O'yinchining boshqa stolda (yig'ilayotgan yoki tugagan) qolgan o'rnini bo'shatadi: bir odam — bitta stol."""
    p = r.players.get(uid)
    if not p or r.phase not in ("lobby", "over"):
        return
    if p.conns:                                             # boshqa qurilmasi shu stolda edi — u bosh sahifaga qaytadi
        o = next(iter(p.conns))
        r.leave(o, True)
        o.send({"t": "state", "room": None})
    else:
        r.remove(p)
        r.fix_host()
        r.sync()


def table_moved(old, new):
    """Guruh rayonga bog'landi — stol kodi o'zgardi: tirik stol yangi kodga o'tadi (yangi kodda stol allaqachon ochiq bo'lsa, eskisi
    o'z o'yinini tugatadi, yangi kelganlar esa yangi kodli stolga tushadi). So'ng tirik stollarning guruhi qayta aniqlanadi:
    rayon stoli endi yangi rasmiy guruhniki — natijalar o'sha guruhga yoziladi."""
    if ONE_TABLE:
        return
    r = rooms.get(old)
    if r is not None and r.public and old != new and new not in rooms:
        rooms[new] = rooms.pop(old)
        r.code = new
        log.info("stol %s → %s", old, new)
    for r in list(rooms.values()):
        if r.public and r.code != regions.COMMON:
            g = db.group_by_code(r.code)
            own = (g["chat_id"], g["title"]) if g and g["active"] and g["code"] == r.code else (0, "")
            if (r.chat_id, r.title) != own:
                r.chat_id, r.title = own
                r.sync()


def refresh_home(c: "Conn", u=None):
    """Ulanishning bosh sahifasi uchun: o'z stoli kodi va u o'ynagan boshqa guruh stollari."""
    c.home = default_code(c.uid, u)
    # o'ynagan guruh stollari bosh sahifada faqat HOME_DISTRICT rejimida ko'rinadi (aks holda rayon/guruh stoliga faqat guruh tugmasi orqali)
    c.tabs = [(code, title) for code, title in db.my_tables(c.uid) if code != c.home] if HOME_DISTRICT and not ONE_TABLE else []
    c.q_sig = None


def humans_at(r):
    return sum(1 for p in r.players.values() if not p.bot)


async def quick_over(room: Room, tick):
    """Yagona stol: o'yin tugadi — natijalar QUICK_OVER soniya ko'rinadi, keyin stol o'zi yangi o'yinga yig'iladi:
    navbatda kutayotganlar bo'lsa — har doim; stolda qolganlar bilan — o'yin oxirigacha o'ynalgan bo'lsa (faolsizlik bilan to'xtagan stol
    o'zi qayta boshlanmaydi)."""
    t0, auto = now(), room.over_at is not None
    while rooms.get(room.code) is room and room.phase == "over" and room.tick == tick:
        if now() - t0 >= QUICK_OVER and (room.spect or (auto and any(p.conns for p in room.players.values()))):
            room.to_lobby()
            return
        await asyncio.sleep(0.5)


def eta_hist(size):
    """O'tgan 14 kundagi shu hajmli o'yinlar necha kun davom etgani: {kun: o'yinlar soni} (30 daqiqada bir yangilanadi)."""
    if now() - ETA["at"] > 1800:
        ETA["at"] = now()
        try:
            since = time.time() - 14 * 86400
            ETA["hist"] = {b: db.game_days(since, *b) for b in ETA_SIZES}
        except Exception:
            log.exception("eta_hist")
    b = next((b for b in ETA_SIZES if b[0] <= size <= b[1]), ETA_SIZES[-1])
    return ETA["hist"].get(b) or {}


def eta_left(r):
    """Ketayotgan o'yin taxminan necha soniyadan keyin tugaydi (navbatdagilar va bosh sahifa uchun); o'yin ketmayotgan bo'lsa — 0.
    Hisob: shu hajmli o'yinlardan shu kungacha yetib kelganlari yana o'rtacha necha kun davom etgan × bir sikl davomiyligi."""
    if not r.public or r.phase in ("lobby", "over"):
        return 0
    t, cyc = now(), ETA["cycle"]
    if r.phase == "roles" or r.day < 1:
        d, s = 1, t + (max(0.0, r.deadline - t) if r.deadline else 0.0)   # 1-tun rol kartasidan keyin boshlanadi
    else:
        d, s = r.day, r.n0 or t - cyc / 2                  # tiklangan o'yinda tun boshi noma'lum — sikl o'rtasi deb olinadi
    tail = {k: n for k, n in eta_hist(len(r.players)).items() if k is not None and k >= d}
    more = sum((k - d) * n for k, n in tail.items()) / sum(tail.values()) if tail else 0.0
    return max(20, int(s + (more + ETA_END) * cyc - t))


def table_live(code):
    """Stolning jonli holati: (yig'ilayotgan odamlar soni, sanoq tugaydigan vaqt, o'yin: 0 — yo'q, 1 — hisobli, 2 — botlar bilan mashq,
    o'yindagi ulangan odamlar soni)."""
    r = rooms.get(code)
    if r is None or not r.public or r.phase == "over":
        return 0, 0.0, 0, 0
    n = sum(1 for p in r.players.values() if not p.bot and p.conns)
    if r.phase == "lobby":
        n = n if r.deadline and len(r.players) < MAX_PLAYERS else 0
        return n, (r.deadline if n else 0.0), 0, 0
    return 0, 0.0, (2 if humans_at(r) < MIN_RATED else 1), n


def sees_online(uid):
    """Bosh sahifadagi «N onlayn · K o'yinda» sonini kim ko'radi. Nauka 28.11.2026: «hozircha ko'rinmasin; keyinchalik Prime'larga
    va bir martalik ko'rinadigan qilamiz» — shuning uchun hozir hech kimga yuborilmaydi (son brauzerga ham bormaydi).
    Bot egasi sonni /admin va «Basqarıw» panelidan ko'radi."""
    return False


def lobby_info(code=regions.COMMON, tabs=(), busy=None, memo=None, counts=False):
    """Bosh sahifadagi jonli ko'rsatkich. Bosh sahifada bitta «O'ynash» tugmasi bor: u olib boradigan stol (go — pick_table tanlagani)
    va uning holati (yig'ilyaptimi, o'yin ketyaptimi), o'yinchi o'ynagan boshqa guruh stollari, onlayn va o'yindagi odamlar.
    code — o'yinchining o'z stoli (rayon stoli yoki umumiy stol). game: 1 — kirgan odam tomosha qiladi (navbat), 2 — botlar bilan mashq
    (kirgan odam uchun qayta yig'iladi). memo — bir aylanishda (lobby_ticker) hisoblanganlar: har ulanish uchun qayta sanalmaydi."""
    memo = {} if memo is None else memo
    if code not in memo:
        base, k = pick_table(code)
        memo[code] = (base, k, table_live(base if k == 1 else base + str(k)))
    base, tk, (n, dl, game, k) = memo[code]
    if busy is None:
        busy = sum(1 for x in rooms.values() if x.phase not in ("lobby", "over") for p in x.players.values() if not p.bot and p.conns)
    rows = []
    for tc, title in tabs:
        tn, _, tg, tkk = table_live(tc)
        rows.append([tc, title, tn or tkk, tg])
    pq = prime_live()
    main = rooms.get(base)
    gr = rooms.get(base if tk == 1 else base + str(tk))
    eta = eta_left(gr) if game == 1 and gr is not None else 0    # tugma olib boradigan stolda o'yin ketyapti — taxminan qachon tugaydi
    return {"t": "lobby", "code": code, "dist": regions.of_code(code), "n": n, "left": round(max(0.0, dl - now()), 1) if n else 0,
            "full": QUICK_FULL, "game": game, "k": k, "eta": eta, "tabs": rows, **({"online": len(online), "playing": busy} if counts else {}),
            "go": {"code": base if tk == 1 else base + str(tk), "k": tk, "dist": regions.of_code(base), "title": main.title if main else ""},
            "prime": [pq[0], round(max(0.0, pq[1] - now()), 1) if pq[1] else 0, PRIME_MIN]}, \
        (code, n, round(dl, 1), (len(online), busy) if counts else 0, game, k, tuple(map(tuple, rows)), pq[0], round(pq[1], 1), base, tk, round(eta / 60))


def tables_view(c: "Conn"):
    """«Boshqa stolga o'tish» ro'yxati: o'yinchining o'z (rayon) stoli, umumiy stol va hozir o'tirgan stoli (boshqa guruhniki bo'lsa) —
    har biri ochiq nusxalari (2-, 3-stol) bilan; holati: kutayotganlar, sanoq, o'yin."""
    bases, r = [c.home, regions.COMMON], c.room
    if r is not None and r.public and r.mode == "group":
        bases.append(getattr(r, "base", None) or r.code)
    rows = []
    for base in dict.fromkeys(bases):
        main = rooms.get(base)
        for k in range(1, TABLES_MAX + 1):
            if k > 1 and not table_open(base, k):
                continue
            code = base if k == 1 else base + str(k)
            n, dl, game, kk = table_live(code)
            rows.append({"code": code, "k": k, "dist": regions.of_code(base), "title": main.title if main else "", "n": n,
                         "left": round(max(0.0, dl - now()), 1) if n else 0, "game": game, "kk": kk, "cur": r is not None and r.code == code})
    return {"t": "tables", "rows": rows}


def prime_live():
    """Prime navbati: (kutayotgan odamlar soni, sanoq tugaydigan vaqt yoki 0)."""
    r = rooms.get(PRIME_CODE)
    if r is None or r.phase != "lobby":
        return 0, 0.0
    return sum(1 for p in r.players.values() if p.conns), r.deadline or 0.0


def go_prime(c: "Conn"):
    """Prime navbatiga o'tqazadi (yoki ketayotgan o'z Prime o'yiniga qaytaradi). Prime bo'lmasa yoki taqiqda bo'lsa — tushuntirish bilan rad."""
    live = seat_of(c.uid, live=True)
    if live is not None:                                    # o'yini ketyapti — avval o'sha
        if c.room is not live:
            if c.room is not None:
                c.room.leave(c, True)
            live.join(c)
        return live
    if not PRIME_ON:                                        # Prime o'yini vaqtincha yopiq
        if c.room is not None and c.room.mode == "prime" and c.room.phase == "over":
            c.room.leave(c, True)                           # tugagan Prime stolidan «yana» bosgan odam bosh sahifaga qaytadi
            c.send({"t": "state", "room": None})
        c.send({"t": "toast", "key": "prime_off", "ok": False})
        return None
    u = db.get_user(c.uid)
    if not meta.is_pro(u):
        c.send({"t": "toast", "key": "prime_need", "ok": False})
        return None
    cd = (u.get("cd_until") or 0) - time.time()
    if cd > 0:
        c.send({"t": "toast", "key": "prime_cd", "p": {"m": max(1, round(cd / 60))}, "ok": False})
        return None
    r = rooms.get(PRIME_CODE)
    if r is None or r.phase != "lobby":
        r = rooms[PRIME_CODE] = Room(PRIME_CODE, title="Prime", mode="prime")
    if c.room is r:
        return r
    if c.room is not None:
        c.room.leave(c, True)
    old = seat_of(c.uid)
    if old is not None and old is not r:
        vacate(old, c.uid)
    r.join(c)
    if not r.task_q or r.task_q.done():
        r.task_q = asyncio.create_task(prime_loop(r))
    r.sync()
    STATS["prime_join"] += 1
    return r


async def prime_loop(room: Room):
    """Prime navbati: PRIME_MIN odam yig'ilsa PRIME_WAIT soniyadan keyin boshlanadi (bot qo'shilmaydi); kamaysa — sanoq to'xtaydi."""
    noted = False
    while rooms.get(room.code) is room and room.phase == "lobby":
        hs = [p for p in room.players.values() if p.conns]
        if not hs:
            room.deadline = room.total = 0.0
            return
        if len(hs) >= PRIME_MIN:
            if not room.deadline:
                room.total, room.deadline = PRIME_WAIT, now() + PRIME_WAIT
                room.say("ev_prime_go", n=len(hs), s=int(PRIME_WAIT))
                room.sync()
            if len(hs) >= PRIME_MAX and room.deadline - now() > 5:
                room.deadline = now() + 5
                room.sync()
            if now() >= room.deadline and tour_locked():   # ochiq turnir ketyapti — Prime o'yini ham boshlanmaydi
                tour_lock_room(room)
            elif now() >= room.deadline:
                for p in [p for p in room.players.values() if not p.conns]:     # uzilib qolganlar o'yinga kirmaydi
                    room.remove(p)
                code = None
                while not code or code in rooms:
                    code = "P" + "".join(random.choice(CODE_ABC) for _ in range(4))
                rooms.pop(PRIME_CODE, None)                 # navbat bo'shadi: keyingi kelgan odam yangi Prime stolini ochadi
                room.code = code
                rooms[code] = room
                room.phase = "roles"
                room.task = asyncio.create_task(run_game(room))
                STATS["prime_games"] += 1
                return
        elif room.deadline:                                 # kimdir ketdi — sanoq to'xtaydi
            room.deadline = room.total = 0.0
            room.say("ev_prime_wait", k=len(hs), n=PRIME_MIN)
            room.sync()
        if not noted and len(hs) >= PRIME_NOTE_AT and BOT and NOTIFY_GAP > 0:
            noted = True
            asyncio.create_task(prime_notify(len(hs)))
        await asyncio.sleep(0.4)


async def prime_notify(n):
    """Navbatda odam yig'ila boshladi — onlayn bo'lmagan Prime o'yinchilarga botdan xabar (rozilik berganlarga, NOTIFY_GAP da bir marta)."""
    try:
        import tgbot
        uids = db.prime_notify_take(int(time.time() - NOTIFY_GAP), set(online) | limit_done(), NOTIFY_MAX)
        if uids:
            STATS["notified"] += await tgbot.prime_gather(BOT, uids, n, PRIME_MIN, silent=night_hour())
    except Exception as e:
        log.warning("Prime xabari: %s", e)


def send_lobby(c: "Conn"):
    info, c.q_sig = lobby_info(c.home, c.tabs, counts=sees_online(c.uid))
    c.send(info)


async def lobby_ticker():
    """Stolda o'tirmaganlarga (bosh sahifa) o'z stoli holatini yuborib turadi — faqat o'zgarganda."""
    while True:
        await asyncio.sleep(1)
        try:
            busy = sum(1 for x in rooms.values() if x.phase not in ("lobby", "over") for p in x.players.values() if not p.bot and p.conns)
            memo = {}
            for cs in list(online.values()):
                for c in list(cs):
                    if c.room is not None:
                        c.q_sig = None                      # stoldan qaytganda yangisini oladi
                        continue
                    info, sig = lobby_info(c.home, c.tabs, busy, memo, sees_online(c.uid))
                    if c.q_sig != sig:
                        c.q_sig = sig
                        c.send(info)
        except Exception:
            log.exception("lobby_ticker")


def night_hour():
    """Toshkent vaqti bilan tun (23:00–08:00): xabarlar ovozsiz boradi, guruhga esa yozilmaydi."""
    hour = (time.gmtime().tm_hour + 5) % 24
    return hour >= 23 or hour < 8


async def gather_notify(room: Room, stamp):
    """Stol yig'ila boshlaganda: rozilik bergan (onlayn bo'lmagan) o'yinchilarga botdan xabar — soatiga ko'pi bilan bitta; umumiy stol
    hammaga, rayon/guruh stoli — faqat o'z odamlariga. Guruh stoli bo'lsa, guruhning o'ziga ham yoziladi (GROUP_NOTE_GAP da bir marta)."""
    await asyncio.sleep(NOTIFY_DELAY)
    if rooms.get(room.code) is not room or room.phase != "lobby" or room.q_start != stamp:
        return
    humans = [p for p in room.players.values() if not p.bot and p.conns]
    if not humans or room.deadline - now() < min(20.0, QUICK_WAIT / 3):   # kelib ulgurmaydi
        return
    try:
        import tgbot
        d = regions.of_code(room.code)
        if ONE_TABLE or (room.code == regions.COMMON and not HOME_DISTRICT):      # umumiy stol — hammaning stoli
            uids = db.notify_take(int(time.time() - NOTIFY_GAP), set(online) | limit_done(), NOTIFY_MAX)
        else:
            uids = db.notify_take(int(time.time() - NOTIFY_GAP), set(online) | limit_done(), NOTIFY_MAX, code=room.code, district=d,
                                  common=room.code == regions.COMMON)
        if uids:
            STATS["notified"] += await tgbot.gather(BOT, uids, humans[0].name, len(humans), silent=night_hour(),
                                                    code="" if room.code == regions.COMMON else room.code,     # umumiy stol — odatdagi tugma
                                                    title=room.title or (regions.DISTRICTS.get(d, "") if d else ""))
        if room.chat_id and GROUP_NOTE_GAP > 0 and not GROUP_FEED and not night_hour():     # jonli holat yoqilgan bo'lsa — o'sha yozadi
            g = db.group_by_chat(room.chat_id)
            if g and g["active"] and time.time() - (g["note_t"] or 0) >= GROUP_NOTE_GAP:
                await tgbot.gather_group(BOT, g, humans[0].name, len(humans))
                STATS["group_notes"] += 1
    except Exception as e:
        log.warning("yig'ilish xabari: %s", e)


# ---------------------------------------------------------------- guruhdagi jonli holat
# Stolga kim o'tirgani va o'yin boshlangani guruhga yoziladi. Guruh xabarga to'lib ketmasligi uchun bu BITTA xabar: yig'ilish boshida
# yuboriladi (bildirishnoma bilan), keyin har o'zgarishda tahrirlanadi. Guruh stoli — o'z guruhiga; umumiy stol — hamma rasmiy rayon
# guruhlariga (stollar ajratilmagan paytda hamma shu stolda o'ynaydi).
def feed_chats(room: Room):
    if room.mode != "group" or getattr(room, "base", None):     # qo'shimcha stol guruhga yozmaydi (bitta xabar ikki stol o'rtasida aralashib ketmasin)
        return []
    if room.chat_id:
        return [room.chat_id]
    if room.code == regions.COMMON:
        # yagona stol — hamma rasmiy guruhga; stollar ajratilgan — faqat umumiy stol guruhi bo'lib turgan rayon(lar) guruhiga (COMMON_DISTRICTS):
        # qolgan rayon guruhlarida faqat o'z stoli haqida yoziladi
        return [g["chat_id"] for g in db.groups_all()
                if (g["official"] and (ONE_TABLE or g["district"] in COMMON_DISTRICTS)) or (not ONE_TABLE and not g["district"] and 0 in COMMON_DISTRICTS)]
    g = db.district_group(regions.of_code(room.code)) if regions.of_code(room.code) else None
    return [g["chat_id"]] if g else []


async def notes_fix():
    """Ishga tushganda: rayon guruhlaridagi eskirgan «Stolga o'tirish» tugmalari o'z stoli tugmasi bilan almashtiriladi (tgbot.notes_fix)."""
    try:
        import tgbot
        n = await tgbot.notes_fix(BOT)
        if n:
            log.info("guruh tugmalari yangilandi: %s ta guruh", n)
    except Exception:
        log.exception("notes_fix")


def feed_touch(room: Room):
    """Stolda nimadir o'zgardi — 2 soniyadan keyin guruhdagi xabar yangilanadi (ketma-ket o'zgarishlar bitta tahrirga yig'iladi)."""
    if not (BOT and GROUP_FEED) or room.mode != "group" or getattr(room, "feed_task", None):
        return
    room.feed_task = asyncio.create_task(feed_flush(room))


async def feed_flush(room: Room):
    try:
        await asyncio.sleep(2.0)
        room.feed_task = None
        if rooms.get(room.code) is not room or room.phase == "over":
            return
        hs = [p for p in room.players.values() if not p.bot and (p.conns or room.phase != "lobby")]
        key = (room.phase == "lobby", tuple(p.uid for p in hs))
        if not hs or key == getattr(room, "feed_key", None) or night_hour():
            return
        room.feed_key = key
        import tgbot
        for chat in feed_chats(room):
            left = max(0, int(room.deadline - now())) if room.phase == "lobby" and room.deadline else 0
            await tgbot.group_feed(BOT, chat, [(p.name, p.pro) for p in hs], room.phase != "lobby", left, sum(p.bot for p in room.players.values()),
                                   room.code, GROUP_FEED_NEW)
            STATS["group_feed"] += 1
            await asyncio.sleep(0.05)
    except Exception as e:
        room.feed_task = None
        log.warning("guruh holati: %s", e)


async def quick_loop(room: Room):
    """Odam yetarli bo'lsa yoki vaqt tugasa o'yinni boshlaydi; yetmagan o'rinlarni botlar egallaydi."""
    while rooms.get(room.code) is room and room.phase == "lobby":
        humans = [p for p in room.players.values() if not p.bot and p.conns]
        if not humans:
            room.deadline = 0.0
            return
        if room.q_pause:                                    # pauza: sanoq turibdi — o'tgan vaqt qadar muhlat (va yig'ilish boshi) suriladi
            t1 = now()
            dt, room.q_tick = max(0.0, t1 - room.q_tick), t1
            room.q_paused += dt
            room.deadline += dt
            room.q_start += dt
            many = len(humans) > QUICK_PAUSE_P
            if many or room.q_paused >= QUICK_PAUSE_MAX:     # odam ko'paydi yoki pauza vaqti tugadi — sanoq o'zi davom etadi
                room.q_pause = False
                room.say("ev_pause_many" if many else "ev_pause_end", n=len(humans))
                room.sync()
        if len(humans) >= QUICK_READY and not room.q_ready:  # reytingli o'yinga yetarli odam bor — yana uzoq kuttirmaymiz
            room.q_ready = True
            if room.deadline - now() > QUICK_READY_WAIT:
                room.total, room.deadline = QUICK_READY_WAIT, now() + QUICK_READY_WAIT
                room.sync()
        if len(humans) >= QUICK_FULL and not room.q_full:   # stol to'ldi: darhol emas — kechikkanlar ulgurishi uchun yana biroz kutadi
            room.q_full = True
            if room.deadline - now() > QUICK_FULL_WAIT:
                room.total, room.deadline = QUICK_FULL_WAIT, now() + QUICK_FULL_WAIT
            room.say("ev_full", n=len(humans), s=max(1, round(room.deadline - now())))
            room.sync()
        if now() >= room.deadline or room.go_now or len(room.players) >= MAX_PLAYERS:
            if tour_locked():                               # ochiq turnir ketyapti: oddiy o'yin boshlanmaydi (stoldagilar turnirni tomosha qiladi)
                tour_lock_room(room)
                await asyncio.sleep(2)
                continue
            tour_hold(room)
            room.q_pause = False
            while len(room.players) < room.fill:
                add_bot(room)
            room.phase = "roles"
            room.task = asyncio.create_task(run_game(room))
            feed_touch(room)
            return
        await asyncio.sleep(0.4)


_lock = {"t": -99.0, "v": None}


def tour_locked():
    """Oddiy o'yinlar yopiqmi (ochiq turnir ketyapti; tour.locked) — yopib turgan turnir yoki None. Stol sikllari tez-tez so'raydi — 2 s kesh."""
    if now() - _lock["t"] > 2:
        try:
            v = tour.locked()
        except Exception:
            log.exception("turnir: yopiqlik tekshiruvi")
            v = None
        _lock.update(t=now(), v=v)
    return _lock["v"]


def tour_seat(uid):
    """O'yinchining turnir stoli (raund ketyapti va u shu stolda) yoki None."""
    return next((r for r in rooms.values() if r.mode == "tour" and uid in r.players and r.phase != "over"), None)


def tour_rejoin(c, tr):
    """O'yinchi o'z turnir stoliga qaytadi (o'lib, stoldan chiqib ketgan bo'lsa ham — o'yinni oxirigacha ko'radi, natijasini oladi)."""
    if c.room is not None and c.room is not tr:
        c.room.leave(c, True)
    p = tr.players.get(c.uid)
    if p is not None:
        p.left = False                                      # chiqib ketganlar faqat o'liklar (tirigi chiqsa — o'yinni tark etgan, o'lgan hisoblanadi)
    if c.room is not tr:
        tr.join(c)


def tour_lock_msg(c):
    """Turnir paytida oddiy stolga o'tirmoqchi: tushuntirish va turnir oynasi (tomosha qilish tugmalari bilan)."""
    c.send({"t": "toast", "key": "tour_lock", "ok": False})
    c.send(tour_view(c.uid))
    c.send({"t": "tour_lock"})


def tour_lock_room(room: Room):
    """Oddiy stolda o'yin boshlanishi kerak edi, lekin turnir ketyapti: boshlanmaydi, sanoq 30 s ga suriladi (turnir tugagach — o'yin), stoldagilarga
    bir daqiqada bir marta tushuntirish."""
    room.go_now = False
    room.total, room.deadline = 30.0, now() + 30
    if now() - getattr(room, "lock_t", -99.0) > 60:
        room.lock_t = now()
        STATS["tour_lock_room"] += 1
        for p in room.players.values():
            for c in list(p.conns):
                tour_lock_msg(c)
    room.sync()


def tour_hold(room: Room):
    """Oddiy stolda o'yin boshlanyapti: turnir raundini kutayotganlar (tour.held) o'yinga kirmaydi — tomosha qilib turadi va raund
    boshlanganda turnir stoliga o'tadi (o'ynab turgan odamni o'yinidan sug'urib olmaslik uchun)."""
    hold = tour.held() if room.mode == "group" else set()
    for p in [p for p in room.players.values() if p.uid in hold and not p.bot]:
        for c in list(p.conns):
            room.spect.add(c)
            c.spect = True
            c.send({"t": "toast", "key": "tour_hold", "ok": True})
        room.players.pop(p.uid, None)                       # «stoldan turdi» deb yozilmaydi — u shu stolda tomosha qilib turibdi
    if hold:
        room.fix_host()
        room.sync()


def quick_join(c: Conn, r: Room):
    """Ochiq stolga o'tqazadi. O'yin ketayotgan bo'lsa, kelgan odam tomosha qiladi va keyingi o'yinga o'tiradi; botlar bilan mashq
    o'yini esa to'xtab, stol kelgan odam bilan qayta yig'iladi."""
    came = c.uid not in r.players or r.players[c.uid].left    # yangi odam yoki o'yindan chiqib, qaytib kelgan (uzilib qayta ulangan emas)
    if r.phase == "over" and came and not any(p.conns for p in r.players.values()):
        r.to_lobby()                                        # o'yin tugagan, stolda hech kim qolmagan
    fresh = not any(p.conns for p in r.players.values())
    new = c.uid not in r.players
    r.join(c)
    if r.mode == "prime":                                   # Prime stoli qayta yig'ilmaydi: o'z o'yiniga qaytgan odam shunchaki davom etadi
        return
    if r.phase != "lobby":
        if getattr(r, "resumed_until", 0) > now():          # endigina tiklangan o'yin: o'yinchilari hali qayta ulanmoqda — stol qayta yig'ilmaydi
            return
        if came and r.phase != "over" and (fresh or sum(not p.bot for p in r.players.values()) < MIN_RATED):
            # mashq (reytingsiz) o'yin ketayotgan edi yoki stolda faqat botlar qolgan: odam keldi — stol qayta yig'iladi
            r.to_lobby()
            r.say("ev_regather", p=c.name)
            STATS["regather"] += 1
        return
    if c.spect:                                             # to'la stolga sig'magan odam — keyingi o'yinga
        return
    if fresh or not r.task_q or r.task_q.done():
        quick_arm(r)
        r.sync()
    elif new and c.uid in r.players:
        quick_extend(r)
        r.sync()
    feed_touch(r)


# ---------------------------------------------------------------- qo'shimcha stollar (2-stol, 3-stol …)
# Odam kam paytda hamma bitta stolga yig'iladi. Stol to'lganda (TABLE2_ONLINE — 15 kishi o'tirgan yoki hisobli o'yin ketyapti) va stol
# atrofida shuncha odam bo'lganda shu stolning keyingisi ochiladi (kodi — asosiy kod + raqami: «R002», «R003»); u ham to'lsa — yana
# keyingisi (TABLES_MAX gacha). Bosh sahifada bitta «O'ynash» tugmasi bor (pick_table qayerga olib borishini tanlaydi); stolda esa
# «Boshqa stolga o'tish» tugmasi: o'yinchi o'z rayon stoli, umumiy stol va ularning ochiq nusxalari orasidan o'zi tanlaydi.
def table_busy(r: Room):
    """Kelgan odam bu stolda o'ynay olmaydi (faqat tomosha): hisobli o'yin ketyapti yoki yig'ilayotgan stol to'lgan."""
    if r.phase == "lobby":
        return len(r.players) >= r.cap
    return r.phase != "over" and humans_at(r) >= MIN_RATED


def table_full(r: Room):
    """Keyingi stolni ochishga asos: stol band yoki yig'ilayotgan stolda TABLE2_ONLINE (15) kishi o'tiribdi."""
    return r is not None and (table_busy(r) or (r.phase == "lobby" and humans_at(r) >= TABLE2_ONLINE))


def waiting_at(r: Room):
    return sum(1 for p in r.players.values() if not p.bot and p.conns) if r.phase == "lobby" else 0


def crowd(base):
    """Shu stol atrofidagi odamlar soni: uning stollarida o'tirgan, o'ynayotgan yoki tomosha qilayotganlar va bosh sahifada turganlar
    (umumiy stol — hammaniki; rayon/guruh stoli — o'z stoli shu bo'lganlarniki). Boshqa stolda o'tirganlar hisobga kirmaydi."""
    at = set()
    for k in range(1, TABLES_MAX + 1):
        r = rooms.get(base if k == 1 else base + str(k))
        if r is not None and r.public:
            at.update(p.uid for p in r.players.values() if not p.bot and p.conns)
            at.update(c.uid for c in r.spect)
    n = len(at)
    for uid, cs in online.items():
        if uid not in at and all(c.room is None for c in cs) and (base == regions.COMMON or any(getattr(c, "home", base) == base for c in cs)):
            n += 1
    return n


def table_open(base, k):
    """k-stol (k ≥ 2) ochiqmi: oldingisi to'lgan va stol atrofida 15·(k−1) kishi bor; yoki u yerda allaqachon odamlar o'tiribdi/o'ynayapti
    (odam kamayib qolsa ham boshlangan yig'ilish va o'yin davom etadi)."""
    if not TABLE2 or not 2 <= k <= TABLES_MAX:
        return False
    r = rooms.get(base + str(k))
    if r is not None and r.phase != "over" and any(p.conns for p in r.players.values()):
        return True
    prev = rooms.get(base + str(k - 1) if k > 2 else base)
    return table_full(prev) and crowd(base) >= TABLE2_ONLINE * (k - 1)


def nth_table(main: Room, k, create=False):
    """Asosiy stolning k-nusxasi (yo'q bo'lsa va create — ochiladi)."""
    code = main.code + str(k)
    r = rooms.get(code)
    if r is None and create:
        r = rooms[code] = Room(code, title=(main.title or regions.title(main.code)) + f" · {k}", public=True)
        r.base = main.code
        STATS["table2"] += 1
    return r


def pick_table(home):
    """«O'ynash» (stol tanlanmagan) qaysi stolga olib boradi: (asosiy kod, stol raqami). Har doim o'yinchining o'z stoli (rayon stoli;
    rayon tanlanmagan bo'lsa — umumiy stol): uning ochiq nusxalaridan o'ynasa bo'ladigani — eng ko'p odam kutayotgani (teng bo'lsa —
    kichik raqamlisi: odamlar bo'linmasin); hammasi band — asosiysi (tomosha qilib, keyingi o'yinga o'tiradi). Boshqa stolga (umumiy
    stol, boshqa nusxa) o'yinchi stolning o'zidagi «Boshqa stolga o'tish» orqali o'tadi."""
    best = None
    for k in range(1, TABLES_MAX + 1):
        if k > 1 and not table_open(home, k):
            continue
        r = rooms.get(home if k == 1 else home + str(k))
        if r is not None and (r.mode != "group" or table_busy(r)):
            continue
        w = waiting_at(r) if r is not None else 0           # r yo'q — ochiq, lekin hali hech kim o'tirmagan stol
        if best is None or w > best[0]:
            best = (w, k)
    return home, (best[1] if best else 1)


def pick_room(c: Conn):
    """«O'ynash» bosilganda o'tqaziladigan stol: o'z o'rni bor stol (uzilib qaytgan) yoki pick_table tanlagani (yo'q bo'lsa — ochiladi)."""
    mine = seat_of(c.uid)
    if mine is not None and mine.mode == "group":
        return mine
    base, k = pick_table(default_code(c.uid))
    main = table_for(base)
    return main if k == 1 else nth_table(main, k, create=True)


def go_table(c: Conn, code="", strict=False):
    """Ochiq stolga olib boradi: o'yini ketayotgan o'z stoli → so'ralgan stol → o'z (rayon) stoli. Bir odam — bitta stol.
    Noma'lum kod: strict (qo'lda terilgan) — xato; aks holda o'z stoli (eski havola va qadalgan tugmalar ishlayveradi)."""
    want = table_for(code) if code else None
    if code and want is None and strict:
        c.send({"t": "toast", "key": "err_room"})
        return None
    g = db.group_by_code(code) if len(code) in (3, 6) else None
    if g:                                                   # guruh tugmasidan kelgan — «mening stollarim» va shu guruh xabarlari uchun
        db.member_touch(g["code"], c.uid)                   # (stollar ajratilmagan paytda ham yoziladi)
        for o in online.get(c.uid, ()):
            refresh_home(o)
    room = c.room
    target = seat_of(c.uid, live=True)
    if target is None:                                      # stol aniq tanlangan bo'lsa — aynan o'sha; tanlanmagan bo'lsa — pick_table tanlagani
        target = want if want is not None else pick_room(c)
    if room is target:
        return room
    if room is not None:
        if room.public and want is None and not (c.spect and not table_busy(target)):
            return room                                     # stolda o'tirib «O'ynash»ni qayta bosdi — joyida qoladi (tomoshabin bo'sh stolga o'tadi)
        room.leave(c, True)
    old = seat_of(c.uid)
    if old is not None and old is not target:
        vacate(old, c.uid)
    quick_join(c, target)
    return target


def group_room(chat_id, title=""):
    """Guruhning stoli (bot buyrug'i uchun): guruh ro'yxatga olinadi va uning doimiy kodi bo'yicha stol qaytadi."""
    return table_for(db.group_touch(chat_id, title)["code"])


# ---------------------------------------------------------------- o'yin dvigateli
def deal_roles(room: Room):
    ps = list(room.players.values())
    random.shuffle(ps)
    n = len(ps)
    roles = mafia_team(n) + [DOC, COM] + ([AYAZ] if n >= AYAZ_MIN and room.mode != "tour" and season.on() else [])   # bayram: Ayaz ata
    civ_keep = max(1, n // 5)
    pool = [r for r, m in OPTIONAL if n >= m and n not in OPT_SKIP.get(r, ())
            and not (r == JESTER and room.mode in ("prime", "tour"))]     # Diywana yolg'iz yutsa ikki tomon ham yutqazadi — Elo uchun adolatsiz
    random.shuffle(pool)
    roles += pool[:max(0, n - len(roles) - civ_keep)]
    roles += [CIV] * (n - len(roles))
    for p, r in zip(ps, roles):
        p.role = r
    for uid, want in (DEV_ROLES.items() if DEV else ()):   # faqat sinov serverida: kerakli rolni olish
        p, q = room.players.get(uid), next((x for x in ps if x.role == want), None)
        if p and q:
            p.role, q.role = q.role, p.role


def apply_cards(room: Room):
    for p in list(room.players.values()):
        if p.role == CIV and p.uid > 0 and not room.practice and db.has_item(p.uid, "active"):
            others = [q for q in room.players.values() if q.role != CIV and q is not p
                      and not (q.uid > 0 and db.has_item(q.uid, "active"))]
            if others and room.use(p.uid, "active"):
                q = random.choice(others)
                p.role, q.role = q.role, p.role
                room.say("dm_active", to=p.uid)
        if room.use(p.uid, "double"):
            room.doubles.add(p.uid)
            room.say("dm_double", to=p.uid)


def winner(room: Room):
    if room.jester_won:
        return "jester"
    alive = room.alive()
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


def end_now(room: Room):
    """Tirik o'yinchi tashlab ketib, o'yin hal bo'ldi: joriy bosqich (muhokama, ovoz berish…) tugashini kutmasdan yakunlanadi.
    Avval o'yin vazifasi to'xtatiladi, keyin odatdagi yakun (finish) bajariladi — natija, tanga va reyting odatdagidek yoziladi."""
    old = room.task

    async def run():
        if old and not old.done():
            old.cancel()
            await asyncio.wait([old])
        if room.phase not in ("lobby", "over"):
            finish(room)
    try:
        room.task = asyncio.get_running_loop().create_task(run())
    except RuntimeError:                                    # ishlayotgan sikl yo'q (sinxron sinovlar) — o'yin vazifasi ham yo'q
        pass


async def run_game(room: Room):
    try:
        room.log.clear()
        room.used = set()
        room.practice = sum(not p.bot for p in room.players.values()) < MIN_RATED     # kam odam — mashq: reyting va tanga yozilmaydi
        for p in room.players.values():
            p.alive, p.ready, p.left, p.quit, p.acted, p.missed, p.seen = True, False, False, False, False, 0, False
        deal_roles(room)
        apply_cards(room)
        # o'yin izi (Elo uchun): boshlang'ich rol, to'g'ri/noto'g'ri ovozlar, doktor qutqargani, komissar topgani
        room.track = {p.uid: {"role0": p.role, "v_ok": 0, "v_bad": 0, "save": 0, "find": 0} for p in room.players.values()}
        room.phase = "roles"
        room.say("ev_started", n=len(room.players))
        bots = [p for p in room.players.values() if p.bot]
        if bots and random.random() < 0.7:
            bots_plan(room, [(random.uniform(1.5, 4.0), random.choice(bots), "hi", {})], room.tick + 1)
        await room.wait(T_ROLES)
        await game_loop(room)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("game %s", room.code)
        room.say("ev_error")
        room.end(None)


async def game_loop(room: Room, skip_night=False):
    """Tun → kun sikli, o'yin tugaguncha. skip_night — tiklangan o'yin kunduzdan davom etadi (tun allaqachon o'tgan)."""
    try:
        while True:
            acted = True if skip_night else await night(room)
            skip_night = False
            if finish(room):
                return
            voted = await day(room)
            if finish(room):
                return
            # faolsizlik faqat tirik odamlar bo'lganda sanaladi; faqat botlar qolsa, ular o'yinni oxiriga yetkazadi
            humans_alive = any(not p.bot for p in room.alive())
            talked = any(u > 0 for u in room.spoke)          # kunduzi chatga yozgan yoki gapirgan odam bor
            room.idle = 0 if (acted or voted or talked or not humans_alive) else room.idle + 1
            if room.idle >= MAX_IDLE:
                room.say("ev_idle")
                room.end(None)
                return
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("game %s", room.code)
        room.say("ev_error")
        room.end(None)


def bot_act(room: Room, b: P):
    if b.uid not in room.pending:
        return
    a = ACTION[b.role]
    ts = room.targets_for(b, a)
    if not ts:
        return do_act(room, b, 0)
    t = random.choice(ts)
    if b.role == COM:                                      # bot-komissar: fosh bo'lganni otadi, bo'lmasa eng shubhali tekshirilmaganni tekshiradi
        known = [x for x in ts if x.uid in room.com_found]
        if known:
            return do_act(room, b, random.choice(known).uid, "shoot")
        t = max([x for x in ts if x.uid not in room.com_clear] or ts, key=lambda x: room.sus[x.uid] + random.random())
    elif a == "kill":                                      # mafia kelishib oladi: sherigi tanlaganiga qo'shiladi
        picks = [v for u, v in room.acts.items() if room.players[u].role in KILLERS and v in {x.uid for x in ts}]
        mate = any(q.conns for q in room.alive(EVIL))
        if picks:
            t = room.players[picks[-1]]
        else:                                              # o'zini oshkor qilgan komissar, keyin mafiaga ovoz berganlar
            evil = {q.uid for q in room.players.values() if q.role in EVIL}
            t = max(ts, key=lambda x: (3 if room.claim and room.claim[0] == x.uid else 0)
                    + (1.5 if room.last_votes.get(x.uid) in evil else 0) + random.random())
            if mate:
                room.bot_say(b, "m", ch="mafia", t=t.name)
    elif a == "heal":                                      # doktor: o'zini oshkor qilgan komissarni, ba'zan o'zini asraydi
        cl = room.players.get(room.claim[0]) if room.claim else None
        if cl in ts and random.random() < 0.6:
            t = cl
        elif b in ts and random.random() < 0.15:
            t = b
    do_act(room, b, t.uid)


async def night(room: Room):
    t = now()
    if room.n0 and room.public and not room.practice:      # o'tgan sikl (tun + kun) qancha davom etdi — taxmin shundan o'rganadi
        ETA["cycle"] = 0.8 * ETA["cycle"] + 0.2 * min(600.0, max(30.0, t - room.n0))
    room.n0 = t
    room.phase = "night"
    room.day += 1
    room.acts, room.pending, room.flavored = {}, set(), set()
    room.no_vote, room.com_shoot, room.frozen = None, False, None
    if not room.alive(KILLERS):                            # mafia qolmasa advokat/josus mafiaga aylanadi
        heir = room.first(LAWYER) or room.first(SPY)
        if heir:
            heir.role = MAFIA
            room.say("dm_promoted", to=heir.uid)
    if not room.first(COM) and room.first(SERGEANT):       # komissar o'lsa serjant o'rniga o'tadi
        s = room.first(SERGEANT)
        s.role = COM
        room.say("dm_promoted_com", to=s.uid)
    room.pending = {p.uid for p in room.alive() if p.role in ACTION and p.on}
    room.say("ev_night", d=room.day)
    room.bots_do(bot_act, T_NIGHT)
    t0 = now()
    if room.pending:
        await room.wait(T_NIGHT)
    else:
        room.tick += 1
    rest = T_NIGHT_MIN - (now() - t0)
    if rest > 0:                                           # tun juda tez tugab qolmasin
        room.total, room.deadline = T_NIGHT_MIN, t0 + T_NIGHT_MIN
        room.sync()
        await asyncio.sleep(rest)
    for u in room.pending:                                 # ulangan, lekin tanlov qilmagan odam
        q = room.players.get(u)
        if u > 0 and q and q.conns:
            q.missed += 1
    room.pending = set()
    acted = any(u > 0 for u in room.acts)
    await resolve_night(room)
    return acted


async def resolve_night(room: Room):
    first = {r: room.first(r) for r in ROLE_ORDER}        # tun boshidagi tiriklar
    lover, doc, com, don = first[LOVER], first[DOC], first[COM], first[DON]
    guard, bum, spy, lawyer, maniac, ayaz = first[GUARD], first[BUM], first[SPY], first[LAWYER], first[MANIAC], first[AYAZ]
    P_ = room.players

    blocked = room.acts.get(lover.uid) if lover else None
    room.last_block = blocked
    eff = {u: t for u, t in room.acts.items() if u != blocked}   # Ma'shuqa mehmonining harakati bekor

    kills = {u: t for u, t in eff.items() if P_[u].role in KILLERS}
    top, _ = plural_top(collections.Counter(kills.values()))
    victim_m = None
    if len(top) == 1:
        victim_m = top[0]
    elif top:                                              # tenglik — Don hal qiladi
        dt = kills.get(don.uid) if don else None
        victim_m = dt if dt in top else random.choice(top)

    heal = eff.get(doc.uid) if doc else None
    room.last_heal = heal
    if doc and heal == doc.uid:
        room.doc_self_used = True
    guarded = eff.get(guard.uid) if guard else None
    client = eff.get(lawyer.uid) if lawyer else None
    gift = eff.get(ayaz.uid) if ayaz else None             # Ayaz ata sovg'asi: yaxshiga — qalqon, yomonga — hech narsa (AYAZ_FREEZE)
    room.last_gift = gift
    coal = bool(gift) and (P_[gift].role in EVIL or P_[gift].role == MANIAC)

    shot = eff.get(com.uid) if com and room.com_shoot else None      # komissar tekshirmay, otishni tanlagan
    deaths, notes, dms = [], [], []
    for v in (victim_m, eff.get(maniac.uid) if maniac else None, shot):
        if not v or v in deaths or not P_[v].alive:
            continue
        if v == heal:
            notes.append("saved"); dms.append((v, "dm_saved", {}))
            room.trace(doc.uid, "save")
        elif v == gift and not coal:                       # Ayaz ata sovg'asi — sehrli qor qalqoni
            notes.append("ayaz"); dms.append((v, "dm_ayaz_saved", {}))
            room.trace(ayaz.uid, "save")
        elif guarded == v and guard.uid not in deaths:
            notes.append("guarded"); deaths.append(guard.uid)
            dms += [(v, "dm_survived", {}), (guard.uid, "dm_guard_died", {})]
            guarded = None
        elif room.use(v, "shield"):
            notes.append("shield"); dms.append((v, "dm_survived", {}))
        elif P_[v].role == LUCKY and random.random() < 0.5:
            notes.append("lucky"); dms.append((v, "dm_survived", {}))
        else:
            deaths.append(v)

    if com and com.uid in room.acts:                       # komissar (natija serjantga ham boradi)
        if com.uid == blocked:
            dms.append((com.uid, "dm_cshoot_blocked" if room.com_shoot else "dm_com_blocked", {}))
        elif not room.com_shoot:                            # otgan bo'lsa natija tongda hammaga ko'rinadi
            tgt = P_[room.acts[com.uid]]
            bad = tgt.role in EVIL - {DON} or tgt.role == MANIAC
            if tgt.uid == client:
                bad = False
            if bad and room.use(tgt.uid, "docs"):
                bad = False
                dms.append((tgt.uid, "dm_docs", {}))
            res = "civ" if not bad else ("maniac" if tgt.role == MANIAC else "mafia")
            (room.com_found if bad else room.com_clear).add(tgt.uid)
            if bad:
                room.trace(com.uid, "find")
            dms.append((com.uid, "dm_com", {"t": room.tag(tgt), "res": res}))
            if first[SERGEANT]:
                dms.append((first[SERGEANT].uid, "dm_sergeant", {"t": room.tag(tgt), "res": res}))
    if spy and spy.uid in eff:                             # josus — natija butun mafiaga
        tgt = P_[eff[spy.uid]]
        for m in room.alive(EVIL):
            dms.append((m.uid, "dm_spy", {"t": room.tag(tgt), "role": tgt.role}))
    if bum and bum.uid in eff:                             # daydi — kim kelganini ko'radi
        tid = eff[bum.uid]
        who = [room.tag(P_[u]) for u, t in eff.items() if t == tid and u != bum.uid]
        dms.append((bum.uid, "dm_visit", {"t": room.tag(P_[tid]), "who": ", ".join(who)}) if who
                   else (bum.uid, "dm_visit_none", {"t": room.tag(P_[tid])}))

    await room.tts_wait("d", [P_[v] for v in deaths], 3.5)
    deaths = [v for v in deaths if P_[v].alive]            # kutish paytida stoldan turib ketgan bo'lsa — u allaqachon e'lon qilingan
    for v in deaths:
        P_[v].alive = False
        y = room.last_votes.get(v)                         # tinch odam o'ldirildi: u kimga ovoz bergan bo'lsa, o'sha shubhaliroq
        if y and P_[v].role in GOOD:
            room.sus[y] += 0.5
    room.say("ev_morning")
    for v in deaths:
        room.say("ev_died", p=room.tag(P_[v]), role=P_[v].role, uid=v, tts=room.tts_for("d", P_[v]))
    room.saved = "saved" in notes
    for n in dict.fromkeys(notes):
        room.say("ev_" + n)
    if not deaths and not notes:
        room.say("ev_nobody")
    if gift and "ayaz" not in notes:                       # sovg'a qoldirildi (kimga — aytilmaydi)
        room.say("ev_ayaz_gift")
    if gift:
        dms.append((ayaz.uid, "dm_ayaz_gave", {"t": room.tag(P_[gift])}))
    for uid, key, params in dms:
        room.say(key, to=uid, **params)
    room.lw = set(deaths)
    if blocked and P_[blocked].alive:
        room.no_vote = blocked
        room.say("dm_blocked", to=blocked)
    if coal and AYAZ_FREEZE and P_[gift].alive:            # yomonga — muz: bugun ovoz bera olmaydi (faqat o'ziga aytiladi)
        room.frozen = gift
        room.say("dm_frozen", to=gift)
    room.phase = "day"
    for v in deaths:
        if P_[v].role == HUNTER:
            await hunter_revenge(room, P_[v])


def bot_shoot(room: Room, b: P):
    if room.hunter == b.uid:
        ts = [x for x in room.alive() if x.uid != b.uid]
        if ts:
            do_act(room, b, random.choice(ts).uid)


async def hunter_revenge(room: Room, h: P):
    """O'lgan ovchi bitta odamni otadi (otilgan ham ovchi bo'lsa — u ham otadi)."""
    if not [x for x in room.alive() if x.uid != h.uid] or winner(room) or not h.on:
        return
    prev = room.phase
    room.phase, room.hunter, room.hunter_shot = "hunter", h.uid, None
    room.bots_do(bot_shoot, T_HUNTER)
    await room.wait(T_HUNTER)
    shot, room.hunter, room.phase = room.hunter_shot, None, prev
    t = room.players.get(shot) if shot else None
    if not t or not t.alive:
        room.say("ev_hunter_miss", h=room.tag(h))
        return
    await room.tts_wait("d", [t], 3)
    if not t.alive:                                        # kutish paytida o'zi turib ketgan
        return
    t.alive = False
    room.say("ev_hunter_shot", h=room.tag(h), p=room.tag(t), role=t.role, uid=t.uid, tts=room.tts_for("d", t))
    if t.role == HUNTER:
        await hunter_revenge(room, t)


def bot_vote(room: Room, b: P):
    """Bot eng shubhali deb bilganiga ovoz beradi; ko'pchilik kimga ovoz berayotganini ham hisobga oladi."""
    if not b.alive or room.phase != "vote" or b.uid in (room.no_vote, room.frozen):
        return
    tally = room.tally()
    c = [(bot_score(room, b, x) + 0.4 * tally.get(x.uid, 0), x) for x in room.alive() if x.uid != b.uid]
    s, t = max(c, key=lambda z: z[0]) if c else (-1, None)
    if not t or s < 0 or (s < 1.2 and random.random() < 0.1):
        return do_vote(room, b, 0)
    do_vote(room, b, t.uid)
    if room.bot_n < 3 and random.random() < 0.3:
        room.bot_say(b, "vote", t=t.name)


def bot_verdict(room: Room, b: P):
    acc = room.players.get(room.accused)
    if not acc:
        return
    if b.role in EVIL:
        yes = acc.role not in EVIL and random.random() < 0.8
    elif b.role == COM and (acc.uid in room.com_found or acc.uid in room.com_clear):
        yes = acc.uid in room.com_found
    elif room.claim and acc.uid in room.claim:             # komissar aytgan odam osiladi, komissarning o'zi — yo'q
        yes = random.random() < (0.9 if room.claim[1] == acc.uid else 0.15)
    else:
        yes = random.random() < min(0.9, max(0.3, 0.55 + 0.12 * room.sus[acc.uid]))
    do_verdict(room, b, yes)


async def day(room: Room):
    loop = asyncio.get_running_loop()
    room.phase = "day"
    for p in room.players.values():
        p.ready = False
    room.lw_until = now() + T_LASTWORD
    if room.lw:
        d = room.day
        loop.call_later(T_LASTWORD + 0.2, lambda: room.phase == "day" and room.day == d and (room.lw.clear() or room.sync()))
    room.say("ev_day")
    room.spoke = set()
    bots_day(room, [u for u in room.lw if u in room.players])
    await room.wait(T_DAY if room.humans() else min(T_DAY, 3))
    room.lw = set()
    room.quiet = {p.uid for p in room.alive() if not p.bot and p.conns and p.uid not in room.spoke}
    for u in room.quiet:
        room.sus[u] += 0.15                                # jim o'tirgan odam biroz shubhali

    room.phase, room.votes, room.accused = "vote", {}, None
    room.vote_t = {}                                       # kim qachon ovoz bergani (oxirgi tanlovi): «birinchilardan bo'lib topdi» uchun
    room.say("ev_vote")
    room.bots_do(bot_vote, T_VOTE)
    await room.wait_votes(T_VOTE, VOTE_GRACE)
    room.last_votes = dict(room.votes)
    trace_votes(room)
    for p in room.voters():
        if not p.bot and p.conns and p.uid not in room.votes:
            p.missed += 1
    top, n = plural_top(room.tally())
    voted = any(u > 0 for u in room.votes)
    if not (len(top) == 1 and top[0] != 0):
        room.say("ev_nohang")
        room.votes = {}
        return voted

    acc = room.players[top[0]]
    room.accused = acc.uid
    room.phase = "defense"                                 # ovoz berish yopildi; boshlovchi jumlasi tayyor bo'lishini qisqa kutamiz
    await room.tts_wait("a", [acc], 2.5)
    room.say("ev_accused", p=room.tag(acc), n=n, uid=acc.uid, tts=room.tts_for("a", acc))
    room.tts_want("h", acc)                                # hukm jumlalari himoya va ovoz berish paytida tayyorlanadi
    room.tts_want("s", acc)
    if acc.bot:                                            # ayblangan bot o'zini himoya qiladi
        bots_plan(room, [(random.uniform(0.6, 1.4), acc, "def_com" if room.claim and room.claim[0] == acc.uid else "def", {})],
                  room.tick + 1)
    await room.wait(T_DEFENSE if acc.conns else min(T_DEFENSE, 6 if acc.bot else 3))
    room.phase, room.verdict = "verdict", {}
    if room.verdict_voters():
        room.bots_do(bot_verdict, T_VERDICT)
        await room.wait(T_VERDICT)
    y, no = room.verdict_counts()
    room.sealed = True                                     # natija hisoblandi — jumla kutilayotganda ovozni o'zgartirib bo'lmaydi
    if not acc.alive:
        pass
    elif y > no and room.use(acc.uid, "immunity"):
        room.say("ev_immunity", p=room.tag(acc), uid=acc.uid)
    elif y > no:
        await room.tts_wait("h", [acc], 2.5)
        if acc.alive:                                      # kutish paytida o'zi turib ketmagan bo'lsa
            acc.alive = False
            room.say("ev_hanged", p=room.tag(acc), y=y, n=no, role=acc.role, uid=acc.uid, tts=room.tts_for("h", acc))
            bots_learn(room, acc)
            if acc.role == JESTER:
                room.jester_won = acc.uid
            elif acc.role == HUNTER:
                room.phase = "day"
                await hunter_revenge(room, acc)
    else:
        await room.tts_wait("s", [acc], 2)
        if acc.alive:
            room.say("ev_spared", p=room.tag(acc), y=y, n=no, uid=acc.uid, tts=room.tts_for("s", acc))
    room.accused, room.votes, room.verdict, room.sealed = None, {}, {}, False
    return True


def trace_votes(room: Room):
    """O'yin izi (shaxsiy hissa uchun): raqib tomonga berilgan ovoz — to'g'ri (v_ok), o'z tomoniga — noto'g'ri (v_bad);
    har raqib nishonga birinchi bo'lib ovoz bergan (ko'pchilikka ergashmagan) odamga — qo'shimcha «first»."""
    firsts, vt = {}, getattr(room, "vote_t", {})
    for u, t in room.votes.items():
        a, b = room.players.get(u), room.players.get(t)
        if not (a and b and t > 0):
            continue
        same = elo.side_of(a.role) == elo.side_of(b.role)
        room.trace(u, "v_bad" if same else "v_ok")
        if not same:
            k = (t, elo.side_of(a.role))
            if k not in firsts or vt.get(u, 9e18) < vt.get(firsts[k], 9e18):
                firsts[k] = u
    for u in firsts.values():
        room.trace(u, "first")


def finish(room: Room):
    w = winner(room)
    if not w:
        return False
    if room.mode in ("prime", "tour"):                      # Prime va turnir: butun o'yinda hech narsa qilmagan odam ham tashlab ketgan hisoblanadi
        for p in room.players.values():
            if not p.bot and not p.acted and not p.quit:
                p.quit = True
                if room.mode == "prime":
                    db.set_cd(p.uid, time.time() + PRIME_CD)
    win = [p for p in room.players.values() if p.role in TEAM[w] and not p.quit]   # tirikligida tashlab ketgan — mag'lub
    room.winners = [p.uid for p in win]
    humans = [p for p in room.players.values() if not p.bot]
    try:
        if not room.practice:
            gid = db.save_game(room.chat_id, w, room.day, [(p.uid, p.name, p.role, int(p in win), int(p.alive)) for p in humans],
                               code=room.code if room.public else "", mode=room.mode, size=len(room.players))
            try:                                            # Elo — faqat Prime o'yinlarida; xatosi o'yin yakunini buzmasin
                if room.mode != "prime":
                    raise StopIteration
                tr = getattr(room, "track", {})
                room.elo = meta.apply_elo(gid, [{"uid": p.uid, "role0": tr.get(p.uid, {}).get("role0", p.role), "bot": p.bot, "quit": p.quit,
                                                 "track": tr.get(p.uid)} for p in room.players.values()], w, len(room.players))
                STATS["elo"] += 1
            except StopIteration:
                room.elo = {}
            except Exception:
                room.elo = {}
                log.exception("elo")
        room.results = meta.apply_game([(p.uid, p in win, p.alive) for p in humans], room.practice, draw=w == "draw")
        for p in humans:                                    # do'st chaqirgan odamga mukofot berildi — unga ilovada va botdan xabar
            ref = room.results.get(p.uid, {}).pop("ref_to", None)
            if ref:
                ref_notify(ref, p.name)
        tr0 = getattr(room, "track", {})
        for uid, tgt in room.guess.items():                 # arvohlar bashorati: tinch tomonda o'ynab o'lgan odam mafiyani (yoki manyakni) topgan bo'lsa
            me_role, his = tr0.get(uid, {}).get("role0"), tr0.get(tgt, {}).get("role0")
            if uid in room.results and me_role and his and elo.side_of(me_role) == "civ":
                hit = elo.side_of(his) in ("mafia", "maniac")
                room.results[uid]["guess"] = hit
                if hit and not room.practice and uid > 0:
                    db.add_coins(uid, GUESS_COINS)
                    room.results[uid]["coins"] += GUESS_COINS
                    room.results[uid]["guess_coins"] = GUESS_COINS
        for uid, d in (getattr(room, "elo", None) or {}).items():      # Prime: Elo o'zgarishi (kalibrovka tugaguncha son ko'rsatilmaydi)
            ev = elo_view(db.get_user(uid), prime=True)
            if uid in room.results and ev:
                room.results[uid]["elo"] = dict(ev, d=d if ev["v"] is not None else None)
        for p in humans:
            p.lvl = level(p.uid)
            for c in p.conns:
                c.lvl = p.lvl
                c.send(profile(p.uid))
    except Exception:
        log.exception("yakun")
    room.say("ev_win_" + w)
    room.why = None
    if w == "mafia":                                        # nega tugadi: tiriklar orasida mafiya tinchlardan kam emas (ovoz bilan yengib bo'lmaydi)
        m = len(room.alive(EVIL))
        room.why = {"m": m, "c": len(room.alive()) - m}
        if room.why["c"]:
            room.say("ev_why_mafia", **room.why)
    room.end(w)
    STATS["games"] += 1
    room.feed_key = None                                    # keyingi yig'ilish guruhga yangidan yoziladi
    if BOT and not room.practice and feed_chats(room):      # guruhga faqat hisobga olingan o'yin natijasi yoziladi
        asyncio.create_task(notify_group(room, w))
    if BOT and not room.practice:                           # rayon guruhidagi teglar: liga va reyting, haftalik o'rin (tgbot.tags_sync)
        asyncio.create_task(tags_after([p.uid for p in humans]))
    return True


# ---------------------------------------------------------------- soat bo'yicha ishlar: kunlik viktorina, hafta almashishi, haftalik yakun
CRON_TICK = float(E("CRON_TICK", 20))
BIO_BUSY = []                                               # bio tekshiruvi ishlayapti (Telegram sekin javob bersa — ikkinchisi boshlanmaydi)
BIO_AUTO = E("BIO_AUTO", "1") != "0"                        # bio topshirig'i: kuzatilayotganlarning bio'si kuniga meta.BIO_CHECKS marta tasodifiy vaqtda
BIO_SCAN_MAX = int(E("BIO_SCAN_MAX", 40))                   # bir tikda hali kuzatilmayotganlardan ko'pi bilan shuncha bio o'qiladi (deploydan keyin to'planib qolsa)
STORY_NOTE = E("STORY_NOTE", "9-22")                        # «story'ingiz o'chdi» xabari shu soatlar orasida (Toshkent) yuboriladi
STORY_DIR = E("STORY_DIR", os.path.join(os.path.dirname(db.PATH), "story"))   # story uchun shaxsiy rasmlar (/story/…)
STORY_MAX = 900 * 1024
QUIZ_AT = E("QUIZ_AT", "20:30")                             # kunlik viktorina rasmiy rayon guruhlariga shu vaqtda (Toshkent); bo'sh — o'chiq
WEEK_POST_AT = E("WEEK_POST_AT", "10:00")                   # haftalik yakun guruhlarga dushanba kuni shu vaqtda yoziladi; bo'sh — o'chiq
QUIZ_WINDOW = 30                                            # vaqtidan shuncha daqiqa kechiksa ham yuboriladi (restart paytiga to'g'ri kelsa)


def _hm(s):
    """'20:30' → kun boshidan daqiqalar; noto'g'ri yoki bo'sh — None."""
    try:
        h, m = str(s).split(":")
        return int(h) * 60 + int(m) if 0 <= int(h) < 24 and 0 <= int(m) < 60 else None
    except ValueError:
        return None


def week_roll(cur=None, prev=None, prev_start=None):
    """Hafta almashganini bir marta sezadi: o'tgan haftaning yakuni saqlanadi (har rayonning uchligi — haftalik ochko bo'yicha, rayonlar
    musobaqasi — g'alabalar bo'yicha), do'st chaqirish musobaqasi g'oliblariga sovrin beriladi. Yakun guruhlarga keyinroq (kunduzi)
    yoziladi — cron_tick. Natija: yakun (dict) yoki None (hafta almashmagan / birinchi ishga tushish / uzoq tanaffus)."""
    cur = cur or meta.week_id()
    seen = db.setting("week_seen")
    if seen == cur:
        return None
    db.set_setting("week_seen", cur)
    prev = prev or meta.week_id(datetime.date.today() - datetime.timedelta(days=7))
    if seen != prev:                                        # birinchi marta yoki bir haftadan ko'p to'xtab turgan — yakun chiqarilmaydi
        return None
    prev_start = prev_start if prev_start is not None else meta.week_start() - 7 * 86400
    top = {}
    for g in db.groups_all(official=True):
        rows = db.week_top_rows(g["district"], prev)
        if rows:
            top[str(g["district"])] = [[n or str(u), p] for u, n, p in rows]
    race = sorted(([d, v[2], v[1], v[0]] for d, v in db.district_rank(prev_start).items() if d in regions.DISTRICTS and v[1]),
                  key=lambda r: (-r[1], -r[2], r[0]))
    won = meta.ref_week_close(prev_start)
    data = {"week": prev, "top": top, "race": race, "ref": [[n, k] for _, n, k, _, _, _ in won]}
    db.set_setting("weekly:" + prev, json.dumps(data, ensure_ascii=False))
    db.set_setting("week_post", prev)
    STATS["week_roll"] += 1
    log.info("hafta yakuni %s: %s rayon, do'st chaqirish g'oliblari %s", prev, len(top), len(won))
    for uid, _, n, place, days, gems in won:                # g'oliblar: ochiq ilovada xabar va yangi hisob; botdan shaxsiy xabar
        refresh_badge(uid)
        for o in online.get(uid, ()):
            o.send(profile(uid))
            o.send({"t": "toast", "key": "rw_won", "p": {"p": place, "d": days, "g": gems}, "ok": True})
        if BOT:
            asyncio.ensure_future(tg_ref_week(uid, place, n, days, gems))
    return data


async def tg_ref_week(uid, place, n, days, gems):
    try:
        import tgbot
        await tgbot.ref_week_won(BOT, uid, place, n, days, gems)
    except Exception as e:
        log.warning("do'st chaqirish g'olibi xabari: %s", e)


async def cron_tick(ts=None):
    """Soat bo'yicha ishlar (har CRON_TICK soniyada): hafta almashishi; haftalik yakunni guruhlarga yozish (dushanba WEEK_POST_AT dan,
    tunda emas); kunlik viktorina (QUIZ_AT da, kuniga bir marta). Qaytaradi: bajarilgan ishlar ro'yxati (test uchun)."""
    done = []
    if week_roll():
        done.append("roll")
    try:
        if school_renew(ts):
            done.append("mk")
    except Exception:
        log.exception("mektep rejimi: oylik Prime")
    if not BOT:
        return done
    import tgbot
    lt = time.gmtime((ts if ts is not None else time.time()) + 5 * 3600)       # Toshkent vaqti
    mins, day = lt.tm_hour * 60 + lt.tm_min, time.strftime("%Y-%m-%d", lt)
    pend, at = db.setting("week_post"), _hm(WEEK_POST_AT)
    if pend and at is not None and not night_hour() and (lt.tm_wday > 0 or mins >= at):
        db.set_setting("week_post", "")                     # avval belgilanadi: xato bo'lsa ham takror yozilmaydi
        try:
            data = json.loads(db.setting("weekly:" + pend) or "{}")
            if data:
                n = await tgbot.weekly_post(BOT, data)
                log.info("haftalik yakun %s: %s guruhga yozildi", pend, n)
                done.append("week")
        except Exception:
            log.exception("haftalik yakun")
    if BIO_AUTO and not BIO_BUSY:
        BIO_BUSY.append(1)
        try:
            if await bio_tick(day, mins):
                done.append("bio")
        except Exception:
            log.exception("bio tekshiruvi")
        try:
            if await story_tick(mins):
                done.append("story")
        except Exception:
            log.exception("story xabari")
        finally:
            BIO_BUSY.clear()
    at = _hm(QUIZ_AT)
    if at is not None and at <= mins < at + QUIZ_WINDOW and db.setting("quiz_day") != day:
        db.set_setting("quiz_day", day)
        try:
            n = await tgbot.quiz_daily(BOT)
            log.info("kunlik viktorina: %s guruhga yuborildi", n)
            done.append("quiz")
        except Exception:
            log.exception("kunlik viktorina")
    return done


def tasks_view(uid):
    v = meta.tasks_view(uid)
    try:
        link = ref_tpl(uid)
    except Exception:                                       # bot hali ulanmagan (yoki sinovdagi soxta bot)
        link = ""
    v["bio"]["texts"] = meta.bio_texts(link)
    return v


def bot_name():
    return getattr(BOT, "username", None) or E("BOT_NAME", "Mafiakkbot")


async def bio_of(uid):
    """Odamning Telegram bio'si ('' — bo'sh yoki maxfiylik sozlamasi bilan yashirilgan); None — Telegram javob bermadi."""
    if not BOT:
        return None
    try:
        return (await asyncio.wait_for(BOT.get_chat(uid), 8)).bio or ""
    except Exception as e:
        if type(e).__name__ in ("BadRequest", "Forbidden"):  # chat yo'q (botga yozmagan) / bloklagan: bio ko'rinmaydi — bo'sh deb sanaladi,
            return ""                                       # aks holda har tikda qayta so'ralardi (30.11.2026: 44 kishi, ~95 so'rov/daqiqa)
        log.info("bio o'qilmadi (%s): %s", uid, type(e).__name__)
        return None


def tash_mins(ts=None):
    """Toshkent vaqti: (kun 'YYYY-MM-DD', kun boshidan daqiqa)."""
    lt = time.gmtime((ts if ts is not None else time.time()) + 5 * 3600)
    return time.strftime("%Y-%m-%d", lt), lt.tm_hour * 60 + lt.tm_min


async def bio_check(c):
    """Topshiriq oynasidagi «Tekshirish»: o'zi sovg'a bermaydi — havola topilsa kuzatish yoqiladi (bot kuniga meta.BIO_CHECKS marta
    tasodifiy vaqtda tekshiradi) va bugungi holat aytiladi."""
    if not meta.tasks_ok(c.uid):
        return c.send({"t": "toast", "key": "tk_locked", "p": {"n": meta.TASK_MIN_GAMES}, "ok": False})
    bio = await bio_of(c.uid)
    if bio is None:
        return c.send({"t": "toast", "key": "tk_bio_err", "ok": False})
    day, mins = tash_mins()
    r = meta.bio_enroll(c.uid, meta.bio_has(bio, c.uid, bot_name()), mins, day)
    p = {"n": meta.BIO_GEMS, "c": meta.BIO_CHECKS, "k": r.get("k", 0), "d": r.get("streak", 0)}
    if not r["ok"]:
        key = "tk_bio_no"
    elif r["new"]:
        STATS["task_bio"] += 1
        key = "tk_bio_late" if r["late"] else "tk_bio_on"
    else:
        key = "tk_bio_done" if r["paid"] else "tk_bio_lost" if r["late"] else "tk_bio_wait"
    c.send({"t": "toast", "key": key, "p": p, "ok": r["ok"]})
    c.send(profile(c.uid))


async def prime_lead(uid, name, plan):
    """O'yinchi «Prime olish» tugmasini bosdi — bot egasiga xabar: kim, qaysi muddat, narx va berish buyrug'i."""
    if not (BOT and ADMIN_ID):
        return
    import tgbot, html as H
    days = {"w": 7, "m": 30, "y": 365}[plan]
    u = db.get_user(uid) or {}
    who = H.escape(name or str(uid)) + (f" (@{H.escape(u['username'])})" if u.get("username") else "")
    try:
        await tgbot.send(BOT, ADMIN_ID, f"🛎 <b>Prime soraw</b>\n{who}, ID <code>{uid}</code>\n{days} kún — {meta.prime_som()[plan]:,} sum\n\n"
                                       f"Tólegennen keyin: <code>/prime {uid} {days} sat</code>".replace(",", " "))
    except Exception as e:
        log.warning("Prime so'rovi egasiga bormadi: %s", type(e).__name__)


async def bio_tick(day, mins):
    """Tasodifiy bio tekshiruvlari (har CRON_TICK da): vaqti kelganlarning bio'si o'qiladi; kunning hamma tekshiruvida havola bo'lsa —
    sovg'a va xabar, topilmasa — «o'chirib tashlagansiz» xabari (kuniga bir marta). Qaytaradi: tekshirilganlar soni."""
    import tgbot
    bot, n = bot_name(), 0
    for uid in db.bio_watch():
        if not meta.bio_due(uid, day, mins):
            continue
        bio = await bio_of(uid)
        if bio is None:
            continue                                        # Telegram javob bermadi — keyingi safar yana
        n += 1
        r = meta.bio_mark(uid, meta.bio_has(bio, uid, bot), day)
        if r["ev"] == "ok":
            continue
        STATS["bio_" + r["ev"]] += 1
        log.info("bio %s: %s %s", uid, r["ev"], {k: v for k, v in r.items() if k != "ev"})
        try:
            await tgbot.bio_note(BOT, uid, r)
        except Exception as e:
            log.warning("bio xabari %s: %s", uid, type(e).__name__)
        for o in online.get(uid, ()):
            o.send(profile(uid))
    scanned = 0                                             # havolani o'zi qo'yganlar (tugma yo'q): topshiriqlari ochiq, hali kuzatilmayotganlar
    for uid, p in db.bio_cands(meta.TASK_MIN_GAMES):
        if scanned >= BIO_SCAN_MAX:
            break
        if not meta.bio_scan_due(p, uid, day, mins):
            continue
        bio = await bio_of(uid)
        if bio is None:
            continue
        scanned += 1
        r = meta.bio_scan(uid, meta.bio_has(bio, uid, bot), day, mins)
        if not r:
            continue
        STATS["task_bio"] += 1
        log.info("bio %s: havola topildi%s", uid, " (sovg'a ertadan)" if r["late"] else "")
        try:
            await tgbot.bio_note(BOT, uid, r)
        except Exception as e:
            log.warning("bio xabari %s: %s", uid, type(e).__name__)
        for o in online.get(uid, ()):
            o.send(profile(uid))
    return n + scanned


async def story_tick(mins, ts=None):
    """Story qo'yganiga meta.STORY_LIFE o'tdi (Telegram uni o'chirdi) va yangisi qo'yilmagan — bir marta xabar: sovg'a to'xtadi, yangisini
    qo'ysa yana olmos. Faqat kunduzi (STORY_NOTE soatlari). Qaytaradi: yuborilganlar soni."""
    import tgbot
    try:
        a, b = (int(x) * 60 for x in STORY_NOTE.split("-"))
    except ValueError:
        a, b = 9 * 60, 22 * 60
    if not (a <= mins < b):
        return 0
    ts, n = int(ts or time.time()), 0
    for uid in db.story_gone(ts - meta.STORY_LIFE)[:BIO_SCAN_MAX]:
        db.promo_set(uid, story_nt=ts)
        try:
            await tgbot.story_note(BOT, uid)
            n += 1
        except Exception as e:
            log.warning("story xabari %s: %s", uid, type(e).__name__)
    if n:
        STATS["story_note"] += n
        log.info("story o'chdi xabari: %s kishiga", n)
    return n


async def story_up(request):
    """Story uchun shaxsiy rasm (ilova chizadi, JPEG): saqlanadi, manzili va bugungi mukofot qaytadi. Kirish — initData imzosi."""
    dev = request.headers.get("X-Dev-Uid", "") if DEV else ""             # sinov serverida — imzosiz (?dev=<id> bilan kirgan mijoz)
    user = {"id": int(dev)} if dev.isdigit() else check_init_data(request.headers.get("X-Init-Data", ""))
    uid = int((user or {}).get("id") or 0)
    if not uid:
        return web.json_response({"ok": False}, status=403)
    if (request.content_length or 0) > STORY_MAX:
        return web.json_response({"ok": False}, status=413)
    data = await request.read()                            # butun tana (content.read(n) faqat birinchi bo'lakni berishi mumkin)
    if len(data) > STORY_MAX or len(data) < 2000 or data[:3] != b"\xff\xd8\xff":
        return web.json_response({"ok": False}, status=400)
    os.makedirs(STORY_DIR, exist_ok=True)
    for f in os.listdir(STORY_DIR):                       # odamning eski rasmi kerak emas
        if f.startswith(f"{uid}-"):
            try:
                os.remove(os.path.join(STORY_DIR, f))
            except OSError:
                pass
    name = f"{uid}-{secrets.token_hex(4)}.jpg"
    with open(os.path.join(STORY_DIR, name + ".tmp"), "wb") as fh:
        fh.write(data)
    os.replace(os.path.join(STORY_DIR, name + ".tmp"), os.path.join(STORY_DIR, name))
    n = meta.story_claim(uid)
    STATS["story"] += 1
    if n:
        STATS["task_story"] += 1
        for o in online.get(uid, ()):
            o.send(profile(uid))
    return web.json_response({"ok": True, "url": "story/" + name, "gems": n})


async def cron_loop():
    while True:
        await asyncio.sleep(CRON_TICK)
        try:
            await cron_tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("soat bo'yicha ishlar")


def coins_event(uid, n, key):
    """Botdagi hodisa uchun tanga berildi (viktorina): ochiq ilovada hisob yangilanadi va xabar chiqadi."""
    for o in online.get(uid, ()):
        o.send(profile(uid))
        o.send({"t": "toast", "key": key, "p": {"n": n}, "ok": True})


async def tags_after(uids):
    try:
        import tgbot
        await tgbot.tags_sync(BOT, uids)
    except Exception as e:
        log.warning("teglar: %s", e)


async def notify_group(room: Room, w):
    """O'yin natijasini guruhga yozadi (botning shu guruhdagi avvalgi xabari o'rniga — guruh xabarga to'lib ketmasin)."""
    try:
        import html as H
        chats = feed_chats(room)
        lang = db.get_lang(chats[0], DEFAULT_LANG)
        lang = lang if lang in LANGS else DEFAULT_LANG
        t = TG[lang][{"civ": "win_civ", "mafia": "win_mafia", "maniac": "win_maniac", "jester": "win_jester", "draw": "draw"}[w]]
        rows = [f"{i}. {'✦ ' if p.pro else ''}{H.escape(p.name)} — {ICONS[p.role]} {RTXT[lang][p.role][0]}{'' if p.alive else ' ☠️'}"
                for i, p in enumerate(room.players.values(), 1)]
        import tgbot
        for chat in chats:
            await tgbot.group_note(BOT, chat, t + "\n\n" + TG[lang]["all_roles"] + "\n" + "\n".join(rows),
                                   code=room.code if room.public else None)
            await asyncio.sleep(0.05)
    except Exception as e:
        log.warning("notify_group: %s", e)


# ---------------------------------------------------------------- botlar aqli: gumon, kelishib ovoz berish, chatga yozish
BOT_PH = {"hi": 3, "death": 3, "calm": 2, "sus": 4, "quiet": 2, "agree": 2, "counter": 2, "idle": 2, "vote": 2, "follow": 2,
          "def": 4, "lw": 3, "deny": 3, "reply": 2, "ask": 2, "m": 2}       # guruh -> nechta variant (bc_<guruh><n>)
ACCUSE_WORDS = ("mafi", "мафи", "shubha", "gumon", "guman", "gúman", "qotil")
DENY_WORDS = ("emas", "emes", "yo'q", "joq", "эмас", "емес")


FOLD = str.maketrans("áǵıńóúÁǴÍŃÓÚ", "aginouAGINOU")


def fold(text):
    """Qidirish uchun: kichik harf, belgisiz (gúlnara → gulnara) — odamlar chatda ko'pincha belgisiz yozadi."""
    return text.lower().translate(FOLD).replace("ʼ", "").replace("'", "")


def bare(name):
    """Ismning chatda qidiriladigan qismi: «🤖 Gúlnara» → «gulnara», «Ali Valiyev» → «ali»."""
    w = name.replace("🤖", "").strip().split()
    return fold(w[0]) if w and len(w[0]) >= 3 else ""


def first_name(name):
    w = name.replace("🤖", "").strip().split()
    return w[0] if w else name


def bot_score(room: Room, b: P, x: P):
    """Bot b nazarida x qanchalik shubhali (ochiq voqealar + o'zi bilgani + ozgina tasodif)."""
    s = room.sus[x.uid] + random.random()
    if b.role in EVIL:
        if x.role in EVIL:
            return -100.0                                  # sherigiga qarshi chiqmaydi
        if room.claim and room.claim[0] == x.uid:
            s += 2.0                                       # o'zini oshkor qilgan komissar — birinchi nishon
    elif b.role == COM:
        s += 10 if x.uid in room.com_found else -10 if x.uid in room.com_clear else 0
    return s


def bot_suspect(room: Room, b: P, floor=0.9):
    c = [(bot_score(room, b, x), x) for x in room.alive() if x.uid != b.uid]
    s, x = max(c, key=lambda z: z[0]) if c else (0, None)
    return x if x and s >= floor else None


def bots_plan(room: Room, lines, tick):
    """lines: [(kechikish, bot, guruh, parametrlar)] — bosqich o'zgarsa aytilmay qoladi."""
    for delay, b, grp, params in lines:
        asyncio.create_task(room._bot(b, lambda r, x, g=grp, p=params: r.bot_say(x, g, **p), tick, delay))


def bots_day(room: Room, died):
    """Kun boshida botlar gaplari: oxirgi so'z, komissarning fosh qilishi, voqealarga munosabat, taxminlar."""
    tick, lines = room.tick + 1, []
    bots = [p for p in room.alive() if p.bot]
    for b in [room.players[u] for u in died if room.players[u].bot]:        # tunda o'lgan bot — oxirgi so'z
        t = bot_suspect(room, b)
        lines.append((random.uniform(1.0, 3.2), b, "lw" if t else random.choice(("lw1", "lw3")), {"t": t.name} if t else {}))
    com = next((b for b in bots if b.role == COM), None)
    found = [x for x in room.alive() if com and x.uid in room.com_found]
    if found:                                              # komissar-bot mafiani topgan: o'zini oshkor qilib aytadi
        t, again = found[0], room.claim == (com.uid, found[0].uid)

        def claim(r, x, t=t, again=again):
            if r.bot_say(x, "claim2" if again else "claim", t=t.name) and not again:
                r.claim = (x.uid, t.uid)
                r.sus[t.uid] += 3
        asyncio.create_task(room._bot(com, claim, tick, random.uniform(2.5, 5.0)))
    rest = [b for b in bots if not (found and b is com)]
    random.shuffle(rest)
    at = random.uniform(6.0, 9.0) if found else random.uniform(3.0, 6.0)
    hung = room.players.get(room.hanged) if room.hanged else None
    named = set()                                          # shu kuni botlar tilga olganlar: ikkinchisi «men ham shunday o'ylayman» deydi
    for i, b in enumerate(rest[:3]):
        ct = room.players.get(room.claim[1]) if room.claim else None
        cl = room.players.get(room.claim[0]) if room.claim else None
        t = bot_suspect(room, b)
        quiet = [x for x in room.alive() if x.uid in room.quiet and x.uid != b.uid]
        if (found or (ct and ct.alive)) and i < 2:         # komissar aytgan odam: tinchlar qo'llaydi, mafia inkor qiladi
            ct, cl = (found[0], com) if found else (ct, cl)
            if b.role in EVIL and ct.role in EVIL and cl and cl.alive:
                line = ("counter", {"t": cl.name})
            elif b.uid != ct.uid:
                line = ("agree", {"t": ct.name})
            else:
                line = ("def", {})
        elif i == 0 and died:
            line = ("death", {"p": room.players[died[0]].name})
        elif i == 0 and hung and hung.role != JESTER:
            line = ("hang_bad" if hung.role in EVIL or hung.role == MANIAC else "hang_good", {"p": hung.name})
        elif i == 0:                                       # hech kim o'lmagan tun: «doktorga rahmat» — faqat u haqiqatan qutqargan bo'lsa
            line = ("calm1" if room.saved else "calm2", {})
        elif t and random.random() < 0.75:
            line = ("follow" if t.uid in named else "sus", {"t": t.name})
            named.add(t.uid)
        elif quiet:
            line = ("quiet", {"t": random.choice(quiet).name})
        else:
            line = ("idle", {})
        lines.append((at, b, line[0], line[1]))
        at += random.uniform(3.5, 7.0)
    if bots:                                               # muhokama cho'zilsa — yana bir turtki
        lines.append((at + random.uniform(20.0, 32.0), random.choice(bots), "late", {}))
    bots_plan(room, lines, tick)
    room.hanged = None


def bots_follow(room: Room, voter: P, x: P):
    """Odam ovoz berdi: botlarning bir qismi o'ylab ko'rib, unga qo'shiladi (bilgani teskari bo'lsa — qo'shilmaydi)."""
    ct = room.players.get(room.claim[1]) if room.claim else None
    for b in [q for q in room.voters() if q.bot and q.uid != x.uid and room.votes.get(q.uid) != x.uid]:
        if (b.role in EVIL and x.role in EVIL) or (b.role == COM and (x.uid in room.com_clear or room.com_found)):
            continue
        pr = 0.3 + 0.12 * min(room.sus[x.uid], 3) - 0.1 * min(max(room.sus[voter.uid], 0), 3)
        if b.role in EVIL:
            pr += 0.2                                      # begunoh osilgani mafiaga foydali
        elif ct and ct.alive and ct.uid != x.uid:
            pr -= 0.25                                     # komissar boshqa odamni aytgan
        if random.random() < pr:
            asyncio.create_task(room._bot(b, lambda r, q, x=x: bot_switch(r, q, x), room.tick, random.uniform(0.7, 2.6)))


def bot_switch(room: Room, b: P, x: P):
    if room.phase == "vote" and b.alive and x.alive and room.votes.get(b.uid) != x.uid:
        do_vote(room, b, x.uid)
        if room.bot_n < 4 and random.random() < 0.45:
            room.bot_say(b, "follow", t=x.name)


def bots_hear(room: Room, p: P, text):
    """Odam umumiy chatga yozdi: ayblovni botlar hisobga oladi; ismi tilga olingan bot javob beradi."""
    low = fold(text)
    acc = any(w in low for w in ACCUSE_WORDS) and not any(w in low for w in DENY_WORDS)
    named = [x for x in room.alive() if x.uid != p.uid and bare(x.name) and bare(x.name) in low]
    if acc and room.phase in ("day", "vote"):
        for x in named:
            k = (p.uid, x.uid, room.day)
            if k not in room.heard:
                room.heard.add(k)
                room.sus[x.uid] += 1.0 if ("komissar" in low or "комиссар" in low) else 0.5
    if now() - room.bot_t < 3 or room.bot_n >= 8:
        return
    who = first_name(p.name)
    mine = [x for x in named if x.bot and now() - room.replied.get(x.uid, 0) > 12]    # bitta bot ketma-ket bir xil javob qaytarmasin
    if mine:
        b, grp, params = random.choice(mine), "deny" if acc else "reply", {"p": who}
        if acc and b.role in EVIL and ("komissar" in low or "комиссар" in low):          # «men komissarman, u mafiya» — mafiya-bot inkor etmay,
            grp, params = "counter", {"t": who}                                          # da'vogarning o'zini ayblaydi
            room.sus[p.uid] += 0.4
        room.replied[b.uid] = now()
    elif acc and named and random.random() < 0.6:
        others = [b for b in room.alive() if b.bot and b not in named]
        if not others:
            return
        b, grp, params = random.choice(others), "ask", {"p": who, "t": named[0].name}
    else:
        return
    room.bot_t = now()
    bots_plan(room, [(random.uniform(1.2, 2.6), b, grp, params)], room.tick)


def bots_learn(room: Room, acc: P):
    """Osilgan odamning roli ochildi: unga ovoz berganlar haqida xulosa."""
    good = acc.role in GOOD
    for u, t in room.last_votes.items():
        if t == acc.uid and u in room.players and acc.role != JESTER:
            room.sus[u] += 0.6 if good else -0.8
    room.hanged = acc.uid


# ---------------------------------------------------------------- o'yinchi harakatlari
def do_act(room: Room, p: P, tid: int, mode=None):
    if room.phase == "night":
        if p.uid not in room.pending:
            return
        a = ACTION[p.role]
        if tid and tid not in {x.uid for x in room.targets_for(p, a)}:
            return
        p.acted = True                                     # faqat qabul qilingan harakat «qatnashdi» deb hisoblanadi
        room.pending.discard(p.uid)
        if tid:
            room.acts[p.uid] = tid
            if a == "kill":
                room.say("dm_pick", vis="mafia", p=room.tag(p), t=room.tag(room.players[tid]))
            if a == "check" and mode == "shoot":           # komissar tekshirish o'rniga otadi
                room.com_shoot, a = True, "cshoot"
            if a in ("kill", "mkill", "cshoot"):           # nishon tanlandi — boshlovchi jumlasi tunda tayyorlab qo'yiladi
                room.tts_want("d", room.players[tid])
            if a == "kill" and not p.bot:                  # odam-mafia tanladi: bot sheriklari unga qo'shiladi
                said = False
                for q in room.alive(KILLERS):
                    if q.bot and room.acts.get(q.uid) != tid:
                        room.acts[q.uid] = tid
                        room.pending.discard(q.uid)
                        said = said or room.bot_say(q, "m_ok", ch="mafia", t=room.players[tid].name)
            if "ev_fl_" + a in APP["uz"] and a not in room.flavored:
                room.flavored.add(a)
                room.say("ev_fl_" + a)
        if not room.pending:
            room.event.set()
        room.sync()
    elif room.phase == "hunter" and room.hunter == p.uid and not room.hunter_shot:
        t = room.players.get(tid)
        if t and t.alive and tid != p.uid:
            p.acted = True
            room.hunter_shot = tid
            room.tts_want("d", t, 1)
            room.event.set()


def do_vote(room: Room, p: P, tid: int):
    if room.phase != "vote" or not p.alive or p.uid in (room.no_vote, room.frozen):
        return
    t = room.players.get(tid)
    if tid and (not t or not t.alive or tid == p.uid):
        return
    p.acted = True
    if p.uid in room.votes and room.votes[p.uid] == tid:
        return                                              # tanlov o'zgarmadi
    room.votes[p.uid] = tid                                 # qayta bossa — gumondor o'zgaradi
    vt = getattr(room, "vote_t", None)
    if vt is None:
        vt = room.vote_t = {}
    vt[p.uid] = now()
    if tid and not p.bot:
        try:
            bots_follow(room, p, t)
        except Exception:
            log.exception("bots_follow")
    top, _ = plural_top(room.tally())
    if len(top) == 1 and top[0] in room.players:           # hozirgi yetakchi — «ayıplanbaqta» jumlasi oldindan tayyorlanadi
        room.tts_want("a", room.players[top[0]], 3)
    if all(x.uid in room.votes for x in room.voters() if x.on):
        room.event.set()
    room.sync()


def do_ready(room: Room, p: P):
    if room.phase != "day" or not p.alive or p.ready:
        return
    p.ready = p.acted = True
    humans = room.humans()
    need = len(humans) - 1 if len(humans) >= 4 else len(humans)     # bitta odam kutib qolsa ham o'tiladi (4 va undan ko'p bo'lsa)
    if sum(x.ready for x in humans) >= need:
        room.finish_at(room.t0 + T_DAY_MIN)                # ko'pchilik tayyor — lekin muhokama kamida T_DAY_MIN davom etadi
    room.sync()


def do_verdict(room: Room, p: P, yes: bool):
    if room.phase != "verdict" or room.sealed or not p.alive or p.uid in (room.accused, room.no_vote, room.frozen):
        return
    room.verdict[p.uid] = bool(yes)
    p.acted = True
    if all(x.uid in room.verdict for x in room.verdict_voters() if x.on):
        room.event.set()
    room.sync()


def add_bot(room: Room, uid=None, name=None):
    """Stolga bot. uid/name — turnir sinovining doimiy boti (uid < 0, ismi «🤖 …»): har raundda bir xil odam bo'lib qaytadi."""
    global _bot_seq
    if len(room.players) >= MAX_PLAYERS:
        return
    _bot_seq += 1
    if uid is None:
        uid = -_bot_seq
        used = {p.name for p in room.players.values()}
        name = next((n for n in random.sample(BOT_NAMES, len(BOT_NAMES)) if "🤖 " + n not in used), f"Bot{_bot_seq}")
    else:
        name = (name or "Bot").replace("🤖", "").strip()
    idx = BOT_NAMES.index(name) if name in BOT_NAMES else _bot_seq
    room.players[uid] = P(uid, "🤖 " + name, bot=True, look=cosmetics.random_look(abs(uid) * 7919, rich=True),
                          lvl=random.randint(1, 6), say=speech.say_name(name), voice=speech.bot_voice(fold(name), idx))
    room.tts_warm(room.players[uid])
    room.sync()


# ---------------------------------------------------------------- profil, do'kon
def texts_for(lang):
    return {"lang": lang, "T": APP[lang], "roles": RTXT[lang], "icons": ICONS, "langs": {k: v for k, v in LANG_NAMES.items() if k in LANGS},
            "items": {k: [ic, pr, *ITEM_TXT[lang][k]] for k, (ic, pr) in ITEMS.items()},
            "evil": sorted(EVIL), "solo": [MANIAC, JESTER], "repWhy": list(REPORT_WHY),
            "vc": voicecheck.ON and bool(voicecheck.ASR_URL)}


def profile(uid):
    g, w, s, roles = db.user_stats(uid)
    u = db.get_user(uid) or {"rating": meta.START_RATING, "xp": 0, "streak": 0, "chests": 0, "pro_until": 0, "wpts": 0, "week": None}
    lvl, cur, need = meta.lvl_info(u["xp"])
    return {"t": "profile", "coins": db.coins(uid), "items": db.items_of(uid),
            "owned": sorted(db.owned_cos(uid)), "wear": sorted(db.wearable_cos(uid)), "lvl": lvl, "xp": cur, "need": need,
            "rating": u["rating"], "league": meta.league(u["rating"]), "rank": db.rank_rating(uid),
            "wpts": u["wpts"] if u["week"] == meta.week_id() else 0, "week_left": meta.week_left(),
            "streak": u["streak"], "chests": u["chests"], "pro": max(0, int(u["pro_until"] - time.time())),
            "gems": db.gems(uid), "tier": meta.tier(u.get("donated")), "supporters": supporters_view(),
            "elo": elo_view(u), "prime_cd": max(0, int((u.get("cd_until") or 0) - time.time())), "tour": tour_brief(),
            "survey": meta.survey_for(uid), "quests": meta.quests_today(uid), "ach": meta.achievements(uid, u), "ach_all": meta.ACH_ALL,
            "bonus": db.bonus_ready(uid, datetime.date.today().isoformat()), "online": len(online) if sees_online(uid) else None,
            "nyg": season.on() and db.ny_gift_ready(uid, meta.today()), "aks": aks_view(), "picks": db.ny_picks(uid),
            "notify": bool(u.get("notify")), "can_notify": bool(BOT) or DEV, "ig": {"url": meta.INSTA_URL, "ok": u.get("ig_ok")},
            "say": {"name": (db.get_say(uid) or ("",))[0], "on": speech.enabled()},
            "district": district_view(u), "limit": limit_of(uid), "ref_week": meta.ref_week_view(uid), "tasks": tasks_view(uid),
            "stats": {"g": g, "w": w, "s": s, "roles": [[r, rg, rw or 0] for r, rg, rw in roles]}}


def elo_view(u, prime=None):
    """Elo ko'rinishi (faqat Prime o'yinchiga): {'n': Prime o'yinlari, 'cal': kalibrovka uzunligi, 'v': Elo yoki None (kalibrovkada),
    'peak', 'color'}; Prime bo'lmasa None."""
    if not u or not (meta.is_pro(u) if prime is None else prime):
        return None
    n, v = u.get("elo_n") or 0, u.get("elo") or elo.START
    show = n >= elo.CALIBRATION
    return {"n": n, "cal": elo.CALIBRATION, "v": v if show else None, "peak": (u.get("elo_peak") or v) if show else None,
            "color": elo.color(v) if show else ""}


def badge_rows(rows):
    """Ro'yxatdagi o'yinchilarga belgilar: {uid: (Prime'mi, daraja)}."""
    t = time.time()
    return {uid: (until > t, meta.tier(don)) for uid, (until, don) in db.badges_of(r[0] for r in rows).items()}


_sup = {"t": 0.0, "rows": []}


def supporters_view():
    """Bosh sahifadagi «Qo'llab-quvvatlovchilar» taxtasi: eng ko'p donat qilgan 5 kishi (summa ko'rsatilmaydi). 1 daqiqa keshlanadi."""
    if now() - _sup["t"] > 60 or not _sup["t"]:
        t = time.time()
        _sup["rows"] = [{"id": uid, "name": name or str(uid), "tier": meta.tier(don), "pro": until > t,
                         "look": cosmetics.sanitize(db.get_look(uid) or cosmetics.random_look(uid), db.wearable_cos(uid))}
                        for uid, name, don, until in db.supporters(5) if meta.tier(don) > 0]
        _sup["t"] = now()
    return _sup["rows"]


def player_view(uid, viewer):
    """Boshqa o'yinchining ochiq profili (tanga, olmos va buyumlar ko'rsatilmaydi)."""
    u = db.get_user(uid)
    if not u:
        return None
    g, w, s, roles = db.user_stats(uid)
    pro, tier = meta.badge(u)
    d = u.get("district") or 0
    return {"t": "pview", "id": uid, "name": u["name"] or str(uid), "lvl": meta.lvl_info(u["xp"])[0], "rating": u["rating"],
            "league": meta.league(u["rating"]), "pro": pro, "tier": tier, "district": regions.DISTRICTS.get(d, ""), "elo": elo_view(u),
            "medals": tour.medals_of(uid), "dmedals": tour.medals(d) if d in regions.DISTRICTS else [0, 0, 0],
            "look": cosmetics.sanitize(db.get_look(uid) or cosmetics.random_look(uid), db.wearable_cos(uid)),
            "stats": {"g": g, "w": w, "s": s, "roles": [[r, rg, rw or 0] for r, rg, rw in roles[:3]]},
            "ach": meta.achievements(uid, u), "last": [[ts, role, won, surv] for ts, role, won, surv, _ in db.last_games(uid, 5)],
            "friend": uid in db.friends_of(viewer), "on": uid in online}


def district_view(u):
    """O'yinchining rayoni: raqami, nomi, rasmiy guruh havolasi (bog'langan bo'lsa), o'zgartirishgacha qolgan soniya."""
    d = u.get("district") or 0
    g = db.district_group(d) if d in regions.DISTRICTS else None
    left = max(0, int((u.get("district_ts") or 0) + regions.CHANGE_GAP - time.time())) if d else 0
    return {"id": d, "name": regions.name(d, "") if d != regions.OTHER else "", "other": d == regions.OTHER,
            "invite": (g or {}).get("invite") or "", "group": (g or {}).get("title") or "", "left": left}


def month_span():
    """Shu oyning boshi va oxirigacha qolgan soniya (Toshkent vaqti)."""
    d = datetime.datetime.utcfromtimestamp(time.time() + tour.TZ)
    start = datetime.datetime(d.year, d.month, 1, tzinfo=datetime.timezone.utc)
    nxt = (start + datetime.timedelta(days=32)).replace(day=1)
    return int(start.timestamp()) - tour.TZ, max(0, int(nxt.timestamp()) - tour.TZ - int(time.time()))


def district_board(uid):
    """Rayonlar reytingi (shu oy): har rayonning faol o'yinchilari, o'yinlari va g'alabalari — g'alabalar bo'yicha. Hamma 17 rayon ko'rinadi."""
    since, left = month_span()
    rank, cnt, md = db.district_rank(since), db.district_counts(), tour.medals()
    rows = [{"d": d, "name": n, "players": rank.get(d, (0, 0, 0))[0], "games": rank.get(d, (0, 0, 0))[1], "wins": rank.get(d, (0, 0, 0))[2],
             "members": cnt.get(d, 0), "medals": md.get(d, [0, 0, 0])} for d, n in regions.DISTRICTS.items()]
    rows.sort(key=lambda r: (-r["wins"], -r["players"], -r["games"], -r["members"], r["d"]))
    u = db.get_user(uid) or {}
    return {"t": "top", "kind": "dist", "rows": rows, "mine": u.get("district") or 0, "left": left, "week_left": meta.week_left()}


def district_page(d):
    """Bitta rayon sahifasi: a'zolar, medallar, shu oyning eng yaxshi o'yinchilari, rasmiy guruh havolasi."""
    if d not in regions.DISTRICTS:
        return None
    since, _ = month_span()
    top = db.district_top(d, since)
    looks, bd = db.looks_of(r[0] for r in top), badge_rows(top)
    g = db.district_group(d)
    return {"t": "dview", "d": d, "name": regions.DISTRICTS[d], "members": db.district_counts().get(d, 0), "medals": tour.medals(d),
            "invite": (g or {}).get("invite") or "", "stat": list(db.district_rank(since).get(d, (0, 0, 0))),
            "rows": [{"id": r[0], "name": r[1] or str(r[0]), "wins": r[2], "games": r[3], "pro": bd.get(r[0], (False, 0))[0], "tier": bd.get(r[0], (False, 0))[1],
                      "look": cosmetics.sanitize(looks.get(r[0]) or cosmetics.random_look(r[0]), db.wearable_cos(r[0]))} for r in top]}


def board(kind, uid):
    """Reyting jadvali: 'all' (umumiy), 'week' (shu hafta), 'friends' (do'stlar), 'prime' (Elo — kalibrovkadan o'tgan Prime o'yinchilar),
    'dist' (rayonlar — district_board)."""
    if kind == "dist":
        return district_board(uid)
    if kind == "prime":
        rows = db.top_elo(elo.CALIBRATION)
    elif kind == "week":
        rows = db.top_week(meta.week_id())
    elif kind == "friends":
        rows = sorted(db.users_by_ids(db.friends_of(uid) + [uid]), key=lambda r: -r[2])
    else:
        rows = db.top_rating()
    looks, bd = db.looks_of(r[0] for r in rows), badge_rows(rows)
    return {"t": "top", "kind": kind, "week_left": meta.week_left(),
            "rows": [{"id": r[0], "name": r[1], "rating": r[2], "lvl": meta.lvl_info(r[3])[0], "wpts": r[4],
                      "pro": bd.get(r[0], (False, 0))[0], "tier": bd.get(r[0], (False, 0))[1],
                      "elo": r[5] if len(r) > 5 else None, "color": elo.color(r[5]) if len(r) > 5 else "",
                      "look": cosmetics.sanitize(looks.get(r[0]) or cosmetics.random_look(r[0]), db.wearable_cos(r[0]))} for r in rows]}


def friends_view(uid):
    ids = db.friends_of(uid) + db.friend_requests(uid)
    bd = badge_rows([(i,) for i in ids])

    def row(r):
        fid = r[0]
        room = next((c.room for c in online.get(fid, ()) if c.room), None)
        return {"id": fid, "name": r[1], "rating": r[2], "lvl": meta.lvl_info(r[3])[0], "on": fid in online,
                "pro": bd.get(fid, (False, 0))[0], "tier": bd.get(fid, (False, 0))[1],
                "busy": bool(room and room.phase not in ("lobby", "over")),
                "look": cosmetics.sanitize(db.get_look(fid) or cosmetics.random_look(fid), db.wearable_cos(fid))}
    fr = sorted((row(r) for r in db.users_by_ids(db.friends_of(uid))), key=lambda x: (not x["on"], x["name"]))
    return {"t": "friends", "list": fr, "req": [row(r) for r in db.users_by_ids(db.friend_requests(uid))]}


# ---------------------------------------------------------------- WebSocket
def check_init_data(init_data: str):
    """Telegram WebApp initData imzosini tekshiradi; foydalanuvchi dict yoki None."""
    try:
        pairs = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        h = pairs.pop("hash", "")
        dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        if not TOKEN or not hmac.compare_digest(hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest(), h):
            return None
        if time.time() - int(pairs.get("auth_date", 0)) > 3 * 86400:
            return None
        return json.loads(pairs["user"])
    except Exception:
        return None


def invite_tpl():
    """Stolga chaqirish havolasi qolipi ({code} o'rniga stol kodi qo'yiladi)."""
    if BOT:
        import tgbot
        return f"https://t.me/{BOT.username}?" + ("startapp={code}" if tgbot.CFG.get("main_app") else "start=r_{code}")
    return (APP_URL + "/?room={code}") if APP_URL else ""


def ref_tpl(uid):
    """Do'stni chaqirish havolasi (kelgan do'st o'ynasa — ikkalasiga PRO)."""
    if BOT:
        import tgbot
        return f"https://t.me/{BOT.username}?" + (f"startapp=ref{uid}" if tgbot.CFG.get("main_app") else f"start=ref{uid}")
    return ""


async def share_card(c: "Conn", kind, rich):
    """Chaqiruvni tayyorlaydi: stolda bo'lsa — shu stolga havola, bo'lmasa — do'st taklifi havolasi. Mijoz yangi Telegram'da
    bo'lsa (rich) — bot orqali rasmli karta saqlanadi va uning id'si beriladi; har holda oddiy havola va matn ham qaytadi."""
    room = c.room
    table = kind == "table" and room is not None
    kind = "table" if table else (kind if kind in ("win", "play") else "ref")
    url = invite_tpl().replace("{code}", room.code) if table else ref_tpl(c.uid)
    text = APP[c.lang][{"table": "invite_text", "win": "share_win", "play": "share_play"}.get(kind, "ref_text")]
    mid = None
    if rich and BOT and url:
        try:
            import tgbot
            n = sum(1 for p in room.players.values() if not p.left) if table else 0
            mid = await asyncio.wait_for(tgbot.prepared(BOT, c.uid, c.lang, kind, url, first_name(c.name), n), 5)
        except Exception as e:
            log.warning("ulashish kartasi: %r", e)
    STATS["share"] += 1
    c.send({"t": "share", "id": mid, "kind": kind, "url": url, "text": text})


def say_for(uid, name):
    """Boshlovchi aytadigan ism: o'yinchi o'zi tuzatgani yoki shu ko'rinadigan ismdan avval olingani; bo'lmasa qoida bo'yicha
    olinadi va (AI ulangan bo'lsa) fonda AI tekshiradi."""
    r = db.get_say(uid)
    if r and (r[2] == "user" or r[1] == name):
        if r[2] == "rule" and speech.ai_ready() and uid not in _ai_tried:
            asyncio.ensure_future(ai_fix(uid, name))
        return r[0]
    s = speech.say_name(name)
    db.set_say(uid, s, name, "rule")
    if speech.ai_ready():
        asyncio.ensure_future(ai_fix(uid, name))
    return s


_ai_tried = set()


async def ai_fix(uid, name):
    """AI ko'rinadigan ismda haqiqiy ism borligini tekshiradi va uning to'g'ri o'qilishini beradi."""
    _ai_tried.add(uid)
    try:
        s = await speech.ai_name(name)
    except Exception:
        log.exception("ism AI")
        return
    r = db.get_say(uid)
    if s is None or (r and (r[2] == "user" or r[1] != name)):
        return
    db.set_say(uid, s, name, "ai")
    apply_say(uid, s)


def apply_say(uid, s):
    """Yangi aytiladigan ismni ulanishlarga va (stol hali yig'ilayotgan bo'lsa) o'rindiqqa qo'yadi."""
    for c in list(online.get(uid, ())):
        c.say = s
        c.send(profile(uid))
        p = c.room.players.get(uid) if c.room else None
        if p and c.room.phase == "lobby" and p.say != s:
            p.say = s
            c.room.tts_warm(p)


async def set_say_name(c: "Conn", raw):
    """O'yinchi aytiladigan ismini o'zi tuzatadi (bo'sh — ismim aytilmasin). Bitta so'z, ismga o'xshashi shart. AI ulangan
    bo'lsa u tasdiqlaydi; ulanmagan bo'lsa faqat Telegram'dagi ismiga o'xshash yozilish o'tadi — begona so'z aytdirilmasin."""
    words = speech.name_words(raw)
    if not words:
        db.set_say(c.uid, "", c.name, "user")
        apply_say(c.uid, "")
        return c.send({"t": "toast", "key": "sn_off"})
    cand = speech.to_cyr(words[0]) if len(words) == 1 else ""
    s = None
    if cand:
        a = await speech.ai_name(words[0]) if speech.ai_ready() else None
        if a:
            s = a
        elif a is None and speech.from_raw(c.name, cand):
            s = cand.capitalize()
    if not s:
        return c.send({"t": "toast", "key": "sn_bad"})
    db.set_say(c.uid, s, c.name, "user")
    apply_say(c.uid, s)
    c.send({"t": "toast", "key": "sn_ok", "p": {"n": s}})


def private_ok():
    """Do'stlar bilan yopiq stol ochish mumkinmi (yagona stol rejimida alohida yoqiladi)."""
    return PRIVATE_TABLES or not ONE_TABLE


# ---------------------------------------------------------------- kunlik o'yin vaqti cheklovi (bot egasi alohida o'yinchiga qo'yadi)
# Cheklangan o'yinchining stolda (o'tirib yoki tomosha qilib) o'tkazgan vaqti kun bo'yicha yig'iladi (kun — Toshkent vaqti bilan). Vaqti tugasa
# stolga o'tira olmaydi va stoldan turg'aziladi; faqat ketayotgan o'yinida tirik bo'lsa — shu o'yini tugaguncha qoladi (boshqalarning o'yini
# buzilmasin). Bosh sahifa, do'kon va profil ochiq qoladi. Cheklov bazada (limits): panel orqali yoki to'g'ridan-to'g'ri yozilsa ham ishlaydi.
def limit_day():
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 5 * 3600))


def limits_load():
    new, mk, cfg = db.limits_all(), db.mk_active(), meta.mk_cfg()
    LIMITS.clear()
    LIMITS.update(new)
    SCHOOL.clear()
    SCHOOL.update(mk)
    MK.clear()
    MK.update(cfg)


def mk_now():
    """Mektep rejimi soati (testda almashtiriladi)."""
    return time.time()


def mk_block(ts=None):
    """Mektep rejimidagilar uchun hozir yopiqmi: None | 'lesson' | 'night' (hammaga bir xil jadval)."""
    return meta.mk_block(mk_now() if ts is None else ts, MK or None)


def limit_of(uid):
    """Cheklov holati: None — cheklov yo'q; aks holda kuniga necha daqiqa, bugun qancha o'ynagani va qolgani (soniya), sababi, tugaganmi.
    Mektep rejimidagi o'quvchida yana 'mk' (meta.mk_view): dars yoki kechki vaqt bo'lsa — over (o'ynay olmaydi); kunlik daqiqasi bo'lmasa mins=0."""
    lim, cls = LIMITS.get(uid), SCHOOL.get(uid)
    if not lim and not cls:
        return None
    st = {"mins": 0, "used": 0, "left": 0, "why": "", "over": False}
    if lim:
        used = int(db.play_used(uid, limit_day()))
        left = max(0, lim[0] * 60 - used)
        st = {"mins": lim[0], "used": used, "left": left, "why": lim[1], "over": left <= 0}
    if cls:
        st["mk"] = meta.mk_view(cls, mk_now(), MK or None)
        st["over"] = st["over"] or bool(st["mk"]["blk"])
    return st


def in_game(uid):
    """Ketayotgan o'yinda tirik ishtirokchi: kunlik vaqti tugasa ham shu o'yinini oxirigacha o'ynaydi."""
    for r in rooms.values():
        p = r.players.get(uid)
        if p and p.alive and not p.left and r.phase not in ("lobby", "over"):
            return True
    return False


def limit_done():
    """Bugungi vaqti tugagan cheklangan o'yinchilar (va dars yoki kechki vaqtda — mektep rejimidagilar): ularga botdan «stol yig'ilyapti»
    xabari yuborilmaydi."""
    return {u for u in LIMITS if limit_of(u)["over"]} | (set(SCHOOL) if SCHOOL and mk_block() else set())


def limit_msg(c, st, hello=False):
    m = {"t": "limit", "mins": st["mins"], "left": st["left"], "why": st["why"], "over": st["over"], "hello": hello}
    if "mk" in st:
        m["mk"] = st["mk"]
    c.send(m)


def limit_push(uid):
    """O'yinchining ochiq ilovasi cheklov holatini darhol bilsin (mektep rejimiga kirdi/chiqdi)."""
    st = limit_of(uid)
    for o in list(online.get(uid, ())):
        if st:
            limit_msg(o, st, hello=True)
        else:
            o.send({"t": "limit", "mins": 0})
        o.send(profile(uid))


def limit_stop(c: "Conn"):
    """Stolga o'tirishdan oldin: kunlik vaqti tugagan bo'lsa True — stolga o'tmaydi, mijozga tushuntirish oynasi ketadi."""
    st = limit_of(c.uid)
    if not st or not st["over"] or in_game(c.uid):
        return False
    limit_msg(c, st)
    STATS["limit_stop"] += 1
    return True


def limit_tick(uid, dt):
    """Cheklangan o'yinchi stolda bo'lsa — vaqtiga `dt` soniya qo'shiladi; vaqti tugasa stoldan turg'aziladi (o'yinda tirik bo'lmasa)."""
    cs = [c for c in online.get(uid, ()) if c.room is not None]
    if not cs or uid not in LIMITS:
        return
    cap, day = LIMITS[uid][0] * 60, limit_day()
    before = cap - db.play_used(uid, day)
    left = cap - db.play_add(uid, day, dt)
    if left > 0:
        if before > LIMIT_WARN >= left:
            for c in cs:
                c.send({"t": "toast", "key": "limit_soon", "p": {"n": LIMIT_WARN // 60}, "ok": False})
        return
    if in_game(uid):                                        # o'yini ketyapti — tugaguncha (yoki o'lguncha) qoladi
        if before > 0:
            for c in cs:
                c.send({"t": "toast", "key": "limit_last", "ok": False})
        return
    st = limit_of(uid)
    for c in cs:
        if c.room is not None:
            c.room.leave(c, True)
        c.send({"t": "state", "room": None})
        limit_msg(c, st)
    STATS["limit_out"] += 1


def school_tick(uid, ts=None):
    """Mektep rejimidagi o'quvchi stolda bo'lsa: dars yoki kechki vaqt kirdi — stoldan turg'aziladi (o'yinda tirik bo'lsa — o'yini
    tugaguncha qoladi, bir marta aytiladi); yopilishiga LIMIT_WARN qolganda — bir marta ogohlantirish."""
    cs = [c for c in online.get(uid, ()) if c.room is not None]
    if not cs or uid not in SCHOOL:
        return
    ts = mk_now() if ts is None else ts
    blk = mk_block(ts)
    if not blk:
        end = meta.mk_close_at(ts, MK or None)
        if end and end - ts <= LIMIT_WARN:
            key = f"soon:{int(end)}"
            if MK_TOLD.get(uid) != key:
                MK_TOLD[uid] = key
                for c in cs:
                    c.send({"t": "toast", "key": "mk_soon", "p": {"n": max(1, round((end - ts) / 60))}, "ok": False})
        return
    if in_game(uid):                                        # o'yini ketyapti — tugaguncha (yoki o'lguncha) qoladi
        key = f"last:{int(meta.mk_open_at(ts, MK or None) or 0)}"
        if MK_TOLD.get(uid) != key:
            MK_TOLD[uid] = key
            for c in cs:
                c.send({"t": "toast", "key": "mk_last", "ok": False})
        return
    st = limit_of(uid)
    for c in cs:
        if c.room is not None:
            c.room.leave(c, True)
        c.send({"t": "state", "room": None})
        limit_msg(c, st)
    STATS["mk_out"] += 1


async def limit_loop():
    t0 = now()
    while True:
        await asyncio.sleep(LIMIT_TICK)
        t1 = now()
        dt, t0 = min(t1 - t0, 3 * LIMIT_TICK), t1
        try:
            limits_load()
            for uid in list(LIMITS):
                limit_tick(uid, dt)
            for uid in list(SCHOOL):
                school_tick(uid)
        except Exception:
            log.exception("limit_loop")


# ---------------------------------------------------------------- mektep rejimi (meta.py): botdan kirish/chiqish, oylik Prime
def school_join_manual(uid, cls, name):
    """O'quvchi botda shartga rozi bo'ldi: rejimga yoziladi, sovg'a beriladi, ochiq ilovasi darhol biladi (cheklov shu zahoti ishlaydi)."""
    res = meta.school_join(uid, cls, name)
    if res is None:
        return None
    STATS["mk_join"] += 1
    log.info("mektep rejimi: %s → %s%s", uid, cls, " (sovg'a)" if res["first"] else "")
    limits_load()
    refresh_badge(uid)
    limit_push(uid)
    return res


def school_leave_manual(uid):
    """Bot egasi o'quvchini mektep rejimidan chiqardi: cheklov olinadi, keyingi oylar Prime'i berilmaydi. True — rejimda edi."""
    if not db.mk_leave(uid):
        return False
    STATS["mk_leave"] += 1
    log.info("mektep rejimi: %s chiqarildi", uid)
    limits_load()
    MK_TOLD.pop(uid, None)
    limit_push(uid)
    if BOT:
        asyncio.ensure_future(tg_school("out", uid))
    return True


def school_renew(ts=None):
    """Oylik Prime: rejimdagi o'quvchiga har MK_DAYS kunda yana MK_DAYS kun (jami MK_MONTHS oy). Berilganlar soni."""
    n = 0
    for uid in meta.school_due(ts):
        got = meta.school_month(uid)
        if not got:
            continue
        n += 1
        m, res = got
        log.info("mektep rejimi: %s ga %s-oy Prime", uid, m)
        refresh_badge(uid)
        for o in online.get(uid, ()):
            o.send({"t": "toast", "key": "gift_prime", "p": {"d": meta.MK_DAYS}, "ok": True})
            o.send(profile(uid))
        if BOT:
            asyncio.ensure_future(tg_school("prime", uid, m, res))
    return n


async def tg_school(kind, uid, *a):
    try:
        import tgbot
        await tgbot.school_note(BOT, kind, uid, *a)
    except Exception as e:
        log.warning("mektep xabari %s: %s", uid, e)


def ua_device(ua):
    """User-Agent'dan qurilma: «Xiaomi 2209116AG · Android 13 · TG 13.0.3». Android'da Telegram model va o'z versiyasini yozadi —
    bir telefondagi bir necha akkauntni shu bilan bilish mumkin; iPhone va kompyuterda model yo'q (faqat tizim)."""
    ua = ua or ""
    m = re.search(r"Telegram-Android/([\d.]+) \(([^;]+);\s*Android (\d+)", ua)
    if m:
        return f"{m.group(2).strip()} · Android {m.group(3)} · TG {m.group(1)}"
    m = re.search(r"(iPhone|iPad); CPU (?:iPhone )?OS (\d+)_(\d+)", ua)
    if m:
        return f"{m.group(1)} · iOS {m.group(2)}.{m.group(3)}"
    for k, v in (("Windows", "Windows"), ("Macintosh", "Mac"), ("Android", "Android"), ("Linux", "Linux")):
        if k in ua:
            return v
    return ua[:40]


def client_ip(req):
    """Haqiqiy IP: nginx X-Real-IP yuboradi (to'g'ridan-to'g'ri ulanishda — req.remote). 127.0.0.1 — noma'lum (bo'sh)."""
    ip = (req.headers.get("X-Real-IP") or (req.headers.get("X-Forwarded-For") or "").split(",")[0] or req.remote or "").strip()
    return "" if ip in ("127.0.0.1", "::1") else ip


def hello(ws, d, req=None):
    user = check_init_data(d.get("initData") or "")
    if not user and DEV and isinstance(d.get("dev"), dict):
        user = {"id": int(d["dev"].get("uid", 0)), "first_name": str(d["dev"].get("name", "Test"))}
    if not user or not user.get("id"):
        return None
    uid = int(user["id"])
    banned = db.is_banned(uid)
    if req is not None:
        try:
            db.login_note(uid, client_ip(req), ua_device(req.headers.get("User-Agent")), banned)
        except Exception as e:
            log.warning("kirish jurnali %s: %s", uid, e)
    if banned:
        return "err_ban"
    name = (" ".join(x for x in (user.get("first_name"), user.get("last_name")) if x) or user.get("username") or str(uid))[:32]
    lang = db.get_lang(uid, DEFAULT_LANG)
    c = Conn(ws, uid, name, str(user.get("photo_url") or "")[:300], lang if lang in LANGS else DEFAULT_LANG)
    c.look = cosmetics.sanitize(db.get_look(uid) or cosmetics.random_look(uid), db.wearable_cos(uid))
    u, _ = db.touch_user(uid, name, meta.today(), meta.yesterday())
    if season.on() and cosmetics.NY_GIFT not in db.owned_cos(uid):  # bayram mavsumi: Ayaz ata qalpog'i — ilovani ochgan har kimga sovg'a
        db.grant_cos(uid, cosmetics.NY_GIFT)
    if user.get("allows_write_to_pm") is True and u.get("pm") != 1:   # Telegram tasdiqlagan (imzolangan ma'lumot): bu odam botga yozishga ruxsat bergan
        pm_set(uid, True)
    c.say = say_for(uid, name)
    try:
        if d.get("ref") and db.set_ref(uid, int(d["ref"])):  # do'st havolasi orqali kelgan yangi o'yinchi
            log.info("taklif: %s ← %s", uid, d["ref"])
    except (TypeError, ValueError):
        pass
    src = meta.src_code(meta.SRC_PREFIX + str(d.get("src") or ""))   # ilova reklama havolasi bilan to'g'ridan-to'g'ri ochildi (?startapp=s_<belgi>)
    if src and db.src_hit(src, uid, meta.today()):
        STATS["src"] += 1
    if not u.get("src") and time.time() - (u.get("created") or 0) < meta.SRC_FRESH:   # yangi o'yinchi: qaysi manbadan kelgani bir marta yoziladi
        s0 = src or db.src_last(uid, time.time() - meta.SRC_WINDOW)                   # (botda «Start» bosgan bo'lsa — o'sha havoladagi belgi)
        if s0 and db.set_src(uid, s0, time.time() - meta.SRC_FRESH):
            log.info("manba: yangi o'yinchi ← %s", s0)
    c.lvl, (c.pro, c.tier) = meta.lvl_info(u["xp"])[0], meta.badge(u)
    if user.get("username") and user.get("username") != u.get("username"):
        db.set_username(uid, str(user["username"])[:40])   # bot egasi @username bo'yicha qidira olishi uchun
    online.setdefault(uid, set()).add(c)
    admin = uid == ADMIN_ID and ADMIN_ID != 0
    pay = pay_enabled(uid)
    c.send({"t": "welcome", "me": {"id": uid, "name": name, "photo": c.photo, "look": c.look, "lvl": c.lvl},
            "texts": texts_for(c.lang), "ver": web_ver(), "invite": invite_tpl(), "ref": ref_tpl(uid),
            "quick": [int(QUICK_ADD), QUICK_FULL, int(QUICK_FULL_WAIT), int(QUICK_NEXT), QUICK_READY, int(QUICK_READY_WAIT)],
            "one": ONE_TABLE, "priv": private_ok(), "admin": admin, "mod": admin or uid in meta.mods(), "prime_on": PRIME_ON,
            "districts": [[d, n] for d, n in regions.DISTRICTS.items()], "other": regions.OTHER, "ny": season.info(),
            "shop": {"cat": cosmetics.CATALOG, "react": cosmetics.react(), "throw": cosmetics.throw(), "pay": pay,
                     "prime": sorted(cosmetics.PRIME), "gone": sorted(cosmetics.hidden()), "throw_prime": sorted(cosmetics.THROW_PRIME),
                     "ny": sorted(cosmetics.NY),
                     "som": meta.prime_som(), "gem_prime": meta.GEM_PRIME,
                     "gems": cosmetics.GEMS, "plans": meta.prime_plans(), "gpacks": meta.gem_packs(admin) if pay else [],
                     "owner": OWNER_LINK}})
    refresh_home(c, u)
    c.send(profile(uid))
    lim = limit_of(uid)                                     # kunlik o'yin vaqti cheklovi (bo'lsa)
    code = str(d.get("room") or "").strip().upper()[:8]
    tr = seat_of(uid, live=True)

    def enter():
        r = rooms.get(code)
        if r is not None and not r.public and private_ok():  # do'stlarning yopiq stoli — havola aynan shu stolga olib keladi
            r.join(c)
        elif code == PRIME_CODE and not seat_of(uid, live=True):  # botdagi «Prime stoli yig'ilyapti» tugmasi yoki navbatda uzilib qaytgan odam
            if go_prime(c) is None:
                c.send({"t": "state", "room": None})
                send_lobby(c)
        elif code:                                          # boshqa har qanday havola (yoki uzilgan ulanish) — ochiq stol: guruh/rayon
            go_table(c, code)                               # stoli; kodi eskirgan bo'lsa — o'yinchining o'z stoli
        else:
            c.send({"t": "state", "room": None})
            send_lobby(c)

    if tr is not None and tr.mode == "tour":                # turnir raundi ketyapti — vakil qayerdan kirsa ham o'z stoliga tushadi
        tr.join(c)
    elif lim and lim["over"] and not in_game(uid):          # bugungi o'yin vaqti tugagan — stolga o'tmaydi, bosh sahifada qoladi
        c.send({"t": "state", "room": None})
        send_lobby(c)
    elif gated(c, enter if code else None):                 # rayon tanlanmagan yoki rayon guruhiga a'zo emas (yoki tekshirilmoqda) — bosh
        c.send({"t": "state", "room": None})                # sahifada kutadi; shart bajarilgach havoladagi stolga o'zi o'tadi
        send_lobby(c)
    else:
        enter()
    if lim:                                                 # qancha vaqti qolgani; tugagan bo'lsa — tushuntirish oynasi (holatdan keyin: oyna yopilib qolmasin)
        limit_msg(c, lim, hello=True)
    STATS["hello"] += 1
    return c


def handle(c: Conn, d: dict):
    t = d.get("t")
    if t == "ping":                                         # mijozning ulanish kuzatuvchisi: javob kelmasa u qayta ulanadi
        c.send({"t": "pong"})
        try:
            c.rtt = max(0, min(10000, int(d.get("rtt") or 0)))   # mijozning oxirgi o'lchovi (silliqlangan)
        except (TypeError, ValueError):
            pass
        if c.room is not None:
            room_vq(c.room)
        return
    if t == "diag":                                         # telefondagi xato yoki qayta ulanish sababi — jurnalga (ulanishga 8 tagacha)
        c.diag_n = getattr(c, "diag_n", 0) + 1
        if c.diag_n <= 8:
            STATS["diag"] += 1
            stats.diag(d.get("k"), d.get("m"))
            log.warning("mijoz %s [%s]: %s", c.uid, str(d.get("k"))[:20], str(d.get("m"))[:300].replace("\n", " "))
        return
    if t in ("create", "join", "quick", "prime", "tour_watch") and limit_stop(c):
        return                                              # bugungi o'yin vaqti tugagan (kunlik cheklov)
    if t in ("join", "quick") and tour_seat(c.uid) is not None:   # turnir stolidan chiqib ketgan (o'lgan) — qayerdan kirsa ham o'z stoliga qaytadi
        return tour_rejoin(c, tour_seat(c.uid))
    if t in ("create", "join", "quick", "prime") and tour_locked():   # ochiq turnir ketyapti: oddiy stollar yopiq — turnirni tomosha qilsin
        STATS["tour_lock"] += 1
        return tour_lock_msg(c)
    if t in ("create", "join", "quick", "prime") and gated(c, lambda: handle(c, d)):
        return                                              # rayon / rayon guruhi sharti bajarilmagan — bajarilgach amal o'zi davom etadi
    if t == "gate_check":                                   # «Qo'shildim — tekshirish» (yoki ilovaga qaytganda mijoz o'zi so'raydi)
        if now() - c.gate_t >= 1.5:
            c.gate_t = now()
            asyncio.ensure_future(gate_run(c, note=not d.get("quiet"), fresh=True))
        return
    room = c.room
    if t in ("create", "join", "quick"):                    # stolga o'tirish
        code = str(d.get("room") or "").strip().upper()[:8] if t != "create" else ""
        want = rooms.get(code) if code else None
        if t == "create" and private_ok():                  # do'stlar bilan yopiq stol (boshlovchi o'zi boshlaydi)
            if room:
                room.leave(c, True)
            new_room(host=c.uid).join(c)
        elif want is not None and not want.public and private_ok():    # yopiq stolga kodi bilan kirish
            if room and room is not want:
                room.leave(c, True)
            if c.room is None:
                want.join(c)
        else:                                               # ochiq stol: so'ralgan guruh/rayon stoli yoki o'z stoli
            go_table(c, code, strict=t == "join")
    elif t == "tables":                                     # «Boshqa stolga o'tish»: o'ta olinadigan stollar ro'yxati
        c.send(tables_view(c))
    elif t == "prime":                                      # «✦ Prime oyın»: umumiy Prime navbatiga
        go_prime(c)
    elif isinstance(t, str) and t.startswith("tour"):       # rayonlar turniri: holat, talabanlik, ovoz, tayyorlik, tomosha
        tour_handle(c, t, d)
    elif t == "profile":
        c.send(profile(c.uid))
    elif t == "profile_of":                                 # boshqa o'yinchining ochiq profili
        if now() - getattr(c, "pv_t", 0.0) < 0.3:
            return
        c.pv_t = now()
        try:
            v = player_view(int(d.get("id") or 0), c.uid)
        except (TypeError, ValueError):
            v = None
        if v:
            c.send(v)
    elif t == "mod_ban":                                    # yordamchi (yoki egasi): o'yinchini 1/7/30 kunga chetlatish, 0 — qaytarish
        try:
            uid, days = int(d.get("id") or 0), int(d.get("days") or 0)
        except (TypeError, ValueError):
            return
        res = mod_ban(c.uid, uid, days, "ilova")
        u = db.get_user(uid) or {}
        c.send({"t": "toast", "key": res["key"], "p": {"p": u.get("name") or str(uid), "d": APP[c.lang].get(f"mod_w{days}", "")}, "ok": res["ok"]})
    elif isinstance(t, str) and t.startswith("adm_"):       # bot egasi paneli — faqat egasiga
        if ADMIN_ID and c.uid == ADMIN_ID:
            adm_handle(c, t, d)
    elif t == "buy":
        item = d.get("item")
        if item in ITEMS:
            res = db.buy(c.uid, item, ITEMS[item][1], MAX_ITEM)
            c.send({"t": "toast", "key": "buy_" + res, "p": {"n": MAX_ITEM}, "ok": res == "ok"})
            c.send(profile(c.uid))
    elif t == "bonus":
        u = db.get_user(c.uid) or {"streak": 1, "pro_until": 0}
        n = (PAY_BONUS + 10 * min(max(u["streak"], 1) - 1, 6)) * (2 if meta.is_pro(u) else 1)     # har ketma-ket kun uchun +10 (7 kungacha), PRO ×2
        ok = db.claim_bonus(c.uid, datetime.date.today().isoformat(), n)
        c.send({"t": "toast", "key": "bonus_ok" if ok else "bonus_wait", "p": {"n": n}, "ok": ok})
        c.send(profile(c.uid))
    elif t == "cos_buy":                                    # bezak sotib olish ('hat:fedora')
        item, pr, gp = str(d.get("item")), cosmetics.price(d.get("item")), cosmetics.gem_price(d.get("item"))
        if item in cosmetics.NY and not season.on():
            return c.send({"t": "toast", "key": "ny_over", "ok": False})       # bayram to'plami — faqat mavsumda sotiladi
        if (gp or pr) and item in cosmetics.PRIME and not meta.is_pro(db.get_user(c.uid)):
            return c.send({"t": "toast", "key": "prime_only", "ok": False})      # Prime buyumi — faqat Prime egasiga
        if gp or pr:                                        # olmos buyumi faqat olmosga, qolgani tangaga
            res = db.buy_cos(c.uid, item, gp or pr, "gems" if gp else "coins")
            c.send({"t": "toast", "key": "buy_ok" if res in ("ok", "have") else "buy_poor_gems" if gp else "buy_poor", "ok": res != "poor"})
            c.send(profile(c.uid))
    elif t == "look_set":                                   # personaj ko'rinishini saqlash
        raw = d.get("look") if isinstance(d.get("look"), dict) else {}
        db.set_look(c.uid, cosmetics.sanitize(raw, db.owned_cos(c.uid)))     # saqlanadi hammasi (Prime uzaytirilsa — qaytadi)
        c.look = cosmetics.sanitize(raw, db.wearable_cos(c.uid))             # ko'rinadi — faqat kiyish mumkin bo'lganlari
        for o in online.get(c.uid, ()):
            o.look = c.look
            o.send({"t": "look", "look": c.look})
        p = room.players.get(c.uid) if room else None
        if p:
            p.look = c.look
            room.sync()
    elif t == "stars":                                      # tanga to'plami uchun Telegram Stars hisob-fakturasi
        kind, arg = next(((k, str(d[f])) for k, f in (("prime", "plan"), ("gems", "gems")) if d.get(f)), ("", ""))   # Stars faqat Prime va olmosga
        buy = meta.purchase(kind, arg, c.uid, admin=c.uid == ADMIN_ID)
        if not buy or not pay_enabled(c.uid) or not BOT:
            c.send({"t": "toast", "key": "pay_off", "ok": False})
        else:
            asyncio.create_task(send_invoice(c, kind, arg, buy))
    elif t == "top":
        c.send(board(str(d.get("kind")), c.uid))
    elif t == "dist_top":                                   # bitta rayon sahifasi
        try:
            v = district_page(int(d.get("d") or 0))
        except (TypeError, ValueError):
            v = None
        if v:
            c.send(v)
    elif t == "friends":
        c.send(friends_view(c.uid))
    elif t in ("friend_add", "friend_del"):
        fid = int(d.get("id") or 0)
        if fid > 0 and db.get_user(fid):
            if t == "friend_del":
                db.friend_remove(c.uid, fid)
            else:
                res = db.friend_request(c.uid, fid)
                c.send({"t": "toast", "key": "fr_now" if res == "friends" else "fr_sent", "ok": True})
                for o in online.get(fid, ()):
                    o.send({"t": "toast", "key": "fr_now" if res == "friends" else "fr_got", "p": {"p": c.name}, "ok": True})
                    o.send(friends_view(fid))
            c.send(friends_view(c.uid))
    elif t == "friend_invite":                              # do'stni o'z stoliga chaqirish
        fid = int(d.get("id") or 0)
        if room and fid in db.friends_of(c.uid) and now() - c.inv_t > 8:
            c.inv_t = now()
            for o in online.get(fid, ()):
                if o.room is not room:
                    o.send({"t": "invited", "from": c.name, "room": room.code})
            if BOT and not any(o.room is room for o in online.get(fid, ())):
                asyncio.create_task(tg_invite(fid, c.name, room.code))
            c.send({"t": "toast", "key": "fr_invited", "ok": True})
    elif t == "chest":
        res = meta.open_chest(c.uid)
        if res:
            c.send({"t": "chest", "res": res})
            c.send(profile(c.uid))
    elif t == "ny_pick":                                    # aksiya: bayram kiyimini tanlash huquqi evaziga olish
        item = str(d.get("item") or "")
        if item in cosmetics.NY:
            res = db.ny_pick(c.uid, item)
            if res == "ok":
                STATS["ny_pick"] += 1
                log.info("aksiya: %s tanladi %s", c.uid, item)
            c.send({"t": "toast", "key": {"ok": "ny_pick_ok", "have": "ny_pick_have"}.get(res, "ny_pick_none"), "ok": res == "ok"})
            c.send(profile(c.uid))
    elif t == "aks_req":                                    # «Aksiyanı alıw» bosildi: egasiga xabar (10 daqiqada bir marta)
        if meta.aksiya_on() and now() - getattr(c, "aq_t", -1e9) > 600:
            c.aq_t = now()
            STATS["aks_req"] += 1
            asyncio.ensure_future(aks_lead(c.uid, c.name))
    elif t == "ny_gift":                                    # bayram sovg'asi: mavsumda kuniga bitta
        res = meta.ny_gift(c.uid)
        if res:
            STATS["ny_gift"] += 1
            c.send({"t": "ny_gift", "res": res})
        c.send(profile(c.uid))
    elif t == "survey":                                     # so'rovnoma javoblari (bir marta, mukofot bilan)
        res = meta.survey_answer(c.uid, str(d.get("id")), d.get("a"), d.get("text"))
        if res == "ok":
            STATS["survey"] += 1
            log.info("so'rovnoma: %s javob berdi", c.uid)
        if res != "bad":
            c.send({"t": "toast", "key": "sv_thanks" if res == "ok" else "sv_done", "p": {"n": meta.SURVEY["reward"]}, "ok": True})
        c.send(profile(c.uid))
    elif t == "share":                                      # chaqiruv: rasmli, tugmali karta (bo'lmasa — oddiy havola)
        if now() - c.sh_t < 1.5:
            return
        c.sh_t = now()
        asyncio.ensure_future(share_card(c, str(d.get("kind") or "ref"), bool(d.get("rich"))))
    elif t == "say_name":                                   # boshlovchi aytadigan ismni tuzatish
        if now() - c.sn_t < 2 or c.sn_n >= 12:
            return c.send({"t": "toast", "key": "err_fast"})
        c.sn_t, c.sn_n = now(), c.sn_n + 1
        asyncio.ensure_future(set_say_name(c, str(d.get("name") or "")[:40]))
    elif t == "district":                                   # rayon tanlash: birinchisi erkin, keyin 30 kunda bir marta
        try:
            dd = int(d.get("id") or 0)
        except (TypeError, ValueError):
            dd = 0
        if regions.valid(dd):
            ok, left = db.set_district(c.uid, dd, regions.CHANGE_GAP)
            if ok:
                STATS["district"] += 1
                db.gate_pass(c.uid, "district")
                for o in online.get(c.uid, ()):             # o'z stoli o'zgardi — bosh sahifa yangi stolni ko'rsatadi
                    refresh_home(o)
                c.send({"t": "toast", "key": "dist_ok", "p": {"d": regions.name(dd, APP[c.lang]["dist_other"])}, "ok": True})
                if NEED_GROUP or c.gate_on:                 # endi shu rayon guruhiga a'zolik tekshiriladi (kutib turgan amal bo'lsa — davom etadi)
                    c.gate_on = True
                    asyncio.ensure_future(gate_run(c))
            else:
                c.send({"t": "toast", "key": "dist_wait", "p": {"n": max(1, round(left / 86400))}, "ok": False})
            c.send(profile(c.uid))
    elif t == "hs":                                         # «telefon ekraniga qo'shish» taklifi: ko'rsatildi / bosildi / qo'shildi (faqat hisob)
        ev = str(d.get("ev") or "")
        if ev in ("shown", "tap", "added"):
            STATS["hs_" + ev] += 1
    elif t == "story":                                      # g'alabani Stories'ga qo'yish tugmasi bosildi (faqat hisob)
        STATS["story"] += 1
    elif t == "bio_check":                                  # topshiriq: bio'da shaxsiy havola bormi
        if now() - c.bio_t < 15:
            return c.send({"t": "toast", "key": "err_fast"})
        c.bio_t = now()
        asyncio.ensure_future(bio_check(c))
    elif t == "gem_prime":                                  # 150 olmos → 7 kun Prime
        if meta.gem_prime(c.uid):
            STATS["gem_prime"] += 1
            log.info("olmos → Prime: %s", c.uid)
            c.send({"t": "toast", "key": "gp_ok", "p": {"d": meta.GEM_PRIME[1]}, "ok": True})
            refresh_badge(c.uid)
        else:
            c.send({"t": "toast", "key": "buy_poor_gems", "ok": False})
    elif t == "prime_req":                                  # «Prime olish — adminga yozish» bosildi: egasiga xabar (10 daqiqada bir marta)
        plan = str(d.get("plan") or "")
        if plan in ("w", "m", "y") and now() - getattr(c, "pq_t", -1e9) > 600:
            c.pq_t = now()
            STATS["prime_req"] += 1
            asyncio.ensure_future(prime_lead(c.uid, c.name, plan))
    elif t == "task_card":                                  # topshiriq: taklif kartasi chatga yuborildi (kuniga bir marta)
        n = meta.card_claim(c.uid)
        if n:
            STATS["task_card"] += 1
            c.send({"t": "toast", "key": "tk_card_ok", "p": {"n": n}, "ok": True})
        c.send(profile(c.uid))
    elif t == "ig_open":                                    # ilovadagi «📸 Instagram» tugmasi (kuniga bir odam bir marta sanaladi)
        db.outclick("ig", c.uid, meta.today())
        STATS["ig_open"] += 1
    elif t == "ig_ok":                                      # «meni Instagram'da ko'rsatinglar» roziligi (hafta qahramonlari, turnir g'oliblari)
        db.set_ig_ok(c.uid, bool(d.get("on")))
        c.send(profile(c.uid))
    elif t == "notify":                                     # stol yig'ilganda botdan xabar olish (rozilik)
        db.set_notify(c.uid, bool(d.get("on")))
        c.send(profile(c.uid))
    elif t == "dbg_gate" and DEV:                           # faqat sinov serverida: rayonning rasmiy guruhini yaratish / a'zolikni belgilash
        try:
            gd = int(d.get("group") or 0)
        except (TypeError, ValueError):
            gd = 0
        if gd in regions.DISTRICTS:
            chat = -1009000 - gd
            db.group_touch(chat, "Sinov " + regions.DISTRICTS[gd])
            db.group_bind(chat, gd, regions.code(gd))
            db.group_set(chat, invite="https://t.me/+sinov%02d" % gd)
        if "pm" in d and PM_FAKE is not None:               # «bot yoza oladi» belgisi; silent — faqat belgi (ilova o'zi tekshirtiradi), aks holda
            (PM_FAKE.add if d["pm"] else PM_FAKE.discard)(c.uid)   # botdan «ruxsat berildi» xabari kelgandek
            if not d["pm"]:
                db.set_pm(c.uid, False)
            elif not d.get("silent"):
                pm_event(c.uid, True)
        if "member" in d and MEMBER_FAKE is not None:
            (MEMBER_FAKE.add if d["member"] else MEMBER_FAKE.discard)(c.uid)
            g = gate_need(c.uid)[1]
            if g:
                member_event(g["chat_id"], c.uid, bool(d["member"]))
    elif t == "dbg_coins" and DEV:                         # faqat sinov serverida: tanga qo'shish
        db.add_coins(c.uid, int(d.get("n") or 0))
        c.send(profile(c.uid))
    elif t == "dbg_role" and DEV:                           # faqat sinov serverida: keyingi o'yinda shu rolni olish
        DEV_ROLES[c.uid] = str(d.get("role"))
    elif t == "dbg" and DEV:
        STATS[f"dbg_{c.uid}"] = d.get("v")
    elif t == "lang":
        if d.get("lang") in LANGS:
            c.lang = d["lang"]
            db.set_lang(c.uid, c.lang)
            c.send({"t": "texts", "texts": texts_for(c.lang)})
    elif not room:
        return
    elif t == "leave":
        room.leave(c, True)
        c.send({"t": "state", "room": None})
    elif c.spect:
        if t == "again" and room.mode == "prime":
            go_prime(c)
        elif t == "again" and room.mode == "tour":
            room.leave(c, True)
            c.send({"t": "state", "room": None})
        elif t == "again" and room.public and room.phase == "over":
            room.to_lobby()                                 # navbatda kutgan odam ham yangi o'yinni boshlata oladi
        elif t == "chat":                                   # tomoshabin arvohlar chatiga yozadi — tiriklar ko'rmaydi
            text = str(d.get("text") or "").strip()[:300]
            if text and now() - c.c_t > 0.5:
                c.c_t = now()
                room.seq += 1
                room._push(("dead",), {"t": "msg", "id": room.seq, "ch": "dead", "from": c.uid, "name": c.name, "text": text})
        return
    else:
        p = room.players.get(c.uid)
        if not p:
            return
        host = room.host == c.uid
        if t == "chat":
            text = str(d.get("text") or "").strip()[:300]
            ch = room.speak_ch(p)
            if text and ch and now() - c.c_t > 0.5:
                c.c_t = now()
                p.acted = True
                room.chat(p, ch, text)
                if ch == "all" and p.alive and room.phase in ("day", "vote"):
                    room.spoke.add(p.uid)
                    try:
                        bots_hear(room, p, text)
                    except Exception:
                        log.exception("bots_hear")
        elif t == "act":
            do_act(room, p, int(d.get("target") or 0), d.get("mode"))
        elif t == "vote":
            do_vote(room, p, int(d.get("target") or 0))
        elif t == "guess":                                  # arvoh bashorati: o'lgan o'yinchi tiriklardan kimni mafiya deb o'ylaydi
            try:
                q = room.players.get(int(d.get("target") or 0))
            except (TypeError, ValueError):
                q = None
            if q and q.alive and q is not p and not p.alive and not p.quit and room.phase not in ("lobby", "over", "roles"):
                room.guess[p.uid] = q.uid
                room.send_view(c, room.view(p))
        elif t == "ready":
            do_ready(room, p)
        elif t == "seen":                                   # rol kartasini o'qib bo'ldi; hamma bosgach tun kutmasdan boshlanadi
            if room.phase == "roles" and not p.seen:
                p.seen = True
                if all(q.seen for q in room.players.values() if not q.bot and q.conns):
                    room.finish_at(room.t0 + T_ROLES_MIN)
                    room.sync()
        elif t == "verdict":
            do_verdict(room, p, bool(d.get("yes")))
        elif t == "done":
            if room.phase == "defense" and room.accused == p.uid:
                room.event.set()
        elif t == "emote":                                  # reaksiya (bepul) yoki boshqa o'yinchiga otish (tangaga)
            kind, to = str(d.get("kind")), int(d.get("to") or 0)
            ph = room.phase
            if now() - c.e_t < 1.2:
                return
            if ph in ("night", "hunter") or (not p.alive and ph not in ("lobby", "over")):
                c.send({"t": "toast", "key": "emote_no", "ok": False})
                return
            if kind in cosmetics.react():
                cost, to = 0, 0
            elif kind in cosmetics.throw() and to in room.players and to != p.uid:
                if kind in cosmetics.THROW_PRIME and not c.pro:
                    c.send({"t": "toast", "key": "prime_only", "ok": False})
                    return
                cost = cosmetics.THROW[kind][1]
            else:
                return
            if cost and not db.spend(c.uid, cost):
                c.send({"t": "toast", "key": "buy_poor", "ok": False})
                return
            c.e_t = now()
            msg = {"t": "emote", "from": p.uid, "to": to, "kind": kind}
            for q in room.players.values():
                for o in q.conns:
                    o.send(msg)
            for o in room.spect:
                o.send(msg)
            if cost:
                c.send(profile(c.uid))
        elif t == "report":                                 # shikoyat: bot egasiga xabar boradi (daqiqasiga bitta)
            q = room.players.get(int(d.get("id") or 0))
            if q and not q.bot and q.uid != c.uid:
                if now() - c.r_t < 60:
                    c.send({"t": "toast", "key": "report_wait", "ok": False})
                    return
                c.r_t = now()
                STATS["reports"] += 1
                lines = [it["text"] for vis, it in room.log if it.get("from") == q.uid and it.get("text")][-6:]
                why = str(d.get("why") or "other")
                why = why if why in REPORT_WHY else "other"
                log.info("shikoyat: %s (%s) -> %s (%s) [%s]", c.uid, c.name, q.uid, q.name, why)
                db.add_report(c.uid, q.uid, why, lines)
                if BOT and ADMIN_ID:
                    asyncio.create_task(tg_report((c.uid, c.name), (q.uid, q.name), lines, why))
                voice_report(room, c.uid, q, why, lines)
                c.send({"t": "toast", "key": "report_ok", "ok": True})
        elif room.mode in ("prime", "tour") and t in ("more", "pause", "bot", "go", "start", "again"):     # Prime va turnir stoli: bot ham, qo'lda boshlash ham yo'q
            if t == "again" and room.phase == "over":
                if room.mode == "prime":
                    go_prime(c)
                else:
                    room.leave(c, True)
                    c.send({"t": "state", "room": None})
        elif t == "more" and room.public and room.phase == "lobby":
            if host and room.deadline and room.q_ext < len(QUICK_MORE):    # stolni boshlagan odam kutishni uzaytiradi (2 marta)
                sec = QUICK_MORE[room.q_ext]
                room.q_ext += 1
                room.q_extra += sec
                room.deadline += sec
                room.total = max(room.total, room.deadline - room.q_start)
                room.say("ev_more", p=room.tag(p), s=sec)
                room.sync()
        elif t == "pause" and room.public and room.phase == "lobby":
            if host and room.can_pause():                   # stolni boshlagan odam: pauza / davom (QUICK_PAUSE_P tagacha odam bo'lsa)
                room.q_pause, room.q_tick = not room.q_pause, now()
                room.say("ev_pause" if room.q_pause else "ev_resume", p=room.tag(p))
                room.sync()
        elif t in ("bot", "kick", "start") and room.public:
            return                                          # tez o'yin stolida boshlovchi yo'q
        elif t == "bot" and host and room.phase == "lobby":
            add_bot(room)
        elif t == "kick" and host and room.phase == "lobby":
            q = room.players.get(int(d.get("target") or 0))
            if q and q.bot:
                del room.players[q.uid]
                room.sync()
        elif t == "go" and room.public and room.phase == "lobby":
            if sum(1 for q in room.players.values() if not q.bot and q.conns) <= 2:
                room.go_now = True                          # yolg'iz kutayotgan odam botlar bilan darhol boshlaydi
        elif t == "start" and host and room.phase == "lobby" and tour_locked():
            tour_lock_msg(c)
        elif t == "start" and host and room.phase == "lobby":
            if len(room.players) >= MIN_PLAYERS:
                room.phase = "roles"                       # ikki marta bosilmasin
                room.task = asyncio.create_task(run_game(room))
        elif t == "again" and (host or room.public) and room.phase == "over":
            room.to_lobby()


# ---------------------------------------------------------------- rayonlar turniri (qoidalar va jadval — tour.py; bu yerda stollar va e'lonlar)
_gold = {"t": -1e9, "code": ""}


def gold_table(code):
    """Turnir g'olibi rayonining stoli oltin rangda (keyingi turnirgacha). 1 daqiqa keshlanadi."""
    if now() - _gold["t"] > 60:
        d = tour.champion_district()
        _gold.update(t=now(), code=regions.code(d) if d else "")
    return bool(_gold["code"]) and code in (_gold["code"], _gold["code"] + "2")


def tour_brief():
    """Bosh sahifa uchun: turnir holati va keyingi bosqichgacha qolgan soniya (turnir yo'q bo'lsa — keyingisigacha)."""
    t, now_ = tour.current(), int(time.time())
    sh = tour.shown(now_)
    if sh and sh["kind"] == "open" and sh["state"] == "done" and now_ - (sh["t_end"] or 0) < (3600 if sh["test"] else 12 * 3600):
        t = sh                                              # ochiq turnir endigina tugadi: bosh sahifada natijalar bloki biroz turadi
    if not t:
        _, t_nom, _, _, t_start, t_end = tour.schedule(now_)
        return {"state": "none", "left": max(0, (t_nom if now_ < t_nom else t_start) - now_), "soon": now_ < t_nom and TOUR_ON}
    if t["kind"] == "open":                                 # ochiq turnir: ariza soni, sana (qo'yilgan bo'lsa)
        nxt = t["t_end"] if t["state"] == "run" else t["t_start"]
        return {"state": t["state"], "kind": "open", "left": max(0, nxt - now_) if nxt else 0, "round": t["round"], "test": bool(t["test"]),
                "count": len(tour.parts(t["id"])), "need": t["need"], "start": t["t_start"]}
    nxt = {"nom": t["t_vote"], "vote": t["t_lock"], "lock": t["t_start"], "run": t["t_end"]}[t["state"]]
    return {"state": t["state"], "left": max(0, nxt - now_), "round": t["round"], "test": bool(t["test"])}


def tour_view(uid, full=None):
    u = db.get_user(uid)
    full = uid == ADMIN_ID if full is None else full       # bot egasi yashirin natijalarni ham ko'radi
    v = tour.view(u, meta.is_pro(u), full=full)
    if v.get("kind") == "open":                             # jonli stollar: kimlar, nechta tirik, qaysi bosqich — tomosha tugmalari uchun
        v["tables"] = [tour_table(code, uid, top=not v.get("hide")) for code in v.get("live") or []]
        v["my_table"] = next((x["code"] for x in v["tables"] if x.get("me")), "")
        v["locked"] = bool(tour_locked())
    return v


def tour_table(code, uid, top=True):
    """Jonli turnir stoli kartasi. top — eng kuchli uchtasi ochkosi bilan (natijalar yashirin paytda yuborilmaydi)."""
    r = rooms.get(code)
    if r is None:
        return {"code": code}
    ps = list(r.players.values())
    tel = getattr(r, "telo", {})
    top = sorted(ps, key=lambda p: -(tel.get(p.uid) or 0))[:3] if top else []
    return {"code": code, "n": len(ps), "alive": sum(1 for p in ps if p.alive), "phase": r.phase, "day": r.day, "me": uid in r.players,
            "watch": len({c.uid for c in r.spect}), "top": [[p.name, tel.get(p.uid)] for p in top]}


def tour_push(key=None, p=None, only=None):
    """Turnir holati o'zgardi: onlayn hammaga yangi holat (va qisqa xabar; only berilsa — xabar faqat shu o'yinchilarga)."""
    for uid, cs in list(online.items()):
        v = None
        for c in list(cs):
            if key and (only is None or uid in only):
                c.send({"t": "toast", "key": key, "p": p or {}, "ok": True})
            v = v or tour_view(uid)
            c.send(v)


def tour_open_handle(c: Conn, t, d, cur, u):
    """Ochiq turnir: video ko'rilishi, savollar, ariza, tayyorlik."""
    if t == "tour_video":                                   # ko'rilgan joy — mijoz bir necha soniyada bir yuboradi
        c.send(dict(tour.video_ping(c.uid, d.get("pos")), t="tour_video"))
        return
    if t == "tour_quiz":
        bad = tour.quiz_check(c.uid, d.get("a"))
        c.send({"t": "tour_quiz", "bad": bad, "ok": bad == []})
        if bad == []:
            STATS["tour_quiz"] += 1
            c.send(tour_view(c.uid))
        return
    why, ok_key = None, ""
    if t == "tour_reg":
        why, n, full = tour.register(cur, u)
        ok_key = "tour_reg_ok"
        if not why:
            STATS["tour_reg"] += 1
            log.info("turnir: ariza %s (%s)", c.uid, n)
            if full:
                tour_full(cur, n)
            b = tour.base() if cur["test"] else None
            if b:                                           # sinov paytida ariza bergan yangi odam haqiqiy turnirga ham yoziladi
                why2, n2, full2 = tour.register(b, u)
                if full2:
                    tour_full(b, n2)
    elif t == "tour_unreg":
        why, ok_key = ("" if tour.unregister(cur, c.uid) else "tour_closed"), "tour_unreg_ok"
    elif t == "tour_ready":
        on = d.get("on") is not False
        why, ok_key = ("" if tour.set_ready(cur, c.uid, on) else "tour_closed"), ("tour_ready_ok" if on else "tour_rest_ok")
    if why:
        c.send({"t": "toast", "key": why, "p": {"n": tour.OPEN_MIN_GAMES}, "ok": False})
    elif why == "":
        c.send({"t": "toast", "key": ok_key, "ok": True})
    c.send(tour_view(c.uid))


def tour_full(t, n):
    """Arizalar kerakli songa yetdi: bot egasiga xabar — sanani belgilash kerak (taklif: eng yaqin shanba)."""
    STATS["tour_full"] += 1
    log.info("turnir: arizalar to'ldi (%s)", n)
    if BOT and ADMIN_ID and not t["test"]:                  # sinov turnirida sana allaqachon qo'yilgan — egasiga «sanani belgilang» kerak emas
        asyncio.ensure_future(tg_tour_open("full", tour.get(t["id"]), {"n": n, "suggest": tour.suggest_date()}))


def tour_open_event(kind, t):
    """Ochiq turnir hodisalari: eslatmalar, boshlanish, raund, yakun (sovrinlar), bekor bo'lish."""
    STATS["tour_" + kind] += 1
    log.info("ochiq turnir %s: %s (raund %s)", t["month"], kind, t["round"])
    tid, extra = t["id"], {}
    regs = {p["uid"] for p in tour.humans(tour.parts(tid))}
    if kind == "round":                                     # raund: faqat ilova ichida xabar (guruh va shaxsiy xabarlar ko'payib ketmasin)
        seats = tour_round(t)
        if seats:
            tour_push("tour_ev_round", {"n": tour.get(tid)["round"]}, only=regs)
        return
    if kind == "finish":
        res = tour.finish(tid)
        if not res:
            return
        kind, extra = "done", res
        for uid in res["prize"]:
            refresh_badge(uid)
    key = "tour_ev_remind" if kind.startswith("remind") else "tour_ev_" + {"start": "ostart", "done": "odone", "skip": "oskip"}.get(kind, kind)
    tour_push(key, {"t": max(0, t["t_start"] - int(time.time()))}, only=None if kind in ("start", "done") and not t["test"] else regs)
    if BOT:
        asyncio.ensure_future(tg_tour_open(kind, tour.get(tid), extra))


async def tg_tour_open(kind, t, extra):
    try:
        import tgbot
        chats = [g["chat_id"] for g in db.groups_all(official=True)] if kind in ("open", "date", "start", "done") and not t["test"] else []
        uids = [ADMIN_ID] if kind == "full" else [] if kind == "open" else [p["uid"] for p in tour.humans(tour.parts(t["id"]))]
        await tgbot.tour_open_note(BOT, kind, t, chats, uids, extra)
    except Exception as e:
        log.warning("ochiq turnir e'loni: %s", e)


def tour_handle(c: Conn, t, d):
    cur, u = tour.current(), db.get_user(c.uid)
    if c.uid in SCHOOL and (t == "tour_reg" or (t == "tour_nom" and d.get("on") is not False)):   # turnirlar kechqurun (20:00 dan keyin)
        c.send({"t": "toast", "key": "mk_tour", "p": {"t": meta.hm((MK or meta.MK_CFG)["night"][0])}, "ok": False})
        return c.send(tour_view(c.uid))
    if t in ("tour_video", "tour_quiz", "tour_reg", "tour_unreg") or (t == "tour_ready" and cur and cur["kind"] == "open"):
        return tour_open_handle(c, t, d, cur, u)
    why = None
    if t == "tour_nom":
        if d.get("on") is False:
            tour.unnominate(cur, c.uid)
        else:
            why = tour.nominate(cur, u, meta.is_pro(u))
    elif t == "tour_vote":
        try:
            why = tour.vote(cur, u, int(d.get("id") or 0))
        except (TypeError, ValueError):
            why = "tour_closed"
    elif t == "tour_ready":
        why = "" if tour.check_in(cur, c.uid) else "tour_closed"
    elif t == "tour_watch":                                 # ketayotgan turnir stolini tomosha qilish
        r = rooms.get(str(d.get("code") or ""))
        if r is not None and r.mode == "tour" and c.room is not r and c.uid in r.players and r.phase != "over":
            return tour_rejoin(c, r)                        # o'zining turnir stoli
        if r is not None and r.mode == "tour" and c.room is not r and not seat_of(c.uid, live=True):
            if c.room is not None:
                c.room.leave(c, True)
            r.join(c)
        return
    if why:
        c.send({"t": "toast", "key": why, "p": {"n": tour.NOM_GAMES, "v": tour.VOTE_GAMES}, "ok": False})
    elif why == "":
        c.send({"t": "toast", "key": {"tour_nom": "tour_nom_ok", "tour_vote": "tour_vote_ok", "tour_ready": "tour_ready_ok"}[t], "ok": True})
    c.send(tour_view(c.uid))


def tour_event(kind, t):
    """tour.tick() hodisasi: bosqich almashdi — e'lon; 'round' — stollarni ochish; 'finish' — yakun va sovrinlar."""
    if t["kind"] == "open":
        return tour_open_event(kind, t)
    STATS["tour_" + kind] += 1
    log.info("turnir %s: %s (raund %s)", t["month"], kind, t["round"])
    extra = {}
    if kind == "round":
        seats = tour_round(t)
        if not seats:
            return
        t = tour.get(t["id"])
        extra = {"round": t["round"], "uids": [u for _, us in seats for u in us], "tables": len(seats)}
    elif kind == "finish":
        res = tour.finish(t["id"])
        if not res:
            return
        kind, extra = "done", {"table": res["table"]}
        for r in res["table"]:
            if r["gems"]:
                refresh_badge(r["uid"])
        for uid in res["fans"]:
            refresh_badge(uid)
    elif kind == "lock":
        extra = {"uids": [p["uid"] for p in tour.parts(t["id"])]}
    tour_push("tour_ev_" + kind, {"n": extra.get("round", 0)})
    if BOT:
        asyncio.ensure_future(tg_tour(kind, t, extra))


async def tg_tour(kind, t, extra):
    try:
        import tgbot
        chats = [g["chat_id"] for g in db.groups_all(official=True)]
        await tgbot.tour_note(BOT, kind, t, chats, extra, tour.parts(t["id"]) if kind in ("lock", "round", "done", "start") else [])
    except Exception as e:
        log.warning("turnir e'loni: %s", e)


def tour_round(t):
    """Yangi raund: vakillar aralashtirilib stollarga o'tqaziladi va o'yin darhol boshlanadi (navbat va sanoqsiz). [(kod, [uid…])]."""
    def codes_for(tables):
        out = []
        for _ in tables:
            code = None
            while not code or code in rooms or code in out:
                code = "T" + "".join(random.choice(CODE_ABC) for _ in range(4))
            out.append(code)
        return out
    seats = tour.round_begin(t["id"], codes_for)
    if not seats:
        return None
    rnd = tour.get(t["id"])["round"]
    info = {p["uid"]: p for p in tour.parts(t["id"])}
    for code, uids in seats:
        r = rooms[code] = Room(code, title=f"🏆 {rnd}", mode="tour")
        r.tour = t["id"]
        r.telo = {uid: info[uid]["elo"] for uid in uids if uid in info}
        r.thide = tour.HIDE and t["kind"] == "open"         # ochiq turnir natijalari yakungacha yashirin: stolda ochkolar ko'rinmaydi
        for uid in uids:
            if uid < 0:                                     # sinov boti (turnir ishtirokchisi sifatida — ochkosi ham hisoblanadi)
                add_bot(r, uid, info.get(uid, {}).get("name"))
                continue
            c = next(iter(online.get(uid, ())), None)
            if c is not None:
                if c.room is not None:
                    c.room.leave(c, True)
                old = seat_of(uid)
                if old is not None:
                    vacate(old, uid)
                r.join(c)
            if uid not in r.players:                        # hozir ilovada emas: joyi band, kirsa — o'z stoliga tushadi
                u = db.get_user(uid) or {}
                pro, tier = meta.badge(u)
                r.players[uid] = P(uid, u.get("name") or str(uid), "", look=cosmetics.sanitize(db.get_look(uid) or cosmetics.random_look(uid), db.wearable_cos(uid)),
                                   lvl=meta.lvl_info(u.get("xp") or 0)[0], pro=pro, tier=tier, say=(db.get_say(uid) or ("",))[0] or "")
        r.phase = "roles"
        r.task = asyncio.create_task(run_game(r))
        r.sync()
    return seats


def tour_game_over(room: Room, w):
    """Turnir stolidagi o'yin tugadi: turnir Elo'si yangilanadi; raundning hamma stoli tugagan bo'lsa — tanaffus boshlanadi."""
    tid, tr = getattr(room, "tour", 0), getattr(room, "track", {})
    deltas, done = tour.game_done(tid, room.code, [{"uid": p.uid, "role0": tr.get(p.uid, {}).get("role0", p.role), "quit": p.quit,
                                                    "track": tr.get(p.uid)} for p in room.players.values()], w)
    cur = {p["uid"]: p["elo"] for p in tour.parts(tid)}
    for uid, dlt in deltas.items():
        if uid > 0:
            room.results.setdefault(uid, {})["tour"] = {"d": dlt, "v": cur.get(uid, elo.START)}
    room.telo = {uid: cur.get(uid, v) for uid, v in getattr(room, "telo", {}).items()}     # ismlar yonidagi ochko — yangisi
    if done:
        t = tour.get(tid)
        tour_push("tour_ev_rdone", {"n": t["round"]})
        if BOT:
            asyncio.ensure_future(tg_tour("rdone", t, {"round": t["round"]}))


tour.ONLINE = lambda uid: uid in online                 # ochiq turnir raundiga faqat hozir ilovada bo'lganlar o'tqaziladi
tour.BUSY = lambda uid: in_game(uid)                    # oddiy stolda tirik o'ynayotgan — o'yini tugagach keyingi raundga


async def tour_loop():
    """Turnir jadvali: har TOUR_TICK soniyada bosqichlarni tekshiradi (holat bazada — restartdan keyin davom etadi)."""
    try:
        tour.con()
        if tour.recover():
            log.info("turnir: uzilgan raund hisoblanmadi, navbatdagisi boshlanadi")
    except Exception:
        log.exception("turnir tiklash")
    while True:
        await asyncio.sleep(TOUR_TICK)
        try:
            for kind, t in tour.tick(auto=TOUR_ON):
                tour_event(kind, t)
        except Exception:
            log.exception("turnir jadvali")


OWNER_LINK = E("OWNER_LINK", "")                 # «Adminge jazıw» tugmasi (Prime/olmosni Stars'siz olmoqchi bo'lganlar uchun); bo'sh bo'lsa — egasining @username'i


async def owner_link():
    global OWNER_LINK
    if OWNER_LINK or not (BOT and ADMIN_ID):
        return
    try:
        ch = await BOT.get_chat(ADMIN_ID)
        if ch.username:
            OWNER_LINK = "https://t.me/" + ch.username
    except Exception as e:
        log.warning("egasi havolasi: %s", e)


async def send_invoice(c: Conn, kind, arg, buy):
    try:
        import tgbot
        url = await tgbot.invoice_link(BOT, c.uid, kind, arg, buy, c.lang)
        c.send({"t": "invoice", "url": url})
    except Exception as e:
        log.warning("invoice: %s", e)
        c.send({"t": "toast", "key": "pay_off", "ok": False})


async def tg_invite(fid, name, code):
    try:
        import tgbot
        await tgbot.invite(BOT, fid, name, code)
    except Exception as e:
        log.warning("taklif: %s", e)


async def tg_report(who, whom, lines, why="other"):
    try:
        import tgbot
        await tgbot.report(BOT, ADMIN_ID, who, whom, lines, why)
        for m in sorted(meta.mods() - {who[0], whom[0], ADMIN_ID}):   # yordamchilarga ham — chetlatish tugmalari bilan
            try:
                await tgbot.report_mod(BOT, m, who, whom, lines, why)
            except Exception as e:
                log.warning("shikoyat yordamchiga %s: %s", m, e)
    except Exception as e:
        log.warning("shikoyat: %s", e)


# ---------------------------------------------------------------- ovoz tekshiruvi (voicecheck.py; Nauka 29.11.2026)
# Shikoyat tushganda o'sha odamning oxirgi nutqi ASR bilan matnga aylantiriladi va so'kinish ro'yxati bilan solishtiriladi. Bot egasiga matn,
# kesilgan bo'laklar (ovoz) va «ban» tugmalari boradi; qarorni FAQAT u qiladi. Avtomatik — faqat yengil chora: bir o'yinda VC_MUTE_REPORTS
# xil odam shikoyat qilgan va ovozida so'kinish topilgan bo'lsa — mikrofoni shu o'yin oxirigacha o'chadi.
VC_MUTE_REPORTS = int(E("VC_MUTE_REPORTS", "2"))
VC_LIVE = {}                                            # uid → {"cid", "room", "gen", "rep": {shikoyatchilar}, "hits": None|bool, "t"}


def voice_report(room, who, q, why, lines):
    """Shikoyat tushdi: tekshiruv boshlanadi (o'sha o'yinda o'sha odamga yana shikoyat tushsa — mavjud tekshiruvga qo'shiladi)."""
    if not voicecheck.ON or q.bot or q.uid == ADMIN_ID:
        return None
    v, t = VC_LIVE.get(q.uid), time.time()
    if v and v["room"] is room and v["gen"] == room.gen and t - v["t"] < 900:
        if who not in v["rep"]:
            v["rep"].add(who)
            voicecheck.update(v["cid"], reporters=sorted(v["rep"]))
            voice_mute(v, q.uid)
        return v["cid"]
    thits = voicecheck.find_text(lines)
    cid = voicecheck.create(q.uid, q.name, room.code, why, {who}, voicecheck.speech_sec(q.uid))
    v = VC_LIVE[q.uid] = {"cid": cid, "room": room, "gen": room.gen, "rep": {who}, "hits": None, "t": t}
    v["task"] = asyncio.create_task(voice_run(v, q.uid, voicecheck.clip(q.uid), thits))
    STATS["vc_checks"] += 1
    return cid


async def voice_run(v, uid, ul, thits):
    cid, hits, cut = v["cid"], [], None
    try:
        if len(ul) >= voicecheck.SR:                         # kamida 1 soniya nutq
            voicecheck.save(cid, "ul", ul)
            res = await voicecheck.asr(ul)
            hits = voicecheck.find(res.get("words") or [])
            if hits:
                cut = await voicecheck.ogg(ul, voicecheck.segs(hits, res.get("dur") or len(ul) / voicecheck.SR))
                voicecheck.save(cid, "cut.ogg", cut)
            voicecheck.update(cid, state="done", text=res.get("text") or "", hits=hits, thits=thits, ms=res.get("ms"))
        else:
            voicecheck.update(cid, state="nospeech", thits=thits)
    except Exception as e:
        log.warning("ovoz tekshiruvi #%s: %s", cid, e)
        voicecheck.update(cid, state="fail", thits=thits)
        STATS["vc_fail"] += 1
    v["hits"] = any(not h.get("weak") for h in hits)     # gumonli so'zlar (ASR oddiy so'zni ham shunday yozishi mumkin) mikrofonni o'chirmaydi
    if hits:
        STATS["vc_hits"] += 1
    log.info("ovoz tekshiruvi #%s: %s — so'kinish %d, chatda %d", cid, uid, len(hits), len(thits))
    voice_mute(v, uid)
    d = voicecheck.get(cid)
    if BOT and ADMIN_ID and d and (d["state"] != "nospeech" or thits):
        try:
            import tgbot
            await tgbot.voice_note(BOT, ADMIN_ID, d, cut)
        except Exception as e:
            log.warning("ovoz tekshiruvi xabari #%s: %s", cid, e)


def voice_mute(v, uid):
    """Yengil avtomatik chora: shu o'yinda VC_MUTE_REPORTS xil odam shikoyat qilgan va ovozida so'kinish topilgan — mikrofon o'yin oxirigacha o'chadi."""
    room = v["room"]
    if not v["hits"] or len(v["rep"]) < VC_MUTE_REPORTS or room.gen != v["gen"] or room.phase in ("lobby", "over") or uid in room.muted:
        return False
    p = room.players.get(uid)
    if not p:
        return False
    room.muted.add(uid)
    room.say("ev_vc_muted", p=room.tag(p))
    for o in p.conns:
        o.send({"t": "toast", "key": "vc_muted", "ok": False})
    voicecheck.update(v["cid"], muted=1)
    STATS["vc_muted"] += 1
    log.info("ovoz tekshiruvi #%s: %s mikrofoni o'yin oxirigacha o'chirildi", v["cid"], uid)
    room.sync()
    return True


async def voice_act(cid, act, bot=None):
    """Bot egasining qarori (tgbot tugmasi): '1'/'7'/'30' — shuncha kunga ban, '0' — butunlay, 'x' — ban yo'q, 'f' — to'liq ovozni yuborish.
    Natija — egasiga ko'rsatiladigan qisqa matn."""
    d, bot = voicecheck.get(cid), bot or BOT
    if not d:
        return "Tabılmadı"
    uid = d["whom"]
    if act == "f":
        full = voicecheck.load(cid, "full.ogg")
        if full is None:
            ul = voicecheck.load(cid, "ul")
            if not ul:
                return "Dawıs saqlanbaǵan (yamasa óshirilgen)"
            full = await voicecheck.ogg(ul)
            voicecheck.save(cid, "full.ogg", full)
        if bot and ADMIN_ID:
            await bot.send_voice(ADMIN_ID, full, caption=f"🎧 #{cid} — {d['name']} ({d['speech']:.0f} s)")
        return ""
    if act not in ("0", "1", "7", "30", "x"):
        return ""
    if d["verdict"]:
        return "Sheshim burın qabıl etilgen: " + d["verdict"]
    if act == "x":
        voicecheck.update(cid, verdict="ok", vts=int(time.time()))
        return "✅ Ban joq"
    days = int(act)
    if uid == ADMIN_ID:
        return "Ózińizdi shetlete almaysız"
    db.ban(uid, f"dawıs #{cid}: sókiniw", days)
    voicecheck.update(cid, verdict=f"ban {days} kún" if days else "ban máńgi", vts=int(time.time()))
    on_ban(uid)
    STATS["vc_ban"] += 1
    if bot:
        try:
            import tgbot
            await tgbot.voice_ban_dm(bot, uid, days, db.ban_until(uid), voicecheck.load(cid, "cut.ogg"))
        except Exception as e:
            log.warning("ban xabari %s: %s", uid, e)
    return f"🚫 Shetletildi: {days} kún" if days else "⛔ Pútkilley shetletildi"


async def voice_loop():
    """Har 30 daqiqada: eski ovoz fayllarini o'chirish, xotiradagi eski nutqni tozalash."""
    while True:
        await asyncio.sleep(1800)
        try:
            voicecheck.cleanup()
            voicecheck.prune()
            t = time.time()
            for uid in [u for u, v in VC_LIVE.items() if t - v["t"] > 3600]:
                VC_LIVE.pop(uid, None)
        except Exception:
            log.exception("ovoz tekshiruvi tozalash")


MOD_LOG: dict[int, list] = {}              # yordamchi → oxirgi soatdagi chetlatishlari vaqti (meta.MOD_MAX_H)


def mod_ban(actor, uid, days, why=""):
    """Yordamchi (yoki egasi) o'yinchini days kunga chetlatadi (kasr ham: daqiqa, soat; yordamchi — 1 oygacha, egasi — 10 yilgacha);
    days=0 — muddatli chetlatishni olib tashlaydi.
    Yordamchi: egasini, boshqa yordamchini va o'zini chetlata olmaydi; butunlay chetlatilganga tegmaydi; soatiga MOD_MAX_H tadan ko'p emas.
    Chetlatilgan odam stoldan chiqariladi (on_ban), botdan xabar oladi; yordamchi qilgan har ishi egasiga yoziladi.
    Natija: {'ok': bool, 'key': ilovadagi xabar kaliti, 'until': tugash vaqti (chetlatilganda)}."""
    owner = bool(ADMIN_ID) and actor == ADMIN_ID
    if not owner and actor not in meta.mods():
        return {"ok": False, "key": "mod_no_rights"}
    if days < 0 or not db.get_user(uid):
        return {"ok": False, "key": "mod_no_target"}
    if uid == actor or uid == ADMIN_ID or (uid in meta.mods() and not owner):
        return {"ok": False, "key": "mod_no_target"}
    if days and not 1 / 1440 - 1e-9 <= days <= (meta.OWNER_MAX_DAYS if owner else meta.MOD_MAX_DAYS):   # 1 daqiqadan; yordamchi — 1 oygacha
        return {"ok": False, "key": "mod_no_long"}
    cur = db.ban_until(uid)
    if cur == 0 and not owner:                              # butunlay chetlatilgan — faqat egasi o'zgartiradi
        return {"ok": False, "key": "mod_no_perm"}
    if days == 0:
        if cur is None:
            return {"ok": False, "key": "mod_no_target"}
        db.unban(uid)
        STATS["mod_unban"] += 1
        log.info("yordamchi %s: %s qaytarildi", actor, uid)
        if BOT and not owner:
            asyncio.ensure_future(tg_mod("unban", actor, uid, 0, 0))
        return {"ok": True, "key": "mod_unban_ok"}
    if not owner:
        t0 = time.time()
        recent = MOD_LOG.setdefault(actor, [])
        recent[:] = [x for x in recent if t0 - x < 3600]
        if len(recent) >= meta.MOD_MAX_H:
            return {"ok": False, "key": "mod_no_many"}
        recent.append(t0)
    db.ban(uid, (f"yordamchi {actor}" if not owner else "egasi") + (f": {why}" if why else ""), days)
    until = db.ban_until(uid) or 0
    STATS["mod_ban"] += 1
    log.info("yordamchi %s: %s ni %s kunga chetlatdi", actor, uid, days)
    on_ban(uid)
    if BOT:
        asyncio.ensure_future(tg_mod("ban", actor, uid, days, until, notify_owner=not owner))
    return {"ok": True, "key": "mod_ok", "until": until}


async def tg_mod(kind, actor, uid, days, until, notify_owner=True):
    try:
        import tgbot
        await tgbot.mod_note(BOT, kind, actor, uid, days, until, ADMIN_ID if notify_owner else 0)
    except Exception as e:
        log.warning("yordamchi xabari %s: %s", uid, e)


def on_ban(uid):
    """Chetlatilgan odamning ochiq ulanishlari yopiladi (tgbot chaqiradi)."""
    for c in list(online.get(uid, ())):
        if c.room:
            c.room.leave(c, True)
        c.send({"t": "err", "key": "err_ban"})
        asyncio.get_running_loop().call_later(0.3, lambda ws=c.ws: asyncio.create_task(ws.close()))


def live_stats():
    """Bot egasi uchun hozirgi holat (/admin)."""
    run = [r for r in rooms.values() if r.phase not in ("lobby", "over")]
    return {"online": len(online), "tables": len(rooms), "games": len(run),
            "playing": sum(1 for r in run for p in r.players.values() if not p.bot and p.conns),
            "waiting": sum(len(r.spect) for r in rooms.values()), "reports": STATS["reports"], "since": STARTED}


PHASE_TXT = {"lobby": "jıynalıp atır", "over": "oyın pitti", "roles": "roller tarqatılıp atır", "night": "tún", "day": "kúndiz",
             "vote": "dawıs beriw", "defense": "aqlanıw", "hunter": "ańshı oǵı"}


def room_label(r):
    """Stolning statistika sahifasidagi nomi (yopiq stolning nomi ko'rsatilmaydi)."""
    return (r.title or regions.title(r.code)) if r.public else "Jabıq stol"


def stats_people():
    """Hozir onlayn odamlar: o'yindagi ismi, rayoni, qayerda ekani (id, havola, telefon yo'q). Faqat bot egasining statistika sahifasi uchun."""
    dist, out = db.districts_of(online), []
    for uid, cs in online.items():
        c = (next((x for x in cs if x.room and not x.spect), None) or next((x for x in cs if x.room), None) or next(iter(cs), None))
        if c is None:
            continue
        r = c.room
        if r is None:
            st = "home"
        elif c.spect:
            st = "watch"
        else:
            p = r.players.get(uid)
            st = "play" if r.phase not in ("lobby", "over") and p and not p.left else "seat"
        out.append({"n": str(c.name or "")[:40], "d": dist.get(uid, 0), "w": room_label(r) if r else "", "s": st})
    order = {"play": 0, "seat": 1, "watch": 2, "home": 3}
    return sorted(out, key=lambda x: (order[x["s"]], x["w"], x["n"].lower()))


def stats_live():
    """Statistika sahifasi uchun hozirgi holat: onlayn, kim qayerda, stollar (kimlar o'tirgani bilan), kalitlar, server hisoblagichlari."""
    lv, tabs = live_stats(), []
    for r in sorted(rooms.values(), key=lambda r: r.code):
        hum = [p for p in r.players.values() if not p.bot and not p.left]
        kind, dd = stats._table(r.code)
        tabs.append({"title": room_label(r), "phase": PHASE_TXT.get(r.phase, r.phase),
                     "run": r.phase not in ("lobby", "over"), "day": r.day, "humans": len(hum), "here": sum(1 for p in hum if p.conns),
                     "bots": sum(1 for p in r.players.values() if p.bot), "spect": len(r.spect), "practice": bool(r.practice),
                     "kind": kind if r.public else "closed", "d": dd if r.public else 0,
                     "names": sorted((str(p.name or "")[:40] for p in hum if p.conns), key=str.lower)})
    seated = sum(t["here"] for t in tabs if not t["run"])
    main_app = False
    if BOT:
        import tgbot
        main_app = bool(tgbot.CFG.get("main_app"))          # ?startapp= havolasi ishlaydimi (asosiy Mini App sozlangan)
    return dict(lv, rooms=tabs, people=stats_people(), seated=seated, ver=web_ver(), bot=bool(BOT),
                botname=(getattr(BOT, "username", "") or "") if BOT else "", main_app=main_app,
                counters={k: v for k, v in sorted(STATS.items()) if not k.startswith("dbg_")},
                flags={"ONE_TABLE": int(ONE_TABLE), "COMMON_DISTRICTS": ",".join(map(str, sorted(COMMON_DISTRICTS))) or "—",
                       "HOME_DISTRICT": int(HOME_DISTRICT), "NEED_DISTRICT": int(NEED_DISTRICT), "NEED_GROUP": int(NEED_GROUP), "NEED_START": int(NEED_START),
                       "PAY_MODE": PAY_MODE, "PRIME_GAME": int(PRIME_ON), "PRIME_MIN": PRIME_MIN, "TOUR": int(TOUR_ON),
                       "RESUME": int(RESUME), "MIN_PLAYERS": MIN_PLAYERS})


def on_paid(uid, g, stars):
    """Telegram to'lovi tasdiqlangach (tgbot chaqiradi): ochiq ulanishlarga xabar va yangi holat."""
    STATS["paid"] += 1
    u = db.get_user(uid)
    for o in online.get(uid, ()):
        key, p = (("pay_ok", {"n": g["coins"]}) if "coins" in g else ("pro_ok", {"d": g["pro"]}) if "pro" in g
                  else ("gems_ok", {"n": g["gems"]}) if "gems" in g else ("buy_ok", {}))
        o.send({"t": "toast", "key": key, "p": p, "ok": True})
    refresh_badge(uid, u)


def refresh_badge(uid, u=None):
    """Prime yoki daraja o'zgardi (to'lov, bot egasi berdi): ochiq ulanishlarga yangi profil, stolda o'tirgan bo'lsa — belgisi yangilanadi."""
    _sup["t"] = 0.0
    pro, tier = meta.badge(u or db.get_user(uid))
    look = cosmetics.sanitize(db.get_look(uid) or cosmetics.random_look(uid), db.wearable_cos(uid))   # Prime buyumlari: yoqildi — qaytadi, tugadi — yechiladi
    for o in online.get(uid, ()):
        o.pro, o.tier, changed = pro, tier, o.look != look
        o.look = look
        o.send(profile(uid))
        if changed:
            o.send({"t": "look", "look": look})
        pl = o.room.players.get(uid) if o.room else None
        if pl and ((pl.pro, pl.tier) != (pro, tier) or pl.look != look):
            pl.pro, pl.tier, pl.look = pro, tier, look
            o.room.sync()


def give_manual(uid, kind, amount, note="", paid=False):
    """Bot egasi Prime, olmos yoki tanga beradi / qaytarib oladi (panel yoki /prime, /almaz, /tenge). O'yinchiga ilovada va botdan xabar boradi."""
    res = meta.give(uid, kind, amount, note, paid)
    if res is None:
        return None
    STATS["grants"] += 1
    log.info("berildi: %s %s %+d (%s)%s", uid, kind, amount, note or "-", " sotildi" if paid else "")
    refresh_badge(uid)
    if amount > 0:
        key, p = ("gift_prime", {"d": amount}) if kind == "prime" else ("gift_gems" if kind == "gems" else "gift_coins", {"n": amount})
        for o in online.get(uid, ()):
            o.send({"t": "toast", "key": key, "p": p, "ok": True})
        if BOT:
            asyncio.ensure_future(tg_gift(uid, kind, amount, res))
    return res


def aksiya_manual(uid, note=""):
    """Bot egasi aksiyani berdi (panel yoki /aksiya): to'plam, o'yinchiga ilovada va botdan xabar."""
    res = meta.aksiya_give(uid, note)
    if res is None:
        return None
    STATS["aksiya"] += 1
    log.info("aksiya berildi: %s", uid)
    refresh_badge(uid)
    for o in online.get(uid, ()):
        o.send({"t": "toast", "key": "aks_got", "p": {"n": res["picks"]}, "ok": True})
        o.send(profile(uid))
    if BOT:
        asyncio.ensure_future(tg_aks(uid, res))
    return res


async def tg_aks(uid, res):
    try:
        import tgbot
        await tgbot.aksiya_got(BOT, uid, res)
    except Exception as e:
        log.warning("aksiya xabari %s: %s", uid, e)


def aks_view():
    """Aksiya ko'rinishi (meta.aksiya_view) + bot nomi: ilovadagi «Chekti botqa jiberiw» tugmasi bot chatini ochadi."""
    v = meta.aksiya_view()
    if v:
        v["bot"] = (getattr(BOT, "username", "") or "") if BOT else E("BOT_NAME", "")
    return v


async def aks_lead(uid, name):
    """O'yinchi «Aksiyanı alıw» ni bosdi — bot egasiga xabar: kim, narx va berish buyrug'i."""
    if not (BOT and ADMIN_ID):
        return
    import tgbot, html as H
    u = db.get_user(uid) or {}
    who = H.escape(name or str(uid)) + (f" (@{H.escape(u['username'])})" if u.get("username") else "")
    a = meta.AKSIYA
    how = (f"Chek botqa keledi — astındaǵı «🎉 Aksiya beriw» túymesi menen beresiz (yamasa <code>/aksiya {uid}</code>)" if meta.AKS_CARD
           else f"Tólegennen keyin: <code>/aksiya {uid}</code>")
    try:
        await tgbot.send(BOT, ADMIN_ID, (f"🎉 <b>Aksiya soraw</b>\n{who}, ID <code>{uid}</code>\n{a['som']:,} sum — {a['days']} kún Prime, "
                                        f"💰 {a['coins']:,}, 💎 {a['gems']}, 🎄 {a['picks']} kiyim").replace(",", " ") + "\n\n" + how)
    except Exception as e:
        log.warning("aksiya so'rovi egasiga bormadi: %s", type(e).__name__)


def ref_notify(uid, friend):
    """Chaqirgan do'sti kerakli o'yinlarni o'ynadi va mukofot berildi (meta.ref_reward): ochiq ilovada hisob va belgi yangilanadi, xabar boradi."""
    STATS["ref"] += 1
    log.info("taklif mukofoti: %s", uid)
    refresh_badge(uid)
    p = {"p": friend, "n": meta.REF_GAMES, "c": meta.REF_COINS, "g": meta.REF_GEMS, "d": meta.REF_PRIME}
    for o in online.get(uid, ()):
        o.send({"t": "toast", "key": "ref_got", "p": p, "ok": True})
    if BOT:
        asyncio.ensure_future(tg_ref(uid, friend))


async def tg_ref(uid, friend):
    try:
        import tgbot
        await tgbot.ref_got(BOT, uid, friend, meta.REF_COINS, meta.REF_GEMS, meta.REF_PRIME)
    except Exception as e:
        log.warning("taklif xabari %s: %s", uid, e)


async def tg_gift(uid, kind, amount, res):
    try:
        import tgbot
        await tgbot.granted(BOT, uid, kind, amount, res)
    except Exception as e:
        log.warning("sovg'a xabari %s: %s", uid, e)


# ---------------------------------------------------------------- bot egasi paneli (ilova ichida; har so'rovda egasi ekani tekshiriladi)
def adm_brief(uid, name, u=None):
    u = u or db.get_user(uid) or {}
    return {"id": uid, "name": name or u.get("name") or str(uid), "username": u.get("username") or "",
            "pro": max(0, int((u.get("pro_until") or 0) - time.time())), "gems": db.gems(uid), "tier": meta.tier(u.get("donated")),
            "on": uid in online}


def adm_user(uid):
    u = db.get_user(uid)
    if not u:
        return None
    g, w, _, _ = db.user_stats(uid)
    d = u.get("district") or 0
    return dict(adm_brief(uid, u["name"], u), elo=u.get("elo") or 1000, elo_n=u.get("elo_n") or 0, coins=db.coins(uid), donated=u.get("donated") or 0, district=regions.name(d), rating=u["rating"],
                games=g, wins=w, last_day=u["last_day"] or "", banned=db.is_banned(uid), limit=limit_of(uid),
                log=[[ts, kind, amount, note or "", paid] for ts, _, _, kind, amount, note, paid, _ in db.grants_list(8, uid)])


def adm_income():
    d = datetime.date.today().replace(day=1)
    n, stars, sold_n, sold, gifts = db.income(int(time.mktime(d.timetuple())))
    return {"pay_n": n, "stars": stars, "sold_n": sold_n, "sold": sold, "gifts": gifts}


def adm_handle(c: Conn, t, d):
    def num(k):
        try:
            return int(d.get(k) or 0)
        except (TypeError, ValueError):
            return 0
    if t == "adm_stat":
        tnow = int(time.time())
        cnt = db.district_counts()
        c.send({"t": "adm_stat", "online": len(online), "users": db.admin_stats(meta.today(), tnow)["users"], "prime": len(db.prime_list()),
                "soon": len(db.prime_list(tnow + 7 * 86400)), "income": adm_income(),
                "districts": [[n, cnt.get(k, 0)] for k, n in regions.DISTRICTS.items() if cnt.get(k)],
                "nodist": sum(v for k, v in cnt.items() if k not in regions.DISTRICTS),
                "groups": [len(db.groups_all(official=True)), len(db.groups_all(official=False))],
                "reports": sum(1 for r in db.reports_list(50) if not r[7]), "elo": list(db.elo_summary())})
    elif t == "adm_find":
        q = str(d.get("q") or "").strip()[:2000]
        toks = [x for x in re.split(r"[\s,;]+", q) if x]
        many = len(toks) > 1 and all(x.startswith("@") or x.lstrip("-").isdigit() for x in toks)   # ro'yxat: id va @username'lar
        rows, miss, seen = [], [], set()
        for x in (toks[:100] if many else [q] if q else []):
            got = db.find_user(x, 20)
            if not got:
                miss.append(x)
            for uid, name in got:
                if uid not in seen:
                    seen.add(uid)
                    rows.append(adm_brief(uid, name))
        c.send({"t": "adm_list", "kind": "find", "rows": rows, "miss": miss[:30]})
    elif t == "adm_prime":
        c.send({"t": "adm_list", "kind": "prime", "rows": [adm_brief(uid, name) for uid, name, _ in db.prime_list()], "miss": []})
    elif t == "adm_user":
        c.send({"t": "adm_user", "u": adm_user(num("id"))})
    elif t == "adm_give":
        ids = d.get("ids") if isinstance(d.get("ids"), list) else [d.get("id")]
        kind, amount, note, paid, ok = str(d.get("kind")), num("amount"), str(d.get("note") or "")[:120], bool(d.get("paid")), 0
        for x in ids[:200]:
            try:
                ok += give_manual(int(x), kind, amount, note, paid) is not None
            except (TypeError, ValueError):
                pass
        c.send({"t": "toast", "key": "adm_done" if ok else "adm_fail", "p": {"n": ok}, "ok": bool(ok)})
        if len(ids) == 1 and ok:
            c.send({"t": "adm_user", "u": adm_user(int(ids[0]))})
    elif t == "adm_aksiya":                                 # aksiya to'plami berildi (to'lovdan keyin)
        uid = num("id")
        ok = uid and aksiya_manual(uid) is not None
        c.send({"t": "toast", "key": "adm_done" if ok else "adm_fail", "p": {"n": 1 if ok else 0}, "ok": bool(ok)})
        if ok:
            c.send({"t": "adm_user", "u": adm_user(uid)})
    elif t == "adm_log":
        c.send({"t": "adm_log", "income": adm_income(),
                "rows": [[ts, uid, name or str(uid), kind, amount, note or "", paid] for ts, uid, name, kind, amount, note, paid, _ in db.grants_list(60)]})
    elif t == "adm_remind":
        rows = db.prime_list(int(time.time()) + 7 * 86400)
        if BOT and rows:
            asyncio.ensure_future(tg_remind(rows))
        c.send({"t": "toast", "key": "adm_done", "p": {"n": len(rows) if BOT else 0}, "ok": bool(BOT and rows)})
    elif t == "adm_reports":
        c.send({"t": "adm_reports", "rows": [[rid, ts, who or "", whom, name or str(whom), why, lines or "", done, n, bool(ban)]
                                             for rid, ts, who, whom, name, why, lines, done, n, ban in db.reports_list(30)]})
    elif t == "adm_ban":
        uid, on = num("id"), bool(d.get("on"))
        if uid and uid != ADMIN_ID:
            if on:
                db.ban(uid, str(d.get("note") or "panel")[:200])
                on_ban(uid)
            else:
                db.unban(uid)
            if num("rid"):
                db.report_done(num("rid"))
            c.send({"t": "toast", "key": "adm_done", "p": {"n": 1}, "ok": True})
            c.send({"t": "adm_user", "u": adm_user(uid)})
    elif t == "adm_limit":                                  # kunlik o'yin vaqti cheklovi: mins — kuniga necha daqiqa (0 — olib tashlash), why — sababi
        uid, mins = num("id"), max(0, min(num("mins"), 1440))
        if uid and uid != ADMIN_ID and db.get_user(uid):
            why = str(d.get("why") or "")
            db.set_limit(uid, mins, why if why in LIMIT_WHY else "")
            limits_load()
            st = limit_of(uid)
            for o in list(online.get(uid, ())):             # o'yinchining ochiq ilovasi darhol biladi (vaqti tugagan bo'lsa — keyingi tekshiruvda turadi)
                if not st:
                    o.send({"t": "limit", "mins": 0})
                else:
                    limit_msg(o, dict(st, over=bool(st.get("mk") and st["mk"]["blk"])), hello=True)
                o.send(profile(uid))
            STATS["limit_set"] += 1
            c.send({"t": "toast", "key": "adm_done", "p": {"n": 1}, "ok": True})
            c.send({"t": "adm_user", "u": adm_user(uid)})
    elif t == "adm_mk_out":                                 # mektep rejimidan chiqarish (panel)
        uid = num("id")
        if uid and school_leave_manual(uid):
            c.send({"t": "toast", "key": "adm_done", "p": {"n": 1}, "ok": True})
        if uid and db.get_user(uid):
            c.send({"t": "adm_user", "u": adm_user(uid)})
    elif t == "adm_rdone":
        db.report_done(num("rid"))
    elif t == "adm_bday":                                   # stoldagi o'yinchini tug'ilgan kuni bilan tabriklash: shu stoldagi hammaga tort, sharlar, kuy
        room, uid = c.room, num("id")
        if room is not None and now() - getattr(room, "bday_t", 0.0) > 6:
            q = room.players.get(uid)
            name = q.name if q else next((o.name for o in room.spect if o.uid == uid), None)
            if name and not (q and q.bot):
                room.bday_t = now()
                tag, gift = room.tag(q) if q else name, None
                if d.get("gift"):                           # sovg'a hammaning ko'z oldida beriladi; bir o'yinchiga yiliga bir marta
                    if any(r[5] == BDAY_NOTE and r[0] > time.time() - 300 * 86400 for r in db.grants_list(40, uid)):
                        c.send({"t": "toast", "key": "bday_had", "ok": False})
                    elif all(meta.give(uid, kind, n, BDAY_NOTE) is not None for kind, n in BDAY_GIFT):
                        gift = dict(BDAY_GIFT)
                        refresh_badge(uid)
                        STATS["bday_gift"] += 1
                        log.info("tug'ilgan kun sovg'asi: %s", uid)
                room.say("ev_bday", p=tag, uid=uid)
                if gift:
                    room.say("ev_bday_gift", p=tag, c=gift["coins"], g=gift["gems"], d=gift["prime"])
                for o in [o for x in room.players.values() for o in x.conns] + list(room.spect):
                    o.send({"t": "bday", "uid": uid, "name": name, "gift": gift})
                STATS["bday"] += 1
    elif t == "adm_idea":                                   # o'yinga g'oya bergan o'yinchiga rahmat: shu stoldagi hammada chiroq yonadi, rol belgilari
        room, uid = c.room, num("id")                       # tasmaga uchadi, ixtiyoriy sovg'a; o'yinchi rollar tasmasining muallifi sifatida yoziladi
        if room is not None and now() - getattr(room, "bday_t", 0.0) > 6:
            q = room.players.get(uid)
            name = q.name if q else next((o.name for o in room.spect if o.uid == uid), None)
            if name and not (q and q.bot):
                room.bday_t = now()
                tag, gift = room.tag(q) if q else name, None
                if d.get("gift"):                           # sovg'a hammaning ko'z oldida beriladi; bir o'yinchiga sutkada bir marta
                    if any(r[5] == IDEA_NOTE and r[0] > time.time() - 86400 for r in db.grants_list(40, uid)):
                        c.send({"t": "toast", "key": "idea_had", "ok": False})
                    elif all(meta.give(uid, kind, n, IDEA_NOTE) is not None for kind, n in IDEA_GIFT):
                        gift = dict(IDEA_GIFT)
                        refresh_badge(uid)
                        STATS["idea_gift"] += 1
                        log.info("g'oya sovg'asi: %s", uid)
                idea_name((uid, name))
                room.say("ev_idea", p=tag, uid=uid)
                if gift:
                    room.say("ev_idea_gift", p=tag, c=gift["coins"], g=gift["gems"], d=gift["prime"])
                for o in [o for x in room.players.values() for o in x.conns] + list(room.spect):
                    o.send({"t": "idea", "uid": uid, "name": name, "gift": gift})
                room.sync()                                 # tasmadagi 💡 belgisi darhol paydo bo'lsin
                STATS["idea"] += 1
    elif t == "adm_tour":                                   # turnir: holat, qisqa sinov turniri, to'xtatish
        op, cur = str(d.get("op") or ""), tour.current()
        if op == "test" and not cur:
            tour.create_test(nom=max(20, num("nom") or 120), vote=max(20, num("vote") or 120), lock=max(20, num("lock") or 60),
                             run=max(120, num("run") or 1200))
            tour_event("nom", tour.current())
        elif op == "open" and not cur:                     # ochiq turnirga ariza qabulini ochish (rasmiy guruhlarga e'lon boradi)
            tid = tour.open_create(need=num("need") or None)
            if tid:
                log.info("ochiq turnir: ariza qabuli ochildi")
                tour_push("tour_ev_open")
                if BOT:
                    asyncio.ensure_future(tg_tour_open("open", tour.get(tid), {}))
        elif op == "open_test":                             # qisqa sinov: `lead` soniyadan keyin boshlanadi, `run` soniya davom etadi; sovrin berilmaydi
            lead, run = max(30, num("lead") or 180), max(120, num("run") or 1200)
            ok = not cur or (cur["kind"] == "open" and cur["state"] == "reg" and not cur["test"]          # haqiqiy turnirning ariza paytida ham
                             and (not cur["t_start"] or cur["t_start"] > time.time() + lead + run + 3600))
            bots = max(0, min(60, num("bots") or 0))
            tid = tour.open_create(need=1 if bots else max(1, num("need") or 2), test=True, bots=bots, lockall=bool(d.get("lock"))) if ok else None
            if tid:
                tour.set_date(tid, int(time.time()) + lead, hours=run / 3600)
                tour_push("tour_ev_open")
            else:
                c.send({"t": "toast", "key": "adm_fail", "p": {"n": 1}, "ok": False})
        elif op == "date" and cur and cur["kind"] == "open":   # sana (UTC soniya) — arizachilarga va guruhlarga xabar
            cur = tour.base() or cur                        # sinov ketayotgan bo'lsa ham — haqiqiy turnirning sanasi
            ok = tour.set_date(cur["id"], num("ts"))
            c.send({"t": "toast", "key": "adm_done" if ok else "adm_fail", "p": {"n": 1}, "ok": ok})
            if ok:
                tour_push("tour_ev_date", only={p["uid"] for p in tour.parts(cur["id"])})
                if BOT:
                    asyncio.ensure_future(tg_tour_open("date", tour.get(cur["id"]), {}))
        elif op == "stop" and cur:
            tour.stop(cur["id"])
            for r in [r for r in rooms.values() if r.mode == "tour" and r.phase not in ("lobby", "over")]:
                if r.task and not r.task.done():
                    r.task.cancel()
                r.say("ev_idle")
                r.end(None)
            tour_push()
        cur = tour.current() or tour.last()
        c.send({"t": "adm_tour", "tour": cur, "now": int(time.time()), "auto": TOUR_ON, "suggest": tour.suggest_date(), "need": tour.OPEN_NEED,
                "hours": tour.OPEN_HOURS, "base": tour.base(),
                "ready": len(tour.ready(cur["id"])) if cur and cur["kind"] == "open" else 0,
                "parts": tour.parts(cur["id"]) if cur else [], "cands": len(tour.candidates(cur["id"])) if cur else 0})
    elif t in ("adm_prices", "adm_price"):                  # Stars narxlari: ko'rish va o'zgartirish (deploysiz)
        ok = meta.set_price(str(d.get("id")), num("stars")) if t == "adm_price" else None
        c.send({"t": "adm_prices", "plans": meta.prime_plans(), "packs": meta.gem_packs(), "pay": PAY_MODE})
        if ok is not None:
            c.send({"t": "toast", "key": "adm_done" if ok else "adm_fail", "p": {"n": 1}, "ok": ok})


async def tg_remind(rows):
    try:
        import tgbot
        await tgbot.remind_prime(BOT, rows)
    except Exception as e:
        log.warning("Prime eslatmasi: %s", e)


VQ_LO, VQ_HI = int(E("VQ_LO", 450)), int(E("VQ_HI", 300))   # ms: stolda kimningdir ping'i VQ_LO dan oshsa — hamma 8 kHz ga, hammaniki VQ_HI dan
                                                                # pastga tushsa — 16 kHz ga qaytadi (oraliqda — o'zgarmaydi, tebranib turmasin)


def room_vq(room):
    """Stol ovoz sifati ('hi' — 16 kHz ADPCM, 'lo' — 8 kHz): eng sekin tinglovchiga qarab. O'zgarsa — stoldagi hammaga xabar."""
    conns = [o for q in room.players.values() for o in q.conns] + list(room.spect)
    worst = max((getattr(o, "rtt", 0) for o in conns), default=0)
    cur = getattr(room, "vq", "hi")
    new = "lo" if worst > VQ_LO else "hi" if worst < VQ_HI else cur
    if new != cur:
        room.vq = new
        STATS["vq_" + new] += 1
        for o in conns:
            o.send({"t": "vq", "v": new})
    return new


def handle_audio(c: Conn, data: bytes):
    """Ovoz kadri: [tur][...] — 1: mu-law 16 kHz (eski ilova), 2: ADPCM 16 kHz, 3: ADPCM 8 kHz (web/adpcm.js). Faza qoidalariga ko'ra kerakli
    tinglovchilarga o'z turida uzatiladi: [tur][o'rindiq][...]."""
    room = c.room
    if not room or c.spect or len(data) < 5 or len(data) > 2000 or data[0] not in (1, 2, 3):
        return
    t = now()
    if t - c.a_t > 1:
        c.a_t, c.a_n = t, 0
    c.a_n += 1
    if c.a_n > 60:
        return
    p = room.players.get(c.uid)
    ch = room.speak_ch(p) if p else None
    if not ch:
        STATS["audio_blocked"] += 1
        return
    if c.uid in room.muted:
        STATS["audio_muted"] += 1
        return
    p.acted = True
    voicecheck.keep(c.uid, data[1:], kind=data[0])         # oxirgi 1 daqiqa nutq (devor soati bilan) — faqat xotirada; shikoyat tushsa tekshiriladi
    if ch == "all" and room.phase == "day":
        room.spoke.add(c.uid)                              # ovoz bilan gapirgan ham «jim» hisoblanmaydi
    frame = bytes((data[0], list(room.players).index(c.uid))) + data[1:]
    for q in room.players.values():
        if q is not p and q.conns and room.can_see((ch,), q):
            for o in q.conns:
                o.audio(frame)
    if ch == "all":
        for o in room.spect:
            o.audio(frame)
    STATS["audio"] += 1


async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=64 * 1024)
    await ws.prepare(request)
    c = None
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    d = json.loads(msg.data)
                except ValueError:
                    continue
                if not isinstance(d, dict):
                    continue
                if c is None:
                    if d.get("t") != "hello":
                        continue
                    c = hello(ws, d, request)
                    if not isinstance(c, Conn):
                        await ws.send_str(json.dumps({"t": "err", "key": c or "err_auth"}))
                        c = None
                        break
                    continue
                try:
                    handle(c, d)
                except Exception:
                    log.exception("handle %s", d.get("t"))
            elif msg.type == WSMsgType.BINARY and c:
                handle_audio(c, msg.data)
    finally:
        if c:
            online.get(c.uid, set()).discard(c)
            if not online.get(c.uid):
                online.pop(c.uid, None)
            if c.room:
                c.room.leave(c, False)
            await asyncio.sleep(0)
            c.task.cancel()
    return ws


# ---------------------------------------------------------------- HTTP
async def index(request):
    with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
        body = f.read().replace("{{V}}", web_ver())
    return web.Response(text=body, content_type="text/html", headers={"Cache-Control": "no-store"})


async def health(request):
    run = [r for r in rooms.values() if r.phase not in ("lobby", "over")]
    tc = tour.current()
    d = {"ok": True, "rooms": len(rooms), "tour": int(bool(tc and tc["state"] == "run")), "resume": int(RESUME),
         "busy": sum(1 for r in run for p in r.players.values() if not p.bot and p.conns),     # o'yindagi odamlar
         "rated": sum(1 for r in run if not r.practice and any(p.conns for p in r.players.values()))}   # reytingli o'yinlar
    if DEV:
        d.update(STATS)
        d["tts"] = dict(speech.STAT, on=speech.enabled(), flying=speech.flying())
        d["phases"] = {r.code: r.phase for r in rooms.values()}
    return web.json_response(d)


async def janitor():
    """Bo'sh stollarni yopadi; kuniga bir marta eski ovoz bo'laklarini tozalaydi."""
    swept = now()
    while True:
        await asyncio.sleep(20)
        t = now()
        if t - swept > 86400:
            swept = t
            speech.sweep()
        for r in list(rooms.values()):
            if any(p.conns for p in r.players.values()) or r.spect:
                r.empty_since = None
                continue
            r.empty_since = r.empty_since or t
            limit = 600 if r.phase in ("lobby", "over") else 180
            if r.mode == "tour" and r.phase not in ("lobby", "over"):
                continue                                    # turnir o'yini hech kim ulanmagan bo'lsa ham o'zi tugaydi (raund yopilishi kerak)
            if t - r.empty_since > limit:                  # ochiq stol yopilsa ham kodi doimiy — kelgan odam uchun qayta ochiladi
                if r.task and not r.task.done():
                    r.task.cancel()
                if rooms.get(r.code) is r:
                    rooms.pop(r.code, None)


async def on_startup(app):
    global BOT
    db.con()
    if not db.setting("prime_since"):                       # Prime buyumlari qoidasi shu vaqtdan: undan oldin olinganlar egasida abadiy
        db.set_setting("prime_since", str(int(time.time())))
    cosmetics.PRIME_SINCE = int(db.setting("prime_since"))
    stats.setup(TOKEN, APP_URL, stats_live, lambda: BOT)
    app["stats"] = asyncio.create_task(stats.loop())
    app["janitor"] = asyncio.create_task(janitor())
    app["tour"] = asyncio.create_task(tour_loop())
    app["ticker"] = asyncio.create_task(lobby_ticker())
    limits_load()
    app["limits"] = asyncio.create_task(limit_loop())
    app["cron"] = asyncio.create_task(cron_loop())
    app["voice"] = asyncio.create_task(voice_loop())
    if TOKEN and E("BOT", "1") == "1":
        import tgbot
        app["ptb"] = await tgbot.start(TOKEN, APP_URL, group_room, MIN_PLAYERS, DEFAULT_LANG, PAY_BONUS,
                                       pay_enabled=pay_enabled, on_paid=on_paid, admin=ADMIN_ID, on_ban=on_ban, stats=live_stats, langs=LANGS,
                                       table_moved=table_moved, give=give_manual, aksiya=aksiya_manual, school=school_join_manual, school_out=school_leave_manual, mod_ban=mod_ban,
                                       canon=canon, on_member=member_event, on_pm=pm_event,
                                       on_coins=coins_event, quiz_at=QUIZ_AT if _hm(QUIZ_AT) is not None else "", on_voice=voice_act)
        BOT = app["ptb"].bot
        await owner_link()
        app["notes"] = asyncio.create_task(notes_fix())
    back = restore_games()
    if back:
        log.info("ishga tushish: %s ta o'yin tiklandi (%s)", len(back), ", ".join(r.code for r in back))
    if db.setting("elo_reset") != "3b":                     # Prime rejimi ochildi: hamma 1000 dan boshlaydi (bir marta)
        db.elo_reset()
        db.set_setting("elo_reset", "3b")
        log.info("Elo 1000 ga qaytarildi (Prime rejimi ochilishi)")
    log.info("Mafia Mini App ishga tushdi: port %s, bot=%s, dev=%s, to'lov=%s", PORT, bool(BOT), DEV, PAY_MODE)


# ---------------------------------------------------------------- qayta ishga tushganda o'yinlarni saqlash va davom ettirish
# Server to'xtayotganda ketayotgan har bir o'yin holati faylga yoziladi; ishga tushganda stollar tiklanadi, o'yinchilar o'zi qayta ulanadi
# va o'yin uzilgan bosqichining BOSHIDAN davom etadi (tun — qaytadan tanlanadi; kunduz — muhokama va ovoz berish qaytadan).
# Yig'ilayotgan va tugagan stollar, turnir stollari saqlanmaydi.
P_KEEP = ("uid", "name", "photo", "bot", "role", "alive", "look", "lvl", "pro", "tier", "left", "quit", "acted", "missed", "say")
R_KEEP = ("host", "chat_id", "title", "mode", "day", "practice", "doc_self_used", "last_heal", "last_block", "no_vote", "last_gift", "frozen", "jester_won", "idle",
          "gen", "seq", "hanged")


def snap_room(r: Room):
    if r.phase in ("lobby", "over") or r.mode == "tour":
        return None
    d = {k: getattr(r, k, None) for k in R_KEEP}
    d.update(code=r.code, base=getattr(r, "base", None), point="night" if r.phase in ("roles", "night") else "day",
             night=r.phase == "night", players=[dict({k: getattr(p, k) for k in P_KEEP}, voice=list(p.voice)) for p in r.players.values()],
             track=getattr(r, "track", {}), guess=r.guess, sus=dict(r.sus), com_found=list(r.com_found), com_clear=list(r.com_clear),
             doubles=list(r.doubles), used=[list(x) for x in r.used], last_votes=r.last_votes, log=[[list(v), m] for v, m in r.log])
    return d


def save_games():
    """Ketayotgan o'yinlarni faylga yozadi (server to'xtayotganda). Saqlangan o'yinlar sonini qaytaradi."""
    if not RESUME:
        return 0
    snaps = []
    for r in list(rooms.values()):
        try:
            s = snap_room(r)
            if s:
                snaps.append(s)
        except Exception:
            log.exception("o'yinni saqlash %s", r.code)
    try:
        tmp = RESUME_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "rooms": snaps}, f, ensure_ascii=False)
        os.replace(tmp, RESUME_FILE)
    except Exception:
        log.exception("o'yinlarni saqlash")
        return 0
    return len(snaps)


def restore_games():
    """Saqlangan o'yinlarni tiklaydi (server ishga tushganda). Tiklangan stollar ro'yxatini qaytaradi."""
    out = []
    try:
        with open(RESUME_FILE, encoding="utf-8") as f:
            data = json.load(f)
        os.remove(RESUME_FILE)
    except FileNotFoundError:
        return out
    except Exception:
        log.exception("saqlangan o'yinlarni o'qish")
        try:
            os.remove(RESUME_FILE)                          # buzilgan fayl keyingi safar yana xalaqit bermasin
        except OSError:
            pass
        return out
    if not RESUME or time.time() - data.get("ts", 0) > RESUME_MAX_AGE:
        return out
    ints = lambda d: {int(k): v for k, v in (d or {}).items()}
    for s in data.get("rooms", []):
        try:
            if s["code"] in rooms:
                continue
            r = rooms[s["code"]] = Room(s["code"], s.get("host") or 0, s.get("chat_id") or 0, s.get("title") or "", mode=s.get("mode"))
            for k in R_KEEP:
                if k not in ("host", "chat_id", "title", "mode") and k in s:
                    setattr(r, k, s[k])
            if s.get("base"):
                r.base = s["base"]
            for pd in s["players"]:
                voice = tuple(pd.pop("voice", ()) or ())
                p = P(**{k: pd[k] for k in P_KEEP if k in pd})
                p.voice, p.seen = voice, True
                r.players[p.uid] = p
            r.track, r.guess, r.last_votes = ints(s.get("track")), ints(s.get("guess")), ints(s.get("last_votes"))
            r.sus = collections.Counter(ints(s.get("sus")))
            r.com_found, r.com_clear, r.doubles = set(s.get("com_found") or ()), set(s.get("com_clear") or ()), set(s.get("doubles") or ())
            r.used = {(int(u), str(i)) for u, i in s.get("used") or ()}
            for v, m in s.get("log") or ():
                r.log.append((tuple(v), m))
            if s["point"] == "night" and s.get("night"):
                r.day = max(0, r.day - 1)                   # tun qaytadan boshlanadi (night() kun raqamini o'zi oshiradi)
            r.phase = "roles"
            r.resumed_until = now() + 90
            for p in r.alive():                             # hamma uzilgan holda boshlanadi: qaytish uchun odatdagidan ko'proq vaqt
                r.gone_arm(p, max(OFFLINE_OUT, 90))
            r.task = asyncio.create_task(resume_game(r, s["point"]))
            out.append(r)
        except Exception:
            log.exception("o'yinni tiklash %s", s.get("code"))
            rooms.pop(s.get("code"), None)
    return out


async def resume_game(room: Room, point):
    """Tiklangan o'yin: o'yinchilar qayta ulanishi uchun qisqa tanaffus, so'ng uzilgan bosqich boshidan davom etadi."""
    try:
        room.say("ev_resumed", s=int(RESUME_WAIT))
        await room.wait(RESUME_WAIT)
        await game_loop(room, skip_night=point == "day")
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("tiklangan o'yin %s", room.code)
        room.say("ev_error")
        room.end(None)


async def on_shutdown(app):
    """Qayta ishga tushirish: ketayotgan o'yinlar saqlanadi; ochiq ulanishlar darhol yopiladi (aks holda aiohttp ularni bir daqiqagacha
    kutadi); mijoz xabarni ko'rib, o'zi qayta ulanadi."""
    n = save_games()
    if n:
        log.info("to'xtash: %s ta o'yin saqlandi", n)
    try:
        stats.flush()
    except Exception:
        log.exception("stats.flush")
    cs = [c for s in list(online.values()) for c in list(s)]
    for c in cs:
        c.send({"t": "toast", "key": "srv_restart"})
    if cs:
        await asyncio.sleep(0.25)
    await asyncio.gather(*[c.ws.close(code=1012, message=b"restart") for c in cs], return_exceptions=True)


@web.middleware
async def cache_mw(request, handler):
    """Statik fayllar manzilida versiya (?v=) bor — brauzer ularni qayta so'ramaydi."""
    resp = await handler(request)
    if request.method == "GET" and request.path not in ("/", "/ws", "/healthz") and resp.status == 200:
        fixed = "v" in request.query or request.path.startswith("/tts/")      # ovoz bo'laklari nomi mazmunidan — o'zgarmaydi
        resp.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable" if fixed else "public, max-age=300")
    return resp


async def on_cleanup(app):
    app["janitor"].cancel()
    app["ticker"].cancel()
    app["limits"].cancel()
    app["cron"].cancel()
    app["voice"].cancel()
    app["stats"].cancel()
    await speech.close()
    if app.get("ptb"):
        import tgbot
        await tgbot.stop(app["ptb"])


def make_app():
    app = web.Application(middlewares=[cache_mw])
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/healthz", health)
    stats.routes(app)                                       # bot egasining statistika sahifasi (/stats)
    if speech.enabled():                                    # jonli ovoz bo'laklari (speech.py keshi)
        speech.init()
        app.router.add_static("/tts", speech.TTS_DIR)
    os.makedirs(STORY_DIR, exist_ok=True)
    app.router.add_post("/story_up", story_up)
    app.router.add_static("/story", STORY_DIR)
    app.router.add_static("/", WEB)
    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)
    app.on_cleanup.append(on_cleanup)
    return app


if __name__ == "__main__":
    web.run_app(make_app(), host=E("HOST", "127.0.0.1"), port=PORT, print=None)
