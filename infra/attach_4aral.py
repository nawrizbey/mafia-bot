#!/usr/bin/env python3
"""4aral.uz nginx saytiga Mafia Mini App yo'lini (/mafia/) qo'shadi yoki olib tashlaydi. Serverda root sifatida ishlatiladi.

    python3 attach_4aral.py          # qo'shish yoki yangilash (o'zgarish bo'lmasa — hech narsa qilmaydi)
    python3 attach_4aral.py remove   # olib tashlash

Avval zaxira nusxa olinadi; `nginx -t` o'tmasa eski holat tiklanadi. Mavjud location'larga tegilmaydi.
"""
import os, shutil, subprocess, sys, time

P = os.path.realpath("/etc/nginx/sites-enabled/4aral.uz")
BEGIN, END = "    # --- Mafia Mini App", "    # --- /Mafia Mini App\n\n"
BLOCK = BEGIN + """ (@Mafiakkbot, vaqtinchalik shu domenda) -> 127.0.0.1:8765
    location = /mafia { return 301 /mafia/$is_args$args; }
    location = /mafia/ws {
        proxy_pass http://127.0.0.1:8765/ws;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header Cookie "";
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
        proxy_buffering off;
    }
    location /mafia/ {
        proxy_pass http://127.0.0.1:8765/;
        proxy_set_header Host $host;
        proxy_set_header Cookie "";
        gzip on;
        gzip_proxied any;
        gzip_min_length 1024;
        gzip_types text/css text/javascript application/javascript application/json image/svg+xml;
    }
""" + END

s = open(P).read()
remove = len(sys.argv) > 1 and sys.argv[1] == "remove"
if remove:
    if BEGIN not in s:
        sys.exit("nginx: /mafia/ ulanmagan")
    new = s[:s.index(BEGIN)] + s[s.index(END) + len(END):]
elif BEGIN in s:
    i, j = s.index(BEGIN), s.index(END) + len(END)
    if s[i:j] == BLOCK:
        print("nginx: /mafia/ allaqachon ulangan")
        sys.exit(0)
    new = s[:i] + BLOCK + s[j:]                           # sozlama o'zgargan — yangisiga almashtiriladi
else:
    i = s.rindex("    location / {")                      # asosiy (oxirgi) server blokidagi umumiy location oldidan
    new = s[:i] + BLOCK + s[i:]
bak = f"{P}.bak-mafia-{time.strftime('%Y%m%d-%H%M%S')}"
shutil.copy2(P, bak)
open(P, "w").write(new)
if subprocess.run(["nginx", "-t"], capture_output=True).returncode != 0:
    shutil.copy2(bak, P)
    sys.exit("nginx -t xato berdi — eski sozlama tiklandi")
subprocess.run(["systemctl", "reload", "nginx"], check=True)
print(f"nginx: /mafia/ {'olib tashlandi' if remove else 'ulandi'}; zaxira: {bak}")
