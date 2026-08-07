/* نظام الأحوال — واجهة غرفة العمليات (تتصل بـ REST API) */
"use strict";

const state = {
  token: localStorage.getItem("ahwal_token") || null,
  user: null,
  screen: "status",
  stats: null,
  statusLogs: [], incidents: [], detainees: [], secretTasks: [],
  loading: false,
  incidentFilter: "all",
  statusSearch: "",
  secretUnlocked: false,
};

const SEV_LABEL = { low: "منخفضة", medium: "متوسطة", critical: "حرجة" };
const INC_STATUS = { open: "مفتوح", resolved: "مغلق" };
const DET_STATUS = { pending: "قيد الاحتجاز", handed: "تم التسليم" };
const TASK_STATUS = { open: "قائمة", done: "منجزة" };

/* ---------------- أدوات ---------------- */
function el(html) { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; }
function esc(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function nowTimeStr() { return new Date().toLocaleTimeString("ar-EG", { hour: "2-digit", minute: "2-digit" }); }
function todayStr() { return new Date().toISOString().slice(0, 10); }
function fmtDateTime(ts) { try { return new Date(ts).toLocaleString("ar-EG", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); } catch (e) { return ""; } }

function showToast(msg) {
  const ex = document.querySelector(".toast"); if (ex) ex.remove();
  const t = el(`<div class="toast">${esc(msg)}</div>`);
  document.body.appendChild(t);
  requestAnimationFrame(() => t.classList.add("show"));
  setTimeout(() => { t.classList.remove("show"); setTimeout(() => t.remove(), 300); }, 2400);
}

async function api(path, opts = {}) {
  const isForm = opts.body instanceof FormData;
  const headers = { ...(isForm ? {} : { "Content-Type": "application/json" }), ...(opts.headers || {}) };
  if (state.token) headers.Authorization = "Bearer " + state.token;
  const res = await fetch(path, { ...opts, headers });
  let data = {};
  try { data = await res.json(); } catch (e) {}
  if (res.status === 401 && state.token) { logoutLocal(); showToast(data.error || "انتهت الجلسة"); }
  if (!res.ok) throw Object.assign(new Error(data.error || "حدث خطأ"), { status: res.status, data });
  return data;
}

function logoutLocal() {
  state.token = null; state.user = null; state.secretUnlocked = false;
  localStorage.removeItem("ahwal_token");
  render();
}

/* ---------------- تحميل البيانات ---------------- */
async function loadAll() {
  state.loading = true; render();
  try {
    const [stats, s, i, d] = await Promise.all([
      api("/api/stats"),
      api("/api/status-logs" + (state.statusSearch ? "?q=" + encodeURIComponent(state.statusSearch) : "")),
      api("/api/incidents?filter=" + state.incidentFilter),
      api("/api/detainees"),
    ]);
    state.stats = stats;
    state.statusLogs = s.items; state.incidents = i.items; state.detainees = d.items;
    state.detaineesFullAccess = !!d.full_access;
  } catch (e) { console.error(e); }
  state.loading = false; render();
}

async function loadSecretTasks() {
  try {
    const r = await api("/api/secret/tasks");
    state.secretTasks = r.items; state.secretUnlocked = true;
  } catch (e) {
    if (e.status === 403) state.secretUnlocked = false;
  }
  render();
}

/* ---------------- العرض ---------------- */
function render() {
  const app = document.getElementById("app");
  app.innerHTML = "";
  if (!state.user) { app.appendChild(renderAuth()); return; }

  const layout = el('<div class="layout"></div>');
  layout.appendChild(renderHeader());
  const main = el("<main></main>");
  main.appendChild(renderGlobalSearch());
  const content = el("<div></div>");
  main.appendChild(content);
  const mount = content;
  if (state.screen === "dash") mount.appendChild(renderDash());
  else if (state.screen === "status") mount.appendChild(renderStatusLog());
  else if (state.screen === "incidents") mount.appendChild(renderIncidents());
  else if (state.screen === "detainees") mount.appendChild(renderDetainees());
  else if (state.screen === "secret") mount.appendChild(renderSecret());
  else if (state.screen === "admin") mount.appendChild(renderAdmin());
  layout.appendChild(main);
  layout.appendChild(renderTabs());
  app.appendChild(layout);
}


/* ---- البحث الشامل ---- */
function renderGlobalSearch() {
  const wrap = el(`
    <div class="gsearch">
      <div class="gsearch-bar">
        <input type="search" id="gs-input" placeholder="🔍 بحث سريع في كل الأقسام..." autocomplete="off">
      </div>
      <div class="gsearch-results" id="gs-results" hidden></div>
    </div>`);
  const input = wrap.querySelector("#gs-input");
  const results = wrap.querySelector("#gs-results");
  let timer;

  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 2) {
      results.hidden = true; results.innerHTML = "";
      const sib = wrap.nextElementSibling; if (sib) sib.style.display = "";
      return;
    }
    timer = setTimeout(async () => {
      try {
        const r = await api("/api/search?q=" + encodeURIComponent(q));
        renderSearchResults(results, r, wrap);
      } catch (e) { showToast(e.message); }
    }, 300);
  });
  return wrap;
}

