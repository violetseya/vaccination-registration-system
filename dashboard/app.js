const state = {
  view: "overview",
  meta: {},
  rows: [],
  total: 0,
  search: "",
  page: 1,
  pageSize: 9,
  navigationToken: 0,
  listRequestToken: 0,
  user: null,
};

const root = document.getElementById("main-content");
const modalHost = document.getElementById("modal-host");
const toast = document.getElementById("toast");
const breadcrumb = document.getElementById("breadcrumb-current");
const connectionStatus = document.getElementById("connection-status");
const appShell = document.querySelector(".app-shell");
const loginScreen = document.getElementById("login-screen");
const loginError = document.getElementById("login-error");

const columns = {
  recipients: [
    ["recipient_id", "编号"], ["full_name", "姓名"], ["document_type", "证件类型"],
    ["document_no", "证件号码"], ["birth_date", "出生日期"], ["gender", "性别"],
    ["contact_phone", "联系电话"],
  ],
  vaccines: [
    ["vaccine_id", "编号"], ["vaccine_name", "疫苗名称"], ["manufacturer", "生产企业"],
    ["vaccine_type", "疫苗类型"], ["approval_no", "批准文号"],
    ["standard_doses", "标准剂次"], ["status", "状态"],
  ],
  vaccination_sites: [
    ["site_id", "编号"], ["site_name", "接种点名称"], ["district", "所属区县"],
    ["address", "详细地址"], ["contact_phone", "联系电话"], ["status", "状态"],
  ],
  vaccination_records: [
    ["record_id", "编号"], ["recipient_name", "接种人"], ["vaccine_name", "疫苗"],
    ["site_name", "接种点"], ["dose_no", "剂次"], ["batch_no", "疫苗批号"],
    ["vaccinated_at", "接种时间"], ["vaccinator_name", "接种人员"],
  ],
  staff: [
    ["staff_id", "编号"], ["username", "登录账号"], ["full_name", "姓名"],
    ["role", "角色"], ["status", "账号状态"],
  ],
};

const fkLookups = {
  recipient_id: "recipients",
  vaccine_id: "vaccines",
  site_id: "vaccination_sites",
};
const fkDisplayLabels = { recipient_id: "接种人", vaccine_id: "疫苗", site_id: "接种点" };
let formCleanup = null;
let pendingRecordDraft = null;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    cache: "no-store",
    ...options,
    headers: options.body ? { "Content-Type": "application/json", ...(options.headers || {}) } : (options.headers || {}),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && path !== "/api/login" && path !== "/api/me") showLogin("登录已失效，请重新登录");
    throw new Error(payload.error || `请求失败（${response.status}）`);
  }
  return payload;
}

function showLogin(message = "") {
  state.user = null;
  ++state.navigationToken;
  closeModal();
  appShell.hidden = true;
  loginScreen.hidden = false;
  loginError.textContent = message;
  document.getElementById("login-password").value = "";
  document.getElementById("login-username").focus();
}

async function enterDashboard(user) {
  state.user = user;
  const payload = await request("/api/meta");
  state.meta = Object.fromEntries(payload.tables.map((table) => [table.name, table]));
  document.getElementById("staff-nav").hidden = user.role !== "管理员";
  document.getElementById("current-user").textContent = `${user.full_name} · ${user.role}`;
  loginScreen.hidden = true;
  appShell.hidden = false;
  await navigate("overview");
}

function canAdd(table) {
  if (!state.user) return false;
  if (table === "staff") return state.user.role === "管理员";
  if (table === "vaccination_records") return state.user.role === "接种员";
  if (table === "recipients") return ["管理员", "接种员"].includes(state.user.role);
  return state.user.role === "管理员";
}

function canEdit(table, row) {
  return canAdd(table) && (table !== "vaccination_records" || row.vaccinator_id === state.user.staff_id);
}

let toastTimer;
function notify(message, isError = false) {
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("visible"), 3600);
}

function setConnection(connected) {
  connectionStatus.classList.toggle("offline", !connected);
  connectionStatus.innerHTML = connected ? "<i></i>本地 SQLite 已连接" : "<i></i>连接失败";
}

async function checkConnection() {
  try {
    const payload = await request("/api/health");
    setConnection(true);
    return payload;
  } catch (error) {
    setConnection(false);
    throw error;
  }
}

function setNavigation(view) {
  document.querySelectorAll(".nav-item").forEach((item) => {
    item.classList.toggle("active", item.dataset.view === view);
  });
  breadcrumb.textContent = view === "overview" ? "系统首页" : view === "statistics" ? "统计汇总" : `${state.meta[view]?.label || "数据"}管理`;
}

function errorPage(message) {
  root.innerHTML = `<div class="error-state"><strong>页面暂时无法加载</strong><div>${escapeHtml(message)}</div><button type="button" class="button button-primary" data-action="refresh" style="margin-top:20px">重试</button></div>`;
}

async function navigate(view, options = {}) {
  const token = ++state.navigationToken;
  ++state.listRequestToken;
  state.view = view;
  state.search = options.search ?? "";
  state.page = options.page ?? 1;
  setNavigation(view);
  root.innerHTML = '<div class="loading-state">正在读取接种登记数据…</div>';
  try {
    if (view === "overview") {
      const [overview, stats] = await Promise.all([
        request("/api/overview"), request("/api/stats/vaccines"),
      ]);
      if (token !== state.navigationToken) return;
      renderOverview(overview, stats.rows);
    } else if (view === "statistics") {
      const payload = await request("/api/stats/vaccines");
      if (token !== state.navigationToken) return;
      renderStatistics(payload.rows);
    } else if (state.meta[view]) {
      renderTable(view);
      await loadTablePage(view);
      if (token !== state.navigationToken) return;
    } else {
      throw new Error("未知页面");
    }
    setConnection(true);
  } catch (error) {
    if (token !== state.navigationToken) return;
    setConnection(false);
    errorPage(error.message);
  }
}

async function refreshAfterMutation(table, mode, previous) {
  if (previous.view !== table) {
    await navigate(previous.view, { search: previous.search, page: previous.page });
    return;
  }
  await navigate(table, {
    search: mode === "add" ? "" : previous.search,
    page: mode === "add" ? 1 : previous.page,
  });
  if (mode === "add" && table !== "vaccination_records") {
    const lastPage = Math.max(1, Math.ceil(state.total / state.pageSize));
    if (lastPage !== 1) { state.page = lastPage; await loadTablePage(table); }
  }
}

async function loadTablePage(table) {
  const token = ++state.listRequestToken;
  const params = new URLSearchParams({
    q: state.search, page: String(state.page), page_size: String(state.pageSize),
  });
  const payload = await request(`/api/records/${table}?${params}`);
  if (token !== state.listRequestToken || state.view !== table) return;
  state.rows = payload.records;
  state.total = payload.total;
  state.page = payload.page;
  renderTableRows(table);
}

