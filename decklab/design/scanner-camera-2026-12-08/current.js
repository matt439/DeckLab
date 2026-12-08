/* Self-contained comparison of the existing Scan entry and a captured phone session. */
function mountCurrentScanner(root, initialView = "camera") {
  const document = root.ownerDocument;
  const imagePath = root.dataset.currentImage || "current-camera.webp";
  const sampleDeck = "Elves";
  const storageName = "Fixture box · Row 1 · Artifact creatures";
  const screen = make("section");
  screen.className = "scanner-baseline";
  screen.setAttribute("aria-label", "Current Deck Lab scanner");
  const style = make("style");
  style.textContent = `
    .scanner-baseline { box-sizing:border-box; height:100%; width:100%; min-height:0; overflow:auto; position:relative; background:#fafbf9; color:#232923; font:400 15px/1.42 system-ui,sans-serif; text-align:left; }
    .scanner-baseline * { box-sizing:border-box; }
    .scanner-baseline .cb-page { padding:16px; }
    .scanner-baseline h2,.scanner-baseline h3 { margin:0 0 12px; line-height:1.25; color:inherit; }
    .scanner-baseline h2 { font-size:1.45em; }
    .scanner-baseline h3 { font-size:1.05em; }
    .scanner-baseline p { margin:12px 0; color:inherit; font:inherit; }
    .scanner-baseline button,.scanner-baseline summary { color:inherit; font:inherit; cursor:pointer; }
    .scanner-baseline .cb-button { display:inline-block; background:#e6ebe7; color:#202820; border:1px solid #aeb8b1; border-radius:7px; padding:9px 12px; margin:4px 4px 4px 0; font-weight:550; }
    .scanner-baseline .cb-primary { background:#6036bb; border-color:#6036bb; color:white; }
    .scanner-baseline .cb-task { display:block; width:100%; padding:0; border:1px solid #c7cec9; border-radius:10px; margin:8px 0; background:white; text-align:left; }
    .scanner-baseline summary,.scanner-baseline button.cb-task { padding:13px; color:#413089; font-weight:650; }
    .scanner-baseline .cb-option,.scanner-baseline .cb-link { display:block; border:0; background:transparent; padding:9px 12px; color:#49329a; text-align:left; text-decoration:underline; }
    .scanner-baseline .cb-link { padding-inline:0; }
    .scanner-baseline .cb-sub { padding:4px 12px; color:#4d554f; font-size:.9em; }
    .scanner-baseline .cb-warning { padding:12px; border-radius:7px; background:#fff3d1; }
    .scanner-baseline .cb-shot { display:block; width:100%; height:100%; object-fit:contain; background:#1e1f20; }
    .scanner-baseline .cb-live { height:100%; display:flex; flex-direction:column; background:#212121; color:white; }
    .scanner-baseline .cb-live header { padding:8px 12px; color:#242824; background:white; }
    .scanner-baseline .cb-live header strong { display:block; }
    .scanner-baseline .cb-scene { position:relative; display:grid; place-items:center; overflow:hidden; flex:1; min-height:0; background:#888; }
    .scanner-baseline .cb-scene img { width:80%; height:82%; object-fit:contain; }
    .scanner-baseline .cb-stop { position:absolute; inset:4px 4px auto auto; }
    .scanner-baseline .cb-live footer { padding:8px 12px; background:#151515; font-weight:600; }
  `;
  if (initialView === "entry") {
    paintScannerLaunch(root, () => {
      root.replaceChildren(style, screen);
      hub();
      screen.querySelector("h2").focus({preventScroll:true});
    });
  } else {
    root.replaceChildren(style, screen);
    showOriginal();
  }

  function make(tag, text) {
    const element = document.createElement(tag);
    if (text) element.textContent = text;
    return element;
  }
  function action(label, go, className = "cb-button") {
    const button = make("button", label);
    button.type = "button";
    button.className = className;
    button.addEventListener("click", go);
    return button;
  }
  function page(title, ...content) {
    const panel = make("div");
    panel.className = "cb-page";
    const heading = make("h2", title);
    heading.tabIndex = -1;
    panel.append(heading, ...content);
    const restoreFocus = screen.contains(document.activeElement);
    screen.replaceChildren(panel);
    screen.scrollTop = 0;
    if (restoreFocus) heading.focus({preventScroll:true});
  }
  function picker(title, ...children) {
    const group = make("details");
    group.className = "cb-task";
    group.append(make("summary", title), ...children);
    return group;
  }
  function hub() {
    const group = make("strong", "Fixture box · Row 1");
    group.className = "cb-sub";
    page("Scan", picker("Check a deck box", action(sampleDeck, deck, "cb-option")),
      picker("Check a storage section", group, action("Artifact creatures", () => capture("storage"), "cb-option")),
      action("Add new copies", () => capture("add"), "cb-task"),
      action("Review or undo a scan-to-add batch", () => page("Activity", make("p", "No scan-to-add batches."), action("Back to Scan", hub)), "cb-link"));
  }
  function deck() {
    const sections = ["Main deck", "Commander", "Companion", "Sideboard"];
    page("Review box", make("h3", sampleDeck), make("p", "Scan the box to find missing, extra or misplaced cards. You can also enter or correct counts below."),
      make("h3", "Scan box by section"), ...sections.map(section => action("Scan " + section, () => capture("deck", section))),
      action("Back to Scan", hub, "cb-link"));
  }
  function capture(kind, section = "") {
    const add = kind === "add", isDeck = kind === "deck";
    const title = add ? "Scan new cards to add" : isDeck ? "Scan " + section : storageName;
    const intro = make("p", add ? "Saving this batch increases quantities in the collection, including printings you already own." :
      isDeck ? "Count only " + section.toLowerCase() + " cards. Set tokens aside." : "Check each printing and finish. Set basic lands aside.");
    if (add) intro.className = "cb-warning";
    page(title, intro, ...(add ? [action("Audit cards already recorded", hub), make("p", "Fill the frame with one upright card. Keep the set and number at the bottom in focus.")] : []),
      action("Start live camera", () => live(kind, section, title), "cb-button" + (add ? "" : " cb-primary")),
      action("Cancel", isDeck ? deck : hub, "cb-link"));
  }
  function previewImage(path, alt) {
    const image = make("img");
    image.alt = alt;
    image.src = path;
    return image;
  }
  function showOriginal() {
    const image = previewImage(imagePath, "Current storage audit camera at scan four, with one copy to check. The Recording, Stop camera, quantity, retry, undo, capture and review controls surround the card.");
    image.className = "cb-shot";
    screen.replaceChildren(image);
  }
  function live(kind, section, title) {
    const panel = make("div");
    panel.className = "cb-live";
    const heading = make("header", kind === "deck" ? "Deck box audit · " + sampleDeck : kind === "add" ? "Home collection" : "Storage audit");
    heading.append(make("strong", title));
    const scene = make("div");
    scene.className = "cb-scene";
    const stop = action("Stop camera", () => capture(kind, section), "cb-button cb-stop");
    scene.append(previewImage("reference-card.webp", "Llanowar Elves in the viewfinder"), stop);
    panel.append(heading, scene, make("footer", "Hold a card still in the guide."));
    screen.replaceChildren(panel);
    stop.focus({preventScroll:true});
  }
}
