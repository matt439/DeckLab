"""Node-executed behavioral tests for Deck Lab Simulator web UI modules."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parents[2] / "companion" / "web"
NODE = shutil.which("node")

HARNESS_JS = r"""
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");

const webDir = process.env.DL_WEB_DIR;

class FakeNode {
  constructor(nodeType, tag = "") {
    this.nodeType = nodeType;
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.parentNode = null;
    this.attrs = {};
    this.dataset = {};
    this.className = "";
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.id = "";
    this.title = "";
    this.style = "";
    this._text = "";
    this._listeners = {};
  }
  get textContent() {
    if (this.nodeType === 3) return this._text;
    return this.children.map((c) => c.textContent).join("");
  }
  set textContent(v) {
    if (this.nodeType === 3) { this._text = String(v ?? ""); return; }
    this.children = [];
    if (v != null && String(v) !== "") this.appendChild(doc.createTextNode(String(v)));
  }
  setAttribute(k, v) {
    const s = String(v);
    this.attrs[k] = s;
    if (k === "id") this.id = s;
    else if (k === "class") this.className = s;
    else if (k === "title") this.title = s;
    else if (k === "style") this.style = s;
    else if (k === "value") this.value = s;
    else if (k === "checked") this.checked = true;
    else if (k === "disabled") this.disabled = true;
    else if (k === "selected") this.selected = true;
  }
  getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  appendChild(child) {
    if (!child) return child;
    if (child.parentNode) child.parentNode.removeChild(child);
    child.parentNode = this;
    this.children.push(child);
    return child;
  }
  removeChild(child) {
    const idx = this.children.indexOf(child);
    if (idx >= 0) { this.children.splice(idx, 1); child.parentNode = null; }
    return child;
  }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  replaceChildren(...nodes) {
    for (const c of this.children) c.parentNode = null;
    this.children = [];
    for (const n of nodes) if (n) this.appendChild(n);
  }
  replaceWith(other) {
    if (!this.parentNode) return;
    const idx = this.parentNode.children.indexOf(this);
    if (idx >= 0) {
      this.parentNode.children[idx] = other;
      other.parentNode = this.parentNode;
      this.parentNode = null;
    }
  }
  addEventListener(type, fn) {
    if (!this._listeners[type]) this._listeners[type] = [];
    this._listeners[type].push(fn);
  }
  dispatchEvent(evt) {
    const type = evt && evt.type;
    evt.target = evt.target || this;
    if (typeof this["on" + type] === "function") this["on" + type](evt);
    for (const fn of this._listeners[type] || []) fn(evt);
  }
  click() { return this.onclick ? this.onclick({ type: "click", target: this }) : undefined; }
  querySelectorAll() { return []; }
}

function findAll(root, pred, out = []) {
  if (!root || typeof root !== "object") return out;
  if (pred(root)) out.push(root);
  for (const c of root.children || []) findAll(c, pred, out);
  return out;
}
const hasClass = (node, cls) => String(node.className || "").split(/\s+/).includes(cls);
const byId = (root, id) => findAll(root, (n) => n.id === id)[0] || null;
const byClass = (root, cls) => findAll(root, (n) => hasClass(n, cls));
const byTag = (root, tag) => findAll(root, (n) => n.tagName === tag.toUpperCase());

const docRoot = new FakeNode(1, "html");
const toastRegion = new FakeNode(1, "div");
toastRegion.id = "toast-region";
const doc = {
  documentElement: docRoot,
  createElement: (tag) => new FakeNode(1, tag),
  createTextNode: (t) => { const n = new FakeNode(3); n._text = String(t); return n; },
  getElementById: (id) => id === "toast-region" ? toastRegion : (activeSlots[id] || null),
  querySelectorAll: () => [],
  addEventListener: () => {},
};
const activeSlots = {};
const lsMap = new Map();
const fetchCalls = [];
let fetchHandler = async () => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true }) });
let confirmResult = true;
const confirmCalls = [];

class FakeCustomEvent {
  constructor(type, init = {}) { this.type = type; this.detail = init.detail; }
}

