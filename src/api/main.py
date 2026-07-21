"""
SIDEBA — src/api/main.py
FastAPI application — Backend + WebSocket real-time push.

Endpoints:
  GET  /                          → Serve dashboard HTML
  GET  /api/latest                → Prediksi terbaru
  GET  /api/history?n=48          → N prediksi terakhir
  GET  /api/stats                 → Statistik agregat
  GET  /api/weather               → Cuaca BMKG 3 lokasi
  GET  /api/model/info            → Info model ML
  POST /api/trigger               → Jalankan pipeline manual (untuk demo)
  WS   /ws/live                   → Push update real-time setiap 15 menit
"""

import os
import asyncio
import logging
import json
from datetime import datetime
from typing import Optional
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.responses import HTMLResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

# ── Admin Guard ────────────────────────────────────────────────────────────────

def require_admin_access(request: Request):
    """Allow localhost and trusted internal requests, require token for remote clients."""
    client_host = request.client.host if request.client else ""
    if client_host in {"127.0.0.1", "localhost"}:
        return None

    token = request.headers.get("x-admin-token", "").strip()
    expected = os.getenv("ADMIN_API_TOKEN", "").strip()
    if expected and token == expected:
        return None

    raise HTTPException(status_code=403, detail="Forbidden")


# ── Pydantic Payloads ───────────────────────────────────────────────────────────
class ConfigPayload(BaseModel):
    telegram_enabled: bool
    telegram_bot_token: str
    telegram_chat_id: str
    telegram_cooldown: int
    threshold_pasirampo_normal: float
    threshold_pasirampo_siaga: float
    threshold_pasirampo_waspada: float

class TestTelegramPayload(BaseModel):
    telegram_bot_token: str
    telegram_chat_id: str

class SimulatePayload(BaseModel):
    tma_jasinga: float
    debit_jasinga: float
    tma_cikande: float
    debit_cikande: float
    rain_jasinga: float
    rain_cikande: float
    rain_pasirampo: float

# ── Helper .env Writer ──────────────────────────────────────────────────────────
def update_env_file(configs: dict):
    env_path = Path(".env")
    if not env_path.exists():
        env_path.write_text("", encoding="utf-8")
        
    lines = env_path.read_text(encoding="utf-8").splitlines()
    updated_lines = []
    keys_written = set()
    
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in line:
            parts = stripped.split("=", 1)
            key = parts[0].strip()
            if key in configs:
                val = configs[key]
                val_str = "true" if val is True else ("false" if val is False else str(val))
                updated_lines.append(f"{key}={val_str}")
                keys_written.add(key)
                continue
        updated_lines.append(line)
        
    for key, val in configs.items():
        if key not in keys_written:
            val_str = "true" if val is True else ("false" if val is False else str(val))
            updated_lines.append(f"{key}={val_str}")
            
    env_path.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("sideba.api")

DASHBOARD_DIR = Path(__file__).parent.parent.parent / "dashboard"


# ── WebSocket Connection Manager ────────────────────────────────────────────────
class ConnectionManager:
    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)
        logger.info(f"[WS] Client terhubung. Total: {len(self.active)}")

    def disconnect(self, ws: WebSocket):
        self.active = [c for c in self.active if c != ws]
        logger.info(f"[WS] Client terputus. Total: {len(self.active)}")

    async def broadcast(self, data: dict):
        """Kirim data ke semua client yang terhubung."""
        message  = json.dumps(data, default=str)
        dead     = []
        for ws in self.active:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


ws_manager = ConnectionManager()


# ── Broadcast helper (dipanggil dari pipeline) ──────────────────────────────────
async def _broadcast_latest():
    """Ambil prediksi terbaru dan broadcast ke semua WS client."""
    from src.storage.database import DatabaseService
    db   = DatabaseService.get()
    pred = db.get_latest_prediction()
    if pred:
        await ws_manager.broadcast({"type": "update", "data": pred})


# ── App Lifecycle ────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("=" * 60)
    logger.info("🌊 SIDEBA — Sistem Prediksi Banjir Sungai Cidurian")
    logger.info("=" * 60)

    # Init DB
    from src.storage.database import DatabaseService
    DatabaseService.get()

    # Start Scheduler (pipeline + retrain)
    from src.scheduler.cronjob import start_scheduler
    start_scheduler()

    yield  # ← Server running

    # Shutdown
    from src.scheduler.cronjob import stop_scheduler
    stop_scheduler()
    logger.info("👋 SIDEBA shutdown.")


