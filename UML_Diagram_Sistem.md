# 📐 DIAGRAM UML SISTEM SIDEBA
Laporan ini memuat representasi arsitektur perangkat lunak sistem **SIDEBA** (Sistem Prediksi Banjir Sungai Cidurian) menggunakan diagram UML standar (Class Diagram, Sequence Diagram, dan Component Diagram) berbasis Mermaid.

---

## 1. UML Class Diagram (Struktur Sistem)
Diagram kelas di bawah menggambarkan struktur orientasi objek pada backend SIDEBA, hubungan antar service, serta parameter data yang dilewatkan.

```mermaid
classDiagram
    %% Fetcher Module
    class AwlrFetcher {
        +int station_id
        +str url
        +Session session
        +fetch_latest() dict
        +fetch_history(limit: int) list
        -_fetch_raw() list
    }
    
    class BmkgFetcher {
        +fetch_location(adm4: str) dict
        +fetch_all() dict
        +get_rainfall_mm(adm4: str) float
    }

    %% Database Module
    class DatabaseService {
        -_instance: DatabaseService
        +Engine engine
        +get() DatabaseService
        +save_awlr(station_id: int, name: str, data: dict) bool
        +get_awlr_history(station_id: int, limit: int) list
        +save_prediction(payload: dict) int
        +get_prediction_history(limit: int) list
        +get_latest_prediction() dict
        +get_prediction_stats() dict
        +save_bmkg(adm4: str, name: str, data: dict) void
        +save_retrain_log(payload: dict) void
        +get_last_retrain() dict
        +export_for_training(limit: int) list
    }

    %% Inference Engine Module
    class Predictor {
        +predict(current: dict, history: list) dict
        +is_ready() bool
        +model_info() dict
        -_predict_tma(X: DataFrame) tuple
        -_predict_status(X: DataFrame, tma: float) tuple
    }

    class _ModelStore {
        +object rf_reg
        +object rf_clf
        +list rf_reg_feats
        +list rf_clf_feats
        +list rf_clf_labels
        +bool _ready
        +load() void
    }

    %% Notifier Module
    class TelegramNotifier {
        -Bot _bot
        +send(text: str) bool
        +notify_if_needed(pred: dict, arr: dict, wx: dict) bool
    }

    %% API / Connection Module
    class ConnectionManager {
        +list active
        +connect(ws: WebSocket) void
        +disconnect(ws: WebSocket) void
        +broadcast(data: dict) void
    }

    %% Relationships
    DatabaseService --* AwlrFetcher : Menggunakan untuk simpan/baca
    DatabaseService --* BmkgFetcher : Menggunakan untuk simpan
    Predictor --> _ModelStore : Menggunakan model dari
    TelegramNotifier --> DatabaseService : Membaca data terakhir
    ConnectionManager <-- API_Endpoints : Broadcast update
    
    class API_Endpoints {
        +serve_dashboard() HTMLResponse
        +get_latest() dict
        +get_history(n: int) dict
        +get_stats() dict
        +get_weather() dict
        +trigger_pipeline() dict
    }
```

---

## 2. UML Sequence Diagram (Alur Eksekusi Pipeline 15 Menit)
Diagram urutan di bawah menjabarkan langkah-langkah interaksi asinkron sistem saat scheduler memicu pipeline prediksi berkala.

```mermaid
sequenceDiagram
    autonumber
    actor Scheduler as APScheduler (15m)
    participant Pipe as orchestrator.py
    participant AF as awlr_fetcher.py
    participant BF as bmkg_fetcher.py
    participant DB as database.py (MySQL)
    participant HP as predictor.py (ML)
    participant HY as hydraulics.py
    participant WS as ConnectionManager (WS)
    participant Client as Web Browser Dashboard

    Scheduler->>Pipe: run_pipeline()
    
    %% Step 1: Fetching
    activate Pipe
    Pipe->>AF: fetch_both_stations()
    AF-->>Pipe: data Jasinga & Cikande (TMA + Debit)
    Pipe->>DB: save_awlr() (Simpan data mentah)
    
    Pipe->>BF: fetch_all()
    BF-->>Pipe: data Cuaca 3 Lokasi (Rainfall mm/3jam)
    Pipe->>DB: save_bmkg() (Simpan data cuaca)

    %% Step 2: Data Preparation
    Pipe->>DB: get_awlr_history(limit=96)
    DB-->>Pipe: riwayat data Jasinga + Cikande 24 Jam
    
    %% Step 3: ML Inference
    Pipe->>HP: predict(current_data, history)
    activate HP
    HP->>HP: build_features() (Ekstraksi 80 Fitur)
    HP->>HP: Jalankan Model Regresi & Klasifikasi
    HP-->>Pipe: prediksi TMA & Status Bahaya
    deactivate HP

    %% Step 4: Hydraulics Calculation
    Pipe->>HY: calculate_arrival(status, current_data)
    HY-->>Pipe: Waktu Tiba & Kecepatan Rambat (m/s & km/h)

    %% Step 5: Save & Broadcast
    Pipe->>DB: save_prediction(hasil_lengkap)
    DB-->>Pipe: prediction_id
    
    Pipe->>WS: broadcast(hasil_lengkap)
    WS->>Client: Send Text Frame (Live WebSocket Update)
    Client->>Client: Update Visual & Grafik Chart.js
    
    deactivate Pipe
```

