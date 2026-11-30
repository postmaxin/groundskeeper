// Map Studio's plan editor (web/studio.js planEditor, checkPlan, plansTab) and the panel's confirm dialog (web/app.js
// confirmDialog), run against stand-ins for the DOM and the server. Run by tests/test_plan_editor_js.py. Synthetic
// rows only.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const read = (f) => fs.readFileSync(path.join(__dirname, "..", "web", f), "utf8");
const slice = (src, from, to) => {
  const at = src.indexOf(from), end = src.indexOf(to, at);
  if (at < 0 || end < 0) throw new Error(`${from} not found`);
  return src.slice(at, end);
};
const tick = (ms = 0) => new Promise((r) => setTimeout(r, ms));

// -- the editor: the server's check decides; the rows stay pickable -------------------------------------------------
const tree = (tag, attrs, ...kids) => ({ tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter((k) => k) });
const asked = [];
let answer = { ok: true, why: null }, renders = 0;
const ed = {
  h: tree, tip: () => null, hoverShape() {}, renderStudioPanel() { renders += 1; }, planRouteLine: () => null,
  btn: (label, onclick, cls, extra = {}) => tree("button", { class: cls, onclick, ...extra }, label),
  sendJSON: async (method, url, body) => { asked.push({ method, url, body }); return answer; },
  $: () => null, document: { activeElement: null, body: {} }, setTimeout, clearTimeout, studio: {},
  AREA_HEADS: [[3, "Lawn mower"], [1, "Snow blower"], [2, "Blower"], [4, "Smart Cover"]],
};
vm.createContext(ed);
vm.runInContext(`${slice(read("studio.js"), "const snowWalks", "\n/* Record an app edit")}
this.planEditor = planEditor; this.plansTab = plansTab; this.checkPlan = checkPlan;`, ed);
const find = (n, test) => (n && typeof n === "object" && test(n) ? [n] : [])
  .concat(...((n && n.kids) || []).map((k) => find(k, test)));
const text = (n) => (typeof n === "string" ? n : (n.kids || []).map(text).join(""));

const PL = {
  areas: [{ id: 11, name: "Back lawn", labels: [3] }, { id: 12, name: "Drive", labels: [1] },
          { id: 13, name: "Side strip", labels: [] }],
  sidewalks: [{ id: 40, name: "Front walk", labels: [1], head_type: 1 },
              { id: 41, name: "Hedge line", labels: [4], head_type: 4 },
              { id: 42, name: "Fence run", labels: [99], head_type: 99 }],
  plans: [{ id: 1, name: "Cover round", areaIds: [41, 13] }], blocked: null,
};
function view(edit, pl = PL) {
  const out = ed.planEditor({ ...pl, edit });
  const boxes = find(out, (x) => x.tag === "input" && x.attrs.type === "checkbox");
  const send = find(out, (x) => x.attrs && x.attrs["data-key"] === "plan:send")[0];
  return {
    rows: boxes.map((b) => b.attrs["data-key"] + (b.attrs.checked ? "*" : "")),
    off: boxes.filter((b) => b.attrs.disabled).length,
    why: find(out, (x) => x.tag === "p" && /\bplanwarn\b/.test(x.attrs.class || "")).map(text),
    send: !send.attrs.disabled, sendLabel: text(send),
    tags: find(out, (x) => /\bheadtag\b/.test(x.attrs.class || "")).map((t) => [text(t), t.attrs.class, t.attrs["aria-pressed"] ?? null]),
    boxes,
  };
}

