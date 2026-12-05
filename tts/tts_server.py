"""Mafia jonli ovoz xizmati: KazEmoTTS modelini xotirada ushlab turadi va so'rov bo'yicha jumlani MP3 qilib beradi.

    KAZEMO_ROOT=/opt/mafia-tts .venv/bin/python -I tts_server.py          (faqat 127.0.0.1:8767 da tinglaydi)

POST /say  {"text": "Айбек асылды.", "emo": "sad", "spk": "M2", "len": 1.1, "pitch": 1.0, "seed": 1234, "steps": 10, "prio": 5, "wait": 20}
           → audio/mpeg (22,05 kHz mono). Matn — qozoq kirill yozuvida (speech.py o'giradi).
GET  /healthz → {"ok": true, "queue": n, "made": n, "rtf": hisob vaqti / ovoz uzunligi}

Bir vaqtda bitta jumla hisoblanadi; navbat ustuvorlik bo'yicha (prio kichik — oldin). So'rov navbatda "wait" soniyadan ortiq
tursa, tashlab yuboriladi (504) — kechikkan gap kerak emas. pitch — ovoz balandligi (botlarni bir-biridan farqlash uchun): tovush qayta
namunalanadi, tezlik esa len bilan to'g'rilanadi. Balandlik eski yozib olingan jumlalar bilan bir xil (-16 LUFS atrofida).
"""
import sys, os, json, time, threading, queue, itertools
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.environ.get('KAZEMO_ROOT') or os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT + '/scripts')
os.environ.setdefault('KAZEMO_ROOT', ROOT)
os.environ.setdefault('THREADS', '3')
import numpy as np, torch, lameenc
import say

PORT = int(os.environ.get('TTS_PORT', '8767'))
WAIT = float(os.environ.get('TTS_WAIT', '20'))             # so'rov navbatda shuncha soniyadan ortiq kutmaydi (so'rovda "wait" bilan o'zgartiriladi)
MAX_Q = int(os.environ.get('TTS_MAX_QUEUE', '60'))
MAX_TEXT = 220
SR = 22050
ALLOWED = set(' !\'(),.:;?-абвгғдеёжзийкқлмнңоөпрстуұүфхһцчшщъыіьэюяә')
STAT = {'made': 0, 'audio': 0.0, 'cpu': 0.0, 'dropped': 0, 'errors': 0}
jobs, seq = queue.PriorityQueue(), itertools.count()
net = voc = None


def polish(x):
    """Jimlikni qirqish, balandlikni bir xillash, yumshoq cheklash, boshi-oxirini so'ndirish."""
    idx = np.where(np.abs(x) > 0.01)[0]
    if len(idx) == 0:
        return x[:0]
    x = x[max(0, idx[0] - int(0.03 * SR)):idx[-1] + int(0.12 * SR)].astype(np.float64)
    n = int(0.05 * SR)
    fr = x[:len(x) // n * n].reshape(-1, n) if len(x) >= n else x.reshape(1, -1)
    ms = (fr ** 2).mean(1)
    act = ms[ms > ms.max() * 0.02]
    x = x * 10 ** ((-14.4 - 10 * np.log10(max(act.mean(), 1e-9))) / 20)      # faol qismning RMS'i -14,4 dB ≈ -16 LUFS
    peak = np.abs(x).max()
    if peak > 0.84:
        x = np.tanh(x / peak * 1.3) / np.tanh(1.3) * 0.84
    f = min(int(0.015 * SR), len(x) // 2)
    x[:f] *= np.linspace(0, 1, f); x[-f:] *= np.linspace(1, 0, f)
    return np.concatenate([np.zeros(int(0.05 * SR)), x, np.zeros(int(0.1 * SR))])


def make(p):
    pitch = p['pitch']
    torch.manual_seed(p['seed'])
    x = say.say(net, voc, p['text'], p['emo'], p['spk'], p['steps'], length=p['len'] * pitch)
    if abs(pitch - 1) > 1e-3:                               # balandroq ovoz: tezroq ijro etiladi, tezlik len bilan qoplangan
        x = np.interp(np.arange(0, len(x) - 1, pitch), np.arange(len(x)), x)
    x = polish(np.asarray(x))
    if len(x) < SR // 10:
        raise ValueError('bo\'sh ovoz')
    enc = lameenc.Encoder()
    enc.set_bit_rate(48); enc.set_in_sample_rate(SR); enc.set_channels(1); enc.set_quality(2)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    return bytes(enc.encode(pcm.tobytes()) + enc.flush()), len(x) / SR


def worker():
    while True:
        _, _, job = jobs.get()
        if time.time() > job['until']:                      # so'rovchi kutib o'tirmadi
            STAT['dropped'] += 1
            job['done'].set()
            continue
        t0 = time.time()
        try:
            job['mp3'], dur = make(job['p'])
            STAT['made'] += 1; STAT['audio'] += dur; STAT['cpu'] += time.time() - t0
        except Exception as e:                              # bitta yomon so'rov xizmatni to'xtatmasin
            STAT['errors'] += 1
            job['err'] = repr(e)
        job['done'].set()


def parse(d):
    text = ' '.join(str(d.get('text', '')).lower().split())
    if not text or len(text) > MAX_TEXT or set(text) - ALLOWED or not any(ch.isalpha() for ch in text):
        raise ValueError('matn')
    emo, spk = str(d.get('emo', 'neutral')), str(d.get('spk', 'M2'))
    if emo not in say.EMOS or spk not in say.SPKS:
        raise ValueError('emo/spk')
    return {'text': text, 'emo': emo, 'spk': spk, 'len': min(1.4, max(0.8, float(d.get('len', 1.1)))),
            'pitch': min(1.15, max(0.85, float(d.get('pitch', 1.0)))), 'seed': int(d.get('seed', 1234)) % 2 ** 31,
            'steps': min(30, max(4, int(d.get('steps', 10))))}


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype='application/json'):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != '/healthz':
            return self.reply(404, {'ok': False})
        self.reply(200, {'ok': True, 'queue': jobs.qsize(), 'made': STAT['made'], 'dropped': STAT['dropped'], 'errors': STAT['errors'],
                         'rtf': round(STAT['cpu'] / STAT['audio'], 2) if STAT['audio'] else 0})

    def do_POST(self):
        if self.path != '/say':
            return self.reply(404, {'ok': False})
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length') or 0), 4096)) or b'{}')
            p = parse(d)
            prio = min(9, max(0, int(d.get('prio', 5))))
        except Exception as e:
            return self.reply(400, {'ok': False, 'err': str(e)})
        if jobs.qsize() >= MAX_Q:
            return self.reply(503, {'ok': False, 'err': 'navbat to\'la'})
        wait = min(120.0, max(2.0, float(d.get('wait') or WAIT)))
        job = {'p': p, 'done': threading.Event(), 'until': time.time() + wait}
        jobs.put((prio, next(seq), job))
        job['done'].wait(wait + 30)
        if job.get('mp3'):
            return self.reply(200, job['mp3'], 'audio/mpeg')
        self.reply(500 if job.get('err') else 504, {'ok': False, 'err': job.get('err', 'kutish vaqti tugadi')})


if __name__ == '__main__':
    t0 = time.time()
    net, voc = say.load()
    make(parse({'text': 'сәлем', 'steps': 4}))             # isitish
    STAT.update(made=0, audio=0.0, cpu=0.0)
    threading.Thread(target=worker, daemon=True).start()
    print(f'ovoz xizmati tayyor: 127.0.0.1:{PORT}, {torch.get_num_threads()} yadro, yuklash {time.time() - t0:.1f} s', flush=True)
    ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
