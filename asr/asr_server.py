"""Mafia: o'yindagi ovozni matnga aylantirish xizmati (facebook/mms-1b-all + qoraqalpoq adapteri «kaa», kirill yozuvida).
Shikoyat tushganda server o'sha o'yinchining oxirgi ovozini shu yerga yuboradi va so'kinish bor-yo'qligini tekshiradi.

    HF_HOME=/opt/mafia-asr/hf .venv/bin/python -I asr_server.py            (faqat 127.0.0.1:8768 da tinglaydi)

POST /asr        tana: o'yin formatidagi mu-law (16 kHz, 1 bayt: belgi 128 | round(ln(1+255|x|)/ln256·127))
                 → {"text": "...", "words": [[so'z, boshlanishi_s, oxiri_s], …], "dur": s, "ms": hisob vaqti}
POST /ogg?seg=0.5-1.9,4.0-5.2   tana: o'sha mu-law → audio/ogg (Opus, 16 kHz). seg bo'lmasa — hammasi; bo'laklar orasida 0,3 s jimlik.
GET  /healthz    → {"ok": true, "loaded": bool, "done": n, "rtf": hisob vaqti / ovoz uzunligi}

Model birinchi so'rovda yuklanadi (~4 GB) va ASR_IDLE soniya ishlatilmasa xotiradan chiqariladi (shikoyat kam bo'ladi). Bir vaqtda bitta
so'rov hisoblanadi. Uzun ovoz CHUNK soniyalik bo'laklarga (jim joyidan) bo'linadi."""
import os, io, json, time, math, threading, gc, ctypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
import numpy as np

os.environ.setdefault("HF_HUB_OFFLINE", "1")
PORT = int(os.environ.get("ASR_PORT", "8768"))
THREADS = int(os.environ.get("THREADS", "3"))
IDLE = float(os.environ.get("ASR_IDLE", "1200"))
MODEL = os.environ.get("ASR_MODEL", "facebook/mms-1b-all")
LANG = os.environ.get("ASR_LANG", "kaa")
INT8 = os.environ.get("ASR_INT8", "0") == "1"                # torch dinamik kvantlash (tezroq, sal kamroq aniq)
SR, MAX_SEC, CHUNK = 16000, 200, 20.0
LN = math.log(256)
STAT = {"done": 0, "audio": 0.0, "cpu": 0.0, "errors": 0, "loads": 0}
lock = threading.Lock()
M = {"model": None, "proc": None, "used": 0.0}


def ulaw(b):
    a = np.frombuffer(b, dtype=np.uint8).astype(np.int32)
    v = (np.exp((a & 127) / 127 * LN) - 1) / 255
    return np.where(a & 128, -v, v).astype(np.float32)


def load():
    if M["model"] is not None:
        return
    import torch
    from transformers import AutoProcessor, Wav2Vec2ForCTC
    torch.set_num_threads(THREADS)
    t = time.time()
    proc = AutoProcessor.from_pretrained(MODEL, target_lang=LANG)
    model = Wav2Vec2ForCTC.from_pretrained(MODEL, target_lang=LANG, ignore_mismatched_sizes=True).eval()
    if INT8:                                                # joyida (inplace): nusxa olinmaydi — xotira ~4 GB emas, ~1,5 GB
        torch.ao.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)
        gc.collect()
        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except OSError:
            pass
    M.update(model=model, proc=proc)
    STAT["loads"] += 1
    print(f"model yuklandi: {time.time() - t:.1f} s (int8={INT8})", flush=True)


def unload():
    M.update(model=None, proc=None)
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except OSError:
        pass
    print("model xotiradan chiqarildi", flush=True)


def cuts(x):
    """Uzun ovozni CHUNK atrofidagi bo'laklarga bo'ladi — chegarani eng jim 40 ms ga qo'yadi (so'z o'rtasidan kesmaslik uchun)."""
    n, step, out, i = len(x), int(CHUNK * SR), [], 0
    while n - i > step * 1.3:
        lo, hi = i + int(step * 0.7), i + step
        w = 640
        e = [float(np.sum(x[j:j + w] ** 2)) for j in range(lo, hi, w)]
        j = lo + w * int(np.argmin(e))
        out.append((i, j))
        i = j
    out.append((i, n))
    return out


