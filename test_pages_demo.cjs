// 检查 GitHub Pages 与本地看板布局一致，并验证浏览器演示接口。
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { webcrypto } = require("node:crypto");

const base = __dirname;
const read = (name) => fs.readFileSync(path.join(base, name), "utf8").replace(/\r\n/g, "\n");
const localHtml = read("dashboard/index.html");
const pagesHtml = read("docs/index.html")
  .replace('href="./style.css"', 'href="/style.css"')
  .replace('  <script src="./demo_api.js" defer></script>\n', "")
  .replace('src="./app.js"', 'src="/app.js"')
  .replace("<strong>在线演示</strong><small>数据仅保存在此浏览器</small>", "<strong>本地 SQLite</strong><small>数据仅保存在这台电脑</small>")
  .replace("课程演示账号见仓库 README.md；数据仅保存在此浏览器，请勿输入真实个人信息。", "课程演示账号见 README.md；请勿用于真实个人信息。");
assert.equal(pagesHtml, localHtml, "Pages 与本地版的 HTML 布局不一致");
assert.equal(read("docs/style.css"), read("dashboard/style.css"), "Pages 与本地版的 CSS 不一致");
const stylesheet = read("dashboard/style.css");
assert.match(stylesheet, /\.modal form \{[^}]*flex: 1 1 auto/,
  "弹窗表单必须占据可用高度，避免底部操作按钮被裁切");
assert.match(stylesheet, /\.modal-body \{[^}]*min-height: 0; overflow-y: auto/,
  "弹窗内容区必须能单独滚动");
assert.doesNotMatch(stylesheet.match(/\.shortcut-pair \{[^}]*\}/)?.[0] ?? "", /border|background|padding/,
  "快捷入口不应有包住按钮的第二层边框");
const pagesApp = read("docs/app.js")
  .replace("<i></i>浏览器演示数据", "<i></i>本地 SQLite 已连接")
  .replace("填写下方信息后保存到当前浏览器的演示数据", "填写下方信息后保存到 SQLite 数据库");
assert.equal(pagesApp, read("dashboard/app.js"), "Pages 与本地版的交互代码不一致");

const data = JSON.parse(read("docs/demo_data.json"));
assert.equal(data.metadata.length, 5);
assert.ok(data.tables.vaccination_records.length >= 21);
assert.doesNotMatch(JSON.stringify(data), /password_hash/);
assert.deepEqual(data.tables.staff.map((row) => row.username), data.tables.staff.map((row) => String(row.staff_id).padStart(3, "0")));
assert.equal(data.metadata.find((table) => table.name === "staff").fields.some((field) => field.name === "password"), false);
assert.deepEqual(data.metadata.find((table) => table.name === "staff").fields.find((field) => field.name === "role").choices,
  ["管理员", "接种员"]);

function fakeStorage() {
  const values = new Map();
  return {
    getItem(key) { return values.get(key) ?? null; },
    setItem(key, value) { values.set(key, String(value)); },
    removeItem(key) { values.delete(key); },
  };
}

const localStorage = fakeStorage();
const sessionStorage = fakeStorage();
const oldBrowserData = { version: 3, tables: structuredClone(data.tables) };
oldBrowserData.tables.staff[0].username = "vax01";
oldBrowserData.tables.staff[0].demo_password_digest = "old-demo-digest";
oldBrowserData.tables.staff[11].role = "登记员";
oldBrowserData.tables.staff[11].full_name = "演示登记员";
localStorage.setItem("vaccination-pages-demo-v3", JSON.stringify(oldBrowserData));
const window = {
  fetch: async (url) => {
    if (String(url).includes("demo_data.json")) return new Response(JSON.stringify(data), { status: 200 });
    throw new Error(`Unexpected network call: ${url}`);
  },
};
const context = vm.createContext({ window, location: { href: "https://violetseya.github.io/vaccination-registration-system/" },
  localStorage, sessionStorage, Response, URL, DOMException, TextEncoder, crypto: webcrypto });
vm.runInContext(read("docs/demo_api.js"), context);