function renderSearchResults(box, r, wrap) {
  box.innerHTML = "";
  const total = r.status_logs.length + r.incidents.length + r.detainees.length;
  const sib = wrap.nextElementSibling; if (sib) sib.style.display = "none";
  box.hidden = false;

  if (total === 0) {
    box.appendChild(el('<div class="empty"><span class="big">🔍</span>لا توجد نتائج مطابقة</div>'));
    return;
  }
  box.appendChild(el(`<div class="gsearch-count mono">${total} نتيجة</div>`));

  function group(title, items, mapFn, screen) {
    if (!items.length) return;
    box.appendChild(el(`<div class="section-title" style="margin-top:10px;"><span class="tag">${items.length}</span> ${title}</div>`));
    items.forEach(item => {
      const c = el(mapFn(item));
      c.classList.add("gsearch-hit");
      c.addEventListener("click", () => { state.screen = screen; render(); loadAll(); });
      box.appendChild(c);
    });
  }

  group("سجل الأحوال", r.status_logs, s => `
    <div class="entry-card">
      <div class="entry-head"><span class="who">${esc(s.recorded_by_name)}</span><span class="when mono">${esc(s.log_date)} · ${esc(s.shift)}</span></div>
      ${s.supervisor ? `<div class="entry-meta">👤 ${esc(s.supervisor)}</div>` : ""}
      ${s.notes ? `<div class="entry-body clamp">${esc(s.notes)}</div>` : ""}
      ${s.tasks_done ? `<div class="entry-meta">✅ ${esc(s.tasks_done)}</div>` : ""}
    </div>`, "status");

  group("البلاغات", r.incidents, i => `
    <div class="entry-card">
      <div class="entry-head"><span class="who">${esc(i.title)}</span><span class="when mono">${fmtDateTime(i.created_at)}</span></div>
      <div><span class="sev-pill ${i.severity}">${SEV_LABEL[i.severity]}</span><span class="sev-pill ${i.status}">${INC_STATUS[i.status]}</span></div>
      ${i.location ? `<div class="entry-meta" style="margin-top:5px;">📍 ${esc(i.location)}</div>` : ""}
    </div>`, "incidents");

  group("الموقوفون", r.detainees, d => `
    <div class="entry-card">
      <div class="entry-head"><span class="who">${esc(d.name)}</span><span class="when mono">${fmtDateTime(d.created_at)}</span></div>
      <div><span class="sev-pill ${d.status}">${DET_STATUS[d.status]}</span>${d.ward ? `<span class="sev-pill medium">🏢 عنبر ${esc(d.ward)}</span>` : ""}</div>
      ${d.reason ? `<div class="entry-meta" style="margin-top:5px;">${esc(d.reason)}</div>` : ""}
    </div>`, "detainees");
}

/* ---- الدخول ---- */
function renderAuth() {
  const wrap = el(`
    <div class="auth-screen">
      <div class="brand" style="justify-content:center; margin-bottom:14px;"><div class="dot"></div></div>
      <div class="logo">نظام الأحوال</div>
      <div class="sub">سجل الأحوال، البلاغات، الموقوفون، الأرشيف، والمهام السرية<br>منصة واحدة لغرفة العمليات</div>
      <div class="card">
        <div class="field"><label>اسم المستخدم</label><input id="a-user" type="text" placeholder="username" autocomplete="username" dir="ltr" style="text-align:right;"></div>
        <div class="field"><label>كلمة المرور</label><input id="a-pass" type="password" placeholder="••••••••" autocomplete="current-password"></div>
        <button class="primary-btn" id="a-go">دخول</button>
        <div class="status-msg" id="a-msg"></div>
        <div class="entry-meta" style="text-align:center;">الحسابات تُنشأ من لوحة التحكم بواسطة مدير النظام</div>
      </div>
    </div>
  `);
  const go = wrap.querySelector("#a-go");
  const msg = wrap.querySelector("#a-msg");
  async function submit() {
    const username = wrap.querySelector("#a-user").value.trim();
    const password = wrap.querySelector("#a-pass").value;
    go.disabled = true; msg.textContent = "جارٍ الاتصال...."; msg.classList.remove("error-msg");
    try {
      const r = await api("/api/auth/login", { method: "POST", body: JSON.stringify({ username, password }) });
      state.token = r.token; state.user = r.user;
      localStorage.setItem("ahwal_token", r.token);
      render(); loadAll();
    } catch (e) {
      msg.textContent = e.message; msg.classList.add("error-msg"); go.disabled = false;
    }
  }
  go.addEventListener("click", submit);
  wrap.addEventListener("keydown", e => { if (e.key === "Enter") submit(); });
  return wrap;
}

/* ---- الترويسة ---- */
function renderHeader() {
  const criticalOpen = state.stats ? state.stats.critical_open : 0;
  const header = el(`
    <header class="top">
      <div class="brand">
        <div class="dot ${criticalOpen > 0 ? "alert" : ""}"></div>
        <h1>نظام الأحوال</h1>
        <span class="sys-status">${criticalOpen > 0 ? esc(criticalOpen + " بلاغ حرج مفتوح") : "الوضع مستقر"}
          <span class="clock mono" data-clock></span></span>
      </div>
      <div class="userbar">
        <span>مسجّل باسم</span><b>${esc(state.user.full_name)}</b>
        <span class="role">${state.user.role === "admin" ? "مدير" : "موظف"}</span>
        <button id="logout-btn">خروج</button>
      </div>
    </header>
  `);
  header.querySelector("#logout-btn").addEventListener("click", doLogout);
  return header;
}

