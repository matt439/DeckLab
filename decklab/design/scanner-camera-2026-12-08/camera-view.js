/* Local design comparison. Every displayed result comes from camera-flow's sample batch. */
function scannerElement(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function paintScannerLaunch(root, open) {
  const page = scannerElement("div", "sc-launch");
  const scan = scannerElement("button");
  scan.type = "button";
  const icon = scannerElement("span", "sc-scan-icon");
  icon.setAttribute("aria-hidden", "true");
  scan.append(icon, "Scan");
  scan.addEventListener("click", open);
  page.append(scannerElement("strong", "", "Deck Lab"), scan);
  root.replaceChildren(page);
}

function paintCameraConcept(root, design, state, act) {
  const oldFocus = root.contains(document.activeElement) ? document.activeElement : null;
  const lastSheet = root.dataset.sheet || "";
  root.dataset.sheet = state.sheet;
  if (state.screen === "entry") {
    paintScannerLaunch(root, () => act("open"));
    if (oldFocus) root.querySelector("button").focus({preventScroll:true});
    return;
  }
  const el = scannerElement;
  const camera = el("div", "sc-camera sc-" + design);
  const surface = el("div");
  const {batch, sheet, target} = state;
  const floating = design === "float";

  function button(label, className, action, value, visibleText) {
    const node = el("button", className, visibleText);
    node.type = "button";
    node.setAttribute("aria-label", label);
    node.dataset.control = [action, value].filter(part => part != null).join("-");
    node.addEventListener("click", () => act(action, value));
    return node;
  }
  function lines(title, detail, kicker) {
    const group = el("span", "sc-lines");
    if (kicker) group.append(el("span", "sc-kicker", kicker));
    group.append(el("strong", "", title));
    if (detail) group.append(el("small", "", detail));
    return group;
  }
  function modes() {
    const group = el("div", "sc-switch" + (floating ? " sc-glass" : ""));
    group.setAttribute("role", "group");
    group.setAttribute("aria-label", "Scan mode");
    for (const [action, label] of [["add", "Add"], ["audit", "Audit"]]) {
      const node = button(label, "", action, null, label);
      node.setAttribute("aria-pressed", String(action === state.mode));
      group.append(node);
    }
    return group;
  }
  function targetButton() {
    const node = button("Change audit target, " + target.label + (target.section ? ", " + target.section : ""), "sc-target sc-glass", "targets");
    const context = target.kind === "deck" ? target.label : target.label.split(" · ").slice(0, -1).join(" · ");
    node.append(el("small", "", context), el("strong", "", target.section || target.short));
    return node;
  }
  function lastCard() {
    if (!batch.latest) {
      const ready = el("span", "sc-whenempty" + (floating ? " sc-glass" : ""), "Hold a card in the frame");
      ready.setAttribute("role", "status");
      return ready;
    }
    const card = batch.latest;
    const node = button("Edit latest scan, " + card.name, "sc-latest" + (floating ? " sc-glass" : ""), "latest");
    const qty = card.qty > 1 ? " · " + card.qty + " copies" : "";
    const status = card.needsCheck ? "Check scan #" : state.mode === "audit" ? "✓ Counted #" : "✓ Scanned #";
    if (card.name === "Llanowar Elves") node.append(el("span", "sc-thumb"));
    node.append(lines(card.name, card.detail, status + card.id + qty));
    return node;
  }
  function reviewButton() {
    const checkCount = batch.toCheck ? batch.toCheck + " to check" : "";
    const node = button("Review " + batch.total + " cards" + (checkCount ? ", " + checkCount : ""), "sc-review sc-number" + (floating ? " sc-glass" : ""), "review");
    node.append(lines("Review " + batch.total, checkCount));
    return node;
  }

  // In the preview a tap on the feed stands in for presenting a new physical card.
  const stage = button("Show another sample card", "sc-stage", "capture");
  const proxy = el("span", "sc-proxy");
  const guide = el("span", "sc-guide");
  for (let corner = 0; corner < 4; corner++) guide.append(el("i"));
  proxy.append(guide);
  stage.append(proxy);
  const top = el("div", "sc-top");
  const close = button("Close camera", "sc-round sc-close sc-glass", "close", null, "×");
  const settings = button("Camera settings" + (state.diagnostics ? ", diagnostic capture on" : ""),
    "sc-round sc-more sc-glass" + (state.diagnostics ? " is-on" : ""), "settings", null, "…");
  top.append(close, floating ? modes() : target ? targetButton() : el("span", "sc-blank"), settings);
  surface.append(stage, top);
  if (floating && target) {
    const location = el("div", "sc-float-target");
    location.append(targetButton());
    surface.append(location);
  }
  const foot = el("div", "sc-foot");
  foot.append(lastCard());
  if (floating) foot.append(reviewButton());
  else {
    const bar = el("div", "sc-tray-bar");
    bar.append(modes(), reviewButton());
    foot.append(bar);
  }
  surface.append(foot);
  camera.append(surface);

  function row(title, detail, action, value) {
    const node = button([title, detail].filter(Boolean).join(", "), "sc-row", action, value);
    node.append(lines(title, detail));
    return node;
  }
  function sheetContents(panel) {
    if (sheet === "target") {
      if (state.pendingDeck) {
        state.pendingDeck.sections.forEach(section => panel.append(row(section, state.pendingDeck.label, "pick-section", section)));
      } else if (state.targetKind) {
        state.targets[state.targetKind].forEach(option => panel.append(row(option.short,
          option.kind === "deck" ? "" : option.label.split(" · ").slice(0, -1).join(" · "), "pick-target", option.id)));
      } else {
        panel.append(row("Deck box", "Check the cards in a built deck", "pick-kind", "deck"),
          row("Storage section", "Count the cards behind a divider", "pick-kind", "storage"));
      }
      if (state.targetKind) panel.append(button("Back", "sc-back", "back", null, "Back"));
    } else if (sheet === "review") {
      if (!batch.rows.length) panel.append(el("p", "", "Your scanned cards will appear here."));
      const ordered = [...batch.rows].sort((a,b) => Number(b.needsCheck) - Number(a.needsCheck) || b.id - a.id);
      for (const card of ordered) {
        const detail = "#" + card.id + " · " + card.detail + (card.qty > 1 ? " · " + card.qty + " copies" : "");
        panel.append(row(card.name, detail, "check", card.id));
      }
      panel.append(button("Back to camera", "sc-back", "dismiss", null, "Back to camera"));
    } else if (sheet === "check" || sheet === "latest") {
      const card = state.selected;
      if (!card) return;
      panel.append(el("p", "", "Scan #" + card.id + " · " + card.detail));
      if (sheet === "latest") {
        const qty = el("div", "sc-stepper");
        const minus = button("One fewer copy", "", "quantity", -1, "−");
        minus.disabled = card.qty <= 1;
        qty.append(minus, el("span", "", card.qty + (card.qty === 1 ? " copy" : " copies")), button("One more copy", "", "quantity", 1, "+"));
        panel.append(qty, button("Undo this scan", "sc-back", "undo", null, "Undo this scan"));
        if (card.needsCheck) panel.append(row("Check printing", "", "check", card.id));
      } else {
        if (card.needsCheck) {
          panel.append(el("p", "", "Does this card show FDN 227?"),
            button("Confirm FDN 227", "sc-save", "resolve", null, "Confirm FDN 227"));
        }
        panel.append(button("Back to batch", "sc-back", "back", null, "Back to batch"));
      }
    } else if (sheet === "settings") {
      const node = row("Diagnostic image capture", state.diagnostics ? "On · Stop recording" : "Off · Record scans for troubleshooting", "diagnostics");
      node.setAttribute("aria-pressed", String(state.diagnostics));
      panel.append(node, el("p", "", "When enabled, card photos are kept for a diagnostic download."));
    }
  }
  if (sheet) {
    surface.inert = true;
    const shade = el("div", "sc-shade");
    shade.addEventListener("click", e => { if (e.target === shade) act("dismiss"); });
    const panel = el("section", "sc-panel");
    const title = sheet === "target" ? state.pendingDeck ? "Which part of " + state.pendingDeck.label + "?" :
      state.targetKind === "deck" ? "Choose a deck box" : state.targetKind === "storage" ? "Choose a storage section" : "What are you auditing?" :
      sheet === "settings" ? "Camera settings" : sheet === "review" ? "Review " + batch.total + (batch.total === 1 ? " card" : " cards") : state.selected?.name || "Card";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", title);
    const head = el("div", "sc-panel-head");
    head.append(el("h3", "", title), button("Return to camera", "sc-round sc-close", "dismiss", null, "×"));
    panel.append(head);
    sheetContents(panel);
    shade.append(panel);
    camera.append(shade);
  }
  camera.addEventListener("keydown", e => {
    if (e.key === "Escape") { e.preventDefault(); act(sheet ? "back" : "close"); }
  });
  // Return keyboard users to the control that opened the sheet after each redraw.
  const oldControl = oldFocus?.dataset.control;
  if (!lastSheet && sheet) root.dataset.opener = oldControl || "";
  root.replaceChildren(camera);
  if (oldFocus) {
    const area = sheet ? camera.querySelector(".sc-panel") : surface;
    const desired = !sheet && lastSheet ? root.dataset.opener : oldControl;
    const matching = Array.from(area.querySelectorAll("button")).find(node => node.dataset.control === desired && !node.disabled);
    (matching || area.querySelector(sheet ? ".sc-row, .sc-save, .sc-back, .sc-round" : ".sc-switch button, .sc-round"))?.focus({preventScroll:true});
  }
}
