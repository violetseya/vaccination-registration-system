const root = document.getElementById("main-content");
const dialog = document.getElementById("detail-dialog");
const state = { view: "overview", page: 1, pageSize: 9, search: "", data: null };

const specs = {
  recipients: { label: "接种人", pk: "recipient_id", description: "接种人身份与联系资料", columns: [["recipient_id", "编号"], ["full_name", "姓名"], ["document_type", "证件类型"], ["document_no", "证件号码"], ["birth_date", "出生日期"], ["gender", "性别"], ["contact_phone", "联系电话"]] },
  vaccines: { label: "疫苗", pk: "vaccine_id", description: "疫苗产品与批准文号", columns: [["vaccine_id", "编号"], ["vaccine_name", "疫苗名称"], ["manufacturer", "生产企业"], ["vaccine_type", "疫苗类型"], ["approval_no", "批准文号"], ["standard_doses", "标准剂次数"], ["status", "状态"]] },
  vaccination_sites: { label: "接种点", pk: "site_id", description: "接种点位置与联系方式", columns: [["site_id", "编号"], ["site_name", "接种点名称"], ["district", "所属区县"], ["address", "详细地址"], ["contact_phone", "联系电话"], ["status", "状态"]] },
  staff: { label: "工作人员", pk: "staff_id", description: "登录账号与职责分工", columns: [["staff_id", "编号"], ["username", "登录账号"], ["full_name", "姓名"], ["role", "角色"], ["status", "状态"]] },
  vaccination_records: { label: "接种记录", pk: "record_id", description: "每次接种的人员、疫苗、地点与剂次", columns: [["record_id", "编号"], ["recipient_name", "接种人"], ["vaccine_name", "疫苗"], ["site_name", "接种点"], ["dose_no", "剂次"], ["batch_no", "疫苗批号"], ["vaccinated_at", "接种时间"], ["vaccinator_name", "接种员"]] },
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
}

function allRows(table) {
  if (table !== "vaccination_records") return state.data.tables[table];
  const people = new Map(state.data.tables.recipients.map((row) => [row.recipient_id, row]));
  const vaccines = new Map(state.data.tables.vaccines.map((row) => [row.vaccine_id, row]));
  const sites = new Map(state.data.tables.vaccination_sites.map((row) => [row.site_id, row]));
  const staff = new Map(state.data.tables.staff.map((row) => [row.staff_id, row]));
  return state.data.tables.vaccination_records.map((row) => ({
    ...row,
    recipient_name: people.get(row.recipient_id)?.full_name || `编号 ${row.recipient_id}`,
    vaccine_name: vaccines.get(row.vaccine_id)?.vaccine_name || `编号 ${row.vaccine_id}`,
    site_name: sites.get(row.site_id)?.site_name || `编号 ${row.site_id}`,
    vaccinator_name: staff.get(row.vaccinator_id)?.full_name || `编号 ${row.vaccinator_id}`,
  })).sort((a, b) => b.vaccinated_at.localeCompare(a.vaccinated_at) || b.record_id - a.record_id);
}

function metric(label, count, note, icon, color = "") {
  return `<article class="metric ${color}"><div class="metric-top"><span>${label}</span><span class="metric-icon" aria-hidden="true">${icon}</span></div><strong>${count}</strong><small>${note}</small></article>`;
}

function ranking(rows, limit = rows.length) {
  const maximum = Math.max(1, ...rows.map((row) => row.vaccination_count));
  return rows.slice(0, limit).map((row, index) => `<div class="rank-row"><span class="rank-number">${index + 1}</span><div><div class="rank-name"><span>${escapeHtml(row.vaccine_name)}</span><small>${row.recipient_count} 人</small></div><div class="bar"><span style="width:${Math.max(3, row.vaccination_count / maximum * 100)}%"></span></div></div><strong>${row.vaccination_count}</strong></div>`).join("");
}