async function doLogout() {
  try { await api("/api/auth/logout", { method: "POST" }); } catch (e) {}
  logoutLocal();
}

/* ---- التنقل ---- */
function renderTabs() {
  const tabs = [
    { id: "status", ic: "📋", label: "سجل الأحوال" },
    { id: "incidents", ic: "🚨", label: "البلاغات" },
    { id: "detainees", ic: "🔒", label: "الموقوفون" },
    { id: "dash", ic: "📊", label: "الأرشيف" },
    { id: "secret", ic: "🕵️", label: "مهام سرية" },
  ];
  if (state.user.role === "admin") tabs.push({ id: "admin", ic: "⚙️", label: "الإدارة" });
  const criticalOpen = state.stats ? state.stats.critical_open : 0;
  const nav = el('<nav class="tabs"></nav>');
  nav.appendChild(el(`<div class="side-brand"><div class="dot ${criticalOpen > 0 ? "alert" : ""}"></div><h1>نظام الأحوال</h1></div>`));
  nav.appendChild(el(`<div class="side-status">${criticalOpen > 0 ? esc(criticalOpen + " بلاغ حرج مفتوح") : "الوضع مستقر"}<span class="clock mono" data-clock></span></div>`));
  tabs.forEach(t => {
    const badge = (t.id === "incidents" && state.stats && state.stats.open_incidents > 0)
      ? `<span class="badge">${state.stats.open_incidents}</span>` : "";
    const b = el(`<button class="${state.screen === t.id ? "active" : ""}"><span class="ic">${t.ic}</span>${t.label}${badge}</button>`);
    b.addEventListener("click", () => {
      state.screen = t.id; render();
      if (t.id === "secret" && state.secretUnlocked) loadSecretTasks();
      if (t.id === "admin") loadUsers();
    });
    nav.appendChild(b);
  });
  const side = el(`<div class="side-user">مسجّل باسم<b>${esc(state.user.full_name)}</b><button>تسجيل الخروج</button></div>`);
  side.querySelector("button").addEventListener("click", doLogout);
  nav.appendChild(side);
  return nav;
}

/* ---- لوحة الأرشيف ---- */
function renderDash() {
  const wrap = el("<div></div>");
  wrap.appendChild(el('<div class="section-title"><span class="tag">الأرشيف</span> نظرة عامة على العمليات</div>'));
  if (state.loading || !state.stats) { for (let k = 0; k < 3; k++) wrap.appendChild(el('<div class="skel"></div>')); return wrap; }
  const st = state.stats;

  wrap.appendChild(el(`
    <div class="stat-grid">
      <div class="stat-box red"><div class="val mono">${st.open_incidents}</div><div class="lbl">بلاغات مفتوحة</div></div>
      <div class="stat-box amber"><div class="val mono">${st.pending_detainees}</div><div class="lbl">قيد الاحتجاز حاليًا</div></div>
      <div class="stat-box teal"><div class="val mono">${st.today_logs}</div><div class="lbl">تسجيلات اليوم</div></div>
      <div class="stat-box steel"><div class="val mono">${st.week_incidents}</div><div class="lbl">بلاغات هذا الأسبوع</div></div>
    </div>
  `));

  const card = el('<div class="card"></div>');
  card.appendChild(el('<div class="field"><label>البلاغات حسب درجة الخطورة</label></div>'));
  const total = st.total_incidents || 1;
  [["critical", "var(--red)"], ["medium", "var(--amber)"], ["low", "var(--teal)"]].forEach(([sev, color]) => {
    const count = st.incidents_by_severity[sev] || 0;
    card.appendChild(el(`
      <div class="bar-row">
        <div class="lbl">${SEV_LABEL[sev]}</div>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.round(count / total * 100)}%; background:${color};"></div></div>
        <div class="count">${count}</div>
      </div>`));
  });
  wrap.appendChild(card);

  const card2 = el('<div class="card"></div>');
  card2.appendChild(el('<div class="field"><label>حالة الموقوفين</label></div>'));
  const totalDet = (st.detainees_by_status.pending + st.detainees_by_status.handed) || 1;
  [["pending", "قيد الاحتجاز", "var(--amber)"], ["handed", "تم التسليم", "var(--teal)"]].forEach(([k, lbl, color]) => {
    const count = st.detainees_by_status[k] || 0;
    card2.appendChild(el(`
      <div class="bar-row">
        <div class="lbl">${lbl}</div>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.round(count / totalDet * 100)}%; background:${color};"></div></div>
        <div class="count">${count}</div>
      </div>`));
  });
  wrap.appendChild(card2);

  wrap.appendChild(el(`
    <div class="card" style="text-align:center;">
      <div class="field" style="margin-bottom:4px;"><label style="margin-bottom:2px;">المهام السرية</label></div>
      <div style="font-size:12px; color:var(--text-soft);">العدد محجوب — افتح تبويب «مهام سرية» وأدخل الرمز للاطلاع</div>
    </div>
  `));
  return wrap;
}

