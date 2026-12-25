# Forge Engine Architecture & IPC Protocol

`decklab/lib/forge/` contains **115 tracked files**: **74 Python modules** (root package + 5 subpackages), **11 Java sources** compiled into `decklab-sim.jar`, **4 AI profile files**, and **26 card-script override files**.

Every Python module is reachable from at least one live entry point (Simulator, Forge CLI, build scripts, shared library, or tests), with **zero whole-file orphans** after the `full-app-final` server retirement.

## Module Layout & Reachability

| Group | Count | Primary Consumers | Notes |
| --- | ---: | --- | --- |
| Root core (`decklab/lib/forge/*.py`) | 32 | SIM, CLI, SCRIPT, LIB, TEST | Core simulation, installation, simjar, seeds, slots, cardlog, logreader, cardstats, seqstats, lifecycle, views |
| Root Simulator-only (`pods.py`) | 1 | SIM, TEST | 4-player Commander pod runner imported by `decklab/companion/forge_runner.py` |
| Root shared (`presets.py`) | 1 | SIM, LIB, TEST | Simulation preset helper used by Simulator add-ons and `gauntlet/starter.py` |
| Root CLI-only (`__main__.py`, `decisionlog.py`, `estimate.py`, `servecheck.py`, `servecheck_compare.py`, `transcript.py`) | 6 | CLI, TEST | Reachable from `python -m decklab.lib.forge`; `decisionlog.py` remains wired via `runner/launch.py` and `cli/engine_cmd.py` |
| `cli/` | 13 | CLI, TEST | Implements `python -m decklab.lib.forge` subcommands; not bundled into `DeckLab.exe` |
| `experiment/` | 6 | CLI, TEST | Experiment specs, estimation, log reading, measures, and analysis for CLI workflows |
| `pool/` | 5 | SIM, CLI, SCRIPT, LIB, TEST | Warm worker pool (`models.py`, `queue.py`, `reader.py`, `service.py`, `__init__.py`); TCP server helpers are dormant post-`full-app-final` |
| `runner/` | 4 | SIM, CLI, SCRIPT, LIB, TEST | Command construction, serve protocol parsing, cold runs, and v2 warm-pool execution |
| `variants/` | 6 | SIM, CLI, SCRIPT, LIB, TEST | Paired A/B swap controls, `.dck` patching, evidence, gauntlet, and storage |
| `java/decklab/` | 11 | SIM, CLI, SCRIPT | Compiled together into `decklab-sim.jar` by `simjar._build()` and bundled in `DeckLab.exe` |
| `ai-profiles/` | 4 | SIM, CLI, TEST | `DLAggro.ai`, `DLControl.ai`, `DLTempo.ai` + `.gitattributes`, loaded via `-Ddecklab.aiprofiles` |
| `overrides/` | 26 | SIM, CLI, SCRIPT | Card-script overrides indexed by `sets.json`, deployed by `overrides.ensure_deployed()`, hashed by `Startup.java` |

## Runtime Flow

```mermaid
sequenceDiagram
    participant Runner as "runner/v2.py"
    participant Pool as "pool/queue.py & reader.py"
    participant JVM as "DeckLabServe.java (decklab-sim.jar)"
    participant Loop as "GameLoop.java"

    Runner->>Pool: submit(job) -> Ticket
    Pool->>JVM: spawn process + stdin pipe
    JVM-->>Pool: DLSERVE|ready|<protocol>|<pid>|<counters>
    Pool->>JVM: play\t<id>\tsim\t<args...>
    JVM-->>Pool: DLSERVE|begin|<id>
    loop Each game in chunk
        JVM->>Loop: playOne()
        Loop-->>Pool: Information: DL|log|1 ... DL|zone|... / Game Result
    end
    JVM-->>Pool: DLSERVE|end|<id>|<status>|<games>|<ms>|<detail>
    opt Idle timeout / recycle / error / missing games
        Pool->>JVM: quit
        JVM-->>Pool: DLSERVE|bye|<why>
    end
```

## Python <-> Java IPC Protocol

### 1. Warm Serve Control Channel (`DeckLabServe.java` <-> `pool/`)

Commands on **stdin** are UTF-8, single-line, tab-delimited (no field may contain tabs or line breaks):

- `play<TAB><id><TAB>sim<TAB><arg>...` — execute a `sim` request using the same arguments as one-shot `DeckLabSim sim`.
- `cancel<TAB><id>` — stop request `<id>` at its next game boundary.
- `quit` — exit cleanly after stopping any active request at its next game boundary.

Control lines on **stdout** are prefixed with `DLSERVE|`:

