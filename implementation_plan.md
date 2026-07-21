# Rencana Implementasi: Dashboard Pengaturan Konfigurasi Tersembunyi (Config Dashboard)

Menambahkan fitur halaman pengaturan tersembunyi (`/config`) untuk mengonfigurasi parameter ambang batas (*threshold*) Jasinga & Cikande, konfigurasi Telegram API (Bot Token & Chat ID), status aktif Telegram, durasi *cooldown* notifikasi, serta **fitur pengujian dan simulasi sistem menggunakan data dummy** (untuk menguji respon status Normal, Siaga, Waspada, dan Awas secara instan). Pengaturan ini akan disimpan langsung ke berkas `.env` secara dinamis agar langsung diterapkan oleh sistem.

---

## User Review Required

> [!IMPORTANT]
> **Rute Tersembunyi**: Halaman pengaturan akan diakses melalui alamat URL `/config` (atau `/settings`). Tidak akan ada tombol, ikon, atau menu tautan dari dashboard utama (`index.html`) untuk menjaga kerahasiaan sesuai instruksi Anda.
> 
> **Simulasi Data Dummy**: Kami akan menyediakan formulir simulasi khusus di mana Anda dapat menginputkan TMA, Debit, dan Curah Hujan tiruan (*dummy*). Saat tombol "Jalankan Simulasi" diklik, sistem akan mengalirkan data tersebut ke Mesin Prediksi (ML) & Hidrolika, menyimpan hasilnya ke database, mengirimkan notifikasi ke Telegram, dan melakukan pembaruan real-time (*broadcast* WS) ke dashboard utama Anda.

---

## Open Questions

Ada beberapa asumsi yang kami tetapkan:
1. Apakah Anda setuju rute tersembunyi dipasang pada `/config`? (Bisa disesuaikan jika ingin nama lain seperti `/admin` atau `/settings`).
2. Desain halaman pengaturan akan mengadopsi tema *Dark Mode Premium* yang seragam dengan dashboard utama agar tetap estetik.

---

## Proposed Changes

### Component 1 — Konfigurasi Lingkungan (`.env`)

#### [MODIFY] [.env](file:///c:/Users/LENOVO/Desktop/sideba/.env)
Menyediakan variabel baru di bagian bawah berkas `.env` untuk mendukung perubahan dinamis ambang batas:
```env
# ─── AMBANG BATAS DINAMIS (Konfigurasi dari Dashboard /config) ──────────────────
THRESHOLD_CIK_NORMAL_MAX=4.99
THRESHOLD_CIK_SIAGA_MAX=5.99
THRESHOLD_CIK_WASPADA_MAX=6.95

THRESHOLD_JAS_NORMAL_MAX=1.99
THRESHOLD_JAS_SIAGA_MAX=3.99
THRESHOLD_JAS_WASPADA_MAX=5.99
```

---

### Component 2 — Logika Hidrolika & Predictor (Membaca Env)

#### [MODIFY] [hydraulics.py](file:///c:/Users/LENOVO/Desktop/sideba/src/engine/hydraulics.py)
Mengubah definisi kamus `THRESHOLDS` dan `THRESHOLDS_JASINGA` agar membaca nilai dari variabel lingkungan dengan *fallback* bawaan:
*   Membaca `THRESHOLD_CIK_*` dan `THRESHOLD_JAS_*` menggunakan `os.getenv()`.
*   Menghitung rentang minimum dan maksimum secara otomatis berdasarkan batas atas tingkat sebelumnya.

#### [MODIFY] [predictor.py](file:///c:/Users/LENOVO/Desktop/sideba/src/engine/predictor.py)
Menyesuaikan logika klasifikasi cadangan `_threshold_status` dan kamus `THRESHOLDS` di `predictor.py` agar sinkron dengan ambang batas dinamis yang didefinisikan di `hydraulics.py`.

---

### Component 3 — FastAPI Backend (Rute, API, & Simulator)