/* ---- سجل الأحوال ---- */
function renderStatusLog() {
  const wrap = el("<div></div>");
  wrap.appendChild(el('<div class="section-title"><span class="tag">١</span> سجل الأحوال</div>'));

  const card = el('<div class="card"></div>');
  card.appendChild(el(`
    <div class="row3">
      <div class="field"><label>التاريخ</label><input type="date" id="s-date" value="${todayStr()}"></div>
      <div class="field"><label>الوقت</label><input type="text" id="s-time" value="${nowTimeStr()}"></div>
      <div class="field"><label>الوردية</label>
        <select id="s-shift"><option>صباحية</option><option>مسائية</option><option>ليلية</option></select>
      </div>
    </div>
    `));
  card.appendChild(el(`
    <div class="row2">
      <div class="field"><label>الضابط المناوب</label><input type="text" id="s-supervisor" placeholder="الضابط المناوب"></div>
      <div class="field"><label>عدد الموظفين</label><input type="number" id="s-empcount" placeholder="0" min="0"></div>
    </div>`));
  card.appendChild(el('<div class="field"><label>عدد البلاغات الواردة</label><input type="number" id="s-reports" placeholder="0" min="0"></div>'));
  card.appendChild(el('<div class="field"><label>موجز البلاغات</label><textarea id="s-notes" placeholder="وصف الوضع العام خلال الوردية..."></textarea></div>'));
  card.appendChild(el('<div class="field"><label>المهام المنجزة</label><textarea id="s-tasks" placeholder="ما أُنجز خلال الوردية: جولات، تسليمات، صيانة..."></textarea></div>'));
  card.appendChild(el('<div class="field"><label>ملاحظات من قبل الرئيس</label><textarea id="s-chief" placeholder="ملاحظات إضافية من المسؤول الأعلى..."></textarea></div>'));
  const saveBtn = el('<button class="primary-btn">حفظ التسجيل</button>');
  const msg = el('<div class="status-msg"></div>');
  card.appendChild(saveBtn); card.appendChild(msg);
  saveBtn.addEventListener("click", async () => {
    const body = {
      log_date: card.querySelector("#s-date").value,
      log_time: card.querySelector("#s-time").value.trim(),
      shift: card.querySelector("#s-shift").value,
      supervisor: card.querySelector("#s-supervisor").value.trim(),
      employee_count: parseInt(card.querySelector("#s-empcount").value) || 0,
      reports_count: parseInt(card.querySelector("#s-reports").value) || 0,
      notes: card.querySelector("#s-notes").value.trim(),
      tasks_done: card.querySelector("#s-tasks").value.trim(),
      chief_notes: card.querySelector("#s-chief").value.trim(),
    };
    saveBtn.disabled = true; saveBtn.textContent = "جارٍ الحفظ...";
    try {
      await api("/api/status-logs", { method: "POST", body: JSON.stringify(body) });
      msg.textContent = "✓ تم الحفظ في قاعدة البيانات";
      setTimeout(loadAll, 400);
    } catch (e) { showToast(e.message); saveBtn.disabled = false; saveBtn.textContent = "حفظ التسجيل"; }
  });
  wrap.appendChild(card);

  wrap.appendChild(el('<div class="section-title" style="margin-top:6px;"><span class="tag">سجل</span> آخر التسجيلات</div>'));
  const sb = el(`<div class="search-box"><input type="search" placeholder="بحث بالتاريخ أو الضابط أو الموجز..." value="${esc(state.statusSearch)}"></div>`);
  let timer;
  sb.querySelector("input").addEventListener("input", e => {
    clearTimeout(timer);
    timer = setTimeout(() => { state.statusSearch = e.target.value.trim(); loadAll(); }, 350);
  });
  wrap.appendChild(sb);

  if (state.loading) { for (let k = 0; k < 3; k++) wrap.appendChild(el('<div class="skel"></div>')); return wrap; }
  if (state.statusLogs.length === 0) { wrap.appendChild(el('<div class="empty"><span class="big">📭</span>لا توجد تسجيلات مطابقة</div>')); return wrap; }

  state.statusLogs.forEach(s => {
    const c = el(`
      <div class="entry-card expandable" role="button" tabindex="0" aria-expanded="false">
        <div class="entry-head"><span class="who">${esc(s.recorded_by_name)}</span><span class="when mono">${esc(s.log_date)} ${esc(s.log_time || "")} · ${esc(s.shift)}</span></div>
        ${s.supervisor ? `<div class="entry-meta">👤 الضابط المناوب: ${esc(s.supervisor)}</div>` : ""}
        <div class="entry-meta">👥 الموظفون: ${s.employee_count || 0} · 🚨 البلاغات: ${s.reports_count || 0}</div>
        ${s.notes ? `<div class="entry-body clamp" style="margin-top:5px;">${esc(s.notes)}</div>` : ""}
        <div class="more-details">
          ${s.tasks_done ? `<div class="detail-block"><div class="detail-lbl">✅ المهام المنجزة</div><div class="entry-body">${esc(s.tasks_done)}</div></div>` : ""}
          ${s.chief_notes ? `<div class="detail-block"><div class="detail-lbl">📝 ملاحظات الرئيس</div><div class="entry-body">${esc(s.chief_notes)}</div></div>` : ""}
          <div class="detail-block"><div class="detail-lbl">ℹ️ بيانات التسجيل</div>
            <div class="entry-meta">رقم التسجيل: #${s.id} · سجّله: ${esc(s.recorded_by_name)} · أُدخل في: ${fmtDateTime(s.created_at)}</div>
          </div>
        </div>
        <div class="expand-hint">اضغط لعرض التفاصيل ▾</div>
      </div>`);
    c.addEventListener("click", () => {
      const open = c.classList.toggle("open");
      c.setAttribute("aria-expanded", open);
      c.querySelector(".expand-hint").textContent = open ? "إخفاء التفاصيل ▴" : "اضغط لعرض التفاصيل ▾";
    });
    c.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); c.click(); } });
    wrap.appendChild(c);
  });
  return wrap;
}

