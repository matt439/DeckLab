/* Score server answers with the browser's actual deck-name and intake decisions. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const context = vm.createContext({});
const web = path.join(__dirname, "..", "decklab", "web");
for (const file of ["collection.js", "collection-scan.js", "collection-scan-finish.js",
                    "collection-scan-visual.js", "collection-scan-printings.js"]) {
  vm.runInContext(fs.readFileSync(path.join(web, file), "utf8"), context, {filename: file});
}
const decisions = JSON.parse(fs.readFileSync(0, "utf8")).map(answer => {
  const deck = context.colScanAssess({nameOnly: true, audit: {mode: "deck"}}, answer, "");
  const intake = context.colScanAssess({}, answer, "");
  const name = deck.proposals[0]?.name || null;
  const row = intake.proposals[0];
  const edition = row?.set && row.collector_number ? row.set + "/" + row.collector_number : null;
  const accepted = {};
  if (deck.sure && name) accepted.name = name;
  if ((intake.sure || intake.needsFinish) && edition) accepted.set = row.set;
  if (intake.sure && row?.finish) accepted.finish = row.finish;
  return {accepted, automatic_edition: accepted.set ? edition : null,
          first_name: name, first_edition: edition};
});
process.stdout.write(JSON.stringify(decisions));
