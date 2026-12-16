/* Deck Lab's page: the app shell (decklab/UI-REVIEW.md 2.2, WP4). The top bar's navigation and avatar menu,
the phone's top bar and bottom tab bar with its More sheet, the shopping badge, and the "This is my device"
choice. core.js's routes table (ROUTES) says what each page is called, where it sits and who sees it.

  From 1000 px (the lab, and a phone on its side): a sticky 56 px top bar: the logo, round nav pills
  Decks · Collection · Scan (own-space participants) · Shopping (a count of deliveries waiting) ·
  More ▾ (the rest), the page's section marked with aria-current on --accent-soft; a slot for the run activity (#shell-status: Forge's
  turning ring while a run plays), the global search (#global-search, global-search.js: E11-S31), then the avatar.
  Under 1000 px (casual: the phone, and the iPad in portrait; design/visual-design.md section 6 decision 5):
  a 56 px header (the way back, or the logo; the page's title once its heading has scrolled away; the run
  activity; the avatar) and a tab bar fixed to the bottom with the same destinations above the safe-area inset,
  under every page's own bar. More opens a sheet with the rest.
  The avatar menu: Theme (Auto, Light, Dark), Switch person and "This is my device" (on the home network
  only: over the tunnel the login is the person), Administration for an admin, and Log out.

"This is my device" is a localStorage flag holding the profile's id: that profile is chosen without the
"Who are you?" screen when Deck Lab opens, and isn't forgotten after AWAY_MINUTES in the background
(app.js). The shared iPad leaves it off.

Loaded after core.js and before app.js, which calls setUpShell() at start, drawShell() when a profile is
chosen, syncShell() on every route and hideShell() on the "Who are you?" screen. Nothing here runs at load.
*/
"use strict";

// 24 px line icons (stroked, no fill) for navigation and shared actions.
const ICONS = {
  decks: "M8 3h10a2 2 0 0 1 2 2v13M6 6h9a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z",
  collection: "M5.25 4h3.5A1.25 1.25 0 0 1 10 5.25v3.5A1.25 1.25 0 0 1 8.75 10h-3.5A1.25 1.25 0 0 1 4 8.75v-3.5A1.25 1.25 0 0 1 5.25 4zm10 0h3.5A1.25 1.25 0 0 1 20 5.25v3.5A1.25 1.25 0 0 1 18.75 10h-3.5A1.25 1.25 0 0 1 14 8.75v-3.5A1.25 1.25 0 0 1 15.25 4zm-10 10h3.5A1.25 1.25 0 0 1 10 15.25v3.5A1.25 1.25 0 0 1 8.75 20h-3.5A1.25 1.25 0 0 1 4 18.75v-3.5A1.25 1.25 0 0 1 5.25 14zm10 0h3.5A1.25 1.25 0 0 1 20 15.25v3.5A1.25 1.25 0 0 1 18.75 20h-3.5A1.25 1.25 0 0 1 14 18.75v-3.5A1.25 1.25 0 0 1 15.25 14z",
  scan: "M4 8V6a2 2 0 0 1 2-2h2m8 0h2a2 2 0 0 1 2 2v2m0 8v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2M4 12h16",
  shopping: "M5 8h14l-1.2 11.1a2 2 0 0 1-2 1.9H8.2a2 2 0 0 1-2-1.9zM9 8V7a3 3 0 0 1 6 0v1",
  pod: "M9 7h6a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2zm1-4h4m-4 18h4M3 10v4m18-4v4",
  tokens: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
  sleeves: "M7 3h10a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM6 7h12",
  plan: "M9 6h11M9 12h11M9 18h11M4 5.5l1 1 1.8-2M4 11.5l1 1 1.8-2M4 17.5l1 1 1.8-2",
  wishlist: "M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z",
  activity: "M3 12h4l3-7 4 14 3-7h4",
  visibility: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4",
  help: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zM9.1 9a3 3 0 0 1 5.8 1c0 2-3 2.5-3 4m.1 3h.01",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
};
const TASK_ROUTES = new Set(["edit", "new", "assembly", "receipt"]);
const MY_DEVICE = "myDevice";           // local storage: the id of the profile whose device this is
const DELIVERIES_MS = 60000;            // how long a count of deliveries waiting is good for
let shellDeliveries = { at: 0, count: 0, request: null };
let titleFrame = 0;