async function refreshTablePage(table) {
  try { await loadTablePage(table); }
  catch (error) { if (state.view === table) notify(error.message, true); }
}

const metricIcons = {
  person: '<circle cx="12" cy="7.5" r="3.5"/><path d="M5.5 20v-1.5a6.5 6.5 0 0 1 13 0V20"/>',
  vaccine: '<path d="M9 3.5h6M10 3.5v3h4v-3M8 6.5h8v13a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2v-13ZM10.5 12h3M12 10.5v3"/>',
  site: '<path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2.5"/>',
  record: '<rect x="5.5" y="4.5" width="13" height="16" rx="2"/><path d="M9 4.5v-2h6v2M9 11h6M9 15h6"/>',
};

function metricCard(label, count, note, color, icon) {
  return `<article class="metric-card ${color}"><div class="metric-top"><span>${escapeHtml(label)}</span><span class="metric-icon" aria-hidden="true"><svg viewBox="0 0 24 24">${metricIcons[icon]}</svg></span></div><strong>${count}</strong><small>${escapeHtml(note)}</small></article>`;
}

function rankList(rows, limit = rows.length) {
  const shown = rows.slice(0, limit);
  if (!shown.length) return '<div class="empty-state"><strong>暂无统计数据</strong>录入疫苗后即可查看。</div>';
  const maximum = Math.max(1, ...rows.map((row) => row.vaccination_count));
  return shown.map((row, index) => {
    const percentage = Math.max(row.vaccination_count ? 6 : 0, Math.round(row.vaccination_count / maximum * 100));
    return `<div class="rank-row"><span class="rank-number">${index + 1}</span><div><div class="rank-name"><span>${escapeHtml(row.vaccine_name)}</span><small>${row.recipient_count} 人</small></div><div class="bar-track"><div class="bar-fill" style="--bar-width:${percentage}%"></div></div></div><strong class="rank-value">${row.vaccination_count}</strong></div>`;
  }).join("");
}

function renderOverview(overview, stats) {
  const c = overview.counts;
  const recent = overview.recent_records;
  root.innerHTML = `
    <section class="hero">
      <div class="hero-copy"><div class="eyebrow">IMMUNIZATION WORKSPACE</div><h1>接种工作台</h1></div>
      <div class="hero-actions">${canAdd("vaccination_records") ? '<button type="button" class="button button-light" data-action="add" data-table="vaccination_records">新增接种记录</button>' : '<button type="button" class="button button-light" data-view="vaccination_records">查看接种记录</button>'}<button type="button" class="button button-outline" data-view="statistics">查看统计汇总</button></div>
    </section>
    <section class="panel record-shortcuts overview-shortcuts" aria-label="基础资料快捷入口"><div><strong>常用快捷入口</strong></div><div class="record-shortcut-actions"><div class="shortcut-pair"><button type="button" class="button button-outline button-small" data-action="quick-add" data-table="recipients">＋ 新增接种人</button><button type="button" class="button button-outline button-small" data-view="recipients">接种人管理</button></div><div class="shortcut-pair"><button type="button" class="button button-outline button-small" data-action="quick-add" data-table="vaccines">＋ 新增疫苗</button><button type="button" class="button button-outline button-small" data-view="vaccines">疫苗管理</button></div><div class="shortcut-pair"><button type="button" class="button button-outline button-small" data-action="quick-add" data-table="vaccination_sites">＋ 新增接种点</button><button type="button" class="button button-outline button-small" data-view="vaccination_sites">接种点管理</button></div></div></section>
    <section class="metrics" aria-label="数据库概况">
      ${metricCard("接种人数", c.recipients, "接种人档案", "blue", "person")}
      ${metricCard("疫苗种类", c.vaccines, "疫苗产品资料", "teal", "vaccine")}
      ${metricCard("接种点数", c.vaccination_sites, "可管理接种点", "violet", "site")}
      ${metricCard("接种记录", c.vaccination_records, "已登记接种剂次", "orange", "record")}
    </section>
    <section class="section-grid">
      <div class="panel"><div class="panel-header"><div class="panel-title"><h2>最近接种记录</h2></div><button type="button" class="text-button" data-view="vaccination_records">查看全部</button></div>
        <div class="table-scroll"><table class="data-table"><thead><tr><th>接种人</th><th>疫苗</th><th>接种点</th><th>剂次</th><th>时间</th></tr></thead><tbody>
          ${recent.length ? recent.map((row) => `<tr><td class="cell-strong">${escapeHtml(row.recipient_name)}</td><td>${escapeHtml(row.vaccine_name)}</td><td>${escapeHtml(row.site_name)}</td><td><span class="dose-pill">第 ${row.dose_no} 剂</span></td><td class="cell-muted">${escapeHtml(row.vaccinated_at)}</td></tr>`).join("") : '<tr><td colspan="5" class="empty-state">暂无接种记录</td></tr>'}
        </tbody></table></div>
      </div>
      <div class="panel"><div class="panel-header"><div class="panel-title"><h2>疫苗接种排行</h2></div><button type="button" class="text-button" data-view="statistics">完整排行</button></div><div class="rank-list">${rankList(stats, 5)}</div></div>
    </section>
  `;
  root.querySelectorAll('[data-action="quick-add"]').forEach((button) => { button.hidden = !canAdd(button.dataset.table); });
}

function cellHtml(key, value) {
  if (key === "status") return `<span class="pill ${value === "停用" ? "inactive" : ""}">${escapeHtml(value)}</span>`;
  if (key === "dose_no") return `<span class="dose-pill">第 ${escapeHtml(value)} 剂</span>`;
  if (key.endsWith("_id")) return `<span class="cell-strong">${escapeHtml(value)}</span>`;
  return escapeHtml(value);
}

