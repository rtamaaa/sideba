# 🌊 SIDEBA — Sistem Prediksi Banjir Sungai Cidurian

**Machine Learning + Real-time IoT Early Warning System**

> Studi Kasus: Pos Jasinga (Hulu) → Pos Cikande → Desa Pasirampo (Hilir)
> Data: AWLR Sirini (BBWSC3/PUPR) · Cuaca: BMKG

---

## 📌 Ringkasan

SIDEBA adalah sistem prediksi banjir berbasis machine learning yang menggabungkan:

- Data ketinggian muka air AWLR dari API Sirini
- Data cuaca BMKG untuk kondisi hujan
- Pipeline otomatis setiap 15 menit
- Database MySQL untuk penyimpanan hasil
- Dashboard web dengan update real-time via WebSocket
- Notifikasi Telegram saat status berubah

---

## 🚀 Fitur Utama

- Prediksi TMA menggunakan Random Forest Regressor
- Klasifikasi status banjir dengan Random Forest Classifier
- Pipeline otomatis `fetch → predict → save → notify`
- Retraining model otomatis saat data baru mencukupi
- Dashboard web real-time dengan WebSocket
- Telegram notification dengan cooldown anti-spam

---

## 📦 Prasyarat

- Python 3.11 atau lebih baru
- MySQL / MariaDB
- Koneksi internet untuk API Sirini dan BMKG
- File model terlatih:
  - `rf_regressor.pkl`
  - `rf_classifier.pkl`

---

## 🛠️ Instalasi

1. Buka PowerShell dan masuk ke folder proyek:

   ```powershell
   cd c:\Users\LENOVO\Desktop\sideba
   ```

2. Buat virtual environment dan aktifkan:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install dependency:

   ```powershell
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. Buat database MySQL:

   ```sql
   CREATE DATABASE sideba CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```

5. Periksa dan sesuaikan konfigurasi file `.env`.

6. Jalankan migrasi database:

   ```powershell
   python migrate.py migrate
   ```

7. Jika ingin melihat status migrasi:

   ```powershell
   python migrate.py status
   ```

---

## ⚙️ Konfigurasi `.env`

Edit file `.env` di root proyek dan sesuaikan dengan lingkungan Anda.

Contoh konfigurasi:

```ini
APP_HOST=0.0.0.0
APP_PORT=8000
APP_DEBUG=false
APP_TIMEZONE=Asia/Jakarta

DB_HOST=localhost
DB_PORT=3306
DB_USERNAME=root
DB_PASSWORD=your_password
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

- Jika `REGRESSOR` dan `CLASSIFIER` hanya berisi nama file, aplikasi akan mencari model di root proyek.
- Jika model berada di luar root proyek, gunakan path absolut.
- Set `TELEGRAM_ENABLED=true` hanya setelah `TELEGRAM_BOT_TOKEN` dan `TELEGRAM_CHAT_ID` benar.

---

## ▶️ Menjalankan Aplikasi

```powershell
uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```

Akses dashboard di:

```text
http://localhost:8000
```

---

## 🔍 Endpoint API

- `GET /api/latest` — prediksi terbaru
- `GET /api/history?n=48` — riwayat prediksi
- `GET /api/weather` — data cuaca BMKG
- `GET /api/model/info` — informasi model
- `POST /api/trigger` — jalankan pipeline manual
- `WS /ws/live` — WebSocket update real-time

---

## 🧱 Struktur Proyek

```
sideba/
├── .env
├── INSTALLASI.md
├── README.md
├── requirements.txt
├── dashboard/
│   ├── app.js
│   ├── config.html
│   ├── index.html
│   └── style.css
├── src/
│   ├── api/
│   │   └── main.py
│   ├── bot/
│   │   └── notifier.py
│   ├── engine/
│   │   ├── hydraulics.py
│   │   └── predictor.py
│   ├── fetcher/
│   │   ├── awlr_fetcher.py
│   │   └── bmkg_fetcher.py
│   ├── scheduler/
│   │   ├── cronjob.py
│   │   └── orchestrator.py
│   └── storage/
│       └── database.py
└── storage/
    └── cache/
```

---

## 📊 Performa Model

| Model | Metrik | Nilai |
|---|---|---|
| RF Regressor | MAE Test | **3.18 cm** |
| RF Regressor | R² Test | **0.9978** |
| RF Classifier | Accuracy Test | **98.15%** |
| RF Classifier | F1-Macro | **0.9444** |
| RF Classifier | OOB Score | **0.998** |

**Fitur teratas:**
- `tma_cik_lag_15m` — 49.2%
- `tma_cik_max_1h` — 23.8%
- `tma_cik_lag_30m` — 14.9%

---

## ⚙️ Detail Teknis

| Fitur | Implementasi |
|---|---|
| Data source | API Sirini + BMKG |
| Data cleaning | Auto cm→m, filter nilai negatif, stale detection |
| ML Engine | Random Forest Regressor + Classifier |
| Hydraulics | Perhitungan arrival time dua segmen |
| Notifikasi | Telegram dengan cooldown 30 menit |
| Scheduler | APScheduler 15 menit + retrain rutin |
| Database | MySQL via SQLAlchemy |
| Dashboard | WebSocket update real-time |

---

## 📌 Catatan Penting

- Database MySQL dibuat otomatis saat aplikasi pertama kali dijalankan.
- Jika model gagal dimuat, aplikasi akan fallback ke threshold statis.
- Gunakan `TELEGRAM_ENABLED=false` untuk menonaktifkan notifikasi Telegram sementara.
- Sesuaikan konfigurasi database jika menggunakan Laragon/XAMPP.

---

## Created by Muhammad Rizky Pratama
