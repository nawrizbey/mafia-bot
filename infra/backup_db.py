#!/usr/bin/env python3
"""Mafia bazasining kunlik zaxira nusxasi: ishlab turgan bazadan xavfsiz ko'chirma (SQLite backup API).
/opt/backups/mafia-daily/ ichiga yoziladi, 14 kundan eskilari o'chiriladi. systemd timer (mafia-backup.timer) ishga tushiradi."""
import glob, os, sqlite3, time

SRC, DST, KEEP_DAYS = "/opt/mafia-bot/mafia.db", "/opt/backups/mafia-daily", 14
out = os.path.join(DST, time.strftime("mafia-%Y%m%d.db"))
src, dst = sqlite3.connect(SRC), sqlite3.connect(out)
with dst:
    src.backup(dst)
n = dst.execute("SELECT COUNT(*) FROM users").fetchone()[0]
dst.close(); src.close()
os.chmod(out, 0o600)
for f in glob.glob(os.path.join(DST, "mafia-*.db")):
    if os.path.getmtime(f) < time.time() - KEEP_DAYS * 86400:
        os.remove(f)
print(f"zaxira: {out} ({os.path.getsize(out)} bayt, {n} foydalanuvchi)")