function renderTable(table) {
  const spec = state.meta[table];
  root.innerHTML = `
    <div class="section-heading"><div class="section-title"><div class="eyebrow">DATA MANAGEMENT</div><h1>${escapeHtml(spec.label)}管理</h1></div><div class="section-actions"><button type="button" class="button button-outline" data-action="refresh">刷新列表</button>${canAdd(table) ? `<button type="button" class="button button-primary" data-action="add" data-table="${table}">新增${escapeHtml(spec.label)}</button>` : ""}</div></div>
    ${table === "vaccination_records" ? `<section class="panel record-shortcuts" aria-label="登记所需资料快捷入口"><div><strong>登记所需资料</strong></div><div class="record-shortcut-actions"><div class="shortcut-pair"><button type="button" class="button button-outline button-small" data-view="recipients">接种人管理</button><button type="button" class="button button-outline button-small" data-action="quick-add" data-table="recipients">＋ 新增接种人</button></div><div class="shortcut-pair"><button type="button" class="button button-outline button-small" data-view="vaccines">疫苗管理</button><button type="button" class="button button-outline button-small" data-action="quick-add" data-table="vaccines">＋ 新增疫苗</button></div><div class="shortcut-pair"><button type="button" class="button button-outline button-small" data-view="vaccination_sites">接种点管理</button><button type="button" class="button button-outline button-small" data-action="quick-add" data-table="vaccination_sites">＋ 新增接种点</button></div></div></section>` : ""}
    <section class="panel data-panel"><div class="table-toolbar"><label class="search-field"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg><input id="table-search" type="search" value="${escapeHtml(state.search)}" placeholder="搜索当前数据表" aria-label="搜索${escapeHtml(spec.label)}" maxlength="80"></label><span class="toolbar-count" id="table-count"></span></div><div id="table-content"><div class="loading-state">正在查询数据…</div></div></section>
  `;
  root.querySelectorAll('[data-action="quick-add"]').forEach((button) => { button.hidden = !canAdd(button.dataset.table); });
  let searchTimer;
  document.getElementById("table-search").addEventListener("input", (event) => {
    state.search = event.target.value.trim().toLocaleLowerCase();
    state.page = 1;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { if (state.view === table) refreshTablePage(table); }, 200);
  });
}

function renderTableRows(table) {
  const spec = state.meta[table];
  const rows = state.rows;
  const pageCount = Math.max(1, Math.ceil(state.total / state.pageSize));
  document.getElementById("table-count").textContent = `共 ${state.total} 条${state.search ? "匹配记录" : "记录"}`;
  const tableHeaders = columns[table].map(([, title]) => `<th>${escapeHtml(title)}</th>`).join("");
  const body = rows.length ? rows.map((row) => {
    const id = row[spec.pk];
    const cells = columns[table].map(([key]) => `<td title="${escapeHtml(row[key])}">${cellHtml(key, row[key])}</td>`).join("");
    const readonlyNote = table === "vaccination_records" && !canEdit(table, row)
      ? '<span class="cell-muted" title="只有登记这条记录的接种员可以编辑或删除">仅可查看</span>' : "";
    return `<tr>${cells}<td><div class="cell-actions"><button type="button" class="text-button" data-action="detail" data-table="${table}" data-id="${id}">查看</button>${canEdit(table, row) ? `<button type="button" class="text-button" data-action="edit" data-table="${table}" data-id="${id}">编辑</button><button type="button" class="text-button danger" data-action="delete" data-table="${table}" data-id="${id}">删除</button>` : readonlyNote}</div></td></tr>`;
  }).join("") : `<tr><td colspan="${columns[table].length + 1}"><div class="empty-state"><strong>${state.search ? "没有匹配结果" : `暂无${escapeHtml(spec.label)}数据`}</strong>${state.search ? "换一个关键词再试。" : "可使用右上角按钮新增。"}</div></td></tr>`;
  const recordColumns = table === "vaccination_records"
    ? `<colgroup>${[6, 10, 13, 13, 7, 12, 15, 11, 13].map((width) => `<col style="width:${width}%">`).join("")}</colgroup>` : "";
  document.getElementById("table-content").innerHTML = `
    <div class="table-scroll"><table class="data-table${table === "vaccination_records" ? " record-table" : ""}">${recordColumns}<thead><tr>${tableHeaders}<th>操作</th></tr></thead><tbody>${body}</tbody></table></div>
    <div class="pagination"><span>第 ${state.page} / ${pageCount} 页</span><div class="pagination-buttons"><button type="button" data-action="prev" ${state.page <= 1 ? "disabled" : ""}>上一页</button><button type="button" data-action="next" ${state.page >= pageCount ? "disabled" : ""}>下一页</button></div></div>
  `;
}

function renderStatistics(rows) {
  const totalDoses = rows.reduce((sum, row) => sum + row.vaccination_count, 0);
  const activeVaccines = rows.filter((row) => row.vaccination_count > 0).length;
  const maximum = Math.max(1, ...rows.map((row) => row.vaccination_count));
  root.innerHTML = `
    <div class="section-heading"><div class="section-title"><div class="eyebrow">DATA INSIGHTS</div><h1>统计汇总</h1></div><div class="section-actions"><button type="button" class="button button-outline" data-action="refresh">刷新统计</button></div></div>
    <div class="stats-intro"><strong>统计口径：</strong>接种剂次数按接种记录逐条计数；接种人数按每种疫苗对应的接种人去重。所有疫苗都会显示，没有接种记录的疫苗计为 0。</div>
    <section class="stats-grid"><div class="panel"><div class="panel-header"><div class="panel-title"><h2>疫苗接种剂次排行</h2></div></div><div class="stats-bars">
      ${rows.length ? rows.map((row, index) => {
        const percentage = Math.max(row.vaccination_count ? 6 : 0, Math.round(row.vaccination_count / maximum * 100));
        return `<div class="stats-item"><span class="rank-number">${index + 1}</span><span class="stats-name" title="${escapeHtml(row.vaccine_name)}">${escapeHtml(row.vaccine_name)}</span><div class="bar-track"><div class="bar-fill" style="--bar-width:${percentage}%"></div></div><strong class="stats-count">${row.vaccination_count} 次</strong></div>`;
      }).join("") : '<div class="empty-state"><strong>暂无疫苗数据</strong>请先录入疫苗信息。</div>'}
    </div></div><div class="panel"><div class="panel-header"><div class="panel-title"><h2>汇总指标</h2></div></div><div class="summary-box"><span>累计接种剂次</span><strong>${totalDoses}</strong></div><div class="summary-box"><span>有接种记录的疫苗</span><strong>${activeVaccines} / ${rows.length}</strong></div><div class="summary-box"><span>单种疫苗最多接种次数</span><strong>${Math.max(0, ...rows.map((row) => row.vaccination_count))}</strong></div></div></section>
    <section class="panel data-panel"><div class="panel-header"><div class="panel-title"><h2>完整明细</h2></div></div><div class="table-toolbar"><label class="search-field"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg><input id="stats-search" type="search" placeholder="搜索疫苗名称" aria-label="搜索疫苗统计明细"></label><span class="toolbar-count" id="stats-count"></span></div><div class="table-scroll"><table class="data-table"><thead><tr><th>排名</th><th>疫苗名称</th><th>接种剂次数</th><th>接种人数</th></tr></thead><tbody id="stats-detail-body"></tbody></table></div></section>
  `;
  const search = document.getElementById("stats-search");
  function renderDetails() {
    const term = search.value.trim().toLocaleLowerCase();
    const matches = rows.map((row, index) => ({ row, rank: index + 1 }))
      .filter(({ row }) => row.vaccine_name.toLocaleLowerCase().includes(term));
    document.getElementById("stats-count").textContent = `共 ${matches.length} 种${term ? "匹配疫苗" : "疫苗"}`;
    document.getElementById("stats-detail-body").innerHTML = matches.length
      ? matches.map(({ row, rank }) => `<tr><td>${rank}</td><td class="cell-strong">${escapeHtml(row.vaccine_name)}</td><td>${row.vaccination_count}</td><td>${row.recipient_count}</td></tr>`).join("")
      : '<tr><td colspan="4"><div class="empty-state"><strong>没有匹配的疫苗</strong>换一个名称再试。</div></td></tr>';
  }
  search.addEventListener("input", renderDetails);
  renderDetails();
}