- `DLSERVE|ready|<protocol>|<pid>|<id counters>` — worker finished `FModel.initialize` and `WarmState.snapshot()`.
- `DLSERVE|begin|<id>` — request started.
- `DLSERVE|end|<id>|<status>|<games>|<ms>|<detail>` — request ended.
  - `status` is one of `done`, `cancelled`, `recycle`, or `error`.
  - For `done` / `cancelled`, `detail` reports `heap_mb=<n>` (heap used after the latest GC).
  - For `recycle`, `detail` is one of `clock`, `ai_timeout`, or `crash` (worker exits next with code `0`).
- `DLSERVE|bye|<why>` — worker is exiting (`quit`, `eof`, `recycle` with code `0`, or `error` with code `1`).
- `DLSERVE|bad|<what>` — unrecognized command (ignored).
- `DLSERVE|fail|<why>` — serve mode cannot initialize (exits with code `3`).

**Concurrency & robustness invariants:**
- Lock ordering in Python is strictly `Pool._lock -> Chunk.lock`.
- If `status == "done"` arrives with `chunk.kept < chunk.games`, `pool/reader.py` requeues the missing games, releases the worker's slot lease, and retires the suspect worker via `_quit()` instead of returning it to idle.
- If post-`Popen` setup (`_pin()`, `_started()`, or reader thread creation) raises in `pool/queue.py`, the worker process is killed, its stdio streams closed, `processes._end_process()` called, the lease released, and the chunk failed cleanly.
- Future Java-side candidates (deferred so `simjar.CHECKED_SOURCE` stays pinned until verified via `python -m decklab.lib.forge cardlog-check` against Forge): synchronize `DeckLabServe.say()` on a dedicated lock, bound `DeckLabServe.cancelled` against late cancels arriving right after request completion, and guard `g1.getGameLog().add(...)` inside `GameLoop.playOne()`'s `log.endOfGame()` catch block against concurrent mutation from an abandoned clock-stop thread.

### 2. Per-Game Card Log (`DL|`)

Forge emits `Information: DL|...` lines read by `decklab/lib/forge/logreader.py` and `decklab/lib/forge/cardlog.py`:

- `DL|log|1` — version header (must precede `DL|deck`, `DL|commander`, `DL|zone`, `DL|hand`, `DL|library`).
- `DL|deck|<seat>|<id=name>...` and `DL|commander|<seat>|<id=name>...` — initial deck and commander rosters.
- `DL|zone|<turn>|...|<from>|<to>|<owner>|<card_id>|<name>` — parsed with `split("|", 9)` so card names containing `|` are preserved intact in `f[9]`.
- `DL|hand|...|start|...` / `DL|hand|...|end|...` and `DL|library|...` — opening/closing snapshots reconciled against replayed zone transitions.
- `DL|development|...` / `DL|development_error|...` — optional development telemetry (never allowed to poison core card records).
- `DL|error|...` — end-of-game snapshot failure.
- Failed casts (`not_cast()`) delete zeroed entries from `self.other` instead of retaining `0` counts.

## Dormant Post-`full-app-final` TCP Pool Service

After `server.py` was retired at git tag `full-app-final`, the following **symbol-level** APIs remain in the repository with zero production server callers:

- `decklab/lib/forge/pool/__init__.py`: `server_pool()`, `start_server_pool()`, `stop_server_pool()`.
- `decklab/lib/forge/pool/service.py`: `_Service`, `_Handler`, `_TCPServer` (server accept loop), retained alongside the active read-only inspection helpers `services()` and `service_status()` used by `cli/commands.py`, `cli/output.py`, `cli/results_cmd.py`, and `cli/soak.py`.

All existing TCP validation fixes remain maintained (`_submit()` stops the ticket on `_send_line` failure, `service_status()` and `_remote()` close `makefile("rwb")` streams explicitly, and `_service_job()` rejects falsy non-string `wire["key"]` values). These helpers can be removed in a future cleanup or reused if a local background daemon is reintroduced.

## Maintenance Guide

- **Compiling `decklab-sim.jar`:** `python scripts/build_simjar.py --forge-dir <forge-dir>` compiles all 11 Java sources under `decklab/lib/forge/java/decklab/` against the installed Forge jar. Prebuilt jars for `DeckLab.exe` live under the gitignored `decklab/lib/forge/prebuilt/`.
- **Serve protocol verification:** Run `python -m decklab.lib.forge serve-check` whenever changing `DeckLabServe.java`, `GameLoop.java`, or `WarmState.java` to confirm warm workers match fresh one-shot processes.
- **Card-script overrides:** Add or edit files under `decklab/lib/forge/overrides/`, register them in `overrides/sets.json`, and ensure `Startup.java` hashes them consistently.
- **AI profiles:** `.ai` files under `decklab/lib/forge/ai-profiles/` are packaged into `DeckLab.exe` automatically by `scripts/decklab_companion.spec`.
- **Known follow-ups:** `Played.clockStop` in `GameLoop.java` is populated but unused (`DeckLabServe.recycleReason` inspects `played.last.clockStop`), and a few older docstrings still reference pre-split `pool.py`, `server.py`, or removed `forge-trial/` docs.
