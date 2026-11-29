# BEST SHOP TREND bot

Nukusdagi BEST SHOP TREND do'koni uchun Telegram bot. U mijozlar bazasini yig'adi va Billz kassasi bilan ishlaydigan cashback tizimini yuritadi.

**Qanday ishlaydi:**
- Mijoz botda ro'yxatdan o'tadi. Bot uni telefon raqami bo'yicha Billz'dagi mijozga bog'laydi yoki Billz'da yangi mijoz yaratadi.
- Kassada xarid odatdagidek Billz'da o'tadi. Cashbackni Billz o'zi qo'shadi va ishlatadi.
- Bot har 2 daqiqada Billz'dan yangi cheklarni oladi va mijozga chek yuboradi: mahsulotlar, summa, ishlatilgan va qo'shilgan cashback, balans.
- Billz qila olmaydigan ishlarni bot bajaradi:
  - 90 kundan keyin cashbackni kuydiradi;
  - referal bonusini beradi (30 000 so'm);
  - tug'ilgan kunda tabrik yuboradi;
  - 60/90/120 kun kelmagan mijozlarga xabar yuboradi.
  Kerak bo'lganda Billz balansini o'zi o'zgartiradi.

Docker kerak emas. Bot Windows kompyuterda ham, Linux serverda ham ishlaydi.

---

## 1. Kerakli narsalar

1. **Python 3.12.** [python.org](https://www.python.org/downloads/) dan yuklab oling. O'rnatishda **"Add python.exe to PATH"** ni belgilang.
2. **Bot tokeni.** [@BotFather](https://t.me/BotFather) da `/newbot` yozing, nom va username bering, tokenni nusxalang.
3. **Telegram ID'ingiz.** Uni [@userinfobot](https://t.me/userinfobot) dan bilib olasiz. Bu raqam `DEVELOPER_ID` bo'ladi.
4. **Billz integratsiya kaliti.** Billz'da: **Настройки → Настройки компании → Ключи интеграции**.
   - Kalitda quyidagilarga ruxsat bo'lishi kerak: mijozlarni ko'rish, yaratish va o'zgartirish; cashback balansi; hisobotlar (tranzaksiyalar); cheklarni ko'rish.
   - **Kalitni hech kimga yubormang va chatga yozmang.** U faqat `.env` faylida turadi.
5. **Billz'dagi cashback sozlamasi.** Billz'ning sodiqlik dasturida 3% cashback yoqilgan bo'lishi kerak. **Cashback muddati (kuyishi) esa o'chirilgan bo'lishi kerak**, chunki 90 kunlik kuyishni bot bajaradi. Ikkalasi ham kuydirsa, cashback ikki marta kuyadi.

## 2. Windows kompyuterda ishga tushirish

Loyiha papkasini oching, manzil qatoriga `cmd` yozib Enter bosing va quyidagilarni bajaring.

**Bir marta (o'rnatish):**

```
pip install -r requirements.txt
copy .env.dist .env
notepad .env
```

`.env` ichida kamida shularni to'ldiring va saqlang:

```
BOT_TOKEN=...
DEVELOPER_ID=...
BILLZ_SECRET_TOKEN=...
BILLZ_READ_ONLY=true
```

**Billz'ni tekshirish (faqat o'qiydi):**

```
python -m scripts.billz_check --phone 901234567
```

**Botni ishga tushirish:**

```
python app.py
```

- Baza (`bestshop.db`, SQLite) va uning jadvallari ishga tushishda avtomatik yaratiladi, `alembic` ni qo'lda bajarish shart emas.
- Bot faqat kompyuter yoniq va qora oyna ochiq turganda ishlaydi. To'xtatish uchun **Ctrl+C** bosing.
- Xohlasangiz, hammasini menyu orqali bajaradigan `python boshqaruv.py` ham bor. U alohida virtual muhit (`.venv`) yaratadi va `.env` ni savol-javob bilan to'ldiradi.

## 3. Birinchi ishga tushirish tartibi (muhim)

1. `.env` da `BILLZ_READ_ONLY=true` qoldiring va `python -m scripts.billz_check --phone <Billz'dagi mijoz telefoni>` ni bajaring.
   - Yaratilgan `billz_check_natija.txt` faylini dasturchiga yuboring. Unda kalit va tokenlar yo'q.
   - Bu tekshiruv Billz hujjatida aniq yozilmagan joylarni aniqlaydi: cashback maydonlari, mijoz ID'lari.
2. `python app.py` bilan botni ishga tushiring.
   - `BILLZ_READ_ONLY=true` paytida bot Billz'dan cheklarni oladi va mijozlarga chek yuboradi, lekin Billz'ga hech narsa yozmaydi.
   - Shu holatda 1–2 kun sinab ko'ring: ro'yxatdan o'ting, kassada xarid qiling, botga chek kelishini tekshiring.
3. Hammasi to'g'ri bo'lsa, `.env` da `BILLZ_READ_ONLY=false` qiling va botni qayta ishga tushiring. Shundan keyin bot:
   - yangi mijozlarni Billz'da yaratadi;
   - referal bonusini va kuygan cashbackni Billz balansiga yozadi.

   Sinov paytida yig'ilgan o'zgarishlar ham shu paytda yuboriladi.

## 4. Serverda ishga tushirish (Linux, Docker'siz)

```bash
sudo apt install python3.12 python3.12-venv sqlite3
sudo useradd -m bestshop
sudo mkdir -p /opt/bestshop_bot && sudo chown bestshop /opt/bestshop_bot
# loyiha fayllarini /opt/bestshop_bot ga ko'chiring (Windows'dagi .env va bestshop.db bilan birga)

cd /opt/bestshop_bot
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt   # PostgreSQL uchun: requirements-postgres.txt

sudo cp deploy/bestshop-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now bestshop-bot
sudo journalctl -u bestshop-bot -f      # loglar
```

**Muhim:**
- Bot bir vaqtda faqat **bitta joyda** ishlashi kerak. Serverga o'tganda Windows'dagi botni to'xtating.
- Windows'dagi `bestshop.db` faylini serverga ko'chirsangiz, barcha ma'lumotlar saqlanib qoladi.
- **Zaxira nusxa:** `deploy/backup.sh` ni cron'ga qo'shing (fayl ichida misol bor).
- **PostgreSQL (ixtiyoriy):** `pip install -r requirements-postgres.txt` qiling va `.env` da `DATABASE_URL=postgresql+asyncpg://...` yozing. Jadvallar ishga tushishda yaratiladi.

## 5. Birinchi admin

- **Developer** `.env` dagi `DEVELOPER_ID` bo'yicha tanib olinadi. Botga `/start` yozsangiz, admin paneli ochiladi.
- **Boshqa adminlar:** **🛡 Adminlar → ➕ Admin qo'shish** ni bosing va yangi adminning Telegram ID raqamini yozing.

## 6. Avtomatik vazifalar (Asia/Tashkent)

| Vaqt | Vazifa |
| --- | --- |
| Har 2 daqiqada | Billz: yangi cheklar, mijozga chek, kutilayotgan balans o'zgarishlarini yuborish |
| Har 10 daqiqada | Billz'ga hali bog'lanmagan mijozlarni bog'lash |
| 00:05 | 90 kun o'tgan cashbackni kuydirish va Billz balansidan ayirish |
| 03:00 | Billz balansi bilan bot hisobini solishtirish. Farq bo'lsa, Developer'ga hisobot |
| 10:00 | Tug'ilgan kun tabriki |
| 20:00 | 60/90/120 kun kelmagan mijozlarga xabar |
| 25-sana 10:00 | Adminlarga oylik to'lov eslatmasi |

Billz kaliti ishlamay qolsa yoki Billz bilan aloqa uzilsa, Developer'ga ogohlantirish keladi (6 soatda bir martadan ko'p emas).

## 7. Testlar

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
```

## 8. Tuzilma

```
app.py, loader.py             # ishga tushirish
data/                         # config.py (.env), settings.py (tekshiruv)
handlers/users, handlers/admins, handlers/errors
keyboards/, states/, filters/, middlewares/
services/                     # biznes mantiq: billz_sync, cashback, referal, tug'ilgan kun, statistika...
utils/billz_api/              # Billz API klienti (avtorizatsiya, tezlik chegarasi, javoblarni o'qish)
utils/db_api/                 # SQLAlchemy modellari va repository'lar
utils/scheduler.py            # rejalashtirilgan vazifalar
scripts/billz_check.py        # Billz'ni faqat o'qib tekshirish
locales/                      # uz, kaa (qoraqalpoq), ru, en matnlari
migrations/                   # Alembic
deploy/                       # systemd xizmati va zaxira nusxa skripti
boshqaruv.py                  # o'rnatish/tekshirish/ishga tushirish menyusi (ixtiyoriy)
```

Qarorlar: [DECISIONS.md](DECISIONS.md). G'oyalar: [IDEAS.md](IDEAS.md).
