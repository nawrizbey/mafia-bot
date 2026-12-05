#!/bin/bash
# Sinov serveri (faqat 127.0.0.1:8766, Telegram imzosisiz kirish yoqilgan). Ishlab turgan botga tegmaydi.
cd /opt/mafia-bot-dev
[ -f dev.pid ] && kill "$(cat dev.pid)" 2>/dev/null
sleep 0.5
DEV_AUTH=1 BOT=0 PORT=8766 DB_PATH=/opt/mafia-bot-dev/dev.db T_NIGHT=${T_NIGHT:-30} T_DAY=${T_DAY:-40} T_VOTE=${T_VOTE:-25} \
  nohup /opt/mafia-bot/.venv/bin/python server.py > dev.log 2>&1 &
echo $! > dev.pid
sleep 2
curl -s localhost:8766/healthz; echo
tail -2 dev.log
