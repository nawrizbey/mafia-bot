"""Rayonlar: Qoraqalpog'iston Respublikasining 16 tumani va Nukus shahri. Har rayonning o'z stoli (kodi R01…R17) va rasmiy Telegram guruhi bo'ladi.
«Boshqa hudud» (OTHER) — Qoraqalpog'istondan tashqaridagi o'yinchilar uchun: umumiy stolda o'ynaydi, turnirga vakil yubormaydi."""

DISTRICTS = {
    1: "Ámiwdárya", 2: "Beruniy", 3: "Bozataw", 4: "Kegeyli", 5: "Qanlıkól", 6: "Qaraózek",
    7: "Qońırat", 8: "Moynaq", 9: "Nókis rayonı", 10: "Taqıyatas", 11: "Taxtakópir", 12: "Tórtkúl",
    13: "Xojeli", 14: "Shımbay", 15: "Shomanay", 16: "Ellikqala", 17: "Nókis qalası",
}
OTHER = 99                                     # «Boshqa hudud»
COMMON = "R00"                                 # umumiy stol kodi
CHANGE_GAP = 30 * 86400                        # rayonni shuncha vaqtda bir marta o'zgartirish mumkin (turnir oldidan ko'chib yurmaslik uchun)


def valid(d):
    return d in DISTRICTS or d == OTHER


def code(d):
    """Rayon stolining kodi; rayon tanlanmagan yoki «boshqa hudud» — umumiy stol."""
    return f"R{d:02d}" if d in DISTRICTS else COMMON


def of_code(c):
    """Stol kodidan rayon raqami (rayon stoli bo'lmasa 0)."""
    c = str(c or "")
    d = int(c[1:]) if len(c) == 3 and c[0] == "R" and c[1:].isdigit() else 0
    return d if d in DISTRICTS else 0


def name(d, other="Basqa aymaq"):
    return DISTRICTS.get(d) or (other if d == OTHER else "")


def title(c, common="Ulıwma stol"):
    """Stol nomi kodidan: «Shımbay stolı» / umumiy stol."""
    d = of_code(c)
    return (DISTRICTS[d] + " stolı") if d else common