/* ---- البلاغات ---- */
function renderIncidents() {
  const wrap = el("<div></div>");
  wrap.appendChild(el('<div class="section-title"><span class="tag">٢</span> البلاغات الهامة</div>'));

  const card = el('<div class="card"></div>');
  card.appendChild(el('<div class="field"><label>عنوان البلاغ</label><input type="text" id="i-title" placeholder="وصف مختصر للبلاغ"></div>'));
  card.appendChild(el(`
    <div class="row2">
      <div class="field"><label>درجة الخطورة</label>
        <select id="i-sev"><option value="low">منخفضة</option><option value="medium">متوسطة</option><option value="critical">حرجة</option></select>
      </div>
      <div class="field"><label>الموقع</label><input type="text" id="i-loc" placeholder="مكان الحادثة"></div>
    </div>`));
  card.appendChild(el('<div class="field"><label>التفاصيل</label><textarea id="i-desc" placeholder="تفاصيل البلاغ..."></textarea></div>'));
  const saveBtn = el('<button class="primary-btn danger">تسجيل البلاغ</button>');
  const msg = el('<div class="status-msg"></div>');
  card.appendChild(saveBtn); card.appendChild(msg);
  saveBtn.addEventListener("click", async () => {
    const body = {
      title: card.querySelector("#i-title").value.trim(),
      severity: card.querySelector("#i-sev").value,
      location: card.querySelector("#i-loc").value.trim(),
      description: card.querySelector("#i-desc").value.trim(),
    };
    saveBtn.disabled = true; saveBtn.textContent = "جارٍ التسجيل...";
    try {
      await api("/api/incidents", { method: "POST", body: JSON.stringify(body) });
      msg.textContent = "✓ تم تسجيل البلاغ"; setTimeout(loadAll, 400);
    } catch (e) { showToast(e.message); saveBtn.disabled = false; saveBtn.textContent = "تسجيل البلاغ"; }
  });
  wrap.appendChild(card);

  wrap.appendChild(el('<div class="section-title" style="margin-top:6px;"><span class="tag">سجل</span> البلاغات المسجلة</div>'));
  const fb = el('<div class="filterbar"></div>');
  [["all", "الكل"], ["open", "مفتوحة"], ["critical", "حرجة"]].forEach(([k, l]) => {
    const chip = el(`<div class="chip ${state.incidentFilter === k ? "active" : ""}" role="button" tabindex="0">${l}</div>`);
    chip.addEventListener("click", () => { state.incidentFilter = k; loadAll(); });
    fb.appendChild(chip);
  });
  wrap.appendChild(fb);

  if (state.loading) { for (let k = 0; k < 3; k++) wrap.appendChild(el('<div class="skel"></div>')); return wrap; }
  if (state.incidents.length === 0) { wrap.appendChild(el('<div class="empty"><span class="big">📭</span>لا توجد بلاغات</div>')); return wrap; }

  state.incidents.forEach(i => {
    const c = el(`
      <div class="entry-card">
        <div class="entry-head"><span class="who">${esc(i.title)}</span><span class="when mono">${fmtDateTime(i.created_at)}</span></div>
        <div>
          <span class="sev-pill ${i.severity}">${SEV_LABEL[i.severity]}</span>
          <span class="sev-pill ${i.status}">${INC_STATUS[i.status]}</span>
        </div>
        ${i.location ? `<div class="entry-meta" style="margin-top:6px;">📍 ${esc(i.location)}</div>` : ""}
        ${i.description ? `<div class="entry-body" style="margin-top:5px;">${esc(i.description)}</div>` : ""}
        <div class="entry-meta">سجّله: ${esc(i.recorded_by_name)}${i.closed_by_name ? " · أغلقه: " + esc(i.closed_by_name) : ""}</div>
      </div>`);
    if (i.status === "open") {
      const btn = el('<button class="primary-btn teal" style="margin-top:8px;">إغلاق البلاغ</button>');
      btn.addEventListener("click", async () => {
        try { await api(`/api/incidents/${i.id}/close`, { method: "POST" }); showToast("تم إغلاق البلاغ"); loadAll(); }
        catch (e) { showToast(e.message); }
      });
      c.appendChild(btn);
    }
    wrap.appendChild(c);
  });
  return wrap;
}

