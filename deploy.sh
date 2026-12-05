#!/bin/bash
# Mafia Mini App'ni serverga qo'yadi. DIQQAT: bot qayta ishga tushadi — ketayotgan o'yin to'xtaydi.
#   ./deploy.sh         — kod + xizmatni yangilash (ishga tushmasa, avvalgi holatga qaytaradi).
#                         Reytingli o'yin ketayotgan bo'lsa, tugashini 15 daqiqagacha kutadi; `./deploy.sh now` — kutmasdan.
#   ./deploy.sh nginx   — bir marta: 4aral.uz saytiga /mafia/ yo'lini ulash (zaxira bilan; `remove` — olib tashlash)
#   ./deploy.sh tts     — bir marta: jonli ovoz modeli (KazEmoTTS, ~1,3 GB) va muhitini /opt/mafia-tts ga o'rnatish.
#                         Model o'rnatilgan bo'lsa, oddiy ./deploy.sh ovoz xizmatini (mafia-tts) faqat fayllari o'zgarganda yangilaydi.
#   ./deploy.sh asr     — bir marta: ovoz tekshiruvi modeli (facebook/mms-1b-all, ~3,7 GB) va muhitini /opt/mafia-asr ga o'rnatish.
#                         O'rnatilgan bo'lsa, oddiy ./deploy.sh tekshiruv xizmatini (mafia-asr) ham yangilab, yoqib qo'yadi.
set -e
cd "$(dirname "$0")"
APP_URL=https://4aral.uz/mafia

# 05.12.2026 dan skript serverning O'ZIDA ham ishlaydi (kod endi /root/MafiaBot da yoziladi): «repetitor» degan masofaviy
# ssh/scp/rsync shu yerda mahalliy buyruqqa aylanadi — qolgan hamma qadamlar (kutish, nusxa, tekshiruv, qaytarish) o'zgarmaydi.
if [ -d /opt/mafia-bot ] && [ "$(id -u)" = 0 ]; then
  ssh() { [ "$1" = repetitor ] && shift; bash -c "$*"; }
  scp() { local a=() x; for x in "$@"; do [ "$x" = -q ] || a+=("${x#repetitor:}"); done; cp "${a[@]}"; }
  rsync() { local a=() x; for x in "$@"; do a+=("${x#repetitor:}"); done; command rsync "${a[@]}"; }
fi

if [ "$1" = "nginx" ]; then
  scp -q infra/attach_4aral.py repetitor:/opt/mafia-bot/attach_4aral.py
  ssh repetitor "python3 /opt/mafia-bot/attach_4aral.py $2"
  exit 0
fi

if [ "$1" = "tts" ]; then
  SRC=${KAZEMO_SRC:-/mnt/disk2/kazemotts}
  ssh repetitor "mkdir -p /opt/mafia-tts/scripts"
  rsync -a --exclude '__pycache__' --exclude '.git' --exclude 'filelists' "$SRC/repo" "$SRC/ckpt_tts" "$SRC/ckpt_voc" "$SRC/pydeps" repetitor:/opt/mafia-tts/
  ssh repetitor "set -e; cd /opt/mafia-tts; [ -d .venv ] || python3 -m venv .venv
    .venv/bin/pip install -q --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch
    .venv/bin/pip install -q --no-cache-dir numpy soundfile lameenc
    .venv/bin/python -c 'import torch, numpy, soundfile, lameenc; print(\"muhit tayyor: torch\", torch.__version__)'"
  echo "Model o'rnatildi. Xizmatni yoqish uchun: ./deploy.sh"
  exit 0
fi

if [ "$1" = "asr" ]; then
  ssh repetitor "set -e; mkdir -p /opt/mafia-asr; cd /opt/mafia-asr; [ -d .venv ] || python3 -m venv .venv
    .venv/bin/pip install -q --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch
    .venv/bin/pip install -q --no-cache-dir transformers soundfile numpy safetensors huggingface_hub
    HF_HOME=/opt/mafia-asr/hf .venv/bin/python -c \"from huggingface_hub import snapshot_download as d; d('facebook/mms-1b-all', allow_patterns=['*.json', 'model.safetensors', 'adapter.kaa.safetensors'])\"
    chmod -R a+rX /opt/mafia-asr/hf"
  echo "Model o'rnatildi. Xizmatni yoqish uchun: ./deploy.sh"
  exit 0
fi

HZ() { ssh repetitor "curl -s -m 3 localhost:8765/healthz" | python3 -c "import sys, json; print(json.load(sys.stdin).get('$1', 0))" 2>/dev/null || echo 0; }
if [ "$(HZ tour)" != "0" ] && [ "$1" != "now" ]; then      # rayonlar turniri ketyapti: restart uni buzadi
  echo "Turnir ketyapti — deploy qilinmadi (majburan: ./deploy.sh now)"; exit 3