(async () => {
  const out = {};
  // the server said no: its words under the list, Send off, no row switched off
  const refused = view({ id: null, name: "Snow walk", areaIds: [11, 40], touched: true,
    check: { ok: false, why: "a plan with a sidewalk is a snow plan: “Back lawn” is not for the snow blower; take it out or make a plan of its own" } });
  out.refused = { rows: refused.rows, off: refused.off, why: refused.why, send: refused.send };
  const fine = view({ id: null, name: "Snow walk", areaIds: [12, 40], check: { ok: true, why: null } });
  out.fine = { why: fine.why, send: fine.send, sendLabel: fine.sendLabel };
  out.untouched = view({ id: null, name: "", areaIds: [], check: { ok: false, why: "give the plan a name" } }).why;   // a new plan, nothing done yet
  out.unanswered = view({ id: null, name: "Snow walk", areaIds: [12], check: { ok: null } }).send;   // the save checks
  out.tags = fine.tags;
  // an app-made plan with a patrol line: listed, picked, can be unticked; a path memory not in the plan isn't offered
  out.patrol = view({ id: 1, name: "Cover round", areaIds: [41, 13], check: { ok: true } }).rows;

  // a toggle asks the server (the same body as a save), and the answer redraws
  const pl = { ...PL, edit: { id: null, name: "Snow walk", areaIds: [40] } };
  ed.studio.plans = pl;
  answer = { ok: false, why: "a plan with a sidewalk is a snow plan: “Back lawn” is not for the snow blower" };
  const box = find(ed.planEditor(pl), (x) => x.attrs && x.attrs["data-key"] === "plan:areas:11")[0];
  renders = 0;
  box.attrs.onchange({ target: { checked: true } });
  await tick(400);
  out.asked = asked.at(-1);
  out.afterToggle = { check: pl.edit.check, rendered: renders >= 2 };
  // quick changes: only the last answer counts
  asked.length = 0;
  ed.checkPlan(); ed.checkPlan(); ed.checkPlan();
  await tick(400);
  out.debounced = asked.length;

  // the list names every sidewalk, a patrol line too, and New plan works with snow sidewalks and no areas
  ed.studio.plans = { ...PL, edit: null };
  const tab = [].concat(ed.plansTab()).filter(Boolean);
  out.listNames = find(tab[tab.length - 1], (x) => /\bplanareas\b/.test(x.attrs.class || "")).map(text);
  ed.studio.plans = { ...PL, areas: [], edit: null };
  const tab2 = [].concat(ed.plansTab()).filter(Boolean);
  out.newPlanWithWalksOnly = !find(tab2[tab2.length - 1], (x) => x.attrs && x.attrs["data-key"] === "plans:new")[0].attrs.disabled;

  // -- the confirm dialog -------------------------------------------------------------------------------------------
  class El {
    constructor(tag) { this.tagName = tag.toUpperCase(); this.attrs = {}; this.kids = []; this.parent = null; this.on = {}; }
    get dataset() { return { key: this.attrs["data-key"] }; }
    get disabled() { return "disabled" in this.attrs; }
    setAttribute(k, v) { this.attrs[k] = v; }
    removeAttribute(k) { delete this.attrs[k]; }
    addEventListener(e, f) { this.on[e] = f; }
    append(...kids) { for (const k of kids) { if (k.parent) k.remove(); k.parent = this; this.kids.push(k); } }
    remove() { if (this.parent) this.parent.kids.splice(this.parent.kids.indexOf(this), 1); this.parent = null; }
    get isConnected() { let n = this; while (n.parent) n = n.parent; return n === doc.body; }
    focus() { doc.activeElement = this; }
    all() { return this.kids.flatMap((c) => (c instanceof El ? [c, ...c.all()] : [])); }
  }
  const listeners = [];
  const doc = { body: new El("body"), activeElement: null,
                addEventListener: (e, f, capture = false) => listeners.push({ f, capture }),
                removeEventListener: (e, f, capture = false) => {
                  const i = listeners.findIndex((l) => l.f === f && l.capture === capture);
                  if (i >= 0) listeners.splice(i, 1);
                } };
  // a key as a browser sends it: capture listeners on the document first, then the page's own (bubbling) ones
  const key = (k) => {
    let stopped = false;
    const ev = { key: k, preventDefault() {}, stopImmediatePropagation() { stopped = true; }, stopPropagation() { stopped = true; } };
    for (const l of [...listeners.filter((x) => x.capture), ...listeners.filter((x) => !x.capture)]) {
      if (stopped) break;
      l.f(ev);
    }
  };
  const shell = new El("div"), opener = new El("button"), field = new El("input");
  shell.attrs.class = "shell"; opener.attrs["data-key"] = "plan:send"; field.attrs["data-key"] = "plan:name";
  doc.body.append(shell); shell.append(opener, field);
  const byClass = (c) => doc.body.all().find((e) => (e.attrs.class || "").split(" ").includes(c)) || null;
  const query = (sel) => {
    if (sel === ".shell") return shell;
    if (sel === ".imgdialog") return byClass("imgdialog");
    const m = sel.match(/^\[data-key="(.+)"\]$/);
    return m ? doc.body.all().find((e) => e.attrs["data-key"] === m[1]) || null : null;
  };
  const dlg = {
    document: doc, $: query,
    h: (tag, attrs, ...kids) => {
      const el = new El(tag);
      for (const [k, v] of Object.entries(attrs || {})) {
        if (v === null || v === undefined || v === false) continue;
        if (k.startsWith("on")) el.addEventListener(k.slice(2), v); else el.setAttribute(k, String(v));
      }
      for (const k of kids.flat(Infinity)) if (k !== null && k !== undefined && k !== false) el.append(k instanceof El ? k : Object.assign(new El("#text"), { text: String(k) }));
      return el;
    },
  };
  vm.createContext(dlg);
  vm.runInContext(`${slice(read("app.js"), "function confirmDialog(", "\n/* The clipboard API")}
this.confirmDialog = confirmDialog;`, dlg);
  const textOf = (el) => (el.text != null ? el.text : el.kids.map(textOf).join(""));
  let pageKeys = 0;
  doc.addEventListener("keydown", () => { pageKeys += 1; });            // the page's own shortcuts

  opener.focus();
  let p = dlg.confirmDialog({ title: "Send “Snow walk” to the robot?", text: "One sentence.", action: "Send to robot" });
  const box2 = byClass("confirmbox"), buttons = box2.all().filter((e) => e.tagName === "BUTTON");
  out.dialog = {
    role: box2.attrs.role, modal: box2.attrs["aria-modal"], labelled: box2.attrs["aria-labelledby"],
    title: textOf(box2.all().find((e) => e.attrs.id === box2.attrs["aria-labelledby"])),
    buttons: buttons.map((b) => [textOf(b), b.attrs.class]),
    inert: "inert" in shell.attrs, focus: textOf(doc.activeElement), open: !!dlg.confirmDialog.open,
  };
  key("z"); key("Delete"); key("ArrowLeft");
  out.dialog.pageKeysWhileOpen = pageKeys;
  key("Escape");
  out.dialog.esc = await p;
  key("z");
  out.dialog.pageKeysAfter = pageKeys;
  out.dialog.after = { open: !!byClass("imgdialog"), inert: "inert" in shell.attrs, focusBack: doc.activeElement === opener,
                       flag: dlg.confirmDialog.open };

  p = dlg.confirmDialog({ title: "Delete “Snow walk”?", text: "Gone.", action: "Delete", danger: true });
  const danger = byClass("confirmbox").all().filter((e) => e.tagName === "BUTTON");
  out.dialog.dangerClass = danger[0].attrs.class;
  danger[0].on.click();
  out.dialog.action = await p;

  p = dlg.confirmDialog({ title: "Again?", action: "Send to robot" });
  const overlay = byClass("imgdialog");
  overlay.on.click({ target: byClass("confirmbox") });                  // a click inside the box does nothing
  out.dialog.insideStaysOpen = !!byClass("imgdialog");
  overlay.on.click({ target: overlay });
  out.dialog.outside = await p;

  // focus when the opener went away: the control with its data-key, else returnTo, never the page
  opener.focus();
  p = dlg.confirmDialog({ title: "Send?", action: "Send to robot", returnTo: '[data-key="plan:name"]' });
  opener.remove();                                                      // a redraw replaced it…
  const again = new El("button"); again.attrs["data-key"] = "plan:send"; shell.append(again);   // …with this one
  key("Escape"); await p;
  out.dialog.focusByKey = doc.activeElement === again;
  again.focus();
  p = dlg.confirmDialog({ title: "Send?", action: "Send to robot", returnTo: '[data-key="plan:name"]' });
  again.setAttribute("disabled", "");                                   // switched off while sending
  key("Escape"); await p;
  out.dialog.focusReturnTo = doc.activeElement === field;
  process.stdout.write(JSON.stringify(out));
})();
