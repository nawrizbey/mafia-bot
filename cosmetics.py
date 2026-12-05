"""Personaj bezaklari katalogi (tangaga va olmosga), eski tanga to'plamlari va stol reaksiyalari.

Ko'rinish (look) — qismlar lug'ati: {skin, hair, hc, hat, gl, beard, outfit, oc, acc, chair, aura}.
Chizish mijozda (web/char.js); bu yerda faqat narxlar va tekshiruv.
"""
import random, calendar
import season

G = 10 ** 9      # olmos buyumining «tanga narxi» — yetib bo'lmaydigan son: biror joyda xato bilan tangaga sotilib ketmasin
# qism → {variant: narx (tanga)}; 0 — hammaga bepul; G — faqat olmosga (narxi GEMS da).
# 26.11.2026: hamma tanga narxi ×10 (Nauka: «hámme alıp ketti, júdá qımbat bolsın») — o'rtacha faol o'yinchi kuniga ~400 tanga topadi.
CATALOG = {
    'skin':   {'s1': 0, 's2': 0, 's3': 0, 's4': 0, 's5': 0},
    'hair':   {'none': 0, 'short': 0, 'side': 0, 'long': 0, 'pony': 1500, 'bun': 1500, 'bob': 1500, 'curly': 1500, 'braids': 2000, 'afro': 2500, 'mohawk': 3000},
    'hc':     {'h1': 0, 'h2': 0, 'h3': 0, 'h4': 0, 'h5': 0, 'h6': 2000, 'h7': 2000},
    'hat':    {'none': 0, 'cap': 1000, 'beanie': 1000, 'band': 1200, 'doppi': 1500, 'beret': 1500, 'qalpaq': 2000, 'straw': 2000, 'cowboy': 2500,
               'chef': 2500, 'fedora': 3000, 'police': 3000, 'phones': 3500, 'tophat': 8000, 'halo': 12000, 'horns': 12000, 'don': 15000,
               'crown': 30000, 'qaraqalpaq': G, 'telpek': G, 'kiymeshek': G, 'sawkele': G, 'champion': G,
               'santa': 1000, 'elf': 2400, 'antlers': 3000, 'snowmaiden': 5000, 'ayaz': G},
    'gl':     {'none': 0, 'round': 1000, 'square': 1500, 'sun': 1500, 'patch': 2000, 'heart': 2000, 'aviator': 2500, 'monocle': 8000, 'mask': 8000,
               'stargl': 2000},
    'beard':  {'none': 0, 'mustache': 1000, 'goatee': 1200, 'full': 1500, 'handlebar': 2000, 'ayaz': 4000},
    'outfit': {'tshirt': 0, 'hoodie': 1500, 'jersey': 2000, 'suit': 2000, 'vest': 2000, 'chapan': 3000, 'jacket': 3000, 'trench': 10000, 'tuxedo': 15000,
               'white': 15000, 'cloak': 18000, 'shapan': G, 'koylek': G, 'santa': 6000, 'sweater': 4000, 'ayazton': G},
    'oc':     {'c1': 0, 'c2': 0, 'c3': 0, 'c4': 0, 'c5': 0, 'c6': 0},
    'acc':    {'none': 0, 'tie': 800, 'bow': 800, 'scarf': 1200, 'earring': 1500, 'rose': 1500, 'star': 2000, 'medal': 3000, 'chain': 12000,
               'haykel': G, 'dutar': G, 'garland': 3000, 'gift': 2400, 'candy': 1600, 'bell': 1600, 'mandarin': 1000},
    'chair':  {'stool': 0, 'wood': 1000, 'plastic': 1500, 'office': 2000, 'bean': 3000, 'leather': 4000, 'gamer': 15000, 'throne': 40000,
               'kilem': G, 'khan': G, 'sled': 6000, 'giftbox': 5000, 'snowman': 8000},
    'aura':   {'none': 0, 'gold': 20000, 'neon': 20000, 'red': 20000, 'rays': G, 'fire': G, 'stars': G, 'champion': G, 'snow': G},
    'frame':  {'none': 0, 'gold': G, 'ice': G, 'neon': G, 'ornament': G, 'garland': G},          # avatar atrofidagi halqa (hamma joyda ko'rinadi)
    'enter':  {'none': 0, 'spark': G, 'flame': G, 'royal': G, 'snow': G, 'firework': G},          # stolga o'tirganda ko'rinadigan effekt
    'title':  {'none': 0, 'detective': 10000, 'shadow': 10000, 'boss': 15000, 'hero': 15000, 'don': 20000, 'legend': 30000,
               'ayaz': 6000, 'qarqiz': 6000},   # ism ostidagi unvon (chizilmaydi)
}
# «Jańa jıl» to'plami (01.12.2026, season.py): faqat mavsumda sotiladi va do'konda ko'rinadi; olinganlari egasida abadiy qoladi va kiyiladi.
# Narxlar 01.12.2026 18:50 dan ×2 (Nauka: «cenaların 2 ese qımbat qıl jańa jıldikin tez») — tanga, olmos va bayram otishlari.
# Ayaz ata qalpog'i mavsumda ilovani ochgan har kimga sovg'a qilinadi (server.hello); olmos buyumlari — Prime (pastdagi GEMS).
NY = {'hat:santa', 'hat:elf', 'hat:antlers', 'hat:snowmaiden', 'hat:ayaz', 'gl:stargl', 'beard:ayaz', 'outfit:santa', 'outfit:sweater',
      'outfit:ayazton', 'acc:garland', 'acc:gift', 'acc:candy', 'acc:bell', 'acc:mandarin', 'chair:sled', 'chair:giftbox', 'chair:snowman',
      'aura:snow', 'frame:garland', 'enter:snow', 'enter:firework', 'title:ayaz', 'title:qarqiz'}