function closeModal() {
  formCleanup?.();
  formCleanup = null;
  modalHost.innerHTML = "";
  document.body.style.overflow = "";
}

function captureRecordDraft() {
  const form = document.getElementById("record-form");
  if (!form || form.dataset.table !== "vaccination_records") return null;
  return {
    id: form.dataset.id || null,
    values: Object.fromEntries(new FormData(form).entries()),
    labels: {
      recipient_id: document.getElementById("recipient-search").value,
      vaccine_id: document.getElementById("vaccine-search").value,
      site_id: document.getElementById("site-search").value,
    },
    selectedField: null,
  };
}

function quickAddBase(table) {
  if (!["recipients", "vaccines", "vaccination_sites"].includes(table)) return;
  const draft = captureRecordDraft();
  if (draft) pendingRecordDraft = draft;
  openForm(table);
}

async function returnToRecordForm() {
  const draft = pendingRecordDraft;
  pendingRecordDraft = null;
  if (draft) {
    const restored = await openForm("vaccination_records", draft.id, draft);
    if (!restored) pendingRecordDraft = draft;
  }
  else closeModal();
}

function dismissModal() {
  const form = document.getElementById("record-form");
  if (form?.dataset.saving === "true") return;
  if (pendingRecordDraft && form && form.dataset.table !== "vaccination_records") {
    returnToRecordForm();
  } else {
    pendingRecordDraft = null;
    closeModal();
  }
}

function showModal(markup) {
  formCleanup?.();
  formCleanup = null;
  modalHost.innerHTML = `<div class="modal-backdrop" data-backdrop="true">${markup}</div>`;
  document.body.style.overflow = "hidden";
  modalHost.querySelector(".modal-close, input, select, .modal-footer button")?.focus();
}

function displayValue(table, field, row) {
  const value = row[field.name];
  if (table === "vaccination_records") {
    if (field.name === "recipient_id") return `${value} · ${row.recipient_name}（${row.recipient_document_no}）`;
    if (field.name === "vaccine_id") return `${value} · ${row.vaccine_name}`;
    if (field.name === "site_id") return `${value} · ${row.site_name}`;
    if (field.name === "vaccinator_id") return `${value} · ${row.vaccinator_name}`;
  }
  return value;
}

async function openDetail(table, id) {
  try {
    const payload = await request(`/api/records/${table}/${id}`);
    const row = payload.record;
    const spec = state.meta[table];
    const fields = [{ name: spec.pk, label: spec.pk_label }, ...spec.fields.filter((field) => field.name !== "password")];
    showModal(`<section class="modal" role="dialog" aria-modal="true" aria-labelledby="detail-title"><div class="modal-head"><div><h2 id="detail-title">${escapeHtml(spec.label)}详情</h2><p>记录编号 ${escapeHtml(id)}</p></div><button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button></div><div class="modal-body"><div class="detail-grid">${fields.map((field) => `<div class="detail-field"><small>${escapeHtml(field.label)}</small><strong>${escapeHtml(displayValue(table, field, row))}</strong></div>`).join("")}</div></div><div class="modal-footer"><button type="button" class="button button-outline" data-action="close-modal">关闭</button>${canEdit(table, row) ? `<button type="button" class="button button-primary" data-action="edit" data-table="${table}" data-id="${id}">编辑这条记录</button>` : ""}</div></section>`);
  } catch (error) { notify(error.message, true); }
}

function fieldMarkup(table, field, record) {
  let value = record[field.name] ?? field.default ?? "";
  const label = table === "vaccination_records" ? (fkDisplayLabels[field.name] || field.label) : field.label;
  if (table === "staff" && field.name === "username") {
    return `<div class="form-field"><label>登录账号</label><div class="identity-field">${record.staff_id ? escapeHtml(value) : "保存后自动生成"}<span>与工作人员编号一致</span></div><div class="form-help">账号由系统按编号生成，不能手动修改</div></div>`;
  }
  if (table === "vaccination_records" && field.name === "vaccinator_id") {
    const name = record.vaccinator_name || state.user.full_name;
    return `<div class="form-field"><label>接种人员</label><div class="identity-field">${escapeHtml(name)} · ${escapeHtml(record.vaccinator_id || state.user.staff_id)}</div></div>`;
  }
  if (table === "vaccination_records" && fkLookups[field.name]) {
    const key = { recipient_id: "recipient", vaccine_id: "vaccine", site_id: "site" }[field.name];
    const name = { recipient_id: record.recipient_name, vaccine_id: record.vaccine_name, site_id: record.site_name }[field.name];
    const selected = value ? (field.name === "recipient_id" ? `${name} · ${record.recipient_document_no}` : name) : "";
    const placeholder = { recipient_id: "姓名、证件号或电话", vaccine_id: "疫苗名称、企业或批准文号", site_id: "接种点、区县或地址" }[field.name];
    return `<div class="form-field"><div class="field-heading"><label for="${key}-search">${escapeHtml(label)}</label>${canAdd(fkLookups[field.name]) ? `<button type="button" class="field-quick-add" data-action="quick-add" data-table="${fkLookups[field.name]}">＋ 新增${escapeHtml(label)}</button>` : ""}</div><div class="recipient-picker"><input id="${key}-search" type="search" value="${escapeHtml(selected)}" placeholder="请选择或搜索${escapeHtml(placeholder)}" autocomplete="off" role="combobox" aria-autocomplete="list" aria-controls="${key}-options" aria-expanded="false" aria-required="true" maxlength="80" required><button id="${key}-open" class="recipient-toggle" type="button" aria-label="展开${escapeHtml(label)}列表" aria-controls="${key}-options" title="展开${escapeHtml(label)}列表"><svg class="recipient-chevron" viewBox="0 0 12 8" aria-hidden="true"><path d="M1 1.5 6 6.5 11 1.5"/></svg></button><input id="field-${field.name}" name="${field.name}" type="hidden" value="${escapeHtml(value)}"><div id="${key}-options" class="recipient-options" role="listbox" hidden></div></div><div class="form-help" id="${key}-help">${value ? `已选中${escapeHtml(label)}；可重新选择或搜索` : `点开列表直接选择，或输入关键词搜索`}</div></div>`;
  }
  if (table === "vaccination_records" && field.name === "dose_no") {
    return `<div class="form-field"><label for="field-dose_no">第几剂</label><input id="field-dose_no" name="dose_no" type="number" min="1" value="${escapeHtml(value)}" readonly><div class="form-help" id="dose-help">${value ? `当前记录第 ${escapeHtml(value)} 剂；更换接种人或疫苗后自动重算` : "选择接种人和疫苗后，自动计算本次剂次"}</div></div>`;
  }
  if (table === "vaccination_records" && field.name === "batch_no") {
    return `<div class="form-field"><label for="field-batch_no">${escapeHtml(label)}</label><div class="recipient-picker"><input id="field-batch_no" name="batch_no" type="text" value="${escapeHtml(value)}" placeholder="输入新批号或从历史中选择" autocomplete="off" role="combobox" aria-autocomplete="list" aria-controls="batch_no-options" aria-expanded="false" maxlength="80" required><button id="batch_no-open" class="recipient-toggle" type="button" aria-label="查看历史批号" title="查看历史批号"><svg class="recipient-chevron" viewBox="0 0 12 8" aria-hidden="true"><path d="M1 1.5 6 6.5 11 1.5"/></svg></button><div id="batch_no-options" class="recipient-options" role="listbox" hidden></div></div><div class="form-help">可选同疫苗历史批号，也可输入新批号；请核对本次实际批号</div></div>`;
  }
  let input;
  if (field.choices.length) {
    input = `<select name="${field.name}" required><option value="">请选择${escapeHtml(field.label)}</option>${field.choices.map((item) => `<option value="${escapeHtml(item)}" ${String(value) === item ? "selected" : ""}>${escapeHtml(item)}</option>`).join("")}</select>`;
  } else {
    let type = "text";
    if (field.kind === "date") type = "date";
    if (field.kind === "datetime") { type = "datetime-local"; value = String(value).replace(" ", "T"); }
    if (field.kind === "positive_int") type = "number";
    if (field.name === "contact_phone") type = "tel";
    const constraints = field.kind === "positive_int" ? ' min="1" step="1"' : field.kind === "datetime" ? ' step="1"' : "";
    input = `<input name="${field.name}" type="${type}" value="${escapeHtml(value)}" required${constraints} autocomplete="off">`;
  }
  const help = field.kind === "datetime" ? '<div class="form-help">日期与时间均为必填</div>' : "";
  return `<div class="form-field"><label for="field-${field.name}">${escapeHtml(label)}</label>${input.replace(`name="${field.name}"`, `id="field-${field.name}" name="${field.name}"`)}${help}</div>`;
}

