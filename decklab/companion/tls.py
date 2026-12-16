"""LAN IPv4 discovery, pure-Python ISO/IEC 18004 QR SVG generation, and optional local TLS.

Zero third-party dependencies: builds valid Version 1–6 Level-M Byte-mode QR
codes directly in Python and renders crisp SVG markup for phone pairing.
"""
from __future__ import annotations

import ipaddress
import os
import shutil
import socket
import ssl
import subprocess
import sys
from html import escape
from pathlib import Path
from typing import Any

# --- LAN IPv4 discovery ------------------------------------------------------


def discover_lan_ip() -> str:
    """Return the active local LAN IPv4 address without sending network packets."""
    for target in (("192.0.2.1", 80), ("10.255.255.255", 1)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            continue
        finally:
            sock.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


# --- Pure-Python QR Code (ISO/IEC 18004, Versions 1..6, EC Level M, Byte) ----

# (version, size, total_data_cw, ec_per_block, num_blocks, data_per_block, alignment_centers)
_QR_SPECS: tuple[tuple[int, int, int, int, int, int, tuple[int, ...]], ...] = (
    (1, 21, 16, 10, 1, 16, ()),
    (2, 25, 28, 16, 1, 28, (6, 18)),
    (3, 29, 44, 26, 1, 44, (6, 22)),
    (4, 33, 64, 18, 2, 32, (6, 26)),
    (5, 37, 86, 24, 2, 43, (6, 30)),
    (6, 41, 108, 16, 4, 27, (6, 34)),
)

# Precompute GF(256) log/exp tables for primitive polynomial 0x11D.
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, coeff in enumerate(poly):
            nxt[j] ^= coeff
            nxt[j + 1] ^= _gf_mul(coeff, root)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator(ec_count)
    rem = list(data) + [0] * ec_count
    for i in range(len(data)):
        factor = rem[i]
        if factor != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], factor)
    return rem[len(data):]


def _select_spec(byte_len: int):
    for spec in _QR_SPECS:
        # Byte mode header (4 bits) + 8-bit length (8 bits) + data + 4-bit terminator = byte_len + 2 cw max
        max_bytes = spec[2] - 2
        if byte_len <= max_bytes:
            return spec
    raise ValueError(f"QR payload too long ({byte_len} bytes; maximum supported is 106 bytes)")


