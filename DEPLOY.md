# PythonAnywhere'ga joylash

Ilova bitta domenda ishlaydi: Django API (`/api/`), admin (`/admin/`) va React build (`frontend/dist`) ni Django o'zi beradi.
Quyida `USERNAME` — PythonAnywhere foydalanuvchi nomingiz.

## 1. Ma'lumotlar bazasi

| Tarif | Baza | `.env` |
|---|---|---|
| Bepul (Beginner) | MySQL | `DB_ENGINE=mysql` |
| Pullik (Hacker va yuqori) | PostgreSQL (qo'shimcha xizmat) | `DB_ENGINE=postgres` |

**MySQL:** Databases → MySQL → parol o'rnating → `akfa` nomli baza yarating. Baza to'liq nomi: `USERNAME$akfa`, host: `USERNAME.mysql.pythonanywhere-services.com`.

## 2. Kodni yuklash (Bash console)

```bash
git clone https://github.com/salikhabduvaliyev/savdoErp.git
cd savdoErp/backend
mkvirtualenv akfa --python=python3.11
pip install -r requirements.txt
pip install mysqlclient          # faqat MySQL uchun
cp .env.example .env
nano .env                        # quyidagi qiymatlarni yozing
```

`.env` (MySQL misolida):

```
DJANGO_SECRET_KEY=<uzun tasodifiy qator>
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=USERNAME.pythonanywhere.com
CSRF_TRUSTED_ORIGINS=https://USERNAME.pythonanywhere.com
DB_ENGINE=mysql
DB_NAME=USERNAME$akfa
DB_USER=USERNAME
DB_PASSWORD=<MySQL paroli>
DB_HOST=USERNAME.mysql.pythonanywhere-services.com
CORS_ALLOWED_ORIGINS=https://USERNAME.pythonanywhere.com
```

Maxfiy kalit yaratish: `python -c "import secrets; print(secrets.token_urlsafe(50))"`

```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser      # platforma admini (kompaniyalarga muddat beradi)
```

Demo ma'lumot kerak bo'lsa (ixtiyoriy): `python manage.py seed_demo`

## 3. Web ilova (Web tab)

1. **Add a new web app** → *Manual configuration* → Python 3.11.
2. **Virtualenv:** `/home/USERNAME/.virtualenvs/akfa`
3. **WSGI configuration file** — ichini to'liq almashtiring:

```python
import os
import sys

path = "/home/USERNAME/savdoErp/backend"
if path not in sys.path:
    sys.path.insert(0, path)
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
```

4. **Static files** (tezroq ishlashi uchun):

| URL | Directory |
|---|---|
| `/static/` | `/home/USERNAME/savdoErp/backend/staticfiles` |
| `/assets/` | `/home/USERNAME/savdoErp/frontend/dist/assets` |

   > **`/media/` ni bu jadvalga qo'shmang, qo'shilgan bo'lsa o'chiring.** Yuklangan fayllarni Django imzoli havola bilan
   > beradi. `/media/` shu yerda tursa, fayllar tekshiruvsiz hammaga ochilib qoladi. Tekshirish: imzosiz
   > `https://USERNAME.pythonanywhere.com/media/...` havolasi 403 qaytarishi kerak.

5. **Force HTTPS** — yoqing. **Reload** tugmasini bosing.

Ochish: `https://USERNAME.pythonanywhere.com`

## 4. Yangilash (keyingi o'zgarishlar)

Frontend build (`frontend/dist`) repoga qo'shib yuboriladi, PythonAnywhere'da Node.js kerak emas.
Lokal kompyuterda: `cd frontend && npm run build`, keyin commit va push.

```bash
cd ~/savdoErp && git pull
cd backend && workon akfa
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
```

So'ng Web tab → **Reload**. Muhim: Reload faqat barcha buyruqlar tugagandan keyin bosiladi.

### "No module named 'apps....'" xatosi (konsolda `check` ishlasa ham)

PythonAnywhere'da web server fayllarni tarmoq disk orqali o'qiydi. `git pull` paytida sayt ochilsa,
yangilangan fayl "yo'q" deb keshda qolishi mumkin: konsol faylni ko'radi, sayt ko'rmaydi. Yechim —
`.py` fayllarni qayta yozish va `__pycache__` ni tozalash, so'ng Reload:

```bash
cd ~/savdoErp/backend
find . -name "__pycache__" -type d -prune -exec rm -rf {} +
find apps config -name "*.py" -exec sh -c 'cp -p "$1" "$1.tmp" && mv "$1.tmp" "$1"' _ {} \;
```

## 5. Kunlik zaxira

`python manage.py backup` baza va yuklangan fayllarni bitta zip qiladi va tekshiradi. Oxirgi 14 kunlik nusxa saqlanadi.
Buyruq faqat o'zi yaratgan `akfa-YYYY-MM-DD.zip` fayllarini o'chiradi. Papka: `--dir`, bo'lmasa muhitdagi yoki `.env` dagi
`BACKUP_DIR`, bo'lmasa loyiha yonidagi `<loyiha>_zaxira/kunlik`.

- **PythonAnywhere:** Tasks → Scheduled task, kuniga bir marta:
  `/home/USERNAME/.virtualenvs/akfa/bin/python /home/USERNAME/savdoErp/backend/manage.py backup`
- **Server tashqarisidagi nusxa:** zaxira server diskining o'zida turadi. Files bo'limidan zip faylni vaqti-vaqti bilan
  kompyuterga yuklab oling. Faylda mijozlar ma'lumoti bor, uni begonalarga bermang.
- **`.env` zaxiraga kirmaydi.** `DJANGO_SECRET_KEY` va (bo'lsa) `PASSWORD_VAULT_KEY` ni alohida, xavfsiz joyda saqlang.
  Ularsiz platforma adminiga ko'rinadigan parollar ochilmaydi. `DJANGO_SECRET_KEY` ni almashtirmoqchi bo'lsangiz, avval
  `PASSWORD_VAULT_KEY` ga eski qiymatni yozing.

**Tiklash.** Avval yangi, bo'sh bazaga tiklab tekshiring, ishlayotgan baza ustiga yozmang:

| Zip ichidagi fayl | Buyruq |
|---|---|
| `baza.dump` (PostgreSQL) | `pg_restore --no-owner -U FOYDALANUVCHI -d YANGI_BAZA baza.dump` |
| `baza.sql` (MySQL) | `mysql -u FOYDALANUVCHI -p YANGI_BAZA < baza.sql` |
| `baza.sqlite3` | saytni to'xtatib, `backend/db.sqlite3` o'rniga qo'ying (eskisini boshqa nom bilan saqlab) |

`media/` papkasini `backend/media/` ga ko'chiring. Keyin `.env` ni yangi bazaga sozlab, `python manage.py migrate` ni bajaring.

## Eslatmalar

- **CBU kurslari:** bepul tarifda tashqi saytlarga kirish cheklangan (faqat ruxsat etilganlar ro'yxati). `cbu.uz` ro'yxatda bo'lmasa, kurslar avtomatik olinmaydi. Ularni Sozlamalar → Valyutalar'da qo'lda kiritasiz yoki pullik tarifga o'tasiz.
- **Kurslarni har kuni yangilash** (pullik tarif): Tasks → Scheduled task, kuniga bir marta:
  `/home/USERNAME/.virtualenvs/akfa/bin/python /home/USERNAME/savdoErp/backend/manage.py update_rates`
- **Lokal ma'lumotlarni ko'chirish** (PostgreSQL → MySQL): lokalda
  `python manage.py dumpdata --natural-foreign --exclude contenttypes --exclude auth.permission --exclude sessions -o data.json`,
  serverda migratsiyadan keyin `python manage.py loaddata data.json`.
