"""elo.py toza sinovlari (bazasiz): python test_elo.py"""
import random
import elo

P = lambda uid, side, e=1000, n=50, **kw: dict(uid=uid, side=side, elo=e, n=n, **kw)


def table(sizes=(5, 2), e=(1000, 1000), n=50):
    return [P(i, "civ", e[0], n) for i in range(sizes[0])] + [P(100 + i, "mafia", e[1], n) for i in range(sizes[1])]


def main():
    assert elo.side_of("don") == elo.side_of("spy") == "mafia" and elo.side_of("doc") == "civ" and elo.side_of("maniac") == "maniac"
    assert [elo.k_factor(x) for x in (0, 9, 10, 29, 30, 500)] == [48, 48, 32, 32, 24, 24] and elo.k_factor(0, solo=True) == 32
    assert [elo.color(x) for x in (0, 899, 900, 1100, 1300, 1500, 1700, 1900, 2500)] == ["gray", "gray", "sky", "blue", "violet", "pink", "red", "gold", "gold"]
    for size in range(4, 17):                               # ulushlar yig'indisi 1; yolg'iz tomon bo'lmasa u hisobga kirmaydi
        for sides in (["civ", "mafia"], ["civ", "mafia", "maniac"], ["civ", "mafia", "maniac", "jester"]):
            pr = elo.priors(size, sides)
            assert set(pr) == set(sides) and abs(sum(pr.values()) - 1) < 1e-9 and all(v > 0 for v in pr.values()), (size, pr)
    pr = elo.priors(8, ["civ", "mafia"])
    assert elo.priors(8, ["civ", "mafia"], {"civ": (300, 60, 150.0), "mafia": (300, 240, 150.0)})["mafia"] > pr["mafia"] + .2, "haqiqiy o'yinlar ulushni tuzatadi"
    ex = elo.expected({"civ": 1000, "mafia": 1000}, pr)
    assert abs(ex["civ"] - pr["civ"]) < 1e-9 and abs(sum(ex.values()) - 1) < 1e-9, "teng Elo — kutilma ulushning o'zi"
    assert elo.expected({"civ": 1200, "mafia": 1000}, pr)["civ"] > ex["civ"] + .2
    # teng tomonlar (8 kishi, 50/50): g'alaba +12, mag'lubiyat −12 (K=24); kalibrovkada ±24
    r = elo.elo_deltas(table((6, 2)), "civ", 8)
    assert {r[0]["d"], r[100]["d"]} == {12, -12} and r[0]["k"] == 24, r
    r = elo.elo_deltas(table((6, 2), n=0), "mafia", 8)
    assert r[0]["d"] == -24 and r[100]["d"] == 24
    # og'ir tomonda (kuchli raqibga qarshi) yutgan ko'proq oladi; kuchli tomon yutsa kam
    up = elo.elo_deltas(table((6, 2), e=(1000, 1300)), "civ", 8)[0]["d"]
    fav = elo.elo_deltas(table((6, 2), e=(1300, 1000)), "civ", 8)[0]["d"]
    assert up > 12 > fav > 0, (up, fav)
    # durang va uzilgan o'yin — o'zgarmaydi
    assert all(v["d"] == 0 for v in elo.elo_deltas(table(), "draw", 7).values()) and all(v["d"] == 0 for v in elo.elo_deltas(table(), None, 7).values())
    # botlar: tomon kuchida qatnashadi, lekin ularga natija yozilmaydi
    t = table((5, 2)); t[1]["rated"] = False; t[5]["rated"] = False
    r = elo.elo_deltas(t, "mafia", 7)
    assert 1 not in r and 100 not in r and len(r) == 5
    # yolg'iz manyak: yutsa ko'p oladi, yutqazsa oz yo'qotadi; K 32 dan oshmaydi
    t = table((6, 2), n=0) + [P(200, "maniac", n=0)]
    win, lose = elo.elo_deltas(t, "maniac", 9)[200], elo.elo_deltas(t, "civ", 9)[200]
    assert win["k"] == 32 and win["d"] >= 25 and -8 <= lose["d"] < 0, (win, lose)
    # tashlab ketgan: jamoasi yutsa ham mag'lubiyat + jarima; jamoasi yutqazsa — sheriklariga yarmi
    t = table((6, 2)); t[0]["quit"] = True
    r = elo.elo_deltas(t, "civ", 8)
    assert r[0]["d"] == -12 - elo.QUIT_PENALTY and r[1]["d"] == 12
    r = elo.elo_deltas(t, "mafia", 8)
    assert r[0]["d"] == -12 - elo.QUIT_PENALTY and r[1]["d"] == -6 and r[100]["d"] == 12
    # shaxsiy hissa: 0,9…1,1, jamoa ichida farq qiladi; o'chiq holatda natijaga ta'sir qilmaydi, yoqilganda yutgan ko'proq oladi
    t = table((6, 2)); t[0]["track"] = {"v_ok": 3, "find": 1}; t[1]["track"] = {"v_bad": 3}
    off, on = elo.elo_deltas(t, "civ", 8), elo.elo_deltas(t, "civ", 8, apply_f=True)
    assert off[0]["d"] == off[1]["d"] == 12 and off[0]["f"] == 1.1 and off[1]["f"] == 0.9 and on[0]["d"] > on[2]["d"] > on[1]["d"] > 0, (off, on)
    lost = elo.elo_deltas(t, "mafia", 8, apply_f=True)
    assert lost[0]["d"] > lost[1]["d"], "yutqazganda yaxshi o'ynagan kamroq yo'qotadi"
    # uzoq muddatda: ulushlar to'g'ri bo'lsa o'rtacha Elo siljimaydi (tasodifiy o'yinlar, natija ulushlar bo'yicha)
    rnd, el, cnt = random.Random(7), {i: 1000 for i in range(60)}, {i: 0 for i in range(60)}
    for _ in range(6000):
        size = rnd.choice((6, 7, 8, 10))
        ids = rnd.sample(range(60), size)
        k = max(1, size // 4)
        t = [P(u, "mafia" if j < k else "civ", el[u], cnt[u]) for j, u in enumerate(ids)]
        w = "civ" if rnd.random() < elo.priors(size, ["civ", "mafia"])["civ"] else "mafia"
        for u, v in elo.elo_deltas(t, w, size).items():
            el[u] += v["d"]; cnt[u] += 1
    avg = sum(el.values()) / 60
    assert abs(avg - 1000) < 80, avg                        # tasodifiy tebranish ±50 atrofida; tizimli siljish bo'lsa yuzlab ochkoga ketardi
    print("elo: HAMMASI OK (o'rtacha %.0f, eng past %d, eng yuqori %d)" % (avg, min(el.values()), max(el.values())))


if __name__ == "__main__":
    main()
