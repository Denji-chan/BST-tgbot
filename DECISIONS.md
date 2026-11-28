# DECISIONS

Qabul qilingan qarorlar. Eng yangi qarorlar avvalgilarining o'rnini egallaydi.

## Asosiy qarorlar (28-noyabr, sizning javoblaringiz)

1. **Cashbackni Billz hisoblaydi.** Billz 3% ni qo'shadi va kassada yechadi, bot buni hisoblamaydi. 50% chegarasi **yo'q**: qancha ishlatishni Billz sozlamasi belgilaydi.
2. **Admin xaridni qo'lda kiritmaydi.** Xaridlar faqat Billz'dan keladi. "Xarid kiritish" bo'limi olib tashlandi, aks holda bitta xarid ikki marta hisoblanishi mumkin edi.
3. **Docker'siz.** Bot avval Windows kompyuterda, keyin Linux serverda ishlaydi.
   - Standart baza SQLite (`bestshop.db`), hech narsa o'rnatish shart emas. PostgreSQL ixtiyoriy.
   - Docker fayllari olib tashlandi.
4. **Tillar 3 ta** (uz, ru, en): bu oxirgi topshiriqdan.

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
