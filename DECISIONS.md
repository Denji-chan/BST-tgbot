# DECISIONS

Qabul qilingan qarorlar. Eng yangi qarorlar avvalgilarining o'rnini egallaydi.

## Asosiy qarorlar (28-noyabr, sizning javoblaringiz)

1. **Cashbackni Billz hisoblaydi.** Billz 3% ni qo'shadi va kassada yechadi, bot buni hisoblamaydi. 50% chegarasi **yo'q**: qancha ishlatishni Billz sozlamasi belgilaydi.
2. **Admin xaridni qo'lda kiritmaydi.** Xaridlar faqat Billz'dan keladi. "Xarid kiritish" bo'limi olib tashlandi, aks holda bitta xarid ikki marta hisoblanishi mumkin edi.
3. **Docker'siz.** Bot avval Windows kompyuterda, keyin Linux serverda ishlaydi.
   - Standart baza SQLite (`bestshop.db`), hech narsa o'rnatish shart emas. PostgreSQL ixtiyoriy.
   - Docker fayllari olib tashlandi.
4. **Tillar 4 ta**: uz, kaa (qoraqalpoq), ru, en. Qoraqalpoq tili 29-noyabrda sizning so'rovingiz bilan qo'shildi (37-band).

## Billz integratsiyasi

Billz API hujjati: docs.billz.io/reference/api.

5. **Ulanish.**
   - Manzil: `https://api-admin.billz.ai`.
   - Kirish `secret_token` bilan, har bir so'rovda `platform-id` sarlavhasi yuboriladi.
   - Access token 15 kun amal qiladi, bot uni tugashidan 1 kun oldin yangilaydi.
   - Refresh token bir martalik, uni qayta ishlatish butun sessiyani bekor qiladi. Shuning uchun tokenlar bazada saqlanadi va yangilash qulf ostida bajariladi.
6. **Tezlik.** Billz IP bo'yicha ~2 so'rov/soniyaga ruxsat beradi, bot so'rovlar orasida kamida 0,6 soniya kutadi.
   - 429 → eksponensial kutish (1, 2, 4, 8 s).
   - 5xx → 2 marta qayta urinish.
   - 401 → token yangilanib, bir marta qayta uriniladi.
   - 403 → Developer'ga ogohlantirish.
   - 408 (asinxron javob kelmadi) → yozuv ko'r-ko'rona takrorlanmaydi.
7. **Webhook yo'q.** Bot har `BILLZ_SYNC_SECONDS` (standart 120) soniyada tranzaksiyalar hisobotini (`/v1/transaction-report-table`) so'raydi. Hisobotda cashback va mijoz filtri yo'q, shuning uchun botdagi mijozning har bir yangi cheki uchun `/v2/order/{id}` so'raladi.
8. **Chekdagi cashback maydonlari.** Hujjatda ma'nosi aniq yozilmagan, shuning uchun hammasi `utils/billz_api/schemas.py` boshida bir joyga to'plangan. `scripts/billz_check.py` haqiqiy javobni ko'rsatadi, farq bo'lsa, faqat shu joy tuzatiladi.
   - qo'shilgan cashback: `loyalty_balance_income`;
   - yechilgan cashback: `loyalty_balance_outcome`, u bo'lmasa `loyalty_payment`;
   - pul bilan to'langan: `not_loyalty_payment`, u bo'lmasa summa minus yechilgan cashback.
9. **Har bir chek bir marta.** Ko'rilgan har bir chek `billz_orders` jadvaliga yoziladi, botga tegishli bo'lmagan cheklar ham. Birinchi ishga tushirishda faqat bugungi cheklar olinadi, eski xaridlar uchun xabar yuborilmaydi.
10. **Mijozni bog'lash.**
    - Ro'yxatdan o'tgach, bot Billz'da mijozni telefon bo'yicha qidiradi.
    - Topilsa, unga Telegram `chat_id` yoziladi, Billz'da tug'ilgan kun bo'lmasa, u ham yoziladi. `PUT` ma'lumotni to'liq almashtiradi, shuning uchun mijozning barcha maydonlari qayta yuboriladi.
    - Topilmasa, Billz'da yangi mijoz yaratiladi.
    - Billz o'sha paytda ishlamasa, bog'lash har 10 daqiqada qayta uriniladi.