/** A route's icon (ICONS), drawn in currentColor. */
function shellIcon(name) {
  const attrs = { class: `icon icon-${name}`, viewBox: "0 0 24 24", width: 24, height: 24, "aria-hidden": "true",
    focusable: "false" };
  if (name === "more" || !ICONS[name]) {
    return svgEl("svg", attrs,
      ...[5, 12, 19].map((cx) => svgEl("circle", { cx, cy: 12, r: 1.75, fill: "currentColor", stroke: "none" })));
  }
  return svgEl("svg", attrs, svgEl("path", { d: ICONS[name] }));
}

function byId(id) { return document.getElementById(id); }

/** The profile whose device this is ("This is my device"), or null. */
function myDeviceId() { return local.get(MY_DEVICE); }

/** Keeps --shell-bottom (the page's padding and what focus stops above, base.css) at the tab bar's height when
 * large text wraps a label and the bar grows past its usual 56 px (E11-S55); back to the stylesheet's value
 * otherwise, and while the bar is away (the on-screen keyboard, the lab). Watched once per bar. */
function watchTabbarHeight(bar) {
  if (bar.dataset.watched || typeof ResizeObserver !== "function") return;
  bar.dataset.watched = "1";
  new ResizeObserver(() => {
    const body = document.body;
    body.style.removeProperty("--shell-bottom");
    const usual = parseFloat(getComputedStyle(bar).minHeight) || 0;
    const height = bar.getBoundingClientRect().height;
    if (height > usual + 1) body.style.setProperty("--shell-bottom", `${Math.ceil(height)}px`);
  }).observe(bar);
}

/** Keeps --page-bar-h at the height of the page's own action bar (Build decks', Receive delivery's), which grows
 * past its usual --bar-h with a status line, warnings or wrapping buttons, so a focused control stops above the
 * whole bar, not just its first 72 px (base.css's --focus-clear-bottom; E11-S55, WCAG 2.4.11). Cleared while the
 * page has no bar. Watches #main once, for bars that come and go with the pages. */
function watchPageBar() {
  const main = byId("main");
  if (!main || main.dataset.barWatched || typeof ResizeObserver !== "function" || typeof MutationObserver !== "function") return;
  main.dataset.barWatched = "1";
  let watched = null;
  const sync = () => {
    const height = watched && watched.isConnected ? Math.ceil(watched.getBoundingClientRect().height) : 0;
    if (height > 0) document.body.style.setProperty("--page-bar-h", `${height}px`);
    else document.body.style.removeProperty("--page-bar-h");
  };
  const sizer = new ResizeObserver(sync);
  new MutationObserver(() => {
    const bar = main.querySelector(".action-bar");
    if (bar === watched) return;
    if (watched) sizer.unobserve(watched);
    watched = bar;
    if (bar) sizer.observe(bar);
    sync();
  }).observe(main, { childList: true, subtree: true });
}

/** True when this device is the profile's own: it skips "Who are you?" and isn't forgotten while away. */
function isMyDevice(profile = state.profile) {
  return Boolean(profile) && !state.remote && myDeviceId() === profile.id;
}

/** Turn "This is my device" on or off for the profile chosen. */
/** The avatar menu offers Keyboard shortcuts only where a mouse or trackpad is attached (any fine pointer, so an
 * iPad with a trackpad keyboard keeps it): a phone or touch-only tablet has no keyboard to use them with. Follows a
 * pointer plugged in or taken away. ? still opens help wherever a real keyboard sends it. */
function offerShortcutsWithPointer(entry) {
  if (typeof window.matchMedia !== "function") return;
  const fine = window.matchMedia("(any-pointer: fine)");
  const show = () => { entry.hidden = !fine.matches; };
  show();
  if (typeof fine.addEventListener === "function") fine.addEventListener("change", show);
}

function toggleMyDevice() {
  const profile = state.profile;
  if (!profile || state.remote) return;
  const on = !isMyDevice(profile);
  const saved = on ? local.set(MY_DEVICE, profile.id) : local.remove(MY_DEVICE);
  if (!saved) toast("This browser won't keep settings, so Deck Lab can't remember this device.");
  else toast(on ? `Deck Lab opens as ${profile.name} on this device, without asking who you are.`
    : "Deck Lab asks who you are again when it opens on this device.");
  syncAccountMenu();
}

// ------------------------------------------------------------------ set up

