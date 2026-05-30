/**
 * Tally AI Automation Suite — Frontend Controller v3.0
 * Modules: Auth, Navigation, Dashboard (Charts), OCR, Chat, Import, Export, Bulk, Sync, Settings, Logs
 */

const API = 'http://localhost:8000';

// ══════════════════════════════════════════
// STATE
// ══════════════════════════════════════════
const state = {
  token: localStorage.getItem('tally_jwt') || null,
  user: JSON.parse(localStorage.getItem('tally_user') || 'null'),
  currentPanel: 'dashboardPanel',
  exportDownloadUrl: null,
  ocrResult: null,
  chatXmlPending: null,
  salesChartInst: null,
  customerChartInst: null,
  bulkJobId: null,
  bulkPollTimer: null,
  importFile: null,
  ocrFile: null,
  bulkFile: null,
  exportFile: null,
  pendingAction: null,
};

// ══════════════════════════════════════════
// UTILS
// ══════════════════════════════════════════
const $ = id => document.getElementById(id);
const fmt = (n) => '₹' + (Number(n) || 0).toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 0 });
const fmtKB = (bytes) => bytes < 1024 * 1024 ? (bytes / 1024).toFixed(1) + ' KB' : (bytes / 1048576).toFixed(2) + ' MB';

function apiCall(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (state.token && !opts.noAuth) headers['Authorization'] = 'Bearer ' + state.token;
  if (opts.json) {
    headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(opts.json);
    delete opts.json;
  }
  return fetch(API + path, { ...opts, headers });
}

function classSet(el, classes) {
  if (!el) return;
  Object.entries(classes).forEach(([cls, add]) => el.classList[add ? 'add' : 'remove'](cls));
}

function showToast(msg, type = 'info', duration = 3500) {
  let existing = document.querySelector('.toast-notify');
  if (existing) existing.remove();
  const toast = document.createElement('div');
  toast.className = 'toast-notify';
  const colors = { info: '#6366f1', success: '#10b981', error: '#ef4444', warn: '#f59e0b' };
  toast.style.cssText = `
    position:fixed;bottom:24px;right:24px;z-index:9999;
    padding:12px 20px;border-radius:10px;font-size:13px;font-weight:500;
    background:hsl(228,22%,12%);color:#e2e8f0;
    border:1px solid ${colors[type]||colors.info}44;
    box-shadow:0 8px 24px rgba(0,0,0,0.5);
    animation:msg-appear 0.2s ease;max-width:340px;line-height:1.5;
  `;
  toast.textContent = msg;
  document.body.appendChild(toast);
  setTimeout(() => toast.remove(), duration);
}

// ══════════════════════════════════════════
// AUTH
// ══════════════════════════════════════════
function initAuth() {
  if (state.token && state.user) {
    showApp();
  } else {
    $('authModal').style.display = 'flex';
  }

  $('loginBtn').addEventListener('click', handleLogin);
  $('loginPassword').addEventListener('keydown', e => { if (e.key === 'Enter') handleLogin(); });
  $('loginUsername').addEventListener('keydown', e => { if (e.key === 'Enter') $('loginPassword').focus(); });
  $('userWidget').addEventListener('click', handleLogout);
  $('settingsLogoutBtn').addEventListener('click', handleLogout);
}

async function handleLogin() {
  const username = $('loginUsername').value.trim();
  const password = $('loginPassword').value;
  if (!username || !password) { showAuthError('Please enter username and password.'); return; }

  $('loginBtn').textContent = 'Signing in...';
  $('loginBtn').disabled = true;

  try {
    const res = await apiCall('/auth/login', {
      method: 'POST',
      json: { username, password },
      noAuth: true
    });
    const data = await res.json();
    if (!res.ok) { showAuthError(data.detail || 'Invalid credentials.'); return; }

    state.token = data.access_token;
    state.user = { username: data.username, full_name: data.full_name, role: data.role };
    localStorage.setItem('tally_jwt', state.token);
    localStorage.setItem('tally_user', JSON.stringify(state.user));
    $('authModal').style.display = 'none';
    showApp();
  } catch (e) {
    showAuthError('Cannot connect to backend server. Make sure it is running on port 8000.');
  } finally {
    $('loginBtn').textContent = 'Sign In';
    $('loginBtn').disabled = false;
  }
}

function showAuthError(msg) {
  const el = $('authError');
  el.textContent = msg;
  el.style.display = 'block';
}

function handleLogout() {
  state.token = null; state.user = null;
  localStorage.removeItem('tally_jwt'); localStorage.removeItem('tally_user');
  location.reload();
}

function showApp() {
  $('authModal').style.display = 'none';
  $('appShell').style.display = 'flex';
  updateUserWidget();
  initAll();
}

function updateUserWidget() {
  if (!state.user) return;
  $('userAvatarInitial').textContent = (state.user.full_name || state.user.username)[0].toUpperCase();
  $('userDisplayName').textContent = state.user.full_name || state.user.username;
  $('userDisplayRole').textContent = state.user.role;
  $('settingsCurrentUser').textContent = `${state.user.full_name} (${state.user.role})`;

  // Apply role restrictions
  if (state.user.role === 'viewer') {
    ['nav-import', 'nav-ocr', 'nav-bulk', 'importBtn', 'ocrPushTallyBtn', 'bulkSubmitBtn', 'chatSendBtn'].forEach(id => {
      const el = $(id);
      if (el) { el.disabled = true; el.title = 'Viewer role cannot perform actions.'; }
    });
  }
}

// ══════════════════════════════════════════
// NAVIGATION
// ══════════════════════════════════════════
const PAGE_META = {
  dashboardPanel: { title: 'Analytics Dashboard', sub: 'Live data overview for current financial year' },
  chatPanel:      { title: 'AI Chat Assistant', sub: 'Natural language to Tally actions — just type a command' },
  ocrPanel:       { title: 'OCR Invoice Scanner', sub: 'Upload PDF or image — AI extracts all invoice data automatically' },
  importPanel:    { title: 'Smart Import Engine', sub: 'Self-healing import pipeline with auto field mapping' },
  exportPanel:    { title: 'Export Hub', sub: 'Compile any Tally data into Excel or ZIP archives' },
  bulkPanel:      { title: 'Bulk Migration Tool', sub: 'Background processing for large datasets' },
  logsPanel:      { title: 'Logs & History', sub: 'All past export and import activities' },
  settingsPanel:  { title: 'Settings', sub: 'Configure Tally connection, sync, AI, and access control' },
};

function initNavigation() {
  document.querySelectorAll('.nav-item[data-panel]').forEach(item => {
    item.addEventListener('click', e => {
      e.preventDefault();
      navigateTo(item.dataset.panel, item);
    });
  });
}

function navigateTo(panelId, navItem) {
  // Hide all panels
  document.querySelectorAll('.page-panel').forEach(p => {
    p.classList.remove('active');
    p.classList.add('hidden');
  });
  // Show target
  const target = $(panelId);
  if (target) { target.classList.remove('hidden'); target.classList.add('active'); }

  // Update nav
  document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
  if (navItem) navItem.classList.add('active');
  else {
    const ni = document.querySelector(`[data-panel="${panelId}"]`);
    if (ni) ni.classList.add('active');
  }

  // Update header
  const meta = PAGE_META[panelId] || {};
  $('pageTitle').textContent = meta.title || panelId;
  $('pageSubtitle').textContent = meta.sub || '';

  state.currentPanel = panelId;

  // Panel-specific on-enter actions
  if (panelId === 'dashboardPanel') loadDashboard();
  if (panelId === 'logsPanel') loadLogs();
  if (panelId === 'settingsPanel') loadSettings();
}

