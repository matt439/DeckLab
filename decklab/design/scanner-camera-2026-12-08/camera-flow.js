/* Interaction model for the two scanner concepts. All batches are disposable fixtures. */
function mountCameraConcept(root, design, initialView) {
  const targets = {
    deck: [
      {id: "fixture-elves", kind: "deck", short: "Elves", label: "Elves", sections: ["Main deck", "Sideboard"]},
      {id: "fixture-artifacts", kind: "deck", short: "Artifacts", label: "Artifacts", sections: ["Main deck"]},
    ],
    storage: [
      {id: "fixture-artifact-creatures", kind: "storage", short: "Artifact creatures",
        label: "Fixture box · Row 1 · Artifact creatures"},
      {id: "fixture-green-creatures", kind: "storage", short: "Green creatures",
        label: "Fixture box · Row 2 · Green creatures"},
    ],
  };
  const startInCamera = initialView === "camera";
  const batches = new Map();
  let screen = startInCamera ? "camera" : "entry";
  let mode = startInCamera ? "audit" : "add";
  let target = startInCamera ? targets.storage[0] : null;
  let sheet = "", targetKind = "", pendingDeck = null, selectedId = null, diagnostics = startInCamera;
  let sampleTimer, disposed = false;

  function key() {
    if (mode === "add") return "add";
    return target.kind === "deck" ? target.id + "/" + target.section : target.id;
  }

  function batch() {
    if (!batches.has(key())) batches.set(key(), {nextId: 1, rows: [], firstCaptured: false});
    return batches.get(key());
  }

  function append(name = "Llanowar Elves", detail = "FDN 227 · Non-foil", needsCheck = false) {
    const current = batch();
    current.rows.push({id: current.nextId++, name, detail, needsCheck, qty: 1});
    current.firstCaptured = true;
  }

  if (startInCamera) {
    append("Llanowar Elves", "Check set code", true);
    append("Sol Ring", "C21 252 · Non-foil");
    append("Forest", "FDN 281 · Non-foil");
    append();
  }

  function clearSheet() {
    sheet = "";
    targetKind = "";
    pendingDeck = null;
    selectedId = null;
  }

  function commitTarget(picked) {
    mode = "audit";
    target = picked;
    clearSheet();
  }

  function paint() {
    const rows = batch().rows;
    const latest = rows.at(-1) || null;
    const selected = sheet === "latest" ? latest : rows.find(row => row.id === selectedId) || null;
    const total = rows.reduce((sum, row) => sum + row.qty, 0);
    const toCheck = rows.filter(row => row.needsCheck).length;
    paintCameraConcept(root, design, {screen, sheet, mode, target, targetKind, pendingDeck, targets, diagnostics, selected,
      batch: {rows, total, toCheck, latest}}, act);
  }

  function firstSample() {
    if (screen !== "camera" || sheet) return;
    const current = batch();
    if (current.firstCaptured) return;
    sampleTimer = setTimeout(() => {
      if (disposed || screen !== "camera" || sheet || batch() !== current || current.firstCaptured || document.hidden) return;
      append();
      paint();
    }, 1500);
  }

  function act(action, value) {
    if (disposed || (screen === "entry" && action !== "open")) return;
    switch (action) {
      case "open":
      case "add":
        screen = "camera";
        mode = "add";
        target = null;
        clearSheet();
        break;
      case "close":
        screen = "entry";
        diagnostics = false;
        clearSheet();
        break;
      case "targets":
      case "audit":
        clearSheet();
        sheet = "target";
        break;
      case "pick-kind":
        if (sheet !== "target" || !Object.hasOwn(targets, value)) return;
        pendingDeck = null;
        targetKind = value;
        break;
      case "pick-target": {
        if (sheet !== "target" || !targetKind) return;
        const picked = targets[targetKind].find(item => item.id === value);
        if (!picked) return;
        if (picked.kind !== "deck") commitTarget(picked);
        else if (picked.sections.length === 1) commitTarget({...picked, section: picked.sections[0]});
        else pendingDeck = picked;
        break;
      }
      case "pick-section":
        if (sheet !== "target" || !pendingDeck?.sections.includes(value)) return;
        commitTarget({...pendingDeck, section: value});
        break;
      case "back":
        if (pendingDeck) pendingDeck = null;
        else if (sheet === "target" && targetKind) targetKind = "";
        else if (sheet === "check") { sheet = "review"; selectedId = null; }
        else clearSheet();
        break;
      case "dismiss":
        clearSheet();
        break;
      case "review":
      case "settings":
        clearSheet();
        sheet = action;
        break;
      case "check": {
        const row = batch().rows.find(item => item.id === Number(value));
        if (!row) return;
        sheet = "check";
        selectedId = row.id;
        break;
      }
      case "resolve": {
        const row = batch().rows.find(item => item.id === selectedId);
        if (sheet !== "check" || !row?.needsCheck) return;
        row.detail = "FDN 227 · Non-foil";
        row.needsCheck = false;
        selectedId = null;
        sheet = "review";
        break;
      }
      case "latest":
        if (!batch().rows.length) return;
        sheet = "latest";
        break;
      case "quantity": {
        const row = batch().rows.at(-1);
        if (!row || ![1, -1].includes(Number(value))) return;
        row.qty = Math.max(1, row.qty + Number(value));
        break;
      }
      case "undo":
        if (!batch().rows.length) return;
        batch().rows.pop();
        clearSheet();
        break;
      case "diagnostics":
        if (sheet !== "settings") return;
        diagnostics = !diagnostics;
        break;
      case "capture":
        if (sheet) return;
        append();
        break;
      default:
        return;
    }
    clearTimeout(sampleTimer);
    firstSample();
    paint();
  }

  paint();
  return () => { disposed = true; clearTimeout(sampleTimer); };
}