NY_GIFT = 'hat:santa'
# 28.11.2026 (Nauka: «do'konni to'liq qayta qur: oddiy va Prime juda katta farq qilsin, oddiyda oddiy buyumlar, eng zorlarini tez ola olmasinlar,
# keraksizlarini olib tashla»). Prime buyumlari: sotib olish va KIYISH faqat Prime vaqtida (tugasa yechiladi, uzaytirsa qaytadi). Shu vaqtdan
# oldin olinganlar egasida abadiy qoladi (cos.ts < PRIME_SINCE). Tangaga (Prime'da tanga ×2) yoki olmosga (GEMS).
PRIME_SINCE = calendar.timegm((2026, 11, 28, 13, 0, 0))   # haqiqiy qiymat — yangi qoida birinchi ishga tushgan vaqt (server: settings 'prime_since')
PRIME = {'hat:tophat', 'hat:halo', 'hat:horns', 'hat:don', 'hat:crown', 'gl:monocle', 'gl:mask', 'outfit:trench', 'outfit:tuxedo',
         'outfit:white', 'outfit:cloak', 'acc:chain', 'chair:gamer', 'chair:throne', 'aura:gold', 'aura:neon', 'aura:red'} \
    | {f'title:{v}' for v in ('detective', 'shadow', 'boss', 'hero', 'don', 'legend')}
# Sotuvdan olingan (mavzuga mos emas yoki deyarli olinmagan): egasida qoladi, kiyiladi, lekin do'konda ko'rinmaydi
GONE = {'hat:chef', 'hat:straw', 'hat:phones', 'gl:patch', 'outfit:jersey', 'chair:plastic'}
# Olmosga sotiladigan (Prime darajali) buyumlar: 'qism:variant' → narx (olmos). Tangaga olinmaydi, sandiqdan chiqmaydi, botlar kiymaydi.
GEMS = {'hat:qaraqalpaq': 60, 'hat:telpek': 80, 'hat:kiymeshek': 120, 'hat:sawkele': 150, 'outfit:shapan': 100, 'outfit:koylek': 100,
        'acc:haykel': 80, 'acc:dutar': 90, 'chair:kilem': 90, 'chair:khan': 250, 'aura:rays': 150, 'aura:fire': 150, 'aura:stars': 200,
        'frame:gold': 80, 'frame:ice': 100, 'frame:neon': 120, 'frame:ornament': 150, 'enter:spark': 60, 'enter:flame': 90, 'enter:royal': 130,
        'hat:ayaz': 140, 'outfit:ayazton': 200, 'aura:snow': 240, 'frame:garland': 200, 'enter:snow': 120, 'enter:firework': 180}
# Sotilmaydigan buyumlar: faqat sovrin sifatida beriladi (turnir g'olibiga)
SPECIAL = {'hat:champion', 'aura:champion'}
PRIME |= set(GEMS)                                         # olmos buyumlari ham faqat Prime uchun
CHEST_MAX = 3000          # sandiqdan chiqishi mumkin bo'lgan bezakning eng yuqori narxi (tanga)
assert all(CATALOG[k.split(':')[0]][k.split(':')[1]] == G for k in list(GEMS) + list(SPECIAL))
assert sum(v == G for vs in CATALOG.values() for v in vs.values()) == len(GEMS) + len(SPECIAL)
DEFAULT = {'skin': 's2', 'hair': 'short', 'hc': 'h1', 'hat': 'none', 'gl': 'none', 'beard': 'none', 'outfit': 'tshirt',
           'oc': 'c1', 'acc': 'none', 'chair': 'stool', 'aura': 'none', 'frame': 'none', 'enter': 'none', 'title': 'none'}

