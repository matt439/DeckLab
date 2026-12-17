/* Card symbols ({G}, {2/W}, {T}, ...) rendered as Scryfall SVGs served and cached by
   Deck Lab Simulator's /sym/<code>.svg route (decklab/companion/server.py).

   Every image keeps accessible alt text ("{T}" reads "tap"). When a symbol image cannot
   load offline before being cached, it falls back to companion.js's pip() badge.

   Loaded after companion.js (which provides el, pip, and symbolWords); nothing runs at load. */
"use strict";

// Accessible names for non-mana, non-numeric symbols (companion.js symbolWords handles colors and numbers).
const SYMBOL_WORDS = {
  T: "tap", Q: "untap", E: "energy", P: "Phyrexian", S: "snow", X: "X", Y: "Y", Z: "Z", A: "acorn",
  TK: "ticket", PW: "planeswalker", CHAOS: "chaos", HALF: "half a generic mana", INFINITY: "infinite generic mana",
};
// Codes whose file name differs from the symbol's characters.
const SYMBOL_FILES = { "½": "HALF", "∞": "INFINITY" };

/** Return Scryfall's SVG code for a symbol without braces ("W/U" -> "WU", "2/W" -> "2W", "T" -> "T"), or null. */
function symbolCode(symbol) {
  const raw = String(symbol || "").trim().toUpperCase();
  const code = SYMBOL_FILES[raw] || raw.replace(/\//g, "");
  return /^[A-Z0-9]{1,12}$/.test(code) ? code : null;
}

/** Return screen-reader words for a symbol: "tap", "green", "2 generic", etc. */
function symbolAlt(symbol) {
  const code = symbolCode(symbol);
  return (code && SYMBOL_WORDS[code]) || symbolWords(String(symbol));
}

/** Build one symbol <img> with an automatic CSS pip fallback if offline/uncached. */
function symbolImg(symbol, { small = false, alt = null } = {}) {
  const code = symbolCode(symbol);
  if (!code) return pip(symbol, small);
  const words = alt == null ? symbolAlt(symbol) : alt;
  const img = el("img", { class: "sym" + (small ? " sym-small" : ""), src: `/sym/${code}.svg`, alt: words,
    "aria-hidden": words ? null : "true", decoding: "async", draggable: "false",
    onerror: () => {
      const stand = pip(symbol, small);
      if (words) { stand.removeAttribute("aria-hidden"); stand.setAttribute("role", "img"); stand.setAttribute("aria-label", words); }
      img.replaceWith(stand);
    } });
  return img;
}

/** Split text with {…} tokens into text strings and symbol <img> elements. */
function renderSymbols(text, opts = {}) {
  const parts = [];
  const source = String(text == null ? "" : text);
  let last = 0;
  for (const match of source.matchAll(/\{([^{}]{1,12})\}/g)) {
    if (!symbolCode(match[1])) continue;
    parts.push(source.slice(last, match.index), symbolImg(match[1], opts));
    last = match.index + match[0].length;
  }
  parts.push(source.slice(last));
  return parts.filter((p) => p !== "");
}
