"""Shikoyat tushganda ovozni tekshirish (Nauka 29.11.2026: «so'kinganini aniqlab, o'sha joylarini kesib olib, ban berish — "shu uchun" deb»).

Qanday ishlaydi:
  1. Server har o'yinchining OXIRGI KEEP soniya nutqini faqat XOTIRADA ushlab turadi (diskka yozilmaydi; faqat boshqalarga uzatilgan ovoz —
     mikrofon jim paytida kadr kelmaydi). WINDOW dan eski nutq hisobga olinmaydi.
  2. Kimdir «Shikoyat» bossa — o'sha odamning shu nutqi olinadi (clip) va ASR xizmatiga (asr/asr_server.py, facebook/mms-1b-all, qoraqalpoq
     adapteri) yuboriladi: matn + har so'zning vaqti.
  3. So'zlar badwords.txt ro'yxati bilan solishtiriladi (find): ASR ning o'ziga xos harflari (ќ њ ѓ μ є …), lotin yozuvi va qo'shaloq
     harflar bir xil ko'rinishga keltiriladi; «*»siz 6+ harfli so'zlarda bitta harf xatosi kechiriladi.
  4. Topilgan joylar ±PAD soniya bilan kesib olinadi (ogg/opus) — bot egasiga matn + ovoz + «ban» tugmalari; ban olgan odamga o'sha ovoz
     «shu uchun» deb yuboriladi. Yozilgan ovoz DAYS kundan keyin o'chiriladi.
Ban faqat bot egasining qarori bilan. Avtomatik — faqat yengil chora (server.py: bir o'yinda 2 xil odam shikoyat qilsa va so'kinish topilsa —
o'yin oxirigacha mikrofon o'chadi)."""
import os, re, json, math, time, asyncio, collections, logging
import db

log = logging.getLogger("mafia")
E = os.environ.get
ON = E("VOICE_CHECK", "1") == "1"
ASR_URL = E("ASR_URL", "").rstrip("/")
KEEP = float(E("VC_KEEP", "60"))                   # har o'yinchining oxirgi shuncha soniya nutqi (xotirada)
WINDOW = float(E("VC_WINDOW", "300"))              # ... faqat oxirgi 5 daqiqadagisi
DAYS = float(E("VC_DAYS", "7"))                    # tekshirilgan ovoz fayllari shuncha kundan keyin o'chiriladi
PAD = 0.45                                         # kesilgan bo'lak: so'zdan oldin va keyin
FRAME = 640                                        # mijoz kadri: 40 ms; 16 kHz da 640 namuna (tekshiruvga — mu-law, bitta bayt — bitta namuna)
SR = 16000
DIR = E("VC_DIR", os.path.join(os.path.dirname(db.PATH), "voice"))
WORDS = E("VC_WORDS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "badwords.txt"))

_ring = {}                                         # uid → deque[(vaqt, kadr turi, kadr baytlari)] — tur: 1 mu-law 16k, 2 ADPCM 16k, 3 ADPCM 8k
_ready = False


# ---------------------------------------------------------------- xotiradagi nutq
def keep(uid, data, t=None, kind=1):
    """Uzatilgan ovoz kadri (tur baytisiz): xotirada o'z ko'rinishida turadi — ochish faqat shikoyat tushganda (clip)."""
    if not ON:
        return
    q = _ring.get(uid)
    if q is None:
        q = _ring[uid] = collections.deque(maxlen=max(1, int(KEEP * SR / FRAME)))
    q.append((t if t is not None else time.time(), kind, bytes(data)))


# ---------------------------------------------------------------- kadrlarni ochish (web/adpcm.js bilan bir xil jadval)
STEP = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143,
        157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707,
        1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
        15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767]
IDX = [-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8]
_UL = None


