// Health → Link's "Cloud broker" row (brokerText in web/app.js): the plain words for each broker kind.
// Run by tests/test_broker_text_js.py. Synthetic hosts only.
"use strict";
const fs = require("fs");
const vm = require("vm");

const src = fs.readFileSync(require("path").join(__dirname, "..", "web", "app.js"), "utf8");
const at = src.indexOf("function brokerText("), end = src.indexOf("\n}\n", at) + 3;
if (at < 0 || end < 3) throw new Error("brokerText not found in web/app.js");
const box = {};
vm.createContext(box);
vm.runInContext(`${src.slice(at, end)}\nthis.brokerText = brokerText;`, box);
const out = {};
for (const [k, v] of [["new", "new (broker.example.com)"], ["legacy", "legacy (mqtt.example.com)"],
                      ["demo", "demo robot"], ["none", null]]) out[k] = box.brokerText(v);
process.stdout.write(JSON.stringify(out));