#### [MODIFY] [main.py](file:///c:/Users/LENOVO/Desktop/sideba/src/api/main.py)
*   **Rute Endpoint Baru**:
    *   `GET /config`: Menyajikan berkas halaman `dashboard/config.html`.
    *   `GET /api/config`: Mengembalikan konfigurasi aktif saat ini (kredensial Telegram, status aktif, durasi cooldown, dan ambang batas).
    *   `POST /api/config`: Menerima JSON dari frontend, memperbarui nilai di berkas `.env` (membaca berkas, mencari kecocokan kunci, mengganti nilainya, lalu menulisnya kembali), dan merespons sukses.
    *   `POST /api/config/test-telegram`: Menerima parameter token dan chat ID dari formulir halaman pengaturan, mengirim pesan uji coba ke Telegram secara instan, dan mengembalikan hasil status sukses/gagal.
    *   `POST /api/config/simulate`: Menerima input data dummy (TMA Jasinga/Cikande, Debit Jasinga/Cikande, Curah Hujan), menjalankan pipeline prediksi asinkron dengan menyuntikkan data dummy tersebut (mengabaikan API Sirini/BMKG), menghitung hidrolika, menyimpan hasil prediksi ke DB, memicu notifikasi Telegram jika status berubah, dan menyebarkan (*broadcast*) pembaruan real-time via WebSocket.
*   **Fungsi Pembantu**: Menambahkan fungsi `update_env_file(new_configs: dict)` untuk menulis ulang variabel di berkas `.env` secara aman tanpa merusak struktur atau komentar yang ada.

---

### Component 4 — Frontend Pengaturan, Pengujian, & Simulasi

#### [NEW] [config.html](file:///c:/Users/LENOVO/Desktop/sideba/dashboard/config.html)
Membuat berkas baru di dalam folder `dashboard/` berupa halaman pengaturan premium (Dark Mode) dengan:
*   Formulir Pengaturan Telegram (Checkbox Aktif, Input Token, Input Chat ID, Input Cooldown) beserta tombol **"Uji Kirim Notifikasi"**.
*   **Formulir Simulasi Data Dummy (Pengujian Kondisi)**:
    *   Input: TMA Jasinga, Debit Jasinga, TMA Cikande, Debit Cikande, Hujan (Jasinga, Cikande, Pasirampo).
    *   Tombol: **"Jalankan Simulasi Data Dummy"**.
    *   Log/Hasil respons keluaran (TMA prediksi, status yang diperoleh, dan estimasi waktu tiba).
*   Formulir Pengaturan Ambang Batas Jasinga & Cikande.
*   Tombol "Simpan Pengaturan" dan indikator status penyimpanan.
*   Pemberitahuan (*Notification/Toast*) jika penyimpanan sukses.

---

## Verification Plan

### Automated/Manual Tests
1. **Verifikasi Akses Rute**:
   * Buka browser dan masuk secara manual ke `http://localhost:8000/config`.
2. **Pengujian Tombol Uji Telegram**:
   * Masukkan Token dan Chat ID Anda ke formulir.
   * Klik tombol **Uji Kirim Notifikasi** dan pastikan pesan uji masuk ke Telegram secara real-time.
3. **Pengujian Simulasi Data Dummy**:
   * Masukkan data dummy yang mewakili kondisi banjir (misal: TMA Cikande = `6.2` m, Debit Cikande = `95` m3/s, TMA Jasinga = `3.5` m).
   * Klik tombol **Jalankan Simulasi Data Dummy**.
   * Pastikan output respons menampilkan status `WASPADA` atau `AWAS` dengan estimasi waktu tiba yang dihitung secara hidrolik.
   * Periksa di tab dashboard utama (`http://localhost:8000`), pastikan status dashboard utama berubah secara instan melalui dorongan (*push*) WebSocket dan grafik tren menampilkan titik data baru tersebut.
   * Periksa apakah Telegram mengirimkan notifikasi peringatan banjir riil dengan data dummy tersebut.
4. **Verifikasi Penyimpanan Data (POST)**:
   * Ubah salah satu nilai ambang batas, simpan, dan pastikan berkas `.env` terperbarui.
