# 🌊 LAPORAN ANALISIS FITUR SISTEM predikSI BANJIR (SIDEBA)
**Sistem Prediksi Banjir Machine Learning · Sungai Cidurian**
*Studi Kasus: Pos Jasinga (Hulu) → Pos AWLR Cikande (Tengah) → Desa Pasirampo (Hilir)*

Laporan ini menyajikan analisis mendalam mengenai arsitektur, fitur teknis, pemodelan machine learning, perhitungan hidrolika, serta antarmuka (dashboard) sistem **SIDEBA** berdasarkan analisis langsung pada berkas kode sumber di repositori.

---

## 📌 Ringkasan Arsitektur Sistem

SIDEBA dirancang dengan pendekatan modular yang memisahkan antara pengumpulan data (*data ingestion*), penyimpanan (*storage*), mesin inferensi (*inference engine*), penjadwal otomatis (*scheduler*), dan penyajian data melalui API serta Dashboard real-time (*presentation layer*).

```mermaid
graph TD
    %% Ingest Layer
    subgraph Ingest [Pengumpulan Data - 15 Menit]
        A[API Sirini - PUPR] -->|TMA & Debit Jasinga/Cikande| F1[awlr_fetcher.py]
        B[API BMKG] -->|Cuaca 3 Lokasi| F2[bmkg_fetcher.py]
    end

    %% Storage Layer
    subgraph Storage [Penyimpanan - MySQL]
        DB[(Database MySQL)]
        F1 -->|Simpan data mentah| DB
        F2 -->|Simpan ramalan cuaca| DB
    end

    %% Engine Layer
    subgraph Engine [Mesin Inferensi & Hidrolika]
        P[predictor.py]
        H[hydraulics.py]
        O[orchestrator.py]
        
        DB -->|Ambil histori 24 Jam| O
        O -->|Kirim current + history| P
        O -->|Kirim TMA + Debit| H
        P -->|1. Prediksi TMA Pasirampo<br>2. Prediksi Status Bahaya| O
        H -->|Kalkulasi Kecepatan & Waktu Tiba| O
        O -->|Simpan Hasil Prediksi| DB
    end

    %% Notification Layer
    subgraph Alert [Notifikasi Telegram]
        N[notifier.py]
        O -->|Perubahan Status Bahaya| N
        N -->|Kirim Alert| TG((Telegram Channel))
    end

    %% API & Presentation Layer
    subgraph Presentation [Penyajian Real-time]
        API[main.py - FastAPI & WebSocket]
        WS[WebSocket Live Connection]
        Dash[dashboard/index.html - SPA]
        
        DB -->|Query REST API| API
        API -->|Push Data Terupdate| WS
        WS -->|Update UI Otomatis| Dash
    end
    
    style Ingest fill:#1e293b,stroke:#38bdf8,stroke-width:2px,color:#f8fafc
    style Storage fill:#1e293b,stroke:#a78bfa,stroke-width:2px,color:#f8fafc
    style Engine fill:#1e293b,stroke:#f97316,stroke-width:2px,color:#f8fafc
    style Alert fill:#1e293b,stroke:#f43f5e,stroke-width:2px,color:#f8fafc
    style Presentation fill:#1e293b,stroke:#10b981,stroke-width:2px,color:#f8fafc
```

---

## 🛠️ Detail Fitur dan Implementasi Kode

Berikut adalah rincian fungsionalitas dari setiap komponen utama dalam kode SIDEBA:

