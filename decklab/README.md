# Deck Lab reference

This reference explains running, configuring and using a self-hosted Deck Lab installation. For a first install follow [SELF-HOSTING.md](../SELF-HOSTING.md); use this page to look up a command, page or setting. Example paths and profiles are placeholders to replace with your own.

## Contents

- [Start it](#start-it)
- [Stop, start and restart](#stop-start-and-restart)
- [The log](#the-log)
- [Open it](#open-it)
- [Collection and physical play](#collection-and-physical-play)
- [People's own collections (spaces)](#peoples-own-collections-spaces)
- [Wishlists](#wishlists)
- [Activity](#activity)
- [Shopping and deliveries](#shopping-and-deliveries)
- [Accessories](#accessories)
- [Tokens](#tokens)
- [Editing and saving decks](#editing-and-saving-decks)
- [Check with another simulator](#check-with-another-simulator)
- [Matchups (Forge)](#matchups-forge)
- [From outside the home](#from-outside-the-home)
- [Sleeping and waking on request](#sleeping-and-waking-on-request)
- [Network setup (once, as administrator)](#network-setup-once-as-administrator)
- [When a phone can't reach it](#when-a-phone-cant-reach-it)
- [Updating inventory](#updating-inventory)
- [Command-line write previews](#command-line-write-previews)
- [Member export and departure](#member-export-and-departure)
- [Database](#database)
- [Headless rendered UI review](#headless-rendered-ui-review)
- [Tests](#tests)
- [Command-line helpers](#command-line-helpers)

## Start it

To update a server PC that only takes updates, `python -m decklab.update` fast-forwards the checkout, reinstalls Python packages when needed, backs up and migrates, installs the expected Forge release, restarts the server and runs the smoke test (SELF-HOSTING.md, "Updating"). It follows `main` by default; `config.json`'s `"update": {"channel": "release"}` (or `--channel release`, which overrides the setting) makes it move only to the newest stable `vX.Y.Z` tag on `main`, never to a commit between releases and never back to an older one (`lib/update_channel.py`). A home admin's Settings, About, says how many updates are waiting on that channel (commits, or newer releases) as git last fetched them, without fetching. A release's GitHub notes are drafted from the `decklab/HISTORY.md` entries added since the previous tag (`scripts/release_notes.py`). Moving to another PC: SELF-HOSTING.md, "Moving Deck Lab to another PC".

To check a whole install end to end (database roles, backups, card lookups, the network, a throwaway server's page and API, the background server and nightly task, the tunnel and one real Forge game), run `python -m decklab.smoke` (SELF-HOSTING.md, "Check the whole install"). It's read-only, takes under a minute, and is meant for a server PC after setup and after each `git pull`, where the full test suite is too slow.

For a new setup or a setup problem, `python -m decklab.doctor` reports the core
runtime, configuration, driver, database metadata and card-index checks with next
steps; `--json` gives the same fixed findings. It contacts the configured database
read-only, without starting the server or running setup. Exit codes are `0` for
core checks passed, `1` for known missing setup, and `2` for unverified core checks
or invalid arguments. Optional Java/Forge file checks never block the core app and
do not qualify simulation execution. See [SELF-HOSTING.md, step 7](../SELF-HOSTING.md#7-start-it-and-open-it)
for the bounds, privacy and separate simulation checks.

Deck Lab runs in the background, with no window, once you start it:

```
python -m decklab.lib.homenet start
```

That has to run from the repo root. From any folder, run `C:\Projects\DeckLab\scripts\decklab.cmd` instead (or just `decklab` once `scripts\` is on your PATH). With no arguments it starts the server; anything else is passed to `homenet`, so `decklab stop`, `decklab restart` and `decklab status` work too. On Linux and macOS the same launcher is `scripts/decklab`, a shell script that runs on the Python the `.venv` was made from (its `pyvenv.cfg`; `DECKLAB_PYTHON` overrides it, and without a `.venv` it's `python3`).

The rest of this section is the Windows task; a Linux server PC uses a systemd user service instead (see "Stop, start and restart").

It doesn't start by itself when you log on to Windows (since 2026-10-01; see `--at-logon` below for turning that on). `start` has Task Scheduler run `decklab/server.py` with `pythonw.exe`, which has no window. The server keeps running until you stop it, log off or shut down. The PC has to be on and logged on for the page to work.

Set up the task `start` uses once, in this order. First, from the repo root, in an ordinary PowerShell or command prompt (no administrator needed):

```
python -m decklab.lib.homenet install --no-start
```

Then do the network setup (see "Network setup (once, as administrator)" below). It needs the task to be there first, because that's where it finds which `pythonw.exe` runs Deck Lab. Then start the server:

```
python -m decklab.lib.homenet start
```

Starting it after the network setup means the firewall rules are already there, so Windows has no reason to stop and ask about Python's access to the network.

- `install` registers a task called "Deck Lab" for this Windows user only. Without `--no-start` it also starts the server straight away: if a server is already running, it says so and doesn't start a second one, and if another program has the port, it says so and fails.
- **Starting at logon is off.** The task has a logon trigger, but `install` leaves it turned off. To have Deck Lab start by itself 30 seconds after each logon, run `python -m decklab.lib.homenet install --at-logon`. Running `install` again without `--at-logon` turns it off again.
- **Restarting after a crash** (E11-S26, since 2026-10-20) comes with `--at-logon`: it also registers a second task, "Deck Lab watchdog". Every 5 minutes while you're logged on it runs `pythonw.exe -m decklab.lib.homenet ensure` (no window), which starts Deck Lab through the "Deck Lab" task if it has stopped unexpectedly, so it's back within about 5 minutes.
  - It leaves Deck Lab alone when it was stopped on purpose (see "Stop, start and restart"), when anything answers or holds the port (a stuck server isn't killed: `status` shows it), when the "Deck Lab" task is missing, broken, turned off or doesn't start at logon, and for 2 minutes after you log on or `start`, `restart` or `install` starts it (the logon trigger waits 30 seconds, and a server takes a few more to answer), so a check that lands in a start doesn't start it early or count a crash that didn't happen.
  - After 3 restarts in a row that don't stay up (a server has to run 10 minutes to count as up), it gives up until `start`, `restart` or your next logon, and `status` shows that as a PROBLEM.
  - **A task set up before 2026-10-20 has no watchdog.** Run `python -m decklab.lib.homenet install --at-logon --no-start` once (it doesn't touch the running server; if Deck Lab is off, it writes the stop marker, so it stays off until `start` or your next logon), then `restart` so the running server records stops on purpose too. `status` warns until then.
  - `install` without `--at-logon` removes the watchdog (starts are manual then, and off is normal), and so does `remove`.
- Run `install` again after moving the repo or upgrading Python, since the task names the exact `pythonw.exe` and `server.py`. Then run the network setup again too, since its "Deck Lab (pythonw)" rule names that `pythonw.exe`. Until then, `start` and `restart` say the program or script "isn't there any more" and stop nothing, and `status` (see "When a phone can't reach it") shows it as a PROBLEM.
- `python -m decklab.lib.homenet remove` stops the server and deletes the task. `start` can't start it again until `install` sets the task up again.
- The first start downloads Scryfall's card data into `decklab/data/` (about 100 MB, a few minutes). Until that's done the page says the card data isn't ready and retries by itself. After that it checks once a day and downloads again when the data is over a week old.
- On a deck’s **Analysis** tab, opening **Opening hands and land drops** loads results for that list or runs the opening-turn model. The server caches results in `decklab/data/goldfish/`. One model runs at a time and an in-progress run stops with the server.
- A Beginner Box half has no practice games of its own, since it's only ever played shuffled with another half: its page links to its 40-card pairings instead.

**In a window instead.** To watch the log as it happens, run the server in a window. Only one server can use port 8642, so stop the background one first:

```
python -m decklab.lib.homenet stop
python decklab/server.py
```

- Each request is logged in the window. Ctrl+C (or Ctrl+Break, or closing the window) stops it. Then `python -m decklab.lib.homenet start` brings the background one back.
- If the background server is still running, the window says so and how to stop it.
- `--no-update` skips the card-data download and uses the data already there. `--port` and `--host` change where it listens (the defaults are `"port"` and `"host"` in `config.json`, else port 8642 on every network interface).
- **A server for testing** can run beside the background one on another port, listening on this PC only: `python decklab/server.py --host 127.0.0.1 --port 8643`.
  - It needs another port: a port takes only one server, even on another address, so a second server on 8642 says Deck Lab is already running.
  - It needs `--host 127.0.0.1`: a server on every network interface, on a port no firewall rule lets in, makes Windows ask about Python's access to the network (see "The firewall prompt for Python").
- `--log FILE` writes the log to FILE instead of the window (rotated like the background server's log; see "The log").
- `--stop` stops the server on the port (8642, or the one `--port` gives) the way Ctrl+C would, from any window: for example `python decklab/server.py --port 8643 --stop`. It's what `homenet stop` does. With `--port` it doesn't read `config.json`, so it still works when that file is broken. Without `--port`, a `config.json` that can't be read gets a message saying to pass `--port`.

## Stop, start and restart

From the repo root, in any window:

```
python -m decklab.lib.homenet stop
python -m decklab.lib.homenet start
python -m decklab.lib.homenet restart
```

On Linux (E11-S33) the same commands act on a systemd user service, `~/.config/systemd/user/decklab.service`, which `install` writes (`--at-logon` enables it, so it starts when the user's systemd does: at login, or at boot with `loginctl enable-linger`). It runs `decklab/server.py --background` with the Python `install` was run from, logging to `decklab/data/logs/server.log` like the Windows task. `Restart=on-failure` does the watchdog's job: a server that crashes is started again after 10 seconds, one stopped on purpose stays stopped. stop is `systemctl --user stop`, a SIGTERM the server takes as a stop request (`KillMode=mixed`: the server stops its own Forge games). `status` shows the server, the service (installed, enabled, running, restarts, whether its unit is out of date, "starts at boot (lingering)"), Network, Firewall (firewalld's zone read directly; for ufw and nftables, whose rules need root, the LAN-only command to run), Addresses (the phone address and `<first part of the host name>.local`), Sleep and Wake (see "Sleeping and waking on request") and the tunnel with its listener check. A server started in a terminal hears the same SIGTERM, so `homenet stop` and `server.py --stop` stop it too (the state file names its process, and `/proc` must still show that process, started when the state file says, running `server.py`). It also stops cleanly on SIGHUP, when its terminal closes, unless it was started with `nohup`.

Since E11-S58 (2026-11-01) the Linux unit also has `Environment="PATH=..."` (and `JAVA_HOME`, when set) from the shell `install` runs in, `UMask=0077`, `StartLimitIntervalSec=900` and `StartLimitBurst=3`: after 3 failed starts within 15 minutes systemd gives up and `status` says so, and `start` and `restart` run `systemctl --user reset-failed` first. Run `install` again after changing the PATH or Java, or after updating from an older Deck Lab (`status` warns "Its unit isn't what install writes now"). `start` and `restart` refuse before stopping anything when the unit's Python or `server.py` has gone, and a start that doesn't answer shows the end of the unit's `--log` file. When `systemctl --user` can't reach the user's bus (after `sudo -u` or `su`, or from cron), Deck Lab sets `XDG_RUNTIME_DIR=/run/user/<uid>` itself when that folder is the user's, and otherwise says to log in over SSH (or `sudo machinectl shell <user>@`), or `export XDG_RUNTIME_DIR=/run/user/$(id -u)`, with `loginctl enable-linger`. On Linux a stop that times out, or a port held by something else, names the terminal it may run in, `kill <pid>`, `systemctl --user stop decklab.service` (or `kill`) and `ss -ltnp 'sport = :8642'`, in place of Task Manager.

- **stop** asks the server to stop the way Ctrl+C does, and waits up to 30 seconds for it to end. A practice-hand run stops. The matchups that are playing stop within about a second and save every game they finished (the server waits up to 15 seconds for that), and then the warm pool's Forge workers quit (any still there after 3 seconds are killed). It stops a server in a window too. If the server runs as administrator or in another Windows session, stop can't reach it and says so: run the same command from an administrator PowerShell, or end its `pythonw.exe` in Task Manager.
- **start** starts the "Deck Lab" task (run `install` first), waits up to 20 seconds for the page to answer, and prints its addresses. If the page doesn't answer, it shows what the server wrote to its log since this start, or says it wrote nothing. It never starts a second server: if one is running, it says so.
- **restart** is stop, then start. **Run it after changing Deck Lab's code or a `git pull`:** the running server keeps the code it started with. `status` warns when the code has changed since the server started.
- Before doing anything, **start** and **restart** check that the `pythonw.exe` and `server.py` the task names are still there. If not, they say to run `install` again, and stop nothing.
- **`taskkill /PID <process id>`** without `/F` stops it the same way as stop. Its log then says "Asked to close (taskkill): stopping." `status` shows the process id.
- **A stop stays a stop** (with the watchdog, see "Start it"): `stop`, `server.py --stop`, `taskkill` without `/F`, Ctrl+C or closing the window of a server in a window, and `install --at-logon --no-start` while it's off all count as on purpose, so the watchdog leaves Deck Lab off until `start`, `restart`, `install` (when it starts it) or your next logon. They write a marker, `decklab/data/stopped-<port>.json`, which a server clears once it's listening. `stop` writes it before it asks, so Deck Lab stays off even if the stop times out and you then end it in Task Manager, or it had already crashed. A `restart` whose stop times out leaves a restart's marker instead: once the old server has stopped (or you end it in Task Manager), the watchdog starts it again, as `start` would. Ending it from Task Manager, `taskkill /F` or `Stop-ScheduledTask` *without* a `stop` first counts as unexpected, and the watchdog starts it again. So does a crash; logging off or shutting down leaves no marker either, as the next logon starts it anyway.
- **Don't end it from Task Manager, `taskkill /F`, `Stop-ScheduledTask` or Task Scheduler's End button.** Those kill it at once:
  - a matchup that's playing loses every game of that run, since a run's games are only saved when it stops properly (its Forge processes still end with the server);

  If `stop` says the server is still running after 30 seconds, try again in a minute. Use Task Manager only as a last resort.
- **Logging off or shutting down Windows** stops it the way closing its window does. Windows only allows a few seconds, so it waits at most 4 seconds for the matchups to save their games, then kills the warm workers at once.

## The log

- The background server writes its log to `decklab/data/logs/server.log` (not in git). It has a line for each request (time, the phone's address, method, path, status and milliseconds), the server's start and stop, and each error with its details. A crash at start-up lands there too.
- At 2 MB the log is renamed `server.log.1` (older ones move up to `.2` and `.3`, and the oldest is deleted), and a new `server.log` starts. So the logs never take more than about 8 MB.
- A server in a window logs in the window, unless it was started with `--log FILE`.
- `python -m decklab.lib.homenet status` says where the running server's log is, and `start` shows what the server wrote to it when the server doesn't answer.
- Opening the log in an editor is fine. If another program is holding `server.log` open when it's due to be renamed, nothing is renamed and the old logs are kept: the server keeps adding to it and tries again a little later.
- A file called `server.log.rotating` can appear for a moment while the log is renamed, or stay behind after a rename that couldn't finish. The next rename turns it into `server.log.1`.
- The watchdog writes `decklab/data/logs/watchdog.log` (rotated at 200 KB, one old file kept): a line only when what it finds changes (stopped on purpose, running, another program on the port, ...) and for each restart, with what the start said. It never copies the server's request lines. Its record of restarts is `decklab/data/watchdog-<port>.json`. Neither is in git.

## Open it

- **On this PC:** http://localhost:8642.
- **From a phone or the iPad:** http://192.0.2.10:8642 (the PC's address on the home network; `status` prints it).
- **By name:** http://homepc.local:8642 may work on the iPhone and iPad. On 2026-10-01 the PC answered to `homepc.local` on the home network, but that hasn't been tried from a phone yet, and some Android phones don't understand `.local` names. If the name doesn't work, use the address. `status` checks whether the PC still answers to it.
- **From anywhere (outside the home too):** https://decklab.example.com (or `www.`). The first visit on each device asks for an email address and sends a one-time code; only the emails in Cloudflare Access's policy get in, and a login lasts a month. See "From outside the home" below.
- On the iPad or phone, "Add to Home Screen" makes it open like an app.

**Reserve the address in the router.** The router hands out addresses itself (DHCP), so the PC's address can change, and the phones' bookmarks would then stop working. To keep it:

1. Open your router's admin page (often http://192.168.0.1/) on the PC and log in to the router.
2. Find the DHCP address reservation page. On many routers it's under **DHCP Server > Address Reservation**, but the menus differ between models.
3. Add a reservation for the PC's MAC address (the one `status` prints for the wired network adapter, such as `00-00-5E-00-53-01`) with its current address (such as `192.0.2.10`), and save.

`status` prints the MAC address and the current address too, in case either changes (a new network card, say). It can't tell whether the reservation has been made.

The page starts by asking **Who are you?** (the home's profiles in `config.json`, Matt and User1; since 2026-10-18 the other members sign in through decklab.example.com, from the home Wi-Fi too). It asks again after the page has been in the background for 30 minutes, since the iPad is shared, unless that person has chosen **This is my device** in the avatar menu (home network only): that device then opens as them without asking, and isn't forgotten while away. **Switch person** in the same menu goes back to the question. Through the tunnel the login is the person, so neither is offered.

To end your visit, open the account menu (your initial at the top right) and choose **Log out**. At home, this returns the tab to **Who are you?** and turns off **This is my device** if you had enabled it for your profile. Through the tunnel, **Log out of Cloudflare Access** ends your Access session across apps protected by the same Access account. [Cloudflare session management](https://developers.cloudflare.com/cloudflare-one/access-controls/access-settings/session-management/#log-out-as-a-user)

Each profile’s preferences, including its theme, follow it between devices through the database’s `profile_setting` table. Only the profile itself can read its settings (`GET /api/profiles/<id>/settings`), apart from a local script. A same-space admin can update individual preferences without reading the others. A change is attributed to the current profile. If the database is unavailable the device keeps its theme, and a save returns 503.

### The page's layout

Since the UI redesign of 2026-10-13 ([HISTORY.md](HISTORY.md), "UI redesign"; the reasons are in [UI-REVIEW.md](UI-REVIEW.md), and the shared pieces every page is built from in [UI-KIT.md](UI-KIT.md)) every page sits in one shell, and each page has one name (core.js's routes table):

- **Decks**, **Collection**, **Shopping** and **More** are in the wide top bar or the phone and portrait tablet’s bottom tab bar. Shopping opens the buying list for your own collection. In home, its badge counts deliveries waiting. Open **Collection** for **Pack decks**, **Storage map**, **Tokens** and **Sleeves & boxes**. Help is in **More**. To test a list or read its results, open the deck’s **Analysis** tab. The progress control beside search shows running simulations and their Stop controls.
- **On a phone or portrait tablet** the editor's and Receive delivery's action bars sit above the tab bar. Back closes an open sheet or the card viewer before leaving the page. On a shared device, the avatar menu switches people and remembers the chosen person only when requested.
- **Administration** is in the avatar menu for admins. The menu also holds theme and sharing controls where available.
- **Child pages** (a deck, its editor and history, a test of a change, Receive delivery, a matchup) have a crumb back to their parent ("← Gruul Ramp", "← Shopping").
- **Settings** (`#/settings`, admins only): **Simulations** (who may start Forge runs, and how many Forge workers the PC uses; see "Pausing simulations" under Matchups), **Commander night** (home admins only; the optional venue notes shown under Analysis on home Commander decks), **Prices** (home admins only, `#/settings?part=prices`; the currency estimates are in and the price-check shops, over `config.json`'s, see "Prices and shop references" under Shopping; needs migration `0022_pricing_setting.sql`), **Members** (home admins only; add a member with their own space or replace an existing member's sign-in email), **Database maintenance**, **Data sources** (admins; **Show data sources** reads `GET /api/settings/data-sources`, E11-S85: each download's last good fetch and last failure, below), **Visits** (who has used Deck Lab, when and from where, and the pages they opened; see "Visits" under Database) and **About Deck Lab** (`#/settings?part=about`: the running version, Check for updates and the card data; see "Checking which version is running"). About also shows one **Reference facts to review** line when a group of figures Deck Lab's authors looked up by hand (the Commander bracket rules and tutor wording, Karsten's land and colour-source figures, the Command Zone role targets, EDHREC's commander page and average-deck layouts, the oracle tags for what a deck can answer) is past its review interval, or when the bracket rules are older than Wizards' newest Commander announcement (E11-S71; `GET /api/settings/reference-facts`). The groups, their dates and intervals are `decklab/lib/stats/reviewed.py`'s index of the constants holding them: after a review, change the date constant it points at, and the line goes. About shows the Scryfall price date and exchange rate. When card data is downloading or unavailable, the footer shows its status.
- **Card data that stopped refreshing** (E11-S85, 2026-11-12): the server checks Scryfall's card data once a day and downloads it again once a week, and fetches the exchange rate once a day, retrying a failure quietly. `decklab/lib/card_freshness.py` judges the dates from small files on the PC (the date of Scryfall's data the index was built from, and the day the rate was last fetched): the card data counts as not refreshing past 11 days (the weekly download, Scryfall's day-old file, a day between checks and two days of failed retries), the rate past 3, and an unknown, malformed or future date has an unknown age. Then a named admin's warning box (on every page, beside the database's), `homenet status`'s **Card data** line and the nightly's log say so in one fixed sentence naming `python -m decklab.lib.cards update` (which now refreshes the rate too), quoting no error; the nightly's optional heartbeat sends a `card data` step, ok or failed, which never fails the night. Settings' **Data sources** lists Scryfall's card data, the exchange rate, Scryfall's rulings, Commander Spellbook's combos, MTGJSON, EDHREC and the gauntlet catalogue with each one's last good fetch and last failure (`decklab/data/sources.json`: fixed source names and times only, written by each fetch, never an error's words; a damaged file is started afresh by the next fetch, and MTGJSON's answer that it has no such file counts as neither outcome), the card data and rate marked **Not refreshing** when the judge says so. Reading it fetches nothing; why a fetch failed is in the server log.
- **Database maintenance history** (E11-S35, 2026-10-28): Settings shows the latest recorded attempt and last successful run separately for backup, export, integrity check and restore check, plus at most five recent attempts for each. A failed latest attempt stays failed even when an older success is recent; never-recorded and unavailable outcomes remain explicit. Backup freshness uses its last success's finish, integrity checks use their start, and both use `stale_backup_hours`; export uses that existing nightly grace window too. Restore checks use `restore_check_days` from the last success's start, matching the nightly scheduler. **Refresh history** only reads `GET /api/settings/maintenance`, in one read-only consistent transaction. Only a selected admin may read it; responses and failures include no paths, credentials, private records or raw database errors. Jobs record their outcomes after completing, so an absent row does not prove no unrecorded attempt happened, and the view never infers Running. Existing status warnings and schedules are unchanged.
- **Private CLI-read notices** (E11-S21, 2026-10-28): wishlist, collection, tokens, decks and accessories list commands add privacy guidance on stderr while preserving human/CSV/JSON stdout, hashes and exit codes. Wishlists are owner-private; collection/tokens and decks follow their separate space switches, and accessory notices identify each output row's owner or shared home kit. Shared does not mean Public. A Public claim uses one fresh command-local visibility read, with no cached-grant fallback; unknown visibility gives conservative private guidance. Public allows read-only access to configured profiles through Cloudflare Access and to visitors on the trusted home network. Private inventory-derived status, errors and kit retain their own access rules. The notices quote no card/item/notes contents or raw errors and introduce no CLI access restriction; `--actor` remains attribution only. Wishlist help also says audit messages and removal reasons must never quote notes.
- The **Planned list** is the deck you want to play. Draft edits let you try another list and compare it with the saved one. **Packed in this box** records the physical cards reserved for the deck. A **physical placeholder** records how a missing card is represented in the box.
- **Widths:** a phone is under 600 px, a tablet in portrait 600-999 px (with the phone's header and tab bar), a desktop or an iPad in landscape 1,000-1,599 px, and from 1,600 px (a maximised window on the QHD screen is about 2,545 px) the grids take more columns and, with a mouse, a column on the right of the deck page and the editor shows the card last pointed at, full size (the editor's from 1,400 px).
- **Light and dark** follow the avatar menu's Theme; Auto follows the device. Red is kept for what stops a deck being played (missing cards, a broken deck rule); advice, such as lands against the formula, is amber. Chips show only exceptions, never "all fine" or zero.

### Cards and the card viewer

Every card picture or card name opens the **card viewer** over the list it's in, so a phone can swipe through the cards: a decklist, a delivery, the Collection, the Wishlist, a test hand, a revision's changes. On a phone the card fills the screen and a swipe moves to the next one (past a fifth of the width, or a flick), with "3 / 15" between Previous and Next. **Rules** shows the rules text with Scryfall's mana symbols, **Flip** a double-faced card's back. From 1,000 px the card sits in the middle with Previous and Next beside it and its rules text in a dark panel on the right; the arrow keys, Home and End move between cards, and Escape closes. Wherever it's opened, a line under the list's own chips names the decks of the page's space (the deck page's or editor's deck's, the Collection page's, else your own) that hold or want the card, with copies, and its free copies there, to anyone who may see that space's collection (GET `/api/cards/decks`). Pictures come from `/img/` in four sizes, and mana and other symbols from `/sym/` (see "Pictures and symbols" below).

### Decks (the library)

**Decks** (`#/library`) shows the home decks, each visible personal collection, and products. Tiles and rows open the full **Cards** tab. On wider screens **Preview** beside a row opens its detail pane. J and K move the preview between rows. The selected preview can also open missing or incoming cards directly. Below the preview’s deck actions, **Open Forge gauntlet** opens the outside-opponent test for the selected list.

Commander and 60-card decks use their own format’s standard outside-opponent benchmark. The **Strongest vs popular decks** sort puts current results first, earlier results next, and untested decks last. Each visible deck’s result comes from `GET /api/library/gauntlet`. Filtering by collection, format, status or availability and changing the sort updates the address. On phones these choices sit under **Filter**. **New deck** is available to collectors who can create one.

**Library pictures.** Each deck's tile shows the art of one card, its cover card, also shown small beside the title on its deck page. It's automatic (the commander, else the non-land with the most copies in the Planned list; on a tie a creature) unless the deck's text has an optional header line `- **Cover card:** <exact Scryfall name>`, or `- **Cover card:** <exact Scryfall name> (SET) <number>` for one printing's art. Choose it with the library's More, **Choose deck pictures** (then tap a deck), or the deck page's More, **Change library picture…**: the picker (`GET /api/deck/cards` for the cards, `POST /api/deck/cover` to save) shows Automatic and the deck's cards as art tiles, with a search and **Different printing…**, and writes or removes only that line, as one saved revision with Undo. Only the picker changes the line: Deck Lab's editor saves keep it as written. A line it can't use (a name that isn't a Scryfall card) falls back to the automatic picture, which the picker then says; choosing Automatic removes it. Only someone who may change the deck text sees the picker (never for a product or pairing). By hand: `deck pull`, add or change the line under the title with the other header lines, `deck push`.

#### Check cards for a deck

Open **More → Check copies at home** on a deck or in Shopping to keep a private checklist. You can start with names already in mind, even before creating a deck or recording the collection. **Find and buy cards** in Collection availability opens Shopping with this deck selected.

For a saved deck in your space, choose a card and quantity from the displayed list or add a named card you are considering. A substitute suggestion can add one copy to check. Save before heading out, then return to the same deck to mark copies you have collected **Set aside**. Each profile keeps its own standalone and deck-linked checklists, even when two people share the deck's space.

1. To add to a saved checklist, expand **Add more copies** or **Add copies or edit name**. For a standalone checklist you can enter a deck name. Paste one card name per copy and choose **Add cards**. Each copy starts at **Check at home**.
2. As you look through your cards, mark the copies you've physically pulled **Set aside**. Mark a copy **Buy** when you decide to get it. You can change each choice later.
3. Choose **Save checklist** before leaving. Open the same action under your profile when you're ready to continue. **Copy buy list** copies just your **Buy** choices, grouped by name and quantity.

For example, enter Mind Stone twice. If you find one copy and decide to buy the other, mark one **Set aside** and the other **Buy**. The shop list will contain “1 Mind Stone”. These choices record your plan and leave your collection counts, decklists and purchase queue alone. If you saved a newer version on another device, **Reload saved checklist** loads that version so you can review it before editing again.

If a save cannot be confirmed, choose **Check saved checklist** before trying again. The checklist uses the saved deck list for its picker even when Shopping cannot calculate availability, provided the deck list can be read.

### A deck's page

**Cards** opens first. Use it to read the list and its notes, edit or import cards, see which copies are available and review the physical box. **Analysis** checks the displayed list even when your collection is empty. Older deck bookmarks still open the corresponding section.

A built deck’s **Cards** tab opens with its saved deck list. Choose **Edit** in the header to change the list. **Collection availability** beside the list controls shows the count. Open **Show missing** or **Show on the way** to see the relevant list lines. **Find substitutes** on the missing list adds replacement suggestions. **Packed in this box** shows the physical cards. Choose **Review** in the header to count those cards, or choose **Audit box** to scan by section. **Build deck** opens packing on an unbuilt deck. **More → Pack or take apart** opens it on a built deck.

To compare a proposed change, choose **Edit** in the deck header, change a card or its quantity, then choose **Compare lists** in the bottom bar of Quick edit or the full editor. The comparison uses the latest saved version of the list. It shows changes to the main deck’s land count or average mana value beside the changes to cards, printings and categories by section. **Keep editing** returns to the draft. **More ways to save → Save draft for later** lets the same profile resume on another device. **Keep as separate idea** gives the edited list its own title in your collection and leaves the draft open. Open **History** from the deck menu for earlier saved lists. The existing deck’s recorded box keeps its cards while you compare or save a list edit. Choose **Review** to confirm a physical change.

In **More → History**, choose a revision and expand **View saved list** to read its cards. **Card differences from the current list** shows what changed, and **Open planned list as a draft** lets you edit the revision if you can save the deck. When the current list cannot open, **View saved history** is available if Deck Lab can find a retained revision. For an older deck in your collection, expand **Archived Alternative list** on **Cards** to read the former list and substitution notes. A deck with only notes shows **Archived substitution notes**. In a revision the archive appears under **View saved list** or **View archived records**, according to what was saved. To recover a former Alternative draft, open **Help → Recover a deck draft** and choose **Changes to an Alternative list**. If an older planned-list draft includes unsaved changes to substitution notes, download a private copy when you resume it. You can then continue editing its cards and ordinary Notes.

**Archived availability table** preserves the original quantities, handwritten notes, price estimates and exchange-rate dates for the deck’s own collection. In a revision’s **View saved list** area, open **Archived availability table** for that snapshot. For today’s counts, use the availability on **Cards**. A collection change affects the next availability read even for a deck that never had a table.

- **How to play** on Cards shows the author’s game plan, mulligan advice and sideboard notes. Tap a card name to inspect it. A guide marked out of date keeps its warning. Members of the deck’s own space can see which previously mentioned cards left the list.
- **Analysis** shows the rules verdict, mana curve and a summary of lands and colour sources. Select **Inspect lands** below the land count to open its breakdown. Expand **Colour sources** or **Card types and roles** to inspect those checks. If you can see the collection, **Card types and roles → Find cards by role** can help fill a gap from available copies. Exact draw odds, deck categories and other specialist checks are under **More analysis**.
- **Land count** shows the chance of drawing two to four lands in the first seven, before mulligans. Expand **Opening hands and land drops** for modelled mulligans, land drops by turn and access to colours.
- Choose **Test** in the deck header to open the benchmark in **Deck tests**. The benchmark uses Forge’s standard outside opponents, including 1v1 games for Commander. **Deck tests** also offers **Test a proposed change** to open the editor, **Four-player and XMage tests** on Commander and **XMage cross-check** on casual decks. Each run needs an explicit start and follows the simulation permissions.

Every live A$ figure prices a card at its cheapest printing; when the Planned list names a printing that would cost materially more (at least A$5 and half as much again for its missing copies), a second line says so, such as "As listed: Y'shtola, Night's Blessed (FIC 207 foil) about A$560", folding beyond three cards, and the Cards tab's price table and the editor's missing list show "As listed (SET N foil)" beside a row's cheapest price (E5-S31). A Planned-list card whose every line names one printing, and which the space owns or awaits only in another, gets a quiet "Own another printing (M19 314)" mark on the Cards tab and in the price table (the card viewer and the price table also say "Own the listed printing"); it's a note, not a warning, changes no count or table, never says a copy is free, and is left off a card the deck's Printings in box record names (E2-S30). For cards on the way it names their orders or products, the copies needed from each, and whether they're ordered or preordered; no arrival date is estimated. The banner and the card marks show only to viewers who may see the deck's space's inventory.

- **Card list.** Choose rows or pictures at every width (remembered on the device), filtered to All, Missing, On the way or Held elsewhere, each card marked "2 missing", "in Gruul Ramp", or with its on-the-way quantity, order or product and ordered/preordered status. Missing cards keep their art and show the shortage in words. In the Missing filter, tap the picture or name to view the card. The held-cards breakdown shows shortages first and groups covered cards under **Enough copies**. Then the Tokens part (see "Tokens") and the price table (folded; also available when nothing needs buying but cards are still on the way, with the same source labels). Its **Card**, **Missing** and **~AUD missing** header buttons sort locally: names start ascending, copies and extended missing costs start descending, and unknown prices stay last in either direction. The unit estimate sits beneath the card name; price and exchange-rate dates remain visible. A Commander deck's Cards tab also has **See EDHREC ideas…** (E9-S07): EDHREC's commonly played cards for its commander, grouped by EDHREC's categories with the share of its decks playing each and the date the PC fetched them, filtered to Outside planned list, Free now, Short in collection, All or Cuts. A viewer who may see the deck's space's collection gets each card marked in the deck, free, owned but all in other decks (never named), or to buy with its AUD estimate; anyone else the list alone. **Consider in editor** puts the suggestion into a local Considering draft for normal Check, Undo and Save. EDHREC is asked only when the sheet opens, and only when the PC's copy (in `data/edhrec/`) is a week old; when it can't be reached the sheet says so and an older copy is used if there is one. The sheet's **Page** choice narrows the ideas to EDHREC's Budget or Expensive page, a Commander Brackets page or one of the themes EDHREC lists for the commander (each kept apart in `data/edhrec/`); a page EDHREC hasn't got says so and another can be chosen. The editor's Add panel has the same ideas as its **EDHREC ideas** tick, a new deck's too before its first save (marked in the space it's being made in).
- **Considering in the editor** (E2-S26, 2026-10-28): saved decks' full and Quick edit have a separate Considering area under Cards. **Add a card to consider**, quantity controls and Remove change the local draft; normal Save keeps alternatives with the deck. Undo, local draft resume, conflict rebase and Discard include them. They stay outside deck counts, availability, packing and Forge. Missing legacy data is preserved; an explicit empty list clears alternatives, and unavailable changed drafts remain on the device until they can be loaded safely. The review shows normalized rows as they will save. Move to Planned or Move to Planned sideboard checks the complete destination before moving all copies in one draft change, which Undo reverses. Exact printings, finish and category are retained; checked defaults stay pinned through Save. New-deck controls wait until its first save.
- **Buying information for test additions** (E5-S17, 2026-10-28): a finished saved home swap test shows its added cards' current collection, on-the-way and still-to-find coverage to home's people. It uses the saved tested recipe and reserves the copies needed by its unchanged cards and preserved Sideboard/Companion. If today's list no longer matches the tested base or change, availability is unknown. Existing queue requests remain separate, with state, purpose and printing/finish. Recorded AUD references show shop and checked date; otherwise a cached Scryfall estimate shows printing/finish, price date and the USD-to-AUD rate/date. Missing evidence is unpriced/unknown and leaves the saved verdict available. The view makes no network price refresh. For a missing addition without an existing request, a home admin can choose **Review for Shopping**, keep Any printing, nonfoil or choose an exact printing/finish, then review the server-calculated quantity, deck and saved-test provenance before **Add to Shopping**. The ten-minute review is checked against the current saved result, inventory, decks and actor again under the write transaction; a changed or expired review needs another review. Any matching playable-card request across states/purposes/printing choices is shown instead of duplicated. The one audited request uses the supported deck source with the saved-test link in notes; retailer price/stock fields remain blank. **Open Shopping** reviews the queue. A lost save response asks you to check Shopping before reviewing another request.

Links under **Usual opponents** in Analysis work both ways. **Choose usual opponents**
saves the other decks in the same space that this deck usually faces; only a
viewer who may edit this deck can change its choices. Links chosen on the other
deck are named separately in the picker and changed there. Deleted or unreadable
decks never produce a link. Packing offers the selected decks' usual opponents
first, and a new Forge matchup offers them first among compatible opponents;
an explicit opponent choice and its list version stay selected.

On a Commander deck’s Analysis tab, **At the Commander table** shows rule failures and
incomplete checks first. **Commander rules** has the rule-by-rule findings.
The declared bracket aim and detected minimum have separate labels. At the top of
**Analysis**, choose **Pregame disclosures** to open **What opponents will face**. It shows the cards behind the Game Changer, mass land denial, extra-turn and tutor counts, and any two-card combo whose pieces are both in the list (E9-S23, from
Commander Spellbook's public export, which `cards update` downloads and reduces;
the list is matched on the PC, so no decklist is sent anywhere). The data note
gives the card data's dates and Wizards' latest Commander announcement (E9-S24,
from Wizards' sitemap, checked at most once a day), and warns while the card data
or Deck Lab's bracket rules (`constants.BRACKET_RULES_DATE`) are older than it.
After reviewing the rules against a new announcement, set that date to the
announcement's. These checks describe the saved decklist,
independently of inventory access. They do not certify a bracket: combos of three
or more cards, chained extra turns, speed and intent still need a conversation
with the other players.

When `cards update` rebuilds the card index it first reads the old index's Game
Changer flags and Commander bans, then keeps any change (cards that became or
stopped being Game Changers, or were banned or unbanned) with both card data
dates in `decklab/data/scryfall/official_changes.json` (E9-S36). Only the last
change that wasn't empty is kept; an old index that can't be read claims no
change, and a failure to save it never fails the update. The Decks page's
**Game Changer and ban changes** panel (`GET /api/official-changes`, read-only)
lists those cards and, under each, the Commander decks you may see that hold it
(a built deck's Built version, else its Planned list), each with its counted
minimum bracket on today's card data and its aim, so you know which decks to
re-check before the next night. Decks you can't see are never named or counted.

**Analysis → More analysis → One card away** (E9-S25) lists the two-card combos the
list holds one piece of, from the same downloaded list: the missing piece must
fit the commander's colour identity and be legal in Commander (ban list from the
card data), and a piece that must be the commander is never offered. Each names
the card to add, an AUD estimate (cheapest non-foil printing, the cached daily
rate), and what it would do to the minimum bracket against the deck's aim; a
viewer who sees the space's collection also sees whether a copy is free, on the
way, in another deck or to buy (free first). Whoever may edit the deck can **Add
to Considering** (E2-S23), never straight into the decklist. At most 100 are sent,
most serious first, with the total. On the PC, `python -m decklab.lib.combos near
<deck-id>` prints the same list, free first, with each card's place in
the deck's own space (the command line reads every space).

Open **Analysis → Card types and roles → Find cards by role**
(E9-S26) for a viewer who sees the space's collection: for each role (ramp,
card draw, removal, board wipes and the rest, from the same Scryfall oracle
tags as the bars) shows up to 10 candidates outside the active list,
most-printed first. **Free now** counts physical copies available to this
deck, and **On the way** counts incoming copies separately. Copies held in intact products
or other decks are excluded. Commander uses identity
and legality, and 60-card decks use the active list's non-land colours. This
comes from `GET /api/deck/role-cards?id=&version=`
(403 "That collection isn't public." to anyone else, after the deck's own 404),
names no other deck, and says role tags are unavailable when the card data has
none. It suggests only: a card goes in through the editor.

After the role bars, a Commander deck's Analysis tab has **What it can answer**
(E9-S35, `lib/stats/answers.py`, `web/deck-answers.js`, part of the deck's stats
so it shows to whoever may see the deck): for creatures, artifacts,
enchantments, planeswalkers, any nonland permanent, graveyards and spells on the
stack, the list's cards that can deal with them, from Scryfall Tagger's removal
tags by what they hit, its graveyard-hate tags and its counterspell tags (read
with `cards.tag_members`, not the card index's flat roles). Each kind is split
into targeted and mass (a board wipe, overload, whole-graveyard exile or a
counter of every such spell; "Not split" when the tags don't say) and by speed
(instants and flash; sorceries; "On a permanent", whose timing isn't read), and
a kind with no card is named as a gap. A kind whose tag the card data lacks
says "Not checked", never 0, and with no tag file the panel says why. 60-card
decks get no panel. The tag names were compared with the real tag file on the
date `answers.TAGS_CHECKED` holds (a Reference facts group, every half year).
`python -m decklab.lib.stats <commander deck-id>` prints the counts too.

When the colour check (Karsten's sources) finds a single colour short,
**Analysis → Colour sources** offers **Free dual lands** for it (E3-S25) to a viewer
who sees the space's collection: free lands (owned or on the way, less what other
built decks and intact products hold) whose produced mana includes that colour and
another of the deck's, each with the basic of the Deck section it would replace and
**Test this swap**, which opens the editor with the swap as its draft. It comes from
`GET /api/deck/dual-lands?id=&version=` and suggests only.

**Commander night** (E9-S20, built 2026-10-16) is one optional household record,
edited by a home admin under **Administration → Decks & simulations → Commander night**. Give it a name. Venue, household target
bracket, published range, house rules/table notes and date last checked are
optional. Both ends of a published range must be supplied together; use the same
bracket twice for a single bracket. Blank target/range/date values stay unknown,
and saving does not stamp today or infer a venue policy. Name and venue allow
120 Unicode characters each; house rules allow 1,500. A checked date must be a
calendar date in ISO form and cannot be in the future when saved from the page.

Matt and User1 can open the saved night on a home Commander deck under **Analysis → At the Commander table**. A home admin can also choose **Edit venue notes** there. Deck Lab compares the
deck's declared target with the household aim or recorded venue
range. The panel works independently of inventory counts and card-data checks.
It shows notes as written for the pregame conversation, with their checked date
or an explicit unknown date; it neither enforces house rules nor certifies
bracket fit. Other spaces and non-home viewers do not receive the record,
including an admin outside home. No saved night adds no extra panel; a storage
failure says the recorded night is unavailable.

Each changed save is audited and checks the loaded revision. A stale form keeps
its edits and requires **Load current saved note** before saving again; an
unchanged save adds no change. **Remove this recorded night** requires a reason
and confirmation. Clearing retains the revision so an older editor cannot
overwrite a clear-and-recreate cycle. Migration `0011_commander_night.sql` adds
the singleton table, included in database exports, checks and backups; no live
migration or venue note was applied during implementation.

The Analysis tab’s Commander panels show the loaded Scryfall card-data
date (Game Changers and ban list) and the community effect-tag date. Unknown,
invalid, future or over-seven-day-old dates get a freshness warning; no live
check or download runs on a page read. Missing tags say **not checked**, and
unknown main-deck names make the check incomplete. Community tags are approximate.
The operator still checks current official lists before recommending cards.

### Editing on every device

The editor (`#/edit?id=<deck id>`, and `#/new` for a new deck) works on every width:

- **From 600 px, any pointer** (the iPad in either orientation, a laptop, the PC): the full editor. From 1,000 px the list sits beside a sticky side panel with three tabs: **Add** (the card finder), **Stats** (the mana curve, lands, colour sources and types) and **Checks** (what's missing and roughly what it costs, problems and warnings); below that width the panel comes before the list and folds to its tabs once the deck has cards.
- **A phone** gets the **Quick edit**: compact rows with steppers, **Add cards** opening a search sheet, a line's ⋯ (printing, move, remove), Status above folded **Deck details**, the **Notes** tab and Save; **Paste a list…** is inside Add cards and offers the same Add/Replace preview. A new deck also has its title, format and "Start from". The picture look and the side panel wait for a bigger screen, and so does **Try a change** (someone else's deck, to test a change against other decks).
- **Adding cards:** type in the finder (`GET /api/deck/find`) and click a result or press Enter to add 1 ("Added ✓ (now 3)"); Shift adds 4, and a typed count ("4 bolt") adds that many. Results show a line of rules text, the A$ price and the copies owned, owned cards first; **Free copies only**, colour, type and mana value filters (under "Filters") narrow them, and **My collection** lists the cards free for this deck in its colours. "/" focuses the search; Alt+Enter opens a result in the viewer.
- **The list** is dense rows with one badge only when a card isn't simply here, or a **Pictures** look of stacked copies. "−" on a line of 1 removes it with Undo, and Ctrl/Cmd+Z takes back any change. **Paste a list…** adds or replaces the list in Arena/MTGO form, showing what changes first, with unknown names (and their "did you mean") first.
- **Notes** (a tab beside Cards) edits the write-up (the Substitutes and Notes prose), and **Mark write-up as current** removes the "Decklist changed" line, saved with the next Save.
- **Saving** saves in place with a toast (and Ctrl/Cmd+S); a review sheet opens only for blocks or a conflict. The split button's other half is **Save & view deck** (**Create & view deck** for a new one).
- **New deck** creates a deck in your collection. Enter a title and format, then paste a list, choose a precon or copy another deck. Size warnings begin when the list has cards.
- Both lists have availability checks, with row counts for free copies, incoming cards, copies used in other decks and missing copies. The deck's saved table still describes the Planned list.

Unsaved drafts stay on the device where they were made (see "Saving" under "Editing and saving decks"), unless you keep one for later on the PC.

**Drafts kept for later.** In the editor or Quick edit, open the menu beside Save and choose **Save draft for later**. Open the same deck as the same profile on another device, expand **A draft kept for later** and choose **Resume draft**. For a new deck open **New deck** again and expand **A new deck kept for later**. For a copy, start from the same source deck. The draft shows its device and time and calls out changes from an earlier revision. Review any competing drafts before replacing them.

The server stores each draft under its profile, collection and source. Creating or updating one requires permission to save the deck. The original profile still has access to its own existing draft after it loses edit access. Use **Help → Recover a deck draft** to download both the server copy and any saved in this browser. The editor can resume the list and notes from an older home draft without restoring its obsolete player assignment. Kept drafts stay out of Activity and general exports.

**Help → Your original accessory notes** downloads the private notes on accessories that belonged to the signed-in home profile before the household kit was combined. The file lists each accessory’s original ID, name and exact note. Formerly shared kit keeps its notes in the household catalogue. Each original profile controls its own download, including where another person now manages the collection.

### Pictures, symbols and the page's light reads

- **Card pictures:** `GET /img/<set>/<number>/<small|normal|large|art_crop>` (and `-back` for a double-faced card's back), JPEG, fetched from Scryfall on first use with its rate limit, kept in `decklab/data/images/` and cached by browsers for a week. `large` (672 px) is offered to big screens and the viewer, `art_crop` is the art the library tiles and list thumbnails use; both come from the stored `normal` address. Scryfall's 404 is answered with 404 (and remembered for six hours), its other errors with 503.
- **Symbols:** `GET /sym/<code>.svg` (`lib/api/symbols.py`) serves Scryfall's symbol pictures (`{W/U}` is `WU.svg`, `{T}` is `T.svg`), for mana costs, rules text and the play guide. The list (`/symbology`) is fetched once into `decklab/data/symbols/symbology.json` and each SVG on first use, only from `svgs.scryfall.io`; an unknown code asks for the list again at most once a week. Offline it answers 503 (for five minutes before trying again) and the page draws lettered circles instead. The answer carries a sandboxing `Content-Security-Policy`.
- **Light reads** the redesign added: `GET /api/deck?id=&version=&omit=matchups` leaves out the deck's matchups until Saved one-on-one matchups opens; `GET /api/deck/cards?id=` is the picture picker's (each card of the Planned list once, the automatic cover, the cover and revision now); `GET /api/deck/find?q=&scope=all|owned&colors=&type=&mv=&id=|space=&limit=&page=` is the editor's finder (owned counts only for a space the visitor may see inventory of; `scope=owned`, "My collection", 403 otherwise); `GET /api/deck/replacements?id=&version=target&card=` ranks up to 5 free pool cards that could replace a card of the list's Deck section (E3-S25, for a card Forge marks drawn and never cast), each priced in AUD with the answer's `rate`, `rate_date` and `price_date`, with the same reading rule; `GET /api/deck/dual-lands?id=&version=target` gives up to 5 free lands that make a colour the list's colour check finds short and another of the deck's colours, each with the basic of its Deck section it would replace (E3-S25, the Analysis tab's colour sources), with the same reading rule; `GET /api/matchups?running=1` gives only the runs waiting or playing, for the top bar's pill (asked every 4 seconds while a run plays and every 45 when none does, only while the page is visible); `GET /api/activity` takes `kind=` and `actor=`.
- **Answers that grew:** `GET /api/decks` and `GET /api/deck` give each deck's `cover` (`{name, set, number, auto, img, img_small, art}`), colours and revision (the library's also an `edited` time, for Recently changed); `/api/cards/printings` gives each printing's `set_name` and picture; `GET /api/receipt` gives `today`, each row's picture and the decks that use it (beside the rows, never in them), a product's card list and the token face names; `GET /api/shopping` gives home profiles the deliveries and queue with card pictures and each received delivery’s open checks; `GET /api/deck/history` gives each revision's change against the one before it; `GET /api/profiles/<id>/wishlist` names a deck source's title (`source_deck`).
- **New writes:** `POST /api/deck/cover` (`{"profile", "id", "expect", "cover": {"name", "set"?, "number"?} | null}`: the Cover card line set or removed, one change, checked as a save of the deck's text; 409 when the deck changed since `expect`, its revision or sha256) and `POST /api/shopping/check` (`{"profile", "order", "component", "check"}`: one open check of a received delivery marked done, the inventory's `order.checks` resolve as `order checks --resolve`, one change; an admin's who sees home's inventory; 400 for a pending or cancelled component, 409 when it changed meanwhile). The Wishlist's POST also takes `"action": "set"` and, on an add, `notes`, `source` and `at` (its Undo).

Shopping's `POST /api/shopping/queue` takes `{"profile", "row", "state", "expect"}`: move one
existing queue row between purchase categories. `row` is the one-based `queue_row` from the
Shopping answer and `expect` its exact `queue_revision`. It requires an admin who can see home's
inventory, saves through `watchlist.set` as one audited change, and returns 409 if that snapshot
has changed. Quantity, printing, purpose, reference prices and notes stay as they were.

A home queue review checks quantities already queued for the selected decks. Saving writes the selected quantities in one audited change. If the deck, inventory or queue has changed since the review, refresh and review the quantities again. [Buying, order and delivery steps](#shopping-and-deliveries)

`POST /api/shopping/order/change/preview` takes `profile`, Shopping's exact
`expect` revision, `order`, and either `action: "record"` with the changed
`values` (`seller`, `ordered_on`, `notes`, `sources`), or `action: "checks"`
with `component` and one `add: [text]` or `withdraw: [number]`. An admin who sees
home can confirm its opaque, thirty-minute token at
`POST /api/shopping/order/change/apply` with `profile` and `preview`. The token
belongs to that writer and listener; its revision is checked in the write
transaction. These corrections use `order.record` and `order.checks`, with no
card-data dependency.

### Remembered on the device

Per-viewer conveniences only, in the browser's `localStorage` under keys starting `decklab.` (every read and write is wrapped, so a page works without storage, as in a private window): `myDevice` (This is my device), `lastProfile`, `theme.<profile>`, the library's `library.products.open`, the deck page's `deck.cardsView` (List or Pictures), the editor's drafts (`draft.<profile>.<deck id>.<version>`, and `draft.<profile>.new...` for a new deck) and its `editLook`, `editSide`, `editFilters` and `editAddTip`, the Receive delivery board's `receiptLayout` and its check in progress (`receipt:<profile>:<order>:<inventory revision>`), `packing-order.<profile>` (Name or Storage order), `collection.rowsSort`, `tokens.filter`, `tokens.search.<profile>.<space>`, `accessories.filter`. The profile chosen for this visit and when the page went into the background are in `sessionStorage` (`decklab.profile`, `decklab.hiddenAt`). Nothing that has to last or be shared is kept there.

## Collection and physical play

- **Collection** (`#/collection`) opens the printing form directly with **Add a card**. Choose **Add by scan or import…** beside it for **Scan new copies**, **Import a list** or **Add a precon**. In **Find cards**, search by name or rules text and see which copies are free, incoming or held elsewhere. Choose **Filter cards** for colour identity, type, role, mana value and search syntax. Open a card and choose **Edit copies** to see its recorded printings and storage locations. Open **Condition, language, notes & location** when you want to enter those details. Basic lands with recorded printings appear without deck-allocation counts.
- **Card list** (`&view=rows`) shows each recorded printing and finish and supports search, sorting and bulk condition, language and location edits. On a phone, see a reference price when opening a card or choosing the price sort. **Collection tools** holds **Storage map**, **Sleeves & boxes**, **Tokens** and **Download collection (CSV)**. Imports identify exact repeats where the history can be read, and importing an additional batch adds its quantities. Reducing or removing copies offers an optional reason and a review if a built deck or intact product may hold them. Use **Changes & undo** to review collection activity after saving.
- **Pack decks** (`#/assembly`) opens your packing checklist from **Collection**. Choose up to twelve decks from your collection, or open **Build deck** or **More → Pack or take apart** from an individual deck. Review the saved list and choose its sideboard cards to pack. On a phone, **Choose decks** opens the picker and **Change decks** reopens it.

- **When two decks need the same card**, preview them together. If there is one loose copy and both need it, the plan gives it to one deck and shows one copy missing for the other. Where a card has a choice of recipients, you can change which deck gets it. Removing a deck from the selection recalculates the pulls and transfers. Cards in other built decks or intact products stay reserved. Home shows incoming copies as waiting until delivery. A collector with a separate space packs from their own copies.

- **At the storage box**, follow the pictures to pull cards, put extras back and pack. Each transfer identifies the card, quantity, source deck, receiving deck and any recorded printing. Tick it after moving the copies. The final build review shows the transfers you are about to confirm. The plan shows the kit assigned to each deck, sleeve shortages, box fit, and any sleeves shared by decks in the plan. Sort by name or the default container’s filing order. Open a picture for a larger view and tick the card there or on its tile. The finish bar counts pulled copies. Foil and etched labels show the selected list’s finishes. **Tick all card checks** checks the current deck’s remaining card tasks, including returns. Kit and token checks are optional. **Shared tokens** identifies token cards to keep together on the table. Clear and Undo are available for the displayed checks.

- **To resume**, reopen **Collection → Pack decks** with the same profile, on this device or another. The server saves one private checklist for that profile and collection (database migration `0032`). It restores the selected decks, sideboard quantities, copy priorities, kit, printing choices and ticks against a fresh preview. If the physical plan has changed, review it, choose **Use updated checklist** and check the cards again. If another tab or device saved a newer checklist, choose **Reopen saved checklist**. Each profile starts its private checklist with fresh ticks. Ticking a pull records progress. **Mark as built** and its final review record what is physically in the box.

- **Card order** switches between Name and Storage order: creatures by white, blue, black, red, green and multicolour, then artifact creatures; spells in those colours, then artifacts; lands (including basics) by white, blue, black, red, green, multicolour and colourless; tokens last. Lands use the colours of mana they produce, falling back to colour identity when they produce no coloured mana. Colourless non-artifacts follow multicolour. Each group runs from lowest to highest mana value, then alphabetically for ties; unknown mana values come last. The second order follows the collection’s storage setup (E8-S25, the plan's `storage_order`: its default container's rule): that colour-and-type order ("Storage order") for `colour-type`, the built-in box's; **Set order** for `set`, a divider per set ("Set · FDN") in collector-number order, each card placed by the printing of the collection’s copy filed in that container (else one with no location, else its first row; "No printing recorded" last), with basic lands and token cards in their own steps; and only Name when the default container has no distinct filing order. Sections and containers follow their saved sequence, including when cards have recorded locations and there is no default container. Each card step and storage group shows its total number of copies for checking the physical pile. Foil and etched finishes in the selected deck list have visible labels; mixed finishes show the list's quantities (the plan still allocates copies by card name). This choice is remembered for each person in this browser, and changing it keeps the ticks and progress.

- **Which printing?**, a drop-down on each packing-plan pull tile and in its big view (where the card's tick is too), records which printing of that card went in the box (the deck's Printings in box line, AGENTS.md has the format). It lists the collection's printings of the card whose copies aren't all recorded in other boxes, code and number first ("ELD 303 foil · Throne of Eldraine (1 free)"), each with the copies left once the plan's other decks have picked, so decks finished together can't overrun a printing; when storage can hold only one printing it's filled in ("only printing in storage"), and that goes again if a refreshed plan offers more. Skipping is fine: Finish building never waits on it, and writes the choices in the same save. Fix it later on the deck page's Cards tab, **Printings in box…**. Collection then names the recorded copies' deck ("Recorded in the box") and counts them exactly; the rest keep their saved-list hints. A record a later collection edit makes impossible is kept but ignored, and the deck page shows **Printings in box out of date**.

- Expand **Take this deck apart** in the packing plan for a built deck, then choose **Review take-apart**. Check the recorded physical cards, including basics, placeholders and packed tokens, then the sleeves and box. **Mark deck taken apart** makes the deck Building and releases its cards and kit. **Done** removes that deck from the plan and refreshes the others.

- Choose **Review** in the header of an eligible built deck in your collection to open **Review box**. Count each section, including basic lands and physical placeholders. Tick a row when every copy matches, enter zero when none were found, and add any extra cards by section and exact card name. The bottom bar keeps progress and **Review count** visible. **Pause count** keeps a separate count for each deck in the current tab. Reloading after an interrupted save restores the count when the physical box record still matches. **Record printing** is optional when the collection offers multiple printings. After review, save the check date and printing choices, or confirm matching contents estimated from an older list. From **Collection → Pack decks**, **Count by hand** opens the count in a picture sheet.

- **Scan box by section** in **Review box** fills the same count. Once you review the findings, you can check missing copies in Collection, put the cards right and save a matching check, or review and save the contents you actually want to keep in the box. [Scan and resolve differences](#scan-to-audit-a-deck-or-storage-section)

- **Review collection copies** beside a named box difference opens its copies chooser in Collection. Check storage and other holders, then use the exact printing's existing row to enter its verified **total owned copies**. If the printing is unrecorded, use **Add another printing** and confirm its printing, finish and total. A collection save is a separate change with its normal in-use check. If the collection changed, use **Review listed copies** and verify the total again. Use the physical card's name for a named stand-in, identify an unnamed one first, and set ordinary basic lands aside. Choose **Return to box check** to resume the review in the same tab.

- **Review a deck list** beside a named box difference opens the current list if you may edit the deck. The Editor restores or rebases your draft and shows the observed difference as a note. Change the intended cards using the normal reviewed save, then choose **Return to box check** to resume the review in the same tab. A change to the packed contents requires a fresh check.
- **Correct the recorded box**, at the end of the difference review when you may edit the deck, records what the box really holds as the deck's physical build. **Preview corrected box** is read-only and lists the corrected cards by section, the cards freed for other decks, the cards the deck now holds and any changes in the tokens the deck makes. **Review collection copies** can verify the recorded total if the revised box reserves more than the collection lists. **Save corrected box** writes the corrected Assembled snapshot, installed stand-ins, reviewed printing choices and check date together after checking the preview is current. When a name-only count leaves a printing uncertain, Deck Lab keeps the exact quantities supported by the count and names the cards whose printings need checking. Reload the box after an interrupted save to see what was recorded before trying again. The decklist, the collection, the kit and the Token cards line are unchanged. A stand-in counted in a section other than its card's, or an extra card that is also an installed stand-in, is refused rather than guessed.

- **More → Export & print → Printing and other formats → Print box label** prints a 63 × 88 mm label for a built deck or an eligible intact product. A product label lists its decks.

- In Decks, **More filters → Box check date** offers **Any check date**, **No check date recorded**, and **Checked before.** for ordinary built decks in your collection. On a phone all of these choices are in **Filter**. Choose the cutoff date explicitly. Only earlier dates match, so a check on that date is excluded. There is no automatic age or due-date policy. Missing, malformed or duplicate saved dates count as no reliable date recorded. Decks outside this scope or without check-date information are excluded. The address retains the selection, including through the phone’s filter sheet and Back. The selected deck shows its most recent recorded check date.

- **Finish building** reviews the assembled list, sleeves and deck box before the final save. Changing the decklist returns to the plan for fresh checks. Kit choices, the assembled list and installed stand-ins save together in one change; cancellation writes nothing. The picker shows sleeves needed, owned and spare or short, plus deck-box capacity. Kit a building deck already holds (E8-S24) is prefilled and kept unless changed, and its own deck box isn't counted against it; a building deck without sleeves gets the Packing plan's **Choose sleeves** too. Only the kit's owner may choose it. Other built decks and intact products keep their reserved cards: add a donor deck with its revised saved list to plan a transfer.
- **Main deck and sideboard**: a selected ordinary deck offers **Main deck only**, **Main deck + whole sideboard**, or **Choose sideboard cards**, with each intended card's quantity as the limit. The full main is always included; Commander and Companion sections are retained too. A missing sideboard copy omitted from this recipe does not block the main build. This is the final physical recipe: reducing an already packed sideboard adds required **Put back** actions, including basics and anonymous spare stand-ins, and the finish review names the returned cards. Adding sideboard copies later keeps unchanged main cards in place. Products keep their complete lists.
- **Physical build and remaining intent**: packing stores the chosen logical card recipe in a protected `Assembled` header in the deck's database text, alongside an `Assembly generation` counter. Installed stand-ins determine the actual named physical copies. Both intended lists remain unchanged: **Still intended for this deck** shows unassembled real cards, intended quantities, missing and incoming copies separately. Owned-but-omitted cards do not become purchases, and no wishlist or queue row changes automatically. The library and deck page show actual main/sideboard counts, with the existing inventory permissions. Reservations, kit counts and built token summaries follow the snapshot. An ordinary intended-list edit keeps physical cards in place; a legacy built deck freezes its former physical list on the first such edit. Choose a different physical list in **Review box**. Taking it apart clears installed assembly/markers, preserves intended lists and saved marker choices, and advances the generation so rebuilding needs fresh checks. Keep these protected headers when pulling/pushing text; stale raw saves cannot remove or replace them while the deck stays built. No database migration is needed.
- **Provisional availability** means an older home box uses its Alternative list as the only record of what was packed. The box still reserves those copies, and Cards flags availability on other lists that need a nonbasic copy from it. During the household audit, count the whole box. A saved matching count confirms the record. If it differs, use **Save corrected box** after reviewing the differences. Confirming a changed packing plan also records the contents. A check date alone with unresolved differences leaves the counts provisional. Include previously recorded home boxes in the full household audit too. Older assembly records can lack information about how they were created.
- **Choose physical placeholders** in a packing plan saves physical markers for missing cards. A named marker consumes a free owned physical copy; **Any spare card** uses an untracked spare basic. Suggestions do nothing until saved, and saving choices does not install or reserve them. Marking built installs the checked physical recipe. The logical decklist, card rules, shopping shortages and Forge lists still describe the represented card. Cards and **Print play sheet** show the mapping only to someone who may see the deck's inventory. A real card's arrival does not silently free a still-sleeved marker: the next plan uses the real copy and records the return only when explicitly finished.
- The library's **Planned list availability** filter offers all cards here, cards on the way, cards to get and availability needs checking. A zero shortage is not a readiness claim when inventory identities or counts need checking.
- A deck's **History** (`#/history?id=`, the deck page's More) lists its saved revisions, newest first (numbered from 1, with who saved each, when and its message; those imported from git in phase 4 also show their commit), each with what it changed against the revision before it, worked out by the server: "+2 Rabid Gnaw, −1 Shock", "1 Second Breakfast → sideboard", with the cards' pictures, and the header fields. Saves that changed neither the cards nor the header (the write-up, the table) are folded into one line. Tapping a revision opens a sheet with all of it, a comparison with the deck now, and, for someone who may save the deck, **Open … as a draft**, which opens its list in the editor (the Quick edit on a phone). It preserves current metadata and written notes; saving uses the usual checks and saves a new revision. An existing local draft must be explicitly replaced. The latest 100 revisions are shown. An old link naming a git commit still opens the revision imported from it. A retired deck's History page stays readable, with its last title, saved lists and deletion record. An authorised editor can restore its last saved text under the same id; the restoration adds a revision and rejects a stale deletion record or an id already in use. Historical lists stay read-only while the deck is retired; list-as-draft restoration remains for current decks. A revision that changed the deck's Sleeves or Deck box shows its message only to whoever saved it.
- **Rename deck…** in a saved deck's More changes its title and derived address within the same space and format. Preview shows both titles and ids before confirmation. Cards, build status and kit stay unchanged, including on a built deck. One audited rename adds a revision; old revisions, captured games/results and purchase-source strings stay unchanged. Former addresses stay reserved and resolve to the current page/history. Forms still naming a former address must reopen before saving; old-address drafts on this device are offered for explicit recovery. Packing checks need confirming again after rename. Migration `0010_deck_aliases.sql` enables rename (`python -m decklab.db migrate`); without it existing reads and saves still work. Exports, nightly checks and backups include aliases.
- **Retire deck…** in a saved deck's More requires a reason and confirmation. It is offered for editable unbuilt decks; the server also refuses built decks and held sleeves/boxes. A current SHA and revision guard against edits or id reuse after confirmation opened. Success links to retained History, where **Restore deck** can recover the last saved lists and notes under the same id. Retirement and restoration are each one audited database change. Collection cards, purchase intent and captured matchup results stay in place.
- **More → Export & print** offers **Copy decklist** and **Download decklist** for the saved list. If clipboard access is denied, the selected text is available to copy by hand. Expand **Printing and other formats** to copy with custom categories, print or download the play sheet, or print missing-card proxies when you can see confirmed shortages. At actual size a proxy is 63 × 88 mm. When its picture is unavailable Deck Lab prints the card face's text in the same space. The play sheet includes written guidance and any stale-guide warning. For Commander, it also includes the bracket summary, disclosed effects and combos, and dates and limits of any checks the page loaded.

- **Review undo** on Activity also restores one deleted token-card row (2026-10-29): the latest standalone deletion in your own space, as a new row. It shows the exact historical row and its physical quantity; **Save Undo** stays disabled until you confirm you still have the whole recorded quantity. Later token changes, possible duplicate identities, uncertain pairing or a packed line that could claim the card refuse. The restored row gets a fresh id and earlier packing doesn't reconnect; surviving cards, decks and products stay as they are. A change that deleted 2-50 token-card rows and nothing else restores the same way as a whole: the review lists every row and the whole physical count, one checkbox confirms them all, and nothing is restored unless every row can be; a refusal says how many rows can't and why (more than 50 rows refuse too). A change that added 2-50 token-card rows and nothing else is undone by removing them all together: the review lists every current row and the whole physical count, one reason is required, and nothing is removed unless every row is still exactly as it was added and no deck or product packs it; a refusal says how many rows can't and why. A change that only updated the values of 1-50 purchase-queue rows (2026-10-30) restores every row's recorded values in place, for Matt (whoever may change the orders): the review lists each row's changed values, and nothing is restored unless every row is still as the change left it and its recorded values are a valid queue row that repeats no other.

Use the household collection account when recording physical cards, decks and equipment for the people who play them. A person tracking a separate collection uses their own space. Open **Help** in More for deck status, the saved list, proposed edits, and packing terms. [Account setup and existing profiles](#peoples-own-collections-spaces)

### Download game history

Open **More → Help → Game history** and choose **Download game history (JSON)**. On the trusted home network, **Who are you?** offers **Download public game history (JSON)** before you choose a profile. Both use `GET /api/play/download`. Old At the table bookmarks (`#/play`) open Help.

While Help reads the file, focus stays on the download control. If the request fails, activate it again to check the records currently available to you.

`decklab-game-history.json` contains historical two-player games, Commander pods and opponent-specific sideboard plans. These records are read-only. A mixed-space duel includes the recorded lists you can see. A private opponent list has only a generic deck label. Game notes and private pod seat labels stay with the recording space. Sideboard plans belong to the collection that owns the plan’s deck.

Each download checks the current **Who sees what** switches. Setting **Game history** to **Private** withdraws that collection’s public grant from future downloads. A participant can still retrieve their games, and a mixed-space duel can also be public through its other participant’s collection. Files already saved are local copies.

### Sort cards as you store them

1. Open **Collection tools → Storage map**, then **Collection tools → Storage setup**. Use **Move up** and **Move down** to put the containers in the order you visit them.
2. For each container, list its sections in physical order and choose a **Filing order**. A binder can use set and collector number while a box groups creatures, spells and lands, then sorts by colour and mana value. You can also choose name or no particular order. Choose a default container if you want cards without a recorded location filed there.
3. Select **Preview**, check the filing order and choose **Save storage setup**.

On the **Card list**, open **Filter and sort** and choose **Storage order**. Each printing follows its own recorded location, so two printings of the same card can appear in different parts of the list. If several binders use the same section name, record both names, for example `Blue binder, Page 1`. Home’s **Build decks** also uses that setup when you choose its storage sorting option.

### Audit a storage section

To start a scan, choose **Scan → Audit → Storage section**, then tap the divider you are holding. To reopen **Saved differences**, close the scanner and choose the section in **Scan tools**. To count by hand or inspect the full section, open **Collection → Collection tools → Storage map** and choose the section. **Expected cards** shows the recorded printing, finish, location and loose quantity. Use **Find in this section** to narrow the list by name, printing such as `FDN #227`, or location. **Audit section** shows the last count and whether its expected contents have changed since then. If current counts are unavailable, Deck Lab shows the last recorded figures and leaves the comparison open.

1. Choose **Count by hand** or **Scan**. If photo reading is unavailable, **Look up cards** lets you count by name and printing. Enter zero for a missing printing. Use **Identify unlisted printings** for extra cards you can identify and count unidentified copies separately.
2. Review the current and scanned quantities for each printing or token. **Keep current** preserves its recorded quantity. **Accept scanned** applies the difference to the total you own. For example, if three loose copies were expected and you found two, accepting the scan takes one copy out of the total. Copies recorded in deck boxes stay accounted for.
3. Choose **Preview choices** to see the effect on each owned total, then **Save reviewed choices** to apply them together. You can leave a row undecided and reopen it later under **Saved differences** in **Scan tools**. **Save audit** with no choices records the count. If Deck Lab cannot establish an exact printing, finish or loose quantity, the row explains what to check before changing inventory.

If Deck Lab cannot confirm a save, choose **Reload section**. If the section and audit revision are still the same, you can review the retained count and save it. Otherwise the sheet shows the latest section and audit.

The map uses the saved storage setup and recorded locations. Expected counts exclude cards on the way and copies in built decks or intact products. Packed token cards are deducted when their counts are available. Ordinary basic lands aren't tracked, and recorded basic lands are listed outside the map because Deck Lab can't tell how many are loose. The map marks estimated counts and groups copies without a matched storage location separately. Audits are private to the collection's own space and need database migration `0031`.

### Import a collection file

Open **Collection → Add by scan or import… → Import a list** and choose a UTF-8 export. A plain-text file can start with an exact entry such as `1 Llanowar Elves (FDN) 227`. Review the source rows, card quantities and exact-printing warnings before importing. Deck Lab keeps the original upload. If the collection changed after your review, choose **Preview again** and check your selections against the updated collection.

If Deck Lab cannot confirm the save, choose **Check import history**. A newly recorded matching upload leads to **View collection** so you can check what is already there. When the history still matches the earlier review, you can review the file again before importing.

### Scan a stack or binder page

Open **Scan** to start the camera. If you can add cards to your collection, the bottom tray opens in **Add**. Present a new card to stage it in the batch. Review and confirm the import to increase the quantity you own. To count cards you already own, tap **Audit** and choose a deck box or storage section. Capture pauses while you choose. Switching back to **Add** brings back its pending cards. Closing the scanner can leave you in **Scan tools**. Tap **Open camera** or the **Scan** tab to return to the viewfinder.

Each target keeps its own draft during the session. The number on an individual photo follows it into **Check these** and through a retake. Binder pages keep their slot labels, and scanner files keep their file references. If you switch targets during a printing comparison, return to that draft to see the result or retry the photo. With several unsaved targets open, **Discard this batch** clears the current target. Closing the scanner names the affected drafts before you can **Discard all batches**.

**Collection → Add by scan or import… → Scan new copies** also opens the Add scanner. If camera permission is declined or live video is unavailable, you can use a photo or type a name. **Batch tools** accepts binder pages and scanner files. Photos are read on the Deck Lab server using Windows OCR or Tesseract. Token cards have their own **Scan token cards…** action on the Tokens page.

If the first read misses, Deck Lab takes a closer look at the title and the collector text along the lower edge. Keep all four corners in the photo when possible. With artwork recognition installed, the scanner can search for an off-centre card, adjust for dim light or a reflection, and use the pictured card's position to reread its name. An illustration match by itself offers a name to check. If a word from the photo and the artwork identify different cards, **Identify card** lets you choose. The printing and finish need their own evidence. All image recognition runs on the server PC. [Install artwork recognition](../SELF-HOSTING.md#optional-artwork-recognition-for-scanning-cards)

When Deck Lab knows the name but can read only the set code or only the number, it can compare the photographed lettering and expansion symbol with public printing references. This can take longer on the first scan while the server downloads the pictures. When both marks confirm one printing, the scanner fills in the edition. Shared marks, conflicting reads and missing references can still leave a choice. In the live camera, swipe through the printing pictures at the bottom and tap the one that matches the card. Each picture has its set and collector number. If only the finish is missing, tap the finish on the card you are holding. The open batch holds review photos in memory and clears them when you hide the page or close the scanner.

With the optional set recognizers installed, **Compare printings with photo** can also suggest editions from the shapes of the printed set code and expansion symbol. Each suggestion shows which mark the scanner recognized. If several printings share that mark, check the collector number and any reprint stamp on the physical card. [Install the set recognizers](../SELF-HOSTING.md#optional-set-recognition-for-printing-review)

If the photographed type line is clear and has no expansion symbol, **Editions without a set symbol** shows compatible paper printings for the card's name. Alpha and Beta appear by name when both printed that card. Check the corners, border and copyright line, then choose the edition and finish. If glare or an imperfect camera angle hides the mark, you can open **No set symbol on this card?** yourself after checking the physical card. **Search all printings** remains available.

To check a token, art card or other printed item before you know its title, open **Identify a set without adding a card** in the collection scanner, or **Identify a set without adding a token** in the token scanner. A captured review photo has **Identify the set in this photo**. You can also search the paper set catalogue by name or code. Shared marks show the possible editions. Some images only resemble a catalogue logo or spell a catalogue code, and these appear as matches to check. Choosing a set in this panel leaves the collection alone.

For a card with many editions, the scanner shows up to three photo matches first. A match can tell you which part of the footer agrees with the reference. Tap **Search all printings** to use the text you can read on the card. A set name, set code, collector number or both fields together work, including printed leading zeros such as `KHC 0104`. The search starts with any usable collector details from that copy. You can edit or clear them and choose the finish beside the edition you have.

- **Loose cards.** Hold your phone in one hand and present cards with the other, or aim a fixed camera at the stack. Open Deck Lab over HTTPS, or use localhost on the PC with the webcam. Tap **Scan** and allow camera access when the browser asks. On a wide preview, place the card sideways with its top toward the left. On a tall preview, place it upright. You can change **Card position** to suit your setup. Fill the guide so the small set code and collector number get as many pixels as possible.
  - If a capture needs a name, printing or finish to count, the camera pauses and asks for that detail. The capture number tells you which physical copy to check. **Check later** keeps that capture in the batch and resumes scanning. If the camera caught the room or a duplicate, tap **Discard scan** to remove that capture and its review entry. **Retry card** keeps the viewfinder open. Reframe that copy and tap the capture button when it is in focus. For a counted card, tap the latest result to correct it or adjust its quantity.
  - In Add or a storage audit, **Tilt and rescan** can help when the name is clear but the set code or collector number is hard to read. Pick up the copy named on the check, tilt it slightly until you can read the small lettering, and hold the whole card in the guide. Tap **Capture tilted card**. The new photo updates that numbered capture. If it shows a different card or a conflicting number, the original stays in review.
  - For a deck-box count, the camera can capture a clear name even when glare covers the collector text or set symbol. For storage and new cards, it also watches those areas for printing details. A dashed amber outline marks glare over a field the scan needs. Tilt the card slightly until the outline clears, then hold still. **Tilt and rescan** also shows where the glare falls.
  - The live camera starts looking as soon as the preview opens, even if the first card is already in view. If the lettering is too dark, washed out or blurry, follow the instruction beside the preview while the camera looks for a clearer frame. If the same instruction persists, **Capture card** appears so you can take the picture yourself. To keep that button in view, enable **Show manual capture button** in the camera settings.
  - Keep the card and its collector text inside the four corner marks. A dashed outline follows the edges the camera has found. Hold still until the check mark appears and the camera asks you to move the card out. On a phone that supports browser vibration, one short pulse signals that the camera has found the edges. **Vibrate on detection** is in the camera feedback settings on supported browsers.
  - For a stack of identical copies, scan the first one, tap its result and use **+1** for each extra copy. **−1** takes a copy back. Check the card name, printing and finish shown by the count before repeating it. In a deck box audit, a name-only result can count identical cards while the printing is still unknown.
  - Tap the numbered **Undo** button beside the latest result to remove a mistaken capture. If an earlier card is still waiting or being read, select its number under **Choose an earlier capture** and tap **Withdraw**. Once the guide is ready, continue with the next card.
  - After each capture, leave the guide empty until it says **Place the next card inside the corners**. This also works for two identical copies. If the guide is empty and the camera keeps asking you to remove the card, tap **Guide is empty** to resume automatic capture. If you already swapped cards, tap **Capture next card** once with the new copy in view. After rotating the phone or changing **Card position**, follow the new guide.
  - Follow the instruction beside the preview for the card in your hand. The result in the tray identifies the numbered capture that recognition has finished reading. The **×** at the top left stops the camera and lets accepted captures finish. In **Check these**, open **View captured photo** to compare a result with the picture the recognizer used.
  - In an audit, listen for one short tone when the picture is captured. Two rising notes mean the card, printing and finish are identified. Two falling notes mean the result needs checking. Three low notes mean the read failed. The scanner also shows each result in words. Use **Test sound** to check the volume, or turn off **Sound cues**. Keep partial reads in order beside you. On a plain HTTP home-network address, use **Take a photo of a card** or choose a saved image.
- **Binder pages and flatbed scans.** Use **Choose grid or scanner images** to open one face-on picture with upright cards in evenly spaced rows. The layouts are 2 × 2 for four loose cards, 3 × 3 for a nine-pocket page, and 4 × 3 or 3 × 4 for twelve slots (columns × rows). Use **Adjust page margins** to align the outlines, untick empty pockets, then choose **Scan selected slots**. Deck Lab crops each card from the original image before shrinking it for OCR. Slots needing review have a page, row and column so you can find the physical card. If a pocket holds several copies, check the hidden cards and adjust the quantity for copies of the same printing and finish.
- **Individual scanner files.** If your scanner saves one image per card, use the same picker. For one file, choose **Single card (1 × 1)**. For 2–100 files, select them together. Deck Lab lists them in filename order with numbers sorted naturally (scan2 before scan10). Untick any files you want to omit, then choose **Scan selected files**. You can retry a failed file or untick it and continue. Choose **Finish batch** when you are ready to review. Each image can be up to 40 MiB and 64 megapixels.
- **Review the batch.** Resolve the entries in **Check these**, then check each printing, finish and quantity under **To add**. For a large batch, **Show printings** selects a page of up to 24 groups. From the live tray, choose **Review**, then **Review import** to preview the batch. Confirm the import to save the copies. To continue in another session, resolve uncertain entries and choose **Batch tools → Download pending batch**. Import the CSV when you're ready to add those copies.

After a successful scan import, the copies/hour figure uses the number of physical copies the import added and the elapsed time from opening the scan sheet through confirmation. It includes pauses and review, including trips back from the import preview. A session using several capture methods has one combined rate. For files prepared on a scanner beforehand, time the physical scanning separately and include it in the [100-card trial](design/scanning-spike.md#compare-cards-per-hour). A batch downloaded and imported later has no continuous session time.

### Record a missed live scan

Open **Camera settings** (⋯) and choose **Record scans**. A dot on the settings control shows when diagnostic recording is active. It can also open the camera from the scan sheet. In the household scanner, record up to 20 cards over 10 minutes. Present each card as usual and correct misidentified cards if you know what they are. Choose **Stop recording** after the last card. Deck Lab waits up to 45 seconds for results from the scans already captured. Stopping the camera also finishes the recording.

Choose **Send diagnostics to PC** when the recording is ready. The server stages the original photos as each recognition request arrives, including photos whose recognition fails. The send saves one ZIP with those photos, camera decisions, recognition traces and review choices. The confirmation shows how many scans have photos and gives the recording ID. A session where the shutter never fires can still save its guide samples. The server keeps the latest 12 recordings privately under `decklab/data/scan-diagnostics/`. It clears staged photos when the batch is saved and expires old or excess unfinished sessions during subsequent recordings.

From the development PC, copy the ZIP over SSH. Use your server’s SSH login and the ID in the phone’s confirmation. These commands assume the server checkout is `~/DeckLab` and you are in the local checkout.

```powershell
scp 'USER@HOST:DeckLab/decklab/data/scan-diagnostics/decklab-scan-debug-ID.zip' 'decklab/data/'
python -m decklab.lib.scan_replay decklab/data/decklab-scan-debug-ID.zip --analyze decklab/data/scan-analysis/ID
```

Open `summary.txt` in the analysis folder. The numbered per-card reports pair OCR, artwork scores and review choices with the original photos. If you used a guided tilt, the report shows its outcome and elapsed time alongside the first result for that copy. The time runs from choosing the retry through handling the card and reading the new photo. A home admin can also retrieve the ZIP via **Settings → Service & data → Scan diagnostics → Download latest recording**. If Deck Lab runs on the analysis PC, omit the input filename to use the latest send. `--summary` prints recorded evidence to the console.

**Download scan recording** on the phone saves its local JSON copy with up to 48 MiB of encoded photos. Personal collectors can use this local recording for up to 100 scans. Both formats keep up to three recent guide samples and the first 1,200 detector readings. A guide sample can include the grayscale pixels the camera searched, the narrow margin outside the guide and the corners found. Keep recordings and their reports private.

Run `node scripts/replay_scan_detector.cjs recording.json` on the manifest inside the ZIP or on the phone’s JSON to replay auto-capture and outline decisions on the recorded pixels. To rerun card recognition with the PC’s current card index and OCR engine, use `python -m decklab.lib.scan_replay RECORDING.zip`. Add `--capture N` for one card or `--sample N` for a guide photo. Both count from 1. Add `--export-photo decklab/data/scan-photo.jpg` to save the selected image for inspection. These commands leave the collection and audit counts alone.

To compare a dark two-frame capture with the ordinary replay, rerun it with `--denoise-collector`. With OpenCV installed, this tries a combined reading when the collector text aligns in both originals. [Collector-panel results](design/scanner-recognition-research.md#collector-panel-implementation)

For a second local reader of the collector number and set code during scanning, run `python -m decklab.lib.scan_model install --collector` on the server. [Scanner setup and model verification](../SELF-HOSTING.md#optional-artwork-recognition-for-scanning-cards)

To try the experimental exact-printing verifier on a saved capture, run `python -m decklab.lib.scan_replay RECORDING.zip --capture N --verify-printing PATH_TO_MODEL.onnx`. This option needs Node.js, Deck Lab’s local artwork and set models, and the pinned English mobile PP-OCRv5 model. The installer above places the model at `decklab/data/scan-model/collector/en_PP-OCRv5_rec_mobile.onnx`. The replay reports the name and storage edition the current browser rules accept, followed by the verifier’s edition, collector-line readings and stamp evidence. Run with `--summary` to inspect the recorded outcome. [Model and replay comparisons](design/scanner-robustness-investigation.md#reproduce-the-comparisons)

### Scan to audit a deck or storage section

Choose **Audit** in the camera tray. Both signed-in household players can audit the shared collection. If your profile can audit but cannot add new cards, **Scan** opens with the target picker over the camera. Personal collectors audit their own space. **Collection → Audit cards** also opens the picker. On a built deck, **Audit box** opens its main-deck camera. To count the sideboard or another part, choose that section as the audit target.

- **Storage section.** Choose **Storage section** and tap the divider you have in front of you. The list groups dividers by box and row and shows each divider’s colour and expected count. If every card in a stack has the same finish, choose it under **Finish of this stack** before scanning or in the live camera settings. It applies from the next capture. Leave it on **Mixed or unknown** for a mixed stack. A foil in place of a non-foil produces one extra foil and one missing non-foil. Set basic lands aside and count printed tokens by hand, checking both faces.
- **Deck box.** Choose **Deck box**, tap the deck name, then choose the part you are holding, such as **Main deck** or **Sideboard**. Include basic lands and physical placeholders. Set token cards aside. A clear card name counts even when its printing needs a closer look.

Present cards once the target is selected. To take a photo, type a name or open **Grid or scanner images**, stop the live camera to see those controls. The capture cue means you can move the card. A deck can count a recognized name while the edition or finish is still unknown. A storage section needs both. When the scanner identifies an edition made in only one finish, it fills in that finish automatically. For editions with several finishes, a centered dot between the printed set code and language usually indicates non-foil. A star indicates a premium treatment, which can include foil and etched. If the marks and your stack setting still leave the finish uncertain, the camera asks you to check that copy. When a regular printing and its prerelease version share the same collector text, the camera can ask you to look for the date stamp. [Collector information on the card frame](https://magic.wizards.com/en/news/making-magic/directors-chair-2013-2014-01-06)

A regular printing and a stamped promo can have the same set code and collector number. Some foil promos even reproduce the original printing’s dot. When several editions still fit the scan, the camera tells you which stamp to look for. For a prerelease choice, check the artwork on the physical card for the date stamp before selecting the promo. Deck Lab’s usual card-data update refreshes the prerelease information.

In **Review** and after stopping the camera, Add and storage show how many numbered live captures needed a printing check and how many needed only a finish choice. A finish choice that identifies the only compatible printing counts as finish-only. If you still need to inspect the printing, that copy counts as a printing check. A retry keeps the first-pass result. The storage target is fewer than ten printing checks per hundred physical cards.

- If the card is right but its finish is wrong, open the latest result and tap **Mark foil** or **Mark non-foil**. The number identifies the scan you are changing, even while the next card is being read. **Change finish** lists the choices when the printing supports several alternatives. To fix an earlier copy, open **Review** beside the camera and choose **Change one copy’s finish** under **Counted cards**. You can also use the counted list after stopping the camera. Three copies counted as nonfoil become two nonfoil and one foil when you mark one foil.
- If the scanner read a different card entirely, use the numbered **Undo** button for the latest live capture. For an earlier mistake, open **Review** and choose **Remove one copy** in the counted list. Choose **Back to camera** to scan the replacement. To enter it by name, choose **Stop camera**, type its name and select the matching card or printing.
- When a connection or server error leaves a photo in **Check these**, choose **Retry saved photo** to read the existing picture again. After stopping the camera, you can retry several failed photos together. Choose **Retry card** when you want a fresh picture of that physical copy. A close-up can start as soon as the current read finishes. The other captured cards wait their turn.
- In a deck audit, **Keep counted names and continue** releases the optional printing checks together. Counted quantities and observed printings carry forward. Photos still needed to identify a name stay available in the open audit.
- If the name is known and the set or collector number is missing, choose **Read set close-up**. If the scanner already has the number, fill the guide with just the set code. If it missed both, include both lines. Hold the text upright and in focus, then capture the close-up or take a photo. Deck Lab combines the new text with the earlier read from that copy.
- When the scanner knows the printing but the finish is uncertain, choose the finish you see on your copy. If printings share a footer and their available finishes differ, Deck Lab can ask about finish first. For example, choosing nonfoil rules out a foil-only prerelease. If several printings still fit, check the mark or set symbol and select the matching printing. For older cards with only a set symbol, use the printing picker.

If an earlier card came from a different storage section, open **Review** beside the camera. Under **Counted cards**, find its printing and choose **Remove one copy**. For example, a row with three copies will have two left. If the capture is still in **Check these**, choose **Discard scan** during live review or **Exclude from this section** after stopping the camera. Use **Check later** for a physical copy that belongs in the section but still needs identifying. Removing a scan changes the open count and leaves the card in your collection.

Choose **Finish audit** to compare the count with what Deck Lab expected. You can see provisional differences while photos still need identifying. Choose **Review unidentified photos** to identify or discard those copies before saving. **Back to scanning** reopens your counted cards and **Recount differences** lets you change the missing or extra rows. If a deck row contains two editions and you reduce its quantity, choose which copy you removed. The surviving edition carries into the box review. Opening that section again from **Review box** resumes its count.

For a deck, **Use this count** carries a section into **Review box**. After counting the sections, choose **Review scan findings**. Each difference shows what the box record says and what you scanned. Choose **Keep current** or **Accept scanned** for each card and section. You can keep one recorded count, accept another, and choose between identified printings. Follow any listed physical moves until the box matches your choices. If the recorded contents will change, **Preview corrected box** shows the effect on reservations before you save. The intended deck list and the collection’s owned quantities keep their own records.

For storage, select a value for each difference you can settle and preview its effect on your total owned. **Saved differences** reopens the rows you left undecided. [Audit a storage section](#audit-a-storage-section)

If you imported copies you already owned, close the scanner and choose **Review or undo a scan-to-add batch** in **Scan tools**. Select the saved batch and review exactly which quantities and card details the undo would restore. Saving the undo keeps a record of both changes.

## People's own collections (spaces)

When viewing a read-only Public collection, open **Explore collection** for **Find commanders** and **Find precons**. Both rankings use the displayed collection.

Members with their own space can use **Collection → Collection tools → Download my space (zip)** for a personal copy of their cards, tokens, dice, storage locations, raw collection imports and saved deck text. The zip is available only to the owner. Open **Shopping → Choose decks…** to select one or more saved lists from your collection. Review the quantities and copy your purchase list. Home’s orders and queue belong to a separate collection.

Each profile in `decklab/config.json` has a `space`. The home collector manages one pool of cards, decks, tokens, equipment and storage for everyone who plays those decks. Home also has products, orders and deliveries. A member whose space is their own profile id manages a separate collection and kit.

For home, Deck Lab uses the only home profile, or the only home admin when several profiles exist. When neither identifies one account, a unique legacy first-player marker (`plays_as` set to `first` or `user`) selects the collector. An ambiguous configuration leaves the home collection read-only on the page. Set one home admin or identify the first player in the local configuration to resolve it. Configuration order has no effect.

Keep existing profiles and email sign-ins when upgrading. Each profile retains access to its own wishlist, notes, settings and drafts. Other home profiles can read the household's decks, inventory and orders. They can also count a household deck box or storage section and save its reviewed audit choices under their own sign-in. The collector manages edits and chooses whether the collection’s kit is publicly readable. To recover an older saved or new deck draft, open **Help → Recover a deck draft** with the profile that made it. Choose the draft and download its JSON. A device-only draft needs the browser where it was written.

**Members** in Settings is private to a named home admin. To replace an email, choose an existing member with their own space and the exact address to replace, enter the new address, then **Review email change** and **Save email change**. Other aliases, the member's identity and space, their records and unrelated configuration values are preserved. Addresses are normalized and checked for valid ASCII syntax and duplication across profiles. The panel cannot edit a home profile or change an existing role or space. It refuses legacy configurations without explicit roles, active configuration overrides, invalid profiles and configuration/database mismatches rather than guessing a repair.

**Add member** asks for a display name, a permanent member id and one sign-in email. The id uses lowercase letters, digits and single hyphens, up to 40 characters, and names the member's own space; reserved or previously used identities are refused. **Review new member** shows the exact identity, address, Member role and empty Private space before **Save new member**. The server fixes the role to Member and the space to that id; the browser cannot choose admin or home access. Collection, decks and games start Private, with no inherited cards, records or visibility choices. Existing membership, departure markers, retained private data, audit history and Forge references block reuse rather than being erased or adopted. If those checks are busy or unavailable, creation is refused until they can be checked safely.

Each save binds the complete raw configuration and current database membership reviewed by the panel. One audited database change names the actual signed-in web actor; only its verified outcome authorizes publishing the changed configuration. Creation appends one profile to the raw configuration and inserts exactly its space, profile and email rows; unrelated configuration values remain. A same-address email save confirms a no-op. Stale or unconfirmed outcomes require **Reload member emails** before another review, and creation is never blindly replayed. Email aliases and receipts stay in this panel's lifetime, outside the ordinary roster, page addresses and browser storage. After a confirmed save, the panel names the address to add separately to Cloudflare Access and asks for a sign-in check; Deck Lab has verified neither the Access policy nor sign-in.

If a member update is interrupted, a private pending journal prevents profile/authentication reads from trusting a partly published change. Run `python -m decklab.db sync-profiles` locally to reconcile the exact audited outcome before normal synchronization. Creation recovery verifies its original append recipe and exact three-row INSERT audit, and rechecks that no retained data has occupied the identity. Inventory and cooperative Forge claims protect the normal commit-to-publication interval; they are released when the operation closes. Recovery never overwrites a configuration changed independently after the reviewed edit; an unresolved mismatch keeps the gate closed for local inspection. Do not delete the pending journal to clear the warning. This is process-crash recovery across the configuration file and database, not a hardware-atomic transaction.

- **Deck ids:** a home deck keeps `casual/<slug>` or `commander/<slug>` (and `product/...`, `pairing/...`), so saved results and links keep working. A person's deck is `<id>/<kind>/<slug>`, such as `user2/casual/elves`. Every library summary says its `space`.
- **Owned vs needed** is worked out in the deck's own space: that space's collection, minus the cards its own built decks hold. Nothing is ever on the way in a person's space. Tokens work the same way: a person's deck is matched against their own token cards.
- **Decks and equipment.** The deck’s space determines the cards and kit it can use. A building or built deck can have sleeves and a deck box. Select **Collection → Pack decks** to check or build decks using copies in that collection. A collector can test their first deck against the standard outside opponents even if the collection is empty.
- **Roles.** Collection editing belongs to the collector account for that space. Server-wide controls, including simulation permissions, follow the administrative role. A config where no profile names a role is an older one, so every profile is treated as an admin, unless it has an `access` block (then a missing role means member); and while no profile names a role, no one can sign in through the tunnel. On the home network the profile picked on **Who are you?** has the same rights as through the tunnel (since 2026-10-13): an additional home login can recover its own private records. A write names its profile in its body, and when the page's `X-Deck-Lab-Viewer` header names a profile the body must name the same one ("You can only make changes as yourself"). Only a script naming nobody may change everything (see the next point).
- **Only scripts read everything; the chooser offers home profiles only.** A script is code outside a request or an unnamed loopback request on the home listener with `X-Deck-Lab-Script: 1`. The tunnel never honors that header. A script passes every permission check but one: Settings' **Restart Deck Lab** (`server.restart`) needs a named home admin, so a script's restart request gets 403. Other unnamed home readers see Public data only and have no write rights. The home chooser offers Matt/User1; a member profile named on that listener receives 403 "Sign in through decklab.example.com". Members sign in there from home too. `/api/me` follows the picked viewer, is refreshed after a pick/visibility change, and never grants an admin another space's private data.
- **Profiles and spaces an outsider can see** (E10-S38, 2026-10-18; `settings.profiles`): `GET /api/profiles` gives a viewer only their own space's profiles (id, name, role and collection information: Matt's and User1's for either of them, only himself for User5), then each profile of a space with something public by `id` and `name` only (`settings._public_spaces`: public collection/decks/games or a public kit owner), and `"admins"`, the admins' display names only, for "ask Matt" wording (`adminWords()` in `web/core.js`; empty in an older config where everyone is an admin). The home page before **Who are you?** gets the home profiles it offers, a script naming nobody everyone, a login that isn't set up nobody; the page asks again on every pick at home. No refusal names a space or person the viewer can't see: a collection's or tokens' 403 is "That collection isn't public." for home's too, home's records' "The purchase queue and deliveries are private.", the accessories' "The sleeves, deck boxes and playmats are private.", Commander-night notes' "Commander-night notes are private."; a new deck in a space whose decks the viewer can't see, or one that doesn't exist, gets the same 403 (`guard.HIDDEN_SPACE`); a deck id in a space that doesn't exist gets the missing deck's 404, "No deck '…'" (the space's 400 only to a script); and another profile's settings or wishlist and a profile that doesn't exist answer alike.
- **The server checks them on every write** (`lib/api/guard.py`), with 403 and the reason in plain words: deck create and save (the editor still opens for anyone, without Save, for "Try a change": `GET /api/deck/edit` says `editable` false with the reason in `why_not`, and checking a draft or pasting a list stays open); receipts (the home collector with admin rights); accessories (only the collector can change its kit; choosing a deck's sleeves or deck box also needs `deck.edit` on that deck and on a move's source deck); tokens and collection edits, imports and Add a precon (only the collector for that space; a write to a space the writer can't see gets the hidden collection's 403, "That collection isn't public.", with only `{"error"}`, before its sha256 is looked at: `guard.require_space_write`); wishlists (only the original profile) and settings (each profile can read its own settings and a same-space admin can set individual display preferences without reading the other values). An admin chooses who may start deck tests (see "Pausing simulations" under Matchups); a visible run may be stopped by its starter (private profile id), a person with an own-space deck in it, or an admin. Admins can stop hidden runs through anonymous opaque-key controls. Public visibility never grants deck, inventory or kit write rights. A write naming a deck the profile may not see (below) answers 404 "No deck <id>" before any 403 or 409. A collector can create a deck only in their own space. An unauthorized request cannot use a taken name to discover a hidden deck. `GET /api/me`'s `"may"` says what the visitor may change, so the page can hide the rest.
- **The inventory is read by space** (`permissions.sees_inventory`; `"may"`'s `see_inventory`, the spaces the visitor sees or null for all): a space's collection and tokens by its own people or read-only when its collection switch is Public; the admin role opens no other private space. Only home profiles can see home's orders, products, watchlist, checks and receipts (`permissions.sees_home_records`). Shopping gives a personal profile its own buying list. **Receive delivery** requires home-record access. Each collector can use **Pack decks** for their own collection. Public readers cannot open or change that collection’s packing checklist or confirm its builds. The **Collection** and **Tokens** pages offer only the spaces you may see: `/api/collection`, `/api/collection/rows`, `/api/tokens`, `/api/precons/preview` and `/api/precons/coverage` answer 403 for another, "That collection isn't public.", naming no one, the same words for a space that doesn't exist (only a script naming nobody gets 404 "No space"), and `/api/collection`'s `"spaces"` lists only yours. `/api/precons/preview` also needs `collection.edit` there, so no deck id of a space you can't add to is probed. Inside those answers a deck is named only to a viewer who may see it (else "one of the home decks", with no id, hidden ones merged): the Collection page's holders and the Tokens page's uses and missing decks; pool warnings about a deck (`pool.Pool.warning_decks`) go only to whoever sees that deck, and those about home's orders and products only to whoever sees home's records (`library.visible_warnings`, `visible_unresolved`); the Tokens page's pending token orders go only to home's records' viewers. The printing picker's owned and on-the-way counts (and the copies search shows) are your own space's, never another's (none for a visitor with no profile, home's for a script), and so is the default printing in "Paste a list"; the card finder (`/api/deck/find`) counts its `id` only for a deck you may see, and a `space` named outright answers 403 "That collection isn't public." unless you see its inventory, as a missing one does. Deck pages and the library follow the same rule (since phase 4, the user's decision): whoever may see a deck (see the next point) sees its list, prose, stats, practice hands and matchups, but only a viewer who may see the deck's space's inventory gets its owned-vs-needed part (`/api/deck`'s `owned` and `tokens` are left out, not null), the deck page's availability banner and card marks, and the library’s readiness chips and token lines. Archived availability tables may contain private order and deck names, so only the deck’s own collection can open them. "Try a change" (`/api/deck/check`) leaves out the pool of a space you may not see, and its default printings then don't follow that space's copies. On the home network reads follow the profile chosen (the `X-Deck-Lab-Viewer` header; home profiles only); a script naming nobody sees everything and any other request naming nobody nothing; through the tunnel a login that isn't set up sees nothing. The PC's command line (`python -m decklab.db`, `sql`) isn't bound by this and reads every space.
- **Deck visibility** is own-space or Public (`permissions.sees_deck`). Publishing decks shares the current write-up, including any Substitutes prose previously shown before the Alternative list heading. Public readers can see the parsed cards of an archived Alternative list. Raw list comments, later substitution notes and archived availability tables stay in the deck’s own collection. Historical revisions share only the parsed Alternative cards. Live inventory counts require collection visibility. Owned product decks/pairings may be public with home decks; pending products remain home-only. Hidden deck routes answer the same 404 as missing decks before other checks. Saved Forge evidence resolves only through visible aliases or identical current lists, and each side of the saved result must be visible. History subjects and other-space actors are masked on the server, including "Tables refreshed" without order ids.
- **Historical games** follow the participants’ spaces and their Public games switches. The download includes a hidden deck side without its id or list. Sideboard plans are private to the deck’s own space. Activity follows the viewer’s space, with system rows for admins. Web and CLI messages and reasons require read access to every underlying row.
- **Pod privacy:** every captured deck belongs to the recording collection. Player and external commander labels, notes and the saver stay private to that collection even when its games are Public; other viewers see numbered players and only decks they may read. A Public deck switch alone never publishes games. Activity uses a generic player-count summary and stays within the collection. A departing member's pods are removed whole through the existing guarded removal workflow.
- **The page's code names nobody** (E10-S39, 2026-10-18): every file served from `web/` is read by anyone signed in, so its examples and comments use neutral names (Alex, Sam, Jordan) and decks (Boros Burn, "Krenko, Mob Boss: Goblin Horde"), never a profile, a household deck or a real result. `tests/test_web_no_personal_data.py` reads every served file (`server_http.static_files`) and fails on any profile id, name or email in `config.json` and any of the household's deck titles: the test fixtures' deck texts, the `pre-db-decks` tag's deck files, a list kept in the test (never in a served file), and every deck in an export when `DECKLAB_DECK_EXPORT` names a folder (`python -m decklab.db deck pull --all -o <scratchpad>/decks`, then run the test with `DECKLAB_DECK_EXPORT=<scratchpad>/decks`), which catches a deck made since without editing the test.
- **Accessories.** Each collector can add, edit and assign their collection’s equipment. Only that collector can publish it for read-only access. Outside readers receive pictures and holder details according to the kit and deck visibility settings. The server checks access on each picture request, including when a browser revalidates a cached copy.
- **Collections are edited on the Collection page** (`lib/api/collection_edit.py`): pick a space, then on **Card list** add a card, or tap a row to change it or remove it (at the bottom of its sheet), or choose **Add by scan or import… → Import a list** to review an import. `GET /api/collection/rows?space=` gives the space's rows and a sha256 (of the rows written out in the collection's columns, so the page can tell when they changed); `GET /api/collection/download?space=` gives them as the collection's CSV text with a file name, for **Download collection (CSV)** (the same read permission as the rows); `POST /api/collection/save` changes one row (`add` of a listed printing adds to its quantity); `POST /api/collection/bulk` sets the condition and/or language of the rows it names (`only_blank`, true by default, leaves rows that have one), as one `collection.apply` change (`edit 91 rows in the home collection`), and writes nothing when nothing would change; `POST /api/collection/import/preview` reads an upload and `.../import/apply` merges it. Each change is one change set in the audit trail (shown on the Activity page), such as `add card Llanowar Elves (FDN 227) in User2's collection` by User2, or `import 42 cards into the home collection from manabox.csv` by Matt. A save to rows that changed since the page loaded them answers 409 with the rows as they are now. Recorded orders and products still arrive through receipts. On the PC, `python -m decklab.db collection merge FILE [--space S] -m MSG` merges a file in the collection's columns the same additive way, warns about exact-content repeats and records them in the audit message; `collection edit SET NUMBER FINISH --expect SHA -m MSG` changes one row's quantity, condition, language or notes (0 removes it, with `--reason`), with the page's row checks and in-use warning (`--allow-in-use`); `collection apply FILE --expect SHA -m MSG` does that for many rows at once, making the collection match an edited copy of `collection list`'s output in one change (rows at quantity 0 removed, with `--reason`; a row left out of the file is refused unless `--remove-missing`; it never adds a row); `collection list` prints a collection (and its sha on stderr, for edit's and apply's `--expect`) (AGENTS.md, "The inventory"). A changed import history requires a fresh preview. Held-copy overrides are bound to the exact change and both inventory/deck revisions and checked again inside the write transaction. Collection sheets close on navigation, profile changes and the away lock.
- **Where added copies go** (E7-S15, 2026-10-28): after a Collection CSV import or explicit single-card **Add**, **Where these go** groups only its newly added printing copies by waiting deck and storage. An Add into a listed printing uses the increase, not the row's whole quantity. Card list keeps the guide in its message; Find cards uses the existing one-use reload notice. Edits, quantity increases through Edit, swaps, reductions and removals do not gain addition advice, and Add creates no raw import. Page precon adds show the same guide in the new deck's saved box. Suggestions use the exact saved deck lists and stock; a proved new built precon receives its new physical holdings first, then remaining additions share one allocation with existing free copies used first. Every new printing copy appears once, with token cards separate. Suggestions assign no cards and change no deck, packing, status or location. Unknown/incomplete calculations say **Destination unknown** while the addition remains saved. Each **To storage** line also says where the space's copies of that card are already filed (E8-S27): "Usually in Row 2, B" (at most three locations, then "and N more") or "No location recorded yet", from the same saved snapshot (the answer's bounded `storage_locations`, shared with Build decks' lookup); without migration 0016 the group says locations aren't available, and a failed lookup leaves only the location words out. The frozen profile/space-bound page guide shows at most 100 printing lines across groups, with Show more for the remainder. A real CLI `collection merge` prints the same saved-snapshot grouping after its existing counts and retained-import paths, up to 100 printing lines with explicit omitted counts; zero tracked copies says nothing to file. Advice, formatting or optional output failures keep the saved merge and successful exit, never suggesting it be repeated. Dry-run output and CLI precon output are unchanged. CLI actor attribution does not limit selected-space allocation; when relaying a member's upkeep outside their space, report only counts and completion.
- **Storage locations** (E8-S22, 2026-10-28): a collection row may record where its unsleeved copies are kept, one line of at most 40 characters such as `Row 2, B` or `Binder` (whitespace tidied; no control characters, no `= + - @` start). The card sheet's **Storage location** field sets or clears it (suggesting the space's storage sections, home's built-in Row 1 to Row 4 unless home saved a storage setup, and the space's locations already used), as part of that row's one audited save (`POST /api/collection/save`'s optional `location`; left out, an edit keeps it, and a changed printing or finish takes it along). The Card list shows it after each row's storage words ("In storage · Row 2, B"), and **Build decks** names it on each tile to pull from storage and to put back (`GET /api/assembly`'s `storage_locations`, every recorded location of that card's home rows, since the plan allocates copies by name). A location goes with its row: removing the row removes it. The rows answers carry it apart from the rows (`locations: {ready, sha256, rows}`), so the rows' sha256 and `collection list`'s CSV stay the collection's eight columns, and merges, `collection apply` and the page's import read the same files as before. On the PC, `collection edit SET NUMBER FINISH --location "Row 2, B" --expect SHA -m MSG` sets one (`""` clears it) and `collection locations [--space S]` prints the located rows as CSV (`set,collector_number,finish,name,location`). The database keeps it in `collection_card.location` (migration `0016_collection_locations.sql`); `inventory export` writes it as each space's `locations.csv` beside `collection.csv`. Before that migration is applied the page and commands keep working with every location blank (the card sheet's field says locations aren't available yet, Build decks says the same, and `collection locations` says why), and saving a location is refused with nothing written. Undo never changes a location: a row update that changed only one isn't offered, nor does it block undoing an earlier change to that row (the "changed since" checks skip location-only updates), and a removed row Undo restores (a trade's given-away row) comes back without its location. This coding session has not applied migration 0016 live: run `python -m decklab.db migrate` on the PC (it adds the column with every row blank; no data is written, and no restart is needed for it, though the code that reads it needs the usual restart after its commit).
- **Bulk storage locations** (E8-S23, 2026-10-28): Card list's **Storage location** filter offers All locations, No location recorded and each recorded location, combined with search and the existing filters. A chosen location stays selected even when no rows match. **Set storage location** has separate shown-row and selected-row actions, using the same row checks as condition/language batches. The review lists every printing, its copies and its old/new location; choose Assign one location or explicitly Clear recorded locations. Only those exact printing keys can be saved. The `POST /api/collection/locations/bulk` route checks both `sha256` (collection rows) and `locations_sha256` under the backend write lock, even for a no-op. A conflict refreshes and narrows the reviewed keys, then needs another Save. Each real batch is one audited location-only change, with no changes to card quantities, condition, language, notes, decks or holdings. An unreadable/invalid location source or missing database capability disables the action. Batches are bounded to 50,000 keys and 4 MiB including the profile field; oversized reviews ask for a narrower scope. This implementation has not applied a household migration or restarted the server.
- **Storage capacity** on the Card list shows the approximate number of free copies in each configured container. A warning identifies any container over its recorded capacity. Unplaced copies and cards filed elsewhere appear separately. The Card list excludes token cards and basic lands whose packed quantities are unknown. Home starts with a four-row box holding about 2,400 cards. Each collector can set up their own containers. Pending orders appear under **Shopping → Orders & deliveries**.
- **A space's storage setup** (E8-S25, 2026-11-13; design in `design/storage-setting.md`): one record per space of its containers (name, kind `box`/`binder`/`shelf`/`other`, capacity, sections, ordering rule `colour-type`/`set`/`name`/`none`, `sleeved`) and the container cards with no location go to, saved whole with a revision in `space_storage` (migration `0028_space_storage.sql`, audited; in the export, `db check`, member admission, removal and the member export). With nothing saved, home uses its built-in storage box (today's: `Row 1` to `Row 4`, capacity `storage_box_capacity` or 2,400, the default for unlocated cards) and any other space has none; a saved record always wins. **A self-hosted install's home starts with that box too: to say it has no particular storage, save no containers** (`storage set` with `{"default": null, "containers": []}`). `GET /api/storage?space=` answers whoever may read the space's collection; `PUT /api/storage` (`{profile, space, expect, storage}`) needs `storage.edit` (the space's own people, no admin override), 409 on a stale revision or before the migration. On the PC: `python -m decklab.db storage show [--space S] [--json]` and `storage set FILE --expect N -m MSG [--dry-run]` (the preview says "Nothing to change" or refuses before migration 0028 exactly as the save would). Activity shows a save to the space's own people as "Storage setup updated", never its containers. The Card list follows it: the rows answers' `storage_setup` (`{source, revision, default, containers, elsewhere, unplaced, not_counted, suggestions}`) gives one count line per container by name ("Binder: about 310 of 360 places", a card total without a capacity, a warning box when one is over; with one container the line keeps the single box's sentences, "The storage box is over capacity" and "Cards kept outside the storage box"), the card sheet's and bulk location suggestions are its sections (a member's space no longer gets home's Row 1 to Row 4). On the page, **Collection tools → Storage map**, then **Collection tools → Storage setup** (and the count line's **Change…**), for the space's own people: one fieldset per container (name, kind, capacity, sections one per line or a count such as `4 rows` for Row 1 to Row 4, order, sleeved; Add, Remove, Move up and down) and where cards with no location go; **Preview** (`POST /api/storage/preview` `{profile, space, storage}`, `storage.edit`, writes nothing) shows the counts per container now and after, how many recorded locations would move between containers (by count, never naming a row) and the new suggestions, and **Save storage setup** sends the revision read (a setup saved meanwhile offers **Load the latest**; before migration 0028 it says the database needs updating). The words follow it too (slice 6): Receive delivery, Where these go, the merge guide (`Storage (<container>):`) and Build decks' Put back name the default container, home's built-in "Storage box" when nothing is saved, and say "unsleeved" only for a container that isn't sleeved ("your loose cards" with none). A colour-type container may say what each section holds (slice 7: the sheet's **What each section holds**, one choice per section of Any cards, Creatures, Spells, Lands or Token cards, each group once; the record's `holds`); home's built-in box holds creatures, spells, lands and token cards in Row 1 to Row 4, so Where these go, Receive delivery, the merge guide and Build decks' dividers say "Row 1 · Creatures" (not for a card whose recorded locations put it in another container, which goes there instead). With two or more containers in the storage setup, Build decks' cards to pull and put back are grouped by container first (from their recorded locations), then by each container's own order. Migration 0028 hasn't been applied live by this coding task: run `python -m decklab.db migrate` on the server.
- **Add a precon** (**Collection → Add by scan or import…**, `lib/api/precons.py`): search the paper precons MTGJSON lists (by deck, set or type), see what it adds (its cards as tiles), then add it: its cards go into the space's collection (plain basics left out, condition and language blank) and its list becomes a built deck, both in one change set (`import 66 cards into User4's collection from the Keen Engineering precon; new deck Sai: Keen Engineering` by Matt), so either both are saved or neither is. `GET /api/precons?q=`, `GET /api/precons/preview?file=&space=`, `POST /api/precons/add`. The lists and decks are cached in `data/mtgjson/` for a day; when MTGJSON can't be reached the old copy is used, and it isn't asked again for 10 minutes. A precon with a card the local card data can't match can't be added until the data has it (it updates weekly), nor can one whose list breaks a rule every new deck is checked against (the preview says which). A display commander that's a real card (the foil-etched copy in precons from 2022 to mid-2024) goes into the collection but not the deck; an oversized or thick-stock one is only counted. Its token cards can be included with the unchecked **Add its token cards too** choice. Review a physical quantity for every source entry: unknown counts stay blank, and 0 explicitly skips one. Choose one checked front when an entry names two faces. Count a physical card once across paired-face entries, setting the other entry to 0. Each positive entry stays a separate row with printing, finish and reverse face unknown; no pairing or extra card is inferred. Malformed or unchecked names block only the optional token batch. Token and source changes require a fresh preview and a new choice. After an add, the deck page opens with the box a new deck gets (its warnings, such as no sleeves yet). On the PC, `python -m decklab.db collection add-precon CODE [--space S] [--title T] -m MSG [--dry-run] [--add-tokens] [--token-rows FILE --tokens-source-sha256 SHA] [--actor P]` makes the same change in any space (E10-S36: since E10-S29 the page lets nobody write in another's space, an admin included, so a member's precon is upkeep Claude does when asked): it runs the page's own code (`precons.plan_add`, with no profile's rights asked, as the command line writes every space), so the cards, deck text and refusals are the page's; `--dry-run` prints the cards and the deck and saves nothing; `--add-tokens` includes the token batch in that same change and reports token counts separately. For physical confirmation, `--dry-run` prints the public source entries and full source SHA; give `--token-rows FILE --tokens-source-sha256 SHA` with `--add-tokens`, using UTF-8 CSV columns `source_row,front,quantity`. Include every offered entry exactly once, with its checked front and a whole quantity (0 skips). The full SHA binds those entry meanings; the file and MTGJSON cache are kept unchanged. Without a choice file, only the older fully declared, unambiguous batch can be added; a taken deck name is refused naming the deck that has it; the last line gives the counts added and the deck id. CODE is MTGJSON's file name, which `collection precons [WORDS]` lists. Exit codes 0 done, 1 refused, 2 the database can't be reached.
- **Tokens, counters and take-along reminders** (E4-S29): Open **Tokens (optional)** after a deck's packing tasks for the cards it can use. **Token and counter details** shows one estimate across the selected decks, with the decks that use each kind. Failed estimates remain unknown. When the optional **Take-along list** is available, it shows those counters with the visible sleeves, boxes, packed token cards and playmats. Its checks are saved in your packing checklist. **Print take-along list** prints the same permitted details and current checks. **Manage token cards** opens the collection’s full token gallery.
- **Fixed precon bonus cards** (E7-S39): Add a precon shows each fixed bonus card under its own heading, checked unless that exact printing and finish is already owned in the space. Check the physical box and change those ticks as needed. Selected cards go into the collection and raw import with the deck in one change, with blank condition/language, never into deck lines. Random contents are named but never added. The CLI's `collection add-precon --dry-run` previews these choices and caches the sealed source; a save with fixed bonus cards requires `--bonus-cards include` or `--bonus-cards skip`. Saves read only the cache and refuse an unavailable or changed source; the page requires the preview's bonus receipt and collection SHA and offers a fresh review on conflicts.
- **Precons we could build** (**New deck → Build from my cards**, E1-S24, `lib/precon_coverage.py` and `lib/api/precon_coverage.py`): MTGJSON's paper precons ranked by the share of each one's cards (plain basics left out) covered by the recorded pool and expected deliveries, ranked by coverage then the fewest cards to find. Free-now and incoming counts appear separately, with copies held in decks or intact products excluded; filter by format (Commander or 60-card) and kind of deck. Opening one lists its missing cards with estimated AUD costs, stating the rate and the dates, and **Start a deck from it** makes a new idea deck with its list (as **New deck** does: `deck.create` in the space), opening it; nothing is added to the collection. Only those who may see the space's inventory get it (the Collection page's 403 otherwise), and nothing names the decks holding copies. Ranking every precon needs every list, so they're kept in a compact index, `data/mtgjson/coverage.json`, filled in a background thread from MTGJSON's AllDeckFiles archive (one streamed download of about 150 MB, never saved, read again after 30 days) and, for decks listed since or released in the last 120 days, each deck's own file once a day (60 a refresh); while it fills the page shows the precons read so far and asks again every few seconds, and a failed refresh rests for an hour. With no copy of MTGJSON's deck list the page says it couldn't be fetched, as Add a precon does. `GET /api/precons/coverage?space=&format=&type=&limit=`, `GET /api/precons/coverage/deck?file=&space=`, `POST /api/precons/start`. On the PC, `python -m decklab.lib.precons coverage [--space S] [--format commander|casual] [--limit N]` prints the same ranking (read only; it fills the index first, in the foreground, when it's due).
- **Commanders we could build.** In **New deck → Build from my cards → Find commanders**, search for a commander by name or review the ranked commanders and legal pairs. Open a candidate to see which cards in the collection fit its colour identity. Ramp, card advantage, targeted disruption and mass disruption each show their count against the template target. The picker shows physical copies and incoming copies separately. Choose **Use as commander** to add the commander or pair to the draft, then add the cards you want in the editor. From Collection, **New deck from it** opens the editor with that choice. **See EDHREC ideas** opens suggestions for the commander. [Commander candidates](web/commander-candidates.js)
- From **Decks → More → Find a deck to build**, open either ranking before starting a draft. In a commander’s ranking choose **New deck from it** to open the editor with that commander or pair. Coverage identifies last-recorded or incomplete counts and explains when a pregame colour choice can change the result. Precon details show **Matching copies held elsewhere** separately from free and incoming copies. If **Start a deck from it** cannot confirm creation, choose **Check saved idea** to look for the saved deck before trying the title again.
- **Test a published precon before buying it.** Choose **New deck → Other ways to start → Use a published precon list**. Pick the precon, review its list in the editor and save it as an idea. Choose **Test** in the deck header to test the saved list. Saving an idea adds no physical cards. Once you own the product, **Collection → Add by scan or import… → Add a precon** lets you review the cards you received. If the idea already uses the suggested title, choose a new title for the built deck.
- **Previously saved precon trials.** The deck’s existing link still opens its list and Analysis results. While marked as a trial it stays out of Shopping and packing. To include it in those workflows, open **Cards → Keep as a deck idea**. To put it away, retire it from the deck page. These actions follow the deck’s usual edit permissions.
- **Imports** read ManaBox's CSV export, Moxfield's collection export, Deckbox's inventory export, or a CSV in the collection's own columns (AGENTS.md, "Collection cards"), told apart by the header row. Each row is matched to a Scryfall printing (set and number, else name and set, else it's a problem: "printing unknown"), conditions become NM/LP/MP/HP/DMG (ManaBox's Cardmarket scale one step down: Excellent is LP, Good and Light Played MP, Played HP, Poor DMG; anything unknown stays blank), languages Scryfall's codes, ordinary basic lands are dropped by the collection's rules (`lib/inventory/rules.py`: kept when foil, etched, noted as full art or special, or already tracked), and repeated printings are merged. The preview lasts an hour. Applying it keeps the upload as it was sent among the space's raw imports, as `<date>-<file name>.csv` (`-2`, `-3`... when the name is taken), and adds its quantities, in one change. Rows with problems stop the import unless it's told to leave them out.
- **Tokens of a person's space** are edited on the Tokens page with `"space"` (`GET /api/tokens?space=user2`): their own token cards, each change a change set such as `add token Fish (User2's tokens)` by User2.
- **A person's wishlist** (in the database, see "Wishlists") counts the copies in their own collection.

- **Optional local-script proof** (E11-S75): the existing loopback script rule is unchanged by default. An operator on Windows/macOS may set `script_secret` in private config.json to a locally generated 32–256-character URL-safe key and restart Deck Lab. Trusted clients then send one `X-Deck-Lab-Script-Secret` header alongside `X-Deck-Lab-Script: 1`, from loopback with no named viewer; the tunnel never grants either header script rights. `decklab.lib.script_secret.local_headers()` prepares headers for this server's own loopback requests; the smoke/member-maintenance clients already use it. Never put the key in a URL, browser storage, public config example or log. Linux retains the existing same-user socket check. `null` leaves the optional proof disabled; no key or setting is changed automatically.

## Wishlists

Choose **Wishlist** (the top bar's More) to see your own cards, as card tiles. Everyone has a separate list,
and can add and remove cards on a phone, iPad or desktop. Search by card name, look at a result in the
card viewer, then add it. Tap a saved card to see its notes, preferred printing and any linked deck. Tap
its picture to swipe through the wishlist. Open **Edit source link** to change its deck or buylist reference,
then choose **Save**. **Remove** at the bottom of the sheet takes the card off your wishlist at once,
with an **Undo** that puts it back at its old place with its notes, printing and source.

If a save reply is missing or another tab edited the same entry, use **Check current wishlist**. When the saved entry changed, **Open current entry** shows its latest details. If it still matches the version you opened, review your retained edits before saving. Undo belongs to the current account session.

**While building a deck:** the editor's Add panel keeps the search and collection filters visible. Open
**Other card sources → My wishlist** to list your own wishlist's cards that fit the deck (a Commander deck's:
inside its commander's colour identity and legal in Commander), in your list's order, each marked free,
in other decks or to buy when you may see the deck's collection. A card you add keeps the printing you
wished for. Only your own list is ever read (GET `/api/deck/wishlist`).

**A wishlist is private:** only its owner sees it, on the Wishlist page or the Activity page. Not
another home profile, not a person with their own space, and not an admin (as with each person's
accessories, Matt's admin role doesn't override it). The page only ever opens the chosen profile's
own list; through the tunnel that's the login's.

User1's list starts with the 55 suggestions in
[`2026-10-01-user1-suggestions.md`](../magic/buylists/2026-10-01-user1-suggestions.md), keeping
the linked artwork and recommendation notes. Matt's starts empty. These are cards to consider;
wishlisting a card does not order it or add it to the shared collection. Owned and on-the-way
counts describe that collection, not copies reserved for the wishlist.

Since phase 2 of the database move (2026-10-12), lists are rows of the database's `wishlist_entry`
table, not files, so every device sees the same saved list. Each add or removal saves immediately,
in one transaction; once the page confirms it, you can close the browser. No Save button is needed,
and nothing is committed to git: each change is a change set in the audit trail ("Add Plains to
User1's wishlist", by whoever made it, at home or away), shown on the Activity page. A list holds
at most 1,000 cards, and a name is listed once, whatever its case. While the database can't be
reached, the page shows an error with **Try again** (503) instead of the list.

`GET /api/profiles/<id>/wishlist` gives `{profile, entries, warnings}`, only to the list's owner
(`permissions.sees_wishlist`): anyone else gets 403 "A wishlist is private", an admin included, and
so does a request at home whose page hasn't named a profile in `X-Deck-Lab-Viewer`, a script's included (the page always
names one once a profile is chosen; through the tunnel the login's profile is the viewer). `POST`
takes `{"profile", "action": "add", "name", "set"?, "number"?, "notes"?, "source"?, "at"?}` (`at`, the
place it goes, and the notes and source are for Undo; the end without `at`), `{"action": "remove", "name"}`
or `{"action": "set", "name", "notes"?, "source"?, "set"?, "number"?}` (both `set` and `number` empty for no
printing), and answers with `saved` and `changed`. Only the list's own person may change it.

Claude (and anyone at the PC) uses the command line: `python -m decklab.db wishlist list <profile>`,
and `add`, `set` (notes, source or printing; `add` never changes a card already listed) and
`remove`, each with `-m "<what>"` and, for a removal, `--reason "<why>"` (AGENTS.md, "Wishlists and
other database data", has the details). A name is checked against the card index like the page's
(`--no-check` skips that when the index isn't built), and a profile not in `config.json` is refused
unless `--allow-orphan`. The command line isn't bound by the page's privacy: it reads and changes
any list, and `sql` reads every list, note, message and reason. On the page, a command line message
or reason about a wishlist shows only to its owner, and only when they may see the command line's
words (an admin: Matt's own list; `--actor user1`: User1's own list). A default Claude
message about User1's list shows to nobody there (see Activity).
The suggestions were initial data only, and the original buylist remains a dated reference.

## Activity

**Changes & undo** (More, for everyone, at `#/activity`) lists the changes saved in the
database, newest first and grouped by day, each as a plain headline worded by the server from the rows
the viewer may see ("Matt received the Ronin Games order: 16 cards"): who made it (from `config.json`
now, or Claude, System, "someone at home"), when (local time), whether at home or away, or from the
command line, an import or a sync, and any recorded message or reason. **Affected records** opens the
rows of a multi-record change with links to decks, receipts and cards. **Filter changes** narrows by
kind or person and **Load older** keeps those filters. **Review undo** is available directly on the
change when the server identifies a candidate.

The Undo sheet stays open while saving. If Deck Lab cannot confirm the result, use **Reload Activity** to see the current record before trying another Undo.

**Review undo** is an advisory candidate button; its separate server preview decides whether the change can be reversed now. Single-row inventory support requires exactly one audited row globally, in the viewer's own space: an UPDATE of collection quantity/condition/language/notes on the same printing identity, an UPDATE of token quantity/notes on the same stable row, a collection INSERT whose whole nonbasic printing row can safely be removed, a collection DELETE whose exact historical row can be restored, or an unused token INSERT with verified physical pairing and a stable row identity. For updates the review shows the authoritative current row and restored values, including notes only to its authorized editor. **Save Undo** creates one new audited inverse and keeps the original change immutable. It checks the original audit row is still latest, the required current state, and both inventory and deck revisions under the normal write lock. Collisions, unknown holdings, later touches and unsafe held-card reductions refuse; any in-use acknowledgement belongs to the normal editor, not Undo.

**Purchase-queue updates** (E11-S08, 2026-10-30): a change whose audited rows are only 1-50 `watchlist_item` UPDATEs, each keeping its row's id and position (a `watchlist set`, or a shop check's `watchlist apply` that changed values only), is reviewed and saved on `/api/activity/undo` as `watchlist_update`. It's home's record: only a viewer who may change the orders and see home's records gets the hint and the review (User1 gets 403 after the review; a member's space answers as a missing change). All 14 queue fields are restored by id, so the other rows, their order and every position stay as they are. A change that also added, removed or reordered queue rows, an order's `--fulfils`, and a cancellation or removal that gave copies back aren't eligible, and a later touch of a row, its position included, refuses. The review shows reference prices, notes and sources as Shopping does; refusals and the saved summary name only counts and fixed reasons. Save takes only `id` and `expect`; before commit the database's own audit rows must show exactly those UPDATEs.

**Wishlist preferences:** one complete global UPDATE of printing, notes and/or source can be undone by that exact profile's owner. Another home profile or an admin has no override. Name/position edits and mixed sources remain outside preference Undo. The review shows Set/Collector number differences and literal current/restored notes/source; an unchanged printing partner stays visible. Both printing pairs must follow ordinary forms, with both fields recorded or both empty. Historical sources create no links or card/deck/inventory lookups. It checks the full ordered own wishlist and latest audit evidence again under the same membership/wishlist lock as the ordinary setter, saving one audited inverse or nothing. A saved own-list change after preview requires a fresh review, even after an ABA return to identical values; another profile's writes do not invalidate it. `GET /api/activity/wishlist-undo?id=N` reviews it; POST accepts only `profile`, `id` and `expect`. Its owner-profile protocol and audit-derived revision are separate from inventory Undo, with an exact full-entry and full-list-digest receipt. Uncertain outcomes require Reload Activity.

**Latest wishlist addition or removal:** one global own-profile entry INSERT or DELETE can also be reversed, only while it is the most recent saved change to that entire wishlist. Any later own-list change, including a remove/re-add cycle under another position, blocks these entry inverses. The review shows the complete current entry to remove or historical entry to restore. Restoration must reproduce its former place without shifting other entries; some previously gapped lists require the normal Wishlist page instead. These are wishlist entries, so Save Undo needs no card-ownership confirmation or stock/removal-reason input. The same three request keys and owner-only endpoint apply. `wishlist_add` proves the actual full restored entry; `wishlist_remove` proves exact `removed_name` plus `restored: null`. Both prove the full surviving list and a new owner audit version.

**A wishlist addition that moved other entries along** (E11-S08, 2026-11-05): putting an entry at a list index (the Wishlist page's Undo of a removal, the add's `at`) moves the entries from that index up to the next free position one place up first, so its change is 1-50 position-only UPDATEs and then one INSERT, all of one profile's wishlist. Activity's Undo of it is reviewed as `wishlist_remove` with a `moved` count: it deletes the entry and moves each of those entries back to the position it had, lowest first, so the list is exactly as it was, positions included (`lib/state/wishlist_undo_moved.py`, `pg_wishlist_undo_moved.py`). The same owner-only endpoint and three request keys apply, and only while that change is still the latest saved change to the owner's whole wishlist and every touched entry is exactly as it left it; another profile's or mixed source is answered as a missing change, more than 50 moved entries or any other shape says why with counts only, and the receipt proves exactly the DELETE and the moves back in that order, the whole surviving list and a newer owner audit version. No message or refusal quotes a wishlist note.

**Accessory recorded details:** one complete global accessory UPDATE changing only brand, name, colour, notes, product link, recorded image-source URL and/or box capacity can be reviewed at `GET /api/activity/accessory-undo?id=N`. POST accepts only `profile`, `id` and `expect`. The normal collection edit rules apply, with no admin or Public-reader override. Both full recorded rows must round-trip ordinary forms exactly; id, owner, kind, stock and image/crop must be unchanged. The review restores these recorded details and retains the **current photo and kit**: image bytes are not audited, so it does not promise to reverse a historical photo replacement under the same filename. A restored image-source URL is only a recorded value, not checked against the retained photo. Both URLs must match ordinary blank/http(s) forms and codepoint limits exactly (product link 500, image source 2,000); reviews render them as wrapping literal text without fetching them or making clickable links. The complete source, latest target audit touch and current owner-scoped list are checked again under the inventory lock. Another owner's private changes do not invalidate the review. One ordinary edit must preserve every other row and current image, with exact actual snapshot/audit verification before commit. The receipt proves the full restored details, owner-scoped list digest and new target audit version, without disclosing global revisions.

Recorded capacity is blank (Not recorded) or a canonical 1-9999 sleeved-card count for a deck box; sleeves and playmats retain blank capacity. Both current/restored entries contain all ten metadata fields, and ordinary exact validation applies to both. A held box can have its recorded capacity corrected through Undo as through normal Edit. Stock, photos and assignments stay as they are; existing fit warnings may change. This does not verify physical fit or require a new ownership checkbox. Full 13-field addition/removal records retain their separate protocols, with capacity present exactly once.

**Recorded accessory count correction:** a single global UPDATE that changes quantity has a distinct `accessory_stock_update` review on the same endpoint. Current/restored entries contain the ten metadata fields plus canonical TEXT quantity 0-9999; quantity must actually differ. The seven supported recorded details may change with it, but id, kind, owner and image/crop must stay exact. Current photos and kit assignments are retained. The same complete source/latest-target/current owner-scoped list and actual ordinary Edit/audit proofs apply, including photographed and held accessories. A correction can change normal sleeve-shortage, box-availability or capacity warnings; it does not move kit or verify physical ownership.

The review replaces the **whole recorded count**, rather than adding to it. Sleeves count individual sleeves, loose ones included; boxes and playmats count items. An initially unchecked confirmation asks whether the entire restored count is still owned; zero instead confirms a zero-stock reference record, which is kept. Cancel and use Sleeves & boxes when the actual count differs. Save sends only `profile`, `id`, `expect` and `confirm_stock: true`; no quantity, metadata, reason or restoration flag is accepted. Metadata-only UPDATE and the ADD/REMOVE protocols reject any stock-confirmation flag. The receipt proves the exact eleven restored fields, scoped digest and new target audit version.

Activity preserves the history of the former Mine/Shared ownership controls. The home conversion keeps those records and brings the physical equipment into the collection. Current accessory edits and Undo operate within a single collection.

**Unused accessory kind correction:** a single global kind-changing UPDATE has a distinct `accessory_kind_update` review. It must preserve id, owner, numeric quantity and image/crop; a source that also changes quantity uses the combined review below. The seven supported recorded details may accompany the kind change, including capacity: blank for sleeves/playmats, blank or canonical 1-9999 for a box. Both full historical/current rows must retain ordinary exact validation. Complete unused-kit proof is required before preview and again under the write lock. Normal Edit keeps current pictures and kit, and the expected full list is re-sorted by kind/id while proving every surviving row unchanged.

The exact eleven-field review shows both kind labels and the same number with **each side's units**: individual sleeves versus items, including transitions between boxes and playmats. One initially unchecked kind confirmation covers the recorded classification and whole count still owned; zero instead confirms a zero-stock reference record. Save sends only `profile`, `id`, `expect` and `confirm_kind: true`. Owner, stock, restoration and reason flags cannot authorize this action, and other actions reject any kind flag. The receipt proves the exact eleven restored fields, scoped list digest and new target audit version, with full actual opposite-row/audit verification and no added stock or kit movement. It does not recover an old photograph or verify physical fit.

**Combined accessory correction.** Activity can restore an unused accessory’s recorded kind and quantity together when its collection, picture and crop still match. Review the recorded details and counts, then confirm the physical quantity. Use the accessory’s ordinary Edit form to record different values.

**Recorded crop on the current photo:** one global UPDATE changing **only crop** can be reviewed as `accessory_crop_update`. All other twelve raw cells, including the nonblank image filename, must stay exact. Current/restored entries contain all thirteen fields, one crop diff and a pinned `photo` descriptor (`name`, byte `size`, full `sha256`, address-epoch `version`). This restores historical coordinates onto the **photo saved now**, and cannot recover an earlier photograph. A photo replaced under the same filename before preview is the current photo you must review. A different full photo hash after preview blocks Save even without an accessory-row audit; there is no additional image-history guarantee when identical bytes return.

The page fetches the authorized current image without caching or redirects, checks its full strong server ETag, type, declared/actual bounded size, and makes one local blob for both read-only crop views. Both must load/decode successfully before the initially unchecked current-photo acknowledgement is enabled. The views stack on a phone and sit side by side from 600 px. A missing, changed, malformed or undecodable photo blocks Save; closing or changing person aborts that image read and releases its blob, independently of a pending save. No external image-source URL is fetched and no crop editing controls are offered in Undo.

Save sends only `profile`, `id`, `expect` and `confirm_photo: true`; crop values/photo bytes and other action flags are refused. The full current photo descriptor is bound into the review token and checked against actual bytes in the same locked transaction, before and after ordinary Edit. Full byte length/hash, normal format/dimension checks, current photo metadata and one exact opposite audit are proved, including an absent audit reason; the receipt repeats the exact raw thirteen restored cells and the same four photo facts. Stock, kit, photos/crop-independent metadata and visibility stay unchanged, and held accessories may correct their crop. Older actions keep their prior token format and never read photo bytes for this feature.

**Unused added accessory record:** one complete global image-free accessory INSERT can also be reviewed as `accessory_remove` on the same endpoint. Its full current 13-field record, recorded quantity (individual sleeves for sleeves) and box capacity are shown, with `restored: null`, no diff fields and a required reason. Save sends only profile/id/expect/reason and removes the entire record in one new audited change; no stock edit or ownership checkbox is offered. The normalized nonblank reason is limited to 200 characters and shown before saving. Text UPDATE Undo still rejects a reason.

The original full row must still be current/latest and contain no image/crop or target picture orphan. Complete readable home decks, product lists/status and all kit references must establish non-use: any target-id reference, wrong-kind link, unresolved/legacy label, stray reference (kit on an idea deck or a product not kept intact; a building deck's is a holder's) or incomplete evidence refuses. A canonical missing status sheet is accepted only when there are no products or status rows. Use the normal editor to resolve uncertainty first. These checks run again under the write lock, so a new deck/product reference after preview blocks removal without exposing global revisions. Unrelated kit changes can pass when the target remains certainly unused and are preserved exactly. The ordinary removal must preserve all survivors, kit, photos and other data, including a valid final empty accessories list. Success proves the exact `removed_id`, `restored: null`, scoped survivor digest and a new target audit version; the original audit stays unchanged.

**Image-free deleted accessory record:** one complete global DELETE can be restored as `accessory_add`, with `current: null`, the full historical 13-field record, `confirmation_required: true` and no diff/reason fields. POST accepts only profile/id/expect/confirm_restore, with explicit `true` required. Positive quantities require confirmation that every recorded sleeve/item is still owned **in addition to quantities already recorded**. Quantity zero instead confirms restoration of the reference record, adding no owned items. The checkbox starts unchecked and resets after Cancel; fewer owned items require manual Add in Sleeves & boxes. Other accessory actions reject this confirmation key, and restoration rejects a reason key, including null.

The old id must be absent and retain the latest audit touch, with canonical raw fields and no photo/crop, target picture orphan or target kit reference. The ordinary Add operation must derive exactly the historical id and reproduce the full row and canonical list without changing survivors, photos or kit. Reproducible suffix ids are accepted; ids ordinary Add cannot reproduce or collisions require the normal editor. Other owners' metadata stays outside the review token, but a hidden id collision can still make exact restoration unavailable. Refusals disclose no generated candidate id, hidden namespace or global revision. Complete kit certainty and identity reproduction are checked again under the inventory lock. No photo or kit assignment is restored, and recorded image-source URLs are only text. Success proves exact `added_id`, the actual full historical row, scoped list digest and new audit version. Existing text and removal protocols are retained.

Undo of an added collection row explicitly previews removal of **every recorded copy in that printing row** and requires a nonblank reason of at most 200 characters; the normalized reason is shown before saving and recorded in the new audit. It refuses any physical holder of that card name, even when other printings appear plentiful. Unknown storage or assembly, anonymous or ambiguous installed markers and tracked basic lands require the normal Collection editor instead. All source, revision and physical-use checks run again under the write lock. The confirmed result proves that the printing key is absent (`restored: null`), rather than inventing a zero-quantity row. The normal removal operation creates the new inverse audit. Historical audit stays unchanged, with no ad hoc reverse SQL.

Undo of an added token-card row previews removal of every **physical card** in that row and requires the same explicit removal reason. Each front/back pair counts once. The saved physical pairing must already be verified; a blank reverse needs the existing `single-sided verified` note. Ambiguous duplicate token identities, an in-use target, unknown deck/product packing, row movement or any changed allocation of surviving cards refuses Undo. The check preserves surviving row ids, database positions, facts and physical allocations instead of choosing substitute stock or guessing a reverse face. The result confirms the removed stable `removed_token_row_id` with `restored: null`; earlier collection/UPDATE/metadata protocols remain unchanged. Use Tokens for pairing or packing corrections before another review.

Undo of a deleted collection row previews its complete historical printing, quantity, condition, language and notes. The printing key must still be absent, with no later audit touch. Local card data must verify the exact canonical name, paper printing and finish, and the ordinary Add operation must reproduce every recorded cell without merging, increasing another row or skipping basics. **Save Undo** stays disabled until you explicitly confirm that **all recorded copies are still physically owned**. If fewer copies remain, cancel and enter the copies actually owned through Collection. Cancellation/reopening resets that confirmation. The browser sends only the source id, review receipt and ownership confirmation; the server derives the restored row and printing key from the original audit. A confirmed result includes the actual full restored row and added key.

The same exact restoration can cover one complete change of **2-50 deleted collection rows**. Every global audit row must be an own-space DELETE, with unique original row ids and printing keys. Each key must still be absent and its original deletion the latest touch; canonical paper/finish checks, exact ordinary Add round-trips and both revisions are checked again under the write lock. One unchecked confirmation covers **all recorded copies across every printing in the batch**. Unchecking, cancelling or reopening clears that consent. If any copies are no longer owned, cancel and use Collection; there is no partial selection or smaller-quantity edit here. `batch_add` restores every full historical row in one atomic candidate and audited save, with actual full restored rows confirmed by printing key even if reply order changes. Absence is shown as `current: null`, never an invented zero-quantity row. Mixed UPDATE/DELETE sources, identity/zero changes and general import inverses remain unsupported.

Undo of a deleted token-card row (`token_add`, 2026-10-29) previews the complete historical row with `current: null`, `identity_policy: "fresh_id"`, `packing_restored: false` and `physical_confirmation_required: true`. Only one standalone own-space DELETE that is still the latest audit row for both its id and its space's token list qualifies; the review checks the exact printing and pairing, settled stock order and persisted positions, and that no survivor may be the same physical card and no recorded deck or product packing line could claim it. Its receipt binds the source and latest audit row ids, the facts, the token list's sha, the stock, layout and packing, and both revisions. POST takes profile/id/expect/`confirm_owned: true` (a reason is refused); the whole review runs again inside the write transaction, then ordinary Add saves the row without an id, so the database gives it a new one. Before commit, the same transaction proves exactly one own-space INSERT with a fresh id (never the deleted id or a survivor's) carrying the reviewed facts, every survivor's id, facts and persisted position unchanged, the same packing allocations with the new card unheld, and no other space's token cards changed; anything else rolls the change back. The confirmed result names `added_token_row_id` and the actual restored row. The deleted id is never reused and earlier packing is never reconnected; a replayed receipt refuses. A change of 2-50 own-space token-card DELETEs and nothing else is `token_batch_add` (`lib/inventory/undo_token_batch.py`): the preview has `row_count`, `rows` (each `label` and `restored`), `cards` (the whole physical count) and the same fixed policy fields; every row passes the one-row checks, and before commit the transaction proves exactly that many own-space INSERTs with fresh ids and the reviewed facts, survivors and packing unchanged, or rolls them all back. The saved result names `added_token_row_ids` and `restored_rows` in the preview's order. More than 50 rows, or any ineligible row, refuses the whole change: the review answers `available: false` with a `reason` naming how many rows and why in fixed words (a POST 400 with the same words); a change with any row outside the viewer's space answers 404 as a missing change. A change of 2-50 own-space token-card INSERTs and nothing else is `token_batch_remove` (`lib/inventory/undo_token_batch_remove.py`): the preview has `row_count`, `rows` (each `label`, its stable `token_row_id` and `current`), `cards` and `reason_required: true`; POST takes profile/id/expect/`reason` (an ownership confirmation is refused). Every row must still be the latest audit row for its id with its added facts and position, have verified pairing, be the only stock row of its identity and be held by no deck or product line; the ordinary removals must leave every survivor's id, facts, packing allocation and free capacity unchanged. Before commit the transaction proves exactly those DELETEs of the reviewed ids and facts, the survivors' rows and positions and the packing unchanged and no other space touched, or rolls them all back. The saved result names `removed_token_row_ids` in the preview's order with `restored: null`. Refusals follow the restore's rules: more than 50 rows or any ineligible row answers `available: false` with counts and fixed reasons only, and any hidden row 404.

**2-50 added collection rows** can also be removed together as `batch_remove`, with one required reviewed reason. The complete global source must contain only own-space INSERTs, with unique identities, latest audit touches and exact full current rows. Each target must pass the strict single-added-row proof against one complete candidate: basic lands, any physical holder of the same name despite other surplus, unknown packing or uncertain installed Stand-ins refuse. Every target is removed or none, preserving the exact remaining collection and other data. The reply confirms the actual absent `removed_keys` and `restored: null`; it invents no zero row. A batch restoration can produce an eligible source, while imports/receipts with other audit rows remain unavailable. Eligibility depends on the whole audit shape, not an operation label.

Undo also supports a complete change of **2-50 collection UPDATE rows changing positive quantities, condition, language and/or notes**. Every global audit row must be in the viewer's own space; zero quantities, removals, name/printing-key changes and mixed sources refuse the batch. The preview shows every printing's current and restored values, and **Save Undo** restores all of them together in one audited change. There is no partial selection. Each row must still equal its full recorded after-state and retain the latest audit touch; unique identities and both revision receipts are checked again under the write lock. The ordinary collection batch editor must restore exactly those full rows without removals or unrelated changes. The browser sends only the source id and opaque review receipt with its profile; the reply confirms every full restored row by printing key, regardless of reply order. Quantity batches use `batch_update`; metadata-only batches retain `batch_metadata`. Earlier single-row protocols remain unchanged.

Any decrease also requires complete holder and installed Stand-ins certainty against the whole final candidate, using the existing aggregate capacity policy. Uncertain holdings or insufficient capacity refuse Undo. This proves no particular printing physically free and moves no packed cards; use Collection for physical corrections or an in-use acknowledgement.

**A whole import or receipt** (E11-S08, 2026-10-27) can be undone as one change too, on its own endpoint: `GET /api/activity/mixed-undo?id=N` reviews it and `POST /api/activity/mixed-undo` (`{"profile", "id", "expect", "reason"}`) saves it. An import (`import_undo`: a Collection page import, `collection merge` or another `collection.import`, any number of rows up to 2,000) is undone by its space's own people: the rows it added are removed and the rows it added copies to go back to their earlier quantity, condition, language and notes. The upload stays kept as a record. A receipt (`receipt_undo`, home's admins, who may receive) puts its order parts back to pending with their arrival checks to do again, sets a product it received back to ordered or preordered, and takes out the cards and token cards it added. Only a receipt of whole parts qualifies: one that split a part or confirmed extra copies changed more than this puts back. A receipt that corrected a part's rows at the door (`receive --rows`, or the Receive delivery page's corrections; 2026-11-04) qualifies too: the part's rows go back exactly as they were ordered, and the order's fulfilment notes as they were, so a later receipt can correct them again. The review says which parts had corrected rows ("its rows corrected on arrival go back as ordered"); a later change to those rows or to the order record refuses, naming the order. The review lists every row; there's no partial selection, and a reason is required. Every row the change wrote must still be exactly as it left it and the latest audit row for its key, so a later edit, receipt, kit choice or token packing refuses, naming that row. The inverse must put exactly those rows back and change no other inventory row, checked on the rows the database holds before anything is saved. Cards a built deck or another intact product may hold refuse as for single rows (a product the receipt itself kept intact goes back on order with its cards), as do tracked basic lands and token cards that may be packed. Older receipts can include deck revisions in their audit history. Undo keeps those saved deck records.

**Undo a previously recorded trade** (E7-S22). In **Activity → Review undo**, the collector can review both sides of an eligible trade. The review lists the cards that would leave the collection and the cards that would return. Enter a reason to save the reversal as one change. Deck Lab checks that each affected row still matches the recorded trade and has no newer change, and that a built deck or intact product does not need the copies being removed. A tracked basic land received in the trade also prevents reversal. For a new exchange, add the cards received and edit the quantities given away in Collection.

Historical notes are restored verbatim, preserving whitespace, line breaks, long text, formula-like text and literal markup. The review shows them as wrapping plain text, with no edit inputs. Non-text notes, NUL and text that cannot be represented as UTF-8 refuse before the inverse is attempted. Undo adds no fresh-input trimming, length or formula policy to historical notes; ordinary new-note entry rules are unchanged.

A conflict or uncertain response requires **Reload Activity**, with no blind retry or claim that a previous attempt was already done. Done refreshes the same filter and number of loaded pages, keeping the old rows until all reads succeed and restoring the original anchor where present. The complete global audit shape governs eligibility, without proving which command produced it. Merges outside an import, other removal recovery, identity changes, purchase-queue rows added or removed, other multi-row changes, other accessory and broader wishlist inverses remain future work. For inventory, `GET /api/activity/undo?id=` supplies the authoritative review; `POST /api/activity/undo` accepts the source id, opaque review receipt and current profile. Removal of inserted collection/token rows requires a reason, including complete collection batches; restoration of deleted collection rows requires `confirm_owned: true`, including complete batches. No migration is needed.

`GET /api/activity?before=&limit=&kind=&actor=` (`lib/api/activity.py`; `limit`
1-100, 50 by default) applies `permissions.activity_scope`: named viewers see
their own space's changes, with system rows and truly empty changes for admins.
Only an unnamed loopback script sees across spaces. Public switches never widen
Activity. A change with no readable rows is omitted.

Wishlists remain visible only to their owner; kit rows follow their owner's
permissions. Game rows hide other spaces' deck details. Rows expose only their
table's allowed fields, never notes or raw records. Up to 50 inventory rows per
change are listed, with grouped counts for the rest. Messages and reasons require
every underlying row to be readable, including grouped and capped rows, for web
and CLI changes alike. Admins and the change's author follow that rule too.
CLI/import/sync words additionally require an admin or the author; a kit change's
words require its author. Other viewers get the server's row summaries.

Each answer examines at most 2,000 changes, so a page can be empty with **Load
older** offered. An unknown profile header sees no rows. Database failures show
**Try again**.

## Shopping and deliveries

**Shopping → Cards to buy** uses your collection and the decks you want to build. Start with **Find and buy cards** on a deck, or open **Choose decks…** in Shopping, select the decks you want at the same time and choose **Show what to buy**. [Open Shopping](http://localhost:8642/#/shopping)

When a provisional box or an excess reservation affects the combined counts, Shopping shows them as estimates. Open **Check copies at home** to verify what you have before preparing the order. The household **Purchase queue** remains available for reviewing the cards already queued or recording a buying decision by hand.

If two decks each need one Mind Stone and you have one loose copy, either deck can use it. Selecting both puts one Mind Stone on the purchase list. Review the cheapest-printing estimate and the quantity for each card. Change **Copies to buy**, then use **Copy list** for the card names and quantities. **More → Check copies at home…** opens your private checklist. It also appears on the page if there are no decks to choose or Deck Lab cannot count the cards. [How to check physical copies](#check-cards-for-a-deck)

After placing an order at a shop, **More buying actions → Record ordered cards…** fills the order form with the reviewed names and quantities. Confirm the ordered printings and which queue rows it fulfils. Saving the order shows its copies on the way. **More buying actions** also offers **Review queue…** to add cards to the home queue and **Check selected copies…** to add chosen quantities to your private checklist. A queued card still counts as missing. **Pack this deck** or **Pack these decks** is directly available once every copy is ready. With missing or incoming copies, the packing link is under **More buying actions**. In a personal space, the purchase list uses only that space’s copies. Home’s queue and deliveries are visible only to home profiles.

Open **Purchase queue** below the list or from the page’s **More** menu. **Ready to buy** shows the household’s queued purchases. A home admin can add a card, choose its printing and quantity, edit notes, change its state or remove it with a reason. **Waiting / later** keeps deferred cards and future plans. A queue row can include a dated shop reference with its AUD price and observed stock. The check date tells you when that shop was last checked.

**Orders & deliveries** shows pending parts and order history. Choose **Receive** beside a pending delivery to check in the printings that arrived. Expand the delivery for its contents, checks and order editing. **Follow-ups** keeps checks that are still open after a receipt, including tokens left in a product box. Return through **What to buy** to recalculate shortages for the same selected decks.

### Record and correct an order

Matt can use **Record an order** under **Orders & deliveries** to record a purchase already placed, including its seller, date,
playable cards, token cards and a product. Search for a card and choose its ordered printing, or paste a list.
**Arrival checks and extra copies**, **Token or reminder singles**, **A sealed product**, and **Delivery notes** open their own optional fields. Use **Apply this order to the purchase queue** to record which rows and quantities it fulfils.
Leave unknown condition and language blank. **Preview order** shows arrival checks and queue reductions. **Save order** records everything as one
change by Matt and refreshes On the way. If Shopping changes after the preview,
refresh it and preview again. If the save cannot be confirmed, use **Check saved order** to look up the reviewed reference. An existing order opens for review. A reference still absent from current Shopping can be previewed again. User1 sees orders read-only.

**Edit order…** on a delivery or history entry corrects its seller, order date,
delivery notes and sources (one repository path per line). Blank fields clear
unknown details. Each pending part also offers adding a check or withdrawing one
entered by mistake; withdrawing it does not mark it verified. **Preview change**
shows the result before **Save change** records one audited change by Matt.
Another save after the preview requires a refresh and new preview. Received
checks still use Follow-ups.

When adding a check to an existing pending cards or tokens part, **About an
original order row (optional)** can associate it with one explicitly chosen
recorded row. **General check for this whole part** is the default. Preview
shows the selected original row and check before saving. Receive delivery then
shows that context beside the row, including locally edited or split copies.
The check's single label and checkbox move beside the first visible piece of
its proven original row. General or unproved checks, or checks whose target is
hidden or in an unselected part, stay in **To check**. A targeted fallback also
names its original row and printing. Splitting a tile does not create another
verification tick: the check still applies to the whole part. The same control
and checked state survive filtering, Pictures/List, row rebuilds, split/merge,
Undo and the existing explicit **Resume your check** flow. Older unassociated checks, new-order checks and product
checks stay general. Saving a payload correction, shipment split or order merge,
or receiving the part, drops its old row associations. If the saved association
cannot be confirmed, refresh Shopping and inspect the saved checks before making
another change; do not repeat an uncertain save.

Pending card and token parts also offer corrections to their row details. Cards
keep the same names and copies, with printing, finish, condition, language and
notes editable; copies can be divided between printings. Tokens keep the same
physical copy count while their face pairings, printings and details can be
corrected. Unknown fields stay blank. Pending cards and products can be marked
as additional copies only when they really are extra cards, rather than cards
already added to the collection. The mark can also be removed. Each change is
previewed and saved in one audited change.

**Split shipment…** on a pending cards or tokens part moves the chosen number
of copies from each recorded row into a new part of the same order. Give the
new part a unique id and leave at least one copy in each part. Each arrival
check can apply to both parts (the default), the original only or the new part
only. The preview shows both resulting lists and their checks before one audited save. Printing details, unknown fields and token pairings stay as recorded. Splitting a marked component carries its additional-copies mark to the new part.

Pending products offer **Correct product…** for their list and recorded details.
**Cancel part** cancels a pending cards, tokens or product part with a one-line reason.
Its queue-restoration checkbox starts checked; the preview shows the recorded quantities
to return, their printing and deck purpose. Declining restoration
leaves those quantities off the queue. A cancelled product keeps its reference list and
history, but contributes no incoming cards and disappears from the deck library.

**Remove order** at the bottom of Edit order removes an order recorded by mistake,
including its parts, payloads and products. Give a reason and review before confirming;
any received part blocks removal. Known fulfilled queue quantities always return in the
same change. Older orders without fulfilment records warn for manual queue review; no
quantities are guessed. Product and token corrections preserve the original recorded
purchase intent and warn when it may differ from the corrected contents. Saved results
keep restoration notes visible until **Done**. These controls are Matt's; User1 sees orders read-only.

### Receive a delivery

**Receive delivery** (`#/receipt?order=<id>`, from a delivery on Shopping; recording an arrival is an
admin's, and anyone else who sees home sees the same board read only) is a check-off board. Each
pending part of the order is a grid of its cards' pictures (the printing recorded, or the card's
default picture in a dashed frame saying the printing isn't recorded or isn't in the card data), three
a row on a phone and up to about ten on the QHD screen, each with its quantity, set, number and finish,
chips only for what needs a look ("Condition, language ?", Foil, Edited, a note naming the card) and
the decks that use it, and a tick to check it off. An order with one pending part selects it; with
several, tick **This arrived** on each part that did. For cards and tokens, tick only the rows that came; unticked rows stay on the way. Use **Split copies** when only some copies of a tile arrived, then tick the arrived tile. Each part's **To check** list has its own ticks.
If the full parcel arrived as ordered, **Everything arrived as ordered** above the checking board ticks all pending rows after confirmation. Any token back, product storage choice or required arrival check still needs its own answer.
After a split or correction, **Check all remaining copies** makes the broader selection explicit. Its confirmation includes applicable copies hidden by a filter.
Filters (All, Not checked, Needs attention), Pictures or List, **Tick all**, setting a condition and
language on every card that has none, and clearing the "check on arrival" notes of ticked cards work
on the whole part. Tapping a card opens its sheet (a side panel from 1,280 px): **Different printing…**,
the finish, condition, language and notes, and **Split copies** (some copies to a tile of their own,
with **Merge back**); its picture opens the card viewer, and on a phone a sideways swipe moves to the
next card. A token's sheet has its faces, **Swap front/back** and **Back is blank** (which writes
`single-sided verified`). A product shows its cards by deck and section, with two choices above them:
keep it as its own deck(s), or break it up into storage (which clears its sleeves and deck box). The
total quantities can't change, and token fronts and backs stay paired. Products are received whole; their reference cards are not individual receipt selections.

A sticky bar shows the first thing that needs attention. Choose **Review arrival** to go to it.
Once the selection is ready, the bar shows how many copies are checked or whole products selected.
**Arrived** accepts today, yesterday or an earlier date. Each selected cards or tokens part needs
at least one ticked row. Unticked copies stay pending. Unknown condition or language can stay
blank after the preview warning. The check in progress is kept in
this browser per person, order and inventory revision, so a reload or a phone going to sleep loses
nothing ("Resume your check"). Drafts are bound to that inventory revision and cannot resume against a changed one; a successful receipt drops its saved check.
**Review arrival** previews the cards entering the collection, the quantities received and still pending, and any blockers. After an edit, the board says “Changed since preview”. **What this changes** lists the affected inventory records. **Record arrival** saves them together. **Where these go** shows
the new cards grouped by the deck and sleeves waiting for them (a building deck's chosen sleeves too, never an idea's), the rest to storage, each storage line saying where home's copies of that card are already filed ("Usually in Row 2, B", at most three locations then "and N more", or "No location recorded yet"; apply's `storage_locations`, E8-S27).
A preview lasts 30 minutes and is used once. After any inventory change, request a fresh preview.
A partial cards/tokens receipt keeps the original component pending and creates a received part in that same audited save; selecting every row receives the original component without an extra split. The remainder keeps its checks and recorded fulfilment attribution. Complete edited rows are saved before partitioning, so corrections can also update the pending remainder's metadata. The preview shows **Arriving now and still on the way** with the server-assigned component ids and counts. After saving, the page lists all remaining pending parts and their quantities; **Continue pending delivery** reloads the order so those cards can be checked next. **Where these go** uses the reviewed arrived-row snapshot, so a late response cannot include later board edits. Product token checks stay open
until those physical tokens have been inspected separately. The receipt doesn't rewrite buylist
links to the old payload paths. If the database is unavailable before the write starts, **Retry recording arrival** keeps the same review. If a save cannot be confirmed, **Check current delivery** reads the latest order. If the inventory revision is unchanged, review the retained count again. If it changed, the board shows the received and pending parts from the current order. A known revision conflict asks for **Reload the delivery**. Receipt dialogs close on route, person or away-lock changes. Late results stay with their original page and person.

### Prices and shop references

The buying list estimates the cost of missing copies using Scryfall’s printing prices. The household can also check a saved retailer listing. Shop prices are quoted in AUD. A home deck’s **Prices** section can show the saved nonfoil listing beside its missing card. The check time and available stock belong to that printing. Loading a page makes no retailer request.

Deck Lab checks MTGMate by default. A home admin can open **Settings → Prices** to choose an estimate currency, turn shop checks on or off, and set listing preferences. Choose **Use config.json’s** to follow the installation’s `currency` and `shops` settings. The default currency is AUD. Currency conversion uses the cached rate for the chosen currency. A saved shop reference keeps the retailer’s AUD price and check date.

The nightly task refreshes the queue and known saved-home shortfalls from one inventory revision. Personal-space cards, drafts and wishlists stay outside that lookup. The cache records each checked name’s fetch time, including when the nightly run needed to carry an older entry forward. MTGMate’s request delay limits how many names can be refreshed in one night. Games Portal checks are disabled. [Retailer terms](https://gamesportal.com.au/policies/terms-of-service)

- `python -m decklab.lib.shops snapshot [--shop mtgmate] [--force] [--dry-run]` checks the queue. A dry run lists names and estimates the time. A snapshot under 20 hours old is skipped unless forced.
- `python -m decklab.lib.shops show` reads queued cards and the saved retailer results offline.
- `python -m decklab.lib.shops lookup NAME` checks a single card at MTGMate.

### Purchase and delivery records

Use `python -m decklab.db` on the PC to read and update these records. [Inventory commands](../AGENTS.md#the-inventory-in-deck-labs-database)

- The collection and the token cards: the physical playable cards and token/reminder cards already owned.
- The watchlist: intended purchases still to make. A row is `ready`, `waiting_for_stock`, `waiting_for_reprint`, `deferred` or `long_term` (a later plan, bought alongside other orders to share postage); its quantity excludes copies already ordered. `source` links the research or deck behind the decision. A ready row does not certify today's shop stock.
- The order records: stable seller, order date, research links and delivery state for each cards, tokens or product component. Unknown dates remain blank. Components may arrive separately; the order's overall state is derived from them. Optional `audit_notes` keeps migration/provenance evidence (and a cancellation's reason) out of the displayed shipment notes.
- The components' rows: the exact ordered contents, playable cards and token cards apart. Only pending components contribute incoming copies; a received one stays as its order's history, and a cancelled one never counts.
- The products: fixed product contents, and each one's status: availability, whether the product stays intact, and an intact one's sleeves and deck box. A known order can contain products alongside singles and tokens.
- `magic/buylists/` (still files in git): dated research, shop quotes and recommendation rationale. Every file links the current Shopping view; historical "buy" recommendations do not override the current queue or delivery records. Older files also link `../watchlist.csv` and `../orders/records/`, which resolve in the `pre-db-inventory` git tag, and deck files (`../decks/...`), which resolve in `pre-db-decks`. A watchlist row's, wishlist card's or order's `source` naming a deck's old path is still accepted while that deck exists (matched by the path's exact case).
- The wishlists (in the database since phase 2; see "Wishlists"): each person's interests, separate from the purchase queue. A favourite may remain there after it is ordered or owned.

Record an actual order once, with `python -m decklab.db order add`: it saves the record, its
components and any product, and reduces the purchase-queue rows it fulfils, in one transaction. Keep shipment facts in the order record and card-specific facts in its
rows. Do not add spending totals. An empty purchase queue means no purchases are currently queued;
it does not mean all orders have arrived or every idea deck is complete. Unresolved physical checks
stay visible even for a received component, such as product tokens still inside an unopened box.

## Accessories

Choose **Collection → Collection tools → Sleeves & boxes** (`#/accessories`) for the sleeves,
deck boxes and playmats (in Deck Lab's database since phase 4). It works on phones and the iPad as well
as the PC. Each one shows its picture, how many there are ("100 sleeves", "2 boxes", and for a deck box
how many cards it holds) and which decks or products use it (and how many sleeves or cards each needs),
with a warning when a holder is short or a deck has more cards than its box holds. A filter (All,
Sleeves, Deck boxes, Playmats) is remembered on the device. Tap one to open its sheet, where Remove
sits at the bottom, disabled while a deck or product uses the row; set the quantity to 0 instead to
keep it as history. Below the accessory tiles, expand **Decks missing kit** to choose sleeves or a box for a built deck, or **Products kept intact** to manage a whole product's kit. Choose kit for a deck you are building from its deck page. A visitor with read access can open an item's details to see its notes, shop link and visible holders.

One collection owns each row. Its collector can choose any of that collection’s sleeves and available boxes for a building or built deck. At home, an intact product can use the same equipment. If others help with the bookkeeping, use the same collector account so assignments, quantities and pictures stay together.

The database conversion keeps each accessory ID, quantity, photo, crop and holder. Home’s formerly individual and shared kit becomes one private collection kit. The home collector can publish it under **Who sees what**. An older player’s private sign-in still opens that profile’s private records.

- **Adding:** **Add**, then paste a link to the shop's product page or to the picture itself and
  choose **Find picture**. Deck Lab downloads the page, finds the picture the page shares (its
  `og:image`, or the like) and shows it with guesses for the kind, brand, name and, for sleeves,
  the count ("100 ct"). Check and correct them before **Save**. For sleeves the quantity counts
  every sleeve of the design, loose ones too; +50, +60 and +100 add a pack. A deck box has
  **Holds (sleeved cards)**, such as 80 or 100; leave it blank when not known, and nothing is
  checked.
- **Cropping a picture:** in the add/edit sheet, **Crop…** shows the whole picture with a box to drag,
  or to resize by its corners (with a finger too; on a keyboard, arrow keys move it and Shift with
  the arrow keys resizes it). **Square** makes it square, **Whole picture** resets it, and **Done**
  keeps it for **Save**. Only the part chosen shows everywhere the picture does. The file itself
  isn't changed: the crop is saved in the row's `crop` column, so **Change crop** or **Show the
  whole picture** can undo it at any time. A new picture starts uncropped. **Use a different
  picture**, **Save without a picture** and, when editing, **Replace picture** are there too.
- **When the shop blocks it:** some shops refuse downloads from anything but a browser. Then open
  the picture itself in the browser, copy its address, paste that and try again, or save without a
  picture. **Photo from this device** also accepts a photo or camera picture: JPG, PNG or WebP,
  up to 4 MiB and between 16 and 6,000 pixels a side. It stays in the sheet until **Save**;
  canceling stores nothing. The row and picture save together, and the same crop controls work
  before or after saving. An oversized or damaged picture is refused without changing the row.
- **Fetch limits:** only http and https links of up to 500 characters, on the usual ports and with
  no user name or password. Deck Lab never fetches from the home network (a link to the router or
  this PC is refused, after every redirect too), uses no proxy, gives up after 20 seconds, and
  downloads at most two things per link (the page and its picture). Pages may be up to 2 MB and
  pictures up to 4 MB; only JPEG, PNG and WebP pictures between 16 and 6,000 pixels a side are
  kept, recognised by their contents. A fetched picture waits in `decklab/data/accessories/staged/`
  for up to an hour; saving stores it with the row, in the same change. **Sleeves & boxes** lists
  use WebP thumbnails up to 256 pixels on the longest side. Opening a tile loads the original.
  Both come from `/accessory-img/<id>.<ext>?v=<picture version>` and the list adds `&size=thumb`.
  A wrong or missing `v` gives 404. The server checks picture access on every request, even
  when the browser asks whether its private cached copy is still current.
- **Choosing a deck's sleeves and box:** a building or built deck's page (its Cards tab) shows a Sleeves tile and a Deck box
  tile (picture, name, and "75 needed · 100 owned · 25 spare" or "15 sleeves short"; for the box,
  "Holds 100 · 1 box owned" or "Too small: holds 80, 100 cards here") with
  **Choose…**, on any device. The picker leads with the current and available choices. **Other choices** holds short sleeves, undersized boxes and boxes already in use. Add kit or clear an existing assignment below the choices. One
  design may sleeve several built decks and intact products (Matt's decision of 2026-10-13: it's up
  to the players not to play two of them against each other), so a design other decks use says
  "Also used by X" and can be chosen as it is: choosing it always warns
  first (Matt, 2026-10-19), asking "Use X here too?", with **Use them here too** (both keep it) or
  **Move them here** (offered only for decks you can see), which takes them off the other deck in the
  same change. Afterwards the Sleeves tile says "Also sleeves X", without a warning colour, and
  `deck push` or `product set-kit` choosing such a design prints a warning naming the other holders. A deck box is
  one box per deck: once every box of a kind is in use it says "In use: X", and only moving one
  makes room. Only the deck's Sleeves or Deck box line changes (two with a move). Choosing,
  clearing or moving a deck's kit is an edit of that deck (E10-S42): `POST /api/accessories/assign`
  needs `deck.edit` on the deck, and on the deck a move takes them from, as an editor save does. An intact product takes its kit from the home collection. A building deck's need is its Planned list, every section, whichever list is shown (E8-S24); it still reserves no
  cards. An idea says "An idea has no sleeves or deck box: choose them once you start building it, or when you mark it
  built in Build decks." A
  product kept intact has one sleeve design and one deck box for all its decks: choose them from
  any of its deck pages, or in the Sleeves & boxes page's **Products kept intact** panel (the same picker). They're
  the product status's `sleeves` and `deck_box`, in the database. The library shows
  each deck's (and intact product's) sleeves and box under its card, with "15 sleeves short" when
  there aren't enough.
- **Product storage:** a product deck's Cards tab shows whether its product is kept intact or
  broken up. An admin can choose **Break up into storage** or **Keep intact**, then review the
  proposed change and confirm. Breaking up clears the product's sleeves, box and packed-token record; keeping intact
  reserves its cards together and requires saved deck lists. This changes the whole product,
  including all its decks. The preview checks both inventory and deck revisions again at Save,
  and preserves the home collector’s kit permissions. Other home viewers see the storage state
  without change controls. The saved result keeps warnings visible
  until **Done** refreshes the deck page.
- **Product kit on the PC:** `python -m decklab.db product kit STEM [--json]` prints the current
  sleeves, box and products-list SHA. `product set-kit STEM --expect SHA --sleeves ID --deck-box ID
  -m "..."` sets one or both fields; omit a field to keep it, or use `none` to clear it. The
  product must still be owned and intact, and new choices must be home accessory ids.
  `--dry-run` previews, and `--actor matt` changes attribution as for the other inventory commands.
  The one `kit.set` operation needs no card download.
- **Product packed token cards:** an owned intact product's Cards tab offers **Change product packed token cards**
  to a home viewer who may edit products. One record covers the whole box, including every generated deck page;
  it reserves existing physical token cards without adding or removing inventory. Paired faces count as one card.
  Blank means packing is unknown: it reserves nothing explicitly and retains the shared-card warning's
  one-per-used-row assumption. **Clear packed record** restores that state. **Plan packed token cards** on
  Tokens plans built decks and eligible intact products together. Each actual product subdeck has its own
  demand, sharing one physical capacity across all participants, and the result saves once for the box.
  The preview shows both whole-product totals and subdeck shortfalls. Products whose needs cannot be safely
  calculated, or which have no detected needs, retain their existing records. One mixed save requires every
  changed deck/product permission and rechecks inventory, deck, token-list and product-status receipts.
  On the PC, `python -m decklab.db product tokens STEM [--json]` prints the record and both hashes;
  `product set-tokens STEM --expect SHA --tokens-sha256 TOKEN_SHA --tokens "2 Treasure; 1 Beast // Dog" -m "..."`
  records it (`--tokens ""` clears; token SHA `none` only when no token sheet exists). `--dry-run` previews,
  and `--actor matt` follows other writes. Both receipts are checked again under the write lock. Product
  records and status receipts stay private even when home's collection and decks are public.
  Recording product token cards needs migration `0014_product_token_cards.sql`; this coding session has not applied it live. Before that migration, blank packing remains readable as unknown and ordinary blank-record updates still work; saving a recorded value refuses without partial changes.
- **Saving and history:** each add, edit, removal or choice is one change set in the audit trail,
  by whoever made it, such as "add sleeves Dragon Shield Matte (black)" or "set sleeves for Izzet
  Otters" by the collector, shown on the Activity page (only to the viewers who see that row's owner: an
  accessory change's message and reason only to whoever made it). A row and its new picture are
  saved together, and every sleeve or deck-box move between decks and products (the inventory's
  `kit.set`) is one change, so nothing is ever half-moved. Nothing is committed to git.
- **Two edits at once:** the list's token is worked out over only the rows you see (null when
  you see none), so another owner's change never gets in your way. If your list changed after the
  page loaded it, the save is refused with who changed it and when ("User1 changed the accessories list 7:42 pm today."; for a product's
  choice, the audit trail's last change to the products' status). **Load the latest
  and re-apply my changes** puts your changed fields back on top of the latest list, asking which
  to keep where you both changed the same field; **Discard my changes** drops them.
- **Receipts:** a product's choice changes the inventory, so a receipt previewed before it must be
  previewed again; a row's change or a deck's choice doesn't.
- **On the PC:** prefer the page. `python -m decklab.db accessories list|show|check|add|edit|remove`
  and `image put|remove` make the page's changes with its rules (AGENTS.md, "Accessories", has the
  columns, rules and commands), and a deck's Sleeves and Deck box lines change through `deck push`.
  `accessories check` (or `python -m decklab.lib.accessories --check`) reports broken rules and
  exits 2 when the database can't be reached. A product's kit can also be read with `product kit`
  and changed with `product set-kit`, as described above.

## Tokens

Choose **Collection → Collection tools → Tokens** (`#/tokens`) for the token and reminder cards (in the database
since phase 3; each space has its own, and you see only the spaces you may). It works on phones and the
iPad as well as the PC. Each card is a tile showing its front (with its back overlapping when recorded):
the printing's picture when it's recorded, else example art of a token with that name, always labelled
"Example art" (never taken as its printing), else a letter; its printing and details ("TM11 5 · 2/2
Ooze"), how many there are, and chips for the decks it serves, with one "Details to check" only where
a deck relies on an unchecked card. Tap one for its sheet (details, notes, Remove at the bottom). Search
by face name, and filter by All, In decks, To check or Not used; both are remembered on the device.
**Tokens still needed** lists the tokens built and building decks and intact
products make that no owned card fits, as **Missing** and **On the way**, with the decks. **Token
orders on the way** (folded) lists token cards in orders that haven't arrived; they're received on
Receive delivery, never here.

- **Where the needs come from:** Scryfall links each card to the tokens, emblems and reminders (The
  Monarch, The Ring Tempts You, dungeons) it makes. So the list is approximate: tokens a card makes
  only through its rules text, and most token copies of other cards, aren't listed, and some listed
  ones appear only in certain modes or for the opponent. Deck Lab never says how many a game needs
  from the cards alone (the deck page's suggested counts, below, are estimates from simulated games).
  Every place that shows tokens says so.
- **How a card is matched:** by face name, then by the details recorded for that face: P/T, colour
  and abilities. **Ready** means they agree; **check** means some aren't recorded ("P/T and colour
  not recorded"); **different** means a recorded detail disagrees ("your card says no deathtouch;
  Hornet Queen's Insect has deathtouch"), so it's shown as a stand-in; **on the way** means only an
  order covers it; **none owned** may add "closest: Zombie / Zombie Knight ×8". Notes never change a
  match. None of these is an error: a stand-in is fine at home, so tell your opponent what it is.
- **Details** are `;`-separated parts: `1/1; green; flying, deathtouch`, `no lifelink` for an
  ability the card lacks, `colour unconfirmed` for a part not checked. Other words (a type line,
  rules text, `printed pink`) are kept and shown but never compared.
- **The deck page** has a **Tokens** part on its Cards tab, after the decklist: each token the list makes, which cards
  make it, the cards to grab ("(same card as for X)" when one card serves two tokens), stand-ins and
  what's on the way, tokens only sideboard cards make, and, folded away, cards that make copies or
  may make things Scryfall doesn't link. A token without a recorded printing shows the Tokens page's labelled example art. The deck page
  says when something's wrong ("No Insect tokens") and jumps there. The library shows a token line under a deck only when something's missing, different or on
  the way (not for idea decks). Unreadable token rows show as an info line, never a warning.
  Under **Counters and dice** the part also lists, read-only, the counter kinds and dice the list's cards
  use, each with its cards ("Poison counters (on players)", "d20"), read from their rules text, types and
  keywords (`lib/tokens/counters.py`, E7-S24), so approximate. Coverage uses the recorded dice and counters when current records can be read.
  `python -m decklab.lib.tokens <deck-id>` prints them too.
  **Suggested counts** (E7-S08): when the list's saved Forge matchups were played with the card log's
  token tally (since 2026-10-29), each token gets "Estimate from simulated games: Forge games peaked at
  N; most games at most M (G games of T made one)", the most of it on the battlefield at once in a game,
  and how many more that is than the cards that fit. Forge's names are matched to the tokens by name, so
  tokens sharing a name count together; tokens only the opponent gets, emblems and reminders get none.
  Only matchups whose every side you can see count, and only the deck's Tokens-part viewers see them.
  Without such games the part says why ("Play its matchups again to get them"); older games don't count.
- **Adding and editing:** **Add a token card**, then the front and back face names (suggested from
  Scryfall's names, with "Did you mean …?" for a near miss), each face's details, the quantity of
  physical cards, and optionally the printing (set, collector numbers, finish). **Swap front and
  back** swaps everything of the two faces. **Single-sided (checked)** clears the back and adds
  `single-sided verified` to the notes. Names must be Scryfall token, emblem or reminder names, and a
  printing must be that face's; while the card data is loading, names aren't checked and the page
  says so.
- **The same card twice:** the page never merges rows. Adding a card already listed asks first:
  **Add 2 to that card**, or **Keep it as a separate card** when either row isn't fully known (as
  receipts keep unverified variants apart). An edit that would turn a row into another listed card,
  or make a row fully known while another row names the same card, asks too, but offers only
  **Keep it as a separate card**, and only on the same terms. When both rows are fully known the edit
  is refused; change that card's quantity and remove this one.
- **Dice and counters:** choose **More → Dice and counters** on the Tokens page. Record the die size or counter kind, design and physical quantity. If a save cannot be confirmed, check the current dice and counters before trying again. The built deck's **Take along** list shows its recorded token cards and the counter kinds covered by the collection's kit.
- **Removing:** **Remove** (at the bottom of a card's sheet) asks first and takes an optional reason,
  which goes into the change's record. For a partial loss, lower the quantity in the sheet instead.
- **Saving and history:** each add, edit or removal is one change set in the audit trail, such as
  "add token Zombie // Zombie Knight" by Matt, shown on the Activity page. The rows stay in the
  order receipts use.
- **Two edits at once:** as on the Sleeves & boxes page, a save to a list that changed since it loaded
  is refused with who changed it, and **Load the latest and re-apply my changes** or **Discard my
  changes** sorts it out.
- **A save between a receipt's preview and its apply** makes the apply ask for a fresh preview.
- **On the PC:** `python -m decklab.db tokens list [--space S]` numbers the rows and prints the list's
  sha; `tokens add`, `tokens edit ROW --expect SHA` and `tokens remove ROW --expect SHA --reason R`
  make the page's changes with its rules (each with `-m`), refusing when the list changed since
  that listing; `tokens check` (or `python -m decklab.lib.tokens --check`) reports rows that break
  the rules. AGENTS.md, "Token cards", has the details.
- **Card data:** tokens need card index format 4, which is built from the Scryfall files already
  downloaded on the next `python -m decklab.lib.cards update` or server restart (about 4 seconds; no
  new download unless the bulk files are over a week old). Until it's rebuilt, the deck pages and the
  library say the card data needs rebuilding, as for any index change; the Tokens page still lists
  and edits rows, with name checks off and without the decks' needs. A deck page opened in the
  moment the new index is being loaded may say "Token data is being rebuilt; refresh in a minute."

## Editing and saving decks

### Checking which version is running

**Settings** (`#/settings`, an admin's page: the avatar menu's Settings or About Deck Lab) shows
**Server** (the commit at startup) and **Checkout** (the latest local commit), plus whether the server
code is current. About also shows the prices' date and exchange rate. Deck Lab checks its version every 30 seconds while the page is visible,
when you return to the page, and when you press **Check for updates**. Checkout checks are cached
for up to five seconds. This compares against the local checkout; it does not fetch from GitHub.

A banner appears when changed server code needs a restart, or when this browser page needs a reload
(a member sees only those; the note about uncommitted code is an admin's).
Changed `decklab/db/*.py` counts as server code; a new migration file doesn't (run `migrate`), and the
same banner then shows "Deck Lab's database" warnings (see "The database warning banner" under Database).
**Reload page**, in the avatar menu for everyone and in the update banner, fetches a fresh page address while keeping the current route and page options. It uses the editor's normal unsaved-changes protection and keeps saved browser drafts, device choices and preferences. JavaScript and CSS addresses include the web revision, so an update gets fresh files without clearing Safari website data. A script or stylesheet asked for at the current revision's address is answered `Cache-Control: private, max-age=31536000, immutable`, so the browser keeps it without asking again; the page itself, fonts, and an unstamped or stale address are still checked each time (`no-cache` with an ETag). Text files go out gzipped to a browser that accepts it. The server keeps each served file in memory until its size or modified time changes, so an edited or pulled file is served without a restart (E11-S64). For an older page without the menu action, open the site with a fresh `?v=` value before the `#` (for example `http://homepc.local:8642/?v=20261015`). Restart the server on the PC with
`python -m decklab.lib.homenet restart` when requested, then reload the page if its banner asks for it.
A home admin can also restart it from Settings' About part (**Restart Deck Lab…**, linked from the banner;
from a phone through the tunnel too): it runs that same command on the PC, says first what Forge or practice
runs it would stop, and reloads the page when the new server answers (`GET`/`POST /api/server/restart`,
`lib/api/server_restart.py`; what the command said is in `decklab/data/logs/restart.log`). It's refused while the
checkout has uncommitted application code, for a server not started in the background on its usual port, and
when no task or service would start it again. It never applies migrations: run `python -m decklab.db migrate` on the PC.
Neither action happens automatically. Deck saves don't change Checkout: they're saved in the
database, never committed. Uncommitted application changes are labelled **+ local changes**; a missing Git
repository or failed check is shown as unverified instead of claiming the server is current.

The commit and source fingerprints are frozen before application modules load. Current runtime/config
and browser-asset fingerprints detect edits, additions and deletions, including changes made without
a commit. Each HTML response also records the page files' fingerprint, so an already-open tab can
detect an update after the server restarts.

### Saving

- **Ways in:** **Edit** in a deck’s header, **New deck** in the library, **Save as a new deck** on product decks, Beginner Box halves and pairings (those stay as they are; a Commander precon becomes a Commander deck, anything else a casual one), and History's **Open … as a draft**. All of them work on every width (a phone gets the Quick edit; see "Editing on every device" above).
- **Adding cards:** type a name in the finder and add a result (names come from the local Scryfall data, so a misspelled name can't get in), or **Paste a list…** in Arena/MTGO form; names it doesn't know are shown with "did you mean" suggestions and never added. A new line gets the printing the collection has most of, else the cheapest non-foil paper printing; each line's printing can be changed in its printing sheet (a grid of the printings' pictures with the copies owned, and Move and Remove at the bottom).
- **Deck details** sets Status and Archetype, and for a Commander deck its Target bracket. Review the physical list under **Build deck** or **Review box**. A building or built deck can have **Sleeves** and **Deck box** (E8-S24; a building deck's count is its Planned list). A save that takes a built deck apart, or makes any deck an idea, hides the pickers and removes both lines, saying why; an idea keeping an older line gets only Keep / Remove. Sleeves and Deck box are pickers of tiles from the accessories list (see "Accessories" above): None, then each design with its picture and a live count for the list being edited ("75 needed · 100 owned · 25 spare" or "15 short · 60 owned"). Arrow keys move between tiles. A design another deck or intact product already uses says "Also used by X" and can be picked after a warning, "Use X here too?" (one design may sleeve several decks); a deck box whose every box is in use says "In use: X" and can't be picked. **+ Add new sleeves** and **+ Add a new deck box** open the Sleeves & boxes page's add sheet and pick the new row. On a phone, Status stays visible above folded Deck details. The line stores the row's id; the review shows its name. An older free-text value (such as `red`) appears as a "Keep “red”" tile and can be kept, but new free text can't be typed. Taking a built deck apart (Built to Building or Idea) removes Built version, Sleeves and Deck box, since its cards go back into storage unsleeved. Warnings, never blocks: a built deck with no Sleeves; too few sleeves for every card of the built list (sideboard, companion, commander and basics included; each deck against the row's count on its own, however many decks share it); a deck box used by more decks than its quantity; and an id of the wrong kind.
- **Deck rules are warnings, not blocks** (under 60 cards, more than 4 copies, and the Commander checks), so decks in progress can be saved.
- **Game Changers before they're added** (E9-S30): in a Commander deck's editor, a card Scryfall flags as a Game Changer carries a **Game Changer** chip in the finder, EDHREC ideas, My wishlist and Considering rows (the card JSON's `game_changer`; the chip sits with the row's other marks, never in its quantity stepper). When the last check's bracket says one more Game Changer would pass a bracket's limit and the Target bracket, the chip says "would put the deck at Bracket N, above its target" (the check's `bracket.with_game_changer`, for the Planned list). It's the last check's word only: the Checks panel decides once the card is in. A 60-card deck shows no chip.
- **Save** (or Ctrl/Cmd+S) saves in place when nothing blocks it and the deck hasn't changed since; the review sheet (what changes, the warnings and what saving does) comes up only for blocks, a conflict or an error. The server works out the new text, changing only Deck Lab's parts (the header, edited list and notes; see "The deck text format" in AGENTS.md), adds the "Decklist changed in Deck Lab on ..." line when a list changed, and saves it in Deck Lab as one change set by the profile ("save <Title>" or "new deck <Title>", shown on the Activity page and as a new revision in the deck's History; a change to Sleeves or Deck box goes in the same change through the inventory's `kit.set`). The page says so in a toast (**Save & view deck** opens the deck page with a box saying what was saved). The write-up from the Notes tab, and **Mark write-up as current** (which takes the "Decklist changed" line off), go with the same save. Nothing is committed to git.
- **Two edits at once:** if the deck changed after the page loaded it, the save is refused (409) with who changed it and when, from the deck's last saved revision ("User1 saved Gruul Ramp in Deck Lab ..." for a page's save; a change from the command line or an import isn't called a Deck Lab save, and a revision that changed Sleeves or Deck box names its message only to whoever saved it). **Load the latest and re-apply my changes** puts your changes back on top of the latest version to check and save again. Someone who may not edit the deck gets a 403 instead, never who changed it.
- **On the PC:** `python -m decklab.db deck pull ID -o FILE` and `deck push ID FILE --expect N -m "..."` read and save a deck's whole text, refusing a push when the deck was saved since the pull; `deck new`, `deck delete`, `deck history` and `deck revision` do the rest. A deck can't be renamed (its id is fixed). AGENTS.md, "Decks", has the rules.
- **Unsaved changes** are kept on the device, per person, deck and list. If browser storage is full or blocked, the editor warns that the changes exist only in the open tab and requires saving or explicitly discarding them before leaving or switching people. Closing the browser can still lose edits that it could not store.
- **Write protection:** the server takes changes only from Deck Lab's own page. Every POST and PUT must be JSON with the header `X-Deck-Lab: 1` (and an `Origin`, if sent, that matches the page's address) and name a profile from `config.json`. Another web page open on a phone can't send that, so it can't change decks.

## Check with another simulator

Open **Analysis → Deck tests → Four-player and XMage tests** on Commander, or **XMage cross-check** on a 60-card deck. Choose **Open simulator checks**.
Select a compatible saved opponent of the same format, then choose **Run both simulators**.
Forge and XMage use the same frozen main decks and commanders. The results show
each engine’s score, 95% range, unfinished games and unsupported cards separately.
Commander cross-checks are 1v1. Sideboards and companions are excluded.

This is optional local software. The page never downloads or installs an engine.
For setup, pinned release details, command-line card-swap checks and native
qualification, see [Independent simulator setup](design/cross-simulator.md#setup-and-use).

## Matchups (Forge)

V2 runs checkpoint completed, validated chunks during play (the first chunk,
then every five seconds or 100 games). The saved run is labelled **Checkpoint**
until it finishes; after an interrupted run is picked up, it is labelled
**Recovered**. Already saved game IDs are never counted twice. Ordinary matchups
continue after the reserved range, leaving unfinished game numbers unused;
paired experiments retain their existing matching-number rules. A hard crash
can still lose work since the latest checkpoint. Graceful Stop saves the run.

Two decks play each other in [Forge](https://github.com/Card-Forge/forge), a free Magic rules engine, with its computer players on both sides. Deck Lab runs its own build of Forge, from a fork (see "Deck Lab's own Forge" below), installed outside the repo at `C:\Tools\forge-decklab` (Forge 2.0.16 with Deck Lab's changes since 2026-11-13, run with the JDK at `C:\Program Files\Java\jdk-26.0.1`). The plain release stays at `C:\Tools\forge` for comparisons (still 2.0.15, and `install.py --release`'s default, so give `--release` a 2.0.16 release folder when building). Forge 2.0.16 cuts an AI decision short at a shared deadline (`game.getAITimeout()`, 5 s) and plays on with what it had decided; the fork prints "AI eval thread at timeout" and counts it in `AiSignals.AI_TIMEOUTS` each time, so such a game counts as hitting a time limit, as a timed-out evaluation did before. `config.json` can change `forge_dir`, `forge_java`, `forge_workers` (16 here; a smaller PC's default is fewer, about one a physical core and 1.5 GB of memory each after 6 GB: `config._forge_workers`, E11-S48; use 12 if the PC is busy with other things), `forge_clock_s`, `forge_pool_idle_s` (900: how long warm workers stay up with nothing to play), `forge_pin` (true: pin each warm worker to one core), `forge_field_inflight` (4: how many opponents a benchmark or paired test plays concurrently) and `forge_variant_margin` and `forge_variant_margin_one` (0.02 and 0.03: what "makes little difference" means for a test of a change against a sample and against one deck). `forge_performance_mode` and `forge_game_patches` are for the overnight run's measurements only; leave them true. `forge_decision_log` (`[]`) names cards whose AI decisions Forge prints (see "The decision log" below). `forge_batch_games` is no longer used (since 2026-10-03); it's kept so older `config.json` files still load.

- Choose **Test** in a saved deck’s header for the standard outside-opponent Forge benchmark. **Deck tests** also offers a paired test of an eligible proposed edit, four-player pods for Commander, and an optional independent XMage cross-check. The estimate and run action are separate. Reading a result starts no games.
- The progress control in the top bar shows runs the viewer may see, including ones waiting for workers. Open it to inspect progress or stop a run you control. Stopping keeps finished games. Admins can stop a hidden run without seeing its decks or owner.
- **The warm pool** (since wave 2, 2026-10-03): with the card log on, the server keeps Forge workers running between games instead of starting a Forge process for each batch, and every matchup waiting takes chunks of games (up to 25) from one queue. The pool starts with the server and its workers with the first games.
  - **Memory:** a warm worker is a Java process that keeps its memory while it waits (up to `forge_xmx`, 1 GB, of heap each, plus Java's own), so after a run there can be up to `forge_workers` of them. They quit after 15 minutes with nothing to play (`forge_pool_idle_s`), and the pool never keeps more alive than the slots other Forge runs on the PC leave free.
  - **Seeing it:** `python -m decklab.lib.forge pool` lists the server's workers (state, slot, games played, heap, idle time), and `python -m decklab.lib.forge status` has a "warm pool" line. **Stopping it:** stopping or restarting the server (`homenet stop` or `restart`) ends every worker; otherwise they go by themselves when idle. A change to `forge_pool_idle_s` takes effect at the server's next start.
  - **Cores:** a worker playing games is pinned to one physical core, the V-Cache cores (logical CPUs 0-15) first; `"forge_pin": false` leaves Windows to place them. Each holds a slot of the PC's budget only while it plays, so an idle worker leaves the CPU to other runs.
  - **When a worker goes wrong** (a game hits the clock or the AI's 5 s, or it crashes), the pool replaces it and plays that chunk's later games again in another worker, with the same seeds. A worker also retires after 2,000 games. If the warm workers can't start at all, the run plays the same games in one-shot Forge processes and says so: on the command line, and on the matchup page's progress and its Playing now rows (`job.fallback` and the Running item's `fallback`, a sentence with no worker counts or names; E3-S26).
  - **How it measured** (the overnight run of 3-4 October): warm, it was 1.93x as fast as wave 1's cold batches on Izzet vs Gruul, 1.17x on Rabbits vs Vampires and 3.39x on Giada vs Finneas; a fresh pool, start-up included, 1.41x on Izzet vs Gruul. Warm workers played the same games as fresh processes (0 differences in 490 Constructed games checked over 3.2 hours), Java used about 20 GB at the 99th percentile with 16 workers, and idle workers quit on time.
  - **Runs from the command line** (`play`, `replay`) play in the server's pool when the server is running and plays the same engine; otherwise, or with `--local`, in a pool of their own that closes when the run ends. If the server stops mid-run, the command-line run finishes in a pool of its own.
- **How a run is split:** with the card log on, a run's games are numbered and cut into chunks of at most 25, never across a block of 25 games (the decks swap seats every 25), and the pool's workers take them as they come free. Without the card log (plain Forge), each run starts up to `forge_workers` Forge processes at once, each playing at least 25 games: with 16, 200 games are 8 processes of 25, 400 are 16 of 25, 800 are 16 of 50, 1,600 are 16 of 100 and 3,200 are 16 of 200.
- **Pausing simulations, or using fewer workers** (Administration, `#/settings`, admins only; `GET/PUT /api/simulations`): **Simulations** lets only admins start runs (the default), anyone, or nobody (paused), for when the PC is busy. It goes by each profile's role, even on the home network. The opening-hand model and saved results stay open to whoever sees their decks, a visible run can be stopped by its starter, a collector with a deck from their own space in it, or an admin. Runs already going carry on. Anyone who can't start one sees why beside each Play or Start, never across the page, in words that name nobody ("Only an admin can start simulations right now."; E10-S34, 2026-10-18). A member's `GET /api/simulations` is only the mode, `may_start`, `why_not` and `may_edit`: who set it, when and the worker counts (`by`, `since`, `workers`, `max_workers`) go only to whoever may change it (an admin, a script). The mode is the database's `simulation_mode` row (with who set it and when; "Set simulations to paused" in the audit trail). While it can't be read (any database error), Deck Lab goes by the last mode it read, else admins only, and says so in Administration (and beside the run controls of those who can't start runs); changing it then answers 503 before the worker limit is touched. **Forge workers** lowers how many Forge processes compute at once, for the whole PC (the command line too), from each run's next chunk of games. The limit is `limit.json` in the slots folder below, and `python -m decklab.lib.forge slots` says when it's set. Forge's processes always run below normal priority, so other programs come first anyway.
- **Forge processes share one budget for the whole PC:** `forge_workers` is the most Forge processes computing at once on this PC, from the page and from every command-line run, in every checkout of the repo. A run that finds them all in use waits, and the page and `play` say "Waiting for other Forge runs on this PC to finish." Each process holds a slot, an OS lock on a file in `%LOCALAPPDATA%\DeckLab\forge-slots` (on Linux and macOS always `~/.local/share/DeckLab/forge-slots`, whatever `XDG_DATA_HOME` says, so the service and a shell share it; never in `decklab/data`). The lock goes away with the process however it ends, even with `taskkill /F`, so a slot is never left taken. The files stay there and are never deleted, which is fine. A process waiting for a slot holds a `want-...lock` file there the same way, and a busy warm pool that frees a slot while someone waits leaves it free for a moment, so a pool with a long queue doesn't keep every slot until it's done. The environment variable `DECKLAB_FORGE_SLOTS` points Deck Lab at another folder (the tests use their own). `python -m decklab.lib.forge slots` shows who holds them.
- **Forge runs below normal priority,** so the PC stays usable during a run, and the opening-hand model takes priority. With nothing else busy it shouldn't slow a run: the timings above were taken with it.
- **Saved Forge 1v1 matchups** retain the two tested lists, engine, games, result and uncertainty. A direct result link (`#/matchup?key=`) opens the saved pair, subject to the visibility of both decks. Files in `decklab/data/forge/results/` keep each pair of lists and engine separate. Editing a deck leaves its older list’s results available.
  - **Earlier engines** (since wave 2): each game now has its own seed and a coin flip for who starts, so games played before 2026-10-03, or with plain Forge while the card log was off, are kept apart from today's. Their results stay as they were, marked "Earlier engine" on the page (a tag only while today's engine has results elsewhere; otherwise one line above the list) and in `list`, and never pooled with new games. Playing more of one starts a new result with today's engine. Per-card numbers count only today's engine's games, and say how many were left out.
  - **Replaying them:** `python -m decklab.lib.forge replay --dry-run` lists every saved matchup played with another engine whose two lists are still current, how many games today's engine needs to catch up, and a rough time; `python -m decklab.lib.forge replay` plays them (low priority in the server's pool, so the page's runs go first). Ctrl+C stops and saves, and running it again plays only what's missing. It refuses while the card log is off. Run it when the PC is free for a while. The 22 matchups (26,094 games) played before waves 2 and 3 were replayed by the overnight run and moved in on 2026-10-04 (see "Replaying, and moving staged results" below); the 37 old results stay, marked "Earlier engine".
  - **What starts a new engine:** a Forge upgrade, the card log turning on or off, and (since wave 3) adopting a card-script override set or a pilot. An adoption only re-keys the matchups whose lists it touches, so `replay` then plays just those.
- **Reading them:** the headline is the first deck's win rate, balanced for going first and second, with its 95% range. Forge's computer players are weaker than people and handle some decks better than others, so compare decks with it rather than treating it as real odds. The page lists each deck's cards Forge's AI never plays. It marks results that mean nothing (a deck whose commander the AI never casts; the Gisa decks were, until Deck Lab's Forge learned to play Ghoulcaller Gisa on 2026-10-11).
  - **Who's ahead** (since 2026-10-03): "<deck> is ahead" when the range leaves out 50%; "About even" when the whole range is within 5 points of 50% (45-55%); otherwise "Not settled yet". When the first two both hold, "<deck> is slightly ahead (by under 5 points)".
  - **Starting player:** the starting player's chance of winning, the average of both decks' win rates going first, with its range. (Before 2026-10-03 it was the share of games the starter won, which misled: Forge's loser starts the next game.) Since wave 2 a coin flip decides who starts each game, so each deck goes first in about half; results of earlier engines, and plain Forge's, still have the loser starting the next game.
  - **Engine notes:** "How these games were played" says which engine played them. A deck Forge's AI plays as a slower, non-aggro deck (its name holds "Control", or its nonland cards average 4 mana or more, counting each different card once and rounding down) is noted; since wave 2 that applies in every game.
  - **How far to trust these numbers:** how far two results of this many games can differ by chance alone; a "Forge pilots <deck> poorly" box for each deck whose cards Forge's AI is known to misplay, with those cards and why; a caveat when both decks hold counterspells (Forge likely understates going first in tempo mirrors); and "Commander results are indicative only" on Commander matchups. The deck page's Analysis tab shows the same "Forge pilots this deck poorly" box. The flag comes from the cards' Forge scripts: a deck is flagged when the AI never casts its commander or holds it back, when it has 3 or more cards that pump the whole team (Overrun-style spells, or permanents with such an ability, which Forge's AI judges one creature at a time), or when 4 in 60 of its cards are kinds the AI misplays (counterspells count half). On 2026-10-03 that's Selesnya Rabbits, The Free Peoples, Finneas, Gisa, the Wretched Ranks precon and Hare Raising.
- **How each card played** (Milestone 8): every run keeps Deck Lab's **card log**, which follows each card through Forge's games without changing them. A matchup's page then has **How each deck's cards played** (its card names open the card viewer), and a deck page's Analysis tab has **How its cards played**, pooled over every saved matchup of that list. For each card:
  - **drawn:** the share of games it reached the hand (the opening hand, a draw, a tutor or a card returned to hand);
  - **cast once drawn** (for a land, played): the share of drawn copies that were cast or played;
  - **stuck in hand:** the share of drawn copies still in hand when the game ended. A copy can be both cast and stuck (cast, bounced, held), and a discarded one is neither;
  - **average turn cast:** each player's own turn number, so turn 3 means the same on the play and on the draw;
  - **win rate when drawn and when not,** and the difference with its 95% range, then a **best estimate**: the difference pulled toward 0, the more so the fewer the games, since most cards' real effect is small. A verdict appears only once the card has 30 games each way. Since 2026-10-03, "won more" or "won less" also needs the card to stand out among the deck's cards (a Benjamini-Hochberg test at 10% false discoveries), as well as a range clear of 0; otherwise it's "no clear difference", and a range clear of 0 that could be chance among that many cards says so. These win rates aren't balanced for going first (that moves them about a point).
  - **in hand by turn 3** (since wave 2, 2026-10-03): the verdict is now "won more/less when in hand by turn 3", comparing games where a copy was in the deck's hand by its own turn 3 (the opening hand, or drawn by then) with games where none was. Long games draw more cards, which made "when drawn" lean toward expensive cards with no effect from the card at all; by turn 3 every game has seen about as many cards. Each card's drawn win rates are still shown after it, and the `cards` command has a "by t3" column. A result kept before 2026-10-03 has no turn-3 numbers, so its matchup page still judges on "when drawn", marked "(leans with game length)". Lands get no verdict and always show their win rates when drawn and when not.

  The deck page leads with what stands out: the spells most often stuck in hand, cards drawn but never cast, and the clearest win-rate differences. For a viewer who may see the deck's space's collection, each spell drawn but never cast lists its **Free replacements** (E3-S25, 2026-10-29: up to 5 pool cards no other built deck or intact product holds, of the same type, a shared colour and mana value within 1, from `GET /api/deck/replacements`; nothing for anyone else), each with **Test this swap**, which opens the editor with the swap as its draft (asking first before replacing another unsaved draft) and its **Test this change** sheet open. Its differences are worked out matchup by matchup, so a card isn't credited for which opponents the deck played most (its two win rates are still every game's). Numbers from fewer than 800 games with the card log are marked early (100 before 2026-10-03); when older games are mixed in, that counts the games with turn-3 numbers ("Early numbers"). Games played before the card log have no card data, so the page says "from N of M games"; **Play N more games** fills them in. Games played with an earlier engine don't count either: the page says how many were left out, and `replay` (above) plays them again.
- **The card log needs the full JDK, version 21 or later** (`javac` and `jar` beside `java.exe`; the JDK above, 26, has them). Deck Lab builds the card log's jar itself, into `decklab/data/forge/cardlog/`, at the start of a run, with the newest JDK it finds (or `forge_java`'s); Deck Lab's Forge (below) uses Java's virtual threads, so it needs that JDK too. The card log is also what the warm pool runs, so without it runs play cold plain-Forge batches as before. It's only used with a Forge build it was checked with: each build of Deck Lab's Forge counts as a Forge version of its own (`2.0.16-decklab-<commit>`), and a stock Forge gets no card log at all. Matchups aren't keyed by the build, though, but by its engine release (see "The engine key" below). **After installing a new build, run `python -m decklab.lib.forge cardlog-check` once:** it plays a few Constructed and Commander games (12 and 3; `--games` and `--commander-games`, at most 25 each) four ways: plain Forge one game per process, the card log with Deck Lab's game-changing changes to Forge off and on, and without the card log, then in a warm worker, and compares them game by game. Until a check passes, matchups still play with plain Forge, without card data, and the page says "Per-card stats are off" and why. `python -m decklab.lib.forge serve-check` runs just the warm-worker part (a warm worker plays the same games as fresh processes), and exits 1 when a game differs.
- **Deck Lab's own Forge** (since 2026-10-11): Deck Lab's changes to Forge live in a fork, [matt439/forge](https://github.com/matt439/forge), cloned at `C:\Projects\forge`, on its `decklab` branch. Its own `decklab/install.py` builds and installs it: that's the `python decklab/install.py` below, run from the fork's folder, not this repo's (a new install's steps are in [SELF-HOSTING.md](../SELF-HOSTING.md), "Forge simulations"). The branch starts from the release Deck Lab uses (tag `forge-2.0.16`, merged in on 2026-11-13) and carries the changes as commits:
  - `AbstractMulligan` without the 100 ms pause Forge takes on every mulligan. It plays the same games.
  - `AiController` runs each AI decision's evaluation on a Java virtual thread instead of a new thread each time. It plays the same games.
  - `AiAttackController` checks the creatures that must attack one after another, in a fixed order, instead of on a new thread pool for each attack. With two or more must-attack creatures, Forge's own order varies from run to run, so this changes games: it's part of the engine (as `attack-requirements-in-order-1`).
  - `Match` builds each library in the deck file's line order (Forge's own uses hash order), through a hook Deck Lab's `DeckOrder` plugs into, and the decks load from a random-number stream of their own, so a changed version of a deck sees the same shuffles as the original. Tests of a change need it. It changes games, so it's part of the engine too (as `deck-order-1`).
  - AI fixes: Ghoulcaller Gisa and God-Eternal Bontu, which stock Forge's AI never cast, are played. Since AI round 1 (2026-10-13) this is the game patch `gisa-bontu-1`: on by default, and with `-Ddecklab.gamePatches=off` Forge's own code plays and the AI leaves both cards out, as stock Forge does. One gap is left open: Forge's `Deck.UnplayableAICards` (in forge-core, which can't see the switch) and Deck Lab's own readers of Forge's scripts still see the branch's scripts, so with game patches off they don't list Gisa or Bontu as cards the AI never casts.
  - **AI switches** (since AI round 1): fixes to Forge's AI that are off unless a list's pilot names them (see "Pilots" below), each by an id in the fork's `decklab/ai-switches.txt` (forge-ai's resources), checked in Java by `forge.ai.AiSwitches`. They're always off with game patches off. `removal-in-combat-1` (the combat-removal fix: on its own turn the AI removes a blocker that would kill its attacker; Forge's own code only does it on the opponent's turn), `etb-harmless-1` (the optional-target fix: a creature or spell whose optional ETB or trigger has no target is no longer refused) and `prowess-precombat-1` (the prowess-first fix, experimental: cheap card draw and burn are cast before combat when a prowess creature can attack). An id's behaviour never changes once a build with it has been used: a change gets a new id (`-2`).

  Until 2026-10-11 the first four were copies compiled into the card log's jar, used only when Forge's jar held the exact class each was copied from. Forge's jar now lists Deck Lab's changes (`decklab/forge-patches.txt`), and the engine id names the game-changing ones from that list. Plain Forge (when the card log is off) plays them as Forge's own code (`-Ddecklab.gamePatches=off`), as its engine has no game patches. The card log's jar holds only Deck Lab's own classes (the card log, the game loop, pilots and start-up hooks), and they use the fork's hooks, so a stock Forge gets no card log and runs play plain Forge. Deck Lab's start-up plugs its pilots into `AiSwitches` (found by reflection, so Deck Lab's Java still runs on an older build without it).

  **The engine key** (since AI round 1, 2026-10-13; engine id version 3): a matchup's key names Forge's engine release, not its build. Stock Forge's is its release (`2.0.15`). A fork build's is its base release and a hash of the `forge-gui/res` files it changed (`2.0.15+res.<12 hex digits>`, from `decklab-build.txt`'s `base=` and `res_sha256=`); the build's game patches are in the key too. So a new build whose changes are all off by default (AI switches) keeps every saved result current, and needs no replay. A fork build from before AI round 1 (no `res_sha256=`) is keyed by its whole build name. When `decklab-build.txt` can't be read, Deck Lab uses the release it remembered for that build, or refuses to start a run. The rule for the fork from now on: a change that plays differently with every switch off is a listed game patch with a new id, gated so `-Ddecklab.gamePatches=off` plays Forge's own code; a change that's off by default is an AI switch.

  **Changing Deck Lab's Forge:**
  1. In a worktree of `C:\Projects\forge`, commit the change with a test in the fork (a scenario or unit test under `forge-gui-desktop/src/test/java/forge/ai/`) that shows it plays Forge's own code with its switch off. A fix meant for Forge itself also gets a branch from upstream's master and a pull request, which the user approves first.
  2. Build it into a scratch folder: `python decklab/install.py --out <scratch folder>` (Maven is at `C:\Tools\maven`; set `JAVA_HOME` first in Git Bash). It builds the jar named after the commit (`2.0.16-decklab-<commit>`), with the branch's card scripts swapped into the release's `cardsfolder.zip`, and never touches `C:\Tools\forge-decklab`.
  3. Check it plays the installed build's games: `python -m decklab.lib.forge engine-check --old C:/Tools/forge-decklab --new <scratch folder> --pair <deck> <deck> ...` (see "engine-check" below). The first time a pair is used, run it with `--old` and `--new` both the installed folder first: that's the noise floor, which shows whether a build repeats its own games for those lists. Accept exit 0, or 3 only where the noise floor gave 3 too (Commander pairs, time limits).
  4. Merge it into `decklab` with `git merge --ff-only` on a clean working tree (a merge commit, or a `-dirty` tree, is another build name than the one checked), then run `python decklab/install.py` there, which installs `C:\Tools\forge-decklab`, and confirm the installed `decklab-build.txt`'s `build=` is the scratch build's.
  5. Run `python -m decklab.lib.forge cardlog-check` here, then put the new version, build and `simjar.source_sha256()` in `simjar.CHECKED`, `CHECKED_BUILDS` and `CHECKED_SOURCE`, so a fresh clone with that build installed has the card log on.
  6. When the new build is the one a new install should download, make its release: in the fork, Actions, **Deck Lab release**, with the build's commit and a draft release (the fork's `decklab/RELEASE.md`), check and publish the draft, then move `simjar.RELEASE` to the build and update the build name and links in [SELF-HOSTING.md](../SELF-HOSTING.md), "Forge simulations". `python -m decklab.lib.forge status` names the build it expects.
  6. A change to what a game patch plays gets a new id in `forge-patches.txt` (forge-game's resources), and a change to an AI switch a new id in `ai-switches.txt`. A new game patch or changed res file re-keys the matchups (engine-check says "Different engine key"); `replay` plays the current matchups again.

  **engine-check** (`python -m decklab.lib.forge engine-check --old DIR [--new DIR] [--games N] [--commander-games N] [--pair DECK DECK]... [--switch ID]... [--game-patches on|off] [--seed N] [--json FILE]`) plays the same seeded games with two installs (`--new` defaults to `config.json`'s `forge_dir`), card log on, and compares them line for line: cardlog-check's lists (25 Constructed and 3 Commander games a pair by default, at most 25) and each `--pair` (two deck ids of one format). `--switch` turns an AI switch on for both seats (refused with game patches off, or when either build lacks it). It prints both builds, their engine releases and game patches, each pair's identical games and first difference, and "Same engine key" or "Different engine key (what differs)"; games that differ under the same key mean "Don't install this build as it is". A Commander game that differs only in lines (same winner, starter and length) or a game that hit a time limit is "can't tell". Exit 0 all identical, 1 a difference, 2 couldn't run, 3 only "can't tell". It writes no results, and doesn't note either install as Forge's version or engine.

  **Moving to a new Forge release:** rebase the `decklab` branch onto the new release tag (or merge it in), fix any conflicts, update `BASE_TAG` in `decklab/install.py`, then steps 2 and 3 (the scratch build and `engine-check`). A new release is always a different engine key, so step 3's "Accept exit 0, or 3" doesn't hold here: `engine-check` is expected to exit 1 with "Different engine key (...)" and no "Don't install this build as it is" line (0 or 3 if no game changed). Only exit 2 (it couldn't run) or a "Don't install this build as it is" line stops the upgrade. `python -m decklab.lib.forge upgrade-check --plan forge-2.0.16` prints these steps for a tag and runs nothing (with `--dir <scratch folder>` it names that folder). Before step 4's merge and install, run **`python -m decklab.lib.forge upgrade-check --dir <scratch folder>`** (E11-S45): the same three checks below against the scratch build. Forge is set up from that folder without noting its version, `cardlog-check` notes nothing either way (the installed build's checked record never changes, and a pass there doesn't count until the check after the install), the overrides check reads that build's card scripts, and the summary names the folder and leaves the replay part out. A blank or missing folder, or `config.json`'s `forge_dir` itself, is refused. A failed `cardlog-check` or `serve-check` means don't install that build (exit 1). An override that no longer fits the new scripts doesn't stop the install (exit 0 when both game checks passed; the summary says so): `overrides make` reads only the installed build's scripts, so it's made again after the install, as below. Then step 4 (the merge and install), and after it, instead of step 5's checks one by one, run **`python -m decklab.lib.forge upgrade-check`** here (since 2026-10-21, E11-S15). It runs `cardlog-check`, `serve-check` and the card-script overrides' upstream check (`overrides check`, see "AI fixes: card-script overrides and pilots" below), in that order and each with its own defaults, going on past one that fails, and ends with one summary: each step passed, failed (with its first line or error) or was skipped (both game checks when Forge can't be started; `serve-check` when `cardlog-check` couldn't build the card log, which it needs too). When saved matchups were played with another engine than today's, it adds `replay --dry-run`'s matchups, games and rough time. It exits 0 only when all three passed, and 1 otherwise. It writes nothing they don't (`cardlog-check` notes its result, as on its own), never runs `overrides make` and never replays: when an override no longer fits the new scripts, `overrides make` makes it again (review its diff in git), then run `upgrade-check` again. Once it passes, put the new version, build and source in `simjar.CHECKED` as in step 5, make its release as in step 6, and run `replay` on an idle PC. Editing `DeckLabSim.java` (or the other Java files beside it) turns the card log off in the same way until `cardlog-check` passes with it.
- **Stopping the server** (`homenet stop` or `restart`, `--stop`, `taskkill` without `/F`, Ctrl+C, Ctrl+Break or closing its window) stops the playing matchups and saves the games they finished, then the warm workers quit. So does Windows logging off or shutting down. Every Forge process ends with the server, even if it's killed from Task Manager or with `taskkill /F`, but then those runs' games are lost.
- To clear the results, delete the files in `decklab/data/forge/results/`. Some are already there from testing on 2026-10-01, played under the Matt and User1 profiles.

### Four-player Commander pods

Open a Commander deck’s **Analysis → Deck tests → Four-player and XMage tests → Choose a pod**.
Keep the selected deck in the pod and choose three other visible Commander
decks, or choose the published precon lineup. The recorded target brackets
must be at most one apart. **Check this pod** opens a review of the lists and game count and reveals **Start**.
For 16, 32, 64 or 128 games, seats rotate between four-game batches.
The simulations setting controls who can start a run. Progress and Stop are
available while it plays. If Start cannot be confirmed, use **Refresh** to look
for the reviewed pod before starting again.

Each saved result shows the four decks' win shares and 95% Wilson ranges.
Draws count in the denominator; clock stops do not, and their counts and failed
batches remain visible. Four-player games do not replay exactly: these are
statistics from Forge's default AI, not predictions for a social table.
Pod runs use cold processes and the shared worker budget. Four-player evidence
has its own results, separate from the 1v1 benchmark.

Stopped or interrupted runs retain completed games. Review the same four
lists and game count to finish the missing games; recovery requires an
explicit resume and refuses changed lists or engine provenance. All four
decks must still be visible to read a result. Pod files live in
`decklab/data/forge/results/pods/`, within the usual member-export/removal
guards. A 16-game rotated pod ran on 18 November. The published-precon lineup
still needs qualification on the installed Forge, and the touch controls await
the household’s phone and tablet walkthrough. [Open checks](../TODO.md#now)

### Saved results and interrupted runs

Open the deck’s **Analysis → Deck tests** to revisit its evidence. Standard
outside-opponent duels, proposed edits, Commander pods and independent
cross-checks each retain their own results. Historical household matchups use
their original tested lists. A viewer must still have access to the decks
identified in a result.

The **Unfinished runs** controls belong to the profile that started the run.
**Play the rest** rechecks the request, permissions, lists and engine before
using the saved checkpoints. **Dismiss** keeps completed games and removes the
offer. An interrupted household field or custom opponent group is historical.
Its starter can dismiss the old recovery offer. Its completed games remain
readable. The private run journal is bounded. The updater checks for busy or
unverified work before stopping the server. [Run recovery](design/run-recovery.md)

Commander Analysis and printed play sheets also list complete **Three-card combos** from a separate cached Commander Spellbook reduction, with total, up to25 findings and its source date. It includes commander-only pieces only in that section, omits unnamed/template pieces and redundant pair-plus-spare recipes, and never raises the counted minimum bracket or flags an early combo. Missing/corrupt data says it was not checked. `python -m decklab.lib.cards update` explicitly refreshes both reductions; page views never download them.

An existing deck editor can **Add cards from another deck…** within its own space. Its lines and **Paste a list** are tickable reviews with guarded by-name availability. Add accounts for the current draft and selected rows; Replace accounts for the selected list alone. Commander identity/duplicate defaults leave questionable lines unticked, with basic/card-text copy exceptions retained. Applying changes only the local draft in one Undo step; normal Check/Save keeps it. Private inventory remains private, and no reusable bundle is stored.

**Analysis → Opening hands and land drops** includes each commander’s cast timing and the spells most often waiting for the right colours despite enough mana. The model explains its assumptions about special mana sources. For the probability of drawing a named card or category by a particular turn, use **Chance to draw**.

### Testing a change to a deck

On **Analysis → Deck tests**, choose **Test a proposed change**. In the editor, use **Compare lists → Test this change** before saving.

- Change the main deck or commander, keeping the same main deck size and number of commanders. A sideboard-only edit has no effect in these best-of-one games.
- It plays the changed version on the saved version's own games: the same seeds, the same seats and the same shuffles, so only the games where a changed card turned up can differ. That's far fewer games than comparing two separate results: on 2026-10-03 a 1-card change to Gruul Ramp needed 92% fewer games for the same precision against Izzet.
- The test uses the format’s standard outside opponents, so a single deck in a new collection can use the same benchmark as every other deck in that format. Review the proposed cards, game budget and opponents before starting. When the sample changes before you start, refresh the setup and review the new opponents.
- The result reports the difference in win rate and its estimated range for the saved checkpoint. Open **Tested proposed list** when the test captured the cards. **Review tested change in editor** checks that the playable base still matches before opening a draft. Find earlier results in **Analysis → Deck tests → Saved change tests**. Saving a list and starting a test are separate actions.
- Command line example: `python -m decklab.lib.forge variant casual/gruul-ramp --remove "1 Fiery Annihilation" --add "1 Rabid Gnaw" --gauntlet standard`. Use `--list FILE` for a whole changed decklist and `--quick` or `--games N` to choose the budget.
- **Size-changing tests, command line only** (`E3-S48`): add `--size-change --games N` (or `--quick`) for a changed Main count. Both arms play the same chosen opponents and fixed count on one verified engine, with independent seed streams. The answer says **not paired**, prints its 95% range and a separate default 5-point equivalence margin (`forge_unpaired_margin`), and warns that the range is wide and many more games are needed. It has one fixed final look, no adaptive `--until` or ordinary `--more`. A same-size change stays on the ordinary paired path. Constructed needs at least 60 cards; Commander still needs exactly 100, so adding or cutting a card without replacement cannot play there. The CLI bounds an experiment to 1,000 cards and 100,000 games per arm. Checkpointed arms have kind `unpaired`, under `results/experiments/unpaired/<test>/`. Independent comparisons have their own outcomes and uncertainty.
- **Unchanged-list control, command line only** (`E3-S45`): `forge variant <deck> --placebo --against <deck> --games N` (or `--gauntlet standard`, with `--quick` available) runs the unchanged list through the actual paired coordinator, preserving its original DCK order. All control games and summaries stay under `results/experiments/placebo/`. `--noise-floor FILE` accepts the JSON report from an explicit same-install `engine-check --old DIR --new DIR --pair A B --json FILE`; its exact list/pilot/engine identity must match. Reports compare the observed paired difference/range with the finite check's winner/outcome disagreements; zero observed disagreements are never proof of exact zero noise or a validated decision threshold. Missing/mismatched receipts say the noise floor is unknown and claim no equality. No control judges a card change or enters the page's normal test list.

- The command line can use a saved outside sample with `--gauntlet <sample id>`. Its base games and paired tests are stored separately in `decklab/data/forge/gauntlet/results/`. The answer includes differences by colour, number of colours, style and tier for the opponents in that sample. A trial deck’s own precon is left out.
- It needs Deck Lab's Forge, whose engine includes `deck-order-1` (the `Match` change in "Deck Lab's own Forge" above); with a Forge build without it, tests refuse to start.

### The gauntlet

Choose **Test** in the deck header to open **Forge gauntlet** for the selected list. It uses a balanced sample of outside decks. Read the results by colour, number of colours, style and tier. [Gauntlet design](design/gauntlet.md)

- **Commander:** EDHREC's average decks of its top 100 commanders, `core` (Bracket 2) and `upgraded` (Bracket 3), plus the newest 60 Wizards Commander precons from MTGJSON as a Bracket 2 anchor. Each average deck is fixed to exactly 100 cards inside its commander's colour identity, and every fix is recorded. A `core` deck or precon whose minimum bracket is above 2 is re-tiered to `upgraded`, with the reason. Games are 1v1, like every Commander matchup.
- **60-card:** Forge's bundled quest precons and duels (tiers `precon`, `easy`, `medium`, `hard` and `very hard`). The catalogue keeps every difficulty of a duel title; a sample takes only one of them, the one nearest the tiers asked for.
- A deck the AI can't pilot (its commander unplayable, a card Forge doesn't know, more copies it won't play than 5% of the list: 3 of 60 cards, 5 of 100) or with a name that isn't Scryfall's is left out, and the build says why. Each kept deck is tagged with its colours and a primary style (`aggro`, `midrange`, `control`, `combo` or `ramp`, from approximate thresholds), plus EDHREC's themes for Commander.
- Outside opponents are catalogue lists. They add no cards or decks to any collection. Benchmark games live in `decklab/data/forge/gauntlet/results/`, and a group’s range applies to the sampled opponents.

**Building and refreshing the catalogue** (command line only; no page ever fetches):

```
python -m decklab.lib.forge gauntlet build [--format commander|constructed|all] [--source edhrec,precons,forge] [--top 100] [--refresh] [--dry-run]
```

It writes `decklab/data/gauntlet/catalogue-commander.json` and `catalogue-constructed.json`, then prints the counts by tier, colour and style and each deck left out with why. EDHREC's raw pages are cached under `decklab/data/gauntlet/sources/edhrec/` (commander pages in the EDHREC ideas' own cache), MTGJSON's precon lists in `decklab/data/mtgjson/` (the Collection page's precons' cache, with its own ages). EDHREC is asked one request a second: a first Commander build is about 300 requests, so about 5 minutes. The top list is cached 7 days, each average deck 30 days (they change slowly, and a stable catalogue keeps its results' keys stable), and a failed fetch keeps the older copy. `--refresh` fetches EDHREC's pages again unless they were fetched in the last hour; it doesn't refetch MTGJSON's precons, which keep their own cache. `--dry-run` fetches nothing and writes nothing: EDHREC comes from its cached copies only, and the precons from Deck Lab's Forge's `res/quest/commanderprecons` (MTGJSON's cache isn't read), so a dry run's Commander precon counts and order can differ from a real build's, and it needs Deck Lab's Forge. `--format all` (the default) builds only the formats the chosen sources serve, so `--source edhrec` leaves the 60-card catalogue alone; a format none of the sources serves (`--format commander --source forge`) is refused. A build of some of a format's sources keeps the saved catalogue's decks of the others (`--source edhrec` keeps the precons), and when a source gives no deck at all (EDHREC unreachable with no cached copy) nothing is saved and the old catalogue stays: the command exits 1. Forge's card scripts are needed to screen the decks: without them every deck is saved not playable, "not screened". It needs the card data (`python -m decklab.lib.cards update`) and, for 60-card, Deck Lab's Forge. The catalogue is a file on the PC that builds it, so the live server PC needs its own build.

Before saving (and on a `--dry-run`), a build also prints what it would change against the saved catalogue (E3-S43): how many opponents' lists changed, joined and left, and whether the format's standard sample would change (how many of its opponents would leave, join, or stay with a changed list). Results are kept by list, so those against opponents that stay unchanged still count and the others are set aside until played again (the deck page says so, E3-S34). A build that fails prints no difference, and the first build says there is no saved catalogue to compare with. A dry run's difference is of what it read (cached EDHREC pages, Forge's precons), so for Commander it can name changes a real build wouldn't make.

**Looking and sampling:** `gauntlet list [--format F] [--tier T] [--colours WUB] [--styles S] [--all] [--json]` and `gauntlet show <gauntlet id> [--json]`. `gauntlet sample [--format F] [--size N] [--colours WUB] [--styles aggro,control] [--tier T] [--seed S] [--json]` draws and saves a sample (`decklab/data/gauntlet/samples/`), deterministically: one deck per colour group first (mono, pairs, shards, wedges, four or five colours, colourless), then every style to at least 2 decks where it can, then the most popular. The defaults are 20 `core` and `upgraded` decks for Commander and 24 `medium` and `hard` duels for 60-card; `--size all` takes every playable deck of the chosen filters (Commander only). Its id, `sample:<12 hex>`, names the catalogue version, filters, size and seed, so the page and the command line play the same set.

**Playing and reading:**

- `gauntlet plan <deck-id> [--sample ID | filters] [--budget fixed:N]` prints what a run would play and its time; `gauntlet play <deck-id> [same options] [--inflight N] [--local]` plays it (the default budget is `fixed:100`, 100 games against each opponent); `gauntlet view <deck-id> [--sample ID | filters] [--by colour|identity_size|style|tier|opponent] [--json]` shows the results. Without `--sample`, the filters draw (and save) a sample. `--standard` (on `sample`, `plan`, `play` and `view`) names the standard sample below and can't be given with `--sample`, `--size`, the filters or `--seed`.
- **The standard sample** (E3-S33): for Commander 20 opponents from `core` and `upgraded`, for 60-card 24 `medium` and `hard` duels, both with seed `''`, the same for every deck of the format so that results compare across decks and before and after an edit (Matt, 2026-11-03). It's the default draw of the page, the API and the command line; `gauntlet play <deck-id> --standard` fills exactly the page's sample.
- The view gives the headline first: the equal-weight average over all the sample's opponents with its range, how many have games out of how many, and how many the deck is ahead of, even with, behind and not settled against. Then it gives each opponent's win rate, hardest first, and each group's equal-weight average with its range and the spread across its opponents. A group of one says "one opponent, not a group".
- Choose **Test** in the deck header to open the standard sample. Choose 50, 100 or 200 **Games per opponent**, review the estimate, then choose **Start Forge gauntlet**. The queued benchmark uses the opponent lists verified at Start. Open **Results by group and opponent** for the breakdown. An admin builds the catalogue on the server PC before a first run. Older bookmarks to a saved custom sample still show its evidence. New runs from the deck use the standard sample.
- On the command line, `gauntlet plan|play|view <deck-id> --same-commander` selects playable catalogue decks with the same commander or commander pair as the selected deck. A precon trial’s own published list is excluded. This operator option uses its own sample ID.
- The standard-sample summary reports the tally, hardest opponents and any caveat from saved games. `GET /api/gauntlet/summary?id=&version=` can also report a sample that is unconfigured, untested, partially tested or playing. A reader who cannot see the deck gets its ordinary missing-deck response.
- **How fast it wins and loses** (E3-S51, 2026-11-12): under the headline, and on each group and opponent in **Forge gauntlet**, the median round of games won and of games lost with the middle half ("Wins on turn 8 (7–10), loses on turn 11 (9–13)"), from the saved games' round counts (`lib/forge/views.py`'s `clock`; a group's and the overall figure pool their opponents' games, never averaging medians, and leave out opponents whose results don't mean something). Draws, timeouts, errors and games without a round count are left out and counted, on every line ("Left out: 2 draws."; when no game was won or lost the overall line says so and still counts them); a side with fewer than five games shows its count and no median. It's labelled "simulated Forge games, turns each" (Commander: "simulated Forge games, 1v1, turns each", with a note that the gauntlet isn't a four-player pod). `GET /api/gauntlet` carries each `clock` and the answer's `clock_label` and `clock_note`.
- **Kept through a change** (E3-S34): when the list has changed since its last standard-sample test, the summary and detailed results keep the previous list's figure, muted ("The list changed since its last test (<date>). Before: 41% (33–49).", found among the deck's last 20 earlier lists in its last 200 saved revisions, a deck made again under a deleted one's id not counted), with Play under it; after a re-test they show "Before this change ... · Now ..., same N opponents", over only the opponents both lists played, and mark an opponent **Moved** only when its two ranges don't overlap (both meaningful). Results from an older Forge, other settings, another AI pilot or an opponent's list changed in a catalogue rebuild are said to be so instead of vanishing, and the newest group of one engine may show muted as a before-figure; an opponent re-tested under today's Forge drops out of that, and when the list and Forge both changed the earlier list's older results are said ("The list changed since its last test. Results from an older Forge aren't shown."). The summary's states gain `stale_list` and `stale_older`, and both answers carry `before`, `compare` and `older`.
- **Earlier outside tests** on the same deck lists recorded standard and custom samples, including older Alternative lists. Expand a receipt to see the games added by those runs and the accumulated games, engine and win-rate range for each saved pair. **View tested list** shows the cards when the result captured them. These receipts use the original list and pair identifiers and can be read without the current opponent catalogue.
- **Earlier lists** (E3-S50, 2026-11-12): under the standard sample's results on the Analysis tab, **Show earlier lists** reads `GET /api/gauntlet/history?id=&version=` once (no timer) and shows a short timeline: this list, then up to 8 earlier saved lists with standard-sample results, newest first, each with when it was saved, its figure and range and how many opponents it was tested against. Between each two neighbours it lists the cards added and taken out (Commander and Deck, by name) and, when both have figures, both figures over only the opponents both were tested against (how many moved, as above); a pair with no opponent in common is left uncompared. A list tested only under an older Forge, other settings, another AI pilot or a rebuilt catalogue is shown muted, without a figure. It reads the same revision walk and bounds as E3-S34 (and at most 12 earlier lists with run notes), and says "Not every earlier list was looked at, so this isn't every list." when a bound stops it. Saved games only: it never plays, plans or saves; a hidden deck answers 404 before anything is read, and it names no revision number, who saved one, its message, an opponent or another house deck.
- The results identify the catalogue by its build date and short digest. Library tiles and the **Strongest vs popular decks** sort use each format’s standard sample. Open a deck’s **Analysis** tab for the underlying games, opponents, list and uncertainty.

**Time estimates** (the dev PC, 16 workers; the live spare PC is slower and untested):

| Run | Games | Time |
|---|---:|---|
| 60-card, 24 opponents × `fixed:200` | 4,800 | about 5–6 minutes |
| 60-card, 24 opponents × `fixed:400` | 9,600 | about 11–12 minutes |
| Commander, 20 opponents × `fixed:100` | 2,000 | about 67 minutes one game at a time (about 2 s a game); in parallel, a first run on the dev PC (4 opponents × 10 games, 2026-11-02) played about 40 games a minute, so roughly 50 minutes; larger samples not yet measured |

At 100 games an opponent, each opponent's range is about ±10 points, and a group of 5 about ±4–5 points from game noise alone. `plan` uses the saved rates once there are any and says "not yet measured" until then. The page defaults to the standard sample at `fixed:100` (Settle it). An operator’s Commander All sample (about 200 opponents × 100 games) can take many hours. The live spare PC has its own catalogue and results folder, so it needs its own `gauntlet build` and its throughput measured (TODO.md, `FG#4`).

### AI fixes: card-script overrides and pilots

Forge's computer players misplay some cards, and Deck Lab has two ways to help them (since wave 3). Both change the games, so neither is used until the owner adopts it, from an experiment's numbers.

- **Card-script overrides** are Forge's own card scripts with a small AI edit, kept in `decklab/lib/forge/overrides/<set>/` and listed in `overrides/sets.json` (each set's `status`, why, and each file's card, the SHA-256 of Forge's script it was made from, and the exact edits). Before each run Deck Lab copies the adopted sets' files into its Forge user folder (`decklab/data/forge/user`; `overrides.ensure_deployed`, on every run), which Forge loads over its own scripts. A file isn't used while the installed Forge's script differs from the one it was made from (after an upgrade, say); the Forge box on the page names it.
  - **Adopted:** `fiery` (Fiery Annihilation, 2026-10-03) and `remove` (Devout Decree and Beast Within, 2026-10-04): Forge's AI used to never cast these. **Experiments:** `etb`, `etb-flagged`, `tgt`, `tgt-gift`, `flash` and `hints`; since AI round 1, `etb-tfp` (Fires of Mount Doom, Éowyn, Fearless Knight and Samwise the Stouthearted, for The Free Peoples), `etb-tfp-jailer` (Palace Jailer) and `cmdr-hints` (Primal Might fights; Puca's Mischief was checked and left out).
  - `python -m decklab.lib.forge overrides` lists the sets; `overrides check` says whether every file is Forge's script with its edits; `overrides make [--set S]` makes the files again from the installed Forge (after an upgrade); `overrides deploy` puts the adopted sets in the user folder now and prints their hash (every run does this anyway).
- **Pilots:** each list can be played by its own AI profile (Forge's Default, Cautious, Reckless or Experimental, or Deck Lab's DLAggro, DLTempo and DLControl) with switches: `team-pump-1` (the team-pump fix: Forge's own AI judges an Overrun-style spell one creature at a time, and this judges it as a whole) and `aisim-hybrid-1` (a look-ahead AI, experimental and about 3.6 times slower). Since AI round 1 a pilot may also name the fork's AI switches (see "Deck Lab's own Forge" above): `removal-in-combat-1` (combat-removal fix), `etb-harmless-1` (optional-target fix) and `prowess-precombat-1` (prowess-first fix, experimental). They're set per list in `decklab/simulation.json` (`"pilots": {"lists": {"casual/selesnya-rabbits": {"profile": "Reckless", "switches": ["team-pump-1"]}}}`, keyed `"<deck id>"` or `"<deck id>@<version>"`). A fork switch is adopted for a list the same way, after a paired experiment: only that list's side changes, so only its matchups re-key. A run refuses a switch the installed build doesn't have, and any fork switch with game patches off. Every list plays Forge's Default with no switches today, except The Free Peoples, with `etb-harmless-1` (adopted 2026-10-21 after AI round 1's E4: [forge-trial/ai-round1-results.md](forge-trial/ai-round1-results.md)). `python -m decklab.lib.forge pilots` lists each list's pilot, what's available and which AI switches the installed build has; `pilots --check` exits 1 when the file has a bad entry.
- **Experiments:** `python -m decklab.lib.forge experiment <spec.json>` plays each arm (override sets, pilots, other seeds or config settings) on a control result's own games and seeds, and writes `experiment.json` and `report.md` in `decklab/data/forge/experiments/<name>/` with each named card's cast rate and win rates, the paired matchup difference, speed and AI timeouts, and a recommendation for each override or pilot arm: **adopt**, **don't adopt** or **more games** (`--dry-run` lists the games first). Arm results never mix with matchups. The spec's format is in `forge-trial/sim-wave3-contract.md` §12.1; the overnight run's specs (`inputs/exp-*.json` in its folder) are examples.
  - **Time guide:** `--dry-run` estimates only remaining games, with an additive `estimate` in `--json`. It labels measured control speed, prior-arm/control proxies, format fallback or mixed sources, plus configured/assumed/unknown workers. Positive sub-minute work says under 1 minute; no work says 0. Per-job times are added as a serial budget; overlapping pair jobs can reduce elapsed time. The heuristic range excludes queue wait, cold startup, deployment and changing shared load. Arbitrary configuration arms or unavailable timing leave the complete estimate unknown; row estimates are not a partial total. Optional timing failures leave the game plan usable.
  - **Local worker assumption:** with `--dry-run --local`, an arm changing only `config: {"forge_workers": N}` can use the format fallback at its positive integer requested worker count. Text and JSON keep those arm workers separate from baseline workers. This assumes requested local capacity before worker caps, available chunks, contention and shared PC load; it does not verify actual activity. Saved arm/control throughput is never reused or scaled for this configuration arm. Other configuration combinations, unknown formats or missing local intent keep the complete estimate unavailable.
  - **Dry-run safety:** experiment planning reads the expected existing engine/run-folder identity without deploying overrides, creating folders, remembering metadata or starting games. If that identity cannot be confirmed, it reports the remaining count as unknown before reading cached controls. A plan does not prove an edited arm remains compatible with its existing results folder; real-run validation remains separate.
- **Local simulation settings.** To configure this installation’s pilots, copy the tracked `decklab/simulation.json` to the gitignored `decklab/simulation.local.json`, or start from `decklab/simulation.example.json`. The local file replaces the entire document. An unreadable or malformed file reports an error. Copy the local file separately when moving an installation.
- **Adopting a fix** (the owner's call):
  1. Set the set's `"status"` to `"adopted"` in `overrides/sets.json` (say why), or add the list's pilot to `decklab/simulation.json`, and commit. Both files are read again when they change, so nothing needs restarting, and a warm worker started with other override files never plays the new engine's games.
  2. That changes the engine of every matchup whose lists hold the set's cards (or that holds the piloted list), and those results show "Earlier engine". `python -m decklab.lib.forge replay --dry-run` lists them; `replay` plays them again, on an idle PC. Adoptions are best decided together, so one replay covers them.
  3. On 2026-10-04 adopting `remove` re-keyed 13 matchups, about 20,000 games to replay.

### The decision log

Since AI round 1 (2026-10-13) Forge can say what its AI weighed for chosen cards, to count the chances it had to cast them and why it passed. For each ability of a named card the AI weighs when it has priority, it prints `DLAI|1|<turn>|<active seat>|<phase>|<seat>|<decision>|<api>|<card>`. These lines change no game, and every reader of Forge's output passes over them.

- Turn it on for one command with a JSON file named by `DECKLAB_CONFIG_EXTRA`, such as `{"forge_decision_log": ["Pearl of Wisdom", "Preordain"]}` (`["*"]` for every card), and `--local` (the server's warm pool doesn't have the setting, and Forge reads the names once per process, so each new list needs a fresh launch). It needs the card log. Experiments tee their logs with it on.
- `python -m decklab.lib.forge decisions <logs>/<arm or control>/<matchup key> [--card NAME]... [--json]` prints, per card, the games with an opportunity, the opportunities, how many the AI took, the decisions it passed with (most common first), and both per phase and per seat.
- An opportunity is one card in one priority window with a decision other than "can't play it", "can't afford it" or "not at this speed". It doesn't mean the AI could pay: a card it can't afford usually shows its ability's own refusal. Instants are weighed in every window, so compare them per phase.
- Limits: a mirror (one list on both sides) can't be split by card name, so judge it on the matchup only; and after an AI timeout a line can land in the next game (rare).

### Replaying, and moving staged results

- `replay` (above) plays again, with today's engine, every saved matchup whose lists are still current and whose result is another engine's: after an adoption, a Forge upgrade or the card log coming back. It plays only what's missing, so it can be stopped and run again.
- **Staged results** are results played somewhere else, such as the overnight run's staging folder, to be moved into the real one only once their checks pass. `python -m decklab.lib.forge staged-move --from <folder> --dry-run` lists what would happen, and without `--dry-run` it moves them:
  - it first puts the adopted overrides in Deck Lab's user folder, then works out each file's key with today's engine;
  - it moves the folder's matchup results of today's engine and its `field/` notes, and never moves results of earlier engines, tests of a change (`paired/`) or experiment results;
  - a file whose key isn't today's (an adoption or a pilot change since it was played, say) is **stale** and stays, naming what differs; `replay` plays it later;
  - a file whose key is already in the real folder is skipped and listed; `--hold <file>` leaves the keys listed in that file behind.
  - Stop the background server while moving. On 2026-10-04 it moved the overnight run's 29 matchup results and 2 field notes; a copy of the folder from before is in `decklab/data/forge/results-backup-2026-10-04/`.

### Time estimates (`rates.json`)

The rough times for Forge duels and proposed changes come from one estimator. A pair's own saved runs give its speed when it has any; otherwise its lists' speed class does (fast, medium, board-heavy or Commander), at the rates in `decklab/data/forge/rates.json`. Since 2026-10-04 that file holds the overnight run's measured warm rates: 1,426.3 games a minute for Izzet vs Gruul (fast), 157.3 for Rabbits vs Vampires (board-heavy) and 232.6 for Giada vs Finneas (Commander). Without the file, wave 2's defaults stand. To refresh it after another measured run: `python decklab/forge-trial/overnight.py report --out <run folder> --write-rates decklab/data/forge/rates.json`. The times are a guide, not a promise.

### The overnight run (measuring on an idle PC)

Speed, and checks that need many games, are measured by one unattended run on an idle PC, overnight: `decklab/forge-trial/overnight.py`, with its runbook in [forge-trial/sim-combined-run.md](forge-trial/sim-combined-run.md) (§3 the daytime preparation, §4 the start, §10 the morning after). It ran on the night of 3-4 October 2026 to measure waves 2 and 3 before they merged; PLAN.md's wave 3 entry has what it found.

- **Where:** in a git worktree of its own at the commit under test (`C:/VSProjects/TCC-wt/w3-run` that night), with its own data folder: card data copied in, `cardlog-check`, `overrides deploy`, `overrides check` and `pilots --check` run there first. It writes everything under that worktree's `decklab/data/forge/overnight/<date>/`, copies the real results into a staging folder there, and never writes the real ones. Its test servers use 127.0.0.1 ports 8643 and 8644.
- **Steps:** `overnight.py prepare --out <folder> --main <main checkout>` resolves the plan against today's lists into `inputs/` (variants, ladders, experiment specs, estimates) for review; `plan --out <folder> --budget-h H` shows each item's estimate against the budget; `preflight` runs the start-up checks alone; `supervise --out <folder> --budget-h H --deadline HH:MM --main <main checkout>` runs it. A `--smoke` run first plays every item at a tiny size.
- **While it runs:** it waits for the PC to be idle (10 minutes without input; `--no-idle-gate` skips that wait), starts no new step while the PC is in use, and after 5 minutes of use stops the running step, to redo it later. It keeps the PC awake. It stops the background server at the start if it's running, and starts it again at the end. It only ever ends its own processes. A file named `STOP` in its folder stops it gracefully (the running step keeps its games, then it writes the report); closing its window ends it at once, and `overnight.py clean --out <folder>` then ends anything left over.
- **After it:** `overnight.py status --out <folder>`, then `REPORT.md` in the folder: the verdict (PASS, FAIL or INCOMPLETE) and every merge gate first, then the timing, the soak, the replay, the experiments and the next steps. `supervise ... --resume` carries an INCOMPLETE run on another night; `supervise ... --only <items>` re-runs some items into a new folder (the re-check of 2026-10-04 did that with the timing legs, the replay and the soak). `report --out <folder>` writes the report again.

## From outside the home

Optionally publish your configured hostname (for example https://decklab.example.com) through Cloudflare Tunnel and Access. Cloudflared connects out from the server; no router port-forward is needed. Use the numbered [SELF-HOSTING walkthrough](../SELF-HOSTING.md#10-from-outside-your-home-optional) for a new tunnel, then this section as the reference.

- **Who gets in:** your Access application and Allow policy control permitted emails and session length for each published hostname. Keep its protection enabled while the tunnel runs. Deck Lab also maps a verified email to an existing profile and applies that space's permissions; Access login never makes private data Public.

- **Two listeners:** the home network normally uses port 8642 and offers only the configured home profiles in **Who are you?**. Profiles with a separate personal space use the tunnel, on the home Wi-Fi too; the home listener refuses a request naming them and points to the configured public hostname. The tunnel has a listener of its own on `127.0.0.1:8644` (`"access"` in `config.json`: the team, the application's AUD tag and the port), which only this PC can reach. Every request there, pages and pictures included, must carry Cloudflare Access's signed login (the `Cf-Access-Jwt-Assertion` header or the `CF_Authorization` cookie). Deck Lab checks it itself (`lib/access.py`: the signature against the team's published keys, the AUD tag, the team, and the expiry, with a minute's leeway) and looks its email up in the profiles' `"emails"` in `config.json`. A missing or bad login gets 403; an email no profile has gets 403 "This email isn't set up in Deck Lab", so adding someone means both the Access policy and their profile's `"emails"`. A visit through the tunnel is always its login's profile: whatever profile a request names is replaced by it, and another profile's settings and wishlist can't be changed. `GET /api/me` says who is asking and what they may change (`{"profile", "name", "remote", "may"}`; at home for the profile the viewer header names, else no profile and a request naming nobody's `"may"`: everything for a script, nothing otherwise). Only the home listener makes a script (loopback, `X-Deck-Lab-Script: 1`, no viewer): the tunnel's listener is on `127.0.0.1` too, but the header gets nothing there. On Linux, where other users of the PC (and their services) reach `127.0.0.1` too, the header counts only from a connection owned by the same Unix user as the server (found in `/proc/net/tcp` and `tcp6`, `lib/home_scope.py`); anyone else's request names nobody, and the log says so once for each user id. Windows is unchanged. Every write route checks that profile's role (see "People's own collections").
- **The home listener answers only the home network** (E11-S58, 2026-11-01, on every system): loopback, 10/8, 172.16/12, 192.168/16, 169.254/16, fe80::/10 and fc00::/7 (an IPv4 address mapped into IPv6 counts as the IPv4 one), plus `config.json`'s optional `"home_networks"` list of CIDR networks (`["100.64.0.0/10"]` for Tailscale or another VPN). Any other address gets 403 "This address only takes visits from the home network.", naming nobody, and the log names each refused address once. On Windows this sits behind the network setup's firewall rule for the local subnet; on Linux, where a firewall is often off, it's the boundary itself. The tunnel's listener checks Access logins instead and isn't affected.
- **Fails closed:** the home listener refuses (421) any request carrying Cloudflare's headers or naming decklab.example.com, so a tunnel still pointed at port 8642 can't hand out the home network's no-login editing. The server doesn't start `cloudflared` at all while its `config.yml` sends either hostname anywhere but `http://127.0.0.1:8644` (the log says `Tunnel: NOT STARTED` and why), or while the tunnel's listener isn't up.
- **A second lock:** the tunnel's config also requires a valid Access login for that application (`originRequest.access`, with the team name and the application's AUD tag), so `cloudflared` refuses a visit that somehow skipped the login.
- **No frames, and a content policy** (E11-S63, 2026-11-10; `_send` in `lib/server_http.py`): every answer on both listeners carries `X-Frame-Options: DENY` and a `Content-Security-Policy` with `frame-ancestors 'none'`, so another site can't show the real page in a frame and borrow a signed-in person's clicks (the cross-site write check can't see that). An HTML answer's policy loads scripts, styles, fonts and connections only from Deck Lab itself, and pictures also from `data:` and `blob:`; the home listener's page may also read the wake gate's address (`config.json`'s `"wake"` `"gate"`, for its `/__status`; only a plain `http(s)://host[:port]` is ever added, and never on the tunnel's listener); every other answer's is `default-src 'none'`, and a card symbol (`/sym`) keeps its own sandboxed one. So the page has no inline script (the theme's is `web/theme-boot.js`) and no `style=""` attribute, in `index.html` or written by a script: `el()` sets a `style` through the element's style object, which the policy allows (`test_web.test_the_page_fits_its_content_security_policy`). A `Permissions-Policy` leaves the page the camera, for scanning cards, and turns off the microphone, location, payment, USB and motion sensors. Only the tunnel's listener sends `Strict-Transport-Security` (a year, this host name only, no preload); the home listener is plain http and never does. A browser reports anything the policy blocks in its console ("Refused to load…", "Refused to apply inline style…"): check there first when a picture or a bar's width goes missing after a change to the page.
- **Starts and stops with Deck Lab:** the server starts `cloudflared` when `"tunnel"` in `config.json` names its config file and the server is on its usual port (`lib/tunnel.py`). On Windows it runs with no window in the server's Job Object, so it ends with the server (`stop`, `restart`, logging off, a crash). On Linux it ends with the server through the service's cgroup (`KillMode=mixed`); a server run in a terminal and killed outright (`kill -9`) can leave it running. It runs at below-normal priority (nice 10 on Linux). Its lines go to the server's log, starting `Tunnel:`. If it exits by itself, the server starts it again after 30 seconds. While Deck Lab (or this PC) is off, a signed-in visitor gets the **off page** below (deployed 2026-10-17); if it's rolled back, decklab.example.com shows a Cloudflare error (1033 or 502) after the login.
- **`status`** has Tunnel lines: OK when https://decklab.example.com answers with Access's login; PROBLEM if Deck Lab answers there with no login (stop Deck Lab at once and check the Access application); WARN when the tunnel isn't connected. Then whether `config.yml` sends the hostnames to `http://127.0.0.1:8644` (PROBLEM if not, or if `"access"` is missing), and whether the tunnel's listener refuses a visit without a login (OK), answers one (PROBLEM: something else has the port) or isn't listening (WARN).
- **Files outside the repo**, in `C:\Users\player\.cloudflared\`: `cert.pem` (this PC's login to the Cloudflare account, for managing tunnels), `<tunnel id>.json` (the `decklab` tunnel's credentials; keep both secret) and `config.yml` (the tunnel, its two hostnames, both to `http://127.0.0.1:8644`, the tunnel's listener, and the second lock). `cloudflared` was installed with `winget install Cloudflare.cloudflared` and runs with `--no-autoupdate`, so update it now and then with `winget upgrade Cloudflare.cloudflared` (then restart Deck Lab). On a Linux server PC they're in `~/.cloudflared/` (`chmod 600` the credentials and `cert.pem`), `config.yml`'s `credentials-file:` must be that PC's path (the tunnel doesn't start, and `status` shows a PROBLEM, while it's missing or a Windows path), and `cloudflared` comes from pkg.cloudflare.com (`sudo apt upgrade cloudflared`, then restart Deck Lab). Deck Lab looks for it on the PATH and in `/usr/bin`, `/usr/local/bin`, `~/.local/bin`, `/snap/bin` and `/opt/cloudflared`. `homenet status` shows the installed `cloudflared` version (E11-S88) and warns, with the upgrade command for its platform and install, when the version is more than a year old: Cloudflare supports only versions within a year of its newest release, and one that never updates itself may stop working when support ends. The smoke test notes the same as a warning, never a failure; a version that can't be read is shown as unknown. The one-year limit is a reviewed fact (`decklab/lib/tunnel.py`'s `SUPPORT_DAYS` and `SUPPORT_POLICY_CHECKED`, indexed in `lib/stats/reviewed.py`).
- **The off page** (story E11-S02; `decklab/cloudflare/`): a small Cloudflare Worker, `decklab-off-page`, on the routes `decklab.example.com/*` and `www.decklab.example.com/*`. Access stays in front: it runs before the Worker, so a visitor who isn't signed in still gets Access's login, and the Worker never answers a request without Access's login (header or cookie) itself. It passes every request to the PC unchanged (headers, the login and the body, redirects not followed) and returns Deck Lab's answer as it is. Only when the answer is Cloudflare's own error (502, 503, 504, 520-523 or 530 *without* the `X-Deck-Lab-Origin: 1` header Deck Lab puts on every answer it sends, `server_http.ORIGIN_HEADER`), or the PC can't be reached at all, does it answer 503 itself, never cached: under `/api/` with `{"error": ..., "reason": "off"}` (the page then shows **Deck Lab is off** and tries again every 15 seconds), for a page load with a plain "Deck Lab is off" page that names nobody, checks `/api/status` every 30 seconds while it's on screen and opens Deck Lab by itself when it answers (or has a **Try again** button), and otherwise with a short text. Deck Lab's own 502s and 503s (the database down, the card data loading) and a 524 (Deck Lab slow, not off) always pass through. `https://decklab.example.com/__decklab-off` (behind Access) shows the off page without asking the PC.
  - **Files:** `worker.mjs` (the Worker, no dependencies), `off-page.mjs` (the page), `waking-page.mjs` (the page while the PC is being woken: "Sleeping and waking on request" below), `test/worker.test.mjs`, and `wrangler.toml` (the routes, as placeholders; no `workers.dev` or preview address, no logs, no telemetry). Its tests: `node --test "decklab/cloudflare/**/*.test.mjs"` from the repo root (also run by `decklab/tests/test_cloudflare_worker.py`, skipped without Node). `cd decklab/cloudflare` then `npx wrangler@4.151.1 deploy --dry-run --outdir <scratchpad folder>` builds the bundle without deploying (`.wrangler/` and `dist/` are gitignored).
  - **Deploying** (done 2026-10-17 through Cloudflare's API instead of wrangler: the committed `worker.mjs` and `off-page.mjs`, `main_module` `worker.mjs`, the compatibility date and no logs as in `wrangler.toml`, workers.dev and preview addresses turned off, and both routes with `request_limit_fail_open`; redeploy after a change as below, since wrangler uploads the same; the zone is on the Free plan, which has room: 100,000 requests a day): first make sure the running server sends the header (`curl -sI http://127.0.0.1:8642/api/status` shows `X-Deck-Lab-Origin: 1`, with `/api/status`'s `build.*_dirty` false), since without it the Worker would hide Deck Lab's own 502s and 503s. Then `npx wrangler@4.151.1 login` (a browser login, kept outside the repo; it isn't `cloudflared`'s `cert.pem`) and `npx wrangler@4.151.1 whoami`; from `decklab/cloudflare`, `npx wrangler@4.151.1 deploy --config wrangler.local.toml` (see **The real routes** below). In the dashboard (the zone, Workers Routes) check that both routes name `decklab-off-page` and set the request-limit failure mode to **Fail open**. Check: a private window still gets Access's login (and `status` still shows its Tunnel OK line); a signed-in phone browses, saves a deck edit and uploads an accessory photo (so the login still passes the second lock); `/__decklab-off` shows the page. `npx wrangler@4.151.1 logout` afterwards if wanted.
  - **The real routes** (E11-S62): this repo is public, so the tracked `wrangler.toml` names only `decklab.example.com` placeholders and it can't be deployed as it is. Copy it to `decklab/cloudflare/wrangler.local.toml` (gitignored), set each route's `pattern` and `zone_name` there to your own hostname and zone, and always deploy and dry-run with `--config wrangler.local.toml`; carry a later change to `wrangler.toml` (the compatibility date, say) over to the copy by hand. For a single route, `npx wrangler@4.151.1 deploy --route "<hostname>/*"` on the command line does the same without a file. Never put the real hostname, zone, `account_id` or `zone_id` in the tracked file: `python scripts/audit_public_repo.py --check` (CI's `lint`, and the fixture suite's `test_public_repo_audit`) fails on a route, `zone_name`, `account_id` or `zone_id` there, or in the wake gate's config files, that isn't an example placeholder, and on any email address outside example.com in any tracked file; on a PC with a `decklab/config.json` it also searches every file for that config's emails, `allowed_hosts` and Access team and AUD tag, without printing them.
  - **Rolling back:** delete the two routes in the dashboard (the zone, Workers Routes), which takes effect at once, or `npx wrangler@4.151.1 delete decklab-off-page` from `decklab/cloudflare`. Visits then go straight to the tunnel again; the server's header is harmless and can stay.
- **To turn it off:** remove `"tunnel"` from `config.json` and restart Deck Lab. `allowed_hosts` lists the two hostnames; with `"access"` set they belong to the tunnel's listener only.
- **Moving to another PC:** install `cloudflared` and copy the `.cloudflared` folder (fixing the credentials path in `config.yml`), or make a new tunnel with `cloudflared tunnel login`, `tunnel create` and `tunnel route dns --overwrite-dns <name> decklab.example.com` (and `www.decklab.example.com`).

## Sleeping and waking on request

A PC that serves Deck Lab can sleep when nobody is using it and wake when anyone opens Deck Lab, at home or from outside (wake-on-request). An always-on device on the home network, such as a NAS, sends the Wake-on-LAN magic packet. Opening Deck Lab is the request: there's no button. The visitor sees "Deck Lab is waking up. This usually takes under a minute." and lands in the app by themselves when the PC answers. After 3 minutes without an answer the page says Deck Lab didn't wake up, with Try again.

- **Turning it on:** a `"wake"` block in `config.json`, `{"idle_minutes": 20, "gate": "http://<the NAS>:8650"}`. `idle_minutes` (1-1440, default 20) is how long after the last real use the PC may sleep; `gate` is the wake gate's address (below). Without the block the PC is taken never to sleep, as before. Set Windows' own sleep timeout (Settings, Power, "Make my device sleep after") to a few minutes: Deck Lab holds the PC awake while it's in use, and Windows' timer sleeps it once Deck Lab lets go.
- **Staying awake while in use** (`lib/keepawake.py`): the server holds a Windows power request ("Deck Lab is in use", shown by `powercfg /requests`) for `idle_minutes` after the last real request, and while a Forge run, practice hands, the card data's update or a command line's Forge games (a held Forge slot) are going on. `db nightly` holds its own for the night's run, and so does `python -m decklab.lib.forge` for any command that may play games (`play`, `gauntlet play`, `variant`, `replay` and the checks; not the quick reads such as `status` or `list`), so a command-line Forge run keeps the PC awake by itself, with the server stopped too. Real requests are page loads and API calls. Not counted: `GET /api/status`, HEAD, the page's own files, and anything marked `X-Deck-Lab-Poll: 1`, which the page sends on its timer polls (the version footer and the runs pill), so a tab left open lets the PC sleep. A Windows PC woken by a magic packet otherwise goes back to sleep after about 2 minutes, whatever the network does. On Linux (E11-S58, 2026-11-01) the hold is a child process, `systemd-inhibit --what=sleep:idle --who="Deck Lab" --mode=block cat`, whose `cat` reads a pipe only the server holds, so it ends when the server does, however it ends; `systemd-inhibit --list` shows it, and while it's held a manual `systemctl suspend` fails unless given `-i`. If polkit refuses it (a service with no login session), Deck Lab logs that once and tries again every 5 minutes; the fix is a polkit rule allowing `org.freedesktop.login1.inhibit-block-sleep` and `inhibit-block-idle` for Deck Lab's user (SELF-HOSTING.md step 12, which also has logind's `IdleAction=suspend`, since a Linux PC without a desktop never suspends by itself). On other systems nothing is held. `/api/status`'s script view has `keep_awake`: `wanted` (whether Deck Lab wants the PC awake now), `holding` (whether a hold really is in place: false when nothing is held, as after a refusal), `kind` (`windows-power-request`, `systemd-inhibit` or `none`), the reasons and how long since the last use.
- **After waking:** the server notices the PC slept and restarts `cloudflared` at once, rather than waiting for its connections to time out. It tells a sleep without the wall clock (a time sync can't fake or hide one): Windows' `GetTickCount64` counts on through sleep and `QueryUnbiasedInterruptTime` stops, so their gap growing by more than a minute between checks is a sleep (on Linux `CLOCK_BOOTTIME` and `CLOCK_MONOTONIC` the same way; elsewhere the wall clock jumping forward, ignoring jumps back). On Linux the nightly run needs a root wake timer instead of `WakeToRun`: `python -m decklab.db schedule wake-timer` (see "The nightly task"). The nightly task gets `WakeToRun` when `config.json` has a `"wake"` block (`schedule install` again after adding it; `schedule status` warns when the registered task doesn't match), so the PC wakes itself for the 03:30 backup. Windows only honours that while wake timers are allowed on mains power (Control Panel, Power Options, the plan's advanced settings, Sleep, "Allow wake timers", Plugged in: Enable; or `powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1` then `powercfg /setactive SCHEME_CURRENT`). "Important wake timers only" isn't enough.
- **From outside:** while the PC sleeps, the tunnel is down and the off page's Worker answers (below, "From outside the home"). With its `WAKE_URL` secret set, each answer to a signed-in visitor also POSTs a wake to the gate, through a second, small tunnel on the NAS that only an Access service token gets through (`WAKE_CLIENT_ID`, `WAKE_CLIENT_SECRET`), and the page is the waking page (`waking-page.mjs`), which checks `/api/status` every 3 seconds. API calls get 503 with `"reason": "waking"`, and the app shows the waking message and retries. Only page loads and things you do wake the PC: the page's timer polls (marked `X-Deck-Lab-Poll: 1`) get the 503 without a wake, so a tab left open outside doesn't keep waking it either. `/__decklab-waking` previews the page without waking anything. Without `WAKE_URL` it's the off page as before.
- **At home:** a sleeping PC answers nothing, so phones and tablets use the **wake gate** on the NAS (`decklab/wakegate/`, a one-file Python server in a container): it sends you straight on to the PC when it's awake, and otherwise sends the packet and shows the same waking page until the PC answers. Bookmark the gate's address (`http://<the NAS>:8650`) rather than the PC's. A page already open on the PC's address knows the gate too (`/api/status` tells home pages `wake_gate`, and the device keeps it): when a page load or a read you start there can't reach the PC, it opens the same page through the gate. It does so only after reading the gate's `GET /__status` from the page (3 seconds at most) and finding its `"pc"`, the exact address the gate sends people to (`http://<DECKLAB_PC_HOST>:<DECKLAB_PC_PORT>`), equal to the page's own; the gate allows that read only from that address. So at home open Deck Lab by exactly that address (the same host name or IP address, and the port), or through the gate's bookmark: a page opened another way (`localhost`, another name for the PC) never hops and just says it can't reach Deck Lab. Timer polls never hop, so an open tab doesn't wake the PC by itself, and a save or other change that fails never navigates away: it shows the usual can't-be-reached error, with your work still on the page.
- **The wake gate** (`decklab/wakegate/README.md` has the NAS and Cloudflare setup): `GET /__status` says whether the PC answers and, as `"pc"`, the address it sends people to (with `Access-Control-Allow-Origin` for exactly that address, so only a Deck Lab page served from there can read it), `POST /__wake` sends a packet (at most one every 30 seconds, whoever asks), any other page goes on to the PC or shows the waking page. Through Cloudflare only `POST /__wake` works. It wakes one fixed MAC address and takes no parameters. Its settings are environment variables in `decklab/wakegate/.env` on the NAS (gitignored): the PC's MAC and address (give the PC a DHCP reservation), the port, and the NAS tunnel's token.
- **The PC:** classic sleep (`powercfg /a` lists "Standby (S3)"; Modern Standby can't be woken by a magic packet), Wake-on-LAN on in the BIOS, and on the wired network adapter "Wake on Magic Packet", "Allow this device to wake the computer" and "Only allow a magic packet to wake the computer". Allow wake timers on mains power too (above, "After waking"), for the nightly backup. With `"wake"` set, `homenet status` has a Wake area: S3, a network adapter armed to wake the PC (an armed keyboard or mouse alone is a warning: a magic packet needs the adapter), wake timers allowed on mains power, and the gate answering, and its Sleep line expects a sleep timeout instead of warning about one. The smoke test checks the gate answers and sees the PC awake.
- **A Linux PC:** deep sleep (`/sys/power/mem_sleep` showing `[deep]`, else `mem_sleep_default=deep` on the kernel command line), Wake-on-LAN on in the BIOS and kept on at every boot (with netplan, Ubuntu Server's default, a file of its own such as `/etc/netplan/60-wake-on-lan.yaml` matching the adapter by MAC address with `set-name` and `wakeonlan: true`, then `netplan generate`; with NetworkManager, `nmcli connection modify <connection> 802-3-ethernet.wake-on-lan magic`; with systemd-networkd alone, a `.link` file with `WakeOnLan=magic`, never beside netplan's own; `sudo ethtool <adapter>` shows `Wake-on: g`), logind's `IdleAction=suspend` with `IdleActionSec=10min` in `/etc/systemd/logind.conf.d/decklab.conf`, the polkit rule above, and the root wake timer from `schedule wake-timer`. Linux `homenet status` has Sleep lines (logind's IdleAction, a masked `suspend.target` and, with `"wake"`, a trial of the inhibitor) and, with `"wake"`, Wake lines (`mem_sleep`, the adapter's Wake-on or its `power/wakeup`, the wake timer and the gate). Desktop power settings aren't read, and a check that breaks is one WARN line. The smoke test's "Keeping the PC awake" step tries a hold once and lets it go (on Windows too).

## Network setup (once, as administrator)

This section is Windows'. A Linux server PC has no setup script: SELF-HOSTING.md step 7 has the LAN-only ufw and firewalld rules, `avahi-daemon` answers the PC's `.local` name, and Linux `homenet status` checks firewalld's zone itself and gives the command for ufw or nftables.

Phones can't reach the server until Windows lets them in, and changing that needs administrator, so it's a script to run once. Run `python -m decklab.lib.homenet install` first (see "Start it"): the script reads from the "Deck Lab" task which `pythonw.exe` runs Deck Lab. Then open PowerShell **as administrator** (right-click PowerShell in the Start menu, then **Run as administrator**), go to the repo folder and run the script:

```
cd C:\Projects\DeckLab
powershell -NoProfile -ExecutionPolicy Bypass -File decklab\network-setup.ps1 -PythonPrivateOnly
```

Only run it at home: it tells Windows to trust the network the PC is on. It prints what it finds and each change it makes, and changes nothing else:

1. **The network:** the home network is the one on the PC's cable or Wi-Fi adapter with the internet route. A VPN or virtual adapter is left alone. If Windows treats the home network as Public, the script names it and asks "Is '<name>' your home network? Type y to set it to Private". Any other answer leaves it Public. Windows blocks phones on Public networks. (It was already Private on 2026-10-01.)
2. **Deck Lab's firewall rules:** it makes sure there are two inbound rules, both for Private networks and for devices on the home network only (`LocalSubnet`):
   - "Deck Lab (TCP 8642)" lets in the page's port (the `"port"` in `config.json`, else 8642);
   - "Deck Lab (pythonw)" lets in the `pythonw.exe` that runs the background server, so Windows doesn't ask about it.

   It adds a missing rule before it removes anything. Then it removes the other allow rules it would have made: ones with those two names, or with its own description ("Added by decklab\network-setup.ps1"). Any other rule whose name starts with "Deck Lab (" is listed and left alone. On 2026-10-01 there were two "Deck Lab (TCP 8642)" rules: the right one, and one open on every kind of network to any address. The script keeps the right one and removes the other.
3. **Block rules for Python:** it removes the block rules Windows' "allow this app" prompt made for that Python's `python.exe` and `pythonw.exe` (block rules beat allow rules). A block rule the prompt didn't make is listed, not removed.
4. **Python's own allow rules:** it lists the ones that also apply to Public networks. On 2026-10-01 `python.exe` and `pythonw.exe` each had two from Windows' prompt (TCP and UDP, every port, on Private and Public networks). They don't stop Deck Lab working, but they let any Python program take connections on Public networks such as cafe or hotel Wi-Fi. `-PythonPrivateOnly` takes Public networks off them and leaves the rest of each rule as it was. A rule that was for Public networks only is turned off.

On 2026-10-01 a dry run of the command above showed 6 changes: add "Deck Lab (pythonw)", remove the wide "Deck Lab (TCP 8642)" rule, and take Public networks off the four Python rules.

- `-DryRun` only shows what it would do, and needs no administrator.
- `-Pythonw <path>` names the `pythonw.exe` when the "Deck Lab" task isn't set up (`status` names the one `install` would use). Without the task or this option, the script skips the "Deck Lab (pythonw)" rule and steps 3 and 4, and says so. It never runs Python to find out, since it runs as administrator.
- `-Yes` sets a Public home network to Private without asking, for a PowerShell that can't ask. Only use it at home.
- Without administrator it changes nothing, and prints the command to run as administrator, with the options you gave.
- It's safe to run again: a second run finds everything right and changes nothing. After upgrading Python, run `homenet install` and then this script again, since the "Deck Lab (pythonw)" rule names that program's exact path.
- Afterwards, check from an ordinary window with `python -m decklab.lib.homenet status`. Its firewall warnings should be gone.

**Never forward port 8642 (or 8644) on the router or open it to the internet.** Port 8642 has no login: anyone who can reach the page can use it, and it saves decks and the inventory. Outside visits go only through the Cloudflare tunnel (see "From outside the home").

## When a phone can't reach it

First check that the phone is on the home Wi-Fi, not mobile data. Then, on the PC, run:

```
python -m decklab.lib.homenet status
```

It checks seven things in about 2 seconds: Server, Start at logon, Restart after a crash, Network, Firewall, Addresses and Sleep. (On Linux the start and restart lines are the systemd service's, and the Firewall line is firewalld's, ufw's or nftables'; see "Stop, start and restart". The fixes below are Windows'.) Each line is **OK**, **WARN** (worth fixing, but phones can usually still get in) or **PROBLEM** (phones can't get in until it's fixed), with the fix underneath. It changes nothing and needs no administrator, and it exits with code 1 when anything is a PROBLEM.

What each PROBLEM means:

- **Server:**
  - *Deck Lab isn't running (nothing is listening there):* run `python -m decklab.lib.homenet start` (`install` first, if it isn't set up). If it won't start, its log says why.
  - *A server is recorded but doesn't answer:* it's stuck or still starting. Run `restart`, and read the log if it still doesn't answer.
  - *Something has the port open but doesn't answer:* a Deck Lab server that's stuck, or another program. If it's Deck Lab in a window, press Ctrl+C there. Otherwise end the program in Task Manager (Resource Monitor > Network > Listening Ports shows which one it is), then `start`.
  - *Another program answers on the port:* close it, or change `"port"` in `config.json` (then run the network setup again, since its rule names the port).
  - *It listens on 127.0.0.1 only:* only this PC can open the page. Take `"host"` out of `config.json` (or, if the task was installed with `--host`, run `install` again without it), then `restart`.
- **Start at logon:** the task starts a `pythonw.exe` or `server.py` that isn't there any more (after a Python upgrade, or after moving the repo): run `install` again. A task that isn't set up is only a WARN, though `start` can't start Deck Lab without it. So is a task whose settings were changed in Task Scheduler (how it logs on, running with highest privileges, its priority, or what a second start does): run `install` again to put them back. "Off" on this line is fine: it means Deck Lab starts only with `start`, which is the default.
- **Restart after a crash:** the watchdog gave up after 3 restarts in a row that didn't stay up. Read `decklab/data/logs/watchdog.log` and the server's log, fix the cause, then `start`.
- **Network:** Windows treats the network as Public, which blocks phones: run the network setup, at home (it asks before changing it). No connection, or no address: check the cable and the router. The home network is the cable or Wi-Fi connection with the internet route, never a VPN.
- **Firewall:**
  - *No firewall rule lets phones reach TCP 8642 on Private networks:* run the network setup.
  - *A block rule for Python or the port applies to Private networks:* run the network setup, which removes the ones Windows' prompt made. Any other one has to be deleted by hand in "Windows Defender Firewall with Advanced Security" > Inbound Rules.
  - *"Block all incoming connections" is on for Private networks:* turn it off in Windows Security > Firewall & network protection > Private network.

WARN lines to know about:

- Deck Lab's code changed after the server started: run `restart`.
- Restart after a crash: Deck Lab starts at logon but has no watchdog (a task set up before 2026-10-20), or a watchdog task whose settings don't match what `install` sets: run `python -m decklab.lib.homenet install --at-logon --no-start`. The watchdog restarted Deck Lab in the last 24 hours: its server log around that time may say why it stopped.
- A rule lets the port in on Private networks, but only from some addresses or kinds of connection, so it may not let phones in. The network setup adds Deck Lab's own rules, for the whole home network.
- Firewall rules wider than Deck Lab needs. Python's rules that apply to Public networks: run the network setup with `-PythonPrivateOnly`. Deck Lab's own rules: run the network setup, which replaces them. Any other rule has to be checked by hand, since the network setup doesn't touch rules it didn't make.
- `pythonw.exe` has no firewall rule of its own, and no other rule lets the port in on Private networks either, so Windows may ask about it (see below).
- The PC not answering to `homepc.local`, and the PC going to sleep on mains power (the page stops while it sleeps; it was set to never on 2026-10-01).

On 2026-10-01, with the final Milestone 6 code, `status` showed 0 problems and 5 warnings: the wide "Deck Lab (TCP 8642)" rule, and `python.exe` and `pythonw.exe` (TCP and UDP) open on Public networks. The network setup with `-PythonPrivateOnly` clears all five. After it was run as administrator that day, `status` showed 0 problems and 0 warnings, and a phone on the home Wi-Fi opened the page.

These checks run on the PC itself, so they can't prove a phone gets through. The real test is opening the address on a phone on the home Wi-Fi.

**The firewall prompt for Python.** If Windows asks whether to let Python (`python.exe` or `pythonw.exe`) through the firewall, allow it on **private networks only**. Never press Cancel: that adds a rule that blocks Python, and block rules beat the allow rules above. If it happens, the network setup removes those block rules. On 2026-10-01, with the "Deck Lab (TCP 8642)" rule in place, the background server made Windows ask nothing. A test server listening on every network interface, on a port no rule covered, did make it ask, and that left `pythonw.exe` allowed on Public networks too, which `-PythonPrivateOnly` fixes. That's why test servers use `--host 127.0.0.1`.

## Updating inventory

The inventory (collections, token cards, orders, products, the watchlist) is in the database, so it
changes only through Deck Lab's pages or `python -m decklab.db` on the PC (AGENTS.md, "The
inventory", has every command and its rules). Each write is one change set, by Claude by default from the
command line, with a required `-m` message (and `--reason` for a removal or cancellation):

```
python -m decklab.db order add ... --fulfils ... -m "Record the order"     # an order, its product, the queue rows it fulfils
python -m decklab.db order edit|checks|split ...                            # fix a pending order
python -m decklab.db order cancel ID C [--restore-queue] -m "..." --reason "..."
python -m decklab.db order remove ID -m "..." --reason "..."                # mistaken, never received; restores known queue intent
python -m decklab.db order record ID --seller "Shop" -m "Correct seller"   # metadata only; --dry-run previews
python -m decklab.db order extra-copies ID C [--undo] -m "..."              # C is more copies of owned printings
python -m decklab.db product add|edit|set-intact|kit|set-kit ...            # record, storage and kit
python -m decklab.db watchlist list|set|remove|apply ...                    # the purchase queue
python -m decklab.db receive --order <id> [--component C]... [--verified C]... [--intact yes|no] [--date D] [--apply [--expect TOKEN]]
python -m decklab.db collection list|merge|edit ...                         # a space's collection; cards from no recorded order; one row
python -m decklab.db tokens list|check|add|edit|remove ...                  # a space's token cards
python -m decklab.db dice list|add|edit|remove ...                         # a space's dice and counters (migration 0020)
```

A receipt can bring missing cards for several home decks. The home collector gets an **arrival notice** listing the affected decks and counts in their own settings. The notice appears on their next visit until dismissed. Delivery still records when a notice cannot be stored.

`order record` changes only supplied `--seller`, `--ordered-on`, `--notes` and
`--source` fields. Repeat `--source` to replace the whole source list, or use
`--clear-sources` to clear it; an empty string clears a text field. It keeps the
order id, components, card rows and audit notes, works at any receipt status and
does not need card data. A corrected order date cannot be
later than an existing receipt. Like other writes it requires `-m` and accepts
`--actor` (omit it for an assistant's change) and `--dry-run`.

`product edit STEM` corrects only supplied `--name`, `--format`, `--status`
(`ordered` or `preordered`) and `--notes`; `--csv FILE` replaces its complete
published card list, including basic lands and optional section/deck columns.
An empty name or format clears its display override. Its stem and order
component, arrival checks and additional-copy acknowledgement stay fixed.
Owned, received or cancelled products are refused. Use `--dry-run` to preview
the result. On Shopping, **Edit order… > Correct
product…** offers the same correction and shows the full resulting list before
**Save change**. Shopping also splits pending cards or tokens through **Split shipment…**.
`order cancel ID C` now accepts a pending cards, tokens or product component.
Add `--restore-queue` to return its recorded fulfilled quantities; cancellation
keeps the command-line default of no restoration. `order remove ID` removes an
unreceived mistaken order and always restores its known fulfilled quantities.
Both require `-m` and a one-line `--reason`, and accept `--dry-run` and `--actor`.
Any received component refuses removal. A cancelled product retains its list and
history with status `cancelled`, excluded from incoming supply and the library.

New orders record price-free queue intent and physical allocations in a reserved
`audit_notes` ledger, separate from displayed delivery notes. Splits conserve
those allocations. A product-list correction retains the original fulfilled intent
and quantity even when its list shrinks, with a warning. Token-name corrections
preserve the original intent and remap it to remaining physical capacity, with a
warning; later splits conserve it. Card corrections keep each name's total. A
cancellation therefore offers the original recorded purchase request, which may
differ from the corrected contents; it never invents replacement intent. An offer
consumed by cancellation cannot be restored again by removing the order later. Returning copies adds to a matching
current queue row without replacing its metadata. Newly recreated rows have blank
market-reference fields; a missing original source is cleared with a warning.
Historical orders without provenance warn for manual review and never infer queue
rows from their contents. Shopping previews the same operations through opaque
preview/apply tokens bound to both inventory and deck revisions.

Orders, products and receipts save the requested records in one audited change. Current availability reads each collection’s stock, incoming cards and box reservations when the deck is opened. Receiving a delivery therefore works even when an unrelated deck has no saved availability table. Preview these writes with `--dry-run`, or without `--apply` for a receipt.

**Extra copies of owned printings.** When every printing a pending cards payload or incoming
product lists is already in the collection, the pool (`lib/pool.py`) warns that it may have been
merged without a receipt and counted twice. A real order for a second copy of an owned printing looks
the same, so `order extra-copies ID COMPONENT -m "..."` marks a pending cards or product component
as extra copies (`--undo` takes it off; `order add --extra-copies COMPONENT` marks one as the order
is recorded). The mark is one sentence in the order record's `audit_notes`,
`Extra copies of owned printings: cards, other.` (component ids), written and read only by
`lib/inventory/rules.py`'s `with_extra_copies` and `extra_copies` (one strict pattern; the rest of
`audit_notes` is left as it is), so it needed no database migration. The pool doesn't warn about a
marked component whatever the collection holds: the collection keeps no per-copy history from
which it could tell copies merged early from copies owned before, so the mark is the person's
word, kept in the audit trail. It's refused for a received, cancelled or tokens component, and a
receipt or cancellation leaves it in the record, where nothing reads it any more (the guard reads
only pending components). A part split off a marked component is marked too, in the same change,
and the split's preview says so. Unmarking a part restores the pool warning if the collection
covers every printing in that part. The other part keeps its mark.

Older order and product scripts can still pass `--force` on the commands that accepted it.
It allows a pending component to remain unmarked when the collection already covers it.
Card, product, order and receipt-state validation still applies.

`python -m decklab.lib.pool ID` shows current ownership and shortages for one deck. Incoming cards count toward purchase planning and are available to pack once they arrive. `python -m decklab.lib.purchases --check` checks the order records, receipt states and queue fields, and exits 2 when the database cannot be used or holds no imported inventory.

**Receiving a delivery from the command line** uses the same inventory operation as the Receive delivery page; partial CLI arrivals still use the explicit split below. Preview first (it
writes nothing), including the same selected components, checks, received rows and actual arrival
date that will be applied. Applying requires `--date` and `--apply`. A valid preview prints
`Preview token: TOKEN`; repeat its options with `--apply --expect TOKEN` to bind the apply to that preview:

```
python -m decklab.db receive --order <order-id> --component cards --verified cards --date YYYY-MM-DD
python -m decklab.db receive --order <order-id> --component cards --verified cards --date YYYY-MM-DD --apply --expect TOKEN
```

Use repeated `--component <component-id>` to receive just the components that arrived. Omit the
selection only when receiving all pending components together. If only some copies within one
component arrived, first split it (`order split ID C --new-id NEW --take ROW[:QTY]`) into
separately identified pending components, preserving the total quantities. Repeated `--verified
<component-id>` acknowledges physical checks once the rows match the received cards: correct them
first with `order edit ID C --csv FILE` (from `order show ID --csv C`), or give them at the receipt
with `--rows C=FILE`. Checks on a pending component can't be resolved before it arrives; `order
checks --withdraw N` drops one added by mistake. Unknown condition and language stay blank unless
confirmed; the receipt does not invent NM or English. A whole component whose rows match the
recorded order can be received while the local card index is unavailable. Changed card rows and
partial card receipts on the delivery page need the index to verify the printings received.

Token receipts always require `--verified` for their component, with physical front/back pairings
recorded. Resolve notes saying a reverse is unconfirmed before receipt; an inspected single-sided
token needs `single-sided verified` in notes when its back field is blank. A product receipt also
requires `--intact yes` or `--intact no`, according to how it will be kept. Product follow-up checks
remain open after its playable cards arrive and do not require `--verified`. Record the actual
physical product tokens separately (`tokens add`) before resolving their inspection checks (`order
checks ID C --resolve N`, or an admin's **Done** under Shopping's Follow-ups); do not add unverified tokens to owned inventory. Cards/tokens checks
completed by a verified receipt move to the order record's `verified_checks`.

Applying validates before writing, adds the owned quantities, marks the components received,
updates the product's status where applicable, and saves all of it as
one change set. It refuses a second receipt of the same component, and, on the
Receive delivery page, an apply whose inventory changed since its preview. On the command line a valid
preview prints `Preview token: TOKEN`. Pass `--apply --expect TOKEN` with the same receipt options
to require that preview's inventory and intent (order, components, received rows, date and checks).
A changed inventory or receipt option refuses the receipt and asks for another preview, with no write.
Without `--expect`, `--apply` re-checks its blockers against the inventory at that moment as before.
The default audit message names the order and selected components. A receipt that
fails part way is never half-saved, so there's nothing to recover (phase 5 deleted the files
era's `receive --recover`).

## Command-line write previews

Add `--dry-run` to `collection merge`, `tokens add|edit|remove` or `deck push`
to run the normal validation and preview the change without writing. Merge shows
added quantities, skipped basics and retained imports; tokens show before/after;
deck push shows a text diff. Keep the existing Alternative list, substitution notes and archived availability table intact when pushing a change, including in a dry run. Messages, removal reasons
and expected revision/list hashes remain required as for apply. Receipts preview
by default and optionally bind apply with `--expect TOKEN`.

## Member export and departure

`python -m decklab.db space export SPACE DIR` writes a member's collection, tokens,
raw imports and current/retired deck texts, plus `manifest.json`, into a fresh
scratch folder outside this repository. It refuses home and existing destinations.
The v2 manifest verifies artifact integrity, the scoped database and own-only
Forge hashes; raw Forge JSON and other spaces' private contents never enter the
export. Mixed/unknown results and lists another space still uses are preserved.

`space remove SPACE --export DIR --expect SHA -m "..." --reason "..." --dry-run`
prints the exact proposed row/file actions and config/Access reminders without
writing. Without `--dry-run`, the command requires that same complete export and
fresh snapshot, then saves one audited database change. Another space's game side
survives, with the removed side reading "a removed deck"; its own side remains
editable. A removed recorder's notes are cleared and its result becomes read-only.

Apply needs migration `0013_space_departure.sql`, a clean current server that
advertises the lifecycle protocol (or no listener), and no unaccounted Python
process. It refuses an old server or other Python jobs instead of stopping them.
Forge writers hold shared lifecycle claims; removal takes the exclusive claim
before database locks and rechecks all hashes. The minimal departure marker
prevents stale config, queued saves or buffered visits from recreating member
data. Profile sync refuses a still-configured departed id.

Own-only Forge files enter same-volume quarantine under a durable journal before
SQL changes. `space recover UUID` checks the exact audit outcome: an uncommitted
operation restores its files; a committed one finishes cleanup. Unknown outcomes
preserve the journal and quarantine and refuse further Forge writes. Recovery
never overwrites a different file. These are application/process-crash guarantees,
not a hardware or power-loss transaction across the database and filesystem.

After a committed removal, take the member's exact email out of Cloudflare Access
and their profile out of `decklab/config.json`, then sync profiles, as the command
reminds you. Export and removal are deliberate maintenance commands; no real
member was exported or removed while developing this feature.

## Database

Optional outbound scope and public-key encryption are described in [Optional outbound backup privacy](design/backup-privacy.md). Both remain off/default-compatible until an operator explicitly configures them.

Migration `0029_upgrade_checklist.sql` stores each profile's optional deck name, checklist rows and revision. The full database export includes the checklist table. The home-only export omits personal checklists. A member's departure check covers their saved checklist so editing it after the export requires a fresh export before removal. [Checklist guide](#check-cards-for-a-deck)

Deck Lab uses PostgreSQL with three local login roles: `decklab_owner` for migrations/backups, `decklab_app` for the running server and `decklab_ro` for read-only commands. `python -m decklab.db setup` creates them and stores their generated passwords in the current account's pgpass file (`%APPDATA%\postgresql\pgpass.conf` on Windows, `~/.pgpass` elsewhere). The server and maintenance jobs must use that account's credentials. Do not put passwords in config.json or command arguments.

Start with [SELF-HOSTING step 5](../SELF-HOSTING.md#5-set-up-the-database), or the commands and backup/restore sections below.

The database holds the spaces, profiles and their emails (copied from `config.json`), the audit tables, a log of backup runs, since migration 0008 the visits (`ops.visit_day`, `ops.visit_page`: see "Visits" below), since phase 2 (migration `0003_personal_state.sql`) the wishlists (`wishlist_entry`), each profile's settings (`profile_setting`), the simulations mode (`simulation_mode`, one row) and the historical games and sideboard plans (`play_record`, one table for both kinds, each record's own fields as jsonb), and since phase 3 the inventory: every space's collection, token cards and raw imports, the orders, the products and the watchlist (see "The inventory in the database" below), and since phase 4 every space's decks with their history and the accessories with their pictures (see "Decks and accessories in the database"). `decklab/simulation.json` (pilots) and the Forge worker limit stay files.

- **The state store** (`lib/state/`) is the one way the server reaches phase 2's four kinds of data (the inventory has its own, `lib/inventory/`, below): `state.store()` is a `PgStore` (one connection per call, as `decklab_app`) in the server, and an in-memory `MemoryStore` with the same rules in the tests. Every write is one change set naming who made it (a profile id, `home` for "someone at home", `claude` or `system`), from where (`home` or `tunnel`) and how (`web`, `cli`, `migration`), with a message.
- **When the database is down,** a request waits at most 2 seconds to connect (`localhost` is tried as 127.0.0.1 only, so it really is 2), and statements give up on a lock after 2 seconds and after 5 in all. After a failure a circuit breaker answers "not reachable" at once for 30 seconds (or until the once-a-minute check finds the database again), so pages don't each wait. Wishlist and settings requests and the game history download then answer 503 with `"reason": "database"` ("Deck Lab's database isn't reachable right now. Try again in a minute."), which the page shows as an error with **Try again**, never as the card-data wait. Simulation permissions fall back to the last mode read, or to admins only if there is no previous read. Settings and the mode are cached in the server for a minute, so a change made by another process (a test server, a command line) shows within a minute.

- **The server:** PostgreSQL 18, the Windows service `postgresql-x64-18`, which starts automatically and listens only on `localhost`, port 5432. Its programs (`psql.exe`, `pg_dump.exe`, `pg_restore.exe`) are in `C:\Program Files\PostgreSQL\18\bin`. Without `pg_bin` in `config.json`, Deck Lab looks there, then in the newest other version under `Program Files\PostgreSQL`, then on the PATH (where Linux and macOS installs put them).
- **The database** is `decklab`, owned by the role `decklab_owner`. Deck Lab reaches it as `decklab_app`, and the `sql` command as `decklab_ro`, which can only read. Tables are in three schemas: `public` (Deck Lab's own), `audit` and `ops`.
- **Passwords** are only in `%APPDATA%\postgresql\pgpass.conf`, which PostgreSQL's client library reads by itself. Never print, copy or commit them, or put one on a command line. (`~/.pgpass` off Windows.) `setup` writes the three roles' passwords there. The `postgres` superuser's is there on this PC; when it isn't (a new install), `setup` asks for it at a prompt and uses it for that run only, never saving it.
- **Every write says who and why.** A trigger on each table refuses a write that isn't inside a change set (`decklab.db.conn.change()`), which records who made it (a profile id, `system` or `claude`), from where, a message and an optional reason, plus each row before and after. So even a plain `psql` write has to name itself. The audit function runs with a fixed `search_path`, the app role can't backdate a change set or create temporary objects, and `TRUNCATE` on these tables is refused (migration `0002_audit_hardening.sql`): delete rows inside a change set instead.

### Naming the command-line actor

When you make a data change yourself, add `--actor matt` to the write command, for example:

```
python -m decklab.db watchlist set "Card name" --state ready --actor matt -m "Ready to buy"
```

Activity records Matt as the actor, **from the command line**. Omit `--actor`
for assistant changes, which stay attributed to Claude. The value must be a profile
id in `config.json`; an unknown, blank or reserved id is refused before files or data
are read. This is attribution for local PC commands; it doesn't limit their access.

The option follows the write subcommand: collection merge/add-precon; tokens add/edit/remove;
order add/edit/checks/split/cancel/remove/extra-copies; product add/edit/set-intact/set-kit; watchlist
set/remove/apply; receive; deck push/new/delete; accessories add/edit/remove;
image put/remove; and wishlist add/set/remove. Previews and dry runs accept it too
and save nothing. Setup, migrations and scheduled maintenance keep their system actors.

### The inventory in the database

Since phase 3 (migration `0004_inventory.sql`) the database holds the inventory: `collection_card`
(one row per space and identity key), `collection_import` with its text in
`collection_import_content` (each space's raw imports; the text isn't audited), `token_card`,
`product`, `product_item` (each product's card list, its own columns kept), `product_status`,
`purchase_order`, `order_component`, `order_card_item`, `order_token_item`, `watchlist_item` and
`inventory_revision`, one counter that every inventory write bumps. Blank text is stored as `""`, so
everything comes back as it was written. Migration `0005_gate_runs.sql` let `ops.backup_run`
record the cutover gates' runs (phase 5b retired the gates; their rows stay).

- **One snapshot** (`lib/inventory/`): every reader (the pool, Shopping, the Collection, Tokens,
  Receive delivery and Sleeves & boxes pages, the library and deck pages, the lists tested in Forge, the command
  lines) works from an immutable in-memory snapshot of the whole inventory (about 700 collection
  rows, 600 product rows, 30 orders and 65 queue rows), and since phase 4 the decks and accessories. One is pinned per HTTP request and per
  command, so a page's reads all see one revision. The server keeps the last one it loaded, and
  asks the database only for the revision before using it.
- **Every write** is one operation run on a snapshot and saved as the difference, in one
  transaction under the advisory lock `inventory`, checking and bumping `inventory_revision`: a
  page's edit, a receipt, an order command. Pages send the sha256 of what they loaded
  (the rows as the old file would hold them), and a receipt the revision its preview saw, so a
  change in between is refused rather than overwritten.
- **When the database is down**, the pages keep showing the last snapshot the server loaded, and
  an admin's database warning says so ("The collection, decks, orders, products, watchlist and
  accessories are read from the database, which can't be used right now..."); every inventory write answers 503 with
  `"reason": "database"`, and the command lines exit 2. JSON answers carry `"inventory_stale"`
  ("inventory as of <time>: the database isn't reachable") and the command lines print it as a
  `Note:`.
- **Who reads it** on the page: see "People's own collections". On the Activity page each
  inventory row shows to the profiles who may see its space (home's to Matt and User1, a person's
  to them and admins), at most 50 rows per change ("and N more"); the summaries are in plain words
  ("Added 2 × Llanowar Elves (FDN 227) to the home collection").
- **Reading it as files:** the nightly export writes the inventory (and the decks and
  accessories) into the export repo's `magic/` folder, byte for byte as the repo's files were, and
  `python -m decklab.db inventory export DIR` writes the same into `DIR/magic` (a new folder: it
  refuses one holding anything else).
- **`python -m decklab.db status`** prints an "Inventory:" line: what the database holds (its
  revision and import time). An admin's database warning also says when it holds no inventory
  (or migration 0004 is still pending).

**The phase 3 cutover** (done once, after phase 3 was built; phase 5b retired its tools): stop the server; `python -m
decklab.db migrate`; `import-files`, then `import-files --apply`; `gate-inventory --live`; tag the
last commit with the files `pre-db-inventory`; `inventory backend db` and commit `config.json`;
`git rm` the inventory files; start the server; `export`.

**With the files backend** (the tests only), `FileInventory` reads and writes the old files in a
test's own tree, the decks, `accessories.csv` and its pictures included. A write is plain atomic
files under the backend's in-process lock; before writing anything it checks that every file is
still what the load read, and refuses the whole change (a 409 conflict, nothing written) when one
changed meanwhile. Nothing is committed to git. Phase 4 deleted the files backend's Git write mode
(its automatic commits, the "commit them first" refusal and `decklab/data/inventory-pending.json`);
`FileInventory.from_git` and `git_files` still read historical fixtures without changing Git. Phase 5 deleted
its cross-process lock and recovery journal (`decklab/data/receipts/active.json`, the 409s while
one was unfinished, and `receive --recover`), and phase 5b deleted `config.json`'s `"inventory":
{"backend": ...}` switch: Deck Lab reads only the database.

### Decks and accessories in the database

Since phase 4 (migration `0006_decks_accessories.sql`) the database holds every space's decks and
the accessories: `deck` (one row per deck with its id, space, kind, slug, title, status and revision),
`deck_text` (each deck's whole text, LF only), `deck_revision` (every saved revision, append-only:
its number, time, actor, message, op `A`/`M`/`D`, whether it changed the kit, the git commit of
one imported from git, and the text; a deleted deck keeps its revisions), `deck_line` (each list's
lines, worked out from the text when it's saved, for `sql` only: Deck Lab never reads it),
`accessory` (one row per accessory, in the columns AGENTS.md lists), `accessory_image` (each picture's bytes, size and sha256)
and `decks_revision`, the decks part's counter. `deck` and `accessory` are audited, so Activity
shows them; the texts, revisions and pictures aren't (as `collection_import_content`), so the
audit trail stays small. A deck id is unique in its space without case (`casual/x` and
`commander/X` can't both exist).

- **One snapshot, two revisions:** the decks, the accessories and the pictures' sizes and
  sha256s are part of the inventory's snapshot (pictures' bytes are fetched only when served), so a
  page, the pool, the tokens, the Forge lists and the accessories' holders all read one consistent
  view. The snapshot has two revisions: `revision` (the inventory: receipt previews check this
  one) and `decks_revision` (the decks, accessories and pictures). A deck, accessory or
  picture save moves only `decks_revision`. An operation such as adding a precon writes a deck and collection cards together and advances both revisions. The server caches the two parts separately and re-reads the texts when `decks_revision` moves.
- **Every write is an operation** (`lib/inventory/ops_decks.py`, `ops_accessories.py`), run under
  the advisory lock `inventory` in one transaction, with the final text worked out first: `deck.save`,
  `deck.create`, `deck.delete` (a 'D' revision; refused for a
  deck holding a kit, building or built), `kit.set` (every sleeve and deck-box move between decks and products, in
  one change), `precon.add` (the collection's import and the new deck together),
  `accessory.add|edit|remove` and `image.put|remove`. Each checks the sha256 the page or command
  read (the deck text's, or the viewer's accessories list token) and answers 409 with who changed
  it, from the deck's last revision or the audit trail. `deck.save` refuses a change to the Sleeves
  or Deck box lines (that's `kit.set`'s), a person's deck gaining home-only fields, a text over
  1 MiB, a NUL or a carriage return. The page's saves are worded "Saved in Deck Lab"; nothing is
  committed to git (the git era's Commit now, Retry and outside-edit warnings went in phase 4).
  A 409 says whether the deck changed or was deleted, and who changed it, when and with what
  message; since phase 5 it has no `committed`, `commit` or `moved_to` keys, and the editor no longer looks for a deck moved by a commit (a rename keeps the old id as an alias).
  Messages name a deck by its id (`casual/gruul-ramp: unknown cards in target list: ...`,
  `user2/commander/x can't be read: ...`), not by its old file's path.
- **History:** a deck's History page and `python -m decklab.db deck history` read `deck_revision`.
  Revisions are numbered from 1 per deck, one more for each save that changes the text; a deck
  made again after a deletion carries on after its 'D'. The 117 revisions the decks had in git
  (40 commits on main, one deletion: aragorn-heroes) were imported with their commit, time,
  author (as a profile id: "(by User1)" in a subject is User1; a Claude co-author trailer is
  Claude; anything else Matt) and message, and `GET /api/deck/revision` still takes a git commit's
  sha for those. Public readers from another space receive server-written summaries
  and "someone" for other-space profile actors, including retired and imported
  revisions. Historical table updates read "Tables refreshed". A revision that changed
  Sleeves or Deck box shows its message only to whoever saved it, as on Activity.
- **Who sees what:** live inventory counts and token lines require access to the deck’s collection. Only the owning collection can open a deck’s archived availability table (see “People’s own collections”). On the
  Activity page a `deck` row shows to its space's viewers (id, title and status), and an
  `accessory` row only to viewers who see that row's owner, admins included (id, kind, name,
  colour, quantity); a change with any accessory row or kit change shows its message and reason
  only to whoever made it.
- **Forge provenance:** a deck's list in a saved matchup records `{"deck", "revision"}`
  (none for a preview or an unsaved draft), where it used to be a file and a git commit. Results
  saved before keep theirs; nothing reads them.
- **Reading them as files:** `python -m decklab.db deck pull --all -o DIR` writes every deck;
  the nightly export and `python -m decklab.db inventory export DIR` write the decks
  (`decks/<kind>/<slug>.md`, `people/<id>/decks/...`), `accessories.csv` and
  `accessories/images/` into `magic/` with the inventory, byte for byte. The export repo's tables
  gain `deck`, `accessory` and `decks_revision`, and since phase 5 `deck_revision` (every saved
  revision, its text included). `deck_text`, `deck_line` and the pictures (`accessory_image`) aren't
  CSVs: the deck files, `accessories.csv` and its pictures under `magic/` stand for them.
- **`python -m decklab.db status`** prints a "Decks:" line: how many decks and saved revisions
  the database holds, and its decks revision (or that migration 0006 or the import is pending).
- **A database with no decks** (migration 0006 not applied, or a restore gone wrong): the database
  backend serves an empty decks part and refuses every deck, accessory and picture save ("Deck,
  accessory and picture saves can't be made: the database holds no decks. Restore the newest
  backup ..."), and an inventory change's refresh leaves the decks alone with that reason. Until
  phase 5 it served the decks part from the repo's files in that state, for the cutover.

**The phase 4 cutover** (once, after phase 4 was built; the build ran on branch `db-phase4` while
production ran main's code; phase 5b retired its tools): stop the server; `python -m decklab.db migrate` (0006); `import-files`,
then `import-files --apply`, from a checkout where main is the branch the server saved to;
`gate-decks --live` (and `history-gate`); tag the last commit with the deck files `pre-db-decks`;
merge `db-phase4` into main; `git rm` the deck files (home's and every person's),
`accessories.csv` and its pictures, and commit; start the server; `export`; purge Cloudflare's
cache of `decklab.example.com/accessory-img/*` (pictures cached publicly before phase 4 could
otherwise still be answered by the edge without the owner check).

**No going back to the files** (phase 5b, 2026-10-14): the rollback runbook and its tools are
gone: `inventory restore-files`, `inventory backend`, `import-files` (and its decks import),
the gates (`gate-inventory`, `gate-decks` and `python -m decklab.db.gate`), `history-preview`,
`history-gate`, the OS inventory lock (`decklab/db/filelock.py`), `config.json`'s inventory
backend switch and the frozen product names in `files.py` (the tests keep those, in
`tests/pre_db.py`). The last commit that had them is the tag `pre-phase5b`; the old files are in
`pre-db-inventory` and `pre-db-decks`. A lost or broken database comes back from a backup (see
"Backups"). The nightly export still writes the data as the old files in the export repo's
`magic/` folder, and the nightly check still reads them back (Matt's decision: two backup places,
the NAS dumps and the GitHub export).

### The `.venv`

The standard library has no PostgreSQL client, so `decklab.db` needs **psycopg**, pinned in `decklab/requirements.txt`. It lives in a `.venv` at the repo root (gitignored), not in the system Python. To make it, from the repo root:

```
python -m venv .venv
.venv\Scripts\python -m pip install -r decklab/requirements.txt
```

Since phase 2 the system `python` uses it by itself: `decklab/server.py`, `python -m decklab.db` and the test package call `lib/venv.py`'s `activate()` first, which puts `.venv\Lib\site-packages` on `sys.path` (just before the system site-packages, so the pinned psycopg wins) when `.venv` was made from this same Python (its `pyvenv.cfg`'s `home` and major.minor version). So run everything with `python`, as before; `.venv\Scripts\python` works too. The background server's task stays on the system `pythonw.exe`, because the `.venv`'s `python.exe` is a launcher that starts the real interpreter as a second process, which would break the recorded pid, `/F` kills, the Forge slots' pid checks and the firewall rule (which names the program). When `.venv` is missing, or was made from another Python, every module still imports and the database counts as unreachable; an admin sees why in the database warning at the top of the page (paths cut), and `decklab/data/logs/server.log` has the full reason. After upgrading Python, make the `.venv` again. On Linux and macOS it's `.venv/bin/python -m pip install -r decklab/requirements.txt`, the packages are in `.venv/lib/python3.14/site-packages`, and the systemd service and timer run the system Python the `.venv` was made from, for the same reason.

### Setting it up

```
python -m decklab.db setup
```

It connects as `postgres` and makes whatever is missing: the three roles (each with a new random password, set on the server first and then written to `pgpass.conf`; a role that already has a line there keeps it, and if that password no longer logs in, `setup` sets it on the server again), the `decklab` database, the schema migrations, the grants, and the profiles from `config.json`. On a new database, one holding no inventory and no decks at all, it also starts an empty collection, deck library and shopping list (one change set by system), so the pages work from the first run; a database holding either is left alone, since that's a bad restore, not a new install. When pgpass has no line for `postgres`, it asks for that password once at a prompt (only in a terminal) and doesn't save it. It's safe to run again: a second run changes nothing. Then:

- `python -m decklab.db status`: whether the database answers, which migrations are applied and which are pending, how many profiles, spaces and change sets it holds, a "Personal state" line (wishlist cards and lists, settings, the simulations mode, games and sideboard plans), an "Inventory" line (the revision the database holds), a "Decks" line (how many decks and saved revisions it holds, and its decks revision), and the backups: when the last good dump, export and restore check ran (or, when the newest restore check failed, when and why, and when the last good one ran), the last check of the data ("last check: <date>, passed", "passed (2 warnings)" or "FAILED: <its first failing sub-check> (<what it found>)"; see "The nightly check"), a "Side-by-side checks: until <date>" (or "ended <date>") line while `config.json` sets `side_by_side_until`, a warning when the last good dump is more than 36 hours old, and one when the last check failed, and, when the shrink check is on, its warnings (E11-S87): one line per watched table that shrank sharply between the newest good dump and the newest one at least 20 hours older, or couldn't be compared (below, under `nightly`), and, last, the free disk space and data folders' sizes (see "Disk space").
- `python -m decklab.db migrate`: applies new files from `decklab/db/migrations/` (`NNNN_name.sql`, in order, each in its own transaction). It refuses if a migration already applied has been changed since; add a new one instead. **The rule for a schema change: add in one release, remove in a later one** (E11-S70). A migration only adds (a table, a column that allows null or has a default, an index, a grant) unless every release still in use has already stopped reading and writing what it removes or renames: the release that stops using a column leaves it in place, and a later release's migration drops it; a rename is an add and a copy, then a drop a release later. After an additive schema change, the older code can still read its tables. A data conversion can also change existing records. To return to a release before migration 0033, restore the pre-update backup with the old code before starting the service. That older code meets recorded migrations it has no file for, which it names as a database newer than the code (`migrate.DatabaseNewer`; the banner below) instead of a missing file; `migrate` and `status` on it still refuse, saying to update the code. `python -m decklab.update` stops the running server before its pre-migration backup, so restoring that backup loses no write (SELF-HOSTING.md, "Updating").
- `python -m decklab.db sync-profiles`: first recovers any pending Settings member creation/email publication against its exact audited database outcome, then copies the profiles from `config.json` into the database (adding, changing and removing them in one change set). It writes nothing when they already match. `config.json` stays the source of the profiles. Config-backed sync shares the member editor's lock and reads the configuration after claiming it, so an earlier queued sync cannot restore a replaced email.
- `python -m decklab.db sql "select * from profile"`: a read-only query (or the query on standard input), printed as a table, or with `--csv`. It runs as `decklab_ro`, so it can't change anything, and stops after 30 seconds.

- `python -m decklab.db wishlist list|add|set|remove ...`: read or change a wishlist (see "Wishlists" above, and AGENTS.md's "Wishlists and other database data"). Exit codes 0 done (an add of a card already listed included), 1 refused or nothing to do, 2 the database can't be reached.
- The inventory's commands (`collection`, `tokens`, `order`, `product`, `watchlist`, `receive`, `inventory export`) are under "The inventory in the database" below and in AGENTS.md, "The inventory"; the decks' and accessories' (`deck`, `accessories`, `image`) under "Decks and accessories in the database" and in AGENTS.md, "Decks" and "Accessories".
Invalid profile entries are reported locally by `python -m decklab.lib.homenet status`, using an entry position and static error code rather than submitted names or emails. `homenet install`, database `setup` and config-backed `sync-profiles` refuse them before changing tasks or the database, so a skipped entry cannot silently remove a profile. Fix the indicated entry in `decklab/config.json`, check status again, then retry setup or sync. Request readers retain their existing tolerant behavior; these diagnostics are not a new page or public roster.

When an Access block is present, local status also reports known sign-in blockers by position and static code: `access_legacy_roles` for no explicit profile roles, `access_no_email` for no usable ASCII alias, `access_invalid_email` for unsupported declared syntax, and `access_duplicate_email` for an alias shared across usable profiles. Valid Access configurations and local-only configurations add no sign-in warnings. These checks reuse the strict Settings address validator without changing tolerant authentication/profile parsing. They do not contact Cloudflare, inspect its policy or verify sign-in. Add the intended address to the Access policy and check that address separately; the [signed-in household workflow checks](design/stories.md#e11-s02) also remain open and do not establish coverage for every member or address.

`setup`, `migrate`, `status`, `sync-profiles`, `sql` and `wishlist` take `--dbname NAME` to work on another database (the tests use it). Every command exits 0 when it worked, 1 when it failed, and 2 when the database can't be reached or psycopg is missing.

The settings are an optional `"database"` block in `config.json`: `host`, `port`, `name`, `pg_bin`, `backup_dir`, `staging_dir`, `export_repo`, `keep_daily`, `keep_weekly`, `restore_check_days`, `stale_backup_hours` and `side_by_side_until` (a date, `YYYY-MM-DD`: the last day of the week of side-by-side checks, which `status` shows; no default). Leave it out to use the defaults given here. For the week of side-by-side checks (2026-10-13 to 2026-10-19) it set `"restore_check_days": 0.5` (so the restore check ran every night: with 1, a night is skipped whenever the steps before it finish sooner than the night before) and `"side_by_side_until": "2026-10-19"`; since 2026-10-19 only `side_by_side_until` is left (from 2026-10-20 `status` says the checks ended), and `restore_check_days` is back to its default, 28.

`config.json`'s top-level `"timezone"` (an IANA name such as `"Australia/Sydney"`, optional; `lib/hometime.py`) is the household's time zone. Most dates follow the PC's own clock (`date.today()`: backups' names, visit days, the "Decklist changed" line, table prices), so the PC's zone should be the household's (`sudo timedatectl set-timezone Australia/Sydney` on Linux). With it set, the Linux nightly timer runs at 03:30 in that zone, a receipt's arrival date and a game's date are that zone's today, and the smoke test's "Time zone" step and the doctor's optional check warn when the PC's own UTC offset differs (now or in half a year). Without it (`config.example.json` carries it blank, which is the same), those two dates are this PC's own local date (its offset read from the OS, no `tzdata` needed; a fixed UTC+10 before 2026-11-13), the timer runs in the PC's own zone, and the time-zone checks have nothing to compare. When it's set but the PC has no data for the zone (Windows needs Python's `tzdata` package), only those two dates fall back to the PC's own local date: the timer still names the zone, which systemd reads from the system's zone data (without it the timer doesn't parse), and the smoke step and doctor warn that the zone can't be compared.

### Backups

The PC is the only live copy, so backups are mandatory and checked. They go to two places:

- **The NAS:** `\\NAS\Backups\DeckLab\` (`backup_dir`). Each dump is made first in `decklab/data/backups/` (`staging_dir`), then copied to the NAS. `backup_dir` has no default (E11-S48; this PC's `config.json` sets the NAS): without one, `backup` keeps the dumps in `staging_dir` only and says so, and the restore check reads them there. The PC reaches the share with the NAS login saved in Matt's Windows Credential Manager, which is why the backup task runs as Matt. A Linux server PC mounts the share instead (an `/etc/fstab` `cifs` line with a root-owned `credentials=` file, `uid=`, `gid=`, `file_mode=0600`, `dir_mode=0700`, `_netdev` and `x-systemd.automount`: SELF-HOSTING.md step 9; a `cifs` file's permissions come from the mount, not the umask, so without `file_mode` and `dir_mode` every account on the PC can read the dumps) and sets `backup_dir` to the mount's folder, such as `/mnt/nas-backups/DeckLab`. Off Windows, `backup_dir`, `staging_dir`, `export_repo`, `pg_bin` and the top-level `records_repo` must be absolute paths (`~` is expanded on every system), and a Windows value is refused, naming the setting: a refused `backup_dir` still dumps to staging but the backup fails (exit 1, recorded), a refused `staging_dir` fails before dumping, a refused `export_repo` is a failed export, and a bad `records_repo` is reported once and fails the smoke test. Off Windows, backup, prune, the restore check and the smoke test also refuse a `backup_dir` on the same filesystem as `staging_dir` (or as `decklab/data` before staging exists), "is the NAS share mounted?", unless the `"database"` block has `"backup_same_device_ok": true`; `backup --dest` isn't checked. On every system `backup` makes only the last folder of `backup_dir`, so its parent must be there (before 2026-11-01 a missing parent was made too). On Linux `pg_bin` defaults to the newest `/usr/lib/postgresql/<n>/bin` or `/usr/pgsql-<n>/bin`, then the PATH. A dump recorded on Windows (with backslashes in its paths) still matches its counts and digests on Linux.
- **The export repo:** a separate **private** GitHub repo checked out at `C:\Projects\DeckLabData` (`export_repo`), holding each table as a CSV in `tables/<schema>.<table>.csv`. It's the copy kept outside the home, as this repo's history is today. It holds `space`, `profile`, `profile_email`, `audit.change_set` and, since phase 2, `wishlist_entry`, `profile_setting`, `simulation_mode` and `play_record`, plus each wishlist as `wishlists/<profile>.json` in the format the repo's old `magic/wishlists/` files had (rebuilt at each export: one file per profile with a card, stale ones deleted). Since phase 3 it also holds the inventory's tables and a `magic/` folder with the inventory as the repo's files were (`collection.csv`, `tokens.csv`, `watchlist.csv`, `products/`, `orders/`, `people/<id>/`, each space's `imports/`), byte for byte, rebuilt at each export, and since phase 4 the tables `deck`, `accessory` and `decks_revision` and, in `magic/`, every deck file (`decks/`, `people/<id>/decks/`), `accessories.csv` and its pictures (`accessories/images/`), as the repo had them. Since phase 5 it also holds `deck_revision` (every deck's saved revisions, texts included), so the copy outside the home has the decks' history too. `deck_text`, `deck_line` and the pictures (`accessory_image`) aren't CSVs: the deck files, `accessories.csv` and its pictures under `magic/` stand for them. `audit.row_change` stays out (it holds every row's before and after, private data included), and so do the visits (`ops.visit_day`, `ops.visit_page`: operational, like `ops.backup_run`). Later phases add their tables.

The commands (all with `python -m decklab.db`):

- `backup`: a `pg_dump` of the database into `decklab-YYYY-MM-DD-HHMMSS.dump`, copied to the NAS. If the copy fails, the dump stays in the staging folder and the command exits 1. `--dest DIR` writes somewhere else instead of the NAS.
- `digest [-o FILE] [--compare FILE]`: every `public` and `audit` table's row count and content digest (the restore check's digests), read-only as `decklab_ro` in one snapshot: written as JSON, or compared with a file an earlier digest wrote (exit 1 if anything differs). For moving the database to another PC (SELF-HOSTING.md, "Moving Deck Lab to another PC").
- `restore DUMP [--expect FILE] [--replace] [--force]`: `pg_restore` a dump into `<name>_restoring` as `decklab_owner`, check it against a digest file, refuse a dump with migrations this checkout doesn't have, and apply the newer ones, all to that copy; then rename the settings' database `<name>_before_restore` (kept until the next restore) and the restored one in its place. Without `--replace` an existing database is left alone, and one holding decks or collection rows also needs `--force`. A failed restore, check or migration leaves the database unchanged, and it refuses while anything is connected to it (stop the server first). A digest records the PostgreSQL version, and restore refuses one from a newer major version. **A trial restore** into another database name, leaving the settings' one alone: set `DECKLAB_DB_NAME` for that one command, such as `DECKLAB_DB_NAME=decklab_trial python -m decklab.db restore DUMP --expect digest.json` (PowerShell: `$env:DECKLAB_DB_NAME = 'decklab_trial'`, then the command, then `Remove-Item Env:DECKLAB_DB_NAME`); every `python -m decklab.db` command run with it set reads and writes that database instead, so drop it afterwards (`DECKLAB_DB_NAME=decklab_trial python -m decklab.db sql` can't, being read-only: use `psql -c 'drop database decklab_trial'` as the owner or superuser) and never leave it set for the server.
- `prune`: keeps the newest dump of each of the last 14 days and of each of the last 8 weeks, in both folders, and deletes other `decklab-*.dump` files. However old they are, the newest dump of each of the 14 newest days that have one is always kept, so if dumps stop working the last good ones never age out. It also deletes `decklab-*.dump.partial` files (a dump that was cut off) more than a day old, and never touches anything else in the share.
- `restore-check`: restores the newest NAS dump into a scratch database, `decklab_restorecheck`, compares every table's row count with the counts recorded when that dump was made (or, for a dump without them, with the live database, leaving out `ops`), and since phase 5 every `public` and `audit` table's contents with the digests recorded with it, then drops the scratch one. It exits 1 if anything differs. A dump made before phase 5 has no digests, so only its counts are compared, and the result says so.
  - **The digests:** `backup` reads, in the same snapshot `pg_dump` reads, an md5 of each `public` and `audit` table's rows (each row as PostgreSQL writes it as text, sorted bytewise, under fixed session settings such as the UTC time zone, so the live database and a restored copy write every value alike; `ops` is left out, since it gains rows after a dump). They're kept in the dump's `ops.backup_run` row, in the `digests` column (migration `0007_check_runs.sql`); its `detail` stays `rows: ` and the counts alone.
- `export`: writes the CSVs (and the wishlists' JSON) into the export repo, and its `README.md` whenever it differs, commits ("Deck Lab export YYYY-MM-DD HH:MM") only if something changed, and pushes if the repo has an `origin`. `--repo DIR` and `--no-push` are for trying it out. Git is never allowed to ask for a sign-in, so a push that needs one fails and is recorded instead of waiting at night. It refuses a folder inside this repo, and an existing repo whose `README.md` isn't the export's, so it can't commit into a working repo. It makes the repo (`git init`) when the folder isn't one yet; adding the private GitHub remote as `origin` is left to you. Before migration 0003 is applied it skips phase 2's tables (keeping any CSV already written for them) and leaves `wishlists/` alone, so the nightly task doesn't fail between a code update and `migrate`.
- `check` (since phase 5): checks the data itself (see "The nightly check" below). `check --history [--limit N]` prints the recent runs instead (14 by default).
- `nightly`: what the scheduled task runs: `backup`, `prune`, the visits' prune (days older than 400 are deleted; before migration 0008 it says there's nothing to prune), `export`, `check`, and `restore-check` when the last good one is at least `restore_check_days` (28) days old, then MTGMate prices, when enabled, for the purchase queue and proven saved-home shortfalls (see "Shopping and deliveries"; manual `shops snapshot` remains queue-only). The shop step skips a snapshot under 20 hours old, checking again under its lock before counting, and gets at most 45 minutes of requests at MTGMate's robots.txt delay. Names least recently read go first; unreached names keep their prior result and original time. Missing-data failure keeps queue lookups working, and a shop failure is logged without failing the night. The check comes after backup and export, so a problem it finds never stops either. Each step runs even if an earlier one failed, and it exits 1 if any did. **Shrink warning** (E11-S87, off by default): when `config.json`'s `"database"` block sets `"shrink_warn": true`, after a backup that worked the nightly compares the newest good dump's recorded row counts with those of the newest good dump at least 20 hours older (normally the night before's; a manual `backup` or an update's pre-migration backup in between is skipped, since it would already hold the loss) for the watched tables (collection `collection_card`, decks `deck`, token cards `token_card`, orders `purchase_order`, wishlists `wishlist_entry`, accessories `accessory`) and logs `Nightly: WARNING: the <label> table (<table>) shrank from N rows to M since the dump of <date>` for each that lost more than 25% of its rows and at least 5 rows, or that either dump has no count for ("couldn't be compared"); `db status` shows the same lines under Backups. Whole-table counts only, never a space's or a row's contents. It never fails the night, but the optional operator heartbeat gets the step `shrink` as failed with one detail line in the payload's `details` (`{"steps": {..., "shrink": "failed"}, "details": {"shrink": "deck 40->3 since 2026-11-11; token_card not compared since 2026-11-11"}}`): for each table only its name, from-count, to-count and the earlier dump's date (the PC's local date), printable ASCII and at most 400 characters (`decklab/lib/operator_alerts.py`). No space, label or row content is sent, and no other step carries a detail. Off, the nightly runs no check and sends no `shrink` step, and `status` shows nothing for it. Matt agreed the watched tables and thresholds on 2026-11-13; it stays off until he sets `"shrink_warn": true` in the server PC's `config.json`, whose `"database"` block may set `shrink_warn_percent` (1-100) and `shrink_warn_rows` to change the thresholds (`decklab/db/shrink.py`).

Every run is recorded in the database (`ops.backup_run`, kinds `dump`, `export`, `restore_check`, `gate` (the cutovers' gates, retired in phase 5b) and, since migration 0007, `check`) and in `decklab/data/logs/db.log`, which is where to look when `status` warns.

### The nightly check

`python -m decklab.db check` (a step of the nightly task since phase 5) reads everything in one snapshot: one read-only, repeatable-read connection as `decklab_ro`, with the inventory loaded on it, so every sub-check sees the same revisions. The sub-checks, in order:

- **accessories:** what `accessories check` reports. Deck Lab only warns about these (too few sleeves, a deck box used too often), so a problem here is a warning, not a failure.
- **tokens (<space>):** what `tokens check` reports, for every space in `config.json`. A problem fails; a name check skipped because the card data isn't loaded is a warning.
- **orders and queue:** what `python -m decklab.lib.purchases --check` validates.
- **deck revisions, deck texts, deck lines, deck headers:** each deck's revision is its newest `deck_revision`, its `deck_text` is that revision's text, its `deck_line` rows are what the text parses to, and its title and status match the text’s headers.
- **revision rows:** `inventory_revision` and `decks_revision` each hold exactly one row.
- **audit trail:** every `audit.row_change` belongs to an `audit.change_set`.
- **files round trip:** the export's files (the inventory's, the raw imports and the deck parts), read back with the files backend, give the same snapshot the database gives, so the export repo's copy can be read back. The files can't carry the products' names, so those are taken from the database's snapshot before comparing.

Each sub-check writes one line to `db.log` ("Check: deck lines: ok: ... (0.1 s)"), and each run adds one `ops.backup_run` row of kind `check`, `ok` when no sub-check failed, whose `detail` is JSON: the inventory and decks revisions it read, and each sub-check's name, result, warning, detail and seconds. It exits 0 when every sub-check passed (warnings allowed), 1 when one failed or the run couldn't be recorded (before `migrate` applies 0007 it says so), and 2 when the database can't be reached. `check --history` lists each run with its revisions and the sub-checks that failed or warned. `status` shows the last run, and an admin's footer warns when it failed, is older than `stale_backup_hours` or never ran (see "The database warning banner").

**The week of side-by-side checks** (2026-10-13 to 2026-10-19; phase 5b retired the rollback early, on 2026-10-14, at Matt's say-so): the nightly check and a restore check ran every night (`restore_check_days` 0.5 and `side_by_side_until` 2026-10-19 in `config.json`'s `"database"` block), and `check --history` and `status` show each night's. Every night passed; [magic/reports/2026-10-19-database-check-week.md](../magic/reports/2026-10-19-database-check-week.md) records how it went, and the restore check is back to every 28 days.

### The nightly task

```
python -m decklab.db schedule install
python -m decklab.db schedule status
python -m decklab.db schedule remove
```

`install` registers the Task Scheduler task "Deck Lab database backup": every day at 03:30, as Matt's own account and only while he's logged on (it must be, to reach the NAS), running `pythonw.exe -m decklab.db nightly` in the repo folder, with no window. If the PC was off at 03:30 it runs when the PC is next on, and a run still going when the next one is due isn't doubled. A run may take at most two hours. It runs the `pythonw.exe` beside the Python `install` was run from, which must be able to use psycopg (the system Python can, through `lib/venv.py`; otherwise it refuses, saying to install the `.venv`'s packages and run `install` again with the system `python`). Run `install` with the system `python`, not the `.venv`'s: the `.venv`'s `pythonw.exe` is a launcher that starts a second process, which the task's time limit may leave running. `schedule status` warns when the task runs a `pythonw.exe` inside `.venv`. The task registered before phase 5 runs the `.venv`'s, so it's registered again from the system `python` at the phase 5a cutover. After making the `.venv` again, or upgrading Python, run `install` again.

**On Linux** (E11-S33) the same three commands manage a systemd user timer instead: `install` writes `decklab-nightly.service` (a oneshot running `python -m decklab.db nightly` in the repo, with the Python `install` was run from, for at most two hours) and `decklab-nightly.timer` (daily at 03:30, `Persistent=true`, so a night the computer was off runs as soon as it's on) into `~/.config/systemd/user` (`$XDG_CONFIG_HOME/systemd/user`), and enables and starts the timer with `systemctl --user`. It refuses a Python that can't import psycopg, as on Windows. `status` shows the next and last run and whether that run failed, and warns when the timer isn't enabled, when the units differ from what `install` would write now (the repo moved, or Python changed: run `install` again) and when lingering is off, so the timer runs only while the user is logged in (`loginctl enable-linger`). `remove` disables the timer and deletes both units. On other systems the commands say to run `nightly` from cron.

Since E11-S58 (2026-11-01) the Linux service runs at `Nice=10` with `IOSchedulingClass=idle` and `UMask=0077` (an older install's `status` warns that its units are out of date until `install` runs again), and the timer runs at 03:30 in `config.json`'s `"timezone"` when it's set (`OnCalendar=*-*-* 03:30:00 Australia/Sydney`; otherwise the PC's own zone). A run first waits up to 3 minutes for PostgreSQL to answer, for a night caught up at boot, logging the wait to `db.log`, then runs every step either way. With a `"wake"` block, a user timer can't wake a sleeping PC (`WakeSystem=` needs a privilege only the system manager has), so `python -m decklab.db schedule wake-timer [--at HH:MM] [--zone NAME]` prints the `sudo` commands that install `/etc/systemd/system/decklab-wake.service` and `decklab-wake.timer` (`WakeSystem=true`, a minute before the run, in the same zone as the nightly timer: `"timezone"` when it's set, else the PC's own zone; `--zone` overrides it, `--zone ""` for the PC's own) and the commands that remove them. Install it again after changing `"timezone"`. Deck Lab never installs them itself; `schedule status` warns while `"wake"` is set and the wake timer isn't loaded or active. `schedule preview-systemd` reads no config, so it shows the timer in the PC's own zone unless given `--zone NAME`, which shows what `install` writes for that `"timezone"`. Off Windows, `backup`, `export`, `restore-check`, `restore` and `nightly` set the umask to 077 however they're started (a shell, `update`'s pre-migration backup), so the dumps and exports they write are private to the user, as the units' `UMask=0077` makes them (a `cifs` share's permissions come from its mount instead).

To see the units without installing them, for another computer's paths, `preview-systemd` prints one complete unit to stdout:

```
python -m decklab.db schedule preview-systemd --unit service --python /usr/bin/python3.14 --workdir /srv/DeckLab
python -m decklab.db schedule preview-systemd --unit timer --python /usr/bin/python3.14 --workdir /srv/DeckLab --at 03:30
```

Both target paths are required, absolute POSIX paths; quote shell arguments containing spaces. `--at` is local HH:MM, default 03:30. The preview reads no configuration or database, calls no host manager and writes no files, and other schedule actions reject its options. The timer won't start the service while it's still running, but separate direct `nightly` commands have no shared lock.

### Disk space

`python -m decklab.db status`, `python -m decklab.lib.homenet status` (a Disk area, on Windows and Linux) and the nightly task (`db.log`) show how much is free on each disk holding Deck Lab's data folders, and each folder's size under a fixed label: **backups** (the dumps' staging folder, `database.staging_dir`, not `backup_dir`), **Forge results**, **gauntlet** (its catalogue and results), **shops** (the daily snapshot) and **card data** (Scryfall's bulk files and images) (E11-S86, `decklab/lib/disk_space.py`). Folders on one disk count that disk once, and no line names a folder's path. A folder not made yet is "none yet"; one that can't be read, or holds too many files to count within a couple of seconds, is "unknown", never zero, and symbolic links are never followed. A disk with less free than `config.json`'s optional `"disk_space": {"warn_below_gb": N}` (default 10) warns, as does one whose free space can't be read: `db status` prints `WARNING:`, `homenet status` a WARN line, and the nightly logs it and sends a `disk space` "failed" step to the optional operator heartbeat, without failing the nightly itself. Set the level on the server PC.

### The server and the database

- **At start-up** (after the URL line), the server starts a thread that checks the database once a minute (`lib/dbstatus.py`) with one app-role connection. It checks pending migrations, whether phase 2's tables can be read and when the last good dump finished. The first check logs one "Database: ..." line. The background server copies the current profiles from `config.json` into the database on the first usable check, including after a startup outage. The sync uses the request timeouts and logs a failure in one line. Database checks run independently of server startup, and the server stops them first on shutdown.
- **The check feeds the breaker:** it opens it when the database stops answering and closes it as soon as it answers again. A check that fails some other way (a statement that timed out, an unexpected error) is "check failed" and leaves the breaker alone. The raw details go only to `decklab/data/logs/db.log`, once per change.
- **`GET /api/status`'s `"database"` block** is answered from that check at once (`{"ok": null, "checking": true}` before the first one). Everyone gets `{"ok"}`: whether wishlists, settings and play records can be used. An admin (by role, or a script naming nobody) gets `ok` (everything in order) and `usable`, `error` (`not reachable`, `psycopg missing`, `migrations pending` or `check failed`), `pending_migrations`, `last_backup`, `backup_stale`, `stale_hours`, `checks_warning` (since phase 5: the footer's words about the nightly checks, or null) and `venv`. The once-a-minute check also reads the newest `check` and `restore_check` runs for `checks_warning`.
- **Code and migrations:** a change to `decklab/db/*.py` counts as server code (the version banner asks for a restart); a new migration doesn't, and the banner asks for `migrate` instead.

### The database warning banner

The version banner (`#build-warning`) gets a "Deck Lab's database" part when something's wrong. The warning covers unavailable wishlists, settings and game history downloads when the stores cannot be used. Only admins see the rest: migrations waiting (with "Run python -m decklab.db migrate on the PC", and whether the stores wait on it), "Deck Lab's database is newer than this code" when it holds migrations this checkout has no file for (a checkout put back to an older commit; `"error": "database newer"`, with nothing to migrate and nothing refused: update the code), "couldn't check its database just now", why the server's Python can't use psycopg, a backup older than `stale_backup_hours` (36 by default) or none yet, and, for the database-backed inventory, that the pages show the inventory as it was when the database was last reached (changes can't be saved meanwhile), or that it holds no inventory ("Deck Lab's database holds no inventory. Restore the newest backup into it on the PC, then check it with python -m decklab.db status.", also shown while migration 0004 is pending; before phase 5 it said to run `import-files --apply` or switch back to the files). `GET /api/status`'s admin block has `"inventory"` for this: the backend, whether the database holds an inventory, its revision and import time, and `stale`. Since phase 5 admins also see the nightly checks' warning (the block's `checks_warning`): "No check of the database's data has run yet", "The database check of <date> found a problem (<sub-check>). On the PC, python -m decklab.db check --history says more.", a last check older than `stale_backup_hours`, or "The restore check of a database backup on <date> failed".

### Visits

Since 2026-10-13 (the user's request, as informal user-testing feedback: whether User1, User2, User3 and User4 actually use Deck Lab and what they look at) the server records who visits and which pages they open. An admin reads it in the Settings page's **Visits** part (`GET /api/visits?days=N&who=<profile>`; 403 for anyone else, and the part isn't drawn for them) or on the PC with `python -m decklab.db visits [--days N] [--profile P]` (read-only, as `decklab_ro`; `--days` from 1 to 366, as the page's API). Each profile in `config.json` is listed, those never seen as "Not seen yet": when it was last seen and from where (at home or from outside), how many of the last 30 days it visited, when it was first seen, and the pages it opened most recently and most often (a deck's pages with the deck's title).

- **Who is recorded:** a profile `config.json` lists, and only the profile a request is from: through the tunnel the Cloudflare Access login's (channel `remote`), on the home network the one the page's "Who are you?" chooser names (`X-Deck-Lab-Viewer`, channel `home`). A request naming nobody (a script, the command line, `homenet status`'s probes, the page before someone is chosen) is never recorded.
- **What:** per profile, day (the PC's date) and channel, the first and last time a page was opened and how many API requests were made (`ops.visit_day`); and the pages opened (`ops.visit_page`): the page's router sends `POST /api/visit` with the route's path (`library`, `deck`, `shopping`...) and, on a deck's pages (deck, edit, history), the deck's id, on each route change (the same page drawn again within two seconds is sent once). Only the pages make a visit: the page's own polling (`/api/status` every 30 seconds, the run activity, a run's progress) adds to the day's request count but never makes a day or moves last seen, so a tab left open (an iPad on a stand) isn't "seen" all day, and requests on a day with no page opened aren't kept. Nothing else of the address is kept: no search text, filters, wishlist notes or card names. A deck's id is kept only for a deck that exists (the library's ids, read at most once a minute, or every 10 seconds for an id not among them), and at most 200 different pages per profile, day and channel (past that only those pages count), so nobody can fill the tables with made-up pages. The beacon isn't a data write: no change set, no Activity row and no permission rule, so a member's visits are recorded like an admin's; it needs the page's write headers like any POST, and records only for the requester (a `profile` in its body must be the requester's own: 403 otherwise).
- **Cheap and never in the way:** the server gathers the counts in memory (`lib/visits.py`, thread-safe) and a timer thread writes them once a minute in one transaction as `decklab_app` (and when the server stops), so a request never waits on the database. A write that fails is logged once in `db.log` and its counts are kept for the next try (up to 5,000 rows in memory). A write connects with the requests' 2-second timeout and has lock and statement timeouts. The Visits part writes what's waiting before it reads, waiting at most a second for a write under way and not at all while writes are failing; the server's stop skips its last write while they are.
- **Kept for about a year:** the nightly task deletes days older than 400 days (`visits` step). The tables are operational, like `ops.backup_run`: not audited, not exported, and outside the dumps' content digests (a restore check still compares their row counts); migration `0008_visits.sql` lets `decklab_app` add and update them but not delete.
- **Privacy:** only admins see it on the page; the PC's `sql` and `visits` commands read all of it. It says who opened which page and when, never what they typed or changed (the Activity page has the changes).

### Database integration tests

Database integration tests need the running PostgreSQL service, its configured roles and psycopg. They are separate from the default fixture checks below: ordinary `python -m unittest` imports may probe the configured server before individual tests install their disposable fixtures. Run that integration workflow only when explicitly authorized for this PC and its database; the fixture runners always disable it before discovery, whether PostgreSQL is available or not.

The integration helper builds a template database for each checkout (`decklab_tmpl_...`) and a throwaway copy for each test class. That workflow reads configured settings and authenticates to PostgreSQL; its intended data writes are confined to those test databases. Its ordinary isolation includes: the test package sets `DECKLAB_DB_NAME` to a database that doesn't exist, makes `state.store()` refuse unless a test installed a store, and (since phase 5) sets `DECKLAB_DB_LOG` to a file in a temporary folder of the run's own, which the test servers and other processes the tests start inherit, so their `db.log` lines never reach the one the nightly task and its checks are read from. Everything else runs on a `MemoryStore`, and on the files backend over a temporary tree for the inventory, decks and accessories (the Sandbox installs a `FileInventory`). Tests that read the real decks take them from the `pre-db-decks` tag (`tests/pre_db.py`'s `decks_inventory()`; a clone without the tag skips them), never the working tree. `test_inventory_contract` runs the same scenarios through both backends and compares every reader's output with kept goldens (`tests/fixtures/inventory_goldens/`), through the reader dump the cutover gates used (`tests/golden_dump.py`, normalised by `tests/golden_p4.py`). A git worktree has no `.venv` of its own; separately authorized database qualification needs an interpreter with psycopg available.

CI runs them on every code change (`tests.yml`'s `database` job, 2 jobs on Linux) against a throwaway PostgreSQL 18 service container in the job's own VM, after `python -m decklab.db setup` makes the roles and database there, so the PC needs to run them only when Matt asks. A new migration needs its entry in `tests/db_support.py`'s `UNDO_MIGRATION`, or CI's rollback tests fail.

`test_inventory_backend_coverage.py` guards registered inventory operations against named database suites and a shrinking explicit gap list. `inventory_backend_coverage.py` names the owners; `DbTestCase` observes changed committed writes during passing test methods. At the end of each `test_db.py` shard, a claimed operation without that runtime evidence fails the job. Seeds, previews, noops, refusals and skipped tests do not establish coverage. Dice operations share their core cases across the file fixture and PostgreSQL; all actual database execution remains in this separately authorized workflow.


They are every `decklab/tests/test_*.py` module that imports `tests/db_support.py`. When authorized, run them all from the repo root with the system python (the test package finds the `.venv`'s psycopg itself), on Windows or Linux:

```
python scripts/test_db.py
python scripts/test_db.py 0 2 --require-db
```

The second runs one of two shards, as CI does, and fails instead of skipping every test when the database can't be used. (On Linux, `python3.14` or whichever python the server uses.) On 2026-11-02, in WSL's Ubuntu against PostgreSQL 18, that ran 105 modules, 1,897 tests in about 5 minutes (7 skipped: commits only in the private repo, Node.js, a Windows-only case and an old-backend case). A trial restore of a dump into a scratch database uses the same `DECKLAB_DB_NAME` override: see `restore` under "Backups" above.

### Upgrading a household collection

Migration `0033_home_collection.sql` runs in the regular database update. The updater stops the server and takes a backup before migrating. A rollback to pre-conversion code requires restoring that backup. It brings former household equipment into the `home` collection under the inventory write lock and appends a revision for each home deck with a player assignment. Old revisions remain readable. Existing sleeve and box IDs still identify the same physical rows and photos. The new home kit visibility switch starts private.

The migration rolls back if it cannot identify a row’s collection, confirm assigned kit or verify the latest saved deck revision. For an unknown owner, check the original profile’s space in the pre-update configuration or backup. For a deck history mismatch, use `python -m decklab.db check` to identify the inconsistent record. Resolve the reported discrepancy before retrying the update.

### Historical migration and visibility notes

These are historical rollout notes; use `python -m decklab.db status` for the current install.

Migration `0012_visibility.sql` adds opt-in Public switches and seeds no rows, so
everything stays Private. **Who sees what** in the avatar menu offers only the
viewer's own collection, decks, games and kit controls. Public allows read-only
access to configured profiles signed in through Cloudflare Access and to
visitors on the trusted home network, including before they pick a profile.
Internet access still requires Cloudflare Access and a configured profile.
A public deck’s write-up can mention owned or ordered cards. Public readers can also see the archived Alternative cards and any substitution notes previously shown in the current write-up.

Turning a switch Public first opens a confirm sheet (E10-S46) from
`GET /api/visibility/preview?owner=&thing=`: counts from the owner's own space or kit
only (decks, collection rows and cards, token card rows, games, kit rows and pictures)
and, for decks, the owner's decks whose write-ups (outside the lists and the
owned-vs-needed table) mention orders or purchases. It checks ownership as the flip
does before reading anything, so anyone else, an admin and a script included, gets the
same 403; it writes nothing. When the counts can't be worked out the sheet says so and
still offers Make public. The sheet names both audiences before the switch is
saved. Turning a switch Private stays one tap.

If the save cannot be confirmed, choose **Check saved sharing** to read the current switch before making another change.

`python -m decklab.db visibility list` reports every switch. The documented
`visibility set OWNER THING on|off -m "..."` changes only home's collection,
decks/games or its kit owners (the home profiles and shared) as Claude/cli; members flip their
own switches on the page. Flip messages are fixed and the supplied rationale is
retained in the audit reason. Missing migration reads fail closed without
interrupting unrelated state operations. Switches are audited, exported, checked
and included in restore digests; profile sync removes dropped-space switches.

This coding update did not apply the live migration, restart the service or flip
any live switch. After authorized activation everything remains Private until an
owner chooses otherwise.

Migration `0013_space_departure.sql` adds minimal departure markers with their
removal operation and audit identity. Normal writers and profile sync consult
them; nightly exports, content digests and the member-departures check retain
them. It starts empty and was not applied to the live database in this run.

Deck Lab's data moved from the repo's CSV, JSON and Markdown files to a **PostgreSQL** database on this PC (the plan and its five phases are in [PLAN.md](PLAN.md), "Moving storage to a database"). **Phases 1 to 4 are built** (2026-10-11 and 2026-10-12), and so are **phase 5a** (2026-10-12: the files era's dead code deleted, messages that name decks by id, and a nightly check of the data; see "The nightly check" under Backups) and **phase 5b** (2026-10-14: the rollback to the files retired; see "No going back to the files" below). The week of side-by-side checks (2026-10-13 to 2026-10-19, the check and a restore check every night) ended clean; its report is [magic/reports/2026-10-19-database-check-week.md](../magic/reports/2026-10-19-database-check-week.md).
## Headless rendered UI review

The [repeatable UI review workflow](ui_review/README.md) captures disposable
synthetic screens without controlling the desktop. Set up its pinned local
browser dependency once, then run it whenever the UI needs review:

```powershell
python scripts/ui_review.py --setup
python scripts/ui_review.py
```

The command starts its own guarded fixture and isolated headless browser, writes
screenshots and measurements under the gitignored `decklab/data/ui-review/`, and
checks cleanup. It never targets the normal server or runs Forge. The workflow
documents smoke/selected suites, output directories and remaining device limits.

## Tests

Safari on iPhone and iPad Simulators has a separate [Mac setup and runner](safari/README.md)
and a [Windows-to-Mac workflow](safari/MAC-WORKFLOW.md) covering SSH, source transfer and results
for E11-S29: `python3 -m decklab.safari` runs the portrait/landscape matrix against
disposable synthetic data and writes per-configuration reports and failure artifacts.
The [accepted Mac report](safari/EVIDENCE.md) records 60/60 checks passing on
Xcode 27.0 and iOS 27.0 across all six configurations. E2-S22 keeps the remaining
physical hardware and touch-usability checks separate from this Simulator coverage.

The [source-length audit](SOURCE_AUDIT.md) records the module boundaries and the
upstream Forge exceptions. The lint workflow runs the guard and its isolated inventory tests alongside Ruff on every push and pull request. It also runs the public-repo leak guard, `python scripts/audit_public_repo.py --check` (E11-S62: "From outside the home", **The real routes**). To check locally for files growing past the 1,200-line review threshold:

```
python scripts/audit_source_lengths.py --check
```

The design model's story counts are generated, not counted by hand (E11-S72): `scripts/audit_stories.py`
reads the header lines of [design/stories.md](design/stories.md) and works out, per epic, how many stories
are built, partial, missing and not wanted. The lint workflow runs its `--check` on every push and pull
request, documentation-only ones included, and fails when stories.md's Summary table or the epic table
and totals in [design/README.md](design/README.md) disagree with the headers or a header is malformed.
After changing a story's status, or adding a story:

```
python scripts/audit_stories.py --write      # rewrite those tables and the totals line; safe to run again
python scripts/audit_stories.py --check      # what CI runs
python scripts/audit_stories.py              # the counts, and the must and should stories by persona
python scripts/audit_stories.py --sessions   # partial stories' "Awaiting:" checks by device, against TODO.md's rows
```

A partial story may carry one `Awaiting: iphone, ipad` line (or `Awaiting: decision`): a comma-separated
list of what it still waits for. `--sessions` groups those by device, shows each story's TODO.md row status,
and names waiting stories without a row and partial stories with a `DECISION` row but no Awaiting line.
A new epic's row in design/README.md is added by hand (its "What it covers" cell isn't generated).

From the repo root, run the default fixture checks:

When Node.js is installed, prepare the pinned JavaScript audit tools first with
`npm ci --ignore-scripts --prefix decklab/ui_review`. No browser is needed for
these static scope/closer checks; fixture CI prepares them automatically. The
supported Node versions are 20.19+ (20.x), 22.13+ (22.x), or 24+.

```
python scripts/test_fixtures.py
python scripts/test_fixtures.py decklab.tests.test_collection_import_groups
python scripts/test_shard.py 0 4 --hang-after 600
```

The first command discovers the fixture suite, the second selects ordinary unittest module/class/method names, and the third runs one of four module shards (indices 0 to 3), balanced by `scripts/test_weights.json` (CI's per-module seconds; `python scripts/test_shard.py --merge-timings DIR` rebuilds it from a run's `timings-*` artifacts), then prints its skips by reason and its slowest modules. Both entry points install the same guards **before test imports**: private config and PostgreSQL credential files appear absent, configured PostgreSQL connectors fail closed, and inherited configuration overlays and the real-Forge opt-in are removed. Disposable fixture files, local synthetic HTTP servers and explicitly installed fake connectors still work. Saved-script multiprocessing workers install the guards again before importing their targets.

Database integration and named native runtime checks remain in discovery with explicit skip reasons. Ordinary child interpreters do not inherit in-memory patches; the known server, command and process-monitor children that escape fixture isolation are skipped too. This runner prevents accidental configured-server use; it is not a sandbox for malicious code. A green fixture run does not establish PostgreSQL, native process/service, browser/device or real-Forge acceptance.

Tests use a stand-in for Forge (`tests/fixtures/fake_forge.py`) and disposable inventories and stores. Genuine database, native lifecycle and real-Forge checks use a separate explicitly authorized integration workflow. Raw `python -m unittest` does not install fixture protections. `DECKLAB_FORGE_TESTS=1` enables real Forge checks only in that separate workflow; `test_forge_v2loop` then uses the PC's real Forge slots and may wait for one. The separate Linux service CI job is also runtime qualification, rather than fixture coverage.

## Command-line helpers

- `python -m decklab.lib.cards update`: download the card data and build the index without the server (and refresh Scryfall's rulings for the card viewer, the combo list, the official lists' check and the exchange rate, each a step whose failure never fails the update).
- `python -m decklab.lib.stats casual/gruul-ramp`: a deck's stats as text.
- `python -m decklab.lib.pool casual/gruul-ramp`: owned vs needed for one deck. A person's deck id (`user2/casual/elves`) is checked against their own collection; with no deck, `--space user2` shows a person's pool.
- `python -m decklab.lib.purchases --check`: check the order records, receipt states and the purchase queue; exits 1 if something's wrong, 2 when the database can't be used.
- `python -m decklab.lib.accessories --check` (or `python -m decklab.db accessories check`): check the accessories, their pictures and the decks' and products' sleeves and deck boxes; prints "Accessories: no problems" when all is well (it said `accessories.csv` before phase 5), and exits 1 if a rule is broken, 2 when the database can't be reached. A problem names a deck by its id ("casual/idea has Sleeves 'red' but isn't built or being built; remove it").
- `python -m decklab.lib.tokens --check`: check home's token cards (readable rows, the standard order, Scryfall face names and printings, `single-sided verified` on a blank back) and the pending token orders; prints "Token cards (home): no problems" when all is well, and exits 1 if a rule is broken. Without the card data it skips the name checks and says so. `--space user2` checks a person's instead.
- The inventory's own commands (`python -m decklab.db collection|tokens|order|product|watchlist|receive|inventory`) are in AGENTS.md, "The inventory", and under Database above; the decks' and accessories' (`python -m decklab.db deck list|show|pull|push|new|delete|history|revision`, `accessories list|show|check|add|edit|remove`, `image put|remove`) in AGENTS.md, "Decks" and "Accessories".
- `python -m decklab.lib.tokens commander/gandalf-and-the-valley`: a deck's tokens as text, each with its state, the cards that make it and the owned cards to grab. `python -m decklab.lib.cards show <name>` prints a card's "Makes:" line too.
- `python -m decklab.lib.scan PHOTO [PHOTO ...] [--json] [--engine auto|windows|tesseract]`: E7-S32's recognition spike. Reads a photo of one card with Windows' own OCR engine (nothing to install; Tesseract when it's on the PATH instead; on Linux and macOS only Tesseract, from the `tesseract-ocr` package) and prints the printings it may be, best first, from the card index: the set code and collector number on a modern card's bottom line, checked against the name at the top; only the name on a card older than 2015. `--text FILE` takes lines already read instead of a photo. It changes nothing; the findings are in `design/scanning-spike.md`. In **Collection → Add by scan or import… → Scan new copies**, the app sends one card image at a time from a still photo, a live feed or a gridded page to the same recogniser (`POST /api/collection/scan`, the space's own people only, nothing written, the photo deleted once read); each pending card's printing (the scan's proposals or **Other printings…**), copies, finish, condition and language (as read, else not recorded) can be changed, and **Review** hands the list to the import preview. `--engine auto` (the default) tries Windows' engine then Tesseract on Windows, and only Tesseract elsewhere. Tesseract runs on one thread (`OMP_THREAD_LIMIT=1`) with English, sparse text and TSV output, which Deck Lab puts back into lines in reading order; one installed while the server runs is found within a minute. `--status [--json]` says which engine this PC has (exit 1 if none), the doctor has an optional "Photo scanning engine" check that never blocks the core, and the smoke test's "Photo scanning" step reads a drawn test bottom line (PASS when it gets 227 of FDN, WARN with no engine or on a misread, FAIL when the engine errors). With no engine, the scan sheets say "Photos can't be read on this server, so type each card's name instead." (token's for Scan token cards) and offer only the typed name, and a photo's answer is "Scanning isn't set up on this server. Type the card's name instead."; the Collection and Tokens pages' `scan.available` is only true or false, and only for people who may change that collection or token list. Tesseract hasn't been tried on real photos yet.
- `python -m decklab.lib.edhrec commander/giada-angels`: EDHREC's commonly played cards for a Commander deck's commander, grouped by EDHREC's categories with the share of decks playing each, marked free, in use or to buy (with the AUD estimate) in the deck's own space; `--all` also lists the cards already in the deck, `--no-prices` skips the estimates and `--refresh` fetches again once the copy in `data/edhrec/` is an hour old (it's fetched anyway after a week). Cards outside the commander's colour identity or not legal in Commander are left out. Exits 1 for a deck that isn't a Commander deck, 2 when the database can't be reached and 3 when EDHREC can't be reached and nothing is cached.
- `python -m decklab.lib.goldfish casual/gruul-ramp`: the practice-hand simulation for one deck (100,000 games on the play and on the draw, about a second); `--all` for every deck (a Commander deck's row is its multiplayer games, the rest on the play). A pairing's halves can come in either order (`pairing/elves+cats`). Results are saved in `data/goldfish/`; Ctrl+C stops a run.

- `python -m decklab.lib.forge play casual/izzet-prowess casual/gruul-ramp --games 800`: a matchup without the page. It plays in the running server's warm pool when there is one that plays the same engine, else in a pool of its own (`--local` always uses its own). It prints the win rates, the starting player's chance of winning, who's ahead in the page's words, and `!` lines for how far to trust them (as the page's "How far to trust these numbers") and about the engine (plain Forge and why; each deck Forge's AI plays as a slower, non-aggro deck). Its "this run" line says where it played and "warm workers", "slowest start-up N s" or "cold processes". `status` says whether Forge is ready, whether runs keep the card log, and about the server's warm pool; `audit <deck>` lists the cards Forge's AI can't play and whether Forge pilots the list poorly, with each card's reason; `list` shows the saved results, marking those of an earlier engine; `cards <deck>` (`--owned`, `--json`) prints how each card of a list played in all its saved matchups (with the best estimates and the "by t3" share); `cardlog-check` checks the card log after a Forge upgrade, and `serve-check` that a warm worker plays the same games as fresh processes; `replay` (`--dry-run`, `--local`, `--matchups N`, `--json`) plays saved matchups of earlier engines again with today's engine (see "Earlier engines" above); `pool` (`--json`) shows the server's warm workers; and `slots` (`--json`) shows the Forge processes running on this PC, from every checkout. Ctrl+C stops a run and saves the games that finished. Several command-line runs at once share the PC's `forge_workers` slots with each other and with the page, so they never have more than `forge_workers` (16) Forge processes computing between them; one that has to wait says so.
- `play A B --until assess|ahead [--max N]` plays a duel until the estimate is precise enough or one deck is clearly ahead. `gauntlet plan|play|view <deck> --standard` estimates, runs or reads the standard outside benchmark. `variant <deck> --remove "N Name" --add "N Name" --gauntlet standard` tests a change in paired games. `experiment <spec.json>` plays an experiment’s arms against its control. `pilots` and `overrides` check the AI fixes. `staged-move` and `soak-probe` are operator tools from the overnight run.
- `python -m decklab.lib.homenet install | remove | start | stop | restart | status`: the background server (see above). `install --at-logon` also starts it at every logon and installs the watchdog task, which runs `ensure` every 5 minutes to restart it after a crash. `--port N` and `--task NAME` are for testing with a throwaway task on another port (with `install --host 127.0.0.1`, and `--log FILE` for its log). If `config.json` can't be read, `stop`, `status` and `remove` still work when given `--port`; the others say what's wrong and do nothing.

Each module's docstring in `lib/` explains the rest. A module that's a package (`api`, `decks`, `forge`, `goldfish`, `homenet`, `stats`) keeps it in its `__init__.py`, with a list of its parts.

A card viewer's **Open on Scryfall** uses the shown printing, or an exact-name search when none is known. Commander contexts also offer **Open on EDHREC**. **Your copies** unfolds recorded printings/finishes/counts and storage locations only where you may see that collection. **Card link** bookmarks the same viewer over the current page; a fresh opening uses Decks underneath and waits for profile choice. These reference links do not submit your collection to either site.

Use **Rules → Rulings** on a phone, or open **Rulings** beside the card on a wide screen. The ruling follows the displayed printing. A long deck-use section scrolls separately, including with the keyboard. When the printing picker shows a shortlist, enter a set code and collector number such as `FDN 227` and choose **Find printing** to see that edition’s available finishes.

Above those links, every card the viewer shows gets a **Game Changer** chip when Scryfall flags it as one, and a folded **Known two-card combos with this card (N)** (E9-S37): for a commander across the table, each other piece (and whether it or this card must be the commander), what the combo does, its bracket floor ("Bracket 3 or higher", or "Any bracket") and an **Open on Commander Spellbook** link, the 25 most serious shown with the total, under the list's date and credit. It reads only the combo list already on the PC (`decklab/data/combos/two_card.json`, from `python -m decklab.lib.cards update`) through GET `/api/cards/combos?name=` (`lib/api/card_combos.py`, open to every viewer as the rulings are): no deck, space or network fetch. While the list is missing or unreadable it says combos weren't checked, never that there are none.


### Read one saved Forge game

`python -m decklab.lib.forge game DECK_A DECK_B --pick loss` replays one saved game into a turn-by-turn debug transcript. Use `--pick longest` or `--pick timeout`, or `--game N` with its saved **zero-based** game number. `--json` gives the same events/outcome comparison as data; `--key FULL_KEY` selects a particular saved matchup, including an earlier list, and `--results-dir DIR` chooses a result folder. This command **plays one real game** when invoked and needs the saved engine/overrides/pilots still available. It refuses incompatible engines and never adds its replay to saved matchups or per-card figures. Commander comparisons are outcome-only and explicitly report differing winners/turns. Missing final-hand snapshots say not captured instead of implying an empty hand.


Commander **EDHREC ideas → Cuts** (or **Review cuts**) reviews the Planned list against already-cached inclusion, cited role counts and any qualifying visible current-list Forge figures. It does not fetch a page or run games. Missing/absent/unquantified evidence is labelled separately. A saved editable deck can move a card into Considering as a local draft with Undo, or choose a free replacement for Test this change; normal Check/Save/Start remain explicit. Commander drafts over100 have a direct Review cuts link; save a new deck before using Considering/testing actions.


In **Settings → Prices**, a home admin can restrict matching to a minimum listing condition and/or English. The default accepts every condition/language, including unknowns. Unknown facts are shown explicitly; when a restriction needs that fact, the listing is left out. The saved shop listing uses these preferences when selecting a price. These are market listing facts and matching preferences, never prices paid or spending records. Migration0025 is needed for saving a non-neutral choice; older currency/shops settings remain compatible.


When saved data changes while a deck, editor or your own Collection is open, Deck Lab offers a quiet **Reload** line. It never reloads or saves a draft automatically. An editor reapplies its unsaved changes using the existing checks; a new unsaved deck stays local, and an open modal must be finished/kept first. Checks use only your own inventory and authorized deck-library projections; private kit/table edits do not identify themselves to another viewer. Other spaces' Public collections still use manual refresh. Background checks do not keep the PC awake or wake it.
