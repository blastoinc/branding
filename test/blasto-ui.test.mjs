// Unit tests for ui/blasto-ui.js. No dependencies: run node --test test/blasto-ui.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL("../" + path, import.meta.url), "utf8");
const source = read("ui/blasto-ui.js");
const contract = JSON.parse(read("contracts/app-switcher-v1.json"));
const BlastoUI = createRequire(import.meta.url)("../ui/blasto-ui.js");

const ORDER = ["command-center", "core", "vibe", "pulse", "bots", "admin"];
const PROD = ["command", "core", "vibe", "pulse", "bots", "admin"].map((host) => `https://${host}.blasto.dev`);
const DEV = PROD.map((url) => url.replace(".blasto.dev", ".dev.blasto.dev"));
const urls = (apps) => apps.map((app) => app.web_url);
const ids = (apps) => Array.from(apps, (app) => app.id);
const tick = () => new Promise((resolve) => setTimeout(resolve, 5));

/* ---------- Just enough DOM: a tree, simple selectors, and events that capture and bubble up to window ---------- */
class Target {
  listeners = [];
  addEventListener(type, fn, capture = false) {
    if (!this.listeners.some((l) => l.type === type && l.fn === fn && l.capture === !!capture)) this.listeners.push({ type, fn, capture: !!capture });
  }
  removeEventListener(type, fn, capture = false) {
    this.listeners = this.listeners.filter((l) => l.type !== type || l.fn !== fn || l.capture !== !!capture);
  }
  run(event, capture) {
    for (const l of [...this.listeners]) if (l.type === event.type && l.capture === capture) l.fn.call(this, event);
  }
}