// ══════════════════════════════════════════
// TALLY STATUS
// ══════════════════════════════════════════
async function checkTallyStatus() {
  const badge = $('tallyBadge');
  const txt = $('tallyBadgeText');
  try {
    const res = await apiCall('/health');
    const data = await res.json();
    classSet(badge, { checking: false, connected: data.tally_connection, offline: !data.tally_connection });
    txt.textContent = data.tally_connection ? 'Tally Connected' : 'Simulation Mode';
  } catch {
    classSet(badge, { checking: false, connected: false, offline: true });
    txt.textContent = 'Backend Offline';
  }
}

// ══════════════════════════════════════════
// SYNC
// ══════════════════════════════════════════
function initSync() {
  const chip = $('syncChip');
  chip.addEventListener('click', triggerManualSync);
  chip.addEventListener('keydown', e => { if (e.key === 'Enter') triggerManualSync(); });
  updateSyncStatus();
}

async function updateSyncStatus() {
  try {
    const res = await apiCall('/sync/status');
    const data = await res.json();
    const icon = $('syncIcon');
    const txt = $('syncText');
    if (data.status === 'syncing') {
      classSet($('syncChip'), { syncing: true });
      txt.textContent = 'Syncing...';
    } else {
      classSet($('syncChip'), { syncing: false });
      if (data.last_sync) {
        const dt = new Date(data.last_sync);
        txt.textContent = `Synced ${dt.toLocaleTimeString()}`;
      } else {
        txt.textContent = 'Sync';
      }
    }
  } catch { /* ignore */ }
}

async function triggerManualSync() {
  classSet($('syncChip'), { syncing: true });
  $('syncText').textContent = 'Syncing...';
  try {
    await apiCall('/sync/trigger', { method: 'POST' });
    showToast('Manual sync triggered!', 'info');
    setTimeout(updateSyncStatus, 3000);
  } catch { showToast('Sync trigger failed.', 'error'); }
}

// ══════════════════════════════════════════
// DASHBOARD (Charts + KPIs)
// ══════════════════════════════════════════
async function loadDashboard() {
  // Show skeleton state
  ['kpiSales','kpiPurchases','kpiProfit','kpiGST'].forEach(id => {
    const el = $(id);
    if (el) el.textContent = '...';
  });

  try {
    const res = await apiCall('/analytics/dashboard?startDate=20260401&endDate=20260531');
    const d = await res.json();

    // KPI cards
    $('kpiSales').textContent = fmt(d.kpis.total_sales);
    $('kpiPurchases').textContent = fmt(d.kpis.total_purchases);
    $('kpiProfit').textContent = fmt(d.kpis.net_profit);
    $('kpiGST').textContent = fmt(d.kpis.gst_liability);
    $('kpiProfitMargin').textContent = `Margin: ${d.kpis.profit_margin}%`;

    // GST Summary
    $('gstTaxable').textContent = fmt(d.gst_summary.taxable_amount);
    $('gstCGST').textContent = fmt(d.gst_summary.cgst);
    $('gstSGST').textContent = fmt(d.gst_summary.sgst);
    $('gstIGST').textContent = fmt(d.gst_summary.igst);

    // Sales Chart
    renderSalesChart(d.sales_trend, d.purchase_trend);

    // Customer Chart
    renderCustomerChart(d.top_customers);

  } catch (e) {
    console.error('Dashboard load error:', e);
    showToast('Dashboard data unavailable — backend might be offline.', 'warn');
  }
}

function renderSalesChart(sales, purchases) {
  const ctx = $('salesChart').getContext('2d');

  // Merge labels
  const allLabels = [...new Set([...(sales.labels || []), ...(purchases.labels || [])])];

  const salesMap = {};
  (sales.labels || []).forEach((l, i) => salesMap[l] = sales.values[i]);
  const purchMap = {};
  (purchases.labels || []).forEach((l, i) => purchMap[l] = purchases.values[i]);

  const salesVals = allLabels.map(l => salesMap[l] || 0);
  const purchVals = allLabels.map(l => purchMap[l] || 0);

  if (state.salesChartInst) state.salesChartInst.destroy();

  state.salesChartInst = new Chart(ctx, {
    type: 'line',
    data: {
      labels: allLabels.length ? allLabels : ['Apr', 'May', 'Jun', 'Jul', 'Aug'],
      datasets: [
        {
          label: 'Sales',
          data: salesVals.length ? salesVals : [118000, 236000, 0, 0, 0],
          borderColor: 'hsl(258,90%,66%)',
          backgroundColor: 'hsla(258,90%,66%,0.12)',
          fill: true,
          tension: 0.45,
          pointBackgroundColor: 'hsl(258,90%,66%)',
          pointRadius: 4,
          borderWidth: 2,
        },
        {
          label: 'Purchases',
          data: purchVals.length ? purchVals : [44800, 0, 0, 0, 0],
          borderColor: 'hsl(180,80%,55%)',
          backgroundColor: 'hsla(180,80%,55%,0.08)',
          fill: true,
          tension: 0.45,
          pointBackgroundColor: 'hsl(180,80%,55%)',
          pointRadius: 4,
          borderWidth: 2,
        }
      ]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: 'hsl(220,15%,65%)', font: { size: 11, family: 'Inter' } } },
        tooltip: {
          backgroundColor: 'hsl(228,22%,12%)',
          borderColor: 'hsl(230,30%,30%)',
          borderWidth: 1,
          titleColor: 'hsl(220,20%,95%)',
          bodyColor: 'hsl(220,15%,65%)',
          callbacks: { label: ctx => ' ' + fmt(ctx.raw) }
        }
      },
      scales: {
        x: { grid: { color: 'hsla(230,30%,30%,0.2)' }, ticks: { color: 'hsl(220,15%,55%)', font: { size: 10 } } },
        y: { grid: { color: 'hsla(230,30%,30%,0.2)' }, ticks: { color: 'hsl(220,15%,55%)', font: { size: 10 }, callback: v => '₹' + (v / 1000).toFixed(0) + 'K' } }
      }
    }
  });
}

function renderCustomerChart(customers) {
  const ctx = $('customerChart').getContext('2d');
  if (state.customerChartInst) state.customerChartInst.destroy();

  const labels = customers.length ? customers.map(c => c.name.substring(0, 16)) : ['Acme Corp', 'Dynasty Supplies', 'Others'];
  const values = customers.length ? customers.map(c => c.amount) : [118000, 44800, 20000];
  const colors = ['hsl(258,90%,66%)', 'hsl(180,80%,55%)', 'hsl(38,90%,60%)', 'hsl(355,80%,63%)', 'hsl(210,90%,60%)'];

  state.customerChartInst = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels,
      datasets: [{
        data: values,
        backgroundColor: colors.map(c => c.replace(')', ',0.8)').replace('hsl', 'hsla')),
        borderColor: colors,
        borderWidth: 2,
        hoverOffset: 8
      }]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      cutout: '65%',
      plugins: {
        legend: { position: 'bottom', labels: { color: 'hsl(220,15%,65%)', font: { size: 10 }, padding: 12, boxWidth: 10 } },
        tooltip: {
          backgroundColor: 'hsl(228,22%,12%)',
          borderColor: 'hsl(230,30%,30%)',
          borderWidth: 1,
          titleColor: 'hsl(220,20%,95%)',
          bodyColor: 'hsl(220,15%,65%)',
          callbacks: { label: ctx => ' ' + fmt(ctx.raw) }
        }
      }
    }
  });
}

