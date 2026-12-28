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
  select() {}
  showModal() { this.open = true; }
  close() { this.open = false; this.ownerDocument.fire(this, "close"); }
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
  const formal = /^((Cree|Encuentre|Administre) |Configuración y conexiones$)/; // an usted command, or a phrase without a verb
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

test("Blasto Core has the same plain subtitle in the contract, the kit and the spec", () => {
  const subtitle = { en: "Settings and connections", es: "Configuración y conexiones" };
  assert.deepEqual(contract.apps.find((app) => app.id === "core").description, subtitle);
  assert.deepEqual(BlastoUI.getDefaultApps().find((app) => app.id === "core").descriptions, subtitle);
  const rule = JSON.parse(read("spec/branding.blastospec")).invariants.find((entry) => entry.id === "app-switcher").rule;
  for (const text of Object.values(subtitle)) assert.ok(rule.includes(text), text);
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

/* ---------- Dialogs ---------- */
function dialogPage(ask, options) {
  const p = page(options);
  const opener = p.add(p.body, "button", {}, "Delete");
  opener.focus();
  const seen = [];
  for (const type of ["click", "keydown", "submit", "input"]) p.document.addEventListener(type, () => seen.push(type));
  const answer = ask(p.ui);
  const dialog = p.document.querySelector("dialog");
  const [cancel, accept] = dialog.querySelectorAll("button");
  const submit = () => p.document.fire(dialog.querySelector("form"), "submit");
  return { ...p, opener, seen, answer, dialog, cancel, accept, submit };
}

test("confirmDialog resolves to true only when the person agrees", async () => {
  const p = dialogPage((ui) => ui.confirmDialog("Discard changes?"));
  assert.ok(p.dialog.open);
  assert.equal(p.dialog.getAttribute("role"), "alertdialog");
  assert.equal(p.document.getElementById(p.dialog.getAttribute("aria-labelledby")).textContent, "Discard changes?");
  assert.deepEqual([p.cancel.textContent, p.accept.textContent], ["Cancel", "Continue"]);
  assert.equal(p.document.activeElement, p.accept);
  assert.ok(p.submit().defaultPrevented, "the page is not submitted");
  assert.equal(await p.answer, true);
  assert.equal(p.document.querySelector("dialog"), null);
  assert.equal(p.document.activeElement, p.opener, "focus goes back");
});

test("Cancel, Escape and closing count as no, and the app behind sees nothing", async () => {
  const cancelled = dialogPage((ui) => ui.confirmDialog("Delete it?", { danger: true, title: "Delete", confirmLabel: "Delete" }));
  assert.equal(cancelled.document.activeElement, cancelled.cancel, "a stray Enter must not delete");
  assert.ok(cancelled.accept.classList.contains("btn-danger-confirm"));
  assert.equal(cancelled.document.getElementById(cancelled.dialog.getAttribute("aria-describedby")).textContent, "Delete it?");
  cancelled.cancel.click();
  assert.equal(await cancelled.answer, false);

  const escaped = dialogPage((ui) => ui.confirmDialog("Delete it?"));
  key(escaped, "Escape");
  assert.equal(escaped.dialog.open, false); // the kit answers, so the browser cannot close the dialog behind it as well
  assert.equal(await escaped.answer, false);
  assert.deepEqual([...cancelled.seen, ...escaped.seen], []);
});

test("promptDialog returns the text, or null when cancelled", async () => {
  const p = dialogPage((ui) => ui.promptDialog("Name", { value: "Mac mini", required: true, maxLength: 40 }), { lang: "es" });
  const input = p.dialog.querySelector("input");
  assert.deepEqual([input.value, input.required, input.maxLength], ["Mac mini", true, 40]);
  assert.equal(p.document.activeElement, input);
  assert.deepEqual([p.cancel.textContent, p.accept.textContent], ["Cancelar", "Guardar"]);
  input.value = "Studio";
  p.submit();
  assert.equal(await p.answer, "Studio");
  const none = dialogPage((ui) => ui.promptDialog("Name"));
  none.cancel.click();
  assert.equal(await none.answer, null);
});

test("dialog messages are always plain text", () => {
  const p = dialogPage((ui) => ui.confirmDialog("<img src=x onerror=alert(1)>", { title: "<b>Hi</b>" }));
  assert.equal(p.dialog.querySelector("img"), null);
  assert.equal(p.dialog.querySelector("b"), null);
});

test("dialogs and the sign-in card use only theme tokens for text and surfaces", () => {
  const css = read("ui/blasto-ui.css");
  const block = css.slice(css.indexOf("/* ---------- Dialogs"), css.indexOf("/* ---------- Markdown"));
  for (const name of [".blasto-dialog ", ".blasto-signin ", ".blasto-signin-card ", ".blasto-signin-links "]) assert.ok(block.includes(name), name);
  assert.doesNotMatch(block, /#[0-9a-f]{3,8}\b/i);
  for (const [, token] of block.matchAll(/var\((--[\w-]+)\)/g)) assert.ok(css.includes(`  ${token}:`), token);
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

/* ---------- Markdown ---------- */
const md = (text) => {
  const html = BlastoUI.renderMarkdown(text);
  assert.ok(html.startsWith('<div class="blasto-md">') && html.endsWith("</div>"));
  return html.slice('<div class="blasto-md">'.length, -"</div>".length);
};
const rendersAs = (cases) => { for (const [text, html] of cases) assert.equal(md(text), html, JSON.stringify(text)); };

/** Fails unless html is balanced and uses only the tags, attributes and link schemes the renderer may write. */
function assertSafe(html, label) {
  const attributes = {
    div: /^ class="blasto-md(-table" tabindex="0)?"$/, pre: /^ tabindex="0"$/, code: /^( class="language-[\w+#.-]+")?$/, ol: /^( start="\d+")?$/,
    th: /^( class="blasto-md-(left|center|right)")?$/, td: /^( class="blasto-md-(left|center|right)")?$/,
    a: /^ href="(https?:\/\/[^\s"<>\\]+|mailto:[^\s"<>\\]+|\/(?!\/)[^\s"<>\\]*)"( title="[^"<>]*")?( target="_blank" rel="noopener noreferrer")?$/i,
  };
  const plain = /^(p|h[1-6]|strong|em|del|ul|li|blockquote|table|thead|tbody|tr|hr|br)$/;
  const open = [];
  const text = html.replace(/<(\/?)([a-z][a-z0-9]*)([^<>]*)>/g, (tag, closing, name, rest) => {
    if (closing) assert.equal(open.pop() + rest, name, `${label}: unbalanced ${tag}`);
    else {
      assert.ok(plain.test(name) ? rest === "" : attributes[name]?.test(rest), `${label}: unexpected ${tag}`);
      if (name !== "hr" && name !== "br") open.push(name);
    }
    return "";
  });
  assert.deepEqual(open, [], `${label}: unclosed tags`);
  assert.doesNotMatch(text, /[<>"']/, `${label}: unescaped text`);
  assert.doesNotMatch(text, /&(?!(amp|lt|gt|quot|#39);)/, `${label}: unescaped ampersand`);
}

const SAMPLE = `# Weekly **report**

Intro with *italic*, ~~old~~, \`a < b\` and [docs](https://example.com/a_(b)?x=1&y=2 "Docs").
Second line\\
third line

| Region | Total | Note |
|:-------|------:|:----:|
| North  | 1,200 | **up** |
| South  | 900 | a \\| b |

1. First
   - nested __bold__
     continued

   \`\`\`js
   if (a && b) { run("<b>"); }
   \`\`\`
2. Second

> Quote with \`code\`
> - and a list

---

~~~
plain *text*
~~~
Done & dusted.`;

test("markdown: headings", () => {
  rendersAs([
    ...[1, 2, 3, 4, 5, 6].map((n) => ["#".repeat(n) + " Title", `<h${n}>Title</h${n}>`]),
    ["## Title ##", "<h2>Title</h2>"], ["# C#", "<h1>C#</h1>"], ["# **Bold** `x`", "<h1><strong>Bold</strong> <code>x</code></h1>"],
    ["####### seven", "<p>####### seven</p>"], ["#hashtag", "<p>#hashtag</p>"], ["text\n## Next\nmore", "<p>text</p><h2>Next</h2><p>more</p>"],
  ]);
});

test("markdown: bold, italic, strikethrough and inline code", () => {
  rendersAs([
    ["**a** __b__ *c* _d_ ~~e~~", "<p><strong>a</strong> <strong>b</strong> <em>c</em> <em>d</em> <del>e</del></p>"],
    ["***both***", "<p><em><strong>both</strong></em></p>"], ["**a *b* c**", "<p><strong>a <em>b</em> c</strong></p>"],
    ["*a **b** c*", "<p><em>a <strong>b</strong> c</em></p>"], ["~~**x**~~", "<p><del><strong>x</strong></del></p>"],
    ["snake_case_name and 5 * 3 * 2", "<p>snake_case_name and 5 * 3 * 2</p>"], ["~one~ ~~~x", "<p>~one~ ~~~x</p>"],
    ["**¿Qué?** **Sí**, señor", "<p><strong>¿Qué?</strong> <strong>Sí</strong>, señor</p>"],
    ["`**raw** <i>`", "<p><code>**raw** &lt;i&gt;</code></p>"], ["`` a ` b ``", "<p><code>a ` b</code></p>"],
    ["\\*literal\\* \\`x\\` C:\\dir", "<p>*literal* `x` C:\\dir</p>"], ["*a `b*` c*", "<p><em>a <code>b*</code> c</em></p>"],
  ]);
});

test("markdown: paragraphs and line breaks", () => {
  rendersAs([
    ["", ""], [undefined, ""], [null, ""], [42, "<p>42</p>"], ["a\nb\n\n\nc", "<p>a\nb</p><p>c</p>"], ["a\r\n\r\nb\rc", "<p>a</p><p>b\nc</p>"],
    ["a\\\nb", "<p>a<br>b</p>"], ["a  \nb", "<p>a  <br>b</p>"],
  ]);
});

test("markdown: fenced code", () => {
  rendersAs([
    ["```js\nlet a = \"<b>\";\n\n  **x**\n```\nafter", '<pre tabindex="0"><code class="language-js">let a = &quot;&lt;b&gt;&quot;;\n\n  **x**\n</code></pre><p>after</p>'],
    ["~~~\n```\n~~~", '<pre tabindex="0"><code>```\n</code></pre>'], ["````\n```\n````", '<pre tabindex="0"><code>```\n</code></pre>'],
    ["```c++ title\nx\n```", '<pre tabindex="0"><code class="language-c++">x\n</code></pre>'], ["```\n\tx\n```", '<pre tabindex="0"><code>\tx\n</code></pre>'],
    ["```\n```", '<pre tabindex="0"><code></code></pre>'],
  ]);
});

test("markdown: a fence indented by four or more columns is not a fence", () => {
  const code = (text) => `<pre tabindex="0"><code>${text}</code></pre>`;
  rendersAs([
    ["```\na\n    ```\nb\n```\nafter", code("a\n    ```\nb\n") + "<p>after</p>"], // stays literal code
    ["```\na\n\t```\nb\n```\nafter", code("a\n\t```\nb\n") + "<p>after</p>"], ["~~~\n     ~~~\n~~~", code("     ~~~\n")],
    ["```\na\n   ```\nafter", code("a\n") + "<p>after</p>"], ["   ```\n   a\n```\nafter", code("a\n") + "<p>after</p>"], // up to three still counts
    ["a\n    ```\nb\n\nc", "<p>a\n```\nb</p><p>c</p>"], ["    ```\n\nafter", "<p>```</p><p>after</p>"], // cannot open one either
    ["100. a\n    ```\n\nafter", '<ol start="100"><li>a\n```</li></ol><p>after</p>'], ["> a\n    ```\n\nafter", "<blockquote><p>a\n```</p></blockquote><p>after</p>"],
    ["> ```\n>     ```\n> b\n> ```\n\nafter", "<blockquote>" + code("    ```\nb\n") + "</blockquote><p>after</p>"],
    // In a list, indentation counts from the item's own text.
    ["- a\n  ```\n      ```\n  b\n  ```\n- c", "<ul><li>a" + code("    ```\nb\n") + "</li><li>c</li></ul>"],
    ["- a\n  - b\n    - c\n      ```\n      x\n      ```\n- d", "<ul><li>a<ul><li>b<ul><li>c" + code("x\n") + "</li></ul></li></ul></li><li>d</li></ul>"],
    ["- a\n  - b\n    - c\n      ```\n      x\nafter", "<ul><li>a<ul><li>b<ul><li>c" + code("x\n") + "</li></ul></li></ul></li></ul><p>after</p>"],
  ]);
});

test("markdown: pipe tables", () => {
  const table = (head, body = "") => `<div class="blasto-md-table" tabindex="0"><table><thead><tr>${head}</tr></thead>${body && `<tbody>${body}</tbody>`}</table></div>`;
  rendersAs([
    ["| A | B | C | D |\n|---|:--|:-:|--:|\n| 1 | **2** | `3` | 4 |", table(
      '<th>A</th><th class="blasto-md-left">B</th><th class="blasto-md-center">C</th><th class="blasto-md-right">D</th>',
      '<tr><td>1</td><td class="blasto-md-left"><strong>2</strong></td><td class="blasto-md-center"><code>3</code></td><td class="blasto-md-right">4</td></tr>')],
    ["Intro\nA | B\n--- | ---\n1 | 2\n\nafter", "<p>Intro</p>" + table("<th>A</th><th>B</th>", "<tr><td>1</td><td>2</td></tr>") + "<p>after</p>"],
    ["|A|B|\n|-|-|\n|1|\n|1|2|3|\n|a \\| b||", table("<th>A</th><th>B</th>",
      "<tr><td>1</td><td></td></tr><tr><td>1</td><td>2</td></tr><tr><td>a | b</td><td></td></tr>")],
    ["a | b\nc | d", "<p>a | b\nc | d</p>"], ["| a | b |\n|---|\n\nx", "<p>| a | b |\n|---|</p><p>x</p>"],
  ]);
});

test("markdown: lists", () => {
  rendersAs([
    ["- a\n- b", "<ul><li>a</li><li>b</li></ul>"], ["* a\n* b", "<ul><li>a</li><li>b</li></ul>"], ["+ a", "<ul><li>a</li></ul>"],
    ["1. a\n2. b", "<ol><li>a</li><li>b</li></ol>"], ["3) a\n4) b", '<ol start="3"><li>a</li><li>b</li></ol>'],
    ["- a\n  - b\n    1. c\n- d", "<ul><li>a<ul><li>b<ol><li>c</li></ol></li></ul></li><li>d</li></ul>"],
    ["1. a\n  - b\n    - c\n2. d", "<ol><li>a<ul><li>b<ul><li>c</li></ul></li></ul></li><li>d</li></ol>"],
    ["- a\n\n- b", "<ul><li><p>a</p></li><li><p>b</p></li></ul>"], ["- a\n\n  more\n\nafter", "<ul><li><p>a</p><p>more</p></li></ul><p>after</p>"],
    ["- a\nlazy\n- b", "<ul><li>a\nlazy</li><li>b</li></ul>"], ["text\n- a", "<p>text</p><ul><li>a</li></ul>"],
    ["Built in\n2024. Then more", "<p>Built in\n2024. Then more</p>"],
    ["1. a\n   ```sh\n   x\n     y\n   ```\n2. b", '<ol><li>a<pre tabindex="0"><code class="language-sh">x\n  y\n</code></pre></li><li>b</li></ol>'],
  ]);
});

test("markdown: quotes and rules", () => {
  rendersAs([
    ["> a\n> b\n\nc", "<blockquote><p>a\nb</p></blockquote><p>c</p>"], ["> a\nlazy", "<blockquote><p>a\nlazy</p></blockquote>"],
    ["> # T\n> - x\n>\n> > deep", "<blockquote><h1>T</h1><ul><li>x</li></ul><blockquote><p>deep</p></blockquote></blockquote>"],
    ["a\n\n---\n\nb", "<p>a</p><hr><p>b</p>"], ["***", "<hr>"], ["_ _ _", "<hr>"], ["* * *", "<hr>"], ["--", "<p>--</p>"],
  ]);
});

test("markdown: safe links", () => {
  const external = ' target="_blank" rel="noopener noreferrer"';
  rendersAs([
    ["[a](https://example.com/x?a=1&b=2)", `<p><a href="https://example.com/x?a=1&amp;b=2"${external}>a</a></p>`],
    ["[a](HTTP://example.com)", `<p><a href="HTTP://example.com"${external}>a</a></p>`],
    ["[a](mailto:help@example.com)", '<p><a href="mailto:help@example.com">a</a></p>'], ["[**a**](/settings#x)", '<p><a href="/settings#x"><strong>a</strong></a></p>'],
    ["[home](/)", '<p><a href="/">home</a></p>'], ['[a](/x "T \\" <b>")', '<p><a href="/x" title="T &quot; &lt;b&gt;">a</a></p>'],
    ["[a](https://e.com/w_(x))", `<p><a href="https://e.com/w_(x)"${external}>a</a></p>`], ["[](/x)", '<p><a href="/x">/x</a></p>'],
    ["**[a](/x)**", '<p><strong><a href="/x">a</a></strong></p>'], ["[x] and [y]", "<p>[x] and [y]</p>"],
    ["[a [b](/x) c](/y)", '<p>[a <a href="/x">b</a> c](/y)</p>'],
    ["![logo](https://e.com/i.png)", `<p><a href="https://e.com/i.png"${external}>logo</a></p>`], // images never load
    ["[![badge](https://e.com/i.png)](/ci)", '<p><a href="/ci">badge</a></p>'],
  ]);
});

test("markdown: typed web addresses become links", () => {
  const at = url => `<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`;
  const p = html => `<div class="blasto-md"><p>${html}</p></div>`;
  const cases = [
    ["See https://a.example/b.", `See ${at("https://a.example/b")}.`],
    ["(http://a.example/x_(y))", `(${at("http://a.example/x_(y)")})`],
    ["**https://a.example/b_c_d**", `<strong>${at("https://a.example/b_c_d")}</strong>`],
    ["**https://a.example**\u2014see", `<strong>${at("https://a.example")}</strong>\u2014see`],
    ["_https://a.example/b_c_ __https://a.example__", `<em>${at("https://a.example/b_c")}</em> <strong>${at("https://a.example")}</strong>`],
    ["_https://a.example_\u2014see a_https://a.example", `<em>${at("https://a.example")}</em>\u2014see a_https://a.example`],
    ["_See https://a.example_\u2014details", `<em>See ${at("https://a.example")}</em>\u2014details`],
    ["_Done_ https://a.example/_/b_-c", `<em>Done</em> ${at("https://a.example/_/b_-c")}`],
    ["__See *this* https://a.example/b_c__.", `<strong>See <em>this</em> ${at("https://a.example/b_c")}</strong>.`],
    ["~~https://a.example/~b~~x", `<del>${at("https://a.example/~b")}</del>x`],
    ["http://[::1]:8080/a, http://[x]", `${at("http://[::1]:8080/a")}, http://[x]`],
    ["[a]( https://a.exam", "[a]( https://a.exam"],
    ["[a](\n <https://a.exam", "[a](&lt;https://a.exam"],
    ["https://a.example/?f[a]=1&f[]=2, next", `${at("https://a.example/?f[a]=1&amp;f[]=2")}, next`],
    ["https://a.example/?q[b](https://c.example)", `${at("https://a.example/?q")}<a href="https://c.example" target="_blank" rel="noopener noreferrer">b</a>`],
    ["https://a.example/b[1]", `${at("https://a.example/b")}[1]`],
    ["(https://a.example)\u2014see (http://a.example/x_(y)).", `(${at("https://a.example")})\u2014see (${at("http://a.example/x_(y)")}).`],
    ["<https://a.example>", at("https://a.example")],
    ["https://a.example/?a=1&b=2", at("https://a.example/?a=1&amp;b=2")],
    ["`https://a.example`", "<code>https://a.example</code>"],
    ["[https://a.example](https://b.example)", '<a href="https://b.example" target="_blank" rel="noopener noreferrer">https://a.example</a>'],
    ["xhttps://a.example https:// javascript:alert(1)", "xhttps://a.example https:// javascript:alert(1)"],
  ];
  for (const [text, html] of cases) assert.equal(BlastoUI.renderMarkdown(text).replace(/\n/g, ""), p(html), text);
  for (const text of ["https://a.example/)", "<https://a", "https://a.example!", "http://", "](  http://", "http://[::1", "https://a~", "https://a?[", "https://a?b[c]", "https://a(", "_https://a", "https://a_", "_", "_https://a_.", "_a https://a_.", "http://%", "https://a?[b](", "https://a~~"]) {
    const start = performance.now();
    assert.ok(BlastoUI.renderMarkdown(text.repeat(20000)).length);
    assert.ok(performance.now() - start < 3000, `${text} is read more than once`);
  }
});

test("markdown: unsafe link targets keep only their label", () => {
  const targets = ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "javascript&#58;alert(1)", "java\\script:alert(1)", "<java\tscript:alert(1)>", "< javascript:alert(1)>",
    "\u0001javascript:alert(1)", "data:text/html,x", "data:text/html;base64,PHNjcmlwdD4=", "vbscript:x", "file:///etc/passwd", "blob:https://e.com/1", "ftp://e.com",
    "//evil.example", "/\\\\evil.example", "</\t/evil.example>", "https:evil", "https://", "relative", "#hash", "?q", "mailto:", "view-source:https://e.com"];
  for (const target of targets) {
    assert.equal(md(`[label](${target})`), "<p>label</p>", target);
    assert.equal(md(`![label](${target})`), "<p>label</p>", target);
  }
});

test("markdown: hostile input never becomes markup", () => {
  rendersAs([["<script>alert('x')</script> & \"q\"", "<p>&lt;script&gt;alert(&#39;x&#39;)&lt;/script&gt; &amp; &quot;q&quot;</p>"], ["&lt;b&gt;", "<p>&amp;lt;b&amp;gt;</p>"]]);
  const raw = ['<img src=x onerror=alert(1)>', '<svg/onload=alert(1)>', '"><script>alert(1)</script>', "' onmouseover='alert(1)", '<a href="javascript:alert(1)">x</a>', "</code></pre><script>", "<!--", "\u0000<b>"];
  const places = [(x) => x, (x) => `# ${x}`, (x) => `**${x}**`, (x) => `\`${x}\``, (x) => `\`\`\`${x}\n${x}\n\`\`\``, (x) => `~~~js" ${x}\n${x}`, (x) => `| ${x} | b |\n|---|---|\n| ${x} | ${x} |`,
    (x) => `- ${x}\n  1. ${x}`, (x) => `> ${x}`, (x) => `[${x}](/ok)`, (x) => `[a](/ok "${x}")`, (x) => `[a](/ok '${x}')`, (x) => `[a](https://e.com/${x})`, (x) => `[a](<https://e.com/${x}>)`, (x) => `![${x}](/${x})`];
  for (const payload of raw) for (const place of places) assertSafe(BlastoUI.renderMarkdown(place(payload)), place(payload));
});

test("markdown: every prefix of a streaming reply is safe and balanced", () => {
  for (let end = 0; end <= SAMPLE.length; end++) assertSafe(BlastoUI.renderMarkdown(SAMPLE.slice(0, end)), JSON.stringify(SAMPLE.slice(Math.max(0, end - 30), end)));
  const html = md(SAMPLE);
  for (const part of ["<h1>Weekly <strong>report</strong></h1>", "<em>italic</em>", "<del>old</del>", "<code>a &lt; b</code>", ' title="Docs"', "<br>third line", '<td class="blasto-md-center">a | b</td>',
    "<strong>bold</strong>", 'run(&quot;&lt;b&gt;&quot;)', "<blockquote>", "<hr>", "<code>plain *text*\n</code>", "<p>Done &amp; dusted.</p>"]) assert.ok(html.includes(part), part);
});

test("markdown: partial blocks and inline marks", () => {
  const head = '<div class="blasto-md-table" tabindex="0"><table><thead><tr><th>A</th><th>B</th></tr></thead>';
  rendersAs([
    ["```js\nlet a", '<pre tabindex="0"><code class="language-js">let a\n</code></pre>'], ["```", '<pre tabindex="0"><code></code></pre>'], ["- a\n  ```\n  x", '<ul><li>a<pre tabindex="0"><code>x\n</code></pre></li></ul>'],
    ["| A | B |", "<p>| A | B |</p>"], ...["|", "|-", "|---|", "|---|-", "|---|---|"].map((rule) => ["| A | B |\n" + rule, head + "</table></div>"]),
    ["| A | B |\n|---|---|\n| 1", head + "<tbody><tr><td>1</td><td></td></tr></tbody></table></div>"],
    ["| A | B |\n|---|---|\n| **1", head + "<tbody><tr><td>**1</td><td></td></tr></tbody></table></div>"],
    ["a **b", "<p>a **b</p>"], ["a *b", "<p>a *b</p>"], ["~~a", "<p>~~a</p>"], ["`a <b", "<p>`a &lt;b</p>"], ["**a *b*", "<p>**a <em>b</em></p>"], ["**a*", "<p>*<em>a</em></p>"],
    ["[a", "<p>[a</p>"], ["[a](", "<p>[a](</p>"], ["[a](https://e.c", "<p>[a](https://e.c</p>"], ['[a](/x "t', "<p>[a](/x &quot;t</p>"], ["[**a**](/x", "<p>[<strong>a</strong>](/x</p>"], ["a\\", "<p>a\\</p>"],
  ]);
});

test("markdown: random input stays safe, and hostile sizes stay fast", () => {
  let seed = 7;
  const random = (n) => (seed = (seed * 48271) % 2147483647) % n;
  const parts = ["*", "**", "_", "~~", "`", "```", "[", "](", ")", "![", "/x", "https://e.c", "javascript:", "<", ">", '"', "'", "&", "|", "|-|-|", "\n", "\n\n", "- ", "1. ", "> ", "# ", "    ", "\t", "\\", "a", "b c", " "];
  for (let i = 0; i < 5000; i++) {
    const text = Array.from({ length: 1 + random(25) }, () => parts[random(parts.length)]).join("");
    assertSafe(BlastoUI.renderMarkdown(text), JSON.stringify(text));
  }
  const started = Date.now();
  for (const text of ["*a ", "a* ", "*a_ ", "[", "[a](b", "[a](<b", '[a](b "', ">", "- a ", "a|b\n", "- a\n\n"]) assert.ok(BlastoUI.renderMarkdown(text.repeat(20000)).length);
  const wide = 5000; // a wide header must not multiply with many short rows
  assert.ok(BlastoUI.renderMarkdown("|a".repeat(wide) + "\n" + "|-".repeat(wide) + "\n" + "|x\n".repeat(wide)).length < 5e6);
  assert.ok(Date.now() - started < 10000, "no quadratic blowup");
});

test("markdown: styles exist and use only theme tokens for color", () => {
  const css = read("ui/blasto-ui.css");
  const rules = css.split("\n").filter((line) => line.includes(".blasto-md")).join("\n");
  assert.match(rules, /\.blasto-md-table \{[^}]*overflow-x: auto/);
  for (const name of [".blasto-md ", ".blasto-md-center", ".blasto-md-right"]) assert.ok(rules.includes(name), name);
  const block = css.slice(css.indexOf("/* ---------- Markdown"), css.indexOf("/* ---------- Toasts"));
  assert.doesNotMatch(block, /#[0-9a-f]{3,8}\b|rgba?\(/i);
  for (const [, token] of block.matchAll(/var\((--[\w-]+)\)/g)) assert.ok(css.includes(`  ${token}:`), token);
});

test("Blasto Cloud never routes the current workspace to other customers, operator pages or global hosts", () => {
  for (const lang of ["en", "es"]) {
    const opts = { hostname: "north-wind.vibe.blasto.dev", lang };
    const fallback = BlastoUI.getDefaultApps(opts);
    assert.deepEqual(ids(fallback), ["core", "vibe"]);
    assert.deepEqual(fallback.map(app => app.web_url), ["https://north-wind.core.blasto.dev", "https://north-wind.vibe.blasto.dev"]);
    const bad = [
      { id: "vibe", web_url: "https://other.vibe.blasto.dev" },
      { id: "admin", web_url: "https://north-wind.admin.blasto.dev" },
      { id: "bots", web_url: "https://bots.blasto.dev" },
      { id: "pulse", web_url: "https://north-wind.pulse.blasto.dev/open" },
      { id: "core", web_url: "http://north-wind.core.blasto.dev" },
      { id: "command-center", web_url: "https://north-wind.core.blasto.dev" }
    ];
    assert.deepEqual(BlastoUI.workspaceApps(bad, opts), fallback);
    const good = { id: "command-center", web_url: "https://north-wind.command.blasto.dev" };
    const apps = [...bad, good, ...fallback];
    const shown = BlastoUI.workspaceApps(apps, opts);
    assert.deepEqual(ids(shown), ["command-center", "core", "vibe"]);
    assert.equal(shown[0].web_url, good.web_url);
    const p = switcherPage({ url: "https://" + opts.hostname + "/", lang }, { apps });
    assert.deepEqual(rowIds(p.switcher.menu), ids(shown));
    assert.deepEqual(rowIds(p.list), ids(shown));
    assert.equal(p.switcher.menu.querySelector('[aria-current="page"]').getAttribute("data-blasto-app"), "vibe");
    p.switcher.update({ apps: [] });
    assert.deepEqual(rowIds(p.list), ids(fallback));
  }
  assert.deepEqual(ids(BlastoUI.getDefaultApps({ hostname: "alpha.core.blasto.dev" })), ["core"]);
  for (const hostname of ["customer.example", "vibe.blasto.dev", "core.dev.blasto.dev", "alpha.core.blasto.dev.example"])
    assert.equal(BlastoUI.workspaceApps([], { hostname }), null);
});