11. **Billz'dagi eski balans.** Mijoz botga ulanganda Billz'da bor bo'lgan balans "opening" partiyasi sifatida yoziladi va ulangan kundan boshlab 90 kun amal qiladi. Ulanishdan oldingi cheklar o'tkazib yuboriladi, chunki ularning cashbacki shu balansda allaqachon bor.
12. **Bot ledger'i Billz'ning nusxasi.** Billz qo'shgan cashback partiya bo'lib yoziladi, yechgani FIFO bo'yicha eng eski partiyadan olinadi. Bu 90 kunlik kuyishni to'g'ri hisoblash uchun kerak, chunki Billz qaysi partiyadan yechilganini bilmaydi.
13. **Bot o'zgarishlarini Billz'ga yuborish.**
    - Referal bonusi va kuyish avval bazaga va navbatga yoziladi, keyin Billz'ga yuboriladi.
    - Billz'da faqat "balansni shu qiymatga o'rnat" usuli bor. Shuning uchun bot avval joriy balansni o'qiydi, unga farqni qo'shadi va natijani kutib yozadi (`Billz-Response-Channel: HTTP`).
    - Billz ishlamasa, o'zgarish yo'qolmaydi va keyingi safar yuboriladi.
14. **Tungi solishtirish (03:00).**
    - Billz asosiy manba. Bot balansi farq qilsa, farq partiya qo'shish yoki FIFO bo'yicha yechish bilan tuzatiladi.
    - Billz'ga hali yuborilmagan o'zgarishi bor mijozlar o'sha kechasi tekshirilmaydi.
15. **READ_ONLY rejimi.**
    - `.env.dist` da `BILLZ_READ_ONLY=true`. Bu rejimda Billz'dan cheklar olinadi, lekin Billz'ga hech narsa yozilmaydi.
    - Yangi mijoz Billz'da yaratilmaydi; Billz'da bor mijozlar esa bog'lanadi.
    - Bonus va kuyish navbatda kutadi va `false` qilinganda Billz'ga yuboriladi.
16. **Kassa vaqti oralig'i.** Bot balansni o'qib yozguncha (bir necha soniya) kassada savdo bo'lsa, o'sha savdodagi o'zgarish ustidan yozilishi mumkin. Ehtimol juda kichik: kuyish tunda bajariladi, har qanday farqni tungi solishtirish ushlaydi.
17. **Billz'ning o'z cashback muddati o'chirilgan bo'lishi kerak.** 90 kunlik kuyishni bot bajaradi. Ikkalasi ham kuydirsa, cashback ikki marta kuyadi. Bu README'da yozilgan.

## Referal

18. **Havola.** `https://t.me/<bot>?start=ref<ID>`, faqat botda yangi ro'yxatdan o'tayotgan odam uchun hisobga olinadi.
19. **Bonus sharti.** Bonus do'stning botga ulangandan keyingi **birinchi sotuvi** (Billz'dagi SALE) chek summasi bilan **300 000 so'm va undan ko'p** bo'lsa beriladi. Kam bo'lsa, referal yopiladi.
20. **Bonusni berish.** Bonus (30 000) taklif qilganning bot ledger'iga yoziladi va Billz balansiga qo'shiladi. U 90 kun amal qiladi.
21. **Vozvrat.** Birinchi xarid vozvrat qilinib, chegaradan pastga tushsa, bonus qaytarib olinadi. Balans 0 dan pastga tushmaydi.

## Tug'ilgan kun

22. **Chegirmani kim beradi.** 10% chegirmani kassir Billz'da beradi. Avval u Billz'da tug'ilgan kunni ko'radi va pasport yoki ID karta bilan tekshiradi. Bot ro'yxatdan o'tishda tug'ilgan kunni Billz'ga yozadi.
23. **Bot nimani qiladi.**
    - Tug'ilgan kuni soat 10:00 da tabrik yuboradi: chegirma tug'ilgan kun va keyingi 3 kun amal qiladi.
    - Bu muddat ichida 10% va undan katta chegirmali sotuvni "bu yil ishlatildi" deb belgilaydi.