function setupLookupPicker(fieldName, onChange) {
  const config = {
    recipient_id: { key: "recipient", table: "recipients", pk: "recipient_id", name: "full_name", label: "接种人", detail: (item) => `证件号：${escapeHtml(item.document_no)}<br>电话：${escapeHtml(item.contact_phone)} · 编号 ${item.recipient_id}` },
    vaccine_id: { key: "vaccine", table: "vaccines", pk: "vaccine_id", name: "vaccine_name", label: "疫苗", detail: (item) => `生产企业：${escapeHtml(item.manufacturer)}<br>批准文号：${escapeHtml(item.approval_no)} · 编号 ${item.vaccine_id}` },
    site_id: { key: "site", table: "vaccination_sites", pk: "site_id", name: "site_name", label: "接种点", detail: (item) => `${escapeHtml(item.district)} · ${escapeHtml(item.address)}<br>电话：${escapeHtml(item.contact_phone)} · 编号 ${item.site_id}` },
  }[fieldName];
  const search = document.getElementById(`${config.key}-search`);
  const selectedId = document.getElementById(`field-${fieldName}`);
  const toggle = document.getElementById(`${config.key}-open`);
  const list = document.getElementById(`${config.key}-options`);
  const help = document.getElementById(`${config.key}-help`);
  let debounceTimer;
  let blurTimer;
  let activeRequest;
  let sequence = 0;
  let results = [];
  let activeIndex = -1;
  let moreResults = false;
  let listingAll = false;
  let disposed = false;

  function hideResults() {
    list.hidden = true;
    list.innerHTML = "";
    search.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-label", `展开${config.label}列表`);
    search.removeAttribute("aria-activedescendant");
    activeIndex = -1;
  }

  function showMessage(message) {
    list.innerHTML = `<div class="recipient-option-message">${escapeHtml(message)}</div>`;
    list.hidden = false;
    search.setAttribute("aria-expanded", "true");
    toggle.setAttribute("aria-label", `收起${config.label}列表`);
    search.removeAttribute("aria-activedescendant");
  }

  function renderResults() {
    if (!results.length) {
      const emptyMessage = fieldName === "recipient_id"
        ? "暂无接种人资料，请先新增"
        : `暂无启用的${config.label}，请先新增或启用`;
      showMessage(listingAll ? emptyMessage : `没有找到匹配的${config.label}`);
      return;
    }
    list.innerHTML = results.map((item, index) => `<button type="button" class="recipient-option${index === activeIndex ? " active" : ""}" role="option" id="${config.key}-option-${index}" aria-selected="${index === activeIndex}" data-index="${index}"><strong>${escapeHtml(item[config.name])}</strong><small>${config.detail(item)}</small></button>`).join("") + (moreResults ? `<div class="recipient-option-message">${listingAll ? "仅显示前 20 条；输入关键词可查找更多" : "匹配结果较多，请继续输入以缩小范围"}</div>` : "");
    list.hidden = false;
    search.setAttribute("aria-expanded", "true");
    toggle.setAttribute("aria-label", `收起${config.label}列表`);
    if (activeIndex >= 0) search.setAttribute("aria-activedescendant", `${config.key}-option-${activeIndex}`);
    else search.removeAttribute("aria-activedescendant");
  }

  function choose(item) {
    selectedId.value = String(item[config.pk]);
    search.value = fieldName === "recipient_id" ? `${item.full_name} · ${item.document_no}` : item[config.name];
    search.setAttribute("aria-invalid", "false");
    help.textContent = `已选中${config.label}；可重新选择或搜索`;
    clearTimeout(debounceTimer);
    activeRequest?.abort();
    sequence += 1;
    hideResults();
    search.focus();
    onChange?.();
  }

  async function searchRecipients(term, currentSequence) {
    activeRequest?.abort();
    const controller = new AbortController();
    activeRequest = controller;
    try {
      const payload = await request(`/api/${config.table}/search?q=${encodeURIComponent(term)}`, { signal: controller.signal });
      if (disposed || currentSequence !== sequence || controller.signal.aborted || document.activeElement !== search) return;
      results = payload.results;
      moreResults = payload.has_more;
      activeIndex = -1;
      renderResults();
    } catch (error) {
      if (controller.signal.aborted || disposed || currentSequence !== sequence) return;
      showMessage(error.message);
    }
  }

  function startQuery(term, delay = 0) {
    clearTimeout(debounceTimer);
    activeRequest?.abort();
    results = [];
    moreResults = false;
    activeIndex = -1;
    listingAll = !term;
    const currentSequence = ++sequence;
    showMessage(term ? "正在搜索…" : `正在加载${config.label}…`);
    debounceTimer = setTimeout(() => searchRecipients(term, currentSequence), delay);
  }

  search.addEventListener("input", () => {
    selectedId.value = "";
    search.setAttribute("aria-invalid", "false");
    help.textContent = `请从结果中选择${config.label}`;
    onChange?.();
    const term = search.value.trim();
    startQuery(term, term ? 200 : 0);
  });
  search.addEventListener("focus", () => {
    clearTimeout(blurTimer);
    if (results.length && !selectedId.value) renderResults();
    else if (!selectedId.value && search.value.trim()) startQuery(search.value.trim(), 200);
  });
  search.addEventListener("click", () => {
    if (list.hidden) startQuery(selectedId.value ? "" : search.value.trim());
  });
  search.addEventListener("blur", () => { blurTimer = setTimeout(hideResults, 160); });
  search.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !list.hidden) { event.preventDefault(); event.stopPropagation(); hideResults(); return; }
    if (event.key === "ArrowDown" && list.hidden) {
      event.preventDefault();
      startQuery(selectedId.value ? "" : search.value.trim());
      return;
    }
    if (list.hidden || !results.length) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      activeIndex = event.key === "ArrowDown" ? (activeIndex + 1) % results.length : (activeIndex + results.length - 1) % results.length;
      renderResults();
      document.getElementById(`${config.key}-option-${activeIndex}`)?.scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter" && activeIndex >= 0) {
      event.preventDefault();
      choose(results[activeIndex]);
    }
  });
  toggle.addEventListener("mousedown", (event) => event.preventDefault());
  toggle.addEventListener("click", () => {
    if (!list.hidden) { hideResults(); return; }
    search.focus();
    startQuery("");
  });
  list.addEventListener("mousedown", (event) => { if (event.target.closest(".recipient-option")) event.preventDefault(); });
  list.addEventListener("click", (event) => {
    const option = event.target.closest(".recipient-option");
    if (option) choose(results[Number(option.dataset.index)]);
  });
  return () => {
    disposed = true;
    clearTimeout(debounceTimer);
    clearTimeout(blurTimer);
    activeRequest?.abort();
  };
}

