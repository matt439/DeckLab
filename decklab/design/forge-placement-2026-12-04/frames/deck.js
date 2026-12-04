"use strict";

const params = new URLSearchParams(location.search);
const variant = params.get("variant") || "a";
const entry = document.querySelector("[data-destination=gauntlet]");
const analysis = document.getElementById("deck-panel-analysis");
const cards = document.getElementById("deck-panel-cards");
const gauntlet = document.getElementById("sec-gauntlet");
const tabs = Array.from(document.querySelectorAll(".deck-tabs [role=tab]"));
const tests = gauntlet.closest("details");
entry.href = "#gauntlet";
if (variant === "b") {
  entry.className = "btn forge-compact";
  entry.textContent = "Forge gauntlet";
  entry.removeAttribute("aria-describedby");
  document.querySelector(".deck-head-actions .menu-wrap").before(entry);
} else if (variant === "c") {
  analysis.prepend(entry);
}

function requestedView() {
  const view = location.hash.slice(1) || params.get("view");
  return ["cards", "analysis", "gauntlet"].includes(view) ? view : "cards";
}

function renderView() {
  const view = requestedView();
  const onCards = view === "cards";
  cards.hidden = !onCards;
  analysis.hidden = onCards;
  document.body.dataset.view = view;
  for (const tab of tabs) {
    const selected = tab.dataset.tab === (onCards ? "cards" : "analysis");
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
  }
  tests.open = view === "gauntlet";
  if (tests.open) {
    gauntlet.focus({preventScroll: true});
    gauntlet.scrollIntoView({block: "start", behavior: "instant"});
  } else {
    window.scrollTo({top: 0, behavior: "instant"});
  }
}

function go(view) {
  if (location.hash === "#" + view) renderView();
  else location.hash = view;
}

for (const tab of tabs) {
  tab.addEventListener("click", () => go(tab.dataset.tab));
  tab.addEventListener("keydown", event => {
    const index = tabs.indexOf(tab);
    const other = {Home: 0, End: 1, ArrowLeft: 1 - index, ArrowRight: 1 - index}[event.key];
    if (other === undefined) return;
    event.preventDefault();
    tabs[other].focus();
    go(tabs[other].dataset.tab);
  });
}
entry.addEventListener("click", event => {
  if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
  event.preventDefault();
  go("gauntlet");
});
const choices = Array.from(gauntlet.querySelectorAll(".mu-run-choice button"));
for (const choice of choices) {
  choice.addEventListener("click", () => {
    for (const other of choices) other.setAttribute("aria-pressed", String(other === choice));
    const games = Number(choice.textContent);
    gauntlet.querySelector(".gt-time strong").textContent =
      `2 opponents · ${games * 2} new games · about ${games / 10}–${games / 5} minutes`;
  });
}

const topbar = document.getElementById("topbar");
const title = document.querySelector(".deck-head h1");
window.addEventListener("scroll", () => {
  topbar.classList.toggle("show-title", title.getBoundingClientRect().bottom < topbar.offsetHeight);
}, {passive: true});
window.addEventListener("hashchange", renderView);
renderView();
document.fonts.ready.then(() => {
  if (requestedView() === "gauntlet") gauntlet.scrollIntoView({block: "start", behavior: "instant"});
});