---

## 3. UML Sequence Diagram (Pengecekan Notifikasi & Alert Telegram)
Pengecekan status notifikasi berjalan secara independen setiap 5 menit untuk memantau eskalasi status air.

```mermaid
sequenceDiagram
    autonumber
    actor Scheduler as APScheduler (5m)
    participant Pipe as cronjob.py (_job_notify)
    participant DB as database.py
    participant HY as hydraulics.py
    participant BF as bmkg_fetcher.py
    participant TG as notifier.py (Telegram)
    actor User as Telegram Channel/Petugas

    Scheduler->>Pipe: _job_notify()
    activate Pipe
    Pipe->>DB: get_latest_prediction()
    DB-->>Pipe: data prediksi terakhir

    Pipe->>Pipe: Evaluasi Perubahan Status (Eskalasi/Normalisasi)
    
    alt Status Naik / Kondisi Membaik / Cooldown Lewat
        Pipe->>HY: calculate_arrival() (Hitung ulang waktu tiba riil)
        HY-->>Pipe: data arrival
        Pipe->>BF: fetch_pasirampo() (Ambil cuaca terkini)
        BF-->>Pipe: data cuaca
        
        Pipe->>TG: fire_notify(prediction, arrival, weather)
        activate TG
        TG->>TG: _build_message() (Format Markdown + Emoji)
        TG->>User: Kirim pesan Telegram Bot API
        TG-->>Pipe: Sukses
        deactivate TG
    else Tidak Ada Perubahan / Dalam Masa Cooldown
        Pipe->>Pipe: Skip & Log (Logger.debug)
    end
    deactivate Pipe
```

---

## 4. UML Component Diagram (Arsitektur Fisik)
Menunjukkan bagaimana komponen internal SIDEBA berinteraksi dengan API pihak ketiga dan antarmuka pengguna.

```mermaid
graph LR
    %% External components
    subgraph External_APIs [API Pihak Ketiga]
        Sirini[API Sirini BBWSC3]
        BMKG[API Prakiraan BMKG]
        Telegram[Telegram Bot API]
    end

    %% Internal components
    subgraph SIDEBA_App [Aplikasi SIDEBA Backend]
        Fetcher[Fetcher Module]
        Engine[Prediction & Hydraulics Engine]
        DB_Service[Database Service]
        Sched[APScheduler Service]
        API_Server[FastAPI Web Server]
    end

    subgraph Presentation_Layer [Antarmuka SPA]
        WebClient[Web Dashboard Browser Client]
    end

    subgraph Data_Storage [Penyimpanan]
        MySQL[(MySQL Database)]
        Cache[(File Cache JSON)]
    end

    %% Interactions
    Fetcher -->|GET HTTPS| Sirini
    Fetcher -->|GET HTTPS| BMKG
    Fetcher -->|Tulis Cache| Cache
    Fetcher -->|Tulis Data Mentah| DB_Service
    
    DB_Service -->|Tulis/Baca SQL| MySQL
    
    Sched -->|Trig berkala| Fetcher
    Sched -->|Trig berkala| Engine
    Engine -->|Baca Histori & Simpan Prediksi| DB_Service
    
    Engine -->|POST HTTPS Alert| Telegram
    
    API_Server -->|Query Data| DB_Service
    API_Server -->|WebSocket & REST JSON| WebClient
    
    style SIDEBA_App fill:#1e293b,stroke:#3b82f6,stroke-width:2px,color:#f8fafc
    style External_APIs fill:#111827,stroke:#f43f5e,stroke-width:1px,color:#f8fafc
    style Data_Storage fill:#111827,stroke:#10b981,stroke-width:1px,color:#f8fafc
    style Presentation_Layer fill:#1e293b,stroke:#a78bfa,stroke-width:2px,color:#f8fafc
```
