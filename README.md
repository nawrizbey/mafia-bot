# Mafia — Telegram Mini App (qoraqalpoqcha)

Telegram ichida o'ynaladigan onlayn «Mafiya» o'yini: [@Mafiakkbot](https://t.me/Mafiakkbot), ilova `https://4aral.uz/mafia/`.
Boshlovchi ovozli (TTS), stolda 6–12 kishi, botlar bilan to'ldirish, reyting (Elo), mavsum va turnirlar, do'kon, do'st chaqirish.

> Bu — **ko'rib chiqish (code review) uchun tayyorlangan nusxa**, git tarixisiz. Ishlayotgan versiya: 06.12.2026.
> Olib tashlangan: `.env` va bazalar, marketing materiallari (`promo/`), ichki hujjatlar, tahlil skriptlari (`tools/`),
> musiqa va ovoz fayllari (`web/music`, `web/voice`, `web/video`). Karta raqami va haqiqiy Telegram ID'lar test qiymatlariga almashtirilgan.

## Texnologiyalar

- **Backend:** Python 3, `aiohttp` (HTTP + WebSocket bitta jarayonda), `python-telegram-bot`, SQLite (WAL).
- **Frontend:** bitta sahifali ilova, freymvorksiz: `web/index.html`, `web/app.js`, `web/style.css`, `web/char.js` (personaj chizish).
- **Ovoz:** alohida TTS servisi (`tts/`) va nutqni tanish ASR servisi (`asr/`), `speech.py` orqali.
- **Server:** systemd + nginx (`infra/`), `deploy.sh` — o'yinlar tugashini kutadi, bazani zaxiralaydi, testlar, qayta ishga tushirish, xatoda orqaga qaytarish.

## Tuzilishi

| Fayl | Vazifasi |
|---|---|
| `server.py` | Asosiy jarayon: HTTP/WebSocket (Telegram `initData` imzosini tekshirish), lobbi va stollar, **o'yin dvigateli** (`Room`, `night()`, `day()`, `winner()`), to'lovlar; Telegram botni ham shu ishga tushiradi |
| `bot.py` | Eski versiya — Telegram guruh ichida o'ynaladigan bot; hozir faqat `test_sim.py` ishlatadi |
| `tgbot.py` | Telegram bot: buyruqlar, guruh moderatsiyasi, admin panel, xabarnomalar |
| `db.py` | SQLite sxemasi va so'rovlar (foydalanuvchilar, o'yinlar, hamyon, ban, shikoyatlar, kirish jurnali) |
| `texts.py` | Barcha matnlar (qoraqalpoq lotin), rollar ro'yxati, do'kon buyumlari |
| `meta.py` | O'yindan tashqari rivojlanish: liga, XP va daraja, kunlik vazifalar, sandiq, yutuqlar, Prime, do'st chaqirish, Telegram Stars narxlari |
| `elo.py`, `season.py`, `tour.py` | Elo reyting (toza funksiyalar), «Jańa jıl» mavsumi, oylik rayonlar turniri |
| `stats.py` | Egasi uchun statistika sahifasi (brauzerda) |
| `speech.py`, `voicecheck.py` | Boshlovchi ovozi (qoraqalpoqcha → TTS), shikoyat tushganda stol ovozini tekshirish (so'kinish) |
| `quiz.py`, `faq.py`, `cosmetics.py`, `regions.py` | Viktorina, botdagi savol-javob (AIsiz), personaj bezaklari, 16 tuman + Nukus stollari |
| `test_app.py`, `test_tgbot.py`, `test_sim.py`, `test_elo.py` | Testlar (`HAMMASI OK` bilan tugashi kerak) |

## Ishga tushirish (lokal)

```bash
python3 -m venv .venv && .venv/bin/pip install aiohttp python-telegram-bot
cp .env.example .env            # tokenni yozing
./devrun.sh                      # sinov serveri 127.0.0.1:8766, Telegram imzosisiz
.venv/bin/python test_app.py     # testlar
.venv/bin/python test_tgbot.py
```

## Ko'rib chiquvchidan nima kutiladi

Xavfsizlik (kirish, to'lovlar, WebSocket orqali aldash), o'yin mantig'idagi xatolar, kod tuzilishi
(`server.py` va `test_app.py` juda katta), ishlash tezligi (bitta jarayon, SQLite), frontend.
Takliflarni Issue yoki fayl/qator ko'rsatib yozing.