const ctxObj = {
  console,
  URL,
  URLSearchParams,
  Number,
  String,
  Boolean,
  Array,
  Object,
  Math,
  Date,
  RegExp,
  JSON,
  Error,
  Map,
  Set,
  Promise,
  encodeURIComponent,
  decodeURIComponent,
  setTimeout: () => 0,
  clearTimeout: () => {},
  setInterval: () => 0,
  clearInterval: () => {},
  document: doc,
  CustomEvent: FakeCustomEvent,
  localStorage: {
    getItem: (k) => (lsMap.has(k) ? lsMap.get(k) : null),
    setItem: (k, v) => lsMap.set(k, String(v)),
    removeItem: (k) => lsMap.delete(k),
  },
  confirm: (msg) => { confirmCalls.push(msg); return confirmResult; },
  fetch: (url, init) => { fetchCalls.push({ url, init }); return fetchHandler(url, init); },
  matchMedia: () => ({ matches: false }),
  addEventListener: () => {},
  dispatchEvent: () => {},
};
ctxObj.window = ctxObj;
const sandbox = vm.createContext(ctxObj);

for (const file of [
  "companion.js",
  "symbols.js",
  "decks-analysis-panels.js",
  "decks-analysis.js",
  "decks-forge-detail.js",
  "decks-forge.js",
]) {
  const code = fs.readFileSync(path.join(webDir, file), "utf8");
  vm.runInContext(code, sandbox, { filename: file });
}

const panels = sandbox.window.DeckLabDecksPanels;

