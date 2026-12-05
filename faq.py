"""Botdagi savol-javob (AIsiz, kecha-kunduz). O'yinchi botga oddiy matn yozsa yoki /jardem — mavzu tugmalari; kalit so'z topilsa
o'sha javob, topilmasa savol bot egasiga boradi (egasi o'sha xabarga «Reply» qilib javob beradi).
02.12.2026, Nauka: «API kalitsiz kompyuterda ishlashi kerak» — o'yinchilarga AI o'zi javob bermaydi (Anthropic qoidasi: obuna
shaxsiy ish uchun); javob loyihasini kompyuterdagi agent faqat egasiga beradi. Matnlar loyihasi: direktor/FAQ.md (Nauka tekshiradi)."""
import datetime, re

import meta

RULES = ("🎭 <b>Mafiya — qalay oynaladı?</b>\n"
         "Stolda tınısh xalıq hám jasırın mafiya otıradı. Hár kim óz rolin tek ózi kóredi.\n"
         "🌙 <b>Tún:</b> mafiya bir adamdı tańlaydı, doktor emleydi, komissar tekseredi.\n"
         "☀️ <b>Kún:</b> hámme sóylesedi hám gúmanlıǵa dawıs beredi. Eń kóp dawıs alǵan aqırǵı sózin aytadı, keyin qala «Asılsın» yamasa «Aqlansın» deydi.\n"
         "🏆 Mafiya hám manyak joq etilse — tınıshlar jeńedi. Mafiya qalǵanlarǵa teń bolsa — mafiya jeńedi.\n"
         "Tolıǵıraq: ilovada «❓ Qalay oynaladı».")
ROLES = ("🎭 <b>Roller</b>\n"
         "• <b>Tınısh</b> — mafiyanı tawıwı kerek\n"
         "• <b>Mafiya, Don</b> — túnde bir adamdı tańlaydı. Komissar Dondı tekserse, ol «tınısh» bolıp shıǵadı\n"
         "• <b>Doktor</b> — bir adamdı emleydi, birewdi izbe-iz eki tún emley almaydı\n"
         "• <b>Komissar</b> — birewdi tekseredi yamasa atadı\n"
         "• <b>Máshuqa</b> — birewdi túnge miymanǵa shaqıradı\n"
         "• <b>Qorǵawshı</b> — birewdi óz janı esabınan qorǵaydı\n"
         "• <b>Ańshı</b> — ólim aldınan birewdi atıp ketedi\n"
         "• <b>Manyak</b> — jalǵız óltiredi hám jalǵız jeńedi\n"
         "• <b>Diywana</b> — asılsa, jalǵız ózi jeńedi\n"
         "Óz avatarıńızdı bassańız, rolińizdi jáne kóresiz.")
PAY = ("💳 <b>Tólem</b>\n"
       "• Telegram Stars — ilovanıń ózinde, birden qosıladı.\n"
       "• Click, Payme yamasa naqd — ilovada «Alıw» → admin menen chat.\n"
       "{aks}"
       "Tóledińiz, biraq kelmedi me? «✍️ Adminge jazıw» dı basıp, chekti jiberiń.")
TOUR = ("🏆 <b>Turnir</b>\n"
        "• Turnir bolatuǵın kúni botta hám gruppalarda xabar shıǵadı, ilovada «Qatnasıw» túymesi payda boladı.\n"
        "• Kestege kiriw ushın keminde 5 oyın oynaw kerek.\n"
        "• Nátiyjeler turnir juwmaǵına shekem jasırın — hár kim tek óz ochkosın kóredi.\n"
        "• Sıylıqlar turnir xabarında jazıladı. 1-turnirde: 1-orın — 365 kún Prime + 3 000 💎, kestedegi hámmege — 7 kún Prime.")
TECH = ("🛠 <b>Bir nárse islemey tur ma?</b>\n"
        "• Ilova ashılmasa — Telegram'dı jańalań hám qaytadan ashıń.\n"
        "• Dawıs esitilmese — ilovada 🔊 túymesin tekseriń, telefon dawısın kóteriń.\n"
        "• Mikrofon islemese — telefon sazlamalarında Telegram'ǵa mikrofon ruqsatın beriń.\n"
        "• Oyın qatıp qalsa — ilovanı jabıp, qayta ashıń: oyın dawam etedi.\n"
        "Járdem bermese — «✍️ Adminge jazıw».")
ASK = "✍️ Sorawıńızdı bir xabar menen jazıń — admin oqıp, juwap beredi. Chek bolsa, súwretin jiberiń."
MENU = "❓ <b>Soraw-juwap</b>\nTemanı saylań yamasa sorawıńızdı jazıń 👇"
SENT = "📨 Sorawıńız adminge jiberildi — tez arada juwap beredi. Tómendegi túymelerde kóp sorawlardıń juwabı bar 👇"
ANSWER = "✉️ <b>Admin juwabı</b>\n\n{t}"


def _som(v):
    return f"{int(v):,}".replace(",", " ")