class Element extends Target {
  nodeType = 1; childNodes = []; parentNode = null; attributes = new Map(); style = {};
  constructor(document, tag) { super(); this.ownerDocument = document; this.localName = tag; }
  getAttribute(name) { return this.attributes.has(name) ? this.attributes.get(name) : null; }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  hasAttribute(name) { return this.attributes.has(name); }
  removeAttribute(name) { this.attributes.delete(name); }
  get id() { return this.getAttribute("id") ?? ""; }
  set id(value) { this.setAttribute("id", value); }
  get className() { return this.getAttribute("class") ?? ""; }
  set className(value) { this.setAttribute("class", value); }
  get hidden() { return this.hasAttribute("hidden"); }
  set hidden(value) { if (value) this.setAttribute("hidden", ""); else this.removeAttribute("hidden"); }
  get href() { return this.hasAttribute("href") ? new URL(this.getAttribute("href"), this.ownerDocument.baseURI).href : ""; }
  get lang() { return this.getAttribute("lang") ?? ""; }
  get classList() {
    const node = this, list = () => node.className.split(/\s+/).filter(Boolean);
    return {
      contains: (name) => list().includes(name),
      add: (name) => { node.className = [...new Set([...list(), name])].join(" "); },
      remove: (name) => { node.className = list().filter((n) => n !== name).join(" "); },
    };
  }
  get dataset() {
    const attribute = (key) => "data-" + key.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
    return new Proxy({}, {
      get: (_, key) => this.getAttribute(attribute(key)) ?? undefined,
      set: (_, key, value) => { this.setAttribute(attribute(key), value); return true; },
    });
  }
  get children() { return this.childNodes.filter((n) => n.nodeType === 1); }
  get firstElementChild() { return this.children[0] ?? null; }
  get textContent() { return this.childNodes.map((n) => (typeof n === "string" ? n : n.textContent)).join(""); }
  set textContent(text) { this.replaceChildren(...(text === "" ? [] : [String(text)])); }
  get isConnected() { return this.ownerDocument.documentElement.contains(this); }
  contains(other) { for (let n = other; n; n = n.parentNode) if (n === this) return true; return false; }
  insert(index, nodes) {
    for (const n of nodes) if (n instanceof Element) { n.remove(); n.parentNode = this; }
    this.childNodes.splice(index, 0, ...nodes);
  }
  append(...nodes) { this.insert(this.childNodes.length, nodes); }
  appendChild(node) { this.append(node); return node; }
  before(node) { this.parentNode.insert(this.parentNode.childNodes.indexOf(this), [node]); }
  insertAdjacentElement(where, node) {
    assert.equal(where, "afterend");
    this.parentNode.insert(this.parentNode.childNodes.indexOf(this) + 1, [node]);
  }
  replaceChildren(...nodes) {
    for (const n of this.children) n.parentNode = null;
    this.childNodes = [];
    this.append(...nodes);
  }
  remove() {
    if (!this.parentNode) return;
    this.parentNode.childNodes = this.parentNode.childNodes.filter((n) => n !== this);
    this.parentNode = null;
  }
  matches(selectors) {
    return selectors.split(",").some((selector) => {
      const parts = selector.trim().match(/^[\w-]+|#[\w-]+|\.[\w-]+|\[[^\]]+\]/g);
      assert.equal(parts?.join(""), selector.trim(), "unsupported selector " + selector);
      return parts.every((part) => {
        if (part[0] === "#") return this.id === part.slice(1);
        if (part[0] === ".") return this.classList.contains(part.slice(1));
        if (part[0] !== "[") return this.localName === part;
        const [, name, value] = part.match(/^\[([\w-]+)(?:="(.*)")?\]$/);
        return this.hasAttribute(name) && (value === undefined || this.getAttribute(name) === value);
      });
    });
  }
  closest(selector) { for (let n = this; n instanceof Element; n = n.parentNode) if (n.matches(selector)) return n; return null; }
  querySelectorAll(selector) { return this.children.flatMap((n) => [...(n.matches(selector) ? [n] : []), ...n.querySelectorAll(selector)]); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }
  focus() { this.ownerDocument.activeElement = this; }
  click(init) { return this.ownerDocument.fire(this, "click", { button: 0, ...init }); }
}

/** Loads the kit into a fresh page. `assigned` records explicit navigations. */
function page({ url = "https://core.dev.blasto.dev/settings", lang = "en", module } = {}) {
  const window = new Target();
  const document = new Target();
  const assigned = [];
  document.baseURI = url;
  document.createElement = (tag) => new Element(document, tag);
  document.createElementNS = (_, tag) => new Element(document, tag);
  document.documentElement = document.createElement("html");
  document.documentElement.setAttribute("lang", lang);
  if (module) document.documentElement.setAttribute("data-module", module);
  document.body = document.createElement("body");
  document.documentElement.append(document.body);
  document.activeElement = document.body;
  document.querySelectorAll = (selector) => document.documentElement.querySelectorAll(selector);
  document.querySelector = (selector) => document.documentElement.querySelector(selector);
  document.getElementById = (id) => document.querySelectorAll("[id]").find((n) => n.id === id) ?? null;
  document.fire = (target, type, init = {}) => {
    const event = { type, target, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, defaultPrevented: false, stopped: false, ...init };
    event.preventDefault = () => { event.defaultPrevented = true; };
    event.stopPropagation = () => { event.stopped = true; };
    const path = [];
    for (let n = target; n; n = n.parentNode) path.push(n);
    path.push(document, window);
    for (const n of [...path].reverse()) if (!event.stopped) n.run(event, true);
    for (const n of path) if (!event.stopped) n.run(event, false);
    return event;
  };
  const location = Object.assign(new URL(url), { assign: (href) => assigned.push(href) });
  Object.assign(window, { document, location, matchMedia: () => ({ matches: false, addEventListener() {} }) });
  vm.runInNewContext(source, { window, document, location, setTimeout, clearTimeout, CSS: { escape: (text) => text } });
  const add = (parent, tag, attributes = {}, text = "") => {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    if (text) node.append(text);
    parent.append(node);
    return node;
  };
  return { ui: window.BlastoUI, window, document, body: document.body, assigned, add };
}

function sheetPage(options) {
  const p = page(options);
  const trigger = p.add(p.body, "button", { "aria-controls": "nav" });
  const sheet = p.add(p.body, "nav", { id: "nav", class: "blasto-nav-sheet" });
  p.ui.initNavSheet(sheet);
  trigger.click();
  assert.equal(sheet.hidden, false, "the sheet opens");
  return { ...p, trigger, sheet };
}

function switcherPage(options, init) {
  const p = page(options);
  const trigger = p.add(p.body, "button", { "data-blasto-app-switcher": "" });
  const sheet = p.add(p.body, "nav", { id: "nav", class: "blasto-nav-sheet" });
  const list = p.add(sheet, "div", { "data-blasto-app-list": "" });
  p.ui.initNavSheet(sheet);
  const switcher = p.ui.initAppSwitcher(init);
  const rows = () => switcher.menu.querySelectorAll(".blasto-app-item");
  return { ...p, trigger, sheet, list, switcher, rows };
}

const rowIds = (root) => root.querySelectorAll(".blasto-app-item").map((n) => n.getAttribute("data-blasto-app"));
const key = (p, name, target = p.document.activeElement) => p.document.fire(target, "keydown", { key: name });

/* ---------- Loading and compatibility ---------- */
test("loads in Node without a DOM and keeps every 2.0.0 export", () => {
  assert.equal(BlastoUI, globalThis.BlastoUI);
  assert.equal(BlastoUI.version, JSON.parse(read("ui/version.json")).version);
  for (const name of ["runAction", "toast", "setFormDirty", "hasUnsavedChanges", "initNavSheet", "openNavSheet", "closeNavSheet", "getPreference",
    "setPreference", "resolveTheme", "applyTheme", "initTheme", "syncThemeControls", "setStrings", "checkOverflow"]) {
    assert.equal(typeof BlastoUI[name], "function", name);
  }
  assert.deepEqual(Object.keys(BlastoUI.statusStrip), ["create", "get", "update"]);
  assert.deepEqual(Object.keys(BlastoUI).sort(), [...JSON.parse(read("spec/branding.blastospec")).ui.api, "version"].sort(), "the BlastoSpec lists the API");
});

test("the token mirror is byte-identical", () => {
  const css = read("ui/blasto-ui.css");
  const mirror = css.slice(css.indexOf("*/\n", css.indexOf("=== BEGIN MIRROR")) + 3);
  assert.ok(mirror.startsWith(read("tokens/brand-tokens.css")));
});

/* ---------- Order, hostnames and descriptions ---------- */
test("the canonical order has all 6 apps and matches the contract", () => {
  assert.deepEqual(BlastoUI.APP_SWITCHER_ORDER, ORDER);
  assert.deepEqual(contract.canonical_order, ORDER);
  assert.deepEqual(ids(contract.apps), ORDER);
});

test("default apps match the environment and never collapse", () => {
  const cases = {
    "command.blasto.dev": PROD, "admin.blasto.dev": PROD, "blasto.dev": PROD, "CORE.BLASTO.DEV:443": PROD,
    "command.dev.blasto.dev": DEV, "admin.dev.blasto.dev": DEV, "dev.blasto.dev": DEV, "Vibe.Dev.Blasto.Dev.": DEV,
    "blasto.customer.example": PROD, "localhost": PROD, "": PROD,
    "core.dev.blasto.dev.evil.example": PROD, "notdev.blasto.dev": PROD,
  };
  for (const [hostname, expected] of Object.entries(cases)) assert.deepEqual(urls(BlastoUI.getDefaultApps({ hostname })), expected, hostname);
  assert.deepEqual(urls(BlastoUI.getDefaultApps()), PROD, "no location at all");
  assert.deepEqual(Array.from(urls(page().ui.getDefaultApps())), DEV, "reads location.hostname");
});

test("only includeAdmin: false leaves Admin out", () => {
  const hostname = "bots.blasto.dev";
  assert.deepEqual(ids(BlastoUI.getDefaultApps({ hostname, includeAdmin: false })), ORDER.slice(0, 5));
  for (const includeAdmin of [undefined, null, true]) assert.equal(BlastoUI.getDefaultApps({ hostname, includeAdmin }).length, 6);
});

test("default apps carry the contract's names, schemes and descriptions", () => {
  for (const [i, app] of BlastoUI.getDefaultApps({ lang: "es-MX" }).entries()) {
    const entry = contract.apps[i];
    assert.equal(app.name, entry.display_name.en);
    assert.equal(app.icon_key, entry.icon_key);
    assert.equal(app.uri_scheme, entry.uri_scheme);
    assert.deepEqual(app.descriptions, entry.description);
    assert.equal(app.description, entry.description.es);
  }
});

test("descriptions are short, plain, formal and free of em dashes", () => {
  const jargon = /\b(RBAC|RPC|API|SSO|OIDC|MCP|LLM|tenants?|fleet|stack|orchestrat\w*|inquilinos?|flota|pila)\b/i;
  const informal = /\b(tú|tu|tus|ti|contigo|puedes|tienes|crea|elige|encuentra|administra|gestiona|ve|mira)\b/i;
  const formal = /^(Elija|Cree|Encuentre|Administre) /;
  for (const { id, description } of contract.apps) {
    for (const text of [description.en, description.es]) {
      assert.ok(text.length > 0 && text.length <= 50, `${id}: ${text}`);
      assert.doesNotMatch(text, /\u2014/, id);
      assert.doesNotMatch(text, jargon, id);
    }
    assert.notEqual(description.en, description.es);
    assert.match(description.es, formal);
    assert.doesNotMatch(description.es, informal);
  }
});

test("no em dashes in the kit, contract, spec or docs", () => {
  for (const path of ["ui/blasto-ui.js", "ui/blasto-ui.css", "contracts/app-switcher-v1.json", "spec/branding.blastospec", "README.md", "BRAND_GUIDELINES.md", "AGENTS.md"]) {
    assert.ok(!read(path).includes("\u2014"), path);
  }
});

test("sortSwitcherApps orders, removes duplicates, fills gaps and leaves its input alone", () => {
  const input = [
    { id: "admin", web_url: "https://a.example" }, { id: "extra", name: "Extra" }, null, { id: "vibe", name: "Vibe", description: "Custom" },
    { id: "core", description: { en: "Only English" } }, { id: "vibe", name: "Again" }, { id: "command-center" },
  ];
  const before = JSON.stringify(input);
  const sorted = BlastoUI.sortSwitcherApps(input, { lang: "es" });
  assert.deepEqual(ids(sorted), ["command-center", "core", "vibe", "admin", "extra"]);
  assert.equal(sorted[0].name, "Command Center");
  assert.equal(sorted[1].description, contract.apps[1].description.es, "a missing language falls back to the catalog");
  assert.equal(sorted[1].descriptions.en, "Only English");
  assert.equal(sorted[2].description, "Custom");
  assert.equal(sorted[3].web_url, "https://a.example");
  assert.equal(JSON.stringify(input), before);
  assert.deepEqual(BlastoUI.sortSwitcherApps(sorted, { lang: "es" }), sorted);
  assert.equal(BlastoUI.sortSwitcherApps(sorted, { lang: "en" })[0].description, contract.apps[0].description.en, "re-sorting switches language");
  assert.deepEqual(BlastoUI.sortSwitcherApps(undefined), []);
});

/* ---------- Rendering ---------- */
for (const lang of ["en", "es"]) {
  test(`the desktop menu and the mobile sheet show the same 6 apps (${lang})`, () => {
    const p = switcherPage({ lang });
    for (const root of [p.switcher.menu, p.list]) {
      assert.deepEqual(rowIds(root), ORDER);
      root.querySelectorAll(".blasto-app-item").forEach((row, i) => {
        assert.equal(row.localName, "a");
        assert.equal(row.getAttribute("href"), DEV[i]);
        assert.equal(row.querySelector(".blasto-app-item-name").textContent, contract.apps[i].display_name[lang]);
        assert.equal(row.querySelector(".blasto-app-item-desc").textContent, contract.apps[i].description[lang]);
        assert.equal(row.querySelector("img").getAttribute("src"), `/repo-icons/${ORDER[i]}.svg`);
      });
      const current = root.querySelectorAll('[aria-current="page"]');
      assert.deepEqual(current.map((n) => n.getAttribute("data-blasto-app")), ["core"]);
      assert.equal(root.querySelectorAll(".blasto-app-item-check").length, 1);
      assert.equal(current[0].querySelector(".blasto-app-item-check").textContent, contract.locales[lang].switcher_current_badge);
      assert.ok(current[0].querySelector("svg"), "checkmark icon");
      assert.equal(root.getAttribute("aria-label"), contract.locales[lang].switcher_menu_label);
    }
    assert.equal(p.switcher.menu.getAttribute("role"), "menu");
    assert.equal(p.rows()[0].getAttribute("role"), "menuitem");
    assert.equal(p.list.getAttribute("role"), "group");
    assert.equal(p.list.querySelector(".blasto-app-item").getAttribute("role"), null, "plain links in the sheet");
    assert.equal(p.trigger.getAttribute("aria-label"), contract.locales[lang].switcher_aria_label);
    assert.equal(p.trigger.querySelectorAll("circle").length, 9);
  });
}

test("the current app comes from the option, then data-module, then the hostname", () => {
  const current = (options, init) => switcherPage(options, init).switcher.menu.querySelector('[aria-current="page"]')?.getAttribute("data-blasto-app");
  assert.equal(current({ url: "https://command.blasto.dev/" }), "command-center");
  assert.equal(current({ url: "https://customer.example/", module: "pulse" }), "pulse");
  assert.equal(current({ module: "pulse" }, { currentApp: "bots" }), "bots");
  assert.equal(current({ url: "https://customer.example/" }), undefined);
});

test("server lists keep their URLs, skip unsafe ones and fall back when nothing is left", () => {
  const p = page();
  const box = p.add(p.body, "div");
  const render = (apps, options) => { p.ui.renderSwitcherItems(box, apps, options); return rowIds(box); };
  const entitled = [{ id: "vibe", web_url: "https://vibe.customer.example" }, { id: "core", web_url: "https://core.customer.example" }];
  assert.deepEqual(render(entitled), ["core", "vibe"]);
  assert.equal(box.querySelectorAll("a[href]")[1].href, "https://vibe.customer.example/");
  const unsafe = ["javascript:alert(1)", "http://vibe.example", "https://user@vibe.example", "http://localhost.evil.example", "//vibe.example", ""];
  for (const web_url of unsafe) assert.deepEqual(render([entitled[1], { id: "vibe", web_url }]), ["core"], web_url);
  assert.deepEqual(render([entitled[1], { id: "vibe", web_url: "http://localhost:3000" }]), ["core", "vibe"]);
  for (const empty of [undefined, null, [], [{ id: "vibe", web_url: "javascript:alert(1)" }]]) assert.deepEqual(render(empty), ORDER);
  render(undefined, { iconBase: "/app-icons/" });
  assert.equal(box.querySelector("img").getAttribute("src"), "/app-icons/command-center.svg");
});

/* ---------- Switcher behavior ---------- */
test("the menu opens, moves with the keyboard and closes on Escape or an outside click", () => {
  const p = switcherPage();
  const { menu } = p.switcher;
  const open = () => { p.trigger.click(); assert.equal(menu.hidden, false); };
  const closed = () => { assert.equal(menu.hidden, true); assert.equal(p.trigger.getAttribute("aria-expanded"), "false"); };
  closed();
  open();
  assert.equal(p.trigger.getAttribute("aria-expanded"), "true");
  const at = (index) => assert.equal(p.document.activeElement, p.rows()[index]);
  at(0);
  key(p, "ArrowUp"); at(5);
  key(p, "ArrowDown"); at(0);
  key(p, "End"); at(5);
  key(p, "Home"); at(0);
  key(p, "Escape");
  closed();
  assert.equal(p.document.activeElement, p.trigger, "focus returns to the button");
  key(p, "ArrowDown"); at(0);
  key(p, "Tab");
  closed();
  key(p, "ArrowUp"); at(5);
  p.document.fire(menu, "pointerdown", { pointerType: "touch" });
  assert.equal(menu.hidden, false, "a tap inside keeps it open");
  p.document.fire(p.body, "pointerdown", { pointerType: "touch" });
  closed();
  open();
  p.body.click();
  closed();
  open();
  p.trigger.click();
  closed();
});

test("choosing an app navigates; choosing the current one only closes the menu", () => {
  const p = switcherPage();
  p.trigger.click();
  p.rows()[1].click();
  assert.equal(p.switcher.menu.hidden, true);
  assert.deepEqual(p.assigned, []);
  p.trigger.click();
  key(p, "End");
  key(p, " ");
  assert.equal(p.switcher.menu.hidden, true);
  assert.deepEqual(p.assigned, ["https://admin.dev.blasto.dev/"]);
});

test("update, collapse, repeated init and destroy", () => {
  const p = switcherPage();
  const one = [{ id: "core", web_url: "https://core.customer.example" }];
  p.switcher.update({ apps: one });
  assert.ok(p.trigger.hidden && p.list.hidden, "one entitled app shows no switcher");
  p.switcher.update({ apps: [], lang: "es" });
  assert.ok(!p.trigger.hidden && !p.list.hidden);
  assert.deepEqual(rowIds(p.list), ORDER);
  assert.equal(p.list.querySelector(".blasto-app-item-desc").textContent, contract.apps[0].description.es);

  const again = p.ui.initAppSwitcher({ includeAdmin: false });
  assert.equal(p.document.querySelectorAll(".blasto-app-menu").length, 1);
  assert.deepEqual(rowIds(again.menu), ORDER.slice(0, 5));
  p.trigger.click();
  assert.equal(again.menu.hidden, false, "one click handler, not two");
  again.destroy();
  assert.equal(p.document.querySelectorAll(".blasto-app-menu").length, 0);
  assert.deepEqual(rowIds(p.list), []);
  p.trigger.click();
  assert.equal(p.trigger.getAttribute("aria-expanded"), "false");
  assert.equal(page().ui.initAppSwitcher(), null);
});

/* ---------- Mobile sheet navigation ---------- */
test("tapping an app in the mobile sheet navigates and closes the sheet", () => {
  const p = switcherPage();
  p.ui.openNavSheet(p.sheet);
  const event = p.list.querySelectorAll(".blasto-app-item")[2].querySelector(".blasto-app-item-name").click();
  assert.deepEqual(p.assigned, ["https://vibe.dev.blasto.dev/"]);
  assert.ok(event.defaultPrevented, "one navigation, not two");
  assert.equal(p.sheet.hidden, true);
  p.ui.openNavSheet(p.sheet);
  p.list.querySelectorAll(".blasto-app-item")[1].click();
  assert.equal(p.sheet.hidden, true);
  assert.equal(p.assigned.length, 1, "the current app does not reload");
});

test("the sheet stays visible until the whole click has been handled", () => {
  const p = sheetPage();
  const link = p.add(p.sheet, "a", { href: "/billing" });
  let hiddenAtDocument;
  p.document.addEventListener("click", () => { hiddenAtDocument = p.sheet.hidden; });
  link.click();
  assert.equal(hiddenAtDocument, false);
  assert.equal(p.sheet.hidden, true);
  assert.deepEqual(p.assigned, ["https://core.dev.blasto.dev/billing"]);
});

test("an app router that handles the click keeps control", async () => {
  const p = sheetPage();
  const link = p.add(p.sheet, "a", { href: "/billing" });
  link.addEventListener("click", (event) => event.preventDefault()); // on the link
  link.click();
  assert.equal(p.sheet.hidden, true);
  p.trigger.click();
  const delegated = p.add(p.sheet, "a", { href: "/usage" });
  p.document.addEventListener("click", (event) => event.preventDefault()); // delegated, runs after the sheet
  delegated.click();
  assert.equal(p.sheet.hidden, true);
  await tick();
  assert.deepEqual(p.assigned, []);
});

test("new tabs, downloads, hash links and other schemes keep the browser's behavior", async () => {
  const p = sheetPage();
  const cases = [
    [{ href: "/a" }, { metaKey: true }], [{ href: "/a" }, { ctrlKey: true }], [{ href: "/a" }, { shiftKey: true }], [{ href: "/a" }, { altKey: true }],
    [{ href: "/a" }, { button: 1 }], [{ href: "/a", target: "_blank" }], [{ href: "/a", download: "" }],
    [{ href: "#usage" }], [{ href: "#" }], [{ href: "javascript:void 0" }], [{ href: "mailto:help@example.com" }],
  ];
  for (const [attributes, init] of cases) {
    const label = JSON.stringify([attributes, init]);
    if (p.sheet.hidden) p.trigger.click();
    const link = p.add(p.sheet, "a", attributes);
    const event = link.click(init);
    assert.equal(event.defaultPrevented, false, label);
    assert.equal(p.sheet.hidden, false, "still visible while the browser acts: " + label);
    await tick();
    assert.equal(p.sheet.hidden, true, label);
  }
  assert.deepEqual(p.assigned, []);
});

test("a stopped click leaves navigation to the browser and still closes the sheet", async () => {
  const p = sheetPage();
  const link = p.add(p.sheet, "a", { href: "/billing" });
  const stop = (event) => event.stopPropagation();
  p.body.addEventListener("click", stop);
  assert.equal(link.click().defaultPrevented, false);
  await tick();
  assert.equal(p.sheet.hidden, true);
  p.body.removeEventListener("click", stop);
  p.body.click();
  assert.deepEqual(p.assigned, [], "no handler is left behind");
});

test("sheet buttons still close at once, and other content does not", () => {
  const p = sheetPage();
  p.sheet.click();
  assert.equal(p.sheet.hidden, false);
  for (const attributes of [{ class: "nav-item" }, { "data-blasto-nav-close": "" }]) {
    if (p.sheet.hidden) p.trigger.click();
    p.add(p.sheet, "button", attributes).click();
    assert.equal(p.sheet.hidden, true);
  }
  assert.equal(p.document.activeElement, p.trigger);
});