function setupHistoryPicker(fieldName) {
  const related = document.getElementById("field-vaccine_id");
  const input = document.getElementById(`field-${fieldName}`);
  const toggle = document.getElementById(`${fieldName}-open`);
  const list = document.getElementById(`${fieldName}-options`);
  const label = "历史批号";
  const endpoint = "/api/suggestions/batches";
  const relation = "vaccine_id";
  let timer;
  let blurTimer;
  let controller;
  let sequence = 0;
  let results = [];
  let activeIndex = -1;
  let disposed = false;

  function hide() {
    list.hidden = true;
    list.innerHTML = "";
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    toggle.setAttribute("aria-label", `查看${label}`);
    activeIndex = -1;
  }

  function message(value) {
    list.innerHTML = `<div class="recipient-option-message">${escapeHtml(value)}</div>`;
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    toggle.setAttribute("aria-label", `收起${label}`);
  }

  function render() {
    if (!results.length) {
      message(`没有匹配的${label}，可继续输入新值`);
      return;
    }
    list.innerHTML = results.map((value, index) => `<button type="button" class="recipient-option${index === activeIndex ? " active" : ""}" id="${fieldName}-option-${index}" role="option" aria-selected="${index === activeIndex}" data-index="${index}">${escapeHtml(value)}</button>`).join("");
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    toggle.setAttribute("aria-label", `收起${label}`);
    if (activeIndex >= 0) input.setAttribute("aria-activedescendant", `${fieldName}-option-${activeIndex}`);
    else input.removeAttribute("aria-activedescendant");
  }

  function choose(value) {
    input.value = value;
    clearTimeout(timer);
    controller?.abort();
    sequence += 1;
    hide();
    input.focus();
  }

  async function load(query, current) {
    controller?.abort();
    controller = new AbortController();
    const params = new URLSearchParams({ [relation]: related.value, q: query });
    try {
      const payload = await request(`${endpoint}?${params}`, { signal: controller.signal });
      if (disposed || current !== sequence || document.activeElement !== input) return;
      results = payload.results;
      activeIndex = -1;
      render();
    } catch (error) {
      if (disposed || current !== sequence || error.name === "AbortError") return;
      message(error.message);
    }
  }

  function start(delay = 0) {
    clearTimeout(timer);
    controller?.abort();
    results = [];
    const current = ++sequence;
    if (!related.value) {
      message("请先选择疫苗，再查看历史批号");
      return;
    }
    message(`正在查找${label}…`);
    timer = setTimeout(() => load(input.value.trim(), current), delay);
  }

  input.addEventListener("input", () => start(200));
  input.addEventListener("focus", () => clearTimeout(blurTimer));
  input.addEventListener("click", () => { if (list.hidden) start(); });
  input.addEventListener("blur", () => { blurTimer = setTimeout(hide, 160); });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !list.hidden) { event.preventDefault(); event.stopPropagation(); hide(); return; }
    if (event.key === "ArrowDown" && list.hidden) { event.preventDefault(); start(); return; }
    if (list.hidden || !results.length) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      activeIndex = event.key === "ArrowDown" ? (activeIndex + 1) % results.length : (activeIndex + results.length - 1) % results.length;
      render();
      document.getElementById(`${fieldName}-option-${activeIndex}`)?.scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter" && activeIndex >= 0) {
      event.preventDefault();
      choose(results[activeIndex]);
    }
  });
  toggle.addEventListener("mousedown", (event) => event.preventDefault());
  toggle.addEventListener("click", () => {
    if (!list.hidden) { hide(); return; }
    input.focus();
    start();
  });
  list.addEventListener("mousedown", (event) => { if (event.target.closest(".recipient-option")) event.preventDefault(); });
  list.addEventListener("click", (event) => {
    const option = event.target.closest(".recipient-option");
    if (option) choose(results[Number(option.dataset.index)]);
  });
  return {
    reset: () => { input.value = ""; clearTimeout(timer); controller?.abort(); sequence += 1; hide(); },
    dispose: () => { disposed = true; clearTimeout(timer); clearTimeout(blurTimer); controller?.abort(); },
  };
}

