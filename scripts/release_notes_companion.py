"""Draft release notes for Deck Lab Simulator (Windows) desktop releases.

    python scripts/release_notes_companion.py VERSION [--repo OWNER/REPO] [--out PATH]

Standard library only. Used by .github/workflows/companion-release.yml when creating a
draft GitHub release for DeckLab.exe (tagged desktop-vX.Y.Z). Exit codes: 0 written, 1 refused.
"""
import argparse
import re
import sys
from pathlib import Path

DEFAULT_REPO = "matt439/DeckLab"
_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z][0-9A-Za-z.-]{0,30})?$")
_REPO = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")


def normalize_version(raw):
    """Strip an optional desktop-v or v prefix and validate a semver release string."""
    if not isinstance(raw, str):
        raise ValueError(f"{raw!r} isn't a release version like 0.1.0")
    version = raw.strip()
    if version.startswith("desktop-v"):
        version = version[len("desktop-v"):]
    elif version.startswith("v"):
        version = version[1:]
    if not _VERSION.fullmatch(version):
        raise ValueError(f"{raw!r} isn't a release version like 0.1.0")
    return version


def validate_repo(repo):
    """Validate an OWNER/REPO repository slug (defaults to DEFAULT_REPO when omitted)."""
    if repo is None or not str(repo).strip():
        return DEFAULT_REPO
    cleaned = str(repo).strip()
    if not _REPO.fullmatch(cleaned):
        raise ValueError(f"{repo!r} isn't a GitHub repository like OWNER/REPO")
    return cleaned


def render_notes(version, repo=DEFAULT_REPO):
    """Return Markdown release notes for the Deck Lab Simulator (Windows) draft release."""
    ver = normalize_version(version)
    slug = validate_repo(repo)
    zip_name = f"DeckLab-{ver}-windows-x64.zip"
    sha_name = f"{zip_name}.sha256"

    return f"""# Deck Lab Simulator {ver} (Windows)

Portable Windows x64 build of **Deck Lab Simulator** (`DeckLab.exe`) — a strictly local (`127.0.0.1`) Magic: The Gathering deck analysis and Forge AI simulation app with local SQLite storage, no cloud account, and no telemetry.

## What's included

- **Strictly local (`127.0.0.1`) desktop app:** runs entirely on your Windows PC via `DeckLab.exe` and opens in your browser with a local system tray icon.
- **Deck Analysis & 11-Format Legality:** mana curve, Frank Karsten land targets, legality across 11 MTG formats, Commander bracket, Game Changers, complete two-card Commander combos, and multi-currency market value.
- **Forge AI Gauntlet & Paired A/B Swaps:** benchmark decks against curated outside opponents, or run paired A/B swap tests on identical seeds to measure card swaps directly.
- **4-Player Pods:** simulate four-player Commander pods locally with Forge AI.
- **Moxfield, Archidekt & ManaBox interop:** import and export decklists and collection/buy-cart lists cleanly across Moxfield, Archidekt, and ManaBox.
- **Precompiled `decklab-sim.jar` bundled:** packaged inside the app (and attached standalone with `decklab-sim.json` below) so Forge simulations run on a plain Java 21 JRE without needing a full JDK.

## Quick start (Windows)

1. Download `{zip_name}` from the assets below and unzip the `DeckLab` folder into a writable location (for example, `C:\\Apps\\DeckLab`).
2. Run `DeckLab.exe`. It starts on `http://127.0.0.1:8644` and opens in your default browser.
3. **Optional — Forge simulations:** open **Setup & Add-ons** in Deck Lab Simulator for the 1-click installer that downloads Deck Lab's Forge build and an Eclipse Temurin (Adoptium) Java 21 JRE automatically.

## Windows SmartScreen & verifying your download

`DeckLab.exe` is an **unsigned** open-source release (no paid Authenticode code-signing certificate), so Windows Defender SmartScreen will likely display *"Windows protected your PC"* on first launch. Verify your download with the checksum and build attestation below before selecting **More info -> Run anyway**.

**1. Verify the SHA-256 checksum (PowerShell):**

```powershell
Get-FileHash .\\{zip_name} -Algorithm SHA256
Get-Content .\\{sha_name}
```

Confirm both SHA-256 digests match (case-insensitive).

**2. Verify GitHub build provenance attestation** (optional, requires [GitHub CLI `gh`](https://cli.github.com/)):

```powershell
gh attestation verify {zip_name} --repo {slug}
```

This cryptographically proves `{zip_name}` was built by this repository's `companion-release` workflow directly from its tagged commit.

## Release assets

- `{zip_name}` — portable Windows x64 app bundle (`DeckLab.exe`).
- `{sha_name}` — SHA-256 checksum for `{zip_name}`.
- `decklab-sim.jar` & `decklab-sim.json` — precompiled Forge simulation bridge and manifest (already bundled inside the zip; attached separately for source installs and verification).

## Deck Lab Tools

- **Deck Lab Simulator** (this Windows desktop release, tagged `desktop-v{ver}`) is the standalone, strictly local (`127.0.0.1`) desktop app for deck analysis, Forge AI simulations, and Moxfield / Archidekt / ManaBox interop.
- **Deck Lab Scanner** is the separate zero-PC offline mobile PWA for physical card scanning and ManaBox collection/deck auditing, connected via lossless ManaBox CSV.

*(The retired self-hosted server is archived permanently at git tag `full-app-final`.)*
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description="Draft release notes for a Deck Lab Simulator (Windows) release.")
    parser.add_argument("version", help="release version such as 0.1.0 (desktop-v or v prefix is dropped)")
    parser.add_argument("--repo", default=DEFAULT_REPO, help="OWNER/REPO for the attestation verification command")
    parser.add_argument("--out", help="write Markdown notes to this path (default: print to stdout)")
    args = parser.parse_args(argv)
    try:
        text = render_notes(args.version, args.repo)
    except ValueError as error:
        print(f"Refused: {error}", file=sys.stderr)
        return 1
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8", newline="\n")
        print(out_path)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