# ── FastAPI App ──────────────────────────────────────────────────────────────────
app = FastAPI(
    title       = "SIDEBA API",
    description = "Sistem Prediksi Banjir Sungai Cidurian",
    version     = "1.0.0",
    lifespan    = lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = ["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials = False,
    allow_methods     = ["GET", "POST"],
    allow_headers     = ["*"],
)

# Serve static assets (CSS, JS)
if DASHBOARD_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(DASHBOARD_DIR)), name="static")


# ── Routes ───────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse, tags=["Dashboard"])
async def serve_dashboard():
    """Serve web dashboard utama."""
    index = DASHBOARD_DIR / "index.html"
    if index.exists():
        response = HTMLResponse(content=index.read_text(encoding="utf-8"))
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        return response
    return HTMLResponse("<h1>Dashboard belum ditemukan</h1>", status_code=404)


@app.get("/api/latest", tags=["Prediction"])
async def get_latest():
    """Ambil hasil prediksi terbaru dari DB."""
    try:
        from src.storage.database import DatabaseService
        from src.engine.hydraulics import get_status_info
        from src.fetcher.bmkg_fetcher import BmkgFetcher

        db   = DatabaseService.get()
        pred = db.get_latest_prediction()

        if not pred:
            # Belum ada data — jalankan pipeline sekali
            from src.scheduler.orchestrator import run_pipeline
            result = run_pipeline(silent=True)
            return {"success": True, "data": result}

        # Enriched response
        weather = BmkgFetcher().fetch_all()
        pred["status_info"]  = get_status_info(pred.get("status", "NORMAL"))
        pred["weather"]      = weather
        return {"success": True, "data": pred}

    except Exception as exc:
        logger.error(f"[API] /api/latest error: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/history", tags=["Prediction"])
async def get_history(n: int = 48):
    """Ambil N prediksi terakhir untuk grafik tren."""
    n = min(max(n, 1), 200)
    from src.storage.database import DatabaseService
    db   = DatabaseService.get()
    rows = db.get_prediction_history(limit=n)

    # Format untuk Chart.js
    chart_data = {
        "timestamps":    [],
        "tma_jasinga":   [],
        "tma_cikande":   [],
        "tma_prediksi":  [],
        "status":        [],
        "arrival_hours": [],
    }
    for r in rows:
        dt = r.get("sirini_datetime") or str(r.get("created_at", ""))
        chart_data["timestamps"].append(dt[11:16] if len(dt) > 11 else dt)
        chart_data["tma_jasinga"].append(r.get("tma_jasinga"))
        chart_data["tma_cikande"].append(r.get("tma_cikande"))
        chart_data["tma_prediksi"].append(r.get("tma_prediksi"))
        chart_data["status"].append(r.get("status"))
        chart_data["arrival_hours"].append(r.get("arrival_hours"))

    return {"success": True, "data": chart_data, "records": rows}


@app.get("/api/stats", tags=["Statistics"])
async def get_stats():
    """Statistik agregat seluruh data prediksi."""
    from src.storage.database import DatabaseService
    db = DatabaseService.get()
    return {"success": True, "data": db.get_prediction_stats()}


@app.get("/api/weather", tags=["Weather"])
async def get_weather():
    """Prakiraan cuaca BMKG untuk 3 lokasi (Jasinga, Cikande, Pasirampo)."""
    from src.fetcher.bmkg_fetcher import BmkgFetcher
    try:
        weather = BmkgFetcher().fetch_all()
        return {"success": True, "data": weather}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/model/info", tags=["Model"])
async def get_model_info():
    """Info model ML yang aktif."""
    from src.engine.predictor import Predictor
    return {"success": True, "data": Predictor.model_info()}


@app.post("/api/trigger", tags=["Control"])
async def trigger_pipeline():
    """
    Jalankan pipeline prediksi secara manual (berguna untuk demo kampus).
    Pipeline dijalankan di background agar endpoint tidak timeout.
    """
    async def _run_bg():
        try:
            from src.scheduler.orchestrator import run_pipeline
            result = run_pipeline(silent=False)
            await ws_manager.broadcast({"type": "update", "data": result})
        except Exception as exc:
            logger.error(f"[API] Trigger pipeline error: {exc}", exc_info=True)

    asyncio.create_task(_run_bg())
    return {"success": True, "message": "Pipeline dimulai. Update akan dikirim via WebSocket."}