function setupDoseCalculator(recordId) {
  const recipient = document.getElementById("field-recipient_id");
  const vaccine = document.getElementById("field-vaccine_id");
  const dose = document.getElementById("field-dose_no");
  const vaccinatedAt = document.getElementById("field-vaccinated_at");
  const help = document.getElementById("dose-help");
  let controller;
  let sequence = 0;
  let disposed = false;
  let doseInfo = null;

  function renderHelp() {
    if (!doseInfo) return;
    const warnings = [];
    if (doseInfo.dose_no > doseInfo.standard_doses) {
      warnings.push(`已超过疫苗资料中的标准 ${doseInfo.standard_doses} 剂，请人工核对`);
    }
    if (doseInfo.vaccine_status === "停用") {
      warnings.push(recordId ? "该疫苗现已停用；仅可更正已有记录" : "该疫苗已停用，不能用于新接种记录");
    }
    let enteredAt = vaccinatedAt.value.replace("T", " ");
    if (enteredAt.length === 16) enteredAt += ":00";
    if (enteredAt && doseInfo.previous_vaccinated_at && enteredAt <= doseInfo.previous_vaccinated_at) {
      warnings.push(`时间不晚于上一剂（${doseInfo.previous_vaccinated_at}），请核对`);
    }
    if (enteredAt && doseInfo.next_vaccinated_at && enteredAt >= doseInfo.next_vaccinated_at) {
      warnings.push(`时间不早于下一剂（${doseInfo.next_vaccinated_at}），请核对`);
    }
    help.textContent = `已有 ${doseInfo.previous_doses} 剂同疫苗记录，本次登记第 ${doseInfo.dose_no} 剂；剂次不可手动修改${warnings.length ? `。提醒：${warnings.join("；")}` : ""}`;
    help.classList.toggle("warning", warnings.length > 0);
  }

  async function refresh() {
    controller?.abort();
    const current = ++sequence;
    doseInfo = null;
    dose.value = "";
    help.classList.remove("warning");
    if (!recipient.value || !vaccine.value) {
      help.textContent = "选择接种人和疫苗后，自动计算本次剂次";
      return;
    }
    help.textContent = "正在核对同一接种人、同一疫苗的历史剂次…";
    controller = new AbortController();
    const params = new URLSearchParams({ recipient_id: recipient.value, vaccine_id: vaccine.value });
    if (recordId) params.set("record_id", recordId);
    try {
      const result = await request(`/api/vaccination_records/dose?${params}`, { signal: controller.signal });
      if (disposed || current !== sequence) return;
      doseInfo = result;
      dose.value = String(result.dose_no);
      renderHelp();
    } catch (error) {
      if (disposed || current !== sequence || error.name === "AbortError") return;
      help.textContent = error.message;
    }
  }

  vaccinatedAt.addEventListener("input", renderHelp);
  vaccinatedAt.addEventListener("change", renderHelp);
  return { refresh, dispose: () => {
    disposed = true;
    controller?.abort();
    vaccinatedAt.removeEventListener("input", renderHelp);
    vaccinatedAt.removeEventListener("change", renderHelp);
  } };
}

