// Is Live's status card shown (statusCardShown in web/app.js)? Run by tests/test_status_card_js.py. Synthetic states.
"use strict";
const fs = require("fs");
const vm = require("vm");

const src = fs.readFileSync(require("path").join(__dirname, "..", "web", "app.js"), "utf8");
const at = src.indexOf("function statusCardShown("), end = src.indexOf("\n}\n", at) + 3;
if (at < 0 || end < 3) throw new Error("statusCardShown not found in web/app.js");
const box = {};
vm.createContext(box);
vm.runInContext(`${src.slice(at, end)}\nthis.statusCardShown = statusCardShown;`, box);
const docked = (robot, extra) => ({ state: "docked", activity: "docked", run: null, robot, ...extra });
const out = {
  docked: docked({}),
  charging: docked({ charging_status: 1, charging_label: null }),
  failed: docked({ charging_status: 3, charging_label: "Charging failed" }),
  noChargePeriod: docked({ charging_status: 4, charging_label: "No-charging period" }),
  hot: docked({ charging_status: 5, charging_label: "Charging delayed" }),
  idleNoChargePeriod: { state: "idle", activity: "idle", run: null,
                        robot: { charging_status: 4, charging_label: "No-charging period" } },
  ota: docked({}, { ota: { in_progress: true, progress: 42 } }),
  error: docked({ error_code: -3 }),
  run: docked({}, { run: { id: "r1", plan: {} } }),
  mowing: { state: "mowing", activity: "mowing", run: null, robot: {} },
};
for (const k of Object.keys(out)) out[k] = box.statusCardShown(out[k]);
process.stdout.write(JSON.stringify(out));
