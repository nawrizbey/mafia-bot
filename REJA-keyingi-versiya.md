# Mafiya: sinovchilar o'yini tahlili va keyingi versiya taklifi

17.11.2026. Sinov jonli botdagi bilan bir xil kodda (git `42f4d1e`) va bir xil taymerlarda, alohida sinov serverida o'tkazildi.

## Qisqacha

- Ko'rinish, personajlar va natija oynasi hammaga yoqdi; birinchi taassurot 4/5.
- Eng katta muammo — o'yinning o'zi: 6 kishilik stolda bitta mafiya bor, komissar uni birinchi tunda topdi va o'yin 87 soniyada tugadi. Undan oldin lobbida 114 soniya kutildi.
- Yangi o'yinchi qoidalarni tushunmadi. Sababining bir qismi xato ekan: birinchi kirishdagi «Qalay oynaladı» tanishtiruvi ochilib, shu zahoti yopilib qolardi. Tuzatildi, deploy kutmoqda.
- Taklif uch bosqichga bo'lingan: tez tuzatishlar, o'yin balansi, yangi imkoniyatlar.

## Qanday sinaldi

To'rtta AI-sinovchi har biri o'z xarakteri bilan bitta stolda o'ynadi, yoniga ikkita bot qo'shildi. Ular ilovani haqiqiy interfeys orqali boshqardi: ekran rasmini ko'rdi, tugma va o'rindiqlarni bosdi, chatga yozdi (stend: `tools/s21.mjs`).

| Sinovchi | Kim |
|---|---|
| Ulbosın, 17 | Mafiyani hech o'ynamagan, sabrsiz, chatda uyaladi |
| Sultanbek, 24 | Tajribali o'yinchi, balans va mantiqqa qaraydi |
| Gúlshat apa, 38 | O'qituvchi, sekin va diqqat bilan o'qiydi |
| Jasur, 15 | Geymer, mukofot va kiyimlarga qiziqadi |

Uch marta urinildi:

| Urinish | Nima bo'ldi | Nimaga yaraydi |
|---|---|---|
| 1 | Kompyuterning vaqtinchalik xotirasi to'lib, lobbidan keyin uzildi | Bosh sahifa va lobbi haqidagi fikrlar |
| 2 | Stend nuqsoni: sinovchilar o'rindiqni bosa olmadi, shuning uchun tunda harakat va ovoz berish bo'lmadi; o'yin 5 kun cho'zilib, «faolsizlik» bilan to'xtadi | Matnlar, taymerlar, chat, «o'lik» o'yin taassuroti |
| 3 | To'liq o'yin: lobbi 114 s, o'yin 87 s, tinch aholi yutdi | Asosiy natija |

Cheklovlar:
- AI-sinovchilar ovozni eshitmaydi, faqat boshlovchi va botlar nima deganining matnini ko'radi. Ovoz sifati haqida ular hech narsa demadi.
- Ular haqiqiy odam emas: fikrlar yo'nalish beradi, lekin haqiqiy o'yinchilar so'rovnomasi o'rnini bosmaydi.
- Stend sabab bo'lgan shikoyatlar («o'rindiq bosilmaydi», «stoldan turganda qotdi», «do'kon kartalari ochilmadi») tekshirildi va ilova xatosi emasligi aniqlandi; ular quyida hisobga olinmagan.

Qo'shimcha manba — jonli baza (shaxsiy ma'lumotsiz, faqat sonlar):
- 75 ta o'yin: tinch aholi 37, mafiya 37, Diywana 1. O'rtacha uzunligi 1,9 kun (tinchlar yutganda) va 2,5 kun (mafiya yutganda).
- O'yinlarning 47 tasida 4–5 odam bo'lgan.
- 42 foydalanuvchidan 28 tasi 2 va undan ko'p o'yin o'ynagan.
- Haqiqiy so'rovnomaga 2 kishi javob bergan: ikkalasi 5/5 qo'ygan; so'ragani — ovoz sifati, turnirlar va «doslar menen jabıq stol».

## Baholar (3-urinish, 1–5)

