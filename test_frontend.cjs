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
assert.match(fs.readFileSync(path.join(__dirname, "dashboard", "index.html"), "utf8"), /id="menu-screen"[\s\S]*data-start-view="vaccination_records"/);
assert.match(source.trimEnd(), /showMenu\(\);$/);
vm.runInContext(`showMenu()`, context);
assert.equal(elements.get("menu-screen").hidden, false);
assert.equal(elements.get("login-screen").hidden, true);
vm.runInContext(`showLogin("", "vaccination_records")`, context);
assert.equal(elements.get("menu-screen").hidden, true);
assert.equal(elements.get("login-screen").hidden, false);
assert.match(elements.get("login-target").textContent, /接种记录/);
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
const html = elements.get("table-content").innerHTML;
assert.equal((html.match(/data-action="edit"/g) || []).length, 1);
assert.equal((html.match(/data-action="delete"/g) || []).length, 1);
const identity = vm.runInContext(`fieldMarkup("vaccination_records", {name:"vaccinator_id",label:"接种人员编号",choices:[]}, {})`, context);
assert.match(identity, /测试接种员/);
assert.doesNotMatch(identity, /name="vaccinator_id"/);
const account = vm.runInContext(`fieldMarkup("staff", {name:"username",label:"登录账号",kind:"readonly",choices:[]}, {staff_id:9,username:"009"})`, context);
assert.match(account, /009/);
assert.doesNotMatch(account, /name="username"/);
console.log("前台检查通过：启动先进入功能菜单；选定模块后登录，账号和接种员身份只读。");
