"use strict";

/* The P1 deck header's library navigation and recorded edit date. Navigation reads a fresh visible shelf;
   it never uses another person's cached library. It keeps the library filters when they include this deck,
   otherwise uses all visible ordinary decks. The page itself and every linked deck remain server-guarded. */

/** Open the saved list's benchmark from the deck header or the Library preview. */
function deckGauntletLink(id, version, { featured = false } = {}) {
  if (id.startsWith(BOX_PREFIX)) return null;
  const href = deckHref(id, version) + "&tab=analysis&part=gauntlet";
  const onclick = event => {
    if (event.defaultPrevented || event.button > 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    // Always reach the benchmark, even after scrolling away from it on a previous visit.
    if (location.hash !== href) { state.scroll.delete(href); return; }
    event.preventDefault();
    openDeckTab("analysis", { to: "sec-gauntlet" });
  };
  if (featured) {
    const label = "Open Forge gauntlet";
    const purpose = el("span", { id: "forge-entry-purpose", text: "Test this deck in 1v1 games against outside opponents." });
    return el("a", { href, onclick, class: "btn btn-feature", "aria-label": label, "aria-describedby": purpose.id },
      el("strong", {}, label), purpose);
  }
  const label = "Test deck with Forge gauntlet";
  return el("a", { href, onclick, class: "btn btn-accent deck-test", text: "Test", "aria-label": label, title: label });
}

/** The actual last edit, in the device's date/time zone. Unknown or invalid metadata adds no date. */
function deckChangedDate(edited) {
  if (!edited) return null;
  const when = new Date(edited);
  if (Number.isNaN(when.getTime())) return null;
  return el("time", { class: "deck-changed", datetime: when.toISOString(),
    title: `Last changed ${when.toLocaleString(LOCALE, { dateStyle: "long", timeStyle: "short" })}`,
    text: `Last changed ${simDay(when)}` });
}

/** Previous/next through the last library filter, in the same grouped order as the lab's rows. */
function deckNeighbours(data) {
  if (!["casual", "commander"].includes(data.summary.kind) || data.summary.read_only) return null;
  const nav = el("nav", { class: "deck-neighbours", "aria-label": "Decks in the library", hidden: true });
  const screen = deckScreen, token = routeToken, profile = state.profile?.id;
  const here = () => nav.isConnected && screen === deckScreen && token === routeToken && profile === state.profile?.id;
  let sequence = 0;
  const refresh = async () => {
    const request = ++sequence;
    try {
      const answer = await api("/api/decks");
      if (!here() || request !== sequence) return;
      const filters = libraryFilters(new URLSearchParams((state.libraryHash || "").split("?")[1] || ""));
      const visible = (answer.decks || []).filter((deck) => !deck.error);
      let ordered = libRowOrder(libVisibleDecks({ decks: visible }, filters), filters.sort);
      if (!ordered.some((deck) => deck.id === data.summary.id)) ordered = libRowOrder(visible, filters.sort);
      const at = ordered.findIndex((deck) => deck.id === data.summary.id);
      clear(nav);
      if (at < 0) { nav.hidden = true; return; }
      screen.neighbourLinks = [];
      const neighbour = (offset, words, arrow) => {
        const deck = ordered[at + offset];
        const icon = el("span", { "aria-hidden": "true", text: arrow });
        if (!deck) return el("button", { type: "button", class: "btn btn-art", disabled: true,
          "aria-label": `No ${words.toLowerCase()} deck` }, icon);
        const link = el("a", { class: "btn btn-art", href: deckNeighbourHref(deck, screen),
          "aria-label": `${words} deck: ${deck.title}`, title: `${words}: ${deck.title}`,
          onclick: (event) => {
            if (event?.metaKey || event?.ctrlKey || event?.shiftKey || event?.altKey || !here()) return;
            const params = new URLSearchParams((state.libraryHash || "").split("?")[1] || "");
            params.set("deck", deck.id);
            state.libraryHash = `#/library?${params}`;
          } }, icon);
        screen.neighbourLinks.push([deck, link]);
        return link;
      };
      add(nav, [neighbour(-1, "Previous", "‹"), neighbour(1, "Next", "›"),
        el("span", { class: "deck-neighbour-count", role: "status", "aria-label": `Deck ${at + 1} of ${ordered.length}`,
          text: `${at + 1} of ${ordered.length}` })]);
      nav.hidden = false;
    } catch (error) {
      if (!here() || request !== sequence) return;
      clear(nav).append(el("span", { class: "sub", role: "status", text: "Previous and next decks couldn't be loaded." }),
        el("button", { type: "button", class: "btn", text: "Try again", onclick: () => { if (here()) refresh(); } }));
      nav.hidden = false;
    }
  };
  refresh();
  return nav;
}

/** Keep the current tab/filter. A legacy archive belongs only to the deck it was opened on. */
function deckNeighbourHref(deck, screen) {
  const {tab, filter, part} = screen.view;
  return versionHref({summary: deck}, "target", {tab, filter, part: part === "legacy" ? null : part});
}

function syncDeckNeighbours(screen) {
  for (const [deck, link] of screen.neighbourLinks || []) link.setAttribute("href", deckNeighbourHref(deck, screen));
}