def _encode_codewords(payload: bytes, spec) -> list[int]:
    _, _, total_data, ec_per_block, num_blocks, data_per_block, _ = spec
    bits: list[int] = []

    def push(val: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    push(0b0100, 4)               # Byte mode indicator
    push(len(payload), 8)         # Character count (V1-V9 Byte mode uses 8 bits)
    for byte in payload:
        push(byte, 8)
    capacity_bits = total_data * 8
    terminator = min(4, capacity_bits - len(bits))
    push(0, terminator)
    while len(bits) % 8 != 0:
        bits.append(0)
    data_cw = [0] * (len(bits) // 8)
    for i in range(len(data_cw)):
        val = 0
        for b in range(8):
            val = (val << 1) | bits[i * 8 + b]
        data_cw[i] = val
    pads = (0xEC, 0x11)
    pad_idx = 0
    while len(data_cw) < total_data:
        data_cw.append(pads[pad_idx & 1])
        pad_idx += 1

    blocks_data: list[list[int]] = []
    blocks_ec: list[list[int]] = []
    offset = 0
    for _ in range(num_blocks):
        blk = data_cw[offset:offset + data_per_block]
        offset += data_per_block
        blocks_data.append(blk)
        blocks_ec.append(_rs_remainder(blk, ec_per_block))

    interleaved: list[int] = []
    for i in range(data_per_block):
        for blk in blocks_data:
            interleaved.append(blk[i])
    for i in range(ec_per_block):
        for ec in blocks_ec:
            interleaved.append(ec[i])
    return interleaved


def _format_bits(mask: int) -> int:
    # EC Level M = 0b00, 3-bit mask -> 5-bit data, BCH(15, 5) with generator 0x537, XOR 0x5412
    data = (0b00 << 3) | (mask & 0b111)
    rem = data << 10
    for bit in range(14, 9, -1):
        if rem & (1 << bit):
            rem ^= 0x537 << (bit - 10)
    return ((data << 10) | rem) ^ 0x5412


def _mask_bit(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask == 5:
        return ((r * c) % 2 + (r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _build_base_matrix(spec) -> tuple[list[list[bool]], list[list[bool]]]:
    version, size, _, _, _, _, align = spec
    modules = [[False] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_fn(r: int, c: int, val: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            modules[r][c] = val
            reserved[r][c] = True

    # Three 7x7 finder patterns + 1-module white separators
    for fr, fc in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = fr + dr, fc + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    dark = (
                        dr in (0, 6)
                        or dc in (0, 6)
                        or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                    set_fn(r, c, dark)
                else:
                    set_fn(r, c, False)

    # Timing patterns (row 6 and col 6)
    for i in range(8, size - 8):
        dark = (i % 2) == 0
        set_fn(6, i, dark)
        set_fn(i, 6, dark)

    # Alignment patterns (V2..V6)
    for ar in align:
        for ac in align:
            if reserved[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_fn(ar + dr, ac + dc, dark)

    # Reserve format info strips (written after mask selection)
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(size - 8, size):
        reserved[8][i] = True
    for i in range(size - 7, size):
        reserved[i][8] = True

    # Mandatory dark module
    set_fn(4 * version + 9, 8, True)
    return modules, reserved


def _place_data(modules: list[list[bool]], reserved: list[list[bool]], codewords: list[int]) -> None:
    size = len(modules)
    bits: list[bool] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            bits.append(bool((cw >> shift) & 1))
    idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[row][c]:
                    modules[row][c] = bits[idx] if idx < len(bits) else False
                    idx += 1
        upward = not upward
        col -= 2


def _write_format(modules: list[list[bool]], mask: int) -> None:
    size = len(modules)
    fmt = _format_bits(mask)
    # Bit 14 is MSB, placed first
    bits = [bool((fmt >> (14 - i)) & 1) for i in range(15)]

    # Copy 1: around top-left finder
    coords_a = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    # Copy 2: split along bottom-left (col 8) and top-right (row 8)
    coords_b = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    for bit, (r, c) in zip(bits, coords_a):
        modules[r][c] = bit
    for bit, (r, c) in zip(bits, coords_b):
        modules[r][c] = bit


def _penalty(modules: list[list[bool]]) -> int:
    size = len(modules)
    score = 0

    # Rule 1: runs of 5+ same-colored modules in rows and columns
    for line in modules:
        run = 1
        for i in range(1, size):
            if line[i] == line[i - 1]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2
    for c in range(size):
        run = 1
        for r in range(1, size):
            if modules[r][c] == modules[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2

    # Rule 2: 2x2 blocks of identical color
    for r in range(size - 1):
        row0, row1 = modules[r], modules[r + 1]
        for c in range(size - 1):
            v = row0[c]
            if v == row0[c + 1] == row1[c] == row1[c + 1]:
                score += 3

    # Rule 3: finder-like patterns in rows/cols
    p1 = (True, False, True, True, True, False, True, False, False, False, False)
    p2 = (False, False, False, False, True, False, True, True, True, False, True)
    for r in range(size):
        row = tuple(modules[r])
        for c in range(size - 10):
            seg = row[c:c + 11]
            if seg == p1 or seg == p2:
                score += 40
    for c in range(size):
        col_vals = tuple(modules[r][c] for r in range(size))
        for r in range(size - 10):
            seg = col_vals[r:r + 11]
            if seg == p1 or seg == p2:
                score += 40

    # Rule 4: dark ratio balance
    dark = sum(1 for row in modules for cell in row if cell)
    total = size * size
    pct = (dark * 100) / total
    score += int(abs(pct - 50) // 5) * 10
    return score


def qr_matrix(text: str) -> list[list[bool]]:
    """Build a standard ISO/IEC 18004 QR code boolean matrix (True = dark module)."""
    payload = text.encode("utf-8")
    spec = _select_spec(len(payload))
    codewords = _encode_codewords(payload, spec)
    base, reserved = _build_base_matrix(spec)
    _place_data(base, reserved, codewords)

    best_score = None
    best_matrix = None
    size = len(base)
    for mask in range(8):
        cand = [row[:] for row in base]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _mask_bit(mask, r, c):
                    cand[r][c] = not cand[r][c]
        _write_format(cand, mask)
        sc = _penalty(cand)
        if best_score is None or sc < best_score:
            best_score = sc
            best_matrix = cand
    return best_matrix  # type: ignore[return-value]


def qr_svg(text: str, *, quiet: int = 4, dark: str = "#16161f", light: str = "#ffffff") -> str:
    """Render a scannable SVG QR code for ``text``."""
    matrix = qr_matrix(text)
    size = len(matrix)
    view = size + 2 * quiet
    paths: list[str] = []
    for r, row in enumerate(matrix):
        y = r + quiet
        c = 0
        while c < size:
            if row[c]:
                start = c
                while c < size and row[c]:
                    c += 1
                width = c - start
                paths.append(f"M{start + quiet},{y}h{width}v1h-{width}z")
            else:
                c += 1
    label = escape(f"QR code for {text}")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view} {view}" '
        f'shape-rendering="crispEdges" role="img" aria-label="{label}">'
        f'<rect width="{view}" height="{view}" fill="{light}"/>'
        f'<path d="{"".join(paths)}" fill="{dark}"/>'
        f"</svg>"
    )


# --- Optional local self-signed TLS -----------------------------------------


def tls_paths(data_dir: str | Path) -> tuple[Path, Path]:
    folder = Path(data_dir) / "tls"
    return folder / "cert.pem", folder / "key.pem"


def tls_status(data_dir: str | Path) -> dict[str, Any]:
    cert_path, key_path = tls_paths(data_dir)
    ready = cert_path.is_file() and key_path.is_file()
    return {
        "ready": ready,
        "cert_path": str(cert_path) if ready else None,
        "key_path": str(key_path) if ready else None,
        "has_openssl": shutil.which("openssl") is not None,
        "has_powershell": sys.platform == "win32" and (
            shutil.which("powershell") is not None or shutil.which("pwsh") is not None
        ),
    }


def _san_ips(lan_ip: str | None) -> list[str]:
    ips = ["127.0.0.1"]
    cand = lan_ip or discover_lan_ip()
    try:
        parsed = ipaddress.ip_address(cand)
        if parsed.version == 4 and cand not in ips:
            ips.append(cand)
    except ValueError:
        pass
    return ips


def _generate_with_openssl(cert_path: Path, key_path: Path, ips: list[str]) -> tuple[bool, str | None]:
    exe = shutil.which("openssl")
    if not exe:
        return False, "openssl not found on PATH"
    san = ",".join([*(f"IP:{ip}" for ip in ips), "DNS:localhost"])
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        exe, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", str(key_path),
        "-out", str(cert_path),
        "-days", "825",
        "-subj", "/CN=Deck Lab Local",
        "-addext", f"subjectAltName={san}",
    ]
    try:
        done = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"openssl failed: {exc}"
    if done.returncode != 0:
        return False, (done.stderr or done.stdout or "openssl returned non-zero").strip()[-240:]
    return cert_path.is_file() and key_path.is_file(), None


def _generate_with_powershell(cert_path: Path, key_path: Path, ips: list[str]) -> tuple[bool, str | None]:
    if sys.platform != "win32":
        return False, "PowerShell certificate export is only available on Windows"
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        return False, "PowerShell not found"
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    san_entries = "&".join([*(f"ipaddress={ip}" for ip in ips), "dns=localhost"])
    ps_script = (
        "$ErrorActionPreference = 'Stop'\n"
        "$cert = New-SelfSignedCertificate -Subject 'CN=Deck Lab Local' "
        "-CertStoreLocation 'Cert:\\CurrentUser\\My' "
        "-KeyAlgorithm RSA -KeyLength 2048 -KeyExportPolicy Exportable "
        "-NotAfter (Get-Date).AddDays(825) "
        f"-TextExtension @('2.5.29.17={{text}}{san_entries}')\n"
        "try {\n"
        "  $b64Cert = [Convert]::ToBase64String($cert.Export([System.Security.Cryptography.X509Certificates.X509ContentType]::Cert), 'InsertLineBreaks')\n"
        "  $pemCert = \"-----BEGIN CERTIFICATE-----`n$b64Cert`n-----END CERTIFICATE-----`n\"\n"
        "  $rsa = [System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($cert)\n"
        "  $keyBytes = $rsa.ExportPkcs8PrivateKey()\n"
        "  $b64Key = [Convert]::ToBase64String($keyBytes, 'InsertLineBreaks')\n"
        "  $pemKey = \"-----BEGIN PRIVATE KEY-----`n$b64Key`n-----END PRIVATE KEY-----`n\"\n"
        f"  [System.IO.File]::WriteAllText('{str(cert_path).replace(chr(39), chr(39)*2)}', $pemCert)\n"
        f"  [System.IO.File]::WriteAllText('{str(key_path).replace(chr(39), chr(39)*2)}', $pemKey)\n"
        "} finally {\n"
        "  Remove-Item -Path ('Cert:\\CurrentUser\\My\\' + $cert.Thumbprint) -Force -ErrorAction SilentlyContinue\n"
        "}\n"
    )
    try:
        done = subprocess.run(
            [shell, "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"PowerShell certificate generation failed: {exc}"
    if done.returncode != 0:
        return False, (done.stderr or done.stdout or "PowerShell certificate export failed").strip()[-240:]
    return cert_path.is_file() and key_path.is_file(), None


def generate_self_signed_cert(data_dir: str | Path, lan_ip: str | None = None) -> dict[str, Any]:
    """Generate a local self-signed TLS cert/key pair in ``<data_dir>/tls/``."""
    cert_path, key_path = tls_paths(data_dir)
    ips = _san_ips(lan_ip)
    errors: list[str] = []

    if shutil.which("openssl"):
        ok, err = _generate_with_openssl(cert_path, key_path, ips)
        if ok:
            return {
                "ok": True,
                "tool": "openssl",
                "cert_path": str(cert_path),
                "key_path": str(key_path),
                "san_ips": ips,
                "error": None,
            }
        if err:
            errors.append(err)

    if sys.platform == "win32":
        ok, err = _generate_with_powershell(cert_path, key_path, ips)
        if ok:
            return {
                "ok": True,
                "tool": "powershell",
                "cert_path": str(cert_path),
                "key_path": str(key_path),
                "san_ips": ips,
                "error": None,
            }
        if err:
            errors.append(err)

    detail = "; ".join(errors) if errors else "Neither openssl nor Windows PowerShell certificate export is available."
    return {
        "ok": False,
        "tool": None,
        "cert_path": None,
        "key_path": None,
        "san_ips": ips,
        "error": f"Could not generate a local HTTPS certificate ({detail}). "
                 "You can still scan cards over plain Wi-Fi using phone tap-to-capture.",
    }


def build_ssl_context(data_dir: str | Path) -> ssl.SSLContext | None:
    """Load an SSLContext from ``<data_dir>/tls/`` if both PEM files are valid."""
    cert_path, key_path = tls_paths(data_dir)
    if not (cert_path.is_file() and key_path.is_file()):
        return None
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    return ctx
