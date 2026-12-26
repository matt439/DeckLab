"""Worker stdout reader mixin for the warm Forge pool queue.

Split out of decklab.lib.forge.pool.queue.
"""
from copy import deepcopy
import time

from .. import cardlog, common, engine, pool as runtime, processes, runner


class _PoolReaderMixin:
    # ------------------------------------------------ workers' lines (their reader threads)

    def _read(self, worker):
        """A worker's reader thread: protocol lines to the pool, a chunk's lines to its reader."""
        proc = worker.proc
        current = worker.chunk if worker.oneshot else None
        try:
            while True:
                try:
                    line = proc.stdout.readline()
                except (OSError, ValueError):
                    break            # the pipe went away: the process was killed
                if not line:
                    break
                if not worker.oneshot and line.startswith(runner.SERVE_PREFIX):
                    try:
                        event = runner.serve_event(line)
                    except ValueError:
                        runtime._say_once("protocol", f"A warm worker printed a line Deck Lab can't read: {line.strip()!r}")
                        continue
                    with self._lock:
                        current = self._protocol(worker, event, current)
                    continue
                if current is not None:
                    self._line(worker, current, line)
        except Exception as exc:  # noqa: BLE001
            common._log(f"A warm worker reader encountered an unexpected error: {exc!r}")
        finally:
            stdin_lock = getattr(worker, "_stdin_lock", None)
            if stdin_lock is not None:
                with stdin_lock:
                    try:
                        if getattr(proc, "stdin", None) is not None:
                            proc.stdin.close()
                    except (OSError, ValueError):
                        pass
            elif getattr(proc, "stdin", None) is not None:
                try:
                    proc.stdin.close()
                except (OSError, ValueError):
                    pass
            try:
                proc.stdout.close()
            except (OSError, ValueError):
                pass
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                processes.kill_process(proc)
                try:
                    proc.wait(timeout=2)
                except Exception:  # noqa: BLE001
                    pass
            with self._lock:
                self._exit(worker, current)

    def _protocol(self, worker, event, current):
        """One DLSERVE| line: the chunk the next lines belong to afterwards."""
        what = event["what"]
        if what == "ready":
            self._ready(worker, event)
            return None
        if what == "begin":
            chunk = worker.chunk
            return chunk if chunk is not None and chunk.request_id == event["id"] else None
        if what == "end":
            chunk = worker.chunk
            self._end(worker, chunk if chunk is not None and chunk.request_id == event["id"] else None, event)
            return None
        if what == "bye":
            worker.bye = event["why"]
        elif what == "fail":
            worker.fail_why = event["why"]
        elif what == "bad":
            runtime._say_once(("bad", event["text"]), f"A warm worker didn't understand a command: {event['text']!r}")
        return current

    def _line(self, worker, chunk, line):
        """One line of a chunk's output: its reader's, and the run's game when one ends."""
        header = taint = problem = False
        with chunk.lock:
            if chunk.closed:
                return
            if not line.startswith(cardlog.PREFIX):
                chunk.tail.append(line)
            if chunk.tee is not None:
                chunk.tee.append(line)
            reader = chunk.reader
            what = reader.feed(line)
            if what == "header":
                header = True
                # (check_echo's sentence ends with a full stop; a failed chunk's error, as v1's
                # batches', doesn't: the run's messages add their own.) seat_pilots: each seat's
                # pilot, in this chunk's seat order, from the stored sides (wave 3).
                problem = reader.failure(0, None) or \
                    (engine.check_echo(chunk.ticket.job["engine"], reader.engine,
                                       seat_pilots=chunk.seat_pilots()) or "").rstrip(".")
                if problem:
                    chunk.closed = "failed"
                    reader.close()
                else:
                    chunk.ticket.emit("echo", chunk.cid, reader.engine_by_side())
            elif what == "game":
                game = dict(reader.games[-1], g=chunk.first + len(reader.games) - 1)
                casts, lands = runtime._casts_delta(reader.casts, chunk.casts), runtime._lands_delta(reader.lands, chunk.lands)
                cards = runtime._cards_delta(reader.cards, chunk.cards)
                chunk.casts, chunk.lands = deepcopy(reader.casts), deepcopy(reader.lands)
                chunk.cards = deepcopy(reader.cards)
                chunk.kept = len(reader.games)
                if chunk.tee is not None:
                    chunk.tee_kept = len(chunk.tee)
                chunk.last_at = time.monotonic()
                chunk.ticket.emit("game", chunk.cid, game, casts, lands, cards)
                if game["r"] == "timeout" or game.get("ai_to"):
                    taint = True
                    chunk.closed = "taint"
                    reader.close()
        if header or taint:
            with self._lock:
                if header:
                    # The first game's clock starts here, not when the request went (or the
                    # one-shot process started): a slow start-up isn't the game's.
                    chunk.header_at = chunk.last_at = time.monotonic()
                    if worker.oneshot:
                        worker.ready_at = chunk.header_at
                        chunk.startup_s = round(chunk.header_at - chunk.sent_at, 2)
                        self._first_ready(worker)
                    if problem:
                        self._fail(chunk, problem)
                        if worker.oneshot:
                            self._kill(worker, None)
                        elif worker.state == "busy" and chunk.request_id:
                            self._command(worker, f"cancel\t{chunk.request_id}\n")
                if taint:
                    self._taint(worker, chunk)

    def _ready(self, worker, event):
        if worker.state != "starting":
            return
        if event["protocol"] != runner.SERVE_PROTOCOL:
            worker.fail_why = f"protocol {event['protocol']}"
            self._kill(worker, None)
            return
        now = time.monotonic()
        worker.ready_at = now
        self._first_ready(worker)
        self._deaths.pop(worker.key, None)
        chunk = worker.chunk
        if chunk is not None and not chunk.closed:
            chunk.startup_s = round(now - worker.started_at, 2)
            self._send(worker, chunk, now)
        else:
            worker.chunk = None
            self._idle(worker, now)
        self._wake.notify_all()

    def _first_ready(self, worker):
        """The first worker of a user folder new to a Forge version is up: note it."""
        marker = worker.marker()
        if not marker.exists():
            try:
                marker.touch()
            except OSError:
                pass

    def _end(self, worker, chunk, event):
        """A request's end line."""
        status = event["status"]
        worker.games += event["games"]
        heap = runner.SERVE_HEAP.search(event.get("detail") or "")
        if heap and status in ("done", "cancelled"):
            worker.heap_mb = int(heap[1])
        incomplete_done = False
        if chunk is not None and not chunk.reported:
            with chunk.lock:
                if not chunk.closed:
                    chunk.closed = "ended"
                reader = chunk.reader
                reader.close()
            if status == "done" and (reader.unsupported or reader.load_errors):
                self._fail(chunk, reader.failure(chunk.games, None), drop=True)
            elif status == "done" and chunk.kept >= chunk.games:
                self._report(chunk, "done")
            elif status == "cancelled":
                if chunk.ticket.stopped or chunk.ticket.failed:
                    self._report(chunk, "cancelled")
                else:
                    self._requeue_rest(chunk, "died", runtime.PART_WAY)
            elif status == "error":
                common._log(f"A warm worker's request ended with an error: {event.get('detail')}")
                sentence = reader.failure(chunk.games, None) if reader.unsupported or reader.load_errors else None
                self._fail(chunk, sentence or runtime.FORGE_ERROR, drop=bool(sentence))
            else:       # recycle, or done with games missing
                incomplete_done = status == "done"
                self._requeue_rest(chunk, "recycled" if status == "recycle" else "died", runtime.PART_WAY)
        if worker.chunk is chunk:
            worker.chunk = None
        if worker.state in ("dying", "dead"):
            return
        now = time.monotonic()
        if worker.state == "quitting":
            self._release(worker)
        elif status in ("recycle", "error") or worker.bye:
            self._release(worker)
            worker.state = "quitting"
            worker.quit_at = now
            if status == "error":
                self._command(worker, "quit\n")
        elif incomplete_done:
            self._release(worker)
            self._quit(worker)
        else:
            self._idle(worker, now)
            xmx = runtime._xmx_mb(worker.setup.get("xmx"))
            if worker.games >= runtime.WORKER_MAX_GAMES or (worker.heap_mb and xmx and worker.heap_mb > runtime.HEAP_SHARE * xmx):
                self._quit(worker)
        self._cap_at = 0.0
        self._wake.notify_all()

    def _taint(self, worker, chunk):
        """A game that hit its clock or had an AI timeout: kill the worker at once, and put the
        chunk's later games back (the module docstring)."""
        if not chunk.reported:
            self._requeue_rest(chunk, "recycled", runtime.PART_WAY)
        self._kill(worker, None)

    def _exit(self, worker, current):
        """A worker's process has ended (its reader thread's last act)."""
        was = worker.state
        worker.state = "dead"
        if worker in self._workers:
            self._workers.remove(worker)
        self._release(worker)
        processes._end_process(worker.proc)
        chunk = worker.chunk
        worker.chunk = None
        code = worker.proc.returncode
        if chunk is not None and not chunk.reported:
            with chunk.lock:
                chunk.closed = chunk.closed or "ended"
                chunk.reader.close()
            reader = chunk.reader
            if worker.oneshot:
                if reader.load_errors or reader.unsupported:
                    self._fail(chunk, reader.failure(chunk.games, code), drop=True)
                elif code == 0 and chunk.kept >= chunk.games:
                    self._report(chunk, "done")
                else:
                    self._requeue_rest(chunk, "died", worker.killed or runtime.PART_WAY)
            elif worker.ready_at is None and not chunk.started:
                # It never started this chunk: its games go back as they were, uncounted.
                chunk.ticket.playing.discard(chunk)
                if not (chunk.ticket.stopped or chunk.ticket.failed):
                    chunk.ticket.queued.appendleft([chunk.first, chunk.first + chunk.games])
            else:
                self._requeue_rest(chunk, "died", worker.killed or runtime.PART_WAY)
        if not worker.oneshot and worker.ready_at is None and was != "new" and not self._closing \
                and worker.killed != "closed":
            self._start_failed(worker, code)
        self._wake.notify_all()

    def _start_failed(self, worker, code):
        """A serve worker ended before it was ready: when serve can't start, its launch's runs
        play one-shot (FALLBACK)."""
        why = None
        if worker.fail_why is not None or code == 3:
            why = runtime.FALLBACK_FAILED
        elif worker.killed == "startup":
            why = runtime.FALLBACK_SLOW.format(seconds=runner.HEADER_TIMEOUT)
        else:
            self._deaths[worker.key] = self._deaths.get(worker.key, 0) + 1
            if self._deaths[worker.key] >= 2:
                why = runtime.FALLBACK_DIED
        if why is None:
            return
        self._deaths.pop(worker.key, None)
        sentence = runtime.FALLBACK.format(why=why)
        runtime._say_once(("fallback", worker.key, why), sentence)
        for ticket in self._tickets:
            if ticket.launch_key == worker.key and not (ticket.finished or ticket.stopped or ticket.failed) \
                    and ticket.fallback is None:
                ticket.fallback = sentence
                ticket.emit("fallback", sentence)