function renderOverview() {
  const data = state.data;
  const recent = allRows("vaccination_records").slice(0, 6);
  root.innerHTML = `
    <section class="hero"><div><div class="eyebrow">IMMUNIZATION WORKSPACE</div><h1>接种工作台</h1><p>浏览模拟接种资料、人员与疫苗接种趋势。完整系统包含工作人员登录、权限控制及 SQLite 数据操作。</p></div><div class="hero-actions"><button type="button" class="button" data-view="vaccination_records">浏览接种记录</button><button type="button" class="button outline" data-view="statistics">查看统计汇总</button></div></section>
    <div class="notice"><strong>展示版说明</strong><span>本页只展示模拟数据，可搜索和查看详情。GitHub Pages 无法运行 Python 与 SQLite；需要体验登录和增删改查，请下载仓库，在电脑上运行完整版本。</span></div>
    <section class="metrics" aria-label="示例数据概况">
      ${metric("接种人数", data.tables.recipients.length, "接种人档案", "♧")}
      ${metric("疫苗种类", data.tables.vaccines.length, "疫苗产品资料", "✚", "teal")}
      ${metric("接种点数", data.tables.vaccination_sites.length, "可管理接种点", "⌖", "violet")}
      ${metric("接种记录", data.tables.vaccination_records.length, "已登记接种剂次", "▤", "orange")}
    </section>
    <section class="grid-two"><div class="panel"><div class="panel-head"><div><h2>最近接种记录</h2><p>按接种时间显示最近 6 条</p></div><button type="button" class="text-link" data-view="vaccination_records">查看全部</button></div><div class="table-scroll"><table><thead><tr><th>接种人</th><th>疫苗</th><th>接种点</th><th>剂次</th><th>时间</th></tr></thead><tbody>${recent.map((row) => `<tr><td class="strong">${escapeHtml(row.recipient_name)}</td><td>${escapeHtml(row.vaccine_name)}</td><td>${escapeHtml(row.site_name)}</td><td><span class="dose">第 ${row.dose_no} 剂</span></td><td>${escapeHtml(row.vaccinated_at)}</td></tr>`).join("")}</tbody></table></div></div><div class="panel"><div class="panel-head"><div><h2>疫苗接种排行</h2><p>按已登记剂次数排序</p></div><button type="button" class="text-link" data-view="statistics">完整排行</button></div><div class="rank-list">${ranking(data.statistics, 5)}</div></div></section>
  `;
}

function cell(key, value) {
  if (key === "dose_no") return `<span class="dose">第 ${escapeHtml(value)} 剂</span>`;
  return escapeHtml(value);
}

function renderTable(table) {
  const spec = specs[table];
  root.innerHTML = `<div class="section-head"><div><div class="eyebrow">DATA MANAGEMENT</div><h1>${spec.label}管理</h1><p>${spec.description}</p></div><span class="read-only">在线只读展示</span></div><div class="notice"><strong>完整功能</strong><span>下载仓库后运行本地 SQLite 版，可登录并按角色权限新增、修改或删除${spec.label}数据。</span></div><section class="panel"><div class="toolbar"><input id="table-search" type="search" placeholder="搜索${spec.label}数据" aria-label="搜索${spec.label}数据" maxlength="80"><span id="result-count"></span></div><div id="table-results"></div></section>`;
  document.getElementById("table-search").value = state.search;
  document.getElementById("table-search").addEventListener("input", (event) => { state.search = event.target.value.trim(); state.page = 1; renderTableRows(); });
  renderTableRows();
}

function renderTableRows() {
  const table = state.view;
  const spec = specs[table];
  const term = state.search.toLocaleLowerCase();
  const matching = allRows(table).filter((row) => !term || Object.values(row).some((value) => String(value ?? "").toLocaleLowerCase().includes(term)));
  const pages = Math.max(1, Math.ceil(matching.length / state.pageSize));
  state.page = Math.min(state.page, pages);
  const rows = matching.slice((state.page - 1) * state.pageSize, state.page * state.pageSize);
  document.getElementById("result-count").textContent = `共 ${matching.length} 条${term ? "匹配" : "示例"}记录`;
  const headings = spec.columns.map(([, label]) => `<th>${label}</th>`).join("");
  const body = rows.length ? rows.map((row) => `<tr>${spec.columns.map(([key]) => `<td${key === spec.pk ? ' class="strong"' : ""}>${cell(key, row[key])}</td>`).join("")}<td><button type="button" class="action" data-detail="${table}:${row[spec.pk]}">查看</button></td></tr>`).join("") : `<tr><td colspan="${spec.columns.length + 1}" class="empty">没有匹配的数据</td></tr>`;
  document.getElementById("table-results").innerHTML = `<div class="table-scroll"><table><thead><tr>${headings}<th>操作</th></tr></thead><tbody>${body}</tbody></table></div><div class="pagination"><span>第 ${state.page} / ${pages} 页</span><div><button type="button" data-page="prev" ${state.page === 1 ? "disabled" : ""}>上一页</button><button type="button" data-page="next" ${state.page === pages ? "disabled" : ""}>下一页</button></div></div>`;
}