fi
if [ "$1" != "now" ] && [ "$(HZ resume)" = "1" ]; then     # server o'yinlarni saqlab, qayta ishga tushgach davom ettiradi — kutish shart emas
  echo "O'yinlar saqlanadi va davom etadi — kutmasdan deploy qilinadi"
elif [ "$1" != "now" ]; then                              # reytingli o'yinni uzib qo'ymaslik uchun kutamiz
  for i in $(seq 1 90); do
    R=$(HZ rated)
    [ "$R" = "0" ] && break
    [ "$i" = "1" ] && echo "Reytingli o'yin ketyapti — tugashini kutaman (15 daqiqagacha; darhol: ./deploy.sh now)"
    sleep 10
  done
fi

# Server modullari: yangi modul qo'shilsa SHU ro'yxatga yoziladi (aks holda serverga bormaydi va bot ishga tushmaydi)
PY="server.py speech.py tgbot.py texts.py db.py cosmetics.py meta.py regions.py elo.py tour.py stats.py quiz.py voicecheck.py season.py faq.py"
for f in $PY; do [ -f "$f" ] || { echo "XATO: $f yo'q"; exit 1; }; done
python3 -m py_compile $PY || { echo "XATO: sintaksis"; exit 1; }
# Deploy oldidan nusxa: baza (SQLite backup API) va kod — ishga tushmasa kod ham shundan qaytariladi (baza qaytarilmaydi: yangi yozuvlar yo'qolmasin)
TS=$(date +%Y%m%d-%H%M%S)
ssh repetitor "set -e; mkdir -p /opt/backups/mafia-code-$TS
  [ -f /opt/mafia-bot/mafia.db ] && python3 -c \"import sqlite3; s=sqlite3.connect('/opt/mafia-bot/mafia.db'); d=sqlite3.connect('/opt/backups/mafia-$TS.db'); s.backup(d); d.close(); s.close()\"
  cp -a /opt/mafia-bot/*.py /opt/mafia-bot/web /opt/backups/mafia-code-$TS/ 2>/dev/null || true
  chmod 600 /opt/backups/mafia-$TS.db 2>/dev/null || true" || { echo "XATO: nusxa olinmadi — deploy to'xtatildi"; exit 1; }
echo "Nusxa: /opt/backups/mafia-$TS.db, /opt/backups/mafia-code-$TS/"
rsync -a --delete web/ repetitor:/opt/mafia-bot/web/
scp -q $PY badwords.txt test_app.py test_tgbot.py infra/backup_db.py repetitor:/opt/mafia-bot/
# Ovoz xizmatlari (jonli ovoz, ovoz tekshiruvi) FAQAT o'z fayllari o'zgarganda qayta ishga tushadi (01.12.2026, Nauka «Ауа»): har deployda
# qayta ishga tushirish modelni qaytadan yuklatardi (~1 daqiqa boshlovchi ismlarsiz) — bir kunda 5 deploy o'yinchilarga «ovoz uzildi» bo'lib
# ko'rindi. TTS/ASR: 0 — model yo'q, 1 — bor va o'zgarmagan (faqat ishlab turganini tekshiradi), 2 — fayllar yangilandi (qayta ishga tushadi).
same() { [ "$(cat "${@:2}" | md5sum | cut -c1-32)" = "$(ssh repetitor "cat $1 2>/dev/null | md5sum | cut -c1-32")" ]; }
TTS=0                                                     # jonli ovoz: model o'rnatilgan bo'lsa (./deploy.sh tts)
if ssh repetitor "test -x /opt/mafia-tts/.venv/bin/python"; then
  TTS=1
  if ! same "/opt/mafia-tts/tts_server.py /opt/mafia-tts/scripts/say.py /etc/systemd/system/mafia-tts.service" tts/tts_server.py tts/say.py infra/mafia-tts.service; then
    TTS=2
    scp -q tts/tts_server.py repetitor:/opt/mafia-tts/tts_server.py
    scp -q tts/say.py repetitor:/opt/mafia-tts/scripts/say.py
    scp -q infra/mafia-tts.service repetitor:/etc/systemd/system/mafia-tts.service
  fi
fi
ASR=0                                                     # ovoz tekshiruvi: model o'rnatilgan bo'lsa (./deploy.sh asr)
if ssh repetitor "test -x /opt/mafia-asr/.venv/bin/python && test -d /opt/mafia-asr/hf"; then
  ASR=1
  if ! same "/opt/mafia-asr/asr_server.py /etc/systemd/system/mafia-asr.service" asr/asr_server.py infra/mafia-asr.service; then
    ASR=2
    scp -q asr/asr_server.py repetitor:/opt/mafia-asr/asr_server.py
    scp -q infra/mafia-asr.service repetitor:/etc/systemd/system/mafia-asr.service
  fi
fi
ST=("yo'q" "o'zgarmagan — tegilmaydi" "yangilanadi")
echo "Ovoz xizmatlari: jonli ovoz — ${ST[$TTS]}, tekshiruv — ${ST[$ASR]}"
scp -q infra/mafia-bot.service repetitor:/opt/mafia-bot/mafia-bot.service.new
scp -q infra/mafia-backup.service infra/mafia-backup.timer repetitor:/etc/systemd/system/
ssh repetitor "set -e
  cd /opt/mafia-bot
  U=/etc/systemd/system/mafia-bot.service
  cp -n \$U /opt/mafia-bot/mafia-bot.service.prev
  grep -q '^APP_URL=' .env && sed -i 's#^APP_URL=.*#APP_URL=$APP_URL#' .env || printf 'APP_URL=$APP_URL\nPORT=8765\n' >> .env
  # Telegram Stars: boshida faqat bot egasi sinay oladi (PAY_MODE=admin); hammaga ochish uchun .env da PAY_MODE=on
  grep -q '^PAY_MODE=' .env || printf 'PAY_MODE=admin\nADMIN_ID=123456789\n' >> .env
  # xizmat root emas, alohida foydalanuvchi (mafia) nomidan ishlaydi; baza fayllari unga tegishli
  id -u mafia >/dev/null 2>&1 || useradd --system --no-create-home --home-dir /opt/mafia-bot --shell /usr/sbin/nologin mafia
  mkdir -p /opt/backups/mafia-daily
  chown mafia:mafia /opt/mafia-bot /opt/backups/mafia-daily
  chown mafia:mafia /opt/mafia-bot/mafia.db* 2>/dev/null || true
  if [ $TTS != 0 ]; then                                  # ovoz xizmati alohida: to'xtab qolsa ham o'yin umumiy jumlalar bilan davom etadi
    grep -q '^TTS_URL=' .env || printf 'TTS_URL=http://127.0.0.1:8767\n' >> .env
    if [ $TTS = 2 ]; then systemctl daemon-reload && systemctl enable -q mafia-tts && systemctl restart mafia-tts
    else systemctl is-active -q mafia-tts || systemctl start mafia-tts; fi       # o'zgarmagan — ishlab turgan bo'lsa tegilmaydi
  fi
  if [ $ASR != 0 ]; then                                  # ovoz tekshiruvi alohida: to'xtab qolsa ham o'yin buzilmaydi
    grep -q '^ASR_URL=' .env || printf 'ASR_URL=http://127.0.0.1:8768\n' >> .env
    if [ $ASR = 2 ]; then systemctl daemon-reload && systemctl enable -q mafia-asr && systemctl restart mafia-asr
    else systemctl is-active -q mafia-asr || systemctl start mafia-asr; fi
  fi
  # ismlarni AI bilan tekshirish: .env da ANTHROPIC_API_KEY bo'lsa, kutubxona o'rnatiladi (bo'lmasa — faqat qoidalar)
  if grep -q '^ANTHROPIC_API_KEY=' .env && ! .venv/bin/python -c 'import anthropic' 2>/dev/null; then .venv/bin/pip install -q anthropic; fi
  cp \$U /opt/mafia-bot/mafia-bot.service.last
  cp /opt/mafia-bot/mafia-bot.service.new \$U
  systemctl daemon-reload && systemctl restart mafia-bot
  systemctl enable -q --now mafia-backup.timer
  sleep 6
  if ! systemctl is-active -q mafia-bot || ! curl -sf -m 3 localhost:8765/healthz >/dev/null; then
    echo 'XATO: yangi versiya ishga tushmadi — avvalgisiga qaytarilmoqda'
    journalctl -u mafia-bot -n 15 --no-pager | cut -c1-220
    cp /opt/mafia-bot/mafia-bot.service.last \$U
    cp -a /opt/backups/mafia-code-$TS/*.py /opt/mafia-bot/ && rsync -a --delete /opt/backups/mafia-code-$TS/web/ /opt/mafia-bot/web/   # avvalgi kod
    systemctl daemon-reload && systemctl restart mafia-bot
    exit 1
  fi
  systemctl is-active mafia-bot
  curl -s localhost:8765/healthz; echo
  journalctl -u mafia-bot -n 4 --no-pager | cut -c1-200"
