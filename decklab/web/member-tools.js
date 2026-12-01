/* A member’s own collection download. */
"use strict";

function memberOwnSpace() {
  const who = state.profile, space = ownSpace();
  return Boolean(who && space !== HOME_SPACE && who.id === space && seesInventory(space));
}

async function downloadMemberSpace(cv) {
  if (!memberOwnSpace() || cv.space !== ownSpace() || !colActive(cv) || cv.personalBusy) return;
  const profile = state.profile, hash = location.hash;
  const current = () => state.profile === profile && location.hash === hash && colActive(cv)
    && memberOwnSpace() && cv.space === ownSpace();
  cv.personalBusy = true;
  clear(cv.message).append(el("p", {text: "Preparing your personal copy…"}));
  try {
    const data = await api(colPath("/api/space/download", cv.space), {binary: true, headers: {Accept: "application/zip"}});
    if (!current()) return;
    const url = URL.createObjectURL(data);
    const link = el("a", {href: url, download: `decklab-${cv.space}-personal.zip`});
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    clear(cv.message).append(el("p", {text: "Your personal copy was downloaded. It is not a departure export."}));
  } catch(error) {
    if (current()) clear(cv.message).append(loadFailed("Your personal copy", error));
  } finally {
    cv.personalBusy = false;
  }
}