/* ---- الموقوفون ---- */
function renderDetainees() {
  const wrap = el("<div></div>");
  wrap.appendChild(el('<div class="section-title"><span class="tag">٣</span> سجل الموقوفين</div>'));

  const card = el('<div class="card"></div>');
  card.appendChild(el(`
    <div class="row2">
      <div class="field"><label>الاسم / الوصف</label><input type="text" id="d-name" placeholder="اسم أو وصف الشخص"></div>
      <div class="field"><label>وقت الاحتجاز</label><input type="text" id="d-time" value="${nowTimeStr()}"></div>
    </div>
    `));
  card.appendChild(el(`
    <div class="row2">
      <div class="field"><label>سبب الاحتجاز</label><input type="text" id="d-reason" placeholder="مثال: محاولة تعدٍ"></div>
      <div class="field"><label>الموقع</label><input type="text" id="d-loc" placeholder="مكان الحادثة"></div>
    </div>`));
  card.appendChild(el(`
    <div class="row2">
      <div class="field"><label>العنبر / الجناح</label><input type="text" id="d-ward" placeholder="مثال: عنبر A"></div>
      <div class="field"><label>صور المتهم (حتى 4)</label><input type="file" id="d-photos" accept="image/jpeg,image/png,image/webp" multiple></div>
    </div>`));
  card.appendChild(el('<div class="photo-hint" id="d-photo-hint"></div>'));
  card.appendChild(el('<div class="field"><label>ملاحظات</label><textarea id="d-notes" placeholder="تفاصيل إضافية..."></textarea></div>'));
  card.querySelector("#d-photos").addEventListener("change", e => {
    const n = e.target.files.length;
    card.querySelector("#d-photo-hint").textContent = n ? `📷 ${n} صورة محددة` : "";
  });
  const saveBtn = el('<button class="primary-btn">تسجيل الحالة</button>');
  const msg = el('<div class="status-msg"></div>');
  card.appendChild(saveBtn); card.appendChild(msg);
  saveBtn.addEventListener("click", async () => {
    const fd = new FormData();
    fd.append("name", card.querySelector("#d-name").value.trim());
    fd.append("time_in", card.querySelector("#d-time").value.trim());
    fd.append("reason", card.querySelector("#d-reason").value.trim());
    fd.append("ward", card.querySelector("#d-ward").value.trim());
    fd.append("location", card.querySelector("#d-loc").value.trim());
    fd.append("notes", card.querySelector("#d-notes").value.trim());
    for (const f of card.querySelector("#d-photos").files) fd.append("photos", f);
    saveBtn.disabled = true; saveBtn.textContent = "جارٍ الحفظ...";
    try {
      await api("/api/detainees", { method: "POST", body: fd });
      msg.textContent = "✓ تم التسجيل"; setTimeout(loadAll, 400);
    } catch (e) { showToast(e.message); saveBtn.disabled = false; saveBtn.textContent = "تسجيل الحالة"; }
  });
  wrap.appendChild(card);

  wrap.appendChild(el('<div class="section-title" style="margin-top:6px;"><span class="tag">سجل</span> الحالات المسجّلة</div>'));
  if (state.loading) { for (let k = 0; k < 3; k++) wrap.appendChild(el('<div class="skel"></div>')); return wrap; }
  if (state.detainees.length === 0) { wrap.appendChild(el('<div class="empty"><span class="big">📭</span>لا توجد حالات مسجّلة</div>')); return wrap; }

  const fullAccess = state.detaineesFullAccess;
  if (!fullAccess) wrap.appendChild(el('<div class="entry-meta" style="margin:-6px 2px 10px;">🔒 التفاصيل الكاملة والصور تظهر لحساب المدير فقط</div>'));
  state.detainees.forEach(d => {
    const photosHtml = (fullAccess && d.photos && d.photos.length)
      ? `<div class="photo-strip">${d.photos.map(p => `<a href="/media/${encodeURIComponent(p)}?t=${encodeURIComponent(state.token)}" target="_blank"><img src="/media/${encodeURIComponent(p)}?t=${encodeURIComponent(state.token)}" alt="صورة المتهم" loading="lazy"></a>`).join("")}</div>` : "";
    const c = el(`
      <div class="entry-card">
        <div class="entry-head"><span class="who">${esc(d.name || "—")}</span><span class="when mono">${fmtDateTime(d.created_at)}</span></div>
        <div>
          <span class="sev-pill ${d.status}">${DET_STATUS[d.status]}</span>
          ${d.ward ? `<span class="sev-pill medium">🏢 عنبر ${esc(d.ward)}</span>` : ""}
        </div>
        ${photosHtml}
        ${fullAccess && d.reason ? `<div class="entry-body" style="margin-top:6px;">السبب: ${esc(d.reason)}</div>` : ""}
        ${fullAccess && d.location ? `<div class="entry-meta">📍 ${esc(d.location)} — دخول: ${esc(d.time_in || "")}${d.time_out ? " · تسليم: " + esc(d.time_out) : ""}</div>` : ""}
        ${!fullAccess ? `<div class="entry-meta">دخول: ${esc(d.time_in || "")}${d.time_out ? " · تسليم: " + esc(d.time_out) : ""}</div>` : ""}
        ${fullAccess && d.notes ? `<div class="entry-body" style="margin-top:4px;">${esc(d.notes)}</div>` : ""}
        ${fullAccess ? `<div class="entry-meta">سجّله: ${esc(d.recorded_by_name)}${d.handed_by_name ? " · سلّمه: " + esc(d.handed_by_name) : ""}</div>` : ""}
      </div>`);
    if (d.status === "pending") {
      const btn = el('<button class="primary-btn teal" style="margin-top:8px;">تأكيد التسليم للجهات المختصة</button>');
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        try { await api(`/api/detainees/${d.id}/handover`, { method: "POST" }); showToast("تم تأكيد التسليم"); loadAll(); }
        catch (e) { showToast(e.message); }
      });
      c.appendChild(btn);
    }
    wrap.appendChild(c);
  });
  return wrap;
}