/** Wire the shell's fixed parts in index.html once, at start. */
function setUpShell() {
  setUpKeyboardHelp();
  watchPageBar();
  const header = byId("topbar");
  if (header && typeof ResizeObserver === "function") {
    // A short landscape header scrolls away and may wrap. Its menus still need room below the whole header.
    new ResizeObserver(() => header.style.setProperty("--shell-menu-top",
      `${Math.ceil(header.getBoundingClientRect().height)}px`)).observe(header);
  }
  if (typeof setUpGlobalSearch === "function") setUpGlobalSearch();
  const avatar = byId("avatar-button"), menu = byId("avatar-menu");
  if (avatar && menu) wireMenu(avatar, menu);
  for (const button of document.querySelectorAll("[data-theme-choice]")) {
    button.addEventListener("click", () => changeTheme(button.dataset.themeChoice));
  }
  const device = byId("my-device");
  if (device) device.addEventListener("click", toggleMyDevice);
  const shortcuts = byId("menu-shortcuts");
  if (shortcuts) {
    shortcuts.addEventListener("click", () => showKeyboardHelp(byId("avatar-button")));
    offerShortcutsWithPointer(shortcuts);
  }
  const reload = byId("menu-reload");
  if (reload) reload.addEventListener("click", reloadDeckLab);
  const logout = byId("menu-logout");
  if (logout) logout.addEventListener("click", logOut);
  const sheet = byId("more-sheet");
  if (sheet) {
    sheet.addEventListener("click", (event) => {
      // A tap on the backdrop (the dialog itself, outside its inner box) or on a link closes it; a link's page
      // takes over the sheet's history entry (core.js sheetLinkClick).
      if (event.target === sheet) { sheet.close(); return; }
      sheetLinkClick(event, moreEntry, () => sheet.close());
      if (event.target.closest && event.target.closest("a") && sheet.open) sheet.close();
    });
    sheet.addEventListener("close", () => { releaseSheetEntry(moreEntry); moreEntry = null; });
    const close = sheet.querySelector(".sheet-close");
    if (close) close.addEventListener("click", () => sheet.close());
  }
  window.addEventListener("scroll", () => {
    if (titleFrame) return;
    titleFrame = requestAnimationFrame(() => { titleFrame = 0; syncShellTitle(); });
  }, { passive: true });
}

// ------------------------------------------------------------------- draw

/** Both More menus list the secondary destinations the current viewer can open. */
function moreRouteGroups(routes, menu = false) {
  const linkOf = (route) => el("a", { href: `#/${route.path}`, "data-route": route.path, role: menu ? "menuitem" : null,
    onclick: menu ? closeMenus : null }, shellIcon(route.icon), el("span", { text: route.label }));
  const tasks = new Set(routes.map((route) => route.task).filter(Boolean));
  if (tasks.size <= 1) {
    const items = routes.map((route) => (menu ? linkOf(route) : el("li", {}, linkOf(route))));
    return menu ? items : [el("ul", {}, items)];
  }
  const groups = new Map();
  for (const route of routes) {
    const key = route.task || "";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(menu ? linkOf(route) : el("li", {}, linkOf(route)));
  }
  return Array.from(groups, ([task, links]) => menu
    ? el("div", { role: "group", "aria-label": task }, task ? el("div", { class: "more-group-label", "aria-hidden": "true", text: task }) : null, links)
    : el("section", {}, task ? el("h3", { class: "more-group-label", text: task }) : null, el("ul", {}, links)));
}

/** Draw the navigation for the profile chosen (who sees which page), then mark the page on screen. */
function drawShell() {
  const profile = state.profile;
  if (!profile) return hideShell();
  document.body.classList.add("has-shell");
  const main = navRoutes("main"), more = navRoutes("more");

  const nav = byId("main-nav");
  if (nav) {
    nav.hidden = false;
    const moreMenu = el("div", { class: "menu nav-more-menu", id: "nav-more-menu", role: "menu", hidden: true },
      moreRouteGroups(more, true));
    const moreButton = el("button", { type: "button", class: "nav-item nav-more", "aria-haspopup": "menu",
      "aria-expanded": "false", "aria-controls": "nav-more-menu", "aria-label": "More destinations", "data-route-group": "more" },
      "More", el("span", { class: "menu-caret", "aria-hidden": "true" }));
    clear(nav).append(el("ul", { class: "nav-items" },
      main.map((r) => el("li", {}, navLink(r, "nav-item"))),
      more.length ? el("li", { class: "menu-wrap" }, wireMenu(moreButton, moreMenu), moreMenu) : null));
  }

  const sheetRoutes = [...more];
  const bar = byId("tabbar");
  if (bar) {
    add(clear(bar), [main.map((r) => navLink(r, "tab", true)),
      sheetRoutes.length ? el("button", { type: "button", class: "tab tab-more", "data-route-group": "sheet",
        "aria-haspopup": "dialog", "aria-controls": "more-sheet", "aria-label": "More destinations", onclick: openMoreSheet },
        shellIcon("more"), el("span", { class: "tab-label", text: "More" })) : null]);
    bar.hidden = false;
    watchTabbarHeight(bar);
  }
  const list = byId("more-list");
  if (list) clear(list).append(...moreRouteGroups(sheetRoutes), runActivityButton());
  syncAccountMenu();
  if (typeof drawGlobalSearch === "function") drawGlobalSearch();
  syncShell();
  loadDeliveries();
}