async function openForm(table, id = null, draft = null) {
  try {
    if (!canAdd(table)) throw new Error("当前账号没有新增或编辑权限");
    const spec = state.meta[table];
    const record = id === null ? {} : (await request(`/api/records/${table}/${id}`)).record;
    if (id === null && table === "vaccination_records") {
      const now = new Date();
      const pad = (n) => String(n).padStart(2, "0");
      record.vaccinated_at = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:00`;
    }
    if (table === "vaccination_records" && draft) Object.assign(record, draft.values);
    const title = `${id === null ? "新增" : "编辑"}${spec.label}`;
    const returning = table !== "vaccination_records" && !!pendingRecordDraft;
    const subtitle = returning ? "保存后返回正在填写的接种记录；启用的资料会自动选中" :
      id === null ? "填写下方信息后保存到 SQLite 数据库" : `正在修改编号 ${escapeHtml(id)} 的记录`;
    showModal(`<section class="modal" role="dialog" aria-modal="true" aria-labelledby="form-title"><div class="modal-head"><div><h2 id="form-title">${escapeHtml(title)}</h2><p>${subtitle}</p></div><button type="button" class="modal-close" data-action="close-modal" aria-label="${returning ? "返回接种记录" : "关闭"}">×</button></div><form id="record-form" data-table="${table}" data-id="${id ?? ""}"><div class="modal-body"><div class="form-error" id="form-error"></div><div class="form-grid">${spec.fields.map((field) => fieldMarkup(table, field, record)).join("")}</div></div><div class="modal-footer"><button type="button" class="button button-outline" data-action="close-modal">${returning ? "返回接种记录" : "取消"}</button><button type="submit" class="button button-primary" id="save-button">${id === null ? "保存新增" : "保存修改"}</button></div></form></section>`);
    document.getElementById("record-form").addEventListener("submit", saveForm);
    if (table === "vaccination_records") {
      if (draft) {
        for (const [field, key] of [["recipient_id", "recipient"], ["vaccine_id", "vaccine"], ["site_id", "site"]]) {
          document.getElementById(`${key}-search`).value = draft.labels[field] || "";
        }
      }
      const doseCalculator = setupDoseCalculator(id);
      const batchHistory = setupHistoryPicker("batch_no");
      const pickers = [
        setupLookupPicker("recipient_id", doseCalculator.refresh),
        setupLookupPicker("vaccine_id", () => { batchHistory.reset(); doseCalculator.refresh(); }),
        setupLookupPicker("site_id", () => {}),
      ];
      formCleanup = () => {
        pickers.forEach((dispose) => dispose());
        batchHistory.dispose();
        doseCalculator.dispose();
      };
      doseCalculator.refresh();
      const focusKey = { recipient_id: "recipient", vaccine_id: "vaccine", site_id: "site" }[draft?.selectedField] || "recipient";
      document.getElementById(`${focusKey}-search`).focus();
    } else if (returning) {
      document.getElementById(`field-${spec.fields[0].name}`)?.focus();
    }
    return true;
  } catch (error) { notify(error.message, true); return false; }
}

async function saveForm(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const table = form.dataset.table;
  const id = form.dataset.id;
  const values = {};
  const data = new FormData(form);
  if (table === "vaccination_records") {
    for (const [field, key, label] of [["recipient_id", "recipient", "接种人"], ["vaccine_id", "vaccine", "疫苗"], ["site_id", "site", "接种点"]]) {
      if (!String(data.get(field) || "").trim()) {
        const errorBox = document.getElementById("form-error");
        errorBox.textContent = `请先从列表或搜索结果中选中${label}`;
        errorBox.classList.add("visible");
        const search = document.getElementById(`${key}-search`);
        search.setAttribute("aria-invalid", "true");
        search.focus();
        return;
      }
    }
    if (!String(data.get("dose_no") || "").trim()) {
      const errorBox = document.getElementById("form-error");
      errorBox.textContent = "正在核对剂次或历史记录有误，请查看“第几剂”下方提示";
      errorBox.classList.add("visible");
      return;
    }
  }
  for (const field of state.meta[table].fields) {
    if (field.name === "vaccinator_id" || field.kind === "readonly") continue;
    let value = String(data.get(field.name) ?? "").trim();
    if (field.kind === "datetime") {
      value = value.replace("T", " ");
      if (value.length === 16) value += ":00";
    }
    values[field.name] = value;
  }
  const button = document.getElementById("save-button");
  button.disabled = true;
  form.dataset.saving = "true";
  const errorBox = document.getElementById("form-error");
  errorBox.classList.remove("visible");
  const previous = { view: state.view, search: state.search, page: state.page };
  try {
    const result = await request(id ? `/api/records/${table}/${id}` : `/api/records/${table}`, {
      method: id ? "PATCH" : "POST",
      body: JSON.stringify(values),
    });
    if (pendingRecordDraft && !id && table !== "vaccination_records") {
      const draft = pendingRecordDraft;
      const field = Object.keys(fkLookups).find((key) => fkLookups[key] === table);
      const created = result.record;
      const selectable = field === "recipient_id" || created.status === "启用";
      if (selectable) {
        const newId = String(created[state.meta[table].pk]);
        if (field === "vaccine_id" && draft.values.vaccine_id !== newId) draft.values.batch_no = "";
        draft.values[field] = newId;
        draft.labels[field] = field === "recipient_id"
          ? `${created.full_name} · ${created.document_no}`
          : field === "vaccine_id" ? created.vaccine_name : created.site_name;
        draft.selectedField = field;
      }
      pendingRecordDraft = null;
      const restored = await openForm("vaccination_records", draft.id, draft);
      if (!restored) {
        pendingRecordDraft = draft;
        form.dataset.saving = "false";
        button.disabled = false;
        return;
      }
      notify(selectable ? `${state.meta[table].label}已新增并选中` : `${state.meta[table].label}已新增，但处于停用状态，未选入接种记录`);
      return;
    }
    closeModal();
    notify(id ? "修改成功" : "新增成功");
    await refreshAfterMutation(table, id ? "update" : "add", previous);
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.classList.add("visible");
    button.disabled = false;
    form.dataset.saving = "false";
  }
}

function openDelete(table, id) {
  const spec = state.meta[table];
  const warning = table === "vaccination_records" ? "只能从该接种人同一疫苗的最新剂次开始删除，以免历史剂次出现跳号。" : "如果已有接种记录引用此行，数据库会拒绝删除。";
  showModal(`<section class="modal narrow" role="alertdialog" aria-modal="true" aria-labelledby="delete-title"><div class="modal-head"><div><h2 id="delete-title">确认删除${escapeHtml(spec.label)}</h2><p>${escapeHtml(spec.pk_label)} ${escapeHtml(id)}</p></div><button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button></div><div class="modal-body"><div class="form-error" id="delete-error"></div><p class="confirm-copy">确定删除这条记录吗？${warning}</p></div><div class="modal-footer"><button type="button" class="button button-outline" data-action="close-modal">取消</button><button type="button" class="button button-danger" data-action="confirm-delete" data-table="${table}" data-id="${id}">确认删除</button></div></section>`);
}

async function confirmDelete(table, id, button) {
  button.disabled = true;
  const box = document.getElementById("delete-error");
  const previous = { view: state.view, search: state.search, page: state.page };
  try {
    await request(`/api/records/${table}/${id}`, { method: "DELETE" });
    closeModal();
    notify("删除成功");
    await refreshAfterMutation(table, "delete", previous);
  } catch (error) {
    box.textContent = error.message;
    box.classList.add("visible");
    button.disabled = false;
  }
}

document.addEventListener("click", (event) => {
  if (!state.user) return;
  const nav = event.target.closest("[data-view]");
  if (nav) { if (nav.dataset.view === "staff" && state.user.role !== "管理员") return; pendingRecordDraft = null; closeModal(); navigate(nav.dataset.view); return; }
  const control = event.target.closest("[data-action]");
  if (!control) {
    if (event.target.dataset.backdrop === "true") dismissModal();
    return;
  }
  const action = control.dataset.action;
  const table = control.dataset.table;
  const id = control.dataset.id;
  if (action === "refresh") navigate(state.view);
  if (action === "add" && canAdd(table)) openForm(table);
  if (action === "quick-add") quickAddBase(table);
  if (action === "detail") openDetail(table, id);
  if (action === "edit" && canAdd(table)) openForm(table, id);
  if (action === "delete" && canAdd(table)) openDelete(table, id);
  if (action === "close-modal") dismissModal();
  if (action === "confirm-delete") confirmDelete(table, id, control);
  if (action === "prev") { state.page -= 1; refreshTablePage(state.view); }
  if (action === "next") { state.page += 1; refreshTablePage(state.view); }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && modalHost.innerHTML) dismissModal();
});

document.getElementById("refresh-button").addEventListener("click", () => navigate(state.view));
document.getElementById("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = document.getElementById("login-submit");
  button.disabled = true;
  loginError.textContent = "";
  try {
    const result = await request("/api/login", {
      method: "POST",
      body: JSON.stringify({
        username: document.getElementById("login-username").value.trim(),
        password: document.getElementById("login-password").value,
      }),
    });
    document.getElementById("login-password").value = "";
    await enterDashboard(result.user);
  } catch (error) {
    loginError.textContent = error.message;
  } finally { button.disabled = false; }
});
document.getElementById("logout-button").addEventListener("click", async () => {
  try { await request("/api/logout", { method: "POST" }); }
  finally { showLogin(); }
});
connectionStatus.addEventListener("click", async () => {
  connectionStatus.disabled = true;
  try {
    const health = await checkConnection();
    if (health.database !== "SQLite") {
      notify("在线版使用当前浏览器的演示数据，没有可打开的 SQLite 文件");
      return;
    }
    const result = await request("/api/database/open", { method: "POST" });
    notify(result.result === "folder"
      ? `未找到关联的数据库程序，已打开 ${result.filename} 所在文件夹`
      : `已用系统默认程序打开 ${result.filename}`);
  } catch (error) {
    notify(`无法打开数据库：${error.message}`, true);
  } finally {
    connectionStatus.disabled = false;
  }
});
setInterval(() => {
  if (state.user) checkConnection().catch(() => {});
}, 15000);

(async function initialize() {
  try {
    const payload = await request("/api/me");
    await enterDashboard(payload.user);
  } catch (error) {
    showLogin();
  }
})();
