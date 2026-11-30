// A scheduled run's Start it (pendingStartButton / pendingStartTap in web/ops.js): two taps like the emergency card's,
// run with a synthetic clock and a stubbed server. Run by tests/test_pending_start_js.py. Synthetic values only.
"use strict";
const fs = require("fs");
const vm = require("vm");

const src = fs.readFileSync(require("path").join(__dirname, "..", "web", "ops.js"), "utf8");
const gapAt = src.indexOf("const ARM_MIN_GAP_MS"), gapEnd = src.indexOf("\n", gapAt) + 1;
const at = src.indexOf("const PENDING = "), fnAt = src.indexOf("async function pendingStartTap(", at);
const end = src.indexOf("\n}\n", fnAt) + 3;
if (gapAt < 0 || at < 0 || fnAt < 0 || end < 3) throw new Error("pendingStartTap not found in web/ops.js");

let now = 1000000, view = "live";
const sent = [], timers = [], redraws = { live: 0, schedule: 0 };
let blurred = 0;
const focused = { dataset: { key: "pending-start" }, blur() { blurred++; } };
const sandbox = {
  ops: { arm: null, sending: null },
  state: { get view() { return view; } },
  Date: { now: () => now },
  document: { get activeElement() { return focused; } },
  refreshLive() { redraws.live++; },
  renderSchedule() { redraws.schedule++; },
  setTimeout(f, ms) { timers.push({ f, at: now + ms }); },
  postJSON: async (url) => { sent.push(url); return { sent: true }; },
  toast() {},
  h: (tag, attrs, ...kids) => ({ tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter((k) => k),
                                  style: {}, get lastChild() { return this.kids[this.kids.length - 1]; } }),
};
vm.createContext(sandbox);
vm.runInContext(src.slice(gapAt, gapEnd) + src.slice(at, end)
  + "\nthis.pendingStartTap = pendingStartTap; this.pendingStartButton = pendingStartButton;", sandbox);
const plan = { plan: "Front lawn" };
const tap = () => sandbox.pendingStartTap(plan);
const button = () => sandbox.pendingStartButton(plan);
const text = (n) => (typeof n === "string" ? n : (n.kids || []).map(text).join(""));
const runTimers = () => { for (const t of timers.splice(0)) if (t.at <= now) t.f(); else timers.push(t); };

(async () => {
  const out = {};
  out.unarmed = { label: text(button()), nofocus: button().attrs["data-nofocus"] ?? null };
  await tap();
  out.firstTap = { sent: sent.length, armed: !!sandbox.ops.arm, label: text(button()),
                   nofocus: button().attrs["data-nofocus"] != null, cls: button().attrs.class };
  now += 400; await tap();
  out.tooQuick = { sent: sent.length, stillArmed: !!sandbox.ops.arm };
  now += 400; await tap();
  out.secondTap = { sent: sent.slice(), armAfter: sandbox.ops.arm };
  await tap(); now += 4200; runTimers();
  out.expired = { sent: sent.length, arm: sandbox.ops.arm };
  view = "schedule"; const before = redraws.schedule; await tap();
  out.onSchedule = { redrawn: redraws.schedule > before, sent: sent.length };
  out.blurs = blurred;
  console.log(JSON.stringify(out));
})();