def transcribe(x):
    import torch
    load()
    proc, model = M["proc"], M["model"]
    ratio = model.config.inputs_to_logits_ratio / SR          # bitta logit kadri — 20 ms
    words, texts = [], []
    for a, b in cuts(x):
        part = x[a:b]
        if len(part) < SR // 4 or float(np.max(np.abs(part))) < 0.005:
            continue
        inp = proc(part, sampling_rate=SR, return_tensors="pt")
        with torch.inference_mode():
            logits = model(**inp).logits
        ids = torch.argmax(logits, dim=-1)[0]
        dec = proc.tokenizer.decode(ids, output_word_offsets=True)
        texts.append(dec.text if hasattr(dec, "text") else dec["text"])
        offs = dec.word_offsets if hasattr(dec, "word_offsets") else dec["word_offsets"]
        for w in offs:
            words.append([w["word"], round(a / SR + w["start_offset"] * ratio, 2), round(a / SR + w["end_offset"] * ratio, 2)])
    return " ".join(t for t in texts if t).strip(), words


def ogg(x, segs):
    import soundfile as sf
    if segs:
        gap, parts = np.zeros(int(0.3 * SR), dtype=np.float32), []
        for t0, t1 in segs:
            s = x[max(0, int(t0 * SR)):min(len(x), int(t1 * SR))]
            if len(s):
                n = min(len(s) // 2, int(0.02 * SR))           # bo'lak chetlari yumshoq — chiqillamasin
                if n:
                    s = s.copy(); s[:n] *= np.linspace(0, 1, n); s[-n:] *= np.linspace(1, 0, n)
                parts += [s, gap]
        x = np.concatenate(parts[:-1]) if parts else x[:0]
    buf = io.BytesIO()
    sf.write(buf, np.clip(x, -1, 1), SR, format="OGG", subtype="OPUS")
    return buf.getvalue()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/healthz"):
            return self.reply(200, {"ok": True, "loaded": M["model"] is not None, "done": STAT["done"], "loads": STAT["loads"],
                                    "errors": STAT["errors"], "rtf": round(STAT["cpu"] / STAT["audio"], 3) if STAT["audio"] else None})
        self.reply(404, {"err": "yo'q"})

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= MAX_SEC * SR:
            return self.reply(400, {"err": "ovoz uzunligi"})
        x = ulaw(self.rfile.read(n))
        try:
            if u.path == "/asr":
                with lock:
                    t = time.time()
                    text, words = transcribe(x)
                    ms = (time.time() - t) * 1000
                    M["used"] = time.time()
                STAT["done"] += 1; STAT["audio"] += len(x) / SR; STAT["cpu"] += ms / 1000
                return self.reply(200, {"text": text, "words": words, "dur": round(len(x) / SR, 2), "ms": round(ms)})
            if u.path == "/ogg":
                segs = []
                for s in (parse_qs(u.query).get("seg") or [""])[0].split(","):
                    if "-" in s:
                        a, b = s.split("-", 1)
                        segs.append((float(a), float(b)))
                return self.reply(200, ogg(x, segs), "audio/ogg")
        except Exception as e:
            STAT["errors"] += 1
            print("xato:", type(e).__name__, e, flush=True)
            return self.reply(500, {"err": type(e).__name__})
        self.reply(404, {"err": "yo'q"})


def idle_loop():
    while True:
        time.sleep(30)
        with lock:
            if M["model"] is not None and time.time() - M["used"] > IDLE:
                unload()


if __name__ == "__main__":
    threading.Thread(target=idle_loop, daemon=True).start()
    if os.environ.get("ASR_PRELOAD") == "1":
        with lock:
            load(); M["used"] = time.time()
    print(f"ASR xizmati: 127.0.0.1:{PORT} (til {LANG}, {THREADS} yadro)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