### 1. Ingestion & Cleaning Data (`src/fetcher/`)
Komponen ini bertugas mengonsumsi data dari API eksternal secara tangguh (*robust*):
*   **AWLR Fetcher ([awlr_fetcher.py](file:///c:/Users/LENOVO/Desktop/sideba/src/fetcher/awlr_fetcher.py))**:
    *   **Sumber Data**: Mengambil data Tinggi Muka Air (TMA) dan Debit secara real-time dari API Sirini (PUPR) untuk Pos Jasinga (ID: 31) dan Pos Cikande (ID: 30).
    *   **Toleransi SSL**: Dilengkapi dengan penonaktifan verifikasi sertifikat SSL (`verify=False`) karena sertifikat SSL server Sirini sering kedaluwarsa.
    *   **Mekanisme Retry**: Menerapkan pencobaan otomatis (*retry logic*) hingga 3 kali dengan batas waktu (*timeout*) 15 detik.
    *   **Pembersihan Data Otomatis**: 
        *   Mendeteksi unit: Jika nilai TMA > 20.0 meter, diasumsikan API mengirimkan data dalam satuan cm dan secara otomatis dikonversi ke meter (`val / 100.0`).
        *   Menyaring data anomali: TMA negatif dan nilai di luar batas fisik wajar (0–20 meter) diabaikan (`return None`).
        *   Mendeteksi Data Macet (*Stale*): Jika timestamp data dari API lebih tua dari 2 jam (`SIRINI_STALE_HOURS`), bendera `is_stale` diset ke `True` untuk memberi tahu sistem.
*   **BMKG Fetcher ([bmkg_fetcher.py](file:///c:/Users/LENOVO/Desktop/sideba/src/fetcher/bmkg_fetcher.py))**:
    *   Mengambil prakiraan cuaca regional berbasis kode wilayah ADM4 (Kecamatan Jasinga, Cikande, dan Pasirampo).
    *   **Caching Cerdas**: Menyimpan respons API BMKG ke dalam berkas JSON lokal selama 30 menit (`CACHE_TTL = 1800`) untuk mengurangi pemanggilan API eksternal yang berlebihan dan mempercepat respon sistem.
    *   **Pencari Slot Terdekat**: Mengekstrak data curah hujan (`tp` dalam mm/3jam), suhu, dan kelembapan dari slot waktu prakiraan cuaca terdekat dengan waktu sistem saat ini.

### 2. Mesin Inferensi ML (`src/engine/predictor.py`)
Menerapkan arsitektur model Random Forest dengan skema cadangan ke ambang batas (*threshold*):
*   **Arsitektur Model**:
    *   **Regresi TMA**: Menggunakan **Random Forest Regressor** (memberikan nilai prediksi kontinu TMA Pasirampo dalam meter).
    *   **Klasifikasi Status**: Menggunakan **Random Forest Classifier** (menghasilkan status: `NORMAL`, `SIAGA`, `WASPADA`, `AWAS`).
    *   **Last-Resort Fallback**: Jika seluruh pemanggilan model machine learning gagal (misal: akibat pustaka rusak atau memori penuh), sistem secara otomatis beralih ke aturan berbasis ambang batas (*threshold*) dinamis Pasirampo.
*   **Feature Engineering (80 Fitur)**:
    Sistem mengekstrak informasi historis (24 jam ke belakang @ interval 15 menit) untuk membentuk matriks fitur yang kaya:
    *   *Lag Features*: Selisih waktu mundur (hingga 12 jam untuk Jasinga dan 3 jam untuk Cikande) untuk menangkap pergerakan air.
    *   *Rolling Statistics*: Rata-rata (*mean*), nilai tertinggi (*max*), dan deviasi standar (*std*) TMA pada jendela waktu 1, 3, 6, dan 12 jam.
    *   *Rainfall Features*: Lag curah hujan dan total akumulasi hujan DAS (*total DAS rainfall*) 3, 6, dan 12 jam terakhir.
    *   *Temporal Features*: Siklus waktu diubah menggunakan fungsi sinusoidal (`sin` / `cos` untuk jam dan bulan) serta indikator musim hujan (`is_rainy_season`).
*   **Override Kelas Minoritas (Awas)**:
    Berdasarkan data historis 3 tahun, tidak ada sampel kondisi `AWAS` yang valid karena kesalahan sensor (*sensor error*). Untuk menjamin keselamatan publik, sistem menerapkan aturan *safety override*: **Jika prediksi numerik TMA mencapai $\ge$ 7.0 meter, status dipaksa menjadi `AWAS` terlepas dari hasil klasifikasi model.**

### 3. Perhitungan Hidrolika Dinamis (`src/engine/hydraulics.py`)
Berbeda dari sistem peringatan dini statis, SIDEBA menghitung waktu tempuh air (*arrival time*) secara dinamis di setiap siklus 15 menit menggunakan **Persamaan Kontinuitas ($V = Q/A$)**:
1.  **Luas Penampang ($A$)**: Dihitung berdasarkan lebar sungai rata-rata (Jasinga: $12.5\text{ m}$, Cikande: $18.5\text{ m}$) dikalikan Tinggi Muka Air ($A = \text{lebar} \times \text{TMA}$).
2.  **Kecepatan Aliran ($V$)**: Kecepatan riil air dihitung dari pembagian debit terhadap luas penampang ($V = Q/A$).
3.  **Celerity ($C$)**: Kecepatan rambat gelombang kinematik (gelombang banjir) diestimasikan sebesar $C = \frac{5}{3} \times V$.
4.  **Waktu Tempuh ($t$)**: Dihitung untuk dua segmen terpisah:
    *   Segmen 1: Jasinga $\rightarrow$ Cikande ($66.9\text{ km}$)
    *   Segmen 2: Cikande $\rightarrow$ Pasirampo ($9.1\text{ km}$)
    *   Total alur sungai yang dianalisis: $76.0\text{ km}$.
*   **Fallback Empiris**: Jika sensor tidak mengirimkan data debit ($Q$) atau TMA secara lengkap, sistem akan menggunakan parameter kecepatan gelombang empiris dari laporan verifikasi ($C$ hulu normal $\approx 2.87\text{ m/s}$, waspada $\approx 3.62\text{ m/s}$).

### 4. Database & ORM (`src/storage/database.py`)
Menggunakan **SQLAlchemy Core** dengan driver **PyMySQL** untuk menghubungkan ke database MySQL. Terdiri dari 4 tabel utama dengan prefiks `sideba_`:
* Skema database dapat dikelola secara eksplisit melalui CLI migrasi `migrate.py` dan folder `migrations/`, dengan status migrasi yang dilacak di tabel MySQL `sideba_migrations`.
1.  `sideba_awlr_logs`: Log data mentah dari API Sirini. Menerapkan pemeriksaan duplikat berbasis stasiun dan waktu sensor untuk mencegah redundansi.
2.  `sideba_prediction_logs`: Menyimpan histori prediksi, status bahaya, kepercayaan model (*confidence*), dan perhitungan waktu tiba.
3.  `sideba_bmkg_logs`: Log ramalan cuaca lokal.
4.  `sideba_retrain_logs`: Log performa evaluasi ($R^2$, MAE, Akurasi, F1-Score) dari proses pelatihan ulang model.

### 5. Notifikasi Telegram (`src/bot/notifier.py` & `src/scheduler/cronjob.py`)
Menerapkan sistem peringatan dini (*Early Warning System*) langsung ke ponsel petugas/warga via Telegram Bot:
*   **Pemicu Dinamis**:
    *   *Status Naik*: Jika tingkat bahaya meningkat (misal: `NORMAL` $\rightarrow$ `SIAGA`), notifikasi langsung dikirim seketika tanpa *cooldown*.
    *   *Status Turun*: Mengirimkan notifikasi 1 kali untuk mengabarkan bahwa kondisi air telah membaik.
    *   *Status Tetap Bahaya*: Jika air menetap di status bahaya ($\ge$ `SIAGA`), notifikasi pengingat dikirim berkala mengikuti batasan *cooldown* (default 30 menit).
*   **Konten Informatif**: Format pesan Markdown menyertakan visualisasi emoji bahaya, hasil prediksi TMA, tingkat keyakinan kecerdasan buatan (*AI confidence*), rincian kecepatan rambat gelombang per segmen sungai, serta ramalan cuaca BMKG terkini.

### 6. Pipeline Otomatis & Retraining (`src/scheduler/cronjob.py`)
Mengelola seluruh aktivitas berkala di latar belakang menggunakan **APScheduler**:
*   **Siklus 15 Menit**: Menjalankan pipeline utama (ambil data $\rightarrow$ hitung prediksi ML $\rightarrow$ kalkulasi hidrolika $\rightarrow$ simpan hasil).
*   **Siklus 5 Menit**: Memantau database untuk mendeteksi perubahan status guna memicu peringatan Telegram.
*   **Siklus Bulanan (Retraining Otomatis)**:
    Setiap bulan (tanggal 1 pukul 02:00 WIB), sistem memeriksa jumlah data baru di MySQL. Jika terdapat minimal 100 baris data baru sejak pelatihan terakhir, sistem akan secara otomatis mengekspor seluruh riwayat data (hingga 20.000 baris), melatih kembali (*retrain*) model **Random Forest Regressor** dan **Random Forest Classifier**, memverifikasi performa metrik, menimpanya ke berkas `.pkl` yang aktif, dan melakukan *hot-reload* model ke dalam memori tanpa mematikan server FastAPI.

### 7. API Layer & Real-time Push (`src/api/main.py`)
Menggunakan **FastAPI** yang ringan dan berkinerja tinggi:
*   **Penyajian Dashboard**: Melayani berkas statis web SPA (*Single Page Application*).
*   **REST Endpoints**: Menyediakan API publik untuk data prediksi terakhir (`/api/latest`), data historis grafis Chart.js (`/api/history`), statistik sistem (`/api/stats`), cuaca (`/api/weather`), dan status model (`/api/model/info`).
*   **Configuration & Simulation**: Tersedia halaman tersembunyi `/config` dan API untuk menyimpan threshold Telegram, menguji koneksi bot (`/api/config/test-telegram`), serta menjalankan simulasi dummy (`/api/config/simulate`). Simulasi ini memproses input dummy, mendorong hasil ke WebSocket, dan dapat mengirim notifikasi Telegram tanpa menyimpan data ke database.
*   **WebSocket Real-time (`/ws/live`)**:
    Menyediakan koneksi dua arah yang persisten. Begitu siklus pipeline selesai dijalankan oleh scheduler, data terbaru akan langsung di-broadcast ke seluruh tab browser pengguna yang terbuka secara instan tanpa perlu memuat ulang halaman (*zero lag updates*).

### 8. Web Dashboard SPA (`dashboard/`)
Antarmuka pengguna premium yang dirancang menggunakan Vanilla CSS (Dark Mode):
*   **Desain Premium & Dinamis**: Warna latar gelap elegan dengan visualisasi kartu status yang warnanya berubah secara dinamis sesuai tingkat bahaya (Hijau: Normal, Kuning: Siaga, Merah: Waspada, Ungu: Awas).
*   **Marker Interaktif**: Indikator batas aman berupa penggaris linier interaktif (*threshold bar*) yang bergeser secara halus mengikuti nilai TMA prediksi.
*   **Visualisasi Grafik (Chart.js)**:
    1.  *Tren TMA 24 Jam*: Grafik garis interaktif yang membandingkan TMA riil Jasinga, Cikande, dan prediksi di Pasirampo.
    2.  *Distribusi Status*: Grafik donat (*doughnut chart*) untuk memantau frekuensi status air secara historis.
    3.  *Estimasi Waktu Tiba*: Grafik batang untuk memantau fluktuasi waktu rambat banjir dalam beberapa jam terakhir.
*   **Demo Trigger**: Tombol manual "Perbarui Sekarang" yang memicu pipeline secara asinkron di backend (sangat berguna untuk demo saat sidang skripsi/pengujian kampus).

---

## 📊 Matriks Fitur & Berkas Kode Terkait

| Nama Fitur | Komponen Backend | Komponen Frontend | Berkas Terkait |
|---|---|---|---|
| **Pembersihan Data Sirini** | `AwlrFetcher` | — | [awlr_fetcher.py](file:///c:/Users/LENOVO/Desktop/sideba/src/fetcher/awlr_fetcher.py) |
| **Cache Prakiraan BMKG** | `BmkgFetcher` | Weather Mini Cards | [bmkg_fetcher.py](file:///c:/Users/LENOVO/Desktop/sideba/src/fetcher/bmkg_fetcher.py) |
| **Prediksi ML** | `Predictor` | Status Card & Model Tag | [predictor.py](file:///c:/Users/LENOVO/Desktop/sideba/src/engine/predictor.py) |
| **Arrival Time Hidrolik** | `calculate_arrival` | Arrival Card & Breakdown | [hydraulics.py](file:///c:/Users/LENOVO/Desktop/sideba/src/engine/hydraulics.py) |
| **Notifikasi Telegram** | `TelegramNotifier` | — | [notifier.py](file:///c:/Users/LENOVO/Desktop/sideba/src/bot/notifier.py) |
| **Pelatihan Ulang Otomatis**| `_job_retrain` | Info Model (MAE, R²) | [cronjob.py](file:///c:/Users/LENOVO/Desktop/sideba/src/scheduler/cronjob.py) |
| **WebSocket Broadcast** | `ConnectionManager` | WebSocket Client | [main.py](file:///c:/Users/LENOVO/Desktop/sideba/src/api/main.py) & [app.js](file:///c:/Users/LENOVO/Desktop/sideba/dashboard/app.js) |
| **Visualisasi Tren** | — | Chart.js Charts | [app.js](file:///c:/Users/LENOVO/Desktop/sideba/dashboard/app.js) |

---

## 💡 Temuan Teknis & Rekomendasi untuk Skripsi/Pengembangan

1.  **Konsistensi Penamaan Status BBWS**:
    Urutan keparahan status resmi BBWS adalah **Normal $\rightarrow$ Siaga $\rightarrow$ Waspada $\rightarrow$ Awas**. Hal ini telah diterapkan dengan baik pada kode predictor dan hidrolika, menggantikan konvensi umum (yang biasanya menempatkan Waspada sebelum Siaga). Pastikan bab metodologi di naskah skripsi menjelaskan alasan pemilihan urutan ini berdasarkan rujukan resmi BBWSC3.
2.  **Solusi terhadap 0 Sampel AWAS**:
    Pendekatan **Minority Class Override** di `predictor.py` (baris 436) merupakan langkah mitigasi cerdas untuk mengatasi ketidaktersediaan data banjir ekstrem (`AWAS`) akibat kerusakan sensor di masa lalu. Ini adalah poin diskusi akademis yang sangat berbobot untuk ditulis pada Bab V (Pembahasan) skripsi Anda.
3.  **Selisih Metode Hidrolika**:
    Laporan verifikasi mencatat adanya selisih estimasi kecepatan aliran metode Manning dengan data riil (kontinuitas $Q/A$). Penggunaan metode kontinuitas berbasis data debit sensor riil sebagai perhitungan utama dalam kode sudah sangat tepat karena mewakili kondisi sungai yang sebenarnya, dibandingkan persamaan Manning yang sensitif terhadap estimasi koefisien kekasaran ($n$) dan kemiringan rata-rata ($S$) alur sungai sepanjang $66.9\text{ km}$.