## Avtomatik xabarlar va admin

24. **Xarid haqida xabar.**
    - Mijozga chek Billz'dan kelgan ma'lumot bilan yuboriladi: mahsulotlar, summa, ishlatilgan va qo'shilgan cashback, joriy balans.
    - Vozvrat uchun alohida xabar boradi.
    - Webhook yo'qligi sabab xabar xariddan 0–2 daqiqa keyin keladi.
25. **60/90/120 kunlik xabarlar.** Soat 20:00 da, oxirgi Billz sotuvidan hisoblanadi. Hech xarid qilmaganlarga yuborilmaydi.
26. **25-sana eslatmasi.** Soat 10:00 da barcha adminlarga.
27. **Statistika va ro'yxat.** Faqat sotuvlar (SALE) hisoblanadi, vozvratlar xaridlar soni va summasiga kirmaydi.
28. **Developer ogohlantirishlari.** Billz kaliti ishlamasa, aloqa uzilsa yoki tungi solishtirishda farq topilsa, Developer'ga xabar boradi. Bir xil muammo bo'yicha 6 soatda bir martadan ko'p emas.

## Avvalgi qarorlardan saqlanganlari

29. **Ro'yxatdan o'tish.**
    - Faqat "Kontaktni yuborish" tugmasi qabul qilinadi va kontakt yozayotgan odamniki ekani tekshiriladi.
    - Ism va familiya 2–40 harf. Tug'ilgan kun `KK.OO.YYYY`, yosh 7–100.
    - Telefon bazada bo'lsa, boshqa akkaunt bilan ro'yxatdan o'tib bo'lmaydi.
30. **Adminlar.** Admin `/start` yozganda ro'yxatdan o'tmaydi, darhol panel ochiladi. Developer `.env` dagi ID bo'yicha aniqlanadi va uni o'chirib bo'lmaydi.
31. **Texnik tafsilotlar.**
    - Vaqt bazada UTC'da saqlanadi va Toshkent bo'yicha ko'rsatiladi.
    - Matnlar `locales/*.json` da.
    - FSM `MemoryStorage`: bot qayta ishga tushsa, yarim qolgan jarayonlar qaytadan boshlanadi.