async function call(pathname, method = "GET", body = undefined) {
  const response = await window.fetch(pathname, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
  return { status: response.status, body: await response.json() };
}

(async () => {
  assert.equal((await call("/api/me")).status, 401);
  const admin = await call("/api/login", "POST", { username: "011", password: "随便输入" });
  assert.equal(admin.status, 200);
  assert.equal(admin.body.user.role, "管理员");
  assert.equal((await call("/api/login", "POST", { username: "011", password: "" })).status, 200);
  assert.equal((await call("/api/login", "POST", { username: "999", password: "随便输入" })).status, 401);
  assert.doesNotMatch(localStorage.getItem("vaccination-pages-demo-v3"), /demo_password_digest|vax01/);
  assert.doesNotMatch(localStorage.getItem("vaccination-pages-demo-v3"), /登记员/);
  assert.equal((await call("/api/login", "POST", { username: "012", password: "任意" })).body.user.role, "管理员");
  assert.equal((await call("/api/meta")).body.tables.length, 5);
  assert.equal((await call("/api/records/staff?page=1")).status, 200);
  assert.equal((await call("/api/records/vaccination_records", "POST", {})).status, 403);

  const newStaff = await call("/api/records/staff", "POST", {
    full_name: "网页演示接种员", role: "接种员", status: "启用",
  });
  assert.equal(newStaff.status, 201, JSON.stringify(newStaff.body));
  assert.equal((await call("/api/records/staff", "POST", {
    full_name: "旧角色", role: "登记员", status: "启用",
  })).status, 400);
  const newAccount = newStaff.body.record.username;
  assert.equal(newAccount, String(newStaff.body.record.staff_id).padStart(3, "0"));
  assert.equal((await call(`/api/records/staff/${newStaff.body.record.staff_id}`, "PATCH", { username: "999" })).status, 400);
  await call("/api/logout", "POST");
  assert.equal((await call("/api/login", "POST", { username: newAccount, password: "任意" })).status, 200);
  await call("/api/logout", "POST");

  const vaccinator = await call("/api/login", "POST", { username: "001", password: "任意" });
  assert.equal(vaccinator.status, 200);
  assert.equal((await call("/api/records/vaccines", "POST", {})).status, 403);
  assert.equal((await call("/api/records/vaccination_sites", "POST", {})).status, 403);
  const newRecipient = await call("/api/records/recipients", "POST", {
    full_name: "网页补录接种人", document_type: "其他证件", document_no: "DEMO-PAGES-P",
    birth_date: "2000-01-01", gender: "未说明", contact_phone: "00000009997",
  });
  assert.equal(newRecipient.status, 201, JSON.stringify(newRecipient.body));
  assert.equal((await call(`/api/records/recipients/${newRecipient.body.record.recipient_id}`, "DELETE")).status, 200);
  const body = { recipient_id: 1, vaccine_id: 3, site_id: 1, batch_no: "DEMO-PAGES-B1", vaccinated_at: "2026-12-08 19:00:00" };
  assert.equal((await call("/api/records/vaccination_records", "POST", { ...body, vaccinator_id: 2 })).status, 400);
  const before = (await call("/api/stats/vaccines")).body.rows.find((row) => row.vaccine_id === 3).vaccination_count;
  const created = await call("/api/records/vaccination_records", "POST", body);
  assert.equal(created.status, 201, JSON.stringify(created.body));
  assert.equal(created.body.record.vaccinator_id, vaccinator.body.user.staff_id);
  assert.equal((await call("/api/stats/vaccines")).body.rows.find((row) => row.vaccine_id === 3).vaccination_count, before + 1);
  assert.ok((await call("/api/records/vaccination_records?q=DEMO-PAGES-B1&page=1")).body.total >= 1);
  const id = created.body.record.record_id;
  await call("/api/logout", "POST");
  await call("/api/login", "POST", { username: "002", password: "任意" });
  assert.equal((await call(`/api/records/vaccination_records/${id}`, "PATCH", { batch_no: "FORGED" })).status, 403);
  assert.ok(localStorage.getItem("vaccination-pages-demo-v3"), "演示操作未保存到浏览器存储");
  console.log("Pages 检查通过：页面一致；编号账号、任意演示密码、旧浏览器数据迁移、权限、搜索和统计正常。");
})().catch((error) => { console.error(error); process.exitCode = 1; });
