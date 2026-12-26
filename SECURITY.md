# Security Boundaries

Deck Lab is a public repository containing two standalone local/client-side **Magic: The Gathering** tools: **Deck Lab Simulator** (`DeckLab.exe`) and **Deck Lab Scanner** (offline mobile PWA).

## Reporting a Vulnerability

Do not post personal data, private collection exports, local configuration files, credentials, or unredacted debug recordings in public issues. Use GitHub's private vulnerability reporting feature when available; otherwise open a brief request for a private reporting channel without including sensitive details.

## Public Repository Privacy Policy

- Never commit personal data: no real names beyond Matt's, no real email addresses, real domains, LAN IPs, MAC addresses, Cloudflare account/zone IDs, age private keys, or personal card collection exports. See [AGENTS.md](AGENTS.md).
- Use `example.com` (or reserved `.example`, `.invalid`, `.test`, `.localhost` endings) for test hosts and emails.
- CI (`lint.yml`) runs `python scripts/audit_public_repo.py --check` on every push and pull request to reject non-example emails, non-placeholder Wrangler config hosts/IDs, age private keys, and (on local checkouts that still carry a gitignored `decklab/config.json`) any configured personal values.

## Deck Lab Simulator (`decklab/companion/` / `DeckLab.exe`)

- **Loopback-only listener (`127.0.0.1`) & browser defenses:** The local HTTP server binds strictly to `127.0.0.1` (default port `8644`, falling back to another free local port). It assumes a single-user local desktop trust boundary and also enforces strict loopback `Host` checks (DNS-rebinding protection), `Origin` and `Sec-Fetch-Site` checks, non-safelisted `Content-Type` checks on mutating API routes (rejecting `text/plain`, form-encoded, and unintended multipart requests with HTTP 415), `Cache-Control: no-store` on `/api/*`, `X-Frame-Options: DENY`, and a strict `Content-Security-Policy` (no `'unsafe-inline'` in `script-src`). Do not expose or tunnel the simulator port to untrusted networks.
- **Local storage:** Decks, read-only ManaBox collection overlays, Forge run records, and preferences are stored locally in SQLite (`%LOCALAPPDATA%\DeckLab\companion.sqlite3` on Windows, `~/.local/share/DeckLab/companion.sqlite3` on Linux/macOS, or `DECKLAB_DATA_DIR`).
- **External fetches:** Network requests occur only on explicit user actions (setup downloads, card-data refreshes, URL deck imports, FX conversion via Frankfurter, and lazy `/sym/*.svg` mana-symbol caching) and are limited to Scryfall, Frankfurter, Moxfield, Archidekt, MTGJSON, Adoptium (Eclipse Temurin Java JRE), and Forge releases/prebuilt assets.
- **Release supply chain:** All GitHub Actions workflows pin actions to full 40-character commit SHAs (`decklab/tests/ci/test_supply_chain.py`). Windows `DeckLab.exe` draft releases run automated bundle-hygiene and HTTP smoke tests and attach GitHub Build Provenance attestations (`.github/workflows/companion-release.yml`).

## Deck Lab Scanner (`decklab/scanner_pwa/`)

- **100% client-side inference:** All 6 ONNX models and compact Scryfall lookups run locally in the browser via self-hosted `onnxruntime-web` (WASM 1T) and an offline Service Worker. There is no application backend server.
- **Browser isolation headers:** `_headers` configures `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`, `Cross-Origin-Resource-Policy: same-origin`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and a strict `Content-Security-Policy` (`script-src 'self' 'wasm-unsafe-eval'`).
- **On-device privacy:** Camera frames, scanned card results, and imported/exported ManaBox CSV collection or deck files never leave the device. Multi-day ManaBox Audit Mode progress stays solely in browser-local storage. Optional direct NAS batch upload URLs and Bearer tokens are stored solely in device `localStorage`, and network uploads occur only when the user explicitly taps **Send to NAS** (or **Test**). The optional `scripts/batch_receiver.py` endpoint compares UTF-8 SHA-256 digests of Bearer tokens in constant time, streams uploads to a temp file under a total deadline, caps concurrent uploads (HTTP 503), enforces ZIP entry/decompressed-size limits before saving, and closes HTTP/1.1 connections on 4xx/5xx error responses.

## Historical Server Security Docs

Security documentation for the retired self-hosted household server (PostgreSQL, Cloudflare Access tunnel listener, wake gate, and database migrations) is archived permanently at git tag [`full-app-final`](https://github.com/matt439/DeckLab/blob/full-app-final/SECURITY.md).