@app.get("/api/thresholds", tags=["Reference"])
async def get_thresholds():
    """Data threshold BBWS untuk referensi dashboard."""
    from src.engine.hydraulics import THRESHOLDS, STATUS_PRIORITY
    return {
        "success": True,
        "data": {
            s: THRESHOLDS[s] for s in STATUS_PRIORITY
        }
    }


# ── WebSocket Endpoint ──────────────────────────────────────────────────────────
@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    """
    WebSocket untuk push update real-time ke dashboard.
    - Saat connect: kirim data terbaru langsung
    - Setiap 15 menit: scheduler broadcast otomatis via ws_manager
    """
    await ws_manager.connect(websocket)

    # Kirim data terbaru saat pertama connect
    try:
        from src.storage.database import DatabaseService
        from src.engine.hydraulics import get_status_info, calculate_arrival
        from src.fetcher.bmkg_fetcher import BmkgFetcher
        db   = DatabaseService.get()
        pred = db.get_latest_prediction()
        if pred:
            pred["status_info"] = get_status_info(pred.get("status", "NORMAL"))
            try:
                pred["weather"] = BmkgFetcher().fetch_all()
            except Exception:
                pred["weather"] = {}
            pred["arrival"] = calculate_arrival(
                status  = pred.get("status", "NORMAL"),
                tma_jas = float(pred.get("tma_jasinga", 0) or 0),
                tma_cik = float(pred.get("tma_cikande", 0) or 0),
                q_jas   = float(pred.get("debit_jasinga", 0) or 0),
                q_cik   = float(pred.get("debit_cikande", 0) or 0),
            )
            await websocket.send_text(json.dumps(
                {"type": "init", "data": pred}, default=str
            ))
    except Exception as exc:
        logger.warning(f"[WS] Init data error: {exc}")

    # Pertahankan koneksi
    try:
        while True:
            # Terima ping dari client (opsional, mencegah timeout)
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text(json.dumps({
                    "type": "pong",
                    "ts":   datetime.now().isoformat()
                }))
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)





@app.get("/config", response_class=HTMLResponse, tags=["Dashboard"])
async def serve_config_page():
    """Serve halaman pengaturan tersembunyi."""
    config_page = DASHBOARD_DIR / "config.html"
    if config_page.exists():
        response = HTMLResponse(content=config_page.read_text(encoding="utf-8"))
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        return response
    return HTMLResponse("<h1>Halaman Pengaturan belum ditemukan</h1>", status_code=404)


@app.get("/api/config", tags=["Configuration"])
async def get_config():
    """Mengambil konfigurasi aktif dari .env."""
    return {
        "success": True,
        "data": {
            "telegram_enabled": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and os.getenv("TELEGRAM_CHAT_ID", "").strip()),
            "telegram_bot_token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
            "telegram_chat_id": os.getenv("TELEGRAM_CHAT_ID", ""),
            "telegram_cooldown": int(os.getenv("TELEGRAM_COOLDOWN_MINUTES", "30")),
            "threshold_pasirampo_normal": float(os.getenv("THRESHOLD_PASIRAMPO_NORMAL_MAX", "4.99")),
            "threshold_pasirampo_siaga": float(os.getenv("THRESHOLD_PASIRAMPO_SIAGA_MAX", "5.99")),
            "threshold_pasirampo_waspada": float(os.getenv("THRESHOLD_PASIRAMPO_WASPADA_MAX", "6.95")),
        }
    }


