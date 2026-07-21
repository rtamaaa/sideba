# Laporan Verifikasi Data & Perhitungan Hidrolik
### Sungai Cidurian — Pos Jasinga, Pos AWLR Cikande, Kampung Bojong (Desa Pasir Ampo)

---

## 1. Verifikasi Lokasi & Jarak

### 1.1 Titik-titik yang terverifikasi

| Titik | Koordinat | Sumber |
|---|---|---|
| Pos Jasinga ("Bendungan Jasinga") | -6.477, 106.469 (6°28'37.2"S 106°28'08.4"E) | **Terverifikasi** -- dikonfirmasi user, cocok persis (selisih 0,00 km) dengan koordinat skrip lama |
| Pos AWLR Cikande ("Bendungan Cikande") | -6.183361, 106.356222 (6°11'00.1"S 106°21'22.4"E) | Diberikan user, format DMS dikonversi |
| Kampung Bojong, Desa Pasir Ampo, Kec. Kresek | -6.165271, 106.393802 | Diberikan user |

### 1.2 Urutan aliran terkonfirmasi

**Jasinga (hulu) → Cikande → Kampung Bojong (hilir)** — dikonfirmasi user, konsisten dengan penurunan elevasi (107 mdpl → 19 mdpl → ~15 mdpl).

### 1.3 Jarak garis lurus (Haversine)

| Segmen | Jarak |
|---|---|
| Jasinga ↔ Cikande | 34,95 km |
| Cikande ↔ Kampung Bojong | 4,62 km |
| Jasinga ↔ Kampung Bojong | 35,65 km |

### 1.4 Jarak alur sungai (mengikuti kelokan, diberikan user)

| Segmen | Jarak alur |
|---|---|
| Cikande ↔ Kampung Bojong | **6,0 km** |
| Cikande ↔ Pasirampo (titik acuan berbeda, belum dikonfirmasi sama dengan Kp. Bojong) | **9,1 km** |
| Jasinga ↔ Pasirampo | **76 km** |
| Jasinga ↔ Cikande (implied: 76 − 9,1) | **66,9 km** |

**Catatan belum terselesaikan:** ada dua angka berbeda untuk jarak Cikande↔Pasirampo (6,0 km vs 9,1 km) yang belum dikonfirmasi apakah keduanya mengacu ke titik yang sama (Kampung Bojong) atau titik berbeda di Desa Pasirampo. Laporan ini memakai **9,1 km** untuk perhitungan arrival time karena itu angka yang paling baru dikonfirmasi, tapi ini perlu diklarifikasi ulang sebelum jadi angka final skripsi.

**Riwayat koreksi jarak Jasinga↔Pasirampo:** docstring script lama menyebut 44,3 km (alur) — angka ini terbukti berbeda jauh, digantikan 76 km yang dikonfirmasi user belakangan (selisih 71,6%).

---

## 2. Verifikasi Elevasi & Slope

| Titik | Elevasi | Keyakinan |
|---|---|---|
| Jasinga | 107 mdpl | Terverifikasi (BPS) |
| Cikande (Desa Cikande, Kec. Jayanti) | 19 mdpl | Cukup yakin (topographic-map.com/SRTM) |
| Kampung Bojong / Pasir Ampo | 15 mdpl | **Terverifikasi** -- dikonfirmasi user setara dengan Koper (desa tetangga sekecamatan, elevasi sama) |

**Slope rata-rata (dihitung dari elevasi ÷ jarak alur):**

| Segmen | Slope |
|---|---|
| Jasinga → Cikande | 0,001315 (0,1315%) |
| Cikande → Pasirampo | 0,000440 (0,0440%) |

---

## 3. Threshold Status Resmi (BBWS)

| Status | Cikande | Jasinga |
|---|---|---|
| Normal | < 5,0 m | < 2,0 m |
| Siaga | 5,0 – 5,99 m | 2,0 – 3,99 m |
| Waspada | 6,0 – 6,95 m | 4,0 – 5,99 m |
| Awas | > 7,0 m | > 6,0 m |

**Urutan keparahan resmi: Normal → Siaga → Waspada → Awas** (dikonfirmasi user; berbeda dari asumsi konvensi umum yang sempat dipakai di notebook training sebelumnya).

**Validasi:** threshold Cikande di atas cocok 100% dengan kolom `status` di data mentah `cikande_data_complete_2023-01-01_to_2026-04-19.csv` (di luar 1 baris error sensor).

---

## 4. Temuan Kualitas Data

### 4.1 File `jasinga_data_3years_20230420_to_20260419.csv`
- Total baris: 171.676, rentang 2023-01-01 s/d 2026-04-19
- Dua gap besar: 2023-01-01→2023-07-23 (204 hari) dan 2023-09-26→2024-07-23 (300 hari) — total ~504 hari kosong
- Kelengkapan data: 52,1% dari total rentang waktu
- Kolom `status`: 72% baris kosong (NaN); yang terisi selalu "Normal" (maks 1,45 m) meski TMA pernah mencapai 3,0 m — kolom status Jasinga di file ini tidak reliable untuk threshold
- 2.434 baris TMA negatif (tidak valid secara fisik)
- 4 baris timestamp duplikat

### 4.2 File `cikande_data_complete_2023-01-01_to_2026-04-19.csv`
- Total baris: 208.439, rentang 2023-01-01 s/d 2026-04-19 (lebih lengkap dari Jasinga, gap terbesar 27 hari)
- 5.015 baris TMA negatif
- 92 baris TMA > 7 m (kandidat "Awas") — semua terbukti tidak valid:
  - 1 baris (2026-02-13 19:50, TMA 8,96 m): lonjakan-turun instan dalam 5 menit -> error sensor
  - 1 plateau (15 Maret 2024, 06:28-12:57): TMA konstan persis 8,95 m selama 6,5 jam tanpa variasi -> indikasi sensor macet
  - 2 baris nilai fisik mustahil (300 m, 570 m)
  - Sisanya: titik terisolasi tanpa pola kenaikan/penurunan wajar
  - Bukti penguat: dari 92 baris ini, hanya 1 yang punya nilai `debit` valid (dan itu baris yang sudah terbukti error) -- 91 sisanya `debit = NaN`, menandakan sistem sumber data sendiri menganggapnya di luar jangkauan valid
- Kesimpulan: 0 (nol) sampel Awas valid tersedia di seluruh dataset 3+ tahun.

### 4.3 Overlap data Jasinga-Cikande
- Dari 28.902 jam total rentang, hanya 14.184 jam (~591 hari, ~49%) di mana kedua stasiun punya data valid bersamaan
- Periode training gabungan yang benar-benar kontinu realistis dimulai ~Juli 2024, bukan awal 2023

---

## 5. Perhitungan Kecepatan Aliran & Arrival Time

### 5.1 Data lebar sungai (dikonfirmasi user)

| Titik | Lebar sungai |
|---|---|
| Jasinga | 10 - 15 m (dipakai: 12,5 m) |
| Cikande | 15 - 22 m (dipakai: 18,5 m) |
| Pasirampo | 15 - 18 m |

### 5.2 Metode Kontinuitas (V = Q/A) -- metode utama, berbasis data debit riil

Asumsi penampang persegi panjang sederhana: A = lebar x TMA.

**Kondisi Normal:**

| | Jasinga | Cikande |
|---|---|---|
| Q | 5,81 m3/s | 4,08 m3/s |
| TMA | 0,27 m | 0,66 m |
| A | 3,38 m2 | 12,21 m2 |
| V = Q/A | 1,72 m/s | 0,33 m/s |
| Celerity (~5/3 x V) | 2,87 m/s | 0,56 m/s |

Arrival time kondisi Normal:
- Jasinga -> Cikande (66,9 km): 6,48 jam
- Cikande -> Pasirampo (9,1 km): 4,54 jam
- Total: ~11,0 jam

**Kondisi Waspada:**

| | Jasinga | Cikande |
|---|---|---|
| Q | 10,5925 m3/s | 62,0183 m3/s |
| TMA | 0,39 m | 4,00 m |
| A | 4,88 m2 | 74,00 m2 |
| V = Q/A | 2,17 m/s | 0,84 m/s |
| Celerity | 3,62 m/s | 1,40 m/s |

Arrival time kondisi Waspada:
- Jasinga -> Cikande: 5,13 jam
- Cikande -> Pasirampo: 1,81 jam
- Total: ~6,94 jam

**Pola yang teramati:** semakin tinggi debit/TMA, semakin cepat celerity dan semakin pendek arrival time (11,0 jam -> 6,94 jam). Ini konsisten secara fisik -- implikasinya, waktu peringatan yang tersedia justru makin singkat saat kondisi makin parah.

### 5.3 Cross-check dengan Formula Manning

Menggunakan n = 0,035 (referensi Chow 1959, sungai alami dataran rendah), slope hasil elevasi SRTM (0,1315% segmen Jasinga-Cikande), dan R dihitung dari lebar+TMA kondisi Normal:

| | Hasil Manning | Hasil Q/A (observasi) | Selisih |
|---|---|---|---|
| V Jasinga (kondisi Normal) | 0,42 m/s | 1,72 m/s | 76% |

Selisih signifikan. Kemungkinan penyebab: (a) Pos Jasinga berada di/dekat struktur bendungan ("Bendungan Jasinga"), yang hidrolikanya tidak sepenuhnya mengikuti asumsi channel terbuka sederhana; (b) slope rata-rata 66,9 km tidak merepresentasikan kondisi lokal di titik Jasinga yang notabene di area lebih curam (elevasi 107 mdpl); (c) koefisien n=0,035 kemungkinan tidak sesuai kondisi aktual.

Rekomendasi: pakai hasil metode Q/A (kontinuitas, berbasis data debit riil) sebagai angka utama; sajikan hasil Manning sebagai pembanding dengan penjelasan sumber selisihnya.

---

## 6. Ringkasan Isu yang Masih Perlu Diselesaikan

| # | Isu | Status |
|---|---|---|
| 1 | Jarak Cikande<->Pasirampo: 6,0 km vs 9,1 km -- titik acuan sama atau beda? | Belum terjawab |
| 2 | Elevasi presisi Kampung Bojong | **Selesai** -- dikonfirmasi user setara Koper (15 mdpl) |
| 3 | Elevasi presisi Cikande untuk slope segmen Cikande-Pasirampo yang lebih akurat | Dipakai 19 mdpl (area umum), bukan titik presisi Pos AWLR |
| 4 | Koordinat resmi Pos Jasinga | **Selesai** -- dikonfirmasi user (6°28'37.2"S 106°28'08.4"E), cocok dengan koordinat skrip lama |
| 5 | Penyebab selisih besar Manning vs Q/A di Jasinga | Diduga terkait struktur bendungan, belum dikonfirmasi |
| 6 | Threshold status resmi untuk Jasinga | Diberikan user (Siaga2/Waspada4/Awas6), belum ada dokumen tertulis resmi sebagai rujukan sitasi |

---

## 7. Rekomendasi Tindak Lanjut

1. Klarifikasi titik acuan "Pasirampo" (6,0 km vs 9,1 km) sebelum angka jarak dipakai final.
2. Bersihkan data mentah: buang TMA negatif, buang 92 baris kandidat "Awas" yang terbukti tidak valid, potong periode training ke jendela kontinu (~Juli 2024 - April 2026).
3. Terapkan threshold status resmi (Siaga/Waspada/Awas: Cikande 5/6/7, Jasinga 2/4/6) ke ulang notebook training, gantikan threshold lama yang tidak sesuai sumber resmi.
4. Cari dokumentasi tertulis resmi (BBWSC3/PUPR) untuk threshold Jasinga sebagai rujukan sitasi yang bisa dipertanggungjawabkan di sidang.
5. Pertimbangkan menyajikan dua metode arrival time (Q/A dan Manning) berdampingan di Bab IV, dengan pembahasan terbuka soal selisihnya.