32. **Git.** Ishlatilmadi, chunki siz "git ishlatma" degansiz.
33. **Shablon zip'i** kelmadi. Tuzilma topshiriqdagi tavsif bo'yicha qurilgan, Billz klienti `utils/db_api` uslubida `utils/billz_api` ga joylashtirilgan.
34. **Baza avtomatik yangilanadi.** `python app.py` ishga tushishda `alembic upgrade head` ni o'zi bajaradi, shuning uchun jadvallar yo'qligi sababli xato chiqmaydi. Windows `.bat` fayllari o'rniga oddiy buyruqlar va ixtiyoriy `boshqaruv.py` qoldirildi. `asyncpg` faqat PostgreSQL uchun kerak, u `requirements-postgres.txt` ga ko'chirildi.
35. **Billz do'kon ID'si.** Billz hisobot so'rovi `shop_ids` siz ishlamaydi ("Wrong shopID"). `.env` da `BILLZ_SHOP_ID` bo'sh bo'lsa, bot Billz'dan barcha do'konlar ro'yxatini bir marta oladi va hammasi bo'yicha cheklarni so'raydi. Do'konlar nomi logga yoziladi.
36. **"Qayerdan eshitdingiz?" savoli** (29-noyabr, sizning so'rovingiz bilan). Ro'yxatdan o'tishda tug'ilgan kundan keyin, tasdiqlashdan oldin so'raladi. Variantlar: Instagram, Telegram, TikTok, Facebook, YouTube, do'st/tanish, do'kon yonidan o'tib, boshqa. Ular `services/sources.py` da, matnlari `locales` da. Javob `users.source` ustunida saqlanadi (migratsiya `0002_user_source`). Statistikada tanlangan davrdagi yangi mijozlar manba bo'yicha ko'rsatiladi, Excel'da alohida ustun bor. Savol qo'shilishidan oldin ro'yxatdan o'tganlar "Noma'lum" bo'lib ko'rinadi.
37. **Qoraqalpoq tili.** Matnlar `locales/kaa.json` da, lotin alifbosida. Kod `kaa`, chunki qoraqalpoq tilining 2 harfli ISO kodi yo'q. Shu sabab til ustunlari 5 belgiga kengaytirildi (migratsiya `0003_language_length`). Telegram buyruqlar menyusi faqat 2 harfli kodlarni qabul qiladi, shuning uchun qoraqalpoq tilidagilarga `/start` va `/help` tavsifi standart (o'zbekcha) ko'rinadi. Tarjimani ona tilida so'zlashuvchi tekshirib chiqishi kerak. Avtomatik xabarlarni admin panelidagi "Matnlar" bo'limida o'zgartirish mumkin, qolganlarini `locales/kaa.json` da.
38. **Xarid botga kelmasa.** Chekdagi mijoz botda hali Billz'ga bog'lanmagan bo'lsa, chek endi butunlay o'tkazib yuborilmaydi. U o'sha kun davomida har sinxronizatsiyada qayta tekshiriladi. Bunday chek chiqqanda bot ro'yxatdan o'tgan, lekin bog'lanmagan mijozlarni darhol Billz'dan telefon bo'yicha qidiradi (masalan, kassir mijozni xarid paytida yaratgan bo'lsa). Botda ro'yxatdan o'tgandan keyin, lekin bog'lanishdan oldin bo'lgan xarid uchun mijozga chek boradi. Uning cashbacki bot hisobiga ikkinchi marta qo'shilmaydi, chunki u bog'lanishdagi boshlang'ich balansda bor. Botda ro'yxatdan o'tishdan oldingi xaridlar hisobga olinmaydi. Mijoz biriktirilmagan cheklar o'tkazib yuboriladi va logga yoziladi.
39. **Telefon bo'yicha qidirish.** Billz'da raqam qaysi ko'rinishda saqlanganini bilmaymiz, shuning uchun bot bir necha ko'rinishda qidiradi: `998901234567`, `+998901234567`, `901234567`. Natijadagi mijozning raqami oxirgi 9 raqami bo'yicha haqiqatan mos kelishi tekshiriladi, shunda begona mijoz bog'lanib qolmaydi.
40. **Cashback 0 bo'lib kelsa.** Har bir chekdan keyin bot Billz'dagi haqiqiy balansni o'qiydi va o'z hisobini unga tenglashtiradi. Agar sotuv chekida cashback 0 bo'lsa-yu, Billz balansi oshgan bo'lsa, o'sha farq shu xaridning cashbacki deb yoziladi va mijozga to'g'ri summa boradi. Bu zaxira yo'l: Billz chekning qaysi maydonida cashback berishini `python -m scripts.billz_check --chek <raqam>` ko'rsatadi. Agar u boshqa maydon bo'lsa, `schemas.py` dagi bitta qator tuzatiladi. Mijozga boradigan xabarda 0 so'mlik cashback qatorlari ko'rsatilmaydi.
41. **Profil ochilganda Billz balansi.** Billz cheklar hisobotiga xarid biroz kechikib tushishi mumkin, shu payt mijoz cashbackni botda ko'rmay qolardi. Endi mijoz "Profil" ni ochganda bot Billz'dagi haqiqiy balansni o'qiydi va o'z hisobini unga tenglashtiradi. Mijoz hali bog'lanmagan bo'lsa, bot uni shu paytda bog'lashga urinadi. Billz ishlamasa, profil bot hisobidagi balans bilan ochiladi. Bog'lanish holatlari logga yoziladi: mijoz Billz'da topildimi yoki yaratildimi va boshlang'ich balans qancha.