async function main() {
  const results = {};

  // --- 1. Analysis extras: colour shortfalls, role targets, answers, types/tribes/keywords, guidance ---
  const deck = {
    id: "d1",
    title: "Test Commander",
    format: "commander",
    card_count: 4,
    sections: {
      Commander: [{ quantity: 1, name: "Ghalta, Primal Hunger", set: "fdn", number: "222" }],
      Deck: [
        { quantity: 1, name: "Sol Ring", set: "cmm", number: "410" },
        { quantity: 2, name: "Llanowar Elves", set: "fdn", number: "227" },
        { quantity: 1, name: "Arcane Signet", set: "cmm", number: "366" },
      ],
    },
  };
  const analysisData = {
    cards_ready: true,
    has_overlay: true,
    rules: { legal: true, problems: [], warnings: [] },
    market_value: { currency: "USD", total: 12.5, price_date: "2026-09-28" },
    ownership: {
      "Sol Ring": { needed: 1, owned: 1 },
      "Llanowar Elves": { needed: 2, owned: 1 },
    },
    card_meta: {
      "Ghalta, Primal Hunger": { mana_cost: "{10}{G}{G}", cmc: 12, unit_price: 2.0 },
      "Sol Ring": { mana_cost: "{1}", cmc: 1, unit_price: 1.5 },
      "Llanowar Elves": { mana_cost: "{G}", cmc: 1, unit_price: 0.5 },
      "Arcane Signet": { mana_cost: "{2}", cmc: 2, unit_price: 8.5 },
    },
    stats: {
      counts: { main: 4, sideboard: 0 },
      curve: { average_mv: 4.0, creatures: 2, noncreatures: 2, buckets: [{ mv: "1", total: 2, creatures: 1 }] },
      guidance: { note: "Commander sample guidance note." },
      lands: { effective: 34, recommended: 37, verdict: "low", verdict_text: "Add 3 lands", formula: { worked: "31.42 + 3.13 * 1.8" }, rule_of_thumb: { text: "Rule of thumb: 36-38 lands." } },
      colours: {
        ok: false,
        table: 99,
        table_note: "Karsten 99-card table used.",
        land_note: "Includes MDFCs.",
        colours: [{
          colours: "G",
          name: "green",
          short: [{ cost_in_colours: "GG", turn: 2, have: 18, needed: 22, margin: -4, ok: false, cards: [{ qty: 1, name: "Ghalta, Primal Hunger" }] }],
        }],
      },
      role_targets: {
        episode: 625,
        categories: [
          { category: "ramp", label: "Ramp", count: 8, target: 10, status: "below", about: true },
          { category: "draw", label: "Card Advantage", count: 12, target: 12, status: "at", about: false },
        ],
      },
      roles: [{ role: "ramp", count: 8, cards: [{ qty: 1, name: "Sol Ring" }] }],
      answers: {
        checked: true,
        gaps: ["Enchantments"],
        unchecked: ["Graveyards"],
        other: { checked: true, count: 1, cards: [{ qty: 1, name: "Beast Within" }] },
        kinds: [
          { kind: "creature", label: "Creatures", checked: true, count: 3, modes: { targeted: { count: 2 }, mass: { count: 1 } }, speeds: { instant: { count: 2 }, sorcery: { count: 1 }, permanent: { count: 0 } } },
          { kind: "enchantment", label: "Enchantments", checked: true, count: 0, modes: { targeted: { count: 0 }, mass: { count: 0 } }, speeds: { instant: { count: 0 }, sorcery: { count: 0 }, permanent: { count: 0 } } },
        ],
      },
      types: [{ type: "creature", count: 2, cards: [{ qty: 1, name: "Llanowar Elves" }] }],
      tribes: { types: [{ type: "Elf", count: 2 }], changelings: { count: 1, note: "Counts as all types" } },
      keywords: [{ keyword: "Trample", count: 1 }],
    },
  };
  const aCtx = {
    ui: { checkLegality: true, editingList: false },
    FORMATS: [["commander", "Commander"]],
    loadDecks: async () => {},
    loadAnalysis: async () => {},
    renderWorkspace: () => {},
  };
  const aRoot = panels.renderAnalysisSubtab(aCtx, deck, analysisData);
  const aText = aRoot.textContent;
  assert.ok(aText.includes("Commander sample guidance note."));
  assert.ok(aText.includes("Add 3 lands"));
  assert.ok(aText.includes("31.42 + 3.13 * 1.8"));
  assert.ok(aText.includes("Karsten 99-card table used."));
  assert.ok(aText.includes("Short -4"));
  assert.ok(aText.includes("Command Zone #625"));
  assert.ok(aText.includes("8 / ~10"));
  assert.ok(aText.includes("12 / 12"));
  assert.ok(aText.includes("1 gap"));
  assert.ok(aText.includes("Enchantments"));
  assert.ok(aText.includes("Creature 2"));
  assert.ok(aText.includes("Elf 2"));
  assert.ok(aText.includes("Changelings 1"));
  assert.ok(aText.includes("Trample 1"));
  assert.ok(byClass(aRoot, "is-short").length >= 1);
  assert.ok(byClass(aRoot, "is-gap").length >= 1);
  assert.ok(byClass(aRoot, "is-below").length >= 1);
  assert.ok(byClass(aRoot, "is-at").length >= 1);
  results.analysisExtras = true;

  // --- 2. Card table live search, ownership filter, and sort ---
  const searchInput = byTag(aRoot, "input").find((i) => i.getAttribute("type") === "search");
  const selects = byTag(aRoot, "select");
  const ownSelect = selects.find((s) => s.getAttribute("aria-label") === "Filter by collection ownership");
  const sortSelect = selects.find((s) => s.getAttribute("aria-label") === "Sort cards");
  assert.ok(searchInput && ownSelect && sortSelect);

  const tables = byTag(aRoot, "table");
  const cardTable = tables[tables.length - 1];
  const tbody = byTag(cardTable, "tbody")[0];

  searchInput.value = "ring";
  searchInput.oninput({ target: searchInput });
  assert.ok(tbody.textContent.includes("Sol Ring"));
  assert.ok(!tbody.textContent.includes("Llanowar Elves"));
  // Search input element identity preserved in place.
  assert.strictEqual(byTag(aRoot, "input").find((i) => i.getAttribute("type") === "search"), searchInput);

  searchInput.value = "";
  searchInput.oninput({ target: searchInput });
  sortSelect.value = "price";
  sortSelect.onchange({ target: sortSelect });
  const priceRows = byTag(tbody, "tr");
  assert.ok(priceRows[0].textContent.includes("Arcane Signet"));
  assert.ok(priceRows[priceRows.length - 1].textContent.includes("Llanowar Elves"));

  ownSelect.value = "owned";
  ownSelect.onchange({ target: ownSelect });
  assert.ok(tbody.textContent.includes("Sol Ring"));
  assert.ok(!tbody.textContent.includes("Arcane Signet"));
  results.cardTable = true;

  // --- 3. Forge swap row qty inputs affect POST /api/forge/runs payload ---
  fetchCalls.length = 0;
  const fUi = {
    selectedId: "d1",
    forgeInfo: { ready: true, recommended_preset: "quick", presets: { quick: { id: "quick", label: "Quick", opponents: 4, games_per_opponent: 20, description: "desc" } } },
    forgeMode: "variant",
    forgePreset: "quick",
    forgeRuns: [],
    swaps: [{ outQty: 2, outName: "Llanowar Elves", inQty: 3, inName: "Pick Your Poison" }],
    podOpponents: ["", "", ""],
    podGames: 16,
  };
  const fCtx = {
    ui: fUi,
    loadDecks: async () => {},
    loadForgeData: async () => {},
    renderWorkspace: () => {},
  };
  const fRoot = panels.renderForgeSubtab(fCtx, deck);
  const qtyInputs = byClass(fRoot, "dl-qty-input");
  assert.equal(qtyInputs.length, 2);
  qtyInputs[0].value = "0";
  qtyInputs[0].onchange({ target: qtyInputs[0] });
  assert.equal(fUi.swaps[0].outQty, 1);
  qtyInputs[0].value = "4";
  qtyInputs[0].oninput({ target: qtyInputs[0] });
  qtyInputs[1].value = "4";
  qtyInputs[1].oninput({ target: qtyInputs[1] });

  const runBtn = byTag(fRoot, "button").find((b) => b.textContent === "Run Paired A/B Test");
  assert.ok(runBtn);
  await runBtn.click();
  const postRun = fetchCalls.find((c) => c.url === "/api/forge/runs" && c.init.method === "POST");
  assert.ok(postRun);
  const payload = JSON.parse(postRun.init.body);
  assert.deepEqual(payload.remove, [[4, "Llanowar Elves"]]);
  assert.deepEqual(payload.add, [[4, "Pick Your Poison"]]);
  results.forgeSwapQty = true;

  // --- 4. Forge Details drill-down: gauntlet, cardstats, variant A/B + apply, pod ---
  const gauntletRun = {
    id: "r_gauntlet",
    kind: "gauntlet",
    preset: "quick",
    status: "done",
    started_at: "2026-10-01T12:00:00Z",
    summary: { win_rate: 0.6, games: 20, played_opponents: 1, total_opponents: 1, tally: { ahead: 1, even: 0, behind: 0 } },
    detail: {
      overall: { rate: 0.6, low: 0.39, high: 0.78, games: 20 },
      played: 1,
      of: 1,
      opponents: [{ id: "o1", title: "Mono Red Burn", tier: "A", games: 20, wins: 12, losses: 8, draws: 0, rate: { value: 0.6, low: 0.39, high: 0.78 } }],
      cardstats: {
        commander: [{ name: "Ghalta, Primal Hunger", cast_share: 0.75, avg_first_turn: 5.2, wr_cast: { value: 0.7 }, shrunk: 0.08, verdict: "more" }],
        rows: [{ name: "Sol Ring", qty: 1, drawn_share: 0.5, avg_turn: 2.1, wr_drawn: { value: 0.8 }, diff: { value: 0.12 }, verdict: "more" }],
      },
    },
  };
  const gNode = panels.renderForgeRunDetail(fCtx, gauntletRun);
  assert.ok(gNode.textContent.includes("Mono Red Burn"));
  assert.ok(gNode.textContent.includes("Per-Card Forge Impact"));
  assert.ok(gNode.textContent.includes("Sol Ring"));
  assert.ok(gNode.textContent.includes("Ghalta, Primal Hunger (Cmdr)"));

  let loadDecksCalled = 0;
  fetchCalls.length = 0;
  confirmCalls.length = 0;
  const vCtx = {
    ui: fUi,
    loadDecks: async () => { loadDecksCalled += 1; },
    loadForgeData: async () => {},
    renderWorkspace: () => {},
  };
  const variantRun = {
    id: "r_variant",
    kind: "variant",
    preset: "quick",
    status: "done",
    summary: { remove: [[1, "Llanowar Elves"]], add: [[1, "Sol Ring"]], delta: 0.08, ci_low: 0.02, ci_high: 0.14, verdict: "variant_better", verdict_text: "Variant beats base." },
    detail: {
      games_per_opponent: 40,
      looks: [{ games_per_opponent: 40, delta: 0.08, low: 0.02, high: 0.14, z: 2.5, bound: 2.1, decision: "variant_better", stopped: true, interim: true }],
    },
  };
  const vNode = panels.renderForgeRunDetail(vCtx, variantRun);
  assert.ok(vNode.textContent.includes("Sequential Looks"));
  assert.ok(vNode.textContent.includes("variant better"));
  assert.ok(vNode.textContent.includes("2.50"));
  const applyBtn = byTag(vNode, "button").find((b) => b.textContent === "Apply Swap to Deck");
  assert.ok(applyBtn);
  await applyBtn.click();
  assert.equal(confirmCalls.length, 1);
  assert.ok(fetchCalls.some((c) => c.url === "/api/forge/runs/r_variant/apply" && c.init.method === "POST"));
  assert.equal(loadDecksCalled, 1);
  assert.ok(toastRegion.textContent.includes("Applied swap to deck."));

  const podRun = {
    id: "r_pod",
    kind: "pod",
    status: "done",
    summary: { games: 16 },
    detail: {
      completed: 16,
      sides: [{ id: "d1", title: "Ghalta" }, { id: "o2", title: "Atraxa" }],
      summary: {
        counted: 16,
        draws: 1,
        clock_stops: 0,
        ai_timeouts: 0,
        failed_batches: 0,
        by_deck: {
          d1: { wins: 6, pods: 16, rate: 0.375, range: [0.18, 0.61] },
          o2: { wins: 4, pods: 16, rate: 0.25, range: [0.1, 0.5] },
        },
      },
    },
  };
  const pNode = panels.renderForgeRunDetail(fCtx, podRun);
  assert.ok(pNode.textContent.includes("Seat Breakdown"));
  assert.ok(pNode.textContent.includes("Seat 1"));
  assert.ok(pNode.textContent.includes("37.5%"));
  assert.ok(pNode.textContent.includes("Atraxa"));
  results.forgeDetails = true;

  // --- 5. loadForgeRunDetail caches and renders into #dl-forge-detail-slot ---
  const detailSlot = new FakeNode(1, "div");
  detailSlot.id = "dl-forge-detail-slot";
  activeSlots["dl-forge-detail-slot"] = detailSlot;
  fetchHandler = async () => ({
    ok: true, status: 200, headers: { get: () => "application/json" },
    json: async () => ({ ok: true, run: gauntletRun }),
  });
  await panels.loadForgeRunDetail(fCtx, "r_gauntlet");
  assert.ok(detailSlot.textContent.includes("Mono Red Burn"));
  assert.ok(fUi.forgeRunDetails.r_gauntlet);
  results.loadDetail = true;

  process.stdout.write(JSON.stringify(results));
}

main().catch((err) => {
  process.stderr.write(String(err && err.stack || err));
  process.exit(1);
});
"""


@unittest.skipUnless(NODE, "Node.js is required for Simulator web behavior tests")
class CompanionWebBehaviorTests(unittest.TestCase):
    def test_analysis_card_table_and_forge_ui_behavior(self):
        env = {**os.environ, "DL_WEB_DIR": str(WEB_DIR)}
        proc = subprocess.run(
            [NODE, "-e", HARNESS_JS],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}")
        data = json.loads(proc.stdout)
        self.assertEqual(
            data,
            {
                "analysisExtras": True,
                "cardTable": True,
                "forgeSwapQty": True,
                "forgeDetails": True,
                "loadDetail": True,
            },
        )


if __name__ == "__main__":
    unittest.main()
