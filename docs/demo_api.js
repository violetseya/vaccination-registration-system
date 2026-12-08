// GitHub Pages 演示适配层：沿用本地看板的页面和交互，数据只留在访问者的浏览器。
// 这是公开的课程模拟数据，不连接 SQLite，也不提供真实身份认证。
(() => {
  "use strict";

  const originalFetch = window.fetch.bind(window);
  const DATA_KEY = "vaccination-pages-demo-v3";
  const SESSION_KEY = "vaccination-pages-session-v3";
  const TABLES = ["recipients", "vaccines", "vaccination_sites", "staff", "vaccination_records"];
  const PK = { recipients: "recipient_id", vaccines: "vaccine_id", vaccination_sites: "site_id", staff: "staff_id", vaccination_records: "record_id" };
  let initialPromise;
  let model;

  class ApiFault extends Error {
    constructor(status, message) { super(message); this.status = status; }
  }
  const fail = (status, message) => { throw new ApiFault(status, message); };
  const number = (value, label = "编号") => {
    const text = String(value ?? "");
    if (!/^\d+$/.test(text) || Number(text) < 1 || !Number.isSafeInteger(Number(text))) fail(400, `${label}必须是正整数`);
    return Number(text);
  };
  const copy = (value) => JSON.parse(JSON.stringify(value));

  async function ready() {
    if (!initialPromise) {
      initialPromise = originalFetch("./demo_data.json", { cache: "no-store" }).then((response) => {
        if (!response.ok) throw new Error("模拟数据无法加载");
        return response.json();
      });
    }
    const initial = await initialPromise;
    if (!model) {
      try {
        const saved = JSON.parse(localStorage.getItem(DATA_KEY) || "null");
        model = saved && saved.version === 3 && saved.tables ? saved : { version: 3, tables: copy(initial.tables) };
      } catch {
        model = { version: 3, tables: copy(initial.tables) };
      }
    }
    return initial;
  }

  function persist() {
    try { localStorage.setItem(DATA_KEY, JSON.stringify(model)); }
    catch { fail(500, "浏览器无法保存演示数据，请检查存储空间或隐私设置"); }
  }

  function currentUser() {
    const id = Number(sessionStorage.getItem(SESSION_KEY));
    const row = model.tables.staff.find((item) => item.staff_id === id && item.status === "启用");
    return row ? publicStaff(row) : null;
  }

  function publicStaff(row) {
    if (!row) return null;
    const { staff_id, username, full_name, role, status } = row;
    return { staff_id, username, full_name, role, status };
  }

  function recordDetails(row) {
    const p = model.tables.recipients.find((item) => item.recipient_id === row.recipient_id);
    const v = model.tables.vaccines.find((item) => item.vaccine_id === row.vaccine_id);
    const s = model.tables.vaccination_sites.find((item) => item.site_id === row.site_id);
    const w = model.tables.staff.find((item) => item.staff_id === row.vaccinator_id);
    return { ...row, recipient_name: p?.full_name || "", recipient_document_no: p?.document_no || "",
      vaccine_name: v?.vaccine_name || "", site_name: s?.site_name || "", vaccinator_name: w?.full_name || "" };
  }

  function list(table) {
    if (table === "staff") return model.tables.staff.map(publicStaff).sort((a, b) => a.staff_id - b.staff_id);
    if (table === "vaccination_records") return model.tables.vaccination_records.map(recordDetails)
      .sort((a, b) => b.vaccinated_at.localeCompare(a.vaccinated_at) || b.record_id - a.record_id);
    return [...model.tables[table]].sort((a, b) => a[PK[table]] - b[PK[table]]);
  }

  function get(table, id) {
    const key = number(id, "记录编号");
    const row = model.tables[table].find((item) => item[PK[table]] === key);
    if (!row) return null;
    return table === "staff" ? publicStaff(row) : table === "vaccination_records" ? recordDetails(row) : copy(row);
  }

  function stats() {
    return model.tables.vaccines.map((vaccine) => {
      const records = model.tables.vaccination_records.filter((row) => row.vaccine_id === vaccine.vaccine_id);
      return { vaccine_id: vaccine.vaccine_id, vaccine_name: vaccine.vaccine_name,
        vaccination_count: records.length, recipient_count: new Set(records.map((row) => row.recipient_id)).size };
    }).sort((a, b) => b.vaccination_count - a.vaccination_count || a.vaccine_id - b.vaccine_id);
  }

  function overview() {
    return { counts: Object.fromEntries(TABLES.map((table) => [table, model.tables[table].length])),
      recent_records: list("vaccination_records").slice(0, 6) };
  }

  function can(user, table, method) {
    if (method === "GET") return table !== "staff" || user.role === "管理员";
    if (table === "staff") return user.role === "管理员";
    if (table === "vaccination_records") return user.role === "接种员";
    return user.role === "管理员" || user.role === "登记员";
  }

  function bodyOf(options) {
    try {
      const value = JSON.parse(options.body || "{}");
      if (!value || typeof value !== "object" || Array.isArray(value)) fail(400, "请求内容必须是对象");
      return value;
    } catch (error) {
      if (error instanceof ApiFault) throw error;
      fail(400, "请求内容格式无效");
    }
  }

  function normalized(field, value) {
    const raw = String(value ?? "").trim();
    if (!raw) fail(400, `${field.label}不能为空`);
    if (field.kind === "positive_int") return number(raw, field.label);
    if (field.choices?.length && !field.choices.includes(raw)) fail(400, `${field.label}的选项无效`);
    if (field.kind === "date" && !/^\d{4}-\d{2}-\d{2}$/.test(raw)) fail(400, `${field.label}日期格式无效`);
    if (field.kind === "datetime" && !/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(raw)) fail(400, `${field.label}时间格式无效`);
    return raw;
  }

  function fieldsFor(initial, table, payload, partial) {
    const spec = initial.metadata.find((item) => item.name === table);
    const fields = spec.fields.filter((item) => item.name !== "password" && item.name !== "vaccinator_id");
    const allowed = new Set(fields.map((item) => item.name));
    if (table === "staff") allowed.add("password");
    for (const key of Object.keys(payload)) if (!allowed.has(key)) fail(400, `${spec.label}不允许修改字段：${key}`);
    const result = {};
    for (const field of fields) {
      if (field.name in payload) result[field.name] = normalized(field, payload[field.name]);
      else if (!partial && field.default !== null && field.default !== undefined) result[field.name] = field.default;
      else if (!partial && !(table === "vaccination_records" && field.name === "dose_no")) fail(400, `缺少必填字段：${field.label}`);
    }
    if (table === "staff" && "password" in payload) result.password = String(payload.password ?? "");
    return result;
  }

  function unique(table, row, ignoredId = null) {
    const checks = {
      recipients: [["document_type", "document_no"]],
      vaccines: [["approval_no"]],
      vaccination_sites: [["site_name", "address"]],
      staff: [["username"]],
      vaccination_records: [["recipient_id", "vaccine_id", "dose_no"]],
    };
    for (const keys of checks[table]) {
      if (model.tables[table].some((item) => item[PK[table]] !== ignoredId && keys.every((key) => item[key] === row[key]))) {
        fail(409, `数据重复，违反唯一约束：${keys.join("、")}`);
      }
    }
  }

  function active(table, id, label) {
    const row = model.tables[table].find((item) => item[PK[table]] === id);
    if (!row) fail(400, `所选${label}不存在，请重新选择`);
    if (row.status !== "启用") fail(400, `所选${label}已停用，不能用于新接种记录`);
  }

  function nextDose(recipient, vaccine) {
    if (!model.tables.recipients.some((row) => row.recipient_id === recipient)) fail(400, "所选接种人不存在");
    if (!model.tables.vaccines.some((row) => row.vaccine_id === vaccine)) fail(400, "所选疫苗不存在");
    const group = model.tables.vaccination_records.filter((row) => row.recipient_id === recipient && row.vaccine_id === vaccine);
    const maximum = Math.max(0, ...group.map((row) => row.dose_no));
    if (group.length !== maximum) fail(400, "此疫苗的历史剂次不连续，请先核对已有记录");
    return maximum + 1;
  }

  function doseFor(record, recipient, vaccine) {
    if (record.recipient_id === recipient && record.vaccine_id === vaccine) return record.dose_no;
    const oldGroup = model.tables.vaccination_records.filter((row) => row.recipient_id === record.recipient_id && row.vaccine_id === record.vaccine_id);
    if (record.dose_no !== Math.max(...oldGroup.map((row) => row.dose_no))) fail(400, "此记录后面还有同疫苗剂次，不能更换接种人或疫苗");
    return nextDose(recipient, vaccine);
  }

  function doseInfo(query) {
    const recipient = number(query.get("recipient_id"), "接种人编号");
    const vaccine = number(query.get("vaccine_id"), "疫苗编号");
    const vaccineRow = model.tables.vaccines.find((row) => row.vaccine_id === vaccine);
    if (!vaccineRow) fail(400, "所选疫苗不存在");
    const current = query.get("record_id") ? model.tables.vaccination_records.find((row) => row.record_id === number(query.get("record_id"))) : null;
    if (query.get("record_id") && !current) fail(400, "找不到这条接种记录");
    const dose = current ? doseFor(current, recipient, vaccine) : nextDose(recipient, vaccine);
    const group = model.tables.vaccination_records.filter((row) => row.recipient_id === recipient && row.vaccine_id === vaccine);
    const previous = group.find((row) => row.dose_no === dose - 1);
    const following = group.find((row) => row.dose_no === dose + 1);
    return { dose_no: dose, previous_doses: dose - 1, standard_doses: vaccineRow.standard_doses,
      vaccine_status: vaccineRow.status, previous_vaccinated_at: previous?.vaccinated_at || null,
      next_vaccinated_at: following?.vaccinated_at || null };
  }

  function searchCandidates(table, query) {
    const term = (query.get("q") || "").trim().toLocaleLowerCase();
    if (term.length > 80) fail(400, "搜索词不能超过 80 个字符");
    const fields = {
      recipients: ["recipient_id", "full_name", "document_no", "contact_phone"],
      vaccines: ["vaccine_id", "vaccine_name", "manufacturer", "vaccine_type", "approval_no"],
      vaccination_sites: ["site_id", "site_name", "district", "address", "contact_phone"],
    }[table];
    const rows = model.tables[table].filter((row) => (table === "recipients" || row.status === "启用") &&
      (!term || fields.some((field) => String(row[field]).toLocaleLowerCase().includes(term))));
    return { results: rows.slice(0, 20).map(copy), has_more: rows.length > 20 };
  }

  function batches(query) {
    const vaccine = number(query.get("vaccine_id"), "疫苗编号");
    const term = (query.get("q") || "").trim().toLocaleLowerCase();
    const values = [...new Set(model.tables.vaccination_records.filter((row) => row.vaccine_id === vaccine && row.batch_no.toLocaleLowerCase().includes(term)).map((row) => row.batch_no))].sort();
    return { results: values.slice(0, 20), has_more: values.length > 20 };
  }

  function pageOf(table, query) {
    const term = (query.get("q") || "").trim().toLocaleLowerCase();
    if (term.length > 80) fail(400, "搜索词不能超过 80 个字符");
    const pageSize = number(query.get("page_size") || 9, "每页条数");
    if (pageSize > 100) fail(400, "每页最多显示 100 条记录");
    const rows = list(table).filter((row) => !term || Object.values(row).some((value) => String(value ?? "").toLocaleLowerCase().includes(term)));
    const page = Math.min(number(query.get("page") || 1, "页码"), Math.max(1, Math.ceil(rows.length / pageSize)));
    return { records: rows.slice((page - 1) * pageSize, page * pageSize), total: rows.length, page, page_size: pageSize };
  }

  async function passwordDigest(password) {
    const bytes = new TextEncoder().encode(`vaccination-pages-demo-v3|${password}`);
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  }

  function seedPassword(staffId) {
    if (staffId === 11) return "AdminDemo2026!";
    if (staffId === 12) return "RegisterDemo2026!";
    if (staffId >= 1 && staffId <= 10) return `VaxDemo${String(staffId).padStart(2, "0")}!`;
    return null;
  }

  async function passwordMatches(row, password) {
    if (row.demo_password_digest) return row.demo_password_digest === await passwordDigest(password);
    return seedPassword(row.staff_id) === password;
  }

  async function create(initial, table, payload, user) {
    if (table === "vaccination_records" && ("vaccinator_id" in payload || "vaccinator_name" in payload)) fail(400, "接种人员身份由当前登录账号确定，不能手动指定");
    const values = fieldsFor(initial, table, payload, false);
    if (table === "staff") {
      values.username = values.username.toLowerCase();
      if (!/^[a-z][a-z0-9_]{2,31}$/.test(values.username)) fail(400, "登录账号需为 3～32 位英文字母、数字或下划线，且以字母开头");
      if ((values.password || "").length < 10) fail(400, "登录密码至少 10 个字符");
      values.demo_password_digest = await passwordDigest(values.password);
      delete values.password;
    }
    if (table === "vaccination_records") {
      active("vaccines", values.vaccine_id, "疫苗");
      active("vaccination_sites", values.site_id, "接种点");
      const dose = nextDose(values.recipient_id, values.vaccine_id);
      if ("dose_no" in values && values.dose_no !== dose) fail(400, `该接种人接种此疫苗应登记第 ${dose} 剂`);
      values.dose_no = dose;
      values.vaccinator_id = user.staff_id;
    }
    const id = Math.max(0, ...model.tables[table].map((row) => row[PK[table]])) + 1;
    const row = { [PK[table]]: id, ...values };
    unique(table, row);
    model.tables[table].push(row);
    persist();
    return { record: get(table, id) };
  }

  async function update(initial, table, id, payload) {
    const key = number(id, "记录编号");
    const original = model.tables[table].find((row) => row[PK[table]] === key);
    if (!original) fail(404, "未找到对应记录");
    if (table === "vaccination_records" && ("vaccinator_id" in payload || "vaccinator_name" in payload)) fail(400, "接种人员身份不可修改");
    const changes = fieldsFor(initial, table, payload, true);
    if (table === "staff") {
      if ("username" in changes) {
        changes.username = changes.username.toLowerCase();
        if (!/^[a-z][a-z0-9_]{2,31}$/.test(changes.username)) fail(400, "登录账号格式无效");
      }
      if (changes.password) {
        if (changes.password.length < 10) fail(400, "登录密码至少 10 个字符");
        changes.demo_password_digest = await passwordDigest(changes.password);
      }
      delete changes.password;
    }
    if (!Object.keys(changes).length) fail(400, "没有需要修改的字段");
    const row = { ...original, ...changes };
    if (table === "staff" && original.role === "管理员" && original.status === "启用" &&
        (row.role !== "管理员" || row.status !== "启用") &&
        model.tables.staff.filter((item) => item.role === "管理员" && item.status === "启用").length <= 1) {
      fail(400, "至少需要保留一个启用的管理员账号");
    }
    if (table === "vaccination_records") {
      if (row.vaccine_id !== original.vaccine_id) active("vaccines", row.vaccine_id, "疫苗");
      if (row.site_id !== original.site_id) active("vaccination_sites", row.site_id, "接种点");
      const dose = doseFor(original, row.recipient_id, row.vaccine_id);
      if ("dose_no" in changes && changes.dose_no !== dose) fail(400, `此接种记录的剂次应为第 ${dose} 剂`);
      row.dose_no = dose;
    }
    unique(table, row, key);
    Object.assign(original, row);
    persist();
    return { record: get(table, key) };
  }

  function remove(table, id) {
    const key = number(id, "记录编号");
    const rows = model.tables[table];
    const row = rows.find((item) => item[PK[table]] === key);
    if (!row) fail(404, "未找到对应记录");
    if (table === "staff" && row.role === "管理员" && row.status === "启用" &&
        rows.filter((item) => item.role === "管理员" && item.status === "启用").length <= 1) {
      fail(400, "至少需要保留一个启用的管理员账号");
    }
    if (table === "vaccination_records") {
      const group = rows.filter((item) => item.recipient_id === row.recipient_id && item.vaccine_id === row.vaccine_id);
      if (row.dose_no !== Math.max(...group.map((item) => item.dose_no))) fail(400, "请先删除后续剂次，再删除这条记录");
    } else {
      const foreignKey = { recipients: "recipient_id", vaccines: "vaccine_id", vaccination_sites: "site_id", staff: "vaccinator_id" }[table];
      if (model.tables.vaccination_records.some((item) => item[foreignKey] === key)) fail(409, "外键约束失败：已有接种记录引用此行");
    }
    rows.splice(rows.indexOf(row), 1);
    persist();
    return { deleted: true };
  }

  async function route(url, options, initial) {
    const method = (options.method || "GET").toUpperCase();
    const path = url.pathname;
    if (path === "/api/health" && method === "GET") return { status: "ok", database: "浏览器演示数据" };
    if (path === "/api/login" && method === "POST") {
      const payload = bodyOf(options);
      const username = String(payload.username ?? "").trim().toLowerCase();
      const row = model.tables.staff.find((item) => item.username === username && item.status === "启用");
      if (!row || !(await passwordMatches(row, String(payload.password ?? "")))) fail(401, "账号或密码错误，或账号已停用");
      sessionStorage.setItem(SESSION_KEY, String(row.staff_id));
      return { user: publicStaff(row) };
    }
    if (path === "/api/logout" && method === "POST") { sessionStorage.removeItem(SESSION_KEY); return { logged_out: true }; }
    const user = currentUser();
    if (!user) fail(401, "请先登录工作人员账号");
    if (path === "/api/me" && method === "GET") return { user };
    if (path === "/api/meta" && method === "GET") return { tables: initial.metadata };
    if (path === "/api/overview" && method === "GET") return overview();
    if (path === "/api/stats/vaccines" && method === "GET") return { rows: stats() };
    if (path === "/api/lookups" && method === "GET") return { lookups: {
      vaccines: list("vaccines").map((row) => ({ id: row.vaccine_id, label: row.vaccine_name })),
      vaccination_sites: list("vaccination_sites").map((row) => ({ id: row.site_id, label: row.site_name })),
    } };
    if (path === "/api/vaccination_records/dose" && method === "GET") return doseInfo(url.searchParams);
    if (path === "/api/suggestions/batches" && method === "GET") return batches(url.searchParams);
    if (path === "/api/recipients/search" && method === "GET") return searchCandidates("recipients", url.searchParams);
    if (path === "/api/vaccines/search" && method === "GET") return searchCandidates("vaccines", url.searchParams);
    if (path === "/api/vaccination_sites/search" && method === "GET") return searchCandidates("vaccination_sites", url.searchParams);
    const match = /^\/api\/records\/([^/]+)(?:\/([^/]+))?$/.exec(path);
    if (!match || !TABLES.includes(match[1])) fail(404, "页面或接口不存在");
    const [, table, id] = match;
    if (!can(user, table, method)) fail(403, "当前账号没有执行此操作的权限");
    if (table === "vaccination_records" && id && ["PATCH", "DELETE"].includes(method)) {
      const record = model.tables.vaccination_records.find((item) => item.record_id === number(id));
      if (record && record.vaccinator_id !== user.staff_id) fail(403, "只能修改或删除本人确认的接种记录");
    }
    if (!id && method === "GET") {
      return [...url.searchParams.keys()].some((key) => ["q", "page", "page_size"].includes(key))
        ? pageOf(table, url.searchParams) : { records: list(table) };
    }
    if (id && method === "GET") {
      const record = get(table, id);
      if (!record) fail(404, "未找到对应记录");
      return { record };
    }
    if (!id && method === "POST") return create(initial, table, bodyOf(options), user);
    if (id && method === "PATCH") return update(initial, table, id, bodyOf(options));
    if (id && method === "DELETE") return remove(table, id);
    fail(405, "此接口不支持该操作");
  }

  window.fetch = async (input, options = {}) => {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    if (!url.pathname.startsWith("/api/")) return originalFetch(input, options);
    if (options.signal?.aborted) throw new DOMException("请求已取消", "AbortError");
    try {
      const initial = await ready();
      if (options.signal?.aborted) throw new DOMException("请求已取消", "AbortError");
      const payload = await route(url, options, initial);
      const status = url.pathname.startsWith("/api/records/") && (options.method || "GET").toUpperCase() === "POST" ? 201 : 200;
      return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json; charset=utf-8" } });
    } catch (error) {
      if (error.name === "AbortError") throw error;
      const status = error instanceof ApiFault ? error.status : 500;
      return new Response(JSON.stringify({ error: error.message || "浏览器演示数据处理失败" }),
        { status, headers: { "Content-Type": "application/json; charset=utf-8" } });
    }
  };
})();