// ══════════════════════════════════════════
// OCR SCANNER
// ══════════════════════════════════════════
function initOCR() {
  const dropZone = $('ocrDropZone');
  const fileInput = $('ocrFileInput');

  fileInput.addEventListener('change', e => { if (e.target.files[0]) handleOCRFile(e.target.files[0]); });
  dropZone.addEventListener('dragover', e => { e.preventDefault(); classSet(dropZone, { 'drag-over': true }); });
  dropZone.addEventListener('dragleave', () => classSet(dropZone, { 'drag-over': false }));
  dropZone.addEventListener('drop', e => {
    e.preventDefault();
    classSet(dropZone, { 'drag-over': false });
    if (e.dataTransfer.files[0]) handleOCRFile(e.dataTransfer.files[0]);
  });

  $('ocrPushTallyBtn').addEventListener('click', pushOCRToTally);
  $('ocrResetBtn').addEventListener('click', resetOCR);
}

async function handleOCRFile(file) {
  state.ocrFile = file;
  $('ocrDropZone').classList.add('hidden');
  $('ocrScanContainer').classList.remove('hidden');
  $('ocrScanLine').classList.add('active');
  $('ocrResultCard').classList.add('hidden');

  const formData = new FormData();
  formData.append('file', file);

  try {
    const res = await apiCall('/ocr/scan', { method: 'POST', body: formData });
    const data = await res.json();

    $('ocrScanContainer').classList.add('hidden');
    $('ocrScanLine').classList.remove('active');

    if (data.status === 'success' && data.data) {
      state.ocrResult = data.data;
      renderOCRResult(data.data);
      $('ocrResultCard').classList.remove('hidden');
    } else {
      showToast('OCR extraction failed: ' + (data.message || 'Unknown error'), 'error');
      resetOCR();
    }
  } catch (e) {
    $('ocrScanContainer').classList.add('hidden');
    showToast('OCR request failed. Backend may be offline.', 'error');
    resetOCR();
  }
}

function renderOCRResult(data) {
  const fields = [
    { label: 'Party Name', key: 'party_name' },
    { label: 'Invoice Number', key: 'invoice_number' },
    { label: 'Invoice Date', key: 'invoice_date_raw' },
    { label: 'Total Amount', key: 'total_amount', money: true },
    { label: 'Taxable Amount', key: 'taxable_amount', money: true },
    { label: 'CGST', key: 'cgst_amount', money: true },
    { label: 'SGST', key: 'sgst_amount', money: true },
    { label: 'IGST', key: 'igst_amount', money: true },
    { label: 'GSTIN', key: 'gstin' },
    { label: 'OCR Engine', key: 'ocr_engine' },
  ];

  $('ocrResultGrid').innerHTML = fields.map(f => `
    <div class="ocr-field">
      <div class="ocr-field-label">${f.label}</div>
      <div class="ocr-field-value">${f.money ? fmt(data[f.key]) : (data[f.key] || '—')}</div>
    </div>
  `).join('');
}

async function pushOCRToTally() {
  if (!state.ocrResult) return;
  const d = state.ocrResult;
  const btn = $('ocrPushTallyBtn');
  btn.disabled = true; btn.textContent = 'Pushing...';

  // Build a voucher CSV-like blob and push via smart-import
  const csvContent = `date,voucher_type,party,amount,narration\n${d.invoice_date || ''},Sales,${d.party_name || 'Suspense Ledger'},${d.total_amount || 0},OCR Invoice ${d.invoice_number || ''}`;
  const blob = new Blob([csvContent], { type: 'text/csv' });
  const file = new File([blob], 'ocr_invoice.csv');
  const formData = new FormData();
  formData.append('file', file);
  formData.append('isDryRun', 'false');

  try {
    const res = await apiCall('/smart-import', { method: 'POST', body: formData });
    const data = await res.json();
    const resultEl = $('ocrPushResult');
    resultEl.classList.remove('hidden');
    if (data.status !== 'failed') {
      resultEl.innerHTML = `<span class="status-pill success">✓ Pushed to Tally — ${data.success_count || 0} voucher(s) created</span>`;
      showToast('Invoice pushed to Tally successfully!', 'success');
    } else {
      resultEl.innerHTML = `<span class="status-pill error">✗ Push failed — check logs</span>`;
    }
  } catch { showToast('Push to Tally failed.', 'error'); }
  finally { btn.disabled = false; btn.textContent = 'Push to Tally'; }
}

function resetOCR() {
  state.ocrResult = null;
  state.ocrFile = null;
  $('ocrDropZone').classList.remove('hidden');
  $('ocrScanContainer').classList.add('hidden');
  $('ocrResultCard').classList.add('hidden');
  $('ocrPushResult').classList.add('hidden');
  $('ocrFileInput').value = '';
}

// ══════════════════════════════════════════
// SMART CFO CHAT ENGINE
// ══════════════════════════════════════════

// --- Chart Manager: prevent memory leaks ---
const ChartManager = {
  _instances: {},
  register(id, instance) {
    if (this._instances[id]) { try { this._instances[id].destroy(); } catch(e){} }
    this._instances[id] = instance;
  },
  destroyAll() {
    Object.values(this._instances).forEach(c => { try { c.destroy(); } catch(e){} });
    this._instances = {};
  }
};

// --- Conversation History (last 5 turns) ---
const ChatHistory = {
  _turns: [],
  push(role, content) {
    this._turns.push({ role, content: content.substring(0, 200) });
    if (this._turns.length > 10) this._turns.shift();
  },
  get() { return this._turns.slice(-10); },
  clear() { this._turns = []; }
};

// --- CFO state ---
state.chatXmlPending = null;
state.chatVoucherData = null;

// --- Update page meta for chat ---
const PAGE_META_CHAT = {
  chatPanel: { title: 'Smart Tally CFO', sub: 'AI-Powered Business Brain — ask anything about your finances' }
};
Object.assign(PAGE_META, PAGE_META_CHAT);

// ─── INIT CHAT ───────────────────────────
function initChat() {
  // Send button
  $('chatSendBtn').addEventListener('click', sendSmartChat);
  $('chatInput').addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendSmartChat(); }
  });
  $('chatInput').addEventListener('input', function() {
    this.style.height = 'auto';
    this.style.height = Math.min(this.scrollHeight, 120) + 'px';
  });

  // Suggestion chips
  document.querySelectorAll('.chat-suggestion').forEach(btn => {
    btn.addEventListener('click', () => {
      $('chatInput').value = btn.dataset.msg;
      sendSmartChat();
    });
  });

  // Clear conversation
  $('cfoClearBtn')?.addEventListener('click', () => {
    ChatHistory.clear();
    ChartManager.destroyAll();
    $('chatMessages').innerHTML = '';
    injectWelcomeMessage();
    showToast('Conversation cleared.', 'info', 2000);
  });

  // Voucher modal confirm
  $('voucherConfirmBtn')?.addEventListener('click', executeChatAction);

  // Inject welcome message
  injectWelcomeMessage();

  // Morning briefing: auto-trigger on first open each calendar day
  const today = new Date().toDateString();
  const lastBriefing = localStorage.getItem('smart_tally_briefing_date');
  if (lastBriefing !== today) {
    localStorage.setItem('smart_tally_briefing_date', today);
    setTimeout(() => triggerMorningBriefing(), 1200);
  }
}