function renderStatistics() {
  const rows = state.data.statistics;
  const maximum = Math.max(1, ...rows.map((row) => row.vaccination_count));
  const total = rows.reduce((sum, row) => sum + row.vaccination_count, 0);
  root.innerHTML = `<div class="section-head"><div><div class="eyebrow">DATA INSIGHTS</div><h1>统计汇总</h1><p>按疫苗汇总接种剂次数和去重接种人数</p></div><span class="read-only">示例数据</span></div><div class="notice"><strong>统计口径</strong><span>每条接种记录计 1 次；同一种疫苗的接种人数按接种人去重。统计结果来自演示数据快照。</span></div><section class="stats-grid"><div class="panel"><div class="panel-head"><div><h2>疫苗接种剂次排行</h2><p>按剂次数从高到低排列</p></div></div><div class="stats-list">${rows.map((row, i) => `<div class="stat-row"><span class="rank-number">${i + 1}</span><span>${escapeHtml(row.vaccine_name)}</span><div class="bar"><span style="width:${Math.max(3, row.vaccination_count / maximum * 100)}%"></span></div><strong>${row.vaccination_count} 次</strong></div>`).join("")}</div></div><div class="panel"><div class="panel-head"><div><h2>汇总指标</h2><p>由完整系统的后台计算</p></div></div><div class="summary"><div class="summary-item"><span>累计接种剂次</span><strong>${total}</strong></div><div class="summary-item"><span>有接种记录的疫苗</span><strong>${rows.filter((row) => row.vaccination_count).length} / ${rows.length}</strong></div><div class="summary-item"><span>接种人数合计（按疫苗分别去重）</span><strong>${rows.reduce((sum, row) => sum + row.recipient_count, 0)}</strong></div><div class="summary-item"><span>工作人员账号</span><strong>${state.data.tables.staff.length}</strong></div></div></div></section>`;
}

function openDetail(table, id) {
  const spec = specs[table];
  const row = allRows(table).find((item) => item[spec.pk] === Number(id));
  if (!row) return;
  document.getElementById("dialog-title").textContent = `${spec.label}详情`;
  const fields = table === "vaccination_records" ? [...spec.columns, ["recipient_id", "接种人编号"], ["vaccine_id", "疫苗编号"], ["site_id", "接种点编号"], ["vaccinator_id", "接种员编号"]] : spec.columns;
  document.getElementById("detail-grid").innerHTML = fields.map(([key, label]) => `<div><small>${escapeHtml(label)}</small><strong>${escapeHtml(row[key])}</strong></div>`).join("");
  dialog.showModal();
}

function navigate(view) {
  if (!state.data || (view !== "overview" && view !== "statistics" && !specs[view])) return;
  state.view = view;
  state.page = 1;
  state.search = "";
  document.querySelectorAll("[data-view].nav-item").forEach((item) => item.classList.toggle("active", item.dataset.view === view));
  document.getElementById("breadcrumb").textContent = view === "overview" ? "总览看板" : view === "statistics" ? "统计汇总" : specs[view].label + "管理";
  if (view === "overview") renderOverview();
  else if (view === "statistics") renderStatistics();
  else renderTable(view);
  window.scrollTo({ top: 0, behavior: "instant" });
}

document.addEventListener("click", (event) => {
  const nav = event.target.closest("[data-view]");
  if (nav) { navigate(nav.dataset.view); return; }
  const detail = event.target.closest("[data-detail]");
  if (detail) { const [table, id] = detail.dataset.detail.split(":"); openDetail(table, id); return; }
  const page = event.target.closest("[data-page]");
  if (page && !page.disabled) { state.page += page.dataset.page === "next" ? 1 : -1; renderTableRows(); }
});
document.getElementById("close-dialog").addEventListener("click", () => dialog.close());
document.getElementById("dialog-done").addEventListener("click", () => dialog.close());
dialog.addEventListener("click", (event) => { if (event.target === dialog) dialog.close(); });

fetch("./demo_data.json", { cache: "no-store" }).then((response) => {
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}).then((data) => { state.data = data; navigate("overview"); }).catch((error) => {
  root.innerHTML = `<div class="panel empty">示例数据读取失败：${escapeHtml(error.message)}。请通过网站地址访问展示页。</div>`;
});
