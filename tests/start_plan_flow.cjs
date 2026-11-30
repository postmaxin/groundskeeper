// Live's Control card (controlCard in web/ops.js): which plan the start confirmation names and which it sends, when
// Start is clicked between picking another plan and the redraw that follows.
// Run by tests/test_start_point.py (only when node is installed). Synthetic values only.
"use strict";
const fs = require("fs");
const vm = require("vm");

const src = fs.readFileSync(require("path").join(__dirname, "..", "web", "ops.js"), "utf8");
const at = src.indexOf("function controlCard("), end = src.indexOf("\n}\n", at) + 3;
if (at < 0 || end < 3) throw new Error("controlCard not found in web/ops.js");

const opened = [];         // every confirmation opened: [cmd, label, args]
const sandbox = {
  ops: { planId: 1 },
  state: { plansCache: [{ id: 1, name: "Mow All" }, { id: 2, name: "Mow Side" }] },
  // A plain tree of tags, attributes and children, as tests/emerg_flow.cjs draws the emergency card.
  h: (tag, attrs, ...kids) => ({ tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter((k) => k) }),
  HELD: new Set(), NOT_PAUSABLE: new Set(["docked"]), NOT_DOCKABLE: new Set(["docked"]),
  routeOk: () => true, noRouteWhy: () => "", planAreas: () => "Front lawn", readinessView: () => null,
  openConfirm: (cmd, label, args) => { opened.push([cmd, label, args]); },
  closeConfirm() {},
  refreshLive() {},        // the redraw is on its way and has not landed: the card on screen stays the old one
  ready: { cache: new Map() }, emergencyShown: () => false, HELD: new Set(["paused"]),
  stateColor: () => "g", num: (v) => String(v), dur: (v) => `${v}s`,
};
vm.createContext(sandbox);
const sk = src.indexOf("function stateKnown("), skEnd = src.indexOf("\n}\n", sk) + 3;
if (sk < 0) throw new Error("stateKnown not found in web/ops.js");
// HEAD_LABEL_NAME, planOption and planFitsHead: the plan list follows the attached head.
const hl = src.indexOf("const HEAD_LABEL_NAME");
const hlEnd = src.indexOf("\n}\n", src.indexOf("function planFitsHead(", hl)) + 3;
if (hl < 0) throw new Error("HEAD_LABEL_NAME not found in web/ops.js");
vm.runInContext(src.slice(hl, hlEnd) + src.slice(sk, skEnd) + src.slice(at, end) + "\nthis.controlCard = controlCard;",
  sandbox);

const find = (n, test) => (n && test(n) ? [n] : []).concat(...((n && n.kids) || []).map((k) => find(k, test)));
const keyed = (card, key) => find(card, (n) => n.attrs && n.attrs["data-key"] === key)[0];
const docked = { ops: { control_enabled: true }, activity: "docked", state: "docked, charging", run: null };

const out = {};
const card = sandbox.controlCard(docked);
const start = keyed(card, "ctl-start_plan");
out.button = start.kids.join("");
start.attrs.onclick();
out.sameDraw = opened.pop();
// Another plan is picked; the old card is still on screen when Start is clicked.
keyed(card, "ctl-plan").attrs.onchange({ target: { value: "2" } });
start.attrs.onclick();
out.afterPick = opened.pop();
// The picked plan has gone from the robot meanwhile: the confirmation opens unnamed and the server's check refuses.
sandbox.state.plansCache = [{ id: 1, name: "Mow All" }];
start.attrs.onclick();
out.planGone = opened.pop();
// The plan list follows the attached head: with the snow blower on, the mow plans are not offered at all.
const options = (c) => find(keyed(c, "ctl-plan"), (n) => n.tag === "option").map((n) => n.kids.join(""));
const text = (n) => (typeof n === "string" ? n : ((n && n.kids) || []).map(text).join(""));
sandbox.state.plansCache = [{ id: 1, name: "Mow All", heads: ["lawn mower"] },
                            { id: 2, name: "Drive", heads: ["snow blower"] }, { id: 3, name: "Old", heads: [] }];
const snow = { ...docked, robot: { head_type: 1 } };
out.snowOptions = options(sandbox.controlCard(snow));
out.mowerProOptions = options(sandbox.controlCard({ ...docked, robot: { head_type: 5 } }));
out.unknownHeadOptions = options(sandbox.controlCard(docked));
sandbox.state.plansCache = [{ id: 1, name: "Mow All", heads: ["lawn mower"] },
                            { id: 4, name: "Mow Side", heads: ["lawn mower"] }];
const none = sandbox.controlCard(snow);
out.noneForHead = { picker: !!keyed(none, "ctl-plan"), start: !!keyed(none, "ctl-start_plan"), text: text(none) };
// A plan mixing heads (runs_with empty) is offered for neither head; one with no labelled area for both.
sandbox.state.plansCache = [{ id: 1, name: "Mow All", heads: ["lawn mower"], runs_with: ["lawn mower"] },
                            { id: 3, name: "Both", heads: ["snow blower", "lawn mower"], runs_with: [] },
                            { id: 5, name: "Unlabelled", heads: [], runs_with: null }];
out.mixedSnow = options(sandbox.controlCard(snow));
out.mixedMower = options(sandbox.controlCard({ ...docked, robot: { head_type: 3 } }));
console.log(JSON.stringify(out));