function injectWelcomeMessage() {
  const container = $('chatMessages');
  const div = document.createElement('div');
  div.className = 'chat-msg ai';
  div.innerHTML = `
    <div class="chat-avatar">🤖</div>
    <div class="chat-bubble">
      <div class="chat-section-header">👋 Good ${getTimeOfDay()}, I'm your <strong>Smart Tally CFO</strong></div>
      <p style="margin:10px 0 6px">I can instantly analyze your Tally data and answer:</p>
      <div class="chat-capability-grid">
        <div class="chat-cap-item">📊 <strong>Business Status</strong><br><small>Revenue, profit, expenses</small></div>
        <div class="chat-cap-item">🔮 <strong>AI Predictions</strong><br><small>Next month forecast</small></div>
        <div class="chat-cap-item">📋 <strong>GST & Reports</strong><br><small>CGST, SGST, IGST breakdown</small></div>
        <div class="chat-cap-item">📅 <strong>Comparisons</strong><br><small>MoM & YoY analysis</small></div>
        <div class="chat-cap-item">💸 <strong>Expense Alerts</strong><br><small>Cost increase detection</small></div>
        <div class="chat-cap-item">🧾 <strong>Voucher Actions</strong><br><small>Create & push to Tally</small></div>
      </div>
      <p style="margin:10px 0 0;font-size:12px;color:var(--txt-muted)">Try: <em>"What is my business status?"</em> or click a chip above</p>
    </div>
  `;
  container.appendChild(div);
}

function getTimeOfDay() {
  const h = new Date().getHours();
  if (h < 12) return 'morning';
  if (h < 17) return 'afternoon';
  return 'evening';
}

// ─── MORNING BRIEFING ───────────────────
async function triggerMorningBriefing() {
  if (state.currentPanel !== 'chatPanel') return;
  const briefingMsg = '📰 Morning CFO Briefing — ' + new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'short' });
  appendUserBubble(briefingMsg);
  await _doSmartChat('What is my business status?');
}

// ─── MAIN SEND FUNCTION ─────────────────
async function sendSmartChat() {
  const input = $('chatInput');
  const msg = input.value.trim();
  if (!msg) return;

  appendUserBubble(msg);
  ChatHistory.push('user', msg);
  input.value = '';
  input.style.height = 'auto';

  await _doSmartChat(msg);
}

async function _doSmartChat(msg) {
  showCFOTyping(true);
  const typingEl = appendTypingBubble();

  try {
    const res = await apiCall('/chat/smart', {
      method: 'POST',
      json: {
        message: msg,
        history: ChatHistory.get()
      }
    });
    const data = await res.json();
    typingEl.remove();
    showCFOTyping(false);

    ChatHistory.push('assistant', data.message || '');
    renderSmartResponse(data);
  } catch(e) {
    typingEl.remove();
    showCFOTyping(false);
    appendAIBubble('<div class="chat-alert alert-danger">⚠️ Could not connect to Smart Tally backend. Please ensure the server is running.</div>');
  }
}

// ─── TYPING STATE ────────────────────────
function showCFOTyping(show) {
  const wrap = $('cfoTypingWrap');
  if (wrap) wrap.style.display = show ? 'flex' : 'none';
  const sub = $('cfoSubtitle');
  if (sub) sub.style.display = show ? 'none' : 'block';
}

