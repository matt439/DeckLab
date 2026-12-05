"""Read a stack of cards with one Windows.Media.Ocr engine in Windows PowerShell."""
import atexit
import base64
import json
import queue
import subprocess
import threading
import time
from contextlib import suppress
from pathlib import Path


# One base64 UTF-8 file path per request; one UTF-8 JSON reply. Paths and OCR text are data.
# Reply after disposing the WinRT stream so the caller can delete its temporary photo.
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
    function Await($op, [Type]$t) {
        $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op))
        $null = $task.Wait(-1)
        $task.Result
    }
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    if ($null -eq $engine) { [Console]::WriteLine('{"error":"language"}'); exit }
} catch { [Console]::WriteLine('{"error":"engine"}'); exit }

function ReadPhoto($request) {
    $memory = $stream = $bitmap = $null
    try {
        $path = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($request))
        $stage = 'open'
        # WinRT's decoder can retain the backing stream until garbage collection.
        # Read the temporary file into memory and release the file handle immediately.
        $memory = [IO.MemoryStream]::new([IO.File]::ReadAllBytes($path), $false)
        $stream = [IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($memory)
        $stage = 'image'
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $stage = 'recognize'
        $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        return @{lines = @($result.Lines | ForEach-Object { $_.Text })}
    } catch {
        return @{error = $stage}
    } finally {
        if ($bitmap) { $bitmap.Dispose() }
        if ($stream) { $stream.Dispose() }
        if ($memory) { $memory.Dispose() }
    }
}
while ($null -ne ($request = [Console]::ReadLine())) {
    $reply = ReadPhoto $request
    [Console]::WriteLine((ConvertTo-Json -InputObject $reply -Depth 3 -Compress))
}
"""
_COMMAND = base64.b64encode(_SCRIPT.encode("utf-16-le")).decode("ascii")
_REASONS = {
    "language": "no OCR language installed",
    "open": "the photo couldn't be opened",
    "image": "it isn't a picture Windows can open (JPEG or PNG)",
    "recognize": "the OCR engine failed on it (a picture over 10,000 pixels across is too big)",
}
IDLE_SECONDS = 90


class WorkerError(Exception):
    """Plain error safe to return to the scanner."""


def _read_replies(stream, replies):
    # Each process has its own queue; a late reply cannot be used by its replacement.
    try:
        for line in stream:
            replies.put(line)
    finally:
        stream.close()
        replies.put(b"")


class Worker:
    def __init__(self):
        self.lock = threading.Lock()
        self.process = self.timer = None

    def _start(self, shell):
        self.process = subprocess.Popen(
            [shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", _COMMAND],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.replies = queue.SimpleQueue()
        threading.Thread(target=_read_replies, args=(self.process.stdout, self.replies), daemon=True).start()

    def _stop(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.process:
            self.process.kill()
            self.process.wait()
            with suppress(BrokenPipeError):
                self.process.stdin.close()
            self.process = None

    def close(self):
        with self.lock:
            self._stop()

    def _idle(self):
        with self.lock:
            if self.timer is threading.current_thread():
                self._stop()

    def read(self, shell, path, timeout):
        request = base64.b64encode(str(Path(path).resolve()).encode("utf-8")) + b"\n"
        deadline = time.monotonic() + timeout
        if not self.lock.acquire(timeout=timeout):
            raise WorkerError("Reading the photo took too long.")
        try:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if self.process and self.process.poll() is not None:
                self._stop()
            try:
                if self.process is None:
                    self._start(shell)
                self.process.stdin.write(request)
                self.process.stdin.flush()
                line = self.replies.get(timeout=max(0, deadline - time.monotonic()))
                reply = json.loads(line)
                if not isinstance(reply, dict):
                    raise ValueError
                if "error" in reply:
                    reason = _REASONS.get(reply["error"])
                    raise WorkerError("The OCR engine couldn't read the photo" + (f": {reason}." if reason else "."))
                lines = reply["lines"]
                if not isinstance(lines, list) or not all(isinstance(s, str) for s in lines):
                    raise ValueError
            except queue.Empty:
                self._stop()
                raise WorkerError("Reading the photo took too long.") from None
            except (OSError, KeyError, ValueError, TypeError, WorkerError) as exc:
                self._stop()
                if isinstance(exc, WorkerError):
                    raise
                raise WorkerError("The OCR engine couldn't read the photo.") from None
            self.timer = threading.Timer(IDLE_SECONDS, self._idle)
            self.timer.daemon = True
            self.timer.start()
            return [s for s in lines if s.strip()]
        finally:
            self.lock.release()


worker = Worker()
atexit.register(worker.close)