def _prime():
    s, pl = meta.prime_som(), {i: (st, d, g) for i, st, d, g in meta.prime_plans()}
    part = lambda k, name: f"{name} — {_som(s[k])} sum ({_som(pl[k][0])}⭐" + (f", +{_som(pl[k][2])} 💎)" if pl[k][2] else ")")
    return ("✦ <b>Prime</b> — bezew hám qolaylıq. Oyında ústinlik joq, hámme teń.\n"
            "• altın at hám Prime belgisi\n• teńge ×2 (oyın hám bonus)\n"
            "• +43 Prime bezew: taj, taxt, nurlar, ramkalar, milliy kiyimler\n"
            "• unvan, qosımsha ılaqtırıw buyımları, Prime rejimi hám ELO\n"
            f"💰 {part('w', 'Hápte')} · {part('m', 'Ay')} · {part('y', 'Jıl')}\n"
            "Alıw: ilovada ✦ Prime → «Alıw».")


def _aks_last():
    return meta.AKSIYA["to"] - datetime.timedelta(seconds=1)


def _aksiya():
    a = meta.AKSIYA
    return (f"🎉 <b>Qaraqalpaq tili bayramı aksiyası</b> — {_aks_last().day}-dekabr 23:59 ǵa shekem!\n"
            f"{_som(a['som'])} sum → {a['days']} kún Prime + {_som(a['coins'])} teńge + {a['gems']} 💎 + {a['picks']} bayram kiyimi.\n"
            "1) Ilovadaǵı aksiya kartasında «🔥 Aksiyanı alıw» → karta nomerin kóshiriń\n"
            f"2) Kartaǵa {_som(a['som'])} sum ótkeriń\n"
            "3) Chektiń súwretin usı botqa jiberiń — admin tekserip, hámmesin birden beredi.")


def _pay():
    return PAY.format(aks="• Aksiya waqtında — kartaǵa ótkerip, chekti usı botqa jiberiń.\n" if meta.aksiya_on() else "")


# (id, tugma, kalit so'zlar — kichik harf, lotin va kirill; javob). Tartib — ustuvorlik: birinchi mos kelgani olinadi.
ITEMS = [
    ("aks", "🎉 Aksiya", ("aksiya", "skidka", "chegirma", "9999", "9 999", "акция", "аксия", "скидка"), _aksiya),
    ("pay", "💳 Tólem", ("tólem", "tolem", "to'lov", "tolov", "tóle", "pul ", "karta", "click", "payme", "stars", "yulduz", "chek",
                        "төлем", "тўлов", "толов", "карта", "чек", "оплата"), _pay),
    ("prime", "✦ Prime", ("prime", "prayim", "praym", "premium", "vip", "прайм", "прем"), _prime),
    ("tour", "🏆 Turnir", ("turnir", "sıylıq", "siyliq", "sovg'a", "priz", "chempion", "турнир", "сыйлық", "чемпион"), lambda: TOUR),
    ("tech", "🛠 Texnik másele", ("islemey", "ishlamay", "ashılmay", "ashilmay", "ochilmay", "dawıs", "dawis", "ovoz", "mikrofon", "qatıp",
                                 "qatip", "qotib", "xato", "ислемей", "ишламай", "ашылмай", "микрофон", "даўыс", "овоз", "қатып", "ошибка"), lambda: TECH),
    ("roles", "🎭 Roller", ("rol", "doktor", "komissar", "manyak", "diywana", "máshuqa", "mashuqa", "qorǵawshı", "qorgawshi", "ańshı",
                           "anshi", "роль", "доктор", "комиссар", "маньяк", "дийўана"), lambda: ROLES),
    ("rules", "📜 Qaǵıydalar", ("qaǵıyda", "qagiyda", "qalay oyna", "qanday o'yna", "qoida", "rules", "қағыйда", "қалай ойна", "қоида",
                              "правила"), lambda: RULES),
]
GREET = re.compile(r"^(sálem|salem|salom|assalaw|assalom|ассалау|ассалом|сәлем|салем|салом|привет|hi|hello|start|qalaysań|qalaysan|"
                   r"jaqsı|jaqsi|raxmet|rahmat|рахмет|рахмат|ok|okay|ок|ha|awa|ауа|ҳа|yaq|яқ)\b", re.I)


def items():
    """Hozir ko'rinadigan mavzular: aksiya faqat o'z vaqtida."""
    return [it for it in ITEMS if it[0] != "aks" or meta.aksiya_on()]


def norm(text):
    t = (text or "").lower().replace("ʻ", "'").replace("’", "'").replace("`", "'").replace("ʼ", "'")
    return re.sub(r"\s+", " ", t).strip() + " "


def find(text):
    """Matndan mavzu: mos kelgan birinchi mavzu id si yoki None."""
    t = norm(text)
    for i, _lab, keys, _fn in items():
        if any(re.search(r"(?<!\w)" + re.escape(k), t) for k in keys):   # so'z boshidan: «parol» → «rol» emas
            return i
    return None


def answer(item_id):
    for i, _lab, _keys, fn in items():
        if i == item_id:
            return fn()
    return None


def is_small_talk(text):
    """Salom, rahmat, «ha» kabi qisqa gaplar — egasiga yuborilmaydi, faqat mavzu tugmalari chiqadi."""
    t = norm(text).strip()
    return len(t) < 4 or (len(t) <= 40 and bool(GREET.match(t)))


def buttons():
    """Inline klaviatura qatorlari uchun (matn, callback_data) juftlari: 2 tadan, oxirida «Adminge jazıw»."""
    its = [(lab, f"fq:{i}") for i, lab, _k, _f in items()]
    rows = [its[k:k + 2] for k in range(0, len(its), 2)]
    return rows + [[("✍️ Adminge jazıw", "fq:ask")]]
