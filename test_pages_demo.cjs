// GitHub Pages 展示版的无浏览器功能检查。
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const docs = path.join(__dirname, "docs");
const data = JSON.parse(fs.readFileSync(path.join(docs, "demo_data.json"), "utf8"));
assert.equal(data.tables.vaccination_records.length, 21);
assert.doesNotMatch(JSON.stringify(data), /password_hash/);

const elements = new Map();
const root = { innerHTML: "" };
const dialog = { showModal() { this.open = true; }, close() { this.open = false; }, addEventListener() {} };
const document = {
  getElementById(id) {
    if (id === "main-content") return root;
    if (id === "detail-dialog") return dialog;
    if (!elements.has(id)) elements.set(id, { innerHTML: "", textContent: "", value: "", addEventListener() {} });
    return elements.get(id);
  },
  querySelectorAll() { return []; },
  addEventListener() {},
};
const context = vm.createContext({
  document,
  window: { scrollTo() {} },
  fetch: async () => ({ ok: true, json: async () => data }),
});
vm.runInContext(fs.readFileSync(path.join(docs, "demo.js"), "utf8"), context);

setImmediate(() => {
  assert.match(root.innerHTML, /接种工作台/);
  assert.match(root.innerHTML, /只展示模拟数据/);
  vm.runInContext('navigate("vaccination_records")', context);
  assert.match(elements.get("table-results").innerHTML, /查看/);
  vm.runInContext('state.search="DEMO-V02-B2"; renderTableRows()', context);
  assert.match(elements.get("result-count").textContent, /2 条匹配/);
  vm.runInContext('navigate("statistics")', context);
  assert.match(root.innerHTML, /累计接种剂次/);
  console.log("Pages 展示版检查通过：数据加载、记录搜索和统计可用，未包含密码摘要。");
});
