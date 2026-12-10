// 无浏览器依赖的前台回归检查：接种员身份不可编辑，权限按钮按记录归属显示。
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "dashboard", "app.js"), "utf8");
const logic = source.split('document.addEventListener("click"')[0];
const elements = new Map();
const root = { innerHTML: "", querySelectorAll: () => [], hidden: true };
const document = {
  body: { style: {} },
  getElementById(id) {
    if (id === "main-content") return root;
    if (!elements.has(id)) elements.set(id, { innerHTML: "", textContent: "", hidden: true, value: "", focus() {}, querySelector: () => ({ focus() {} }) });
    return elements.get(id);
  },
  querySelector: () => root,
};
const context = vm.createContext({ document, setTimeout, clearTimeout });
vm.runInContext(logic, context);
const pageHtml = fs.readFileSync(path.join(__dirname, "dashboard", "index.html"), "utf8");
assert.doesNotMatch(pageHtml, /id="menu-screen"/);
assert.deepEqual([...pageHtml.matchAll(/class="nav-item(?: active)?" data-view="([^"]+)"/g)]
  .slice(0, 2).map((match) => match[1]), ["overview", "vaccination_records"]);
assert.match(pageHtml, />系统首页</);
assert.match(pageHtml, /class="side-nav"[\s\S]*data-view="vaccination_records"[\s\S]*data-view="statistics"/);
assert.match(source, /navigate\(nav\.dataset\.view\)/);
vm.runInContext(`showLogin()`, context);
assert.equal(elements.get("login-screen").hidden, false);
assert.equal(root.hidden, true);
vm.runInContext(`
  state.user = { staff_id: 1, full_name: "测试接种员", role: "接种员" };
  state.meta.vaccination_records = { pk: "record_id", label: "接种记录", fields: [] };
  state.rows = [
    { record_id: 101, vaccinator_id: 1, vaccinator_name: "测试接种员" },
    { record_id: 102, vaccinator_id: 2, vaccinator_name: "其他接种员" }
  ];
  state.total = 2;
  renderTableRows("vaccination_records");
`, context);
assert.equal(vm.runInContext(`canAdd("recipients")`, context), true);
assert.equal(vm.runInContext(`canAdd("vaccines")`, context), false);
assert.equal(vm.runInContext(`canAdd("vaccination_sites")`, context), false);
const html = elements.get("table-content").innerHTML;
assert.equal((html.match(/data-action="edit"/g) || []).length, 1);
assert.equal((html.match(/data-action="delete"/g) || []).length, 1);
const identity = vm.runInContext(`fieldMarkup("vaccination_records", {name:"vaccinator_id",label:"接种人员编号",choices:[]}, {})`, context);
assert.match(identity, /测试接种员/);
assert.doesNotMatch(identity, /name="vaccinator_id"/);
const account = vm.runInContext(`fieldMarkup("staff", {name:"username",label:"登录账号",kind:"readonly",choices:[]}, {staff_id:9,username:"009"})`, context);
assert.match(account, /009/);
assert.doesNotMatch(account, /name="username"/);
vm.runInContext(`state.user = { staff_id: 11, role: "管理员" }`, context);
assert.equal(vm.runInContext(`canAdd("recipients")`, context), true);
assert.equal(vm.runInContext(`canAdd("vaccines")`, context), true);
assert.equal(vm.runInContext(`canAdd("vaccination_records")`, context), false);
console.log("前台检查通过：两种角色的入口权限正确；账号和接种员身份只读。");
