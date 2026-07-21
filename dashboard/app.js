/**
 * SIDEBA — dashboard/app.js
 * Real-time dashboard logic: WebSocket + REST API + Chart.js
 */

'use strict';

// ── Config ────────────────────────────────────────────────────────────────────
const API_BASE = '';   // Same origin
const WS_URL   = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/live`;

// ── State ──────────────────────────────────────────────────────────────────────
let charts = {};
let ws     = null;
let wsRetry = 0;

// ── Status Helpers ────────────────────────────────────────────────────────────
const STATUS_META = {
  NORMAL:  { emoji: '🟢', label: 'Normal',  color: '#22c55e' },
  SIAGA:   { emoji: '🟡', label: 'Siaga',   color: '#facc15' },
  WASPADA: { emoji: '🔴', label: 'Waspada', color: '#ef4444' },
  AWAS:    { emoji: '🚨', label: 'AWAS!',   color: '#a855f7' },
};

function getMeta(status) {
  return STATUS_META[status] || { emoji: '❓', label: status || '—', color: '#94a3b8' };
}

/**
 * Hitung posisi marker pada threshold bar (0–100%).
 * Bar dibagi 4 zona: Normal(<5), Siaga(5–6), Waspada(6–7), Awas(≥7)
 * Tampilan linear: map TMA 0–8m ke 0–100%
 */
function tmaToBarPct(tma) {
  const t = Math.max(0, Math.min(tma, 8));
  return (t / 8) * 100;
}

// ── Utility ───────────────────────────────────────────────────────────────────
const $ = id => document.getElementById(id);
const fmt = (v, d=2) => (v != null && !isNaN(v)) ? parseFloat(v).toFixed(d) : '—';
const fmtPct = v => (v != null && !isNaN(v)) ? `${(v*100).toFixed(1)}%` : '—';

function setTxt(id, val)  { const el = $(id); if (el) el.textContent = val; }
function setHTML(id, val) { const el = $(id); if (el) el.innerHTML  = val; }

function flashUpdate(id) {
  const el = $(id);
  if (!el) return;
  el.classList.remove('fade-in');
  void el.offsetWidth;
  el.classList.add('fade-in');
}

// ── WebSocket ─────────────────────────────────────────────────────────────────
function connectWS() {
  const dot    = $('wsDot');
  const status = $('wsStatus');

  ws = new WebSocket(WS_URL);

  ws.onopen = () => {
    wsRetry = 0;
    dot.className = 'ws-dot connected';
    status.textContent = 'Live';
    console.log('[WS] Connected');
    // Heartbeat ping setiap 30 detik
    setInterval(() => ws && ws.readyState === 1 && ws.send('ping'), 30000);
  };

  ws.onmessage = (e) => {
    try {
      const msg = JSON.parse(e.data);
      if (msg.type === 'pong') return;
      if (msg.type === 'update' || msg.type === 'init') {
        removeSimulationBanner();
        updateDashboard(msg.data);
      } else if (msg.type === 'simulation') {
        showSimulationBanner();
        updateDashboard(msg.data);
      }
    } catch (err) {
      console.warn('[WS] Parse error:', err);
    }
  };

  ws.onerror = () => {
    dot.className = 'ws-dot error';
    status.textContent = 'Error';
  };

  ws.onclose = () => {
    dot.className = 'ws-dot';
    status.textContent = 'Terputus';
    // Reconnect dengan exponential backoff (max 30 detik)
    const delay = Math.min(1000 * 2 ** wsRetry++, 30000);
    console.warn(`[WS] Closed. Retry in ${delay}ms...`);
    setTimeout(connectWS, delay);
  };
}

// ── Update Dashboard ──────────────────────────────────────────────────────────
function updateDashboard(data) {
  if (!data) return;

  const pred    = data.prediction    || data;
  const arrival = data.arrival       || {};
  const weather = data.weather       || {};

  const status = pred.status  || data.status    || 'NORMAL';
  const tmaP   = pred.tma_prediksi ?? data.tma_prediksi;
  const conf   = pred.confidence   ?? data.confidence;
  const arrH   = arrival.arrival_hours ?? data.arrival_hours;
  const tmaJ   = data.tma_jasinga   ?? data.current_data?.tma_jas;
  const tmaC   = data.tma_cikande   ?? data.current_data?.tma_cik;
  const debitJ = data.debit_jasinga ?? data.current_data?.debit_jas;
  const debitC = data.debit_cikande ?? data.current_data?.debit_cik;
  const meta   = getMeta(status);

  // ── Status Card ─────────────────────────────────────────────────────────────
  const card = $('statusCard');
  if (card) card.className = `card status-card ${status}`;
  setTxt('statusEmoji', meta.emoji);
  setTxt('statusLabel', meta.label);
  setTxt('tmaPred', tmaP != null ? fmt(tmaP) : '—');
  setTxt('confidence', fmtPct(conf));

  // Model tags: Primary = LR+RF, Fallback = beda warna
  const regModel = pred.reg_model_used || data.reg_model_used || '—';
  const clfModel = pred.clf_model_used || data.clf_model_used || '—';
  const tagReg = $('tagReg');
  const tagClf = $('tagClf');
  if (tagReg) {
    const modelLower = regModel.toLowerCase();
    const isFallback = modelLower.includes('fallback') || modelLower.includes('emergency') || modelLower.includes('cadangan');
    tagReg.textContent = `📐 ${regModel}`;
    tagReg.className   = `model-tag${isFallback ? ' fallback' : ''}`;
  }
  if (tagClf) {
    const modelLower = clfModel.toLowerCase();
    const isFallback = modelLower.includes('fallback') || modelLower.includes('threshold') || modelLower.includes('emergency') || modelLower.includes('resort');
    tagClf.textContent = `🎯 ${clfModel}`;
    tagClf.className   = `model-tag${isFallback ? ' fallback' : ''}`;
  }

  // Threshold bar marker
  const marker = $('thMarker');
  if (marker && tmaP != null) marker.style.left = `${tmaToBarPct(tmaP)}%`;

  // ── Arrival Time ─────────────────────────────────────────────────────────────
  setTxt('arrivalHours', arrH != null ? fmt(arrH, 1) : '—');
  setTxt('arrivalText',  arrival.arrival_text || data.arrival_text || '—');
  if (data.arrival && Object.keys(data.arrival).length > 0) {
    const h1 = arrival.arrival_hours_jas_cik;
    const h2 = arrival.arrival_hours_cik_pas;
    const c1 = arrival.celerity_jas_kmh;
    const c2 = arrival.celerity_cik_kmh;
    if (h1 != null) setTxt('arrJasCik', `${fmt(h1,1)} jam  (${fmt(c1,1)} km/h)`);
    if (h2 != null) setTxt('arrCikPas', `${fmt(h2,1)} jam  (${fmt(c2,1)} km/h)`);
  }

  // ── Stasiun TMA ──────────────────────────────────────────────────────────────
  if (tmaJ != null) {
    setTxt('tmaJasinga',   `${fmt(tmaJ)} m`);
    setTxt('debitJasinga', fmt(debitJ, 3));
    const sJas = classifyTmaJasinga(tmaJ);
    const elSJ = $('statusJasinga');
    if (elSJ) { elSJ.textContent = sJas; elSJ.className = `station-status ${sJas}`; }
    const staleJ = $('staleJasinga');
    if (staleJ) staleJ.textContent = data.data_stale ? '⚠ Data mungkin tidak terkini' : '';
  }
  if (tmaC != null) {
    setTxt('tmaCikande',   `${fmt(tmaC)} m`);
    setTxt('debitCikande', fmt(debitC, 3));
    const sCik = classifyTmaCikande(tmaC);
    const elSC = $('statusCikande');
    if (elSC) { elSC.textContent = sCik; elSC.className = `station-status ${sCik}`; }
  }

  // ── Weather ──────────────────────────────────────────────────────────────────
  if (data.weather && Object.keys(data.weather).length > 0) {
    updateWeather('wxJas', data.weather.jasinga   || {});
    updateWeather('wxCik', data.weather.cikande   || {});
    updateWeather('wxPas', data.weather.pasirampo || {});
  }

  // ── Last update ──────────────────────────────────────────────────────────────
  const dt = data.ran_at || data.sirini_datetime || new Date().toISOString();
  setTxt('lastUpdate', `Diperbarui: ${String(dt).substring(11,16)} WIB`);

  flashUpdate('statusCard');
}

function updateWeather(prefix, wx) {
  setTxt(prefix + 'Temp', wx.temperature != null ? `${wx.temperature}°C` : '—°C');
  setTxt(prefix + 'Desc', wx.weather_desc || '—');
  setTxt(prefix + 'Rain', wx.rainfall     != null ? fmt(wx.rainfall, 1) : '—');
}

// Threshold Cikande (meter)
function classifyTmaCikande(tma) {
  if (tma >= 7.0)                 return 'AWAS';
  if (tma >= 6.0 && tma < 7.0)   return 'WASPADA';
  if (tma >= 5.0 && tma < 6.0)   return 'SIAGA';
  return 'NORMAL';
}
// Threshold Jasinga (meter)
function classifyTmaJasinga(tma) {
  if (tma >= 6.0)                 return 'AWAS';
  if (tma >= 4.0 && tma < 6.0)   return 'WASPADA';
  if (tma >= 2.0 && tma < 4.0)   return 'SIAGA';
  return 'NORMAL';
}

// ── Charts ─────────────────────────────────────────────────────────────────────
const CHART_DEFAULTS = {
  responsive: true,
  maintainAspectRatio: false,
  animation: { duration: 600, easing: 'easeInOutQuart' },
  plugins: {
    legend: { display: false },
    tooltip: {
      backgroundColor: '#111827',
      borderColor: 'rgba(255,255,255,0.1)',
      borderWidth: 1,
      titleColor: '#f1f5f9',
      bodyColor: '#94a3b8',
      padding: 10,
    },
  },
  scales: {
    x: {
      grid: { color: 'rgba(255,255,255,0.04)' },
      ticks: { color: '#475569', maxRotation: 0, maxTicksLimit: 8 },
    },
    y: {
      grid: { color: 'rgba(255,255,255,0.04)' },
      ticks: { color: '#475569' },
    },
  },
};

function initCharts() {
  // ── TMA Line Chart ──────────────────────────────────────────────────────────
  const ctxTMA = $('chartTMA').getContext('2d');
  charts.tma = new Chart(ctxTMA, {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        {
          label: 'TMA Jasinga', data: [],
          borderColor: '#38bdf8', backgroundColor: 'rgba(56,189,248,0.08)',
          borderWidth: 2, pointRadius: 2, tension: 0.4, fill: true,
        },
        {
          label: 'TMA Cikande', data: [],
          borderColor: '#a78bfa', backgroundColor: 'rgba(167,139,250,0.08)',
          borderWidth: 2, pointRadius: 2, tension: 0.4, fill: true,
        },
        {
          label: 'Prediksi Pasirampo', data: [],
          borderColor: '#f97316', backgroundColor: 'rgba(249,115,22,0.08)',
          borderWidth: 2, pointRadius: 3, tension: 0.4, fill: false,
          borderDash: [6, 3],
        },
      ],
    },
    options: {
      ...CHART_DEFAULTS,
      plugins: {
        ...CHART_DEFAULTS.plugins,
        legend: { display: true, labels: { color: '#94a3b8', boxWidth: 12, padding: 16 } },
      },
      scales: {
        ...CHART_DEFAULTS.scales,
        y: {
          ...CHART_DEFAULTS.scales.y,
          title: { display: true, text: 'TMA (meter)', color: '#475569', font: { size: 11 } },
        },
      },
    },
  });

  // ── Status Doughnut ─────────────────────────────────────────────────────────
  const ctxStatus = $('chartStatus').getContext('2d');
  charts.status = new Chart(ctxStatus, {
    type: 'doughnut',
    data: {
      labels: ['Normal', 'Siaga', 'Waspada', 'Awas'],
      datasets: [{
        data: [0, 0, 0, 0],
        backgroundColor: ['#22c55e', '#facc15', '#ef4444', '#a855f7'],
        borderWidth: 0,
        hoverOffset: 6,
      }],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true, position: 'right',
          labels: { color: '#94a3b8', boxWidth: 12, padding: 12, font: { size: 11 } },
        },
        tooltip: CHART_DEFAULTS.plugins.tooltip,
      },
      cutout: '65%',
    },
  });

  // ── Arrival Time Bar ─────────────────────────────────────────────────────────
  const ctxArr = $('chartArrival').getContext('2d');
  charts.arrival = new Chart(ctxArr, {
    type: 'bar',
    data: {
      labels: [],
      datasets: [{
        label: 'Arrival Time (jam)',
        data: [],
        backgroundColor: 'rgba(34,211,238,0.5)',
        borderColor: '#22d3ee',
        borderWidth: 1,
        borderRadius: 4,
      }],
    },
    options: {
      ...CHART_DEFAULTS,
      scales: {
        ...CHART_DEFAULTS.scales,
        y: {
          ...CHART_DEFAULTS.scales.y,
          min: 0, max: 14,
          title: { display: true, text: 'Jam', color: '#475569', font: { size: 11 } },
        },
      },
    },
  });
}

function updateCharts(historyData) {
  if (!historyData) return;
  const { timestamps, tma_jasinga, tma_cikande, tma_prediksi, status, arrival_hours } = historyData;

  // TMA chart
  if (charts.tma) {
    charts.tma.data.labels              = timestamps || [];
    charts.tma.data.datasets[0].data   = tma_jasinga  || [];
    charts.tma.data.datasets[1].data   = tma_cikande  || [];
    charts.tma.data.datasets[2].data   = tma_prediksi || [];
    charts.tma.update('active');
  }

  // Status distribution
  if (charts.status && status) {
    const counts = { NORMAL: 0, SIAGA: 0, WASPADA: 0, AWAS: 0 };
    status.forEach(s => { if (s in counts) counts[s]++; });
    charts.status.data.datasets[0].data = Object.values(counts);
    charts.status.update('active');
  }

  // Arrival time bar
  if (charts.arrival && arrival_hours) {
    const last20 = timestamps?.slice(-20) || [];
    const arr20  = arrival_hours.slice(-20);
    charts.arrival.data.labels             = last20;
    charts.arrival.data.datasets[0].data   = arr20;
    charts.arrival.update('active');
  }
}

// ── Log Table ─────────────────────────────────────────────────────────────────
function updateLogTable(records) {
  const tbody = $('logBody');
  if (!tbody || !records?.length) return;

  const rows = records.slice(-10).reverse().map(r => {
    const meta = getMeta(r.status);
    return `<tr>
      <td>${(r.sirini_datetime || r.created_at || '—').substring(0,16)}</td>
      <td>${fmt(r.tma_jasinga)}</td>
      <td>${fmt(r.tma_cikande)}</td>
      <td>${fmt(r.tma_prediksi)}</td>
      <td><span class="badge-status badge-${r.status}">${meta.emoji} ${meta.label}</span></td>
      <td>${fmtPct(r.confidence)}</td>
      <td>${r.arrival_hours != null ? fmt(r.arrival_hours,1)+' jam' : '—'}</td>
    </tr>`;
  }).join('');

  tbody.innerHTML = rows || '<tr><td colspan="7" class="log-empty">Belum ada data</td></tr>';
}

// ── Stats Panel ───────────────────────────────────────────────────────────────
async function loadStats() {
  try {
    const res  = await fetch(`${API_BASE}/api/stats`);
    const json = await res.json();
    if (!json.success) return;
    const d = json.data;
    setTxt('statTotal',   d.total         || '0');
    setTxt('statMaxCik',  d.max_tma_jas   ? fmt(d.max_tma_jas) + ' m' : '—');
    setTxt('statWaspada', d.n_waspada     || '0');
    setTxt('statAwas',    d.n_awas        || '0');
  } catch (e) {
    console.warn('[API] Stats error:', e);
  }
}

// ── Trigger Pipeline ──────────────────────────────────────────────────────────
async function triggerPipeline() {
  const btn = $('btnTrigger');
  if (btn) { btn.textContent = '⏳ Memproses...'; btn.classList.add('loading'); btn.disabled = true; }
  try {
    const res  = await fetch(`${API_BASE}/api/trigger`, { method: 'POST' });
    const json = await res.json();
    console.log('[TRIGGER]', json.message);
  } catch (e) {
    console.error('[TRIGGER] Error:', e);
  } finally {
    setTimeout(() => {
      if (btn) { btn.textContent = '▶ Perbarui Sekarang'; btn.classList.remove('loading'); btn.disabled = false; }
    }, 3000);
  }
}

// ── Load Latest Data via REST ─────────────────────────────────────────────────
async function loadLatest() {
  try {
    const res  = await fetch(`${API_BASE}/api/latest`);
    const json = await res.json();
    if (json.success) updateDashboard(json.data);
  } catch (e) {
    console.warn('[API] Latest error:', e);
  }
}

async function loadHistory() {
  try {
    const res  = await fetch(`${API_BASE}/api/history?n=96`);
    const json = await res.json();
    if (json.success) {
      updateCharts(json.data);
      updateLogTable(json.records || []);
    }
  } catch (e) {
    console.warn('[API] History error:', e);
  }
}

// ── Init ──────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  initCharts();
  connectWS();

  // Load initial data via REST (sebagai fallback / pengisian awal sebelum WS)
  await loadLatest();
  await loadHistory();
  await loadStats();

  // Refresh history + stats setiap 5 menit
  setInterval(loadHistory, 5 * 60 * 1000);
  setInterval(loadStats,   5 * 60 * 1000);
  // Refresh latest setiap 15 menit (cadangan jika WS terputus)
  setInterval(loadLatest, 15 * 60 * 1000);
});

// ── Simulation Banner Helpers ──────────────────────────────────────────────────
function showSimulationBanner() {
  let banner = document.getElementById('simBanner');
  if (!banner) {
    banner = document.createElement('div');
    banner.id = 'simBanner';
    banner.style.cssText = `
      background: linear-gradient(135deg, #f97316, #ea580c);
      color: #ffffff;
      text-align: center;
      padding: 10px 20px;
      font-weight: 700;
      font-size: 14px;
      letter-spacing: 0.5px;
      box-shadow: 0 4px 6px -1px rgba(0,0,0,0.1), 0 2px 4px -1px rgba(0,0,0,0.06);
      position: sticky;
      top: 0;
      z-index: 1000;
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 12px;
      flex-wrap: wrap;
    `;
    banner.innerHTML = `
      <span>⚠️ <b>MODE SIMULASI AKTIF:</b> Menampilkan data dummy pengujian. Data asli di database tidak terpengaruh.</span>
      <button onclick="location.reload()" style="
        background: rgba(255,255,255,0.2);
        border: 1px solid rgba(255,255,255,0.4);
        color: white;
        padding: 4px 10px;
        border-radius: 4px;
        font-size: 12px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.2s;
      " onmouseover="this.style.background='rgba(255,255,255,0.3)'" onmouseout="this.style.background='rgba(255,255,255,0.2)'">
        Muat Ulang Data Nyata 🔄
      </button>
    `;
    document.body.insertBefore(banner, document.body.firstChild);
  }
}

function removeSimulationBanner() {
  const banner = document.getElementById('simBanner');
  if (banner) {
    banner.remove();
  }
}