def adpcm_dec(b):
    """IMA ADPCM kadr ([bashorat lo][hi][indeks][4 bitli namunalar]) → int16 namunalar ro'yxati."""
    if len(b) < 3:
        return []
    p = int.from_bytes(b[0:2], "little", signed=True)
    i = min(88, b[2])
    out = []
    for byte in b[3:]:
        for nib in (byte & 15, byte >> 4):
            s = STEP[i]
            d = s >> 3
            if nib & 4:
                d += s
            if nib & 2:
                d += s >> 1
            if nib & 1:
                d += s >> 2
            p = max(-32768, min(32767, p - d if nib & 8 else p + d))
            i = max(0, min(88, i + IDX[nib]))
            out.append(p)
    return out


def _ulaw(pcm):
    """int16 → mijozdagi mu-law (app.js: enc) — tekshiruv xizmati shu ko'rinishni kutadi."""
    global _UL
    if _UL is None:
        ln = math.log(256)
        _UL = bytes((128 if v < 0 else 0) | round(math.log1p(255 * min(1.0, abs(v) / 32768)) / ln * 127) for v in range(-32768, 32768))
    return bytes(_UL[v + 32768] for v in pcm)


def ulaw16(kind, data):
    """Har qanday kadr → 16 kHz mu-law (tekshiruv uchun). 8 kHz — ikki barobar (chiziqli oraliq)."""
    if kind == 1:
        return bytes(data)
    pcm = adpcm_dec(data)
    if kind == 3:
        up = []
        for k, v in enumerate(pcm):
            up.append(v)
            up.append((v + pcm[k + 1]) // 2 if k + 1 < len(pcm) else v)
        pcm = up
    return _ulaw(pcm)


def clip(uid, now=None):
    """O'yinchining oxirgi nutqi bitta mu-law bo'lagi bo'lib (kadrlar orasidagi tanaffus — jimlik, ko'pi bilan 0,4 s). Bo'sh bo'lsa b''."""
    now = now if now is not None else time.time()
    fr = [(t, k, b) for t, k, b in _ring.get(uid, ()) if t >= now - WINDOW]
    out, prev = bytearray(), None
    for t, k, b in fr:
        if prev is not None:
            gap = t - prev - FRAME / SR
            if gap > 0.06:
                out += bytes(int(min(gap, 0.4) * SR))
        out += ulaw16(k, b)
        prev = t
    return bytes(out)


def speech_sec(uid, now=None):
    """Oxirgi nutq necha soniya (har kadr — 40 ms, turidan qat'i nazar)."""
    now = now if now is not None else time.time()
    return sum(1 for t, _, _ in _ring.get(uid, ()) if t >= now - WINDOW) * FRAME / SR


def prune(now=None):
    now = now if now is not None else time.time()
    for uid in [u for u, q in _ring.items() if not q or q[-1][0] < now - WINDOW]:
        _ring.pop(uid, None)


# ---------------------------------------------------------------- so'zlarni solishtirish
_FOLD = str.maketrans({"ќ": "қ", "њ": "ң", "ѓ": "ғ", "μ": "ө", "ѳ": "ө", "є": "ә", "ҳ": "х", "һ": "х", "ё": "е", "э": "е", "і": "и",
                       "ъ": "", "ь": "", "–": "", "-": "", "'": "", "ʼ": "", "’": "", "`": "", "ʻ": ""})
_LAT2 = (("sh", "ш"), ("ch", "ч"), ("g'", "ғ"), ("gʻ", "ғ"), ("g’", "ғ"), ("o'", "ў"), ("oʻ", "ў"), ("o’", "ў"), ("ya", "я"), ("yu", "ю"),
         ("yo", "е"), ("ts", "ц"))
_LAT1 = str.maketrans({"a": "а", "á": "ә", "b": "б", "c": "ц", "d": "д", "e": "е", "f": "ф", "g": "г", "ǵ": "ғ", "ğ": "ғ", "h": "х", "i": "и",
                       "ı": "ы", "j": "ж", "k": "к", "l": "л", "m": "м", "n": "н", "ń": "ң", "o": "о", "ó": "ө", "p": "п", "q": "қ", "r": "р",
                       "s": "с", "t": "т", "u": "у", "ú": "ү", "v": "в", "w": "ў", "x": "х", "y": "й", "z": "з"})
_TOK = re.compile(r"[^\W\d_][\w'ʼ’`ʻ-]*", re.U)


def norm(w):
    """Bir xil ko'rinish: kichik harf, ASR va lotin harflari kirillga, qo'shaloq harflar bitta («сукааа» → «сука»)."""
    w = w.lower()
    for a, b in _LAT2:
        w = w.replace(a, b)
    w = re.sub(r"[^\w]|[\d_]", "", w.translate(_LAT1).translate(_FOLD))
    return re.sub(r"(.)\1+", r"\1", w)


def dist1(a, b):
    """a va b orasidagi farq ko'pi bilan bitta harfmi (almashtirish, qo'shish yoki tushib qolish)."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i + 1:] == b[i + 1:] if len(a) == len(b) else a[i:] == b[i + 1:]


_list = {"mtime": None, "words": [], "skip": set(), "weak": set()}


def words():
    """badwords.txt: [(asl yozuv, bir xil ko'rinish, prefiksmi)]. Fayl o'zgarsa qayta o'qiladi (restartsiz)."""
    try:
        mt = os.path.getmtime(WORDS)
    except OSError:
        return []
    if mt != _list["mtime"]:
        out, skip, weak = [], set(), set()
        for line in open(WORDS, encoding="utf-8"):
            s = line.split("#", 1)[0].strip()
            if not s:
                continue
            if s.startswith("!"):                           # istisno: hech qachon so'kinish emas
                skip.add(norm(s[1:].rstrip("*?")))
                continue
            w = s.endswith("?")                             # gumonli: egasiga ko'rsatiladi, lekin mikrofonni o'chirishga sabab emas
            s = s.rstrip("?")
            pre = s.endswith("*")
            n = norm(s.rstrip("*"))
            if n:
                out.append((s.rstrip("*"), n, pre))
                if w:
                    weak.add(s.rstrip("*"))
        _list.update(mtime=mt, words=out, skip=skip, weak=weak)
    return _list["words"]


def weak(src):
    """Ro'yxatdagi yozuv «gumonli»mi (ASR oddiy so'zni ham shunday yozishi mumkin)."""
    words()
    return src in _list["weak"]


def match(w):
    """So'z ro'yxatdagi qaysi yozuvga to'g'ri keladi (asl yozuv) yoki None."""
    n = norm(w)
    ws = words()
    if len(n) < 2 or any(n.startswith(x) for x in _list["skip"]):
        return None
    for src, s, pre in ws:                                  # avval aniq mos kelish, keyin bitta harf xatosi bilan
        if n == s or (pre and n.startswith(s)):
            return src
    for src, s, pre in ws:                                  # prefiksli yozuvlarda xato kechirilmaydi: «g'alaba» ≈ «жалаб», «talaban» ≈ «жалаб»
        if not pre and len(s) >= 6 and dist1(n, s):         # bo'lib ketardi — ASR ning tez-tez uchraydigan xatolari ro'yxatga alohida yoziladi
            return src
    return None


def find(ws):
    """ASR so'zlari [[so'z, t0, t1]] → topilganlar [{w, e, t0, t1}]."""
    out = []
    for w, t0, t1 in ws:
        e = match(w)
        if e:
            out.append({"w": w, "e": e, "t0": float(t0), "t1": float(t1), **({"weak": 1} if weak(e) else {})})
    return out


def find_text(lines):
    """Chatga yozganlari ichidan: [(so'z, yozuv)]."""
    out = []
    for line in lines:
        for w in _TOK.findall(line or ""):
            e = match(w)
            if e:
                out.append((w, e))
    return out


def segs(hits, dur):
    """Topilgan so'zlar → kesiladigan bo'laklar (±PAD, ustma-ust tushganlari birlashtiriladi)."""
    out = []
    for h in sorted(hits, key=lambda h: h["t0"]):
        a, b = max(0.0, h["t0"] - PAD), min(dur, h["t1"] + PAD)
        if out and a <= out[-1][1] + 0.2:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(round(a, 2), round(b, 2)) for a, b in out]


# ---------------------------------------------------------------- baza va fayllar
def con():
    global _ready
    c = db.con()
    if not _ready:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS vchecks(id INTEGER PRIMARY KEY, ts INT, whom INT, name TEXT, room TEXT, why TEXT,
                reporters TEXT NOT NULL DEFAULT '[]', speech REAL NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'wait', text TEXT,
                hits TEXT NOT NULL DEFAULT '[]', thits TEXT NOT NULL DEFAULT '[]', ms INT, verdict TEXT, vts INT, muted INT NOT NULL DEFAULT 0);
        """)
        c.commit()
        _ready = True
    return c


def create(whom, name, room, why, reporters, speech):
    with con():
        return con().execute("INSERT INTO vchecks(ts, whom, name, room, why, reporters, speech) VALUES(?,?,?,?,?,?,?)",
                             (int(time.time()), whom, name, room, why, json.dumps(sorted(reporters)), round(speech, 1))).lastrowid


def update(cid, **kw):
    if not kw:
        return
    kw = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict, set, tuple)) and k != "text" else v) for k, v in kw.items()}
    with con():
        con().execute(f"UPDATE vchecks SET {', '.join(k + '=?' for k in kw)} WHERE id=?", (*kw.values(), cid))


def get(cid):
    r = con().execute("SELECT id, ts, whom, name, room, why, reporters, speech, state, text, hits, thits, ms, verdict, vts, muted "
                      "FROM vchecks WHERE id=?", (cid,)).fetchone()
    if not r:
        return None
    d = dict(zip(("id", "ts", "whom", "name", "room", "why", "reporters", "speech", "state", "text", "hits", "thits", "ms", "verdict", "vts",
                  "muted"), r))
    for k in ("reporters", "hits", "thits"):
        d[k] = json.loads(d[k] or "[]")
    return d


def path(cid, kind="ul"):
    """kind: ul — tekshirilgan nutq (mu-law), cut.ogg — kesilgan bo'laklar, full.ogg — hammasi."""
    return os.path.join(DIR, f"{cid}.{kind}")


def save(cid, kind, data):
    os.makedirs(DIR, exist_ok=True)
    with open(path(cid, kind), "wb") as f:
        f.write(data)


def load(cid, kind):
    try:
        with open(path(cid, kind), "rb") as f:
            return f.read()
    except OSError:
        return None


def cleanup(now=None):
    """DAYS kundan eski ovoz fayllari o'chiriladi (bazadagi matn qoladi)."""
    now = now if now is not None else time.time()
    n = 0
    if os.path.isdir(DIR):
        for fn in os.listdir(DIR):
            p = os.path.join(DIR, fn)
            if fn.split(".", 1)[0].isdigit() and os.path.isfile(p) and os.path.getmtime(p) < now - DAYS * 86400:
                os.remove(p)
                n += 1
    return n


# ---------------------------------------------------------------- ASR xizmati
_sess = None


async def _post(url, data, timeout, raw=False):
    global _sess
    import aiohttp
    if _sess is None or _sess.closed:
        _sess = aiohttp.ClientSession()
    async with _sess.post(url, data=data, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
        if r.status != 200:
            raise RuntimeError(f"ASR {r.status}")
        return await (r.read() if raw else r.json())


async def asr(ul):
    """mu-law → {"text", "words": [[so'z, t0, t1]], "dur", "ms"}. Xizmat yo'q yoki javob bermasa — istisno."""
    if not ASR_URL:
        raise RuntimeError("ASR_URL yo'q")
    return await _post(ASR_URL + "/asr", ul, 240)


async def ogg(ul, sg=None):
    """mu-law → ogg/opus (sg — [(t0, t1)] bo'laklar; None — hammasi)."""
    if not ASR_URL:
        raise RuntimeError("ASR_URL yo'q")
    q = ("?seg=" + ",".join(f"{a:.2f}-{b:.2f}" for a, b in sg)) if sg else ""
    return await _post(ASR_URL + "/ogg" + q, ul, 60, raw=True)