# Telegram Stars → tanga: (id, yulduz, tanga)
PACKS = [('p50', 50, 500), ('p100', 100, 1100), ('p250', 250, 3000), ('p500', 500, 6500), ('p1000', 1000, 14000)]
TEST_PACK = ('p1', 1, 10)                                   # faqat bot egasi ko'radi — to'lovni sinash uchun

REACT = {'like': '👍', 'clap': '👏', 'laugh': '😂', 'wow': '😱', 'think': '🤔', 'angry': '😡'}      # bepul, o'z o'rindig'i ustida
REACT_NY = {'tree': '🎄', 'santa': '🎅'}                                                         # bayram mavsumida qo'shiladi
THROW = {'tomato': ['🍅', 5], 'egg': ['🥚', 5], 'shoe': ['👞', 8], 'rose': ['🌹', 10], 'kiss': ['💋', 10], 'salute': ['🎆', 30],
         'bouquet': ['💐', 15], 'money': ['💸', 20], 'crowns': ['👑', 25]}                      # boshqa o'yinchiga otiladi
THROW_PRIME = {'bouquet', 'money', 'crowns'}                                                 # faqat Prime
THROW.update({'snowball': ['❄️', 6], 'mandarin': ['🍊', 10], 'gift': ['🎁', 30]})               # bayram mavsumida: qor, mandarin, sovg'a
THROW_NY = {'snowball', 'mandarin', 'gift'}


def hidden(now=None):
    """Do'konda ko'rinmaydigan (sotilmaydigan) buyumlar: sotuvdan olinganlar va mavsum tashqarisida — bayram to'plami."""
    return GONE if season.on(now) else GONE | NY


def react(now=None):
    return dict(REACT, **REACT_NY) if season.on(now) else dict(REACT)


def throw(now=None):
    return {k: v for k, v in THROW.items() if k not in THROW_NY or season.on(now)}


def price(item):
    """'hat:fedora' → narx yoki None (bunday buyum yo'q, sotuvdan olingan yoki bayram to'plami mavsum tashqarisida)."""
    if str(item) in hidden():
        return None
    part, _, var = str(item).partition(':')
    pr = CATALOG.get(part, {}).get(var)
    return None if pr == G else pr


def gem_price(item):
    """Olmos buyumining narxi yoki None (bunday olmos buyumi yo'q yoki bayram to'plami mavsum tashqarisida)."""
    return None if str(item) in hidden() else GEMS.get(str(item))


def wearable(rows, prime):
    """Kiyish mumkin bo'lgan bezaklar: rows — [(buyum, olingan vaqti)]; Prime buyumi faqat Prime vaqtida (yoki PRIME_SINCE dan oldin olingan)."""
    return {it for it, ts in rows if prime or it not in PRIME or (ts or 0) < PRIME_SINCE}


def sanitize(look, owned=()):
    """Faqat mavjud va egalik qilinadigan (yoki bepul) qismlar qoladi."""
    out = {}
    for part, variants in CATALOG.items():
        v = (look or {}).get(part)
        ok = v in variants and (variants[v] == 0 or f'{part}:{v}' in owned)
        out[part] = v if ok else DEFAULT[part]
    return out


def random_look(seed, rich=False, ny=None):
    """Tasodifiy ko'rinish: oddiy o'yinchiga faqat bepul qismlardan, botlarga (rich) — pullik bezaklar bilan.
    Bayram mavsumida (ny) botlar ko'pincha yangi yil kiyimida: qalpoq, kiyim, aksessuar — «Jańa jıl» to'plamidan."""
    r = random.Random(seed)
    free = lambda part: [v for v, p in CATALOG[part].items() if p == 0]
    look = dict(DEFAULT)
    for part in ('skin', 'hair', 'hc', 'oc'):
        look[part] = r.choice(free(part))
    if rich:
        ny = season.on() if ny is None else ny
        skip = PRIME | GONE | (set() if ny else NY)
        for part, chance in (('hat', .5), ('gl', .35), ('beard', .35), ('outfit', .7), ('acc', .4), ('chair', .6), ('hair', .5)):
            if r.random() < chance:
                look[part] = r.choice([v for v, pr in CATALOG[part].items() if pr != G and f'{part}:{v}' not in skip])
        if ny:
            for part, chance in (('hat', .75), ('outfit', .35), ('acc', .35), ('beard', .12), ('chair', .15)):
                if r.random() < chance:
                    look[part] = r.choice([v for v, pr in CATALOG[part].items() if f'{part}:{v}' in NY and pr != G])
            if look['beard'] == 'ayaz':                       # oq soqol — Ayaz ata: qalpog'i va to'ni bilan
                look['hat'], look['outfit'] = 'santa', 'santa'
    return look


def packs(admin=False):
    return ([TEST_PACK] if admin else []) + PACKS


def pack(pid, admin=False):
    return next((p for p in packs(admin) if p[0] == pid), None)
