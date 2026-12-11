/* Score server answers with the browser's deck-name, storage and intake decisions. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const context = vm.createContext({});
const web = path.join(__dirname, "..", "decklab", "web");
for (const file of ["collection.js", "collection-scan.js", "collection-scan-finish.js",
                    "collection-scan-visual.js", "collection-scan-printings.js", "collection-scan-retry.js"]) {
  vm.runInContext(fs.readFileSync(path.join(web, file), "utf8"), context, {filename: file});
}
const decisions = JSON.parse(fs.readFileSync(0, "utf8")).map(answer => {
  const deck = context.colScanAssess({nameOnly: true, audit: {mode: "deck"}}, answer, "");
  const intake = context.colScanAssess({}, answer, "");
  const storage = context.colScanAssess({audit: {mode: "section"}}, answer, "");
  const name = deck.proposals[0]?.name || null;
  // drawScanResult ranks the full list by the observed footer before showing review choices.
  const row = !intake.sure && !context.colScanDisputed(answer)
    ? context.colScanRankFooter(intake.candidates, context.colScanFooterEvidence(answer))[0]
    : intake.proposals[0];
  const edition = row?.set && row.collector_number ? row.set + "/" + row.collector_number : null;
  const accepted = {};
  if (deck.sure && name) accepted.name = name;
  if ((intake.sure || intake.needsFinish) && edition) accepted.set = row.set;
  if (intake.sure && row?.finish) accepted.finish = row.finish;
  const section = storage.proposals[0];
  // Report the first storage action before the collector answers. A finish-first
  // prompt still has several possible editions when the photograph was scored.
  const review = storage.sure ? "automatic" : storage.needsFinish ? "finish_only"
    : storage.finishCandidates?.length ? "finish_first" : "printing_check";
  return {accepted, automatic_edition: accepted.set ? edition : null,
          storage_edition: (storage.sure || storage.needsFinish) && section?.set && section.collector_number
            ? section.set + "/" + section.collector_number : null,
          storage_finish: storage.sure ? section?.finish || null : null, storage_review: review,
          first_name: name, first_edition: edition};
});
process.stdout.write(JSON.stringify(decisions));