@app.post("/api/config", tags=["Configuration"])
async def save_config(payload: ConfigPayload, request: Request):
    require_admin_access(request)
    """Menyimpan konfigurasi baru ke .env."""
    try:
        new_configs = {
            "TELEGRAM_ENABLED": bool(payload.telegram_bot_token.strip() and payload.telegram_chat_id.strip()),
            "TELEGRAM_BOT_TOKEN": payload.telegram_bot_token.strip(),
            "TELEGRAM_CHAT_ID": payload.telegram_chat_id.strip(),
            "TELEGRAM_COOLDOWN_MINUTES": payload.telegram_cooldown,
            "THRESHOLD_PASIRAMPO_NORMAL_MAX": payload.threshold_pasirampo_normal,
            "THRESHOLD_PASIRAMPO_SIAGA_MAX": payload.threshold_pasirampo_siaga,
            "THRESHOLD_PASIRAMPO_WASPADA_MAX": payload.threshold_pasirampo_waspada,
        }
        update_env_file(new_configs)
        
        # Reload environment variables in current process immediately
        for k, v in new_configs.items():
            os.environ[k] = "true" if v is True else ("false" if v is False else str(v))
            
        # Hot-reload in-memory thresholds
        from src.engine import hydraulics, predictor
        
        pas_normal = float(payload.threshold_pasirampo_normal)
        pas_siaga  = float(payload.threshold_pasirampo_siaga)
        pas_waspada = float(payload.threshold_pasirampo_waspada)
        
        hydraulics.THRESHOLDS_PASIRAMPO = {
            "NORMAL":  {"min": 0.0,  "max": pas_normal,  "color": "#22c55e", "emoji": "🟢"},
            "SIAGA":   {"min": round(pas_normal + 0.01, 2),  "max": pas_siaga,  "color": "#facc15", "emoji": "🟡"},
            "WASPADA": {"min": round(pas_siaga + 0.01, 2),  "max": pas_waspada,  "color": "#ef4444", "emoji": "🔴"},
            "AWAS":    {"min": round(pas_waspada + 0.01, 2),  "max": 9999., "color": "#7c3aed", "emoji": "🚨"},
        }
        
        predictor.THRESHOLDS_PASIRAMPO = {
            "NORMAL":  (0.0,  pas_normal),
            "SIAGA":   (round(pas_normal + 0.01, 2),  pas_siaga),
            "WASPADA": (round(pas_siaga + 0.01, 2),  pas_waspada),
            "AWAS":    (round(pas_waspada + 0.01, 2),  9999.),
        }
        
        return {"success": True, "message": "Konfigurasi berhasil disimpan dan diterapkan."}
    except Exception as e:
        logger.error(f"[API] Gagal menyimpan konfigurasi: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/config/test-telegram", tags=["Configuration"])
async def test_telegram(payload: TestTelegramPayload, request: Request):
    require_admin_access(request)
    """Mengirim pesan uji coba ke Telegram Bot."""
    token = payload.telegram_bot_token.strip()
    chat_id = payload.telegram_chat_id.strip()
    
    if not token or not chat_id:
         raise HTTPException(status_code=400, detail="Token dan Chat ID wajib diisi.")
         
    try:
        import telegram
        bot = telegram.Bot(token=token)
        now_str = datetime.now().strftime("%d %b %Y %H:%M:%S WIB")
        test_msg = (
            f"📡 *SIDEBA — UJI COBA KONEKSI BOT*\n"
            f"_{now_str}_\n\n"
            f"✅ Uji coba koneksi Bot Telegram berhasil!\n"
            f"Token dan Chat ID Anda berfungsi dengan baik.\n\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Sistem Prediksi Banjir Sungai Cidurian"
        )
        await bot.send_message(chat_id=chat_id, text=test_msg, parse_mode="Markdown")
        return {"success": True, "message": "Pesan uji coba berhasil dikirim ke Telegram."}
    except Exception as e:
        logger.error(f"[API] Gagal test Telegram: {e}")
        raise HTTPException(status_code=500, detail=f"Koneksi gagal: {str(e)}")


