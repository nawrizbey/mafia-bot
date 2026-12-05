"""Bayram mavsumi — «Jańa jıl» (01.12.2026, Nauka: «oyınǵa jańa jıl shuqın kirgiziw kerek: hámme jerde jańa jılǵa mas kiyimler,
hár túrli muzıkalar, Jingle Bells… men oylamaǵan nárselerdi de»).

Mavsum ichida: mijozda qor, bezatilgan shahar va stol, Ayaz ata qalpog'i, yangi yil kuylari; do'konda «Jańa jıl» to'plami
(faqat mavsumda sotiladi, olinganlari egasida abadiy qoladi); har kuni bitta sovg'a; yangi yilgacha sanoq va yarim tunda salyut.

Kalit: NEWYEAR (.env) — 1: majburan yoqilgan, 0: o'chirilgan, bo'sh (sukut): sana bo'yicha — 1-dekabrdan 14-yanvarga qadar (server vaqti).
"""
import datetime, os, time

START = (12, 1)                    # mavsum boshlanadi (oy, kun) — shu kundan
END = (1, 14)                      # tugaydi — shu kun ham kiradi


def _mode():
    return os.environ.get("NEWYEAR", "").strip()


def on(now=None):
    m = _mode()
    if m in ("0", "1"):
        return m == "1"
    d = datetime.datetime.fromtimestamp(now if now is not None else time.time()).date()
    return (d.month, d.day) >= START or (d.month, d.day) <= END


def target(now=None):
    """Keyingi (yoki shu mavsumdagi) yangi yil yarim tuni — server vaqti bo'yicha: (unix vaqti, yil).
    Yanvarda — o'tib ketgan yarim tun (mijoz «2027-jıl qutlı bolsın» deb ko'rsatadi)."""
    d = datetime.datetime.fromtimestamp(now if now is not None else time.time())
    year = d.year if d.month <= 6 else d.year + 1
    return int(datetime.datetime(year, 1, 1).timestamp()), year


def info(now=None):
    """Mijozga: {'on': bool, 'at': yarim tun (unix), 'year': 2027, 'now': server vaqti} — mijoz telefon soatiga emas, serverga qarab sanaydi."""
    now = time.time() if now is None else now
    at, year = target(now)
    return {"on": on(now), "at": at, "year": year, "now": int(now)}


def day_kind(now=None):
    """Sovg'a turi: 'eve' — 31-dekabr va 1-yanvar (kafolatli bayram buyumi), 'dec' — dekabr, 'jan' — yanvar."""
    d = datetime.datetime.fromtimestamp(now if now is not None else time.time()).date()
    if (d.month, d.day) in ((12, 31), (1, 1)):
        return "eve"
    return "dec" if d.month == 12 else "jan"
