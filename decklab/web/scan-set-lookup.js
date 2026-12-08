"use strict";

/** Browse paper sets or identify a set from one photo. Choices belong to this panel only. */
function scanSetLookupControl({space, mode = "collection", current = () => true, photo, corners, label = "Identify set"}) {
  const profile = state.profile?.id, route = routeToken, hash = location.hash;
  const panel = el("details", {class: "col-scan-more-actions scan-set-lookup"}, el("summary", {text: label}));
  const content = el("div", {});
  panel.append(content);
  let request, observer, dialog, visibility;
  const here = () => panel.open && panel.isConnected && profile && state.profile?.id === profile &&
    route === routeToken && hash === location.hash && current();

  function close() {
    request?.abort();
    request = null;
    observer?.disconnect(); observer = null;
    dialog?.removeEventListener("close", close); dialog = null;
    document.removeEventListener("visibilitychange", visibility);
    window.removeEventListener("hashchange", close);
    window.removeEventListener("pagehide", close);
    clear(content);
    panel.open = false;
  }

  function open() {
    if (!panel.open || !here()) { close(); return; }
    if (content.children.length) return;
    dialog = panel.closest("dialog");
    dialog?.addEventListener("close", close);
    window.addEventListener("hashchange", close);
    window.addEventListener("pagehide", close);
    if (typeof MutationObserver === "function") {
      observer = new MutationObserver(() => { if (!panel.isConnected || (!document.hidden && !here())) close(); });
      observer.observe(document.body, {childList: true, subtree: true});
    }

    let catalogue = [], limit = 12;
    const status = el("p", {class: "sub", role: "status"});
    const selected = el("p", {role: "status"});
    const evidence = el("div", {});
    const results = el("div", {});
    const search = el("input", {type: "search", autocomplete: "off", oninput: () => {
      limit = 12; drawCatalogue();
    }});
    const retry = el("button", {class: "btn", type: "button", text: "Retry set catalogue",
      onclick: () => read()});
    const retryPhoto = el("button", {class: "btn", type: "button", text: "Retry photo lookup",
      onclick: () => read(photo, corners)});
    const camera = el("input", {type: "file", accept: "image/*", capture: "environment", onchange: () => {
      const file = camera.files?.[0];
      camera.value = "";
      if (file && here()) read(() => colScanShrink(file));
    }});
    retry.hidden = retryPhoto.hidden = true;
    let interrupted = false;
    visibility = () => {
      if (document.hidden) {
        if (request) {
          request.abort();
          request = null;
          interrupted = true;
        }
      } else if (!here()) close();
      else if (interrupted) {
        interrupted = false;
        status.textContent = "Set lookup interrupted. Take a new photo or retry the catalogue.";
        retry.hidden = false;
      }
    };
    document.addEventListener("visibilitychange", visibility);
    const photoLabel = photo ? "Try another photo" : "Photograph a card to identify its set";
    content.append(el("label", {class: "field col-file-field"}, el("span", {text: photoLabel}), camera),
      status, retryPhoto, retry, evidence, selected,
      el("label", {class: "field"}, el("span", {text: "Search all paper sets by name or code"}), search), results);

    function choice(item, reasons = [], catalogueOnly = false) {
      const label = [`${item.name} (${item.code.toUpperCase()})`];
      if (item.release_status === "announced") {
        label.push("Announced");
        if (/^\d{4}-\d{2}-\d{2}$/.test(item.released_at)) label.push(item.released_at);
      }
      if (item.catalogue_source === "local_index") label.push("Local card index");
      const name = label.join(" · ");
      const words = catalogueOnly
        ? {code: "Catalogue code matches — check the card", symbol: "Resembles the catalogue icon — check the card"}
        : {code: "Printed set code", symbol: "Expansion symbol", unmarked: "No expansion symbol"};
      return el("li", {}, el("button", {class: "btn", type: "button", text: name, "data-set-code": item.code,
        onclick: () => { if (here()) selected.textContent = `Selected ${name}.`; }}),
      ...reasons.filter(reason => Object.hasOwn(words, reason)).map(reason =>
        el("span", {class: "sub", "data-reason": catalogueOnly ? "catalogue-" + reason : reason, text: " · " + words[reason]})));
    }

    function drawCatalogue() {
      clear(results);
      if (!catalogue.length) return;
      const query = search.value.trim().toLowerCase();
      const matches = catalogue.filter(row => row.name.toLowerCase().includes(query) || row.code.includes(query));
      results.append(el("p", {class: "sub", role: "status", text: matches.length
        ? `Showing ${Math.min(limit, matches.length)} of ${matches.length} sets.` : "No matching sets."}),
      el("ul", {}, ...matches.slice(0, limit).map(row => choice(row))));
      if (matches.length > limit) results.append(el("button", {type: "button", class: "btn", text: "Show more sets",
        onclick: () => {
          if (!here()) return;
          const last = limit; limit += 12; drawCatalogue();
          results.querySelectorAll("[data-set-code]")[last]?.focus();
        }}));
    }

    function drawEvidence(answer) {
      const cues = answer.cues || {}, words = {present: "visible", absent: "absent", unreadable: "unreadable"};
      const line = [["Printed set code", cues.code], ["Expansion symbol", cues.symbol]].map(([name, cue]) =>
        name + " " + (Object.hasOwn(words, cue) ? words[cue] : words.unreadable));
      evidence.append(el("p", {text: line.join(". ") + "."}));
      const labels = answer.observed?.code?.labels;
      if (Array.isArray(labels)) {
        const codes = [...new Set(labels.filter(label => typeof label === "string" && /^[a-z0-9]+$/i.test(label))
          .map(label => label.toUpperCase()))];
        if (codes.length) evidence.append(el("p", {text: `${codes.length === 1 ? "Code read" : "Codes read"}: ${codes.join(", ")}.`}));
      }
      const byCode = new Map(catalogue.map(item => [item.code, item]));
      const known = hits => Array.isArray(hits) ? hits.filter(hit => byCode.has(hit?.code) && Array.isArray(hit.reasons)) : [];
      const hits = known(answer.suggestions), toCheck = known(answer.catalogue_matches);
      const conflict = rows => {
        const codes = new Set(rows.filter(row => row.reasons.includes("code")).map(row => row.code));
        const symbols = rows.filter(row => row.reasons.includes("symbol"));
        return codes.size && symbols.length && symbols.every(row => !codes.has(row.code));
      };
      if (conflict(hits)) {
        evidence.append(el("p", {text: "The printed set code and expansion symbol point to different sets."}));
      } else if (conflict([...hits, ...toCheck])) {
        evidence.append(el("p", {text: "The code and symbol match different catalogue entries."}));
      }
      function group(rows, catalogueOnly) {
        if (!rows.length) return;
        const heading = catalogueOnly ? "Catalogue matches to check" : "Possible sets from this photo";
        if (catalogueOnly) evidence.append(el("h4", {text: heading}));
        const list = el("ul", {"aria-label": heading});
        let visible = 0;
        const more = el("button", {type: "button", class: "btn",
          text: catalogueOnly ? "Show more catalogue matches" : "Show more possible sets",
          onclick: () => { if (here()) appendPage(true); }});
        function appendPage(moveFocus) {
          const page = rows.slice(visible, visible + 6).map(hit => choice(byCode.get(hit.code), hit.reasons, catalogueOnly));
          list.append(...page); visible += page.length;
          more.hidden = visible >= rows.length;
          if (moveFocus) page[0]?.querySelector("button")?.focus();
        }
        appendPage(false); evidence.append(list, more);
      }
      group(hits, false);
      group(toCheck, true);
    }

    async function read(getPhoto, frameCorners) {
      if (!here()) return;
      request?.abort();
      const active = request = new AbortController();
      const live = () => request === active && !active.signal.aborted && here();
      retry.hidden = retryPhoto.hidden = true; selected.textContent = ""; clear(evidence);
      let mayRetryPhoto = false;
      status.textContent = getPhoto ? "Checking the set code and expansion symbol…" : "Loading the set catalogue…";
      try {
        const jpeg = typeof getPhoto === "function" ? await getPhoto() : getPhoto;
        if (!live()) return;
        const body = {profile, space, mode};
        if (jpeg) {
          body.photo = jpeg;
          mayRetryPhoto = typeof photo === "function" && getPhoto === photo;
          const quad = typeof frameCorners === "function" ? frameCorners() : frameCorners;
          if (quad) body.corners = quad;
        }
        const answer = await apiWrite("/api/collection/scan/sets", body, "POST", {signal: active.signal});
        if (!live()) return;
        if (answer?.ok !== true || answer.space !== space || !Array.isArray(answer.catalogue) ||
            answer.catalogue.some(item => !item || typeof item.code !== "string" || typeof item.name !== "string") ||
            !Array.isArray(answer.suggestions)) throw Error("The server could not confirm this set lookup.");
        catalogue = answer.catalogue; limit = 12;
        if (jpeg) drawEvidence(answer);
        const hint = jpeg && !answer.suggestions.length && !answer.catalogue_matches?.length
          ? "Choose a set from the catalogue if you recognize it."
          : !catalogue.length ? "The paper set catalogue is empty." : "";
        status.textContent = [answer.source === "local_index" ? "Using sets from the local card index." : "", hint]
          .filter(Boolean).join(" ");
        drawCatalogue();
      } catch (error) {
        if (!live()) return;
        if (error.status === 401 || error.status === 403) { catalogue = []; clear(results); mayRetryPhoto = false; }
        status.textContent = error.message || "Could not load the set catalogue.";
        retryPhoto.hidden = !mayRetryPhoto;
        retry.hidden = false;
      } finally {
        if (request === active) request = null;
      }
    }

    // Borrow a copy's current photo via its owner on each open/retry. A one-off photo is consumed once.
    const first = photo, firstCorners = corners;
    if (typeof photo !== "function") photo = corners = null;
    read(first, firstCorners);
  }
  panel.addEventListener("toggle", open);
  return panel;
}