/* ---- المهام السرية ---- */
function renderSecret() {
  const wrap = el("<div></div>");
  if (!state.secretUnlocked) { wrap.appendChild(renderPinGate()); return wrap; }

  wrap.appendChild(el('<div class="section-title"><span class="tag">٤</span> المهام السرية</div>'));
  wrap.appendChild(el('<div class="entry-meta" style="margin:-6px 2px 12px;">القفل يُتحقق منه في الخادم — تنظيم داخلي وليس تشفيرًا للبيانات</div>'));

  const card = el('<div class="card"></div>');
  card.appendChild(el('<div class="field"><label>عنوان المهمة</label><input type="text" id="t-title" placeholder="وصف مختصر للمهمة"></div>'));
  card.appendChild(el(`
    <div class="row2">
      <div class="field"><label>المكلَّف</label><input type="text" id="t-assignee" placeholder="اسم الموظف المكلّف"></div>
      <div class="field"><label>الأولوية</label><select id="t-priority"><option>عادية</option><option>عالية</option></select></div>
    </div>`));
  card.appendChild(el('<div class="field"><label>تفاصيل المهمة</label><textarea id="t-details" placeholder="تفاصيل تخص المهمة..."></textarea></div>'));
  const saveBtn = el('<button class="primary-btn">حفظ المهمة</button>');
  const msg = el('<div class="status-msg"></div>');
  card.appendChild(saveBtn); card.appendChild(msg);
  saveBtn.addEventListener("click", async () => {
    const body = {
      title: card.querySelector("#t-title").value.trim(),
      assignee: card.querySelector("#t-assignee").value.trim(),
      priority: card.querySelector("#t-priority").value,
      details: card.querySelector("#t-details").value.trim(),
    };
    saveBtn.disabled = true; saveBtn.textContent = "جارٍ الحفظ...";
    try {
      await api("/api/secret/tasks", { method: "POST", body: JSON.stringify(body) });
      msg.textContent = "✓ تم الحفظ"; loadSecretTasks();
    } catch (e) { showToast(e.message); saveBtn.disabled = false; saveBtn.textContent = "حفظ المهمة"; }
  });
  wrap.appendChild(card);

  wrap.appendChild(el('<div class="section-title" style="margin-top:6px;"><span class="tag">سجل</span> المهام</div>'));
  if (state.secretTasks.length === 0) { wrap.appendChild(el('<div class="empty"><span class="big">📭</span>لا توجد مهام مسجّلة</div>')); return wrap; }
  state.secretTasks.forEach(t => {
    const c = el(`
      <div class="entry-card">
        <div class="entry-head"><span class="who">${esc(t.title)}</span><span class="when mono">${fmtDateTime(t.created_at)}</span></div>
        <div><span class="sev-pill ${t.status}">${TASK_STATUS[t.status]}</span>${t.priority === "عالية" ? '<span class="sev-pill critical">أولوية عالية</span>' : ""}</div>
        ${t.assignee ? `<div class="entry-meta" style="margin-top:6px;">المكلَّف: ${esc(t.assignee)}</div>` : ""}
        ${t.details ? `<div class="entry-body" style="margin-top:5px;">${esc(t.details)}</div>` : ""}
        <div class="entry-meta">سجّله: ${esc(t.recorded_by_name)}</div>
      </div>`);
    if (t.status === "open") {
      const btn = el('<button class="primary-btn teal" style="margin-top:8px;">وضع علامة منجزة</button>');
      btn.addEventListener("click", async () => {
        try { await api(`/api/secret/tasks/${t.id}/done`, { method: "POST" }); loadSecretTasks(); }
        catch (e) { showToast(e.message); }
      });
      c.appendChild(btn);
    }
    wrap.appendChild(c);
  });
  return wrap;
}

function renderPinGate() {
  const needsSetup = !state.user.has_pin;
  const wrap = el(`
    <div class="pin-screen">
      <div class="lock-ic">🔒</div>
      <h2 id="pin-title">${needsSetup ? "إنشاء رمز جديد" : "إدخال الرمز"}</h2>
      <p id="pin-sub">${needsSetup ? "أنشئ رمزًا من 4 أرقام لحماية هذا القسم" : "الرمز يُتحقق منه في الخادم"}</p>
      <div class="pin-dots"><div class="pd"></div><div class="pd"></div><div class="pd"></div><div class="pd"></div></div>
      <div class="pin-pad" id="pin-pad"></div>
    </div>
  `);
  const dots = wrap.querySelectorAll(".pd");
  const pad = wrap.querySelector("#pin-pad");
  const title = wrap.querySelector("#pin-title");
  const sub = wrap.querySelector("#pin-sub");
  let entry = "", firstEntry = null;

  const updateDots = () => dots.forEach((d, i) => d.classList.toggle("filled", i < entry.length));
  ["1","2","3","4","5","6","7","8","9","","0","⌫"].forEach(k => {
    const b = el(`<button ${k === "" ? 'style="visibility:hidden;"' : ""} aria-label="${k}">${k}</button>`);
    if (k !== "") b.addEventListener("click", () => handleKey(k));
    pad.appendChild(b);
  });

  async function handleKey(k) {
    if (k === "⌫") { entry = entry.slice(0, -1); updateDots(); return; }
    if (entry.length >= 4) return;
    entry += k; updateDots();
    if (entry.length < 4) return;

    if (needsSetup) {
      if (firstEntry === null) {
        firstEntry = entry; entry = ""; updateDots();
        title.textContent = "تأكيد الرمز"; sub.textContent = "أدخل الرمز مرة أخرى للتأكيد";
        return;
      }
      if (firstEntry !== entry) {
        showToast("الرمزان غير متطابقين، حاول مجددًا");
        firstEntry = null; entry = ""; updateDots();
        title.textContent = "إنشاء رمز جديد"; sub.textContent = "أنشئ رمزًا من 4 أرقام لحماية هذا القسم";
        return;
      }
      try {
        await api("/api/secret/pin", { method: "POST", body: JSON.stringify({ pin: entry }) });
        state.user.has_pin = true; state.secretUnlocked = true;
        loadSecretTasks();
      } catch (e) { showToast(e.message); entry = ""; updateDots(); }
      return;
    }

    try {
      await api("/api/secret/unlock", { method: "POST", body: JSON.stringify({ pin: entry }) });
      state.secretUnlocked = true;
      loadSecretTasks();
    } catch (e) { showToast(e.message); entry = ""; updateDots(); }
  }
  return wrap;
}


