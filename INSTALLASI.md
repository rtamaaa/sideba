# Panduan Instalasi dan Menjalankan SIDEBA

## 1. Persiapan

1. Pastikan Python 3.11+ telah terpasang di Windows.
2. Pastikan MySQL/MariaDB tersedia dan dapat diakses.
3. Pastikan Anda telah memiliki repo SIDEBA di folder `c:\Users\LENOVO\Desktop\sideba`.

## 2. Aktifkan Virtual Environment

Buka PowerShell dan masuk ke folder proyek:

```powershell
cd c:\Users\LENOVO\Desktop\sideba
```

Buat dan aktifkan virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> Jika PowerShell menolak menjalankan skrip, jalankan `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` terlebih dahulu.

## 3. Install Dependencies

```powershell
pip install --upgrade pip
pip install -r requirements.txt
```

## 4. Konfigurasi Database MySQL

1. Jalankan MySQL/MariaDB.
2. Buat database baru sesuai nama di `.env`, misalnya `sideba`.
3. Pastikan kredensial di `.env` cocok dengan akun MySQL Anda.

Contoh membuat database di MySQL:

```sql
CREATE DATABASE sideba CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

## 5. Periksa dan Edit `.env`

File `.env` berada di root proyek. Pastikan nilai berikut benar:

```
APP_HOST=0.0.0.0
APP_PORT=8000
APP_DEBUG=false
APP_TIMEZONE=Asia/Jakarta

DB_HOST=localhost
DB_PORT=3306
DB_USERNAME=root
DB_PASSWORD=root  ##sesuaikan dengan password MySQL Anda
DB_DATABASE=sideba

SIRINI_BASE_URL=https://c3-ffews.sda.pu.go.id/api/awlr-logs/public
SIRINI_STATION_JASINGA=31
SIRINI_STATION_CIKANDE=30
SIRINI_STALE_HOURS=2

BMKG_BASE_URL=https://api.bmkg.go.id/publik/prakiraan-cuaca
BMKG_ADM4_JASINGA=32.01.19.2005
BMKG_ADM4_PASIRAMPO=36.03.06.2001
BMKG_ADM4_CIKANDE=36.04.15.2001
BMKG_CACHE_TTL=1800

REGRESSOR=rf_regressor.pkl
CLASSIFIER=rf_classifier.pkl

FETCH_INTERVAL_MINUTES=15
NOTIFY_CHECK_MINUTES=5
RETRAIN_INTERVAL_HOURS=24
RETRAIN_MIN_ROWS=100

TELEGRAM_BOT_TOKEN=your_bot_token_here
TELEGRAM_CHAT_ID=your_chat_id_here
TELEGRAM_ENABLED=false
TELEGRAM_COOLDOWN_MINUTES=30

THRESHOLD_PASIRAMPO_NORMAL_MAX=4.99
THRESHOLD_PASIRAMPO_SIAGA_MAX=5.99
THRESHOLD_PASIRAMPO_WASPADA_MAX=6.95
```

Catatan:
- Jika `REGRESSOR` dan `CLASSIFIER` hanya diisi nama file, maka aplikasi akan mencari file di root proyek.
- Jika file model `.pkl` disimpan di lokasi lain, gunakan path absolut lengkap.
- Set `TELEGRAM_ENABLED=true` hanya jika token dan chat ID Telegram sudah benar.

## 6. Siapkan File Model

Pastikan file model terlatih tersedia di folder utama proyek:

- `rf_regressor.pkl`
- `rf_classifier.pkl`

Jika file tidak ada, salin dari sumber model yang benar atau letakkan di folder root proyek.

## 7. Jalankan Aplikasi

Di PowerShell dengan virtual environment aktif:

```powershell
uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```

Jika ingin menjalankan tanpa reload:

```powershell
uvicorn src.api.main:app --host 0.0.0.0 --port 8000
```

## 8. Akses Dashboard

Buka browser dan kunjungi:

```
http://localhost:8000
```

## 9. Verifikasi Server Berjalan

1. Akses endpoint API:

   - `http://localhost:8000/api/latest`
   - `http://localhost:8000/api/history?n=10`
   - `http://localhost:8000/api/weather`

2. Pastikan response JSON muncul tanpa error.
3. Jika tidak muncul, periksa log PowerShell untuk pesan error dan perbaiki konfigurasi `.env` atau koneksi database.

## 10. Tips Tambahan

- Jika menggunakan Laragon atau XAMPP, sesuaikan `DB_HOST`, `DB_PORT`, `DB_USERNAME`, dan `DB_PASSWORD`.
- Jika ingin memutus notifikasi Telegram sementara, set `TELEGRAM_ENABLED=false`.
- Database tabel akan dibuat otomatis saat aplikasi dijalankan pertama kali.

---

## Ringkas

1. `cd c:\Users\LENOVO\Desktop\sideba`
2. `python -m venv .venv`
3. `.\.venv\Scripts\Activate.ps1`
4. `pip install -r requirements.txt`
5. Edit `.env`
6. Jalankan `uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload`
7. Buka `http://localhost:8000`
