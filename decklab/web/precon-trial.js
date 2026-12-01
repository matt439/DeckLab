/* Controls on a precon trial saved by an earlier Deck Lab release. */
"use strict";

function ptrDeckNotice(data) {
  const s = data.summary;
  const editable = canEditDeck(s) && !s.read_only;
  const ctx = {token: routeToken, profile: state.profile?.id, sending: false};
  const keep = editable ? el("button", { type: "button", class: "btn", text: "Keep as a deck idea",
    onclick: () => ptrKeep(data, keep, ctx) }) : null;
  return el("section", { class: "deck-section", "aria-labelledby": "h-overview-trial" },
    el("div", { class: "deck-section-head" }, el("h2", { id: "h-overview-trial", text: "Saved precon trial" })),
    el("p", {}, "This earlier trial is excluded from shopping and packing. Open ",
      el("a", { href: deckHref(s.id, "target") + "&tab=analysis&part=gauntlet", text: "Analysis" }),
      " for its deck tests and saved results."),
    editable ? el("div", { class: "actions" }, keep,
      canRetireDeck(data) ? el("button", { type: "button", class: "btn", text: "Retire deck",
        onclick: () => openRetireDeck(data) }) : null) : null);
}

async function ptrKeep(data, button, ctx) {
  const s = data.summary;
  const here = () => {
    const {path, params} = parseHash();
    return ctx.token === routeToken && ctx.profile === state.profile?.id && button.isConnected
      && path === "deck" && params.get("id") === s.id;
  };
  if (ctx.sending || !here()) return;
  const sha = data.considering?.sha256;
  if (!/^[0-9a-f]{64}$/.test(sha || "")) { toast("Reload the deck and try again."); return; }
  const choice = await ask(`Keep ${s.title} as a deck idea?`,
    ["You can select this list for shopping or packing. Its cards, saved history and test results stay with this deck."],
    [{ value: "keep", text: "Keep as a deck idea", kind: "primary" }, { value: "cancel", text: "Cancel" }]);
  if (choice !== "keep" || ctx.sending || !here()) return;
  ctx.sending = true;
  busy(button, "Keeping…");
  try {
    await apiWrite("/api/precons/trial/keep", { id: s.id, expected_sha: sha });
    invalidateLibrary();
    if (!here()) return;
    toast(`${s.title} is kept as a deck idea.`);
    route();
  } catch (error) {
    invalidateLibrary();
    if (here()) toast(error.status === 409 ? `${error.message} Reload the deck and try again.` : error.message || String(error));
  } finally {
    ctx.sending = false;
    if (button.isConnected) unbusy(button);
  }
}