| | Ulbosın | Sultanbek | Gúlshat | Jasur |
|---|---|---|---|---|
| Birinchi taassurot | 4 | 4 | 4 | 4 |
| Nima qilish tushunarli | 3 | 4 | 3 | 3 |
| Tezlik va taymerlar | 3 | 3 | 2 | 3 |
| Stolda kutish | 2 | 3 | 3 | 2 |
| Ko'rinish va personajlar | 4 | 4 | 5 | 4 |
| Boshlovchi matnlari | 3 | 4 | 3 | 3 |
| Botlar | 3 | 2 | 3 | 3 |
| Chat | 4 | 3 | 3 | 3 |
| Mukofotlar | 3 | 3 | 4 | 3 |
| Yana o'ynarmidi | 3 | 3 | 4 | 3,5 |
| Do'stini chaqirarmidi | ha, qoidalar tushuntirilsa | ha, balans tuzatilsa | ha, yopiq stol bo'lsa | ha, kutish qisqarsa |

2-urinishda (hech kim o'lmagan, g'olibsiz tugagan o'yin) to'rttasi ham «do'stimni chaqirmayman» degan. Ya'ni zerikarli bitta o'yin tavsiya qilish istagini yo'qqa chiqaradi.

## Nima yoqmadi (muhimligi bo'yicha)

1. **O'yin juda qisqa va oson.** 6 kishida bitta mafiya (bot) bo'ldi. Komissar uni birinchi tunda tekshirdi, kunduzi aytdi, hamma ishondi, mafiya osildi. O'yin 87 soniya davom etdi. To'rttasi ham shuni aytdi: «bu o'yin emas, bir lahza».
2. **Lobbida uzoq kutish.** 4 kishi o'tirgan bo'lsa ham 114 soniya kutildi: har yangi odam sanoqqa 20 soniya qo'shadi, ya'ni odam ko'paygani sari kutish uzayadi. Kutish paytida qiladigan narsa yo'q.
3. **Qoidalar va rollar tushuntirilmaydi.** Rol kartasi 7 soniyada yopiladi, sekin o'qiydigan odam ulgurmaydi. «Máshuqa», «Jolı bolǵan», «Qorǵawshı» nima qilishi hech qayerda aytilmaydi. Tanishtiruv esa xato tufayli ko'rinmagan.
4. **Tushunarsiz matnlar** (to'rttasi ham aytgan): «Dawısqa tayarman» va «Tayar: 0/3»; «Qarsılaslar izlenbekte…»; lobbidagi uzun qoida; komissardagi «Tekseriw / Atıw / Ótkeriw»; «Házir sóyley almaysız» (sababi yo'q).
5. **Shoshiltirish.** Uch kishi «tayyor» bosgani uchun muhokama 19 soniyada tugadi, to'rtinchisi hali savoliga javob kutayotgan edi. Natija oynasi 20 soniyadan keyin yangi o'yin yig'ilishi bilan yopildi; stoldan turmagan odam yangi o'yinga tushib qoldi.
6. **Botlar.** Bir xil gapni takrorlaydi («Nege men? Dálil bar ma?»). Noto'g'ri xulosa qiladi: hech kimga hujum bo'lmagan tunda ham «doktorǵa raxmet» deydi. «Men komissarman» degan har kimga darhol ishonadi. Mafiya-bot o'zini himoya qila olmaydi.
7. **Tong e'lonlari stolni to'sadi.** «Tań attı», «… qaza taptı» va shaxsiy xabar uchta katta oyna bo'lib avatarlar ustida turadi.
8. **Tungi xabarlar tarkibni oshkor qiladi.** «Doktor túngi nawbetshilikke shıqtı…», «Máshuqa birewdi miymanǵa shaqırdı…» — tajribali o'yinchi buni axborot sizishi deb, yangi o'yinchi esa tushunarsiz deb baholadi.
9. **Birinchi tunda o'lgan odam zerikadi.** Qolgan vaqtni arvoh bo'lib kuzatadi, qiladigan ishi yo'q.
10. **Aytiladigan ism kirillda.** «Baslawshı sizdi usılay ataydı «Жасұр»» — nega kirillda ekani tushuntirilmagan, uchtasi buni xato deb o'yladi.
11. **Faolsizlik bilan tugash.** «Oyınshılar belsendi emes — oyın toqtatıldı»: g'olib ham, mukofot ham yo'q, chatda faol bo'lganlar ham aybdor bo'lib qoladi. (2-urinishda stend tufayli yuz berdi, lekin matn va qoida ilovaniki.)
12. **Mayda narsalar.** Uzun ismlar kesiladi («Gúlshat Alla…»); chat va pastki menyu yozuvi mayda; bosh sahifadagi oxirgi karta pastki menyu ostida qoladi; o'yin tugagan bo'lsa ham «Stoldan turıw» tasdig'i «oyınnan shıǵasız» deb qo'rqitadi; so'rovnomada «taymer juda tez» varianti yo'q.

## Nima yoqdi

- Stol, kun va tun almashishi, personajlar va ularning uxlashi — to'rttasi ham maqtadi.
- Natija oynasi: kubok, +24 reyting, +55 XP, +90 tanga, bajarilgan vazifa belgisi.
- Bitta katta «Oynaw» tugmasi: bir bosishda stolga.
- Komissar tekshiruvining natijasi aniq: «Marat — MAFIYA!».
- Ovoz berishda tanlov tasdig'i va kim kimga ovoz berganini ko'rsatuvchi chiziqlar.
- Qisqa so'rovnoma va uning uchun +100 tanga.
- Botlar 🤖 bilan belgilangani — halol.

## So'rovnoma javoblari

Sinovchilar ilova ichidagi so'rovnomani 8 marta to'ldirdi (2- va 3-urinish):

| Savol | Javoblar |
|---|---|
| O'yin yoqdimi | «Jaqsı» 4, «Ortasha» 4 |
| Birinchi navbatda nima qo'shaylik | kiyim va buyumlar 3, do'stlar bilan yopiq stol 2, turnirlar 2, yangi rollar 1 |
| Nima xalaqit beradi | qoidalar tushunarsiz 3, botlar ko'p 3, uzoq kutish 1, hech narsa 1 |

Haqiqiy o'yinchilarning ikkita javobi ham shu yo'nalishda: yopiq stol, turnirlar, ovoz.

## Keyingi versiya taklifi

### 1-bosqich: tez tuzatishlar (taxminan 1 kun)

Xavfi kam, ta'siri darhol seziladi.

1. **Tanishtiruv xatosi** — tuzatildi (`web/app.js`), deploy kutmoqda.
2. **Rol kartasi.** O'yinchi «Túsindim»ni bosmaguncha turadi; hamma bosgach yoki 15 soniyadan keyin tun boshlanadi. Birinchi uch o'yinda karta ostida bir qatorli maslahat: «🎭 tugmasi bilan qayta ko'rasiz».
3. **Lobbi.** 4 odam yig'ilgach 30 soniyada boshlash; «+20 soniya» qoidasini olib tashlash. Kutish paytida tanishtiruv kartalari va «Personaj» tugmasi.
4. **Muhokama.** «Tayyor» tugmasi kamida 30 soniyadan keyin ishlaydi va barcha tirik odamlar bosganda o'tadi.
5. **Natija oynasi.** O'yinchi yopmaguncha turadi. Stol avtomatik yig'ilmaydi: «Jáne oynaymız» va «Shıǵıw» tugmalari.
6. **Matnlar** (qoraqalpoqchasini ko'rib bering):

| Hozir | Taklif |
|---|---|
| Qarsılaslar izlenbekte… | Oyınshılar jıynalıp atır… |
| Hár jańa oyınshı sanaqqa 20 sekund qosadı · 8 adam jıynalsa, 30 sekundtan soń baslanadı | Oyın {s} sekundtan baslanadı |
| Tayar: 0/3 · ✋ Dawısqa tayarman | Dawıs beriwge ótemiz be? 0/3 · ✋ Awa |
| Házir sóyley almaysız | Túnde sóylewge bolmaydı (bosqichga qarab sababi) |
| Oyınshılar belsendi emes — oyın toqtatıldı | Oyın uzaqqa sozıldı — teń nátiyje |
| Stoldan turasız ba? Oyın ketip atırǵan bolsa, oyınnan shıǵasız. (o'yin tugagach ham) | Stoldan turasız ba? |

7. **Tong e'lonlari** ixcham: bitta qator, tepada, avatarlarni to'smaydi.
8. **Aytiladigan ism kartasi**ga izoh: «dawıs ushın kirillshe jazıladı».
9. **Rasmli chaqiruv kartasi** — tayyor (git `a584922`), deploy kutmoqda.
10. So'rovnomaga «taymer juda tez» varianti.

### 2-bosqich: o'yin balansi va botlar (2–3 kun, simulyatsiya bilan)

Asosiy shikoyatni hal qiladi, lekin qoidalarga tegadi — shuning uchun avval minglab bot o'yinlarida g'alaba ulushini o'lchash kerak.

1. **Kichik stolda ikki mafiya.** 6–7 kishida Mafiya + Don (komissar Donni tinch deb ko'radi), himoyachi rollar kamroq. Muqobili: umumiy stolni botlar bilan 6 emas, 8 kishigacha to'ldirish — shunda hozirgi qoida bo'yicha o'zi ikki mafiya bo'ladi.
2. **Botlar aqli.** «Men komissarman» degan odamga darhol emas, ehtimol bilan ishonish; ayblangan mafiya-bot qarshi da'vo qiladi; bir gap ketma-ket takrorlanmaydi; «doktorǵa raxmet» faqat doktor haqiqatan qutqarganda aytiladi.
3. **Tungi xabarlar.** Rol nomisiz bitta umumiy qator yoki butunlay olib tashlash.
4. **Faolsizlik.** Chat va hukmdagi ovoz ham faollik hisoblanadi; baribir to'xtasa — durang va o'ynaganlik uchun mukofot.

### 3-bosqich: yangi imkoniyatlar (qaroringiz kerak)

1. **Do'stlar bilan yopiq stol.** Haqiqiy o'yinchi ham, ikki sinovchi ham so'radi. Bu «faqat bitta umumiy stol» qaroriga zid: taklif — umumiy stol asosiy bo'lib qoladi, yopiq stol faqat havola orqali ochiladi.
2. **Kiyimlar.** Natija oynasidan garderobga yo'l («190 tanga — shu narsaga yetadi»), ko'proq arzon buyumlar.
3. **Turnir yoki haftalik sovrin.** Haftalik reyting bor, sovrini yo'q.
4. **Arvohlar uchun mashg'ulot.** Masalan, «kim mafiya» deb garov qo'yish va to'g'ri topsa tanga olish.
5. **Katta yozuv** sozlamasi.

## Holat (17.11.2026, 21:50)

| Nima | Holat |
|---|---|
| Tanishtiruv xatosi, ulanishni o'zi tiklash, rasmli chaqiruv kartasi | jonli botda (21:08) |
| 1-bosqich (1–8 va 10-bandlar) | jonli botda (21:22) |
| 2-bosqich: 8–9 kishilik stol balansi, botlar javobi, faollik hisobi | tayyor, sinovdan o'tgan — deploy kutmoqda |
| 3-bosqich: do'stlar bilan yopiq stol, natijadan garderobga yo'l | tayyor, sinovdan o'tgan — deploy kutmoqda |
| 3-bosqich: turnir, arvohlar uchun mashg'ulot, katta yozuv | qilinmagan |

2-bosqichda rejadan farq: 6–7 kishilik stolga ikkinchi mafiya QO'SHILMADI. Simulyatsiyada bu mafiyani haddan tashqari kuchaytirdi
(6 kishida tinchlar 13% yutadi), jonli o'yinlarda esa bu hajmda balans allaqachon joyida (4–6 odam: tinchlar 34, mafiya 23).
Haqiqiy muammo katta stolda chiqdi: 8 kishida tinchlar 10 o'yindan birortasini ham yutmagan. Shuning uchun 8–9 kishida Don
o'rniga ikkinchi oddiy mafiya qo'yildi va manyak olib tashlandi — simulyatsiyada tinchlarning g'alabasi 20% dan 47% ga chiqdi.
Tungi «kayfiyat» xabarlari o'zgartirilmadi.

## Shu sinovda tuzatilgan narsalar

- Birinchi kirishdagi tanishtiruv yopilib qolishi (jonli botda 17.11 15:30 dan beri bor edi).
- Sinov vositasi: har ishga tushganda qoladigan vaqtinchalik brauzer profili endi o'zi o'chiriladi.
