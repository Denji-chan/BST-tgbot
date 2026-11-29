# PROGRESS

Ish uzilib qolsa, birinchi belgilanmagan taskdan davom etiladi. Git ishlatilmaydi (DECISIONS.md, 32-band).

## 1-bosqich: asosiy bot (bajarildi)

- [x] 1–18. Shablonni aiogram 3 ga o'tkazish, baza, i18n, ro'yxatdan o'tish, profil, cashback, referal,
      tug'ilgan kun, support, sozlamalar, statistika, matnlar, rassilka, scheduler, adminlar, yakuniy tekshiruv

## 2-bosqich: Billz integratsiyasi va Docker'siz ishga tushirish

- [x] B1. Billz API klienti: kirish, tokenlarni bazada saqlash, tezlik chegarasi, xatolar, READ_ONLY
- [x] B2. Baza sxemasi: users.billz_client_id, purchases (Billz chekidan), billz_orders, integration_state; SQLite
- [x] B3. Sinxronizatsiya: mijozni bog'lash, cheklar, referal, tug'ilgan kun belgisi, kuyish, tungi solishtirish
- [x] B4. Qo'lda xarid kiritish va 50% chegara olib tashlandi
- [x] B5. scripts/billz_check.py (faqat o'qish), boshqaruv.py (Windows/Linux uchun o'rnatish va ishga tushirish), systemd xizmati, zaxira nusxa skripti
- [x] B6. README, DECISIONS, IDEAS yangilandi; testlar, ruff, flake8
- [x] B7. Baza ishga tushishda avtomatik yangilanadi; Billz do'kon ID'si avtomatik olinadi
- [x] B8. Ro'yxatdan o'tishda "Qayerdan eshitdingiz?" savoli, statistika va Excel'da manba
- [x] B9. Bog'lanmagan mijozning cheki kutib turadi; telefon bo'yicha ishonchli qidiruv; cashback xabari ajratib ko'rsatiladi
- [x] B10. Qoraqalpoq tili (kaa)

## Keyingi qadam (sizdan)

- [ ] Yangi Billz kalitini yaratish (eskisini o'chirish), `.env` ga yozish
- [ ] `python boshqaruv.py tekshirish` natijasini (`billz_check_natija.txt`) dasturchiga yuborish
- [ ] `BILLZ_READ_ONLY=true` bilan 1–2 kun sinash, keyin `false`