@app.post("/api/config/simulate", tags=["Control"])
async def run_simulation(payload: SimulatePayload, request: Request):
    require_admin_access(request)
    """Jalankan siklus pipeline dengan data dummy manual untuk pengujian."""
    try:
        from src.engine.predictor import Predictor, classify_manual_status
        from src.engine.hydraulics import calculate_arrival, get_status_info
        from src.storage.database import DatabaseService
        
        # Hanya untuk MEMBACA histori sensor — simulasi TIDAK menulis ke database
        db = DatabaseService.get()
        
        current = {
            "tma_jas":          payload.tma_jasinga,
            "debit_jas":        payload.debit_jasinga,
            "tma_cik":          payload.tma_cikande,
            "debit_cik":        payload.debit_cikande,
            "rain_jasinga_mm":  payload.rain_jasinga,
            "rain_cikande_mm":  payload.rain_cikande,
            "rain_pasirampo_mm":payload.rain_pasirampo,
        }
        
        jas_hist = db.get_awlr_history(31, limit=96)
        cik_hist = db.get_awlr_history(30, limit=96)
        
        history = []
        cik_map = {r["sirini_datetime"]: r for r in cik_hist}
        for j in jas_hist:
            dt  = j.get("sirini_datetime") or j.get("created_at")
            c   = cik_map.get(str(dt)[:16], {})
            history.append({
                "datetime":         dt,
                "tma_jas":          j.get("tma", 0.0),
                "debit_jas":        j.get("debit", 0.0),
                "tma_cik":          c.get("tma", current["tma_cik"]),
                "debit_cik":        c.get("debit", current["debit_cik"]),
                "rain_jasinga_mm":  payload.rain_jasinga,
                "rain_cikande_mm":  payload.rain_cikande,
                "rain_pasirampo_mm":payload.rain_pasirampo,
            })
            
        predictor = Predictor()
        prediction = predictor.predict(current, history)

        manual_status = classify_manual_status(current)
        prediction["status"] = manual_status
        prediction["tma_prediksi"] = round(max(current["tma_jas"], current["tma_cik"]), 3)
        prediction["confidence"] = 1.0
        prediction["probabilities"] = {s: 0.0 for s in ["NORMAL", "SIAGA", "WASPADA", "AWAS"]}
        prediction["reg_model_used"] = "Manual Simulation Override"
        prediction["clf_model_used"] = "Manual Simulation Override"
        prediction["model_used"] = "Manual Simulation Override"
        
        arrival = calculate_arrival(
            status  = prediction["status"],
            tma_jas = current["tma_jas"],
            tma_cik = current["tma_cik"],
            q_jas   = current["debit_jas"],
            q_cik   = current["debit_cik"],
        )
        
        # Data simulasi TIDAK disimpan ke database — hanya digunakan untuk inferensi & notifikasi
        sirini_dt = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        weather = {
            "jasinga":   {"temperature": 27, "rainfall": payload.rain_jasinga, "weather_desc": "Simulasi"},
            "cikande":   {"temperature": 27, "rainfall": payload.rain_cikande, "weather_desc": "Simulasi"},
            "pasirampo": {"temperature": 27, "rainfall": payload.rain_pasirampo, "weather_desc": "Simulasi"},
        }
        
        result = {
            "success":           True,
            "prediction":        prediction,
            "arrival":           arrival,
            "weather":           weather,
            "current_data":      current,
            "sirini_datetime":   sirini_dt,
            "tma_jasinga":       current["tma_jas"],
            "tma_cikande":       current["tma_cik"],
            "debit_jasinga":     current["debit_jas"],
            "debit_cikande":     current["debit_cik"],
            "tma_prediksi":      prediction["tma_prediksi"],
            "status":            prediction["status"],
            "status_info":       get_status_info(prediction["status"]),
            "confidence":        prediction["confidence"],
            "arrival_hours":     arrival["arrival_hours"],
            "arrival_text":      arrival["arrival_text"],
            "rain_jasinga_mm":   payload.rain_jasinga,
            "rain_cikande_mm":   payload.rain_cikande,
            "rain_pasirampo_mm": payload.rain_pasirampo,
            "ran_at":            sirini_dt,
        }
        
        # Broadcast ke dashboard dengan tipe "simulation" — agar dashboard bisa
        # membedakan dari data nyata dan menampilkan banner peringatan mode simulasi
        await ws_manager.broadcast({"type": "simulation", "data": result})
        
        # Kirim notifikasi Telegram untuk mode simulasi menggunakan notifier terpusat
        try:
            from src.bot.notifier import send_notification
            sent = await send_notification(prediction, arrival, weather, force=True)
            if sent:
                logger.info(f"[SIM] Notifikasi Telegram simulasi terkirim → status={prediction['status']}")
            else:
                logger.info(f"[SIM] Notifikasi Telegram simulasi dilewati → status={prediction['status']}")
        except Exception as tel_err:
            logger.warning(f"[SIM] Notifikasi Telegram gagal: {tel_err}")
        
        return {
            "success": True, 
            "message": "Simulasi berhasil dijalankan.", 
            "data": {
                "tma_prediksi": prediction["tma_prediksi"],
                "status": prediction["status"],
                "arrival_text": arrival["arrival_text"]
            }
        }
    except Exception as exc:
        logger.error(f"[API] Gagal simulasi: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")