// ─── BUBBLE HELPERS ──────────────────────
function appendUserBubble(text) {
  const container = $('chatMessages');
  const div = document.createElement('div');
  div.className = 'chat-msg user';
  div.innerHTML = `
    <div class="chat-avatar user-avatar">${(state.user?.full_name?.[0] || 'U').toUpperCase()}</div>
    <div class="chat-bubble">${escHtml(text)}</div>
  `;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

function appendTypingBubble() {
  const container = $('chatMessages');
  const div = document.createElement('div');
  div.className = 'chat-msg ai';
  div.innerHTML = `
    <div class="chat-avatar">🤖</div>
    <div class="chat-bubble" style="padding:14px 20px">
      <span class="typing-dots-inline">
        <span></span><span></span><span></span>
      </span>
    </div>
  `;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
  return div;
}

function appendAIBubble(innerHtml) {
  const container = $('chatMessages');
  const div = document.createElement('div');
  div.className = 'chat-msg ai';
  div.innerHTML = `<div class="chat-avatar">🤖</div><div class="chat-bubble">${innerHtml}</div>`;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
  return div;
}

function escHtml(str) {
  return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function mdToHtml(str) {
  return String(str)
    .replace(/\n/g, '<br>')
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/`(.*?)`/g, '<code>$1</code>');
}

// ─── MASTER RENDER FUNCTION ──────────────
function renderSmartResponse(data) {
  let html = '';

  // 1. Main text message
  if (data.message) {
    html += `<div class="chat-text-msg">${mdToHtml(data.message)}</div>`;
  }

  // 2. KPI Summary Cards (for business_summary)
  if (data.data && data.intent === 'business_summary' && data.data.sales !== undefined) {
    html += renderKpiCards(data.data);
  }

  // 3. Inline Table
  if (data.table && data.table.length > 0) {
    html += renderTable(data.table);
  }

  // 4. Inline Chart
  if (data.chart && data.chart.labels && data.chart.labels.length > 0) {
    const chartId = 'chat-chart-' + Date.now();
    html += renderChartHtml(data.chart, chartId);
    // Chart init deferred after DOM insert
    setTimeout(() => initInlineChart(data.chart, chartId), 80);
  }

  // 5. Prediction card
  if (data.prediction && data.prediction.value) {
    html += renderPredictionCard(data.prediction);
  }

  // 6. Alerts
  if (data.alerts && data.alerts.length > 0) {
    html += renderAlerts(data.alerts);
  }

  // 7. Voucher action — show preview modal instead of raw XML
  if (data.tally_xml && data.intent === 'create_voucher') {
    state.chatXmlPending = data.tally_xml;
    state.chatVoucherData = data.data;
    html += `
      <div style="margin-top:12px">
        <button class="btn btn-primary btn-sm" onclick="showVoucherPreviewModal()" id="voucherPreviewBtn">
          🔍 Preview & Execute in Tally
        </button>
      </div>`;
  }
  // 8. Master Creation (Ledger / Stock Item) — inline confirmation card
  else if (data.action && (data.action.type === 'create_ledger' || data.action.type === 'create_stock_item')) {
    html += renderActionConfirmCard(data);
  }

  appendAIBubble(html);
}

// ─── RENDER: KPI CARDS ───────────────────
function renderKpiCards(data) {
  const cards = [
    { label: 'Revenue', value: fmt(data.sales), change: data.sales_change, icon: '📈', color: 'var(--clr-primary)' },
    { label: 'Expenses', value: fmt(data.purchases), change: data.expense_change, icon: '💸', color: 'var(--clr-coral)' },
    { label: 'Net Profit', value: fmt(data.profit), change: data.profit_change, icon: '💰', color: 'var(--clr-emerald)' },
    { label: 'GST Liability', value: fmt(data.gst), change: null, icon: '🧾', color: 'var(--clr-amber)' },
  ];
  return `
    <div class="chat-section-header" style="margin-top:12px">📊 ${data.month || 'Business Summary'}</div>
    <div class="chat-kpi-grid">
      ${cards.map(c => `
        <div class="chat-kpi-card" onclick="handleDrillDown('${c.label.toLowerCase().replace(' ','_')}')" title="Click to drill down">
          <div class="chat-kpi-icon">${c.icon}</div>
          <div class="chat-kpi-value" style="color:${c.color}">${c.value}</div>
          <div class="chat-kpi-label">${c.label}</div>
          ${c.change !== null && c.change !== undefined ? `<div class="chat-kpi-change ${c.change >= 0 ? 'up' : 'down'}">${c.change >= 0 ? '↑' : '↓'}${Math.abs(c.change)}%</div>` : ''}
        </div>
      `).join('')}
    </div>`;
}

// ─── RENDER: TABLE ───────────────────────
function renderTable(rows) {
  if (!rows || !rows.length) return '';
  // Filter out divider rows
  const dataRows = rows.filter(r => Object.values(r).some(v => v && String(v).trim() && !String(v).includes('───')));
  if (!dataRows.length) return '';
  const headers = Object.keys(dataRows[0]);
  return `
    <div class="chat-table-wrap">
      <table class="chat-table">
        <thead><tr>${headers.map(h => `<th>${h}</th>`).join('')}</tr></thead>
        <tbody>
          ${dataRows.map((row, i) => `
            <tr class="${i % 2 === 0 ? '' : 'alt'}">
              ${headers.map(h => `<td>${row[h] ?? '—'}</td>`).join('')}
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>`;
}

// ─── RENDER: CHART ───────────────────────
function renderChartHtml(chart, id) {
  return `
    <div class="chat-chart-wrap">
      <canvas id="${id}" height="160"></canvas>
    </div>`;
}

function initInlineChart(chart, id) {
  const canvas = document.getElementById(id);
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const COLORS = ['hsl(258,90%,66%)', 'hsl(180,80%,55%)', 'hsl(38,90%,60%)', 'hsl(355,80%,63%)', 'hsl(210,90%,60%)'];

  let config;
  if (chart.type === 'donut') {
    config = {
      type: 'doughnut',
      data: {
        labels: chart.labels,
        datasets: [{ data: chart.values, backgroundColor: COLORS.slice(0, chart.labels.length), borderWidth: 2, hoverOffset: 6 }]
      },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: '60%',
        plugins: {
          legend: { position: 'bottom', labels: { color: 'hsl(220,15%,65%)', font: { size: 10 }, padding: 8, boxWidth: 8 } },
          tooltip: { callbacks: { label: c => ' ' + fmt(c.raw) }, backgroundColor: 'hsl(228,22%,12%)', titleColor: '#e2e8f0', bodyColor: 'hsl(220,15%,65%)' }
        }
      }
    };
  } else {
    const isLine = chart.type === 'line';
    const datasets = [{
      label: chart.label1 || 'Value',
      data: chart.values,
      borderColor: COLORS[0],
      backgroundColor: isLine ? 'hsla(258,90%,66%,0.12)' : 'hsla(258,90%,66%,0.75)',
      fill: isLine, tension: 0.45, borderWidth: 2, pointRadius: 3,
      borderDash: chart.forecast_start_index ? [] : []
    }];
    if (chart.values2 && chart.values2.length) {
      datasets.push({
        label: chart.label2 || 'Value 2',
        data: chart.values2,
        borderColor: COLORS[1],
        backgroundColor: isLine ? 'hsla(180,80%,55%,0.08)' : 'hsla(180,80%,55%,0.75)',
        fill: isLine, tension: 0.45, borderWidth: 2, pointRadius: 3
      });
    }
    config = {
      type: isLine ? 'line' : 'bar',
      data: { labels: chart.labels, datasets },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: 'hsl(220,15%,65%)', font: { size: 10 } } },
          tooltip: {
            callbacks: { label: c => ' ' + fmt(c.raw) },
            backgroundColor: 'hsl(228,22%,12%)', titleColor: '#e2e8f0', bodyColor: 'hsl(220,15%,65%)'
          }
        },
        scales: {
          x: { grid: { color: 'hsla(230,30%,30%,0.2)' }, ticks: { color: 'hsl(220,15%,55%)', font: { size: 9 }, maxRotation: 30 } },
          y: { grid: { color: 'hsla(230,30%,30%,0.2)' }, ticks: { color: 'hsl(220,15%,55%)', font: { size: 9 }, callback: v => '₹' + (v >= 1000 ? (v/1000).toFixed(0)+'K' : v) } }
        }
      }
    };
  }

  const instance = new Chart(ctx, config);
  ChartManager.register(id, instance);
}

// ─── RENDER: PREDICTION CARD ─────────────
function renderPredictionCard(pred) {
  const isUp = pred.change_pct >= 0;
  return `
    <div class="chat-prediction-card">
      <div class="pred-header">
        <span class="pred-icon">🔮</span>
        <span class="pred-title">${pred.label}</span>
        <span class="pred-confidence confidence-${pred.confidence || 'medium'}">${(pred.confidence || 'medium').toUpperCase()}</span>
      </div>
      <div class="pred-value">${pred.formatted}</div>
      <div class="pred-change ${isUp ? 'up' : 'down'}">${pred.change_label} vs this month</div>
      <div class="pred-basis">${pred.basis || ''}</div>
    </div>`;
}

// ─── RENDER: ALERTS ──────────────────────
function renderAlerts(alerts) {
  if (!alerts || !alerts.length) return '';
  return alerts.map(a => `
    <div class="chat-alert alert-${a.level}">
      <span class="alert-icon">${a.icon || '⚠️'}</span>
      <span>${a.text}</span>
    </div>
  `).join('');
}

// ─── DRILL-DOWN CLICK HANDLER ────────────
window.handleDrillDown = function(metric) {
  const drillMap = {
    'revenue':      'Show sales trend this year',
    'expenses':     'Which expense increased this month?',
    'net_profit':   'Will I have profit next month?',
    'gst_liability': 'Show GST summary this month',
  };
  const msg = drillMap[metric];
  if (msg) {
    $('chatInput').value = msg;
    sendSmartChat();
  }
};

// ─── RENDER: ACTION CONFIRM CARD ─────────
function renderActionConfirmCard(data) {
  state.pendingAction = data.action;
  state.chatXmlPending = data.tally_xml;
  const isLedger = data.action.type === 'create_ledger';
  const title = isLedger ? 'Create New Ledger' : 'Create Stock Item';
  const icon = isLedger ? '📓' : '📦';
  
  // Extract fields from data.table
  const fieldsHtml = (data.table || []).map(f => `
    <div class="action-confirm-field">
      <span class="acf-label">${f.Field}:</span>
      <span class="acf-value">${f.Value}</span>
    </div>
  `).join('');

  // Use a unique ID for the container so it works sequentially
  const uid = Date.now();
  return `
    <div class="action-confirm-card" id="accCard_${uid}">
      <div class="acc-header">
        <span class="acc-icon">${icon}</span>
        <strong>${title}</strong>
      </div>
      <div class="acc-body">
        ${fieldsHtml}
      </div>
      <div class="action-confirm-btns" id="accBtns_${uid}">
        <button class="btn btn-primary btn-sm" onclick="executeTallyWrite('${uid}')" id="accExecuteBtn_${uid}">
          ✅ Execute in Tally
        </button>
        <button class="btn btn-secondary btn-sm" onclick="cancelTallyWrite('${uid}')" id="accCancelBtn_${uid}">
          ✗ Cancel
        </button>
      </div>
      <div id="accResultContainer_${uid}" style="margin-top: 10px;"></div>
    </div>`;
}

window.cancelTallyWrite = function(uid) {
  const btns = document.getElementById('accBtns_' + uid);
  const resContainer = document.getElementById('accResultContainer_' + uid);
  if (btns) btns.style.display = 'none';
  if (resContainer) resContainer.innerHTML = '<div class="tally-result-badge badge-info">Action cancelled.</div>';
  state.pendingAction = null;
  state.chatXmlPending = null;
};

window.executeTallyWrite = async function(uid) {
  if (!state.pendingAction) {
    showToast('Action no longer available.', 'warn');
    return;
  }
  const btn = document.getElementById('accExecuteBtn_' + uid);
  const cancelBtn = document.getElementById('accCancelBtn_' + uid);
  const resContainer = document.getElementById('accResultContainer_' + uid);
  const btns = document.getElementById('accBtns_' + uid);
  
  if (btn) { btn.disabled = true; btn.textContent = 'Pushing...'; }
  if (cancelBtn) cancelBtn.style.display = 'none';

  try {
    const res = await apiCall('/tally/write', { 
      method: 'POST', 
      json: { 
        action_type: state.pendingAction.type,
        parameters: state.pendingAction.parameters,
        tally_xml: state.chatXmlPending 
      } 
    });
    const result = await res.json();
    
    let alertHtml = '';
    if (result.status === 'success') {
      alertHtml = '<div class="tally-result-badge badge-success">✅ Created successfully in TallyPrime</div>';
    } else if (result.status === 'altered') {
      alertHtml = '<div class="tally-result-badge badge-info">🔄 Updated existing record in TallyPrime</div>';
    } else if (result.status === 'duplicate') {
      alertHtml = '<div class="tally-result-badge badge-warning">⚠️ Record already exists in TallyPrime</div>';
    } else {
      alertHtml = \`<div class="tally-result-badge badge-error">✗ Failed: \${result.error_msg || 'Unknown error'}</div>\`;
    }
    
    if (resContainer) resContainer.innerHTML = alertHtml;
    if (btns) btns.style.display = 'none';
    
    state.pendingAction = null;
    state.chatXmlPending = null;
  } catch(e) {
    if (resContainer) resContainer.innerHTML = '<div class="tally-result-badge badge-error">✗ Network error executing request.</div>';
    if (btn) { btn.disabled = false; btn.textContent = 'Retry Execute'; }
    if (cancelBtn) cancelBtn.style.display = 'inline-block';
  }
};

// ─── VOUCHER PREVIEW MODAL ───────────────
window.showVoucherPreviewModal = function() {
  const data = state.chatVoucherData;
  if (!data || !state.chatXmlPending) return;

  const gst = data.amount ? (data.amount * 0.18 / 1.18).toFixed(2) : 0;
  const taxable = data.amount ? (data.amount / 1.18).toFixed(2) : data.amount;

  $('voucherPreviewBody').innerHTML = `
    <table class="voucher-preview-table">
      <tr><td>Voucher Type</td><td><strong class="vch-type-badge">${data.voucher_type || 'Sales'}</strong></td></tr>
      <tr><td>Party / Ledger</td><td><strong>${data.party || '—'}</strong></td></tr>
      <tr><td>Amount</td><td><strong>${fmt(data.amount)}</strong></td></tr>
      <tr><td>Date</td><td>${data.date || new Date().toLocaleDateString('en-IN')}</td></tr>
      <tr class="separator"><td colspan="2"><div class="vch-divider">Accounting Entries</div></td></tr>
      <tr><td class="dr">Dr. ${data.party || 'Party'}</td><td class="dr-val">${fmt(data.amount)}</td></tr>
      <tr><td class="cr">&nbsp;&nbsp;Cr. ${data.voucher_type === 'Sales' ? 'Sales Account' : 'Purchase Account'}</td><td class="cr-val">${fmt(taxable)}</td></tr>
      ${gst > 0 ? `
        <tr><td class="cr">&nbsp;&nbsp;Cr. CGST Ledger</td><td class="cr-val">${fmt(gst/2)}</td></tr>
        <tr><td class="cr">&nbsp;&nbsp;Cr. SGST Ledger</td><td class="cr-val">${fmt(gst/2)}</td></tr>
      ` : ''}
    </table>`;

  $('voucherGstNote').innerHTML = gst > 0
    ? `<span class="gst-badge">GST Impact: CGST ₹${(gst/2).toFixed(0)} + SGST ₹${(gst/2).toFixed(0)} = ₹${Number(gst).toFixed(0)}</span>`
    : '';

  $('voucherModal').classList.remove('hidden');
};

window.executeChatAction = async function() {
  if (!state.chatXmlPending) { showToast('No XML action pending.', 'warn'); return; }
  const btn = $('voucherConfirmBtn');
  if (btn) { btn.disabled = true; btn.textContent = 'Pushing to Tally...'; }
  $('voucherModal').classList.add('hidden');

  try {
    const res = await apiCall('/chat/execute', { method: 'POST', json: { tally_xml: state.chatXmlPending } });
    const data = await res.json();
    if (data.status === 'success') {
      appendAIBubble('<div class="chat-alert alert-info">✅ <strong>Voucher created successfully in Tally!</strong> Check your Tally ERP for confirmation.</div>');
      showToast('Voucher pushed to Tally!', 'success');
    } else {
      appendAIBubble('<div class="chat-alert alert-warning">⚠️ Tally returned an error. Please check the Logs section.</div>');
    }
    state.chatXmlPending = null;
    state.chatVoucherData = null;
  } catch {
    showToast('Execution failed.', 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = 'Execute in Tally'; }
  }
};

window.copyXML = function(btn) {
  if (state.chatXmlPending) {
    navigator.clipboard.writeText(state.chatXmlPending).then(() => {
      btn.textContent = 'Copied!';
      setTimeout(() => btn.textContent = 'Copy', 2000);
    });
  }
};

// Keep appendChatMsg for backward compat
function appendChatMsg(text, role) {
  if (role === 'user') appendUserBubble(text);
  else appendAIBubble(mdToHtml(text));
}

function appendTypingIndicator() { return appendTypingBubble(); }

// ══════════════════════════════════════════
// SMART IMPORT
// ══════════════════════════════════════════
function initImport() {
  const dropZone = $('importDropZone');
  const fileInput = $('importFileInput');

  fileInput.addEventListener('change', e => { if (e.target.files[0]) handleImportFile(e.target.files[0]); });
  dropZone.addEventListener('dragover', e => { e.preventDefault(); classSet(dropZone, { 'drag-over': true }); });
  dropZone.addEventListener('dragleave', () => classSet(dropZone, { 'drag-over': false }));
  dropZone.addEventListener('drop', e => {
    e.preventDefault(); classSet(dropZone, { 'drag-over': false });
    if (e.dataTransfer.files[0]) handleImportFile(e.dataTransfer.files[0]);
  });

  $('importClearBtn').addEventListener('click', resetImport);
  $('importBtn').addEventListener('click', runSmartImport);
  $('importResetBtn').addEventListener('click', resetImport);
}

function handleImportFile(file) {
  state.importFile = file;
  $('importDropZone').classList.add('hidden');
  $('importFilePreview').classList.remove('hidden');
  $('importFileName').textContent = file.name;
  $('importFileSize').textContent = fmtKB(file.size);
  $('importFileTypeBadge').textContent = file.name.split('.').pop().toUpperCase();
}

async function runSmartImport() {
  if (!state.importFile) return;

  $('importBtn').disabled = true;
  $('importBtn').textContent = 'Processing...';
  $('importTerminal').classList.remove('hidden');
  $('importTerminalBody').innerHTML = '';
  $('importSummary').classList.add('hidden');

  const isDryRun = $('dryRunToggle').checked;
  const formData = new FormData();
  formData.append('file', state.importFile);
  formData.append('isDryRun', isDryRun.toString());

  try {
    const res = await apiCall('/smart-import', { method: 'POST', body: formData });
    const data = await res.json();

    // Stream logs to terminal
    renderImportTerminal(data.logs || []);

    // Show summary
    $('importSummary').classList.remove('hidden');
    $('importParsed').textContent = data.records_count || 0;
    $('importSuccess').textContent = data.success_count || 0;
    $('importFailed').textContent = data.failed_count || 0;
    $('importHealed').textContent = (data.errors_fixed || []).length;

    const success = data.status !== 'failed';
    $('importResultTitle').textContent = success ? (isDryRun ? 'Dry-Run Complete' : 'Import Complete') : 'Import Failed';
    $('importResultSub').textContent = success
      ? `${data.success_count || 0} records processed${data.errors_fixed?.length ? `, ${data.errors_fixed.length} auto-healed` : ''}`
      : 'Some records could not be processed. See terminal logs.';

    if (success) showToast('Import completed successfully!', 'success');
    else showToast('Import completed with errors.', 'warn');

  } catch (e) {
    addTerminalLine('[CRITICAL] Import pipeline failed: ' + e.message, 'error');
    showToast('Import request failed.', 'error');
  } finally {
    $('importBtn').disabled = false;
    $('importBtn').textContent = 'Import & Push to Tally';
  }
}

function renderImportTerminal(logs) {
  const body = $('importTerminalBody');
  logs.forEach((log, i) => {
    setTimeout(() => {
      let cls = 'log-info';
      if (log.includes('[SUCCESS]') || log.includes('successfully')) cls = 'log-success';
      else if (log.includes('[ERROR]') || log.includes('failed')) cls = 'log-error';
      else if (log.includes('[WARNING]') || log.includes('[WARN]')) cls = 'log-warning';
      else if (log.includes('[HEALING]')) cls = 'log-healing';
      addTerminalLine(log, cls);
    }, i * 40);
  });
}

function addTerminalLine(text, cls = 'log-info') {
  const body = $('importTerminalBody');
  const line = document.createElement('div');
  line.className = cls;
  line.textContent = '> ' + text;
  body.appendChild(line);
  body.scrollTop = body.scrollHeight;
}

function resetImport() {
  state.importFile = null;
  $('importFileInput').value = '';
  $('importDropZone').classList.remove('hidden');
  $('importFilePreview').classList.add('hidden');
  $('importTerminal').classList.add('hidden');
  $('importSummary').classList.add('hidden');
  $('importTerminalBody').innerHTML = '';
  $('dryRunToggle').checked = false;
}

// ══════════════════════════════════════════
// EXPORT HUB
// ══════════════════════════════════════════
const EXPORT_REPORTS = {
  masters:    ['Ledger', 'Group', 'Stock Items', 'Stock Groups', 'Units', 'Godowns'],
  vouchers:   ['Sales Vouchers', 'Purchase Vouchers', 'Receipt Vouchers', 'Payment Vouchers', 'Contra Vouchers', 'Journal Vouchers'],
  gst:        ['GSTR1', 'GSTR2', 'GSTR3B', 'Tax Summary'],
  financials: ['Balance Sheet', 'Profit & Loss', 'Trial Balance', 'Day Book', 'Cash / Bank Book'],
};

function initExport() {
  $('exportCategory').addEventListener('change', updateExportChecklist);
  $('exportBtn').addEventListener('click', runExport);
  $('exportResetBtn').addEventListener('click', resetExport);
  updateExportChecklist();
}

function updateExportChecklist() {
  const cat = $('exportCategory').value;
  const reports = EXPORT_REPORTS[cat] || [];
  const needsDates = ['vouchers','gst','financials'].includes(cat);
  $('exportDateRange').classList.toggle('hidden', !needsDates);

  $('exportCheckGrid').innerHTML = reports.map(r => `
    <label class="check-item">
      <input type="checkbox" value="${r}" checked>
      ${r}
    </label>
  `).join('');
}

async function runExport() {
  const cat = $('exportCategory').value;
  const selected = [...document.querySelectorAll('#exportCheckGrid input:checked')].map(c => c.value);
  if (!selected.length) { showToast('Please select at least one report.', 'warn'); return; }

  const layout = document.querySelector('[name="exportLayout"]:checked')?.value || 'single_sheet';
  const startDate = ($('exportStartDate').value || '2026-04-01').replace(/-/g, '');
  const endDate = ($('exportEndDate').value || '2026-05-31').replace(/-/g, '');

  const btn = $('exportBtn');
  btn.disabled = true; btn.textContent = 'Generating...';
  $('exportResult').classList.add('hidden');

  try {
    const params = new URLSearchParams({ type: cat, reports: selected.join(','), startDate, endDate, layout });
    const res = await apiCall('/export-report?' + params);
    const data = await res.json();

    if (data.status === 'success') {
      state.exportDownloadUrl = API + data.downloadUrl;
      $('exportCompany').textContent = data.companyName;
      $('exportFilename').textContent = data.filename;
      $('exportItemCount').textContent = data.itemCount + ' records';
      $('exportMode').textContent = data.isMockData ? 'Simulation (Offline)' : 'Live Tally';
      $('exportResult').classList.remove('hidden');
      $('exportDownloadBtn').onclick = () => window.open(state.exportDownloadUrl, '_blank');
      showToast('Export compiled successfully!', 'success');
    } else {
      showToast('Export failed: ' + (data.detail || 'Unknown error'), 'error');
    }
  } catch (e) { showToast('Export request failed.', 'error'); }
  finally { btn.disabled = false; btn.textContent = 'Compile & Export Excel'; }
}

function resetExport() {
  $('exportResult').classList.add('hidden');
  state.exportDownloadUrl = null;
}

// ══════════════════════════════════════════
// BULK MIGRATION
// ══════════════════════════════════════════
function initBulk() {
  const dropZone = $('bulkDropZone');
  const fileInput = $('bulkFileInput');

  fileInput.addEventListener('change', e => { if (e.target.files[0]) handleBulkFile(e.target.files[0]); });
  dropZone.addEventListener('dragover', e => { e.preventDefault(); classSet(dropZone, { 'drag-over': true }); });
  dropZone.addEventListener('dragleave', () => classSet(dropZone, { 'drag-over': false }));
  dropZone.addEventListener('drop', e => {
    e.preventDefault(); classSet(dropZone, { 'drag-over': false });
    if (e.dataTransfer.files[0]) handleBulkFile(e.dataTransfer.files[0]);
  });

  $('bulkSubmitBtn').addEventListener('click', submitBulkJob);
}

function handleBulkFile(file) {
  state.bulkFile = file;
  $('bulkDropZone').classList.add('hidden');
  $('bulkFilePreview').classList.remove('hidden');
  $('bulkFileName').textContent = file.name;
  $('bulkFileSize').textContent = fmtKB(file.size);
  $('bulkFileTypeBadge').textContent = file.name.split('.').pop().toUpperCase();
}

async function submitBulkJob() {
  if (!state.bulkFile) return;
  const btn = $('bulkSubmitBtn');
  btn.disabled = true; btn.textContent = 'Submitting...';

  const formData = new FormData();
  formData.append('file', state.bulkFile);
  formData.append('company_name', $('bulkCompanyName').value.trim());
  formData.append('isDryRun', $('bulkDryRun').checked.toString());

  try {
    const res = await apiCall('/bulk/import', { method: 'POST', body: formData });
    const data = await res.json();
    state.bulkJobId = data.job_id;
    $('bulkJobCard').classList.remove('hidden');
    $('bulkJobId').textContent = data.job_id;
    showToast('Bulk job submitted: ' + data.job_id, 'info');
    pollBulkJob();
  } catch { showToast('Bulk submit failed.', 'error'); }
  finally { btn.disabled = false; btn.textContent = 'Start Bulk Import'; }
}

function pollBulkJob() {
  if (state.bulkPollTimer) clearInterval(state.bulkPollTimer);
  state.bulkPollTimer = setInterval(async () => {
    if (!state.bulkJobId) { clearInterval(state.bulkPollTimer); return; }
    try {
      const res = await apiCall('/bulk/status/' + state.bulkJobId);
      const job = await res.json();

      $('bulkProgressFill').style.width = job.progress_pct + '%';
      $('bulkProgressPct').textContent = job.progress_pct + '%';
      $('bulkProgressLabel').textContent = job.status === 'running' ? 'Processing records...' : job.status;
      $('bulkJobProcessed').textContent = job.processed_records;
      $('bulkJobSF').textContent = `${job.success_count} / ${job.failed_count}`;
      $('bulkJobFixed').textContent = job.errors_fixed;

      const badge = $('bulkJobStatusBadge');
      badge.textContent = job.status;
      badge.className = 'status-pill ' + ({
        queued: 'info', running: 'warning', completed: 'success', failed: 'error'
      }[job.status] || 'info');

      if (['completed', 'failed'].includes(job.status)) {
        clearInterval(state.bulkPollTimer);
        showToast(`Bulk job ${job.status}: ${job.success_count} success, ${job.failed_count} failed`, job.status === 'completed' ? 'success' : 'error');
      }
    } catch { clearInterval(state.bulkPollTimer); }
  }, 1500);
}

// ══════════════════════════════════════════
// LOGS & HISTORY
// ══════════════════════════════════════════
async function loadLogs() {
  try {
    const [expRes, impRes] = await Promise.all([
      apiCall('/export-history'),
      apiCall('/import-history')
    ]);
    const exports = await expRes.json();
    const imports = await impRes.json();

    $('exportHistoryList').innerHTML = (exports.history || []).length
      ? (exports.history || []).slice(0,20).map(e => `
        <div style="padding:12px 0;border-bottom:1px solid var(--clr-border);font-size:12px">
          <div style="font-weight:600;color:var(--txt-primary)">${e.filename}</div>
          <div style="color:var(--txt-muted);margin-top:3px">${e.company_name} · ${e.item_count} items · ${e.timestamp}</div>
          ${e.download_url ? `<a href="${API + e.download_url}" target="_blank" style="color:var(--clr-primary);font-size:11px">Download ↗</a>` : ''}
        </div>`).join('')
      : '<div class="empty-state">No exports yet.</div>';

    $('importHistoryList').innerHTML = (imports.history || []).length
      ? (imports.history || []).slice(0,20).map(i => `
        <div style="padding:12px 0;border-bottom:1px solid var(--clr-border);font-size:12px">
          <div style="font-weight:600;color:var(--txt-primary)">${i.filename}</div>
          <div style="color:var(--txt-muted);margin-top:3px">${i.status} · ${i.records_count} records · ${i.timestamp}</div>
          ${(i.errors_fixed||[]).length ? `<div style="color:var(--clr-primary);font-size:11px">🔧 ${i.errors_fixed.length} auto-fixed</div>` : ''}
        </div>`).join('')
      : '<div class="empty-state">No imports yet.</div>';
  } catch { /* ignore */ }
}

// ══════════════════════════════════════════
// SETTINGS
// ══════════════════════════════════════════
async function loadSettings() {
  try {
    const res = await apiCall('/settings');
    const d = await res.json();
    $('tallyUrlInput').value = d.tally_url || 'http://localhost:9000';
    $('syncIntervalSelect').value = d.sync_interval_minutes || '5';
    const isAI = d.ai_provider === 'gemini';
    $('aiProviderBadge').textContent = isAI ? 'Gemini Flash' : 'Rule-Based';
    $('aiProviderBadge').className = 'status-pill ' + (isAI ? 'success' : 'info');
    $('aiProviderStatus').textContent = isAI
      ? 'Google Gemini 1.5 Flash is active'
      : 'Using deterministic NLP engine (no API key set)';
  } catch { /* ignore */ }
}

function initSettings() {
  $('updateTallyUrlBtn').addEventListener('click', async () => {
    const url = $('tallyUrlInput').value.trim();
    const interval = parseInt($('syncIntervalSelect').value);
    try {
      await apiCall('/settings/tally-url', { method: 'PUT', json: { url, sync_interval_minutes: interval } });
      showToast('Settings saved!', 'success');
      checkTallyStatus();
    } catch { showToast('Failed to update settings.', 'error'); }
  });
}

// ══════════════════════════════════════════
// REFRESH DASHBOARD BUTTON
// ══════════════════════════════════════════
function initDashboardControls() {
  $('refreshDashboardBtn').addEventListener('click', loadDashboard);
}

// ══════════════════════════════════════════
// BOOTSTRAP
// ══════════════════════════════════════════
function initAll() {
  initNavigation();
  checkTallyStatus();
  setInterval(checkTallyStatus, 30000);
  initSync();
  setInterval(updateSyncStatus, 10000);
  initOCR();
  initChat();
  initImport();
  initExport();
  initBulk();
  initSettings();
  initDashboardControls();
  loadDashboard();
}

// Boot sequence
document.addEventListener('DOMContentLoaded', initAuth);