/** A nav link to a route: the Shopping link carries the deliveries badge. The badge is a picture of the count
 * (aria-hidden); the words are in the link's name (showDeliveries), as screen readers skip a span's label. */
function navLink(route, cls, icon = false) {
  const link = el("a", { class: cls, href: `#/${route.path}`, "data-route": route.path },
    icon ? shellIcon(route.icon) : null,
    el("span", { class: icon ? "tab-label" : null, text: route.label }),
    route.path === "shopping" && seesHomeInventory(state.may) ? el("span", { class: "nav-badge", "data-deliveries": "", "aria-hidden": "true", hidden: true }) : null);
  // Closing the camera leaves Scan selected. Tapping that tab again has no hashchange.
  if (route.path === "audit") link.addEventListener("click", event => {
    if (event.defaultPrevented || event.button > 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
        || location.hash !== link.getAttribute("href")) return;
    const open = document.querySelector("#main [data-open-scanner]");
    if (open) { event.preventDefault(); open.click(); }
  });
  return link;
}

/** The "Who are you?" screen: no navigation, no avatar. */
function hideShell() {
  if (typeof closeGlobalSearch === "function") closeGlobalSearch(true);
  document.body.classList.remove("has-shell");
  document.body.removeAttribute("data-task-route");
  for (const id of ["main-nav", "tabbar", "topbar-actions", "topbar-back", "global-search"]) {
    const node = byId(id);
    if (node) node.hidden = true;
  }
  const sheet = byId("more-sheet");
  if (sheet && sheet.open) sheet.close();
  state.crumb = null;
  closeMenus();
  if (typeof stopRunsPill === "function") stopRunsPill();
}

/** The avatar and its menu for the profile chosen. */
function syncAccountMenu() {
  const profile = state.profile;
  if (!profile) return;
  const index = Math.max(0, state.profiles.findIndex((p) => p.id === profile.id));
  const initial = byId("avatar-initial");
  if (initial) {
    initial.textContent = profile.name.slice(0, 1).toUpperCase();
    initial.setAttribute("class", `avatar avatar-${index % 4}`);
  }
  const button = byId("avatar-button");
  if (button) button.setAttribute("aria-label", `${profile.name}, account menu`);
  const name = byId("menu-name");
  if (name) name.textContent = profile.name;
  const logout = byId("menu-logout");
  if (logout) logout.textContent = state.remote ? "Log out of Cloudflare Access" : "Log out";
  const device = byId("my-device");
  if (device) {
    device.hidden = state.remote;
    device.setAttribute("aria-pressed", String(isMyDevice(profile)));
  }
  const admin = isAdminProfile();
  const visibility = byId("menu-visibility");
  if (visibility) visibility.hidden = !routeVisible(routeFor("visibility"));
  for (const id of ["menu-settings", "admin-sep"]) {
    const node = byId(id);
    if (node) node.hidden = !admin;
  }
  syncThemeChoice(state.forcedTheme || themeChoice);
}

/** Mark the theme chosen in the avatar menu's Auto / Light / Dark. */
function syncThemeChoice(theme) {
  for (const button of document.querySelectorAll("[data-theme-choice]")) {
    button.setAttribute("aria-pressed", String(button.dataset.themeChoice === theme));
  }
}

/** Mark the page on screen in the navigation (its section: a deck page is under Decks), its way back and its
 * title on the phone. Called by route() before the page draws. */
