"""KazEmoTTS bilan qozoqcha matnni hissiyot bilan o'qitish (CPU).

    python -I say.py <qatorlar.txt> <chiqish_papka> [qadamlar=10]
qatorlar.txt: har qatorda  nom|hissiyot[@tezlik][#urug']|ovoz|matn   (hissiyot: angry fear happy neutral sad surprise; ovoz: M1 F1 M2)

Model kodi /mnt/disk2/kazemotts/repo (IS2AI/KazEmoTTS), og'irliklar ckpt_tts / ckpt_voc. Og'irliklar faqat
tenzor sifatida yuklanadi (weights_only=True) — fayl ichidagi begona kod bajarilmaydi.
"""
import sys, os, json, time, types
ROOT = os.environ.get('KAZEMO_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT + '/pydeps', ROOT + '/repo']
import numpy as np, torch, soundfile as sf

torch.set_num_threads(int(os.environ.get('THREADS', '3')))
torch.manual_seed(int(os.environ.get('SEED', '1234')))
stub = types.ModuleType('model.monotonic_align')          # faqat o'qitishda kerak bo'ladigan Cython moduli
stub.maximum_path = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('monotonic_align faqat o\'qitish uchun'))
sys.modules['model.monotonic_align'] = stub
try:
    import matplotlib
except ImportError:                                       # faqat rasm chizish uchun — ovoz chiqarishda ishlatilmaydi
    mp = types.ModuleType('matplotlib'); mp.use = lambda *a, **k: None
    mp.pylab = types.ModuleType('matplotlib.pylab')
    sys.modules['matplotlib'], sys.modules['matplotlib.pylab'] = mp, mp.pylab
from model import GradTTSWithEmo
from models import Generator
from text import convert_text

EMOS = ['angry', 'fear', 'happy', 'neutral', 'sad', 'surprise']      # inference_EMA.py dagi tartib (alifbo bo'yicha)
SPKS = ['M1', 'F1', 'M2']


class AD(dict):
    __getattr__ = dict.__getitem__


def load():
    cfg = json.load(open(ROOT + '/repo/configs/train_grad.json'))
    net = GradTTSWithEmo(**cfg['model']).eval()
    ck = torch.load(ROOT + '/ckpt_tts/EMA_grad_10000.pt', map_location='cpu', weights_only=True)
    state = ck['model'] if isinstance(ck, dict) and 'model' in ck else ck
    res = net.load_state_dict(state, strict=False)
    print(f'TTS: {sum(p.numel() for p in net.parameters()) / 1e6:.1f} mln parametr; yetishmaydi={len(res.missing_keys)}, ortiqcha={len(res.unexpected_keys)}')
    if res.missing_keys:
        print('   yetishmaydi:', res.missing_keys[:6])
    voc = Generator(AD(json.load(open(ROOT + '/repo/configs/hifigan-config.json'))))
    voc.load_state_dict(torch.load(ROOT + '/ckpt_voc/g_01720000', map_location='cpu', weights_only=True)['generator'])
    voc.eval()
    voc.remove_weight_norm()
    return net, voc


def say(net, voc, text, emo, spk, steps=10, guidance=3.0, noise=1.5, length=1.0):
    with torch.no_grad():
        x, xl = convert_text(text)
        _, y_dec, _ = net.forward(x, xl, n_timesteps=steps, temperature=noise, stoc=False,
                                  spk=torch.LongTensor([SPKS.index(spk)]), emo=torch.LongTensor([EMOS.index(emo)]),
                                  length_scale=length, classifier_free_guidance=guidance)
        return voc(y_dec).squeeze().clamp(-1, 1).numpy()


if __name__ == '__main__':
    lines, out = sys.argv[1], sys.argv[2]
    steps = int(sys.argv[3]) if len(sys.argv) > 3 else 10
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    net, voc = load()
    print(f'yuklandi: {time.time() - t0:.1f} s', flush=True)
    for ln in open(lines, encoding='utf-8'):
        ln = ln.strip()
        if not ln or ln.startswith('#'):
            continue
        name, emo, spk, text = ln.split('|', 3)
        seed = int(os.environ.get('SEED', '1234'))
        if '#' in emo:                                    # masalan angry@1.1#2 — shu qator uchun urug'
            emo, seed = emo.split('#')[0], int(emo.split('#')[1])
        torch.manual_seed(seed)                           # har qator o'z urug'i bilan: qatorlar tartibiga bog'liq emas
        length = 1.0
        if '@' in emo:                                    # masalan fear@1.15 — sekinroq o'qish
            emo, length = emo.split('@')[0], float(emo.split('@')[1])
        t1 = time.time()
        a = say(net, voc, text, emo, spk, steps, length=length)
        sf.write(f'{out}/{name}.wav', a, 22050, subtype='PCM_16')
        print(f'{name}: {len(a) / 22050:.1f} s ovoz, {time.time() - t1:.1f} s hisoblash ({emo}, {spk})', flush=True)