/* ---- لوحة التحكم: إدارة المستخدمين ---- */
async function loadUsers() {
  try { const r = await api("/api/admin/users"); state.users = r.items; render(); }
  catch (e) { showToast(e.message); }
}

function renderAdmin() {
  const wrap = el("<div></div>");
  wrap.appendChild(el('<div class="section-title"><span class="tag">لوحة التحكم</span> إدارة المستخدمين</div>'));

  const card = el('<div class="card"></div>');
  card.appendChild(el(`
    <div class="row2">
      <div class="field"><label>الاسم الكامل</label><input type="text" id="u-name" placeholder="مثال: خالد سالم"></div>
      <div class="field"><label>اسم المستخدم</label><input type="text" id="u-user" placeholder="username" dir="ltr" style="text-align:right;"></div>
    </div>`));
  card.appendChild(el(`
    <div class="row2">
      <div class="field"><label>كلمة المرور</label><input type="password" id="u-pass" placeholder="6 أحرف على الأقل"></div>
      <div class="field"><label>الصلاحية</label><select id="u-role"><option value="officer">موظف</option><option value="admin">مدير</option></select></div>
    </div>`));
  const addBtn = el('<button class="primary-btn">إنشاء المستخدم</button>');
  const msg = el('<div class="status-msg"></div>');
  card.appendChild(addBtn); card.appendChild(msg);
  addBtn.addEventListener("click", async () => {
    const body = {
      full_name: card.querySelector("#u-name").value.trim(),
      username: card.querySelector("#u-user").value.trim(),
      password: card.querySelector("#u-pass").value,
      role: card.querySelector("#u-role").value,
    };
    addBtn.disabled = true; addBtn.textContent = "جارٍ الإنشاء...";
    try {
      await api("/api/admin/users", { method: "POST", body: JSON.stringify(body) });
      msg.textContent = "✓ تم إنشاء المستخدم";
      card.querySelectorAll("input").forEach(i => i.value = "");
      loadUsers();
    } catch (e) { showToast(e.message); }
    addBtn.disabled = false; addBtn.textContent = "إنشاء المستخدم";
  });
  wrap.appendChild(card);

  wrap.appendChild(el('<div class="section-title" style="margin-top:6px;"><span class="tag">سجل</span> المستخدمون المسجّلون</div>'));
  (state.users || []).forEach(u => {
    const isSelf = u.id === state.user.id;
    const c = el(`
      <div class="entry-card">
        <div class="entry-head">
          <span class="who">${esc(u.full_name)} ${isSelf ? '<span class="sev-pill low">أنت</span>' : ""}</span>
          <span class="when mono">${fmtDateTime(u.created_at)}</span>
        </div>
        <div class="entry-meta">اسم المستخدم: <span class="mono">${esc(u.username)}</span> · الصلاحية: ${u.role === "admin" ? "مدير" : "موظف"}</div>
        <div class="admin-actions"></div>
      </div>`);
    const actions = c.querySelector(".admin-actions");
    const resetBtn = el('<button class="primary-btn ghost" style="width:auto; padding:8px 14px; font-size:12px;">تغيير كلمة المرور</button>');
    resetBtn.addEventListener("click", async () => {
      const p = prompt("كلمة المرور الجديدة لـ " + u.username + " (6 أحرف على الأقل):");
      if (!p) return;
      try { await api(`/api/admin/users/${u.id}/password`, { method: "POST", body: JSON.stringify({ password: p }) }); showToast("تم تغيير كلمة المرور"); }
      catch (e) { showToast(e.message); }
    });
    actions.appendChild(resetBtn);
    if (!isSelf) {
      const delBtn = el('<button class="primary-btn danger" style="width:auto; padding:8px 14px; font-size:12px;">حذف</button>');
      delBtn.addEventListener("click", async () => {
        if (!confirm("حذف المستخدم " + u.username + "؟")) return;
        try { await api(`/api/admin/users/${u.id}`, { method: "DELETE" }); showToast("تم الحذف"); loadUsers(); }
        catch (e) { showToast(e.message); }
      });
      actions.appendChild(delBtn);
    }
    wrap.appendChild(c);
  });
  return wrap;
}

/* ---- الساعة الحية ---- */
setInterval(() => {
  document.querySelectorAll("[data-clock]").forEach(n => { n.textContent = nowTimeStr(); });
}, 1000);

/* ---- تهيئة ---- */
(async () => {
  if (state.token) {
    try {
      const r = await api("/api/auth/me");
      state.user = r.user; state.secretUnlocked = r.secret_unlocked;
      render(); loadAll();
      return;
    } catch (e) { logoutLocal(); }
  }
  render();
})();