function syncShell(path = parseHash().path) {
  registerShellKeyboardHelp();
  if (typeof syncGlobalSearch === "function") syncGlobalSearch();
  refreshKeyboardHints();
  if (TASK_ROUTES.has(path)) document.body.setAttribute("data-task-route", "1");
  else document.body.removeAttribute("data-task-route");
  const section = routeSection(path);
  for (const link of document.querySelectorAll("[data-route]")) {
    if (link.dataset.route === section.path) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  for (const group of document.querySelectorAll("[data-route-group]")) {
    group.classList.toggle("is-current", section.nav === "more");
  }
  syncShellBack();
  syncShellTitle();
  if (typeof syncRunsPill === "function") syncRunsPill();      // runs-pill.js: the run activity
}

/** The phone's way back: the page's crumb() if it drew one, else its route's parent; the logo on a top page. */
function syncShellBack() {
  const back = byId("topbar-back");
  if (!back) return;
  const route = routeFor(parseHash().path);
  let target = state.crumb;
  if (!target && route.parent) {
    const parent = routeFor(route.parent);
    target = parent.path === "library" ? { href: state.libraryHash || "#/library", label: parent.label }
      : parent.path === "deck" ? null : { href: `#/${parent.path}`, label: parent.label };
  }
  back.hidden = !target || !state.profile;
  if (!target) return;
  back.setAttribute("href", target.href);
  back.setAttribute("aria-label", `Back to ${target.label}`);
  const label = byId("topbar-back-label");
  if (label) label.textContent = target.label;
}

/** On the phone, the page's title shows in the top bar once its heading has scrolled up under it. */
function syncShellTitle() {
  const bar = byId("topbar");
  if (!bar) return;
  const heading = document.querySelector("#main h1");
  const edge = bar.getBoundingClientRect().bottom;
  bar.classList.toggle("show-title", Boolean(heading) && heading.getBoundingClientRect().bottom < edge);
}

// The More sheet's history entry while it's open (core.js pushSheetEntry): a phone's Back closes it.
let moreEntry = null;

function openMoreSheet() {
  const sheet = byId("more-sheet");
  if (!sheet || sheet.open) return;
  syncShell();
  if (typeof sheet.showModal === "function") sheet.showModal();
  moreEntry = pushSheetEntry(() => sheet.close());
}

// ----------------------------------------------------------- deliveries

/** The count of deliveries waiting (orders with a part still on the way), on the Shopping link: read from
 * /api/status's pending_deliveries (without fetching the full Shopping payload), only for a visitor who may
 * see home's orders; the Shopping page also updates it directly from its own answer (noteDeliveries). */
async function loadDeliveries(force = false) {
  if (!state.profile || !seesHomeInventory(state.may)) return showDeliveries(0);
  if (!force && Number.isInteger(state.status?.pending_deliveries)) return noteDeliveryCount(state.status.pending_deliveries);
  if (shellDeliveries.request) return shellDeliveries.request;
  if (!force && Date.now() - shellDeliveries.at < DELIVERIES_MS) return showDeliveries(shellDeliveries.count);
  shellDeliveries.request = (async () => {
    try {
      const status = await api("/api/status");
      if (Number.isInteger(status?.pending_deliveries)) noteDeliveryCount(status.pending_deliveries);
      else shellDeliveries.request = null;
    } catch (e) {
      shellDeliveries.request = null;         // the Shopping page says what's wrong; the badge just stays
    }
    showDeliveries(shellDeliveries.count);
  })();
  return shellDeliveries.request;
}

function noteDeliveryCount(count) {
  const n = Number.isInteger(count) && count > 0 ? count : 0;
  shellDeliveries = { at: Date.now(), count: n, request: null };
  showDeliveries(n);
}

/** Count the deliveries waiting in a /api/shopping answer (the Shopping page passes its own, so the badge is
 * as new as the page) and show them. */
function noteDeliveries(data) {
  const count = ((data && data.orders) || []).filter((o) => (o.components || []).some((c) => c.status === "pending")).length;
  noteDeliveryCount(count);
}

function showDeliveries(count) {
  for (const badge of document.querySelectorAll("[data-deliveries]")) {
    badge.hidden = !count;
    badge.textContent = count ? String(count) : "";
    // The link's name starts with its visible word ("Shopping, 2 deliveries waiting"), so voice control finds it.
    const link = badge.closest("a");
    if (!link) continue;
    if (count) link.setAttribute("aria-label", `${routeFor("shopping").label}, ${plural(count, "delivery", "deliveries")} waiting`);
    else link.removeAttribute("aria-label");
  }
}
